import pytest
from jsonschema import Draft7Validator

from geonode_mgb.schema_loader import build_field_schemas, load_schema_file


def test_gradual_schema_accepts_empty_objects_arrays_and_null():
    fields = build_field_schemas(load_schema_file())
    for name, values in {
        'mgb_metadata_identifier': [None, {}],
        'mgb_metadata_contact': [None, []],
        'mgb_citation_isbn': [None, '', '   '],
    }.items():
        for value in values:
            assert list(Draft7Validator(fields[name]).iter_errors(value)) == [], (name, value)


def test_save_clear_and_reopen_mgb_field(caplog):
    from types import SimpleNamespace
    from geonode.metadata.exceptions import UnsetFieldException
    from tests.fakes import MGBField
    from tests.fakes import MGBAuditEvent
    from geonode_mgb.handlers import MGBHandler

    import logging
    caplog.set_level(logging.INFO, logger="geonode_mgb.handlers")
    handler = MGBHandler()
    resource = SimpleNamespace(pk=984)
    schema = {"properties": build_field_schemas(load_schema_file())}
    context = {"mgb": {"schema": schema, "fields": {}}}
    errors = {}
    name = "mgb_citation_isbn"
    try:
        handler.update_resource(resource, name, {name: "978-65-87201-63-4"}, context, errors)
        context["mgb"]["fields"] = {name: MGBField.objects.records[(984, name)]}
        assert handler.get_jsonschema_instance(resource, name, context, errors) == "978-65-87201-63-4"
        assert "mgb_field_saved resource=984 field=mgb_citation_isbn" in caplog.text
        handler.update_resource(resource, name, {}, context, errors)
        assert MGBField.objects.records[(984, name)] == "978-65-87201-63-4"
        handler.update_resource(resource, name, {name: "   "}, context, errors)
        context["mgb"]["fields"] = {}
        with pytest.raises(UnsetFieldException):
            handler.get_jsonschema_instance(resource, name, context, errors)
        assert not errors
        assert "mgb_field_cleared resource=984 field=mgb_citation_isbn" in caplog.text
        assert [(event["action"], event["field_name"]) for event in MGBAuditEvent.objects.records] == [
            ("saved", name), ("cleared", name)
        ]
        assert all("value" not in event for event in MGBAuditEvent.objects.records)
    finally:
        MGBField.objects.records.pop((984, name), None)


def test_fractional_calendar_date_saves_and_reopens():
    from types import SimpleNamespace
    from tests.fakes import MGBField
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=990)
    name = "mgb_metadata_date_info"
    value = [{"date": "2026-12-24T21:00:00.000Z", "dateType": "publication"}]
    context = {"mgb": {"schema": {"properties": build_field_schemas(load_schema_file())}, "fields": {}}}
    errors = {}
    handler = MGBHandler()
    try:
        handler.update_resource(resource, name, {name: value}, context, errors)
        assert not errors
        context["mgb"]["fields"][name] = MGBField.objects.records[(990, name)]
        assert handler.get_jsonschema_instance(resource, name, context, errors) == value
    finally:
        MGBField.objects.records.pop((990, name), None)


def test_partial_value_is_rejected_without_erasing_existing_data():
    from types import SimpleNamespace
    from tests.fakes import MGBField
    from geonode_mgb.handlers import MGBHandler

    handler = MGBHandler()
    resource = SimpleNamespace(pk=985)
    name = "mgb_metadata_identifier"
    MGBField.objects.records[(985, name)] = '{"code": "old"}'
    schema = {"properties": build_field_schemas(load_schema_file())}
    errors = {}
    try:
        handler.update_resource(resource, name, {name: {"authority": "IBGE"}}, {"mgb": {"schema": schema}}, errors)
        assert errors
        assert MGBField.objects.records[(985, name)] == '{"code": "old"}'
    finally:
        MGBField.objects.records.pop((985, name), None)


def test_false_and_zero_are_filled_values():
    from geonode_mgb.conformity import is_filled
    assert is_filled(False)
    assert is_filled(0)
    assert not is_filled({"contact": [None, " ", {}]})


def test_strict_mode_rejects_clearing_required_field():
    from types import SimpleNamespace
    from tests.fakes import MGBField
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=986)
    name = "mgb_metadata_identifier"
    schema = {"properties": build_field_schemas(load_schema_file(), strict_required=True)}
    MGBField.objects.records[(986, name)] = '{"code": "old"}'
    errors = {}
    try:
        MGBHandler().update_resource(resource, name, {name: None}, {"mgb": {"schema": schema}}, errors)
        assert name in errors
        assert MGBField.objects.records[(986, name)] == '{"code": "old"}'
    finally:
        MGBField.objects.records.pop((986, name), None)


def test_nested_empty_object_clears_and_array_roundtrips():
    import json
    from types import SimpleNamespace
    from tests.fakes import MGBField
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=987)
    schema = {"properties": build_field_schemas(load_schema_file())}
    context = {"mgb": {"schema": schema, "fields": {}}}
    handler = MGBHandler()
    errors = {}
    name = "mgb_metadata_contact"
    value = [{"role": "pointOfContact", "party": [{"partyType": "organisation", "name": "IBGE"}]}]
    try:
        handler.update_resource(resource, name, {name: value}, context, errors)
        assert json.loads(MGBField.objects.records[(987, name)]) == value
        context["mgb"]["fields"] = {name: MGBField.objects.records[(987, name)]}
        assert handler.get_jsonschema_instance(resource, name, context, errors) == value
        handler.update_resource(resource, name, {name: [{"party": [{"name": " "}]}]}, context, errors)
        assert (987, name) not in MGBField.objects.records
        assert not errors
    finally:
        MGBField.objects.records.pop((987, name), None)


def test_strict_mode_rejects_missing_required_field_without_record():
    from types import SimpleNamespace
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=988)
    name = "mgb_metadata_identifier"
    schema = {"properties": build_field_schemas(load_schema_file(), strict_required=True)}
    errors = {}
    MGBHandler().update_resource(resource, name, {}, {"mgb": {"schema": schema}}, errors)
    assert name in errors


def test_strict_schema_allows_empty_optional_field_but_requires_required_field():
    fields = build_field_schemas(load_schema_file(), strict_required=True)
    assert list(Draft7Validator(fields["mgb_citation_isbn"]).iter_errors(None)) == []
    assert list(Draft7Validator(fields["mgb_service"]).iter_errors(None)) == []
    assert list(Draft7Validator(fields["mgb_service"]).iter_errors({})) == []
    assert list(Draft7Validator(fields["mgb_metadata_identifier"]).iter_errors(None))


def test_mgb_context_keeps_native_sparse_values():
    from types import SimpleNamespace
    from tests.fakes import MGBField
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=989)
    name = "mgb_citation_isbn"
    MGBField.objects.records[(989, name)] = "978-65-87201-63-4"
    context = {"sparse": {"fields": {"native_custom": "retained"}}}
    try:
        MGBHandler().load_serialization_context(resource, {}, context)
        assert context["sparse"]["fields"] == {"native_custom": "retained"}
        assert context["mgb"]["fields"][name] == "978-65-87201-63-4"
    finally:
        MGBField.objects.records.pop((989, name), None)
