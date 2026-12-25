"""Persistent MGB values, separate from GeoNode's length-limited sparse fields."""

from django.conf import settings
from django.db import models


class MGBField(models.Model):
    resource = models.ForeignKey("base.ResourceBase", on_delete=models.CASCADE, related_name="mgb_fields")
    name = models.CharField(max_length=64)
    # Keep the exact string/JSON representation used by the existing handler.
    # TextField avoids the 1024-character limit of metadata.SparseField.value.
    value = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "geonode_mgb_field"
        constraints = [
            models.UniqueConstraint(fields=("resource", "name"), name="uq_mgb_field_resource_name"),
        ]


class MGBAuditEvent(models.Model):
    """Who changed an MGB field, without storing its old or new value."""

    resource = models.ForeignKey("base.ResourceBase", on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    field_name = models.CharField(max_length=64)
    action = models.CharField(max_length=8, choices=(("saved", "Gravado"), ("cleared", "Limpo")))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "geonode_mgb_audit_event"
        indexes = [models.Index(fields=("resource", "created_at"), name="idx_mgb_audit_resource_time")]
