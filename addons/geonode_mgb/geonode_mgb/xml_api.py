"""Permission checked ISO 19115-3 exchange endpoint for MGB resources."""

from __future__ import annotations

import json
import logging

from django.db import transaction
from django.http import HttpResponse
from jsonschema import Draft7Validator
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from geonode.base.models import ResourceBase
from geonode.catalogue.models import update_csw_metadata
from geonode.metadata.manager import metadata_manager
from geonode.security.registry import permissions_registry

from .handlers import MGBHandler
from .models import MGBField
from .schema_loader import build_field_schemas, load_schema_file
from .xml_iso import XMLISOError, export_xml, import_xml

LOGGER = logging.getLogger(__name__)


class _AbortImport(Exception):
    def __init__(self, errors):
        self.errors = errors


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def iso19115_3(request, pk):
    try:
        resource = ResourceBase.objects.get(pk=pk)
    except ResourceBase.DoesNotExist:
        return Response({"message": "Recurso não encontrado"}, status=404)
    permission = "view_resourcebase" if request.method == "GET" else "change_resourcebase_metadata"
    if not permissions_registry.user_has_perm(request.user, resource, permission):
        return Response({"message": "Recurso não encontrado" if request.method == "GET" else "Sem permissão de edição"},
                        status=404 if request.method == "GET" else 403)

    if request.method == "GET":
        try:
            native = metadata_manager.build_schema_instance(resource, lang="pt")
            native.pop("uuid", None)  # a copied resource must keep its own identity
            mgb = {}
            schemas = build_field_schemas(load_schema_file())
            for field in MGBField.objects.filter(resource=resource):
                if field.name not in schemas:
                    raise XMLISOError("Campo MGB desconhecido no banco: " + field.name)
                kind = schemas[field.name]["type"]
                if isinstance(kind, list):
                    kind = next(item for item in kind if item != "null")
                mgb[field.name] = json.loads(field.value) if kind in ("array", "object") else field.value
            for name in list(native):
                if name.startswith("mgb_"):
                    native.pop(name)  # derived editor defaults are not stored MGB values
            scope = "dataset"
            scopes = mgb.get("mgb_metadata_scope") or []
            if scopes:
                scope = scopes[0].get("resourceScope") or scope
            if scope not in ("dataset", "series", "service"):
                raise XMLISOError("Escopo MGB ainda não exportável neste contrato: " + str(scope))
            owner = getattr(resource, "owner", None)
            contact_name = getattr(owner, "get_full_name", lambda: "")() or getattr(owner, "username", "")
            document = export_xml(native, mgb, contact_name=contact_name, scope=scope)
        except (XMLISOError, ValueError, TypeError) as exc:
            LOGGER.warning("mgb_xml_export_failed resource=%s error=%s", resource.pk, exc)
            return Response({"message": str(exc)}, status=422)
        LOGGER.info("mgb_xml_exported resource=%s actor=%s", resource.pk, request.user.pk)
        response = HttpResponse(document, content_type="application/xml; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="mgb-%s-iso19115-3.xml"' % resource.pk
        return response

    try:
        native, mgb = import_xml(request.body)
        # The XML importer updates the native fields via GeoNode's own handlers.
        # Validate names before calling them, then use one transaction to prevent
        # their partial-success behaviour from leaving a half-imported record.
        native_schemas = metadata_manager.get_schema("pt").get("properties", {})
        errors = {}
        for name, value in native.items():
            if name not in native_schemas or name.startswith("mgb_"):
                errors[name] = "Campo nativo desconhecido"
                continue
            problems = list(Draft7Validator(native_schemas[name]).iter_errors(value))
            if problems:
                errors[name] = [problem.message for problem in problems]
        if errors:
            raise _AbortImport(errors)
        with transaction.atomic():
            errors = metadata_manager.update_schema_instance_partial(resource, native, request.user, lang="pt")
            if errors:
                raise _AbortImport(errors)
            context = {"mgb": {"schema": {"properties": build_field_schemas(load_schema_file())}}, "user": request.user}
            handler = MGBHandler()
            errors = {}
            for name, value in mgb.items():
                handler.update_resource(resource, name, {name: value}, context, errors)
            if errors:
                raise _AbortImport(errors)
            resource.refresh_from_db()
            update_csw_metadata(resource)
    except XMLISOError as exc:
        return Response({"message": str(exc)}, status=422)
    except _AbortImport as exc:
        return Response({"message": "Importação rejeitada; nenhuma alteração gravada", "errors": exc.errors}, status=422)
    LOGGER.info("mgb_xml_imported resource=%s actor=%s fields=%s", resource.pk, request.user.pk, sorted(mgb))
    return Response({"message": "XML MGB importado", "mgb_fields": len(mgb)})
