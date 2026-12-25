"""GeoNode 5.1.x handler for MGB fields with explicit empty-value semantics."""
from __future__ import annotations

import logging

from jsonschema import Draft7Validator
from django.db import transaction
from geonode.metadata.exceptions import UnsetFieldException
from geonode.metadata.handlers.sparse import SparseFieldRegistry, SparseHandler

from .conformity import is_filled
from .models import MGBAuditEvent, MGBField

LOGGER = logging.getLogger(__name__)
mgb_field_registry = SparseFieldRegistry()


class MGBHandler(SparseHandler):
    """Store MGB fields separately from GeoNode's other sparse fields."""

    def __init__(self):
        super().__init__(registry=mgb_field_registry)

    def update_schema(self, jsonschema, context, lang=None):
        from .form_profiles import prepare_mgb_layout, prepare_native_fields

        schema = super().update_schema(jsonschema, context, lang)
        prepare_mgb_layout(schema)
        prepare_native_fields(schema, lang)
        return schema

    def _recurse_localization(self, context, schema, lang, field_name=None):
        # GeoNode 5.1.1 dispatches localization on a single type string.
        kind = schema.get("type")
        if isinstance(kind, list):
            schema["type"] = next(item for item in kind if item != "null")
            try:
                return super()._recurse_localization(context, schema, lang, field_name)
            finally:
                schema["type"] = kind
        return super()._recurse_localization(context, schema, lang, field_name)

    def load_serialization_context(self, resource, jsonschema, context):
        context["mgb"] = {
            "fields": {field.name: field.value for field in MGBField.objects.filter(
                resource=resource, name__in=self.registry.fields().keys()
            )},
            "schema": jsonschema,
        }

    def load_deserialization_context(self, resource, jsonschema, context):
        context["mgb"] = {"schema": jsonschema}

    def get_jsonschema_instance(self, resource, field_name, context, errors, lang=None):
        value = context["mgb"]["fields"].get(field_name)
        if value is None:
            if field_name == "mgb_metadata_date_info":
                from datetime import datetime, time
                from django.utils import timezone

                native_date = getattr(resource, "date", None)
                if isinstance(native_date, str):
                    try:
                        native_date = datetime.fromisoformat(native_date.replace("Z", "+00:00"))
                    except ValueError:
                        native_date = None
                if isinstance(native_date, datetime):
                    date_time = native_date
                else:
                    date_time = datetime.combine(native_date or timezone.localdate(), time.min)
                if timezone.is_naive(date_time):
                    date_time = timezone.make_aware(date_time)
                date_value = date_time.isoformat()
                return [{"date": date_value, "dateType": "publication"}]
            raise UnsetFieldException()
        kind = context["mgb"]["schema"]["properties"][field_name]["type"]
        if isinstance(kind, list):
            kind = next(item for item in kind if item != "null")
        if kind in ("object", "array"):
            import json
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                LOGGER.warning("Campo MGB %s contém JSON inválido no recurso %s", field_name, resource.pk)
                raise UnsetFieldException()
        return value

    def update_resource(self, resource, field_name, json_instance, context, errors, **kwargs):
        # An omitted field is unchanged on full updates; partial updates already
        # skip it in MetadataManager. An explicitly empty field requests deletion.
        schema = context["mgb"]["schema"]["properties"][field_name]
        if field_name not in json_instance:
            if schema.get("geonode:required", False) and not MGBField.objects.filter(
                resource=resource, name=field_name
            ).exists():
                self._set_error(errors, [field_name], "Campo obrigatório do perfil MGB 2.0")
            return
        value = json_instance[field_name]
        actor = context.get("user")
        actor_id = getattr(actor, "pk", None) if getattr(actor, "is_authenticated", False) else None
        if not is_filled(value):
            if schema.get("geonode:required", False):
                self._set_error(errors, [field_name], "Campo obrigatório do perfil MGB 2.0")
                return
            try:
                with transaction.atomic():
                    deleted, _ = MGBField.objects.filter(resource=resource, name=field_name).delete()
                    if deleted:
                        MGBAuditEvent.objects.create(
                            resource=resource, actor_id=actor_id, field_name=field_name, action="cleared"
                        )
            except Exception as exc:
                LOGGER.exception("Falha ao limpar campo MGB %s do recurso %s", field_name, resource.pk)
                self._set_error(errors, [field_name], str(exc))
                return
            if deleted:
                LOGGER.info("mgb_field_cleared resource=%s field=%s", resource.pk, field_name)
            return

        problems = list(Draft7Validator(schema).iter_errors(value))
        if problems:
            for problem in problems:
                self._set_error(errors, [field_name, *map(str, problem.path)], problem.message)
            return
        kind = schema["type"]
        if isinstance(kind, list):
            kind = next(item for item in kind if item != "null")
        if kind in ("object", "array"):
            import json
            stored = json.dumps(value, ensure_ascii=False)
        elif kind == "string":
            stored = value
        else:
            stored = str(value)
        try:
            with transaction.atomic():
                MGBField.objects.update_or_create(resource=resource, name=field_name, defaults={"value": stored})
                MGBAuditEvent.objects.create(
                    resource=resource, actor_id=actor_id, field_name=field_name, action="saved"
                )
            LOGGER.info("mgb_field_saved resource=%s field=%s", resource.pk, field_name)
        except Exception as exc:
            LOGGER.exception("Falha ao gravar campo MGB %s do recurso %s", field_name, resource.pk)
            self._set_error(errors, [field_name], str(exc))
