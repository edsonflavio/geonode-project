from jsonschema import Draft7Validator
import pytest

from geonode_mgb.form_profiles import MGB2_FIELDS, fields_for_profile, prepare_native_fields
from geonode_mgb.schema_loader import build_field_schemas, load_schema_file


def test_basic_form_has_required_mgb_fields_without_credit_duplicate():
    source = load_schema_file()
    fields = build_field_schemas(source, include=fields_for_profile('mgb2'))
    assert len(fields) == 13
    assert set(fields) == set(MGB2_FIELDS)
    assert 'mgb_credit' not in fields
    assert {name for name, value in fields.items() if value.get('geonode:required')} == set()
    assert fields['mgb_metadata_identifier']['properties']['code']['ui:placeholder'].startswith('Ex.:')
    assert fields['mgb_reference_system']['items']['properties']['codeSpace']['ui:placeholder'] == 'Ex.: EPSG'


def test_full_form_keeps_profile_rules_and_all_fields():
    fields = build_field_schemas(load_schema_file(), include=fields_for_profile('mgb2_full'), strict_required=True)
    assert len(fields) == 38
    assert fields['mgb_metadata_identifier']['geonode:required'] is True
    assert list(Draft7Validator(fields['mgb_point_of_contact']).iter_errors([]))


def test_native_form_selection_and_invalid_setting():
    assert fields_for_profile('geonode') is None
    with pytest.raises(ValueError, match='METADATA_FORM_PROFILE'):
        fields_for_profile('unknown')
    schema = {'properties': {'contacts': {'title': 'contacts'}, 'attribution': {'title': 'Attribution'}}}
    prepare_native_fields(schema, 'pt')
    assert schema['properties']['contacts']['title'] == 'Usuários vinculados no GeoNode'
    assert schema['properties']['attribution']['title'] == 'Créditos do recurso'


def test_editor_sections_avoid_generated_option_dropdown():
    from geonode_mgb.form_profiles import prepare_mgb_layout
    fields = build_field_schemas(load_schema_file(), include=fields_for_profile('mgb2'))
    for name in ('mgb_metadata_identifier', 'mgb_metadata_default_locale',
                 'mgb_metadata_scope', 'mgb_metadata_date_info'):
        assert 'anyOf' not in fields[name]
        assert 'oneOf' not in fields[name]
    schema = {'properties': fields}
    prepare_mgb_layout(schema)
    assert fields['mgb_metadata_date_info']['items']['title'] == 'Data do metadado'
    assert fields['mgb_metadata_date_info']['items']['properties']['dateType']['default'] == 'publication'


def test_all_mgb_dates_use_native_editor_widget_without_changing_allowed_values():
    source = load_schema_file()
    fields = build_field_schemas(source)
    date_pattern = source['$defs']['date_time']['pattern']
    dates = []

    def visit(node):
        if isinstance(node, dict):
            if node.get('type') == 'string' and node.get('pattern') == date_pattern:
                dates.append(node)
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(fields)
    assert len(dates) > 3
    assert all(date['format'] == 'date-time' for date in dates)
    assert not list(Draft7Validator({'properties': {'date': dates[0]}}).iter_errors({'date': '2024-05-06'}))


def test_date_prefill_uses_native_date_then_preserves_saved_mgb_date():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from geonode_mgb.handlers import MGBHandler

    resource = SimpleNamespace(pk=200, date=datetime(2024, 5, 6, tzinfo=timezone.utc))
    schema = {'properties': build_field_schemas(load_schema_file())}
    context = {'mgb': {'schema': schema, 'fields': {}}}
    handler = MGBHandler()
    assert handler.get_jsonschema_instance(resource, 'mgb_metadata_date_info', context, {}) == [
        {'date': '2024-05-06T00:00:00+00:00', 'dateType': 'publication'}
    ]
    context['mgb']['fields']['mgb_metadata_date_info'] = '[{"date":"2023-01-02","dateType":"revision"}]'
    assert handler.get_jsonschema_instance(resource, 'mgb_metadata_date_info', context, {}) == [
        {'date': '2023-01-02', 'dateType': 'revision'}
    ]
