"""Run with ``manage.py test geonode_mgb.tests_integration`` against PostgreSQL."""

import json
from importlib import import_module
from types import SimpleNamespace
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from geonode.base.models import ResourceBase
from geonode.metadata.models import SparseField
from geonode.metadata.manager import metadata_manager

from .handlers import MGBHandler
from .models import MGBAuditEvent, MGBField
from .schema_loader import build_field_schemas, load_schema_file


class MGBStorageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model().objects.create_superuser(
            username="mgb-storage-test", email="mgb-test@example.invalid", password="test"
        )
        cls.resource = ResourceBase.objects.create(
            title="Teste de persistência MGB", abstract="Recurso temporário de teste", owner=user
        )

    @staticmethod
    def context():
        return {"mgb": {"schema": {"properties": build_field_schemas(load_schema_file())}, "fields": {}}}

    def test_long_value_save_reopen_and_clear(self):
        name = "mgb_metadata_identifier"
        value = {"code": "M" * 2048}
        context = self.context()
        errors = {}
        handler = MGBHandler()

        handler.update_resource(self.resource, name, {name: value}, context, errors)
        self.assertFalse(errors)
        self.assertGreater(len(MGBField.objects.get(resource=self.resource, name=name).value), 1024)

        handler.load_serialization_context(self.resource, context["mgb"]["schema"], context)
        self.assertEqual(handler.get_jsonschema_instance(self.resource, name, context, errors), value)

        handler.update_resource(self.resource, name, {}, context, errors)
        self.assertTrue(MGBField.objects.filter(resource=self.resource, name=name).exists())
        handler.update_resource(self.resource, name, {name: {}}, context, errors)
        self.assertFalse(MGBField.objects.filter(resource=self.resource, name=name).exists())
        self.assertFalse(errors)

    def test_metadata_manager_partial_update_roundtrip(self):
        name = "mgb_metadata_identifier"
        value = {"code": "R" * 1200}
        with mock.patch("geonode.metadata.manager.index_manager.update_index"):
            errors = metadata_manager.update_schema_instance_partial(
                self.resource, {name: value}, self.resource.owner, lang="pt"
            )
        self.assertFalse(errors)
        self.assertEqual(metadata_manager.build_schema_instance(self.resource, lang="pt")[name], value)
        self.assertFalse(SparseField.objects.filter(resource=self.resource, name=name).exists())

    def test_large_nested_contact_roundtrip(self):
        name = "mgb_metadata_contact"
        value = [{"role": "pointOfContact", "party": [{
            "partyType": "organisation", "name": "Órgão " + "X" * 1500
        }]}]
        context = self.context()
        errors = {}
        handler = MGBHandler()
        handler.update_resource(self.resource, name, {name: value}, context, errors)
        self.assertFalse(errors)
        self.assertGreater(len(MGBField.objects.get(resource=self.resource, name=name).value), 1024)
        handler.load_serialization_context(self.resource, context["mgb"]["schema"], context)
        self.assertEqual(handler.get_jsonschema_instance(self.resource, name, context, errors), value)

    def test_metadata_api_roundtrip_and_validation(self):
        name = "mgb_metadata_identifier"
        value = {"code": "A" * 1200}
        client = APIClient()
        client.force_authenticate(user=self.resource.owner)
        url = reverse("metadata-schema_instance", kwargs={"pk": self.resource.pk})
        with mock.patch("geonode.metadata.manager.index_manager.update_index"), mock.patch(
            "geonode.metadata.api.views.update_csw_metadata"
        ):
            saved = client.patch(url, {name: value}, format="json")
            reopened = client.get(url)
            rejected = client.patch(url, {name: {"description": "sem código"}}, format="json")
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(reopened.status_code, 200, reopened.content)
        self.assertEqual(reopened.json()[name], value)
        self.assertEqual(rejected.status_code, 422, rejected.content)
        self.assertEqual(json.loads(MGBField.objects.get(resource=self.resource, name=name).value), value)
        events = list(MGBAuditEvent.objects.filter(resource=self.resource, field_name=name))
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0].action, events[0].actor_id), ("saved", self.resource.owner_id))

    def test_iso_xml_endpoint_roundtrip_and_audit(self):
        source = self.resource
        source.__set_contact_role_element__([source.owner], "author")
        source.__set_contact_role_element__([source.owner], "pointOfContact")
        MGBField.objects.create(resource=source, name="mgb_metadata_identifier", value=json.dumps({"code": "urn:ibge:1"}))
        MGBField.objects.create(resource=source, name="mgb_lineage", value=json.dumps([{
            "processStep": [{"description": "Inspeção de campo"}]
        }]))
        target = ResourceBase.objects.create(title="Destino", abstract="Antes da importação", owner=source.owner)
        client = APIClient()
        client.force_authenticate(user=source.owner)
        source_url = reverse("mgb-iso19115-3", kwargs={"pk": source.pk})
        target_url = reverse("mgb-iso19115-3", kwargs={"pk": target.pk})
        exported = client.get(source_url)
        self.assertEqual(exported.status_code, 200, exported.content)
        self.assertIn(b"urn:ibge:1", exported.content)
        with mock.patch("geonode.metadata.manager.index_manager.update_index"), mock.patch(
            "geonode_mgb.xml_api.update_csw_metadata"
        ):
            imported = client.post(target_url, data=exported.content, content_type="application/xml")
        self.assertEqual(imported.status_code, 200, imported.content)
        target.refresh_from_db()
        self.assertEqual(target.title, source.title)
        self.assertEqual(json.loads(MGBField.objects.get(resource=target, name="mgb_lineage").value), [{
            "processStep": [{"description": "Inspeção de campo"}]
        }])
        self.assertEqual(MGBAuditEvent.objects.filter(resource=target, action="saved").count(), 2)

    def test_iso_xml_rejects_bad_field_without_partial_write(self):
        from lxml import etree
        from .xml_iso import NS, export_xml

        client = APIClient()
        client.force_authenticate(user=self.resource.owner)
        url = reverse("mgb-iso19115-3", kwargs={"pk": self.resource.pk})
        xml = export_xml({"title": "Alterado", "abstract": "Alterado", "date": "2026-12-25T00:00:00+00:00"},
                         {"mgb_status": ["completed"]}, contact_name="IBGE")
        root = etree.fromstring(xml)
        payload = root.xpath("./mdb:identificationInfo/mri:MD_DataIdentification/mri:supplementalInformation/gco:CharacterString", namespaces=NS)[0]
        import base64
        record = json.loads(base64.b64decode(payload.text.split(":", 1)[1]))
        record["native"]["unrecognised"] = "unknown"
        payload.text = "MGB2-JSON-v1:" + base64.b64encode(json.dumps(record).encode()).decode()
        rejected = client.post(url, data=etree.tostring(root), content_type="application/xml")
        self.assertEqual(rejected.status_code, 422, rejected.content)
        self.resource.refresh_from_db()
        self.assertEqual(self.resource.title, "Teste de persistência MGB")
        self.assertFalse(MGBField.objects.filter(resource=self.resource, name="mgb_status").exists())

    def test_iso_xml_rolls_back_native_fields_if_mgb_audit_fails(self):
        from .xml_iso import export_xml

        client = APIClient()
        client.force_authenticate(user=self.resource.owner)
        url = reverse("mgb-iso19115-3", kwargs={"pk": self.resource.pk})
        xml = export_xml({"title": "Alterado", "abstract": "Alterado", "date": "2026-12-25T00:00:00+00:00"},
                         {"mgb_status": ["completed"]}, contact_name="IBGE")
        with mock.patch("geonode.metadata.manager.index_manager.update_index"), mock.patch(
            "geonode_mgb.xml_api.update_csw_metadata"
        ), mock.patch.object(MGBAuditEvent.objects, "create", side_effect=RuntimeError("audit unavailable")):
            rejected = client.post(url, data=xml, content_type="application/xml")
        self.assertEqual(rejected.status_code, 422, rejected.content)
        self.resource.refresh_from_db()
        self.assertEqual(self.resource.title, "Teste de persistência MGB")
        self.assertFalse(MGBField.objects.filter(resource=self.resource, name="mgb_status").exists())

    def test_failed_audit_rolls_back_field_write(self):
        name = "mgb_metadata_identifier"
        context = self.context()
        context["user"] = self.resource.owner
        errors = {}
        with mock.patch.object(MGBAuditEvent.objects, "create", side_effect=RuntimeError("audit unavailable")):
            MGBHandler().update_resource(
                self.resource, name, {name: {"code": "teste"}}, context, errors
            )
        self.assertTrue(errors)
        self.assertFalse(MGBField.objects.filter(resource=self.resource, name=name).exists())

    def test_migration_moves_only_mgb_fields(self):
        SparseField.objects.create(resource=self.resource, name="mgb_status", value='["completed"]')
        SparseField.objects.create(resource=self.resource, name="native_custom", value="preservado")
        migration = import_module("geonode_mgb.migrations.0001_initial")

        migration.move_legacy_values(apps, SimpleNamespace(connection=connection))

        self.assertEqual(MGBField.objects.get(resource=self.resource, name="mgb_status").value, '["completed"]')
        self.assertFalse(SparseField.objects.filter(resource=self.resource, name="mgb_status").exists())
        self.assertEqual(SparseField.objects.get(resource=self.resource, name="native_custom").value, "preservado")

    def test_migration_rejects_conflicting_existing_value(self):
        name = "mgb_status"
        SparseField.objects.create(resource=self.resource, name=name, value="antigo")
        MGBField.objects.create(resource=self.resource, name=name, value="novo")
        migration = import_module("geonode_mgb.migrations.0001_initial")
        with self.assertRaisesRegex(RuntimeError, "Conflito"):
            migration.move_legacy_values(apps, SimpleNamespace(connection=connection))
        self.assertEqual(SparseField.objects.get(resource=self.resource, name=name).value, "antigo")
        self.assertEqual(MGBField.objects.get(resource=self.resource, name=name).value, "novo")

    def test_reverse_restores_short_values(self):
        name = "mgb_citation_isbn"
        MGBField.objects.create(resource=self.resource, name=name, value="978-65-87201-63-4")
        migration = import_module("geonode_mgb.migrations.0001_initial")
        migration.restore_legacy_values(apps, SimpleNamespace(connection=connection))
        self.assertEqual(SparseField.objects.get(resource=self.resource, name=name).value, "978-65-87201-63-4")

    def test_reverse_blocks_data_loss_above_old_limit(self):
        MGBField.objects.create(resource=self.resource, name="mgb_citation_isbn", value="X" * 1025)
        migration = import_module("geonode_mgb.migrations.0001_initial")
        with self.assertRaisesRegex(RuntimeError, "1.024"):
            migration.restore_legacy_values(apps, SimpleNamespace(connection=connection))
