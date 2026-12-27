"""Sync MGB fields into the persisted ISO 19139 catalogue record."""
from __future__ import annotations

import json
import logging

from django.db import transaction

LOGGER = logging.getLogger(__name__)


def patch_resource_catalogue(instance):
    from geonode.base.models import ResourceBase

    from .catalogue import patch_metadata_xml
    from .models import MGBField
    from .schema_loader import build_field_schemas, load_schema_file

    if isinstance(instance, MGBField):
        resource = instance.resource
    elif isinstance(instance, ResourceBase):
        resource = instance
    else:
        resource = getattr(instance, "resource", None)
    if resource is None:
        return

    schemas = build_field_schemas(load_schema_file())
    fields = {}
    for field in MGBField.objects.filter(resource=resource):
        if field.name not in schemas:
            continue
        kind = schemas[field.name]["type"]
        if isinstance(kind, list):
            kind = next(item for item in kind if item != "null")
        try:
            fields[field.name] = json.loads(field.value) if kind in ("object", "array") else field.value
        except (TypeError, json.JSONDecodeError):
            LOGGER.warning("Valor MGB inválido ignorado no catálogo: resource=%s field=%s", resource.pk, field.name)

    try:
        with transaction.atomic():
            patched = patch_metadata_xml(resource.metadata_xml or "", fields)
            if patched:
                ResourceBase.objects.filter(pk=resource.pk).update(metadata_xml=patched)
    except Exception as exc:
        LOGGER.exception("Falha ao sincronizar campos MGB no catálogo: resource=%s error=%s", resource.pk, exc)
