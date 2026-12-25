import json

import pytest
from jsonschema import Draft7Validator

from geonode_mgb.schema_loader import (
    FIELD_PREFIX,
    MGBSchemaError,
    build_field_schemas,
    iter_refs,
    load_schema_file,
    register_fields,
    resolve_refs,
    validate_schema,
)


@pytest.fixture(scope="module")
def schema():
    return load_schema_file()


@pytest.fixture(scope="module")
def fields(schema):
    return build_field_schemas(schema, strict_required=True)


def errors(sub, value):
    return list(Draft7Validator(sub).iter_errors(value))


def test_default_schema_is_valid(schema):
    assert validate_schema(schema) == []
    assert len(schema["properties"]) == 38


def test_all_fields_prefixed_and_mgb(fields):
    assert all(name.startswith(FIELD_PREFIX) for name in fields)
    assert all(sub["geonode:handler"] == "mgb" for sub in fields.values())


def test_resolved_fields_have_no_refs_or_defs(fields):
    dumped = json.dumps(fields)
    assert "$ref" not in dumped and "$defs" not in dumped
    assert list(iter_refs(fields)) == []


def test_profile_required_fields(fields):
    required = sorted(n for n, s in fields.items() if s.get("geonode:required"))
    assert required == sorted([
        "mgb_metadata_identifier", "mgb_metadata_default_locale", "mgb_metadata_scope", "mgb_metadata_contact",
        "mgb_metadata_date_info", "mgb_metadata_profile", "mgb_status", "mgb_point_of_contact"])


def test_non_strict_removes_required(schema):
    soft = build_field_schemas(schema, strict_required=False)
    assert not any("geonode:required" in s for s in soft.values())


def test_chain_ordering(schema):
    chained = build_field_schemas(schema, ordering="chain", anchor="abstract")
    names = list(chained)
    assert chained[names[0]]["geonode:after"] == "abstract"
    assert chained[names[1]]["geonode:after"] == names[0]
    assert chained[names[-1]]["geonode:after"] == names[-2]


def test_chain_skips_excluded(schema):
    names = list(schema["properties"])
    chained = build_field_schemas(schema, ordering="chain", exclude=[names[1]])
    assert names[1] not in chained
    assert chained[names[2]]["geonode:after"] == names[0]


def test_invalid_ordering(schema):
    with pytest.raises(MGBSchemaError):
        build_field_schemas(schema, ordering="random")


def test_sibling_keywords_override_definition():
    defs = {"a": {"type": "string", "title": "Original"}}
    out = resolve_refs({"$ref": "#/$defs/a", "title": "Novo"}, defs)
    assert out == {"type": "string", "title": "Novo"}


def test_circular_and_missing_refs_detected():
    with pytest.raises(MGBSchemaError, match="circular"):
        resolve_refs({"$ref": "#/$defs/a"}, {"a": {"items": {"$ref": "#/$defs/a"}}})
    with pytest.raises(MGBSchemaError, match="inexistente"):
        resolve_refs({"$ref": "#/$defs/nada"}, {})
    with pytest.raises(MGBSchemaError, match="não suportado"):
        resolve_refs({"$ref": "http://x/y.json"}, {})


def test_validate_flags_bad_prefix_and_dangling_ref(schema):
    bad = {**schema, "properties": {"sem_prefixo": {"$ref": "#/$defs/zzz"}}}
    problems = validate_schema(bad)
    assert any("prefixo" in p for p in problems)
    assert any("zzz" in p for p in problems)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"properties": {}}'])
def test_load_schema_file_rejects_bad_content(tmp_path, content):
    path = tmp_path / "s.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(MGBSchemaError):
        load_schema_file(path)


def test_load_schema_file_missing(tmp_path):
    with pytest.raises(MGBSchemaError, match="Não foi possível ler"):
        load_schema_file(tmp_path / "nao_existe.json")


class _Registry:
    def __init__(self):
        self.items = {}

    def register(self, name, sub):
        if name == "mgb_status":
            raise RuntimeError("boom")
        self.items[name] = sub


def test_register_fields_collects_failures(fields):
    registry = _Registry()
    report = register_fields(registry, fields)
    assert not report.ok
    assert list(report.failed) == ["mgb_status"]
    assert len(report.registered) == len(fields) - 1


def test_register_requires_register_method(fields):
    with pytest.raises(MGBSchemaError):
        register_fields(object(), fields)


@pytest.mark.parametrize("key,size", [("role", 16), ("uf", 27), ("maintenance_frequency", 14), ("scope", 21),
                                       ("progress", 8), ("date_type", 8), ("restriction", 14), ("dcp", 10)])
def test_codelist_sizes(schema, key, size):
    assert len(schema["$defs"][f"cl_{key}"]["oneOf"]) == size


@pytest.mark.parametrize("value,ok", [
    ("2021", True), ("2021-02", True), ("2021-02-26", True), ("2021-02-26T14:55", True),
    ("2021-02-26T14:55:37Z", True), ("2026-12-24T21:00:00.000Z", True),
    ("2026-12-24T21:00:00.123456-03:00", True), ("2026-12-24T21:00:00.Z", False),
    ("2021-13-01", False), ("21-02-26", False), ("2021-02-30T25:00", False)])
def test_date_pattern(schema, value, ok):
    assert (not errors(schema["$defs"]["date_time"], value)) is ok


# ----- Regras condicionais do perfil -----
def test_point_of_contact_validation(fields):
    sub = fields["mgb_point_of_contact"]
    good = [{"role": "pointOfContact", "party": [{"partyType": "organisation", "name": "Órgão X"}]}]
    assert errors(sub, good) == []
    assert errors(sub, []) != []  # minItems 1
    bad_role = [{"role": "gerente", "party": [{"partyType": "organisation", "name": "X"}]}]
    assert errors(sub, bad_role) != []


def test_georectified_requires_checkpoints_and_pixel(fields):
    sub = fields["mgb_spatial_representation"]
    base = {"representationKind": "georectified", "numberOfDimensions": 2, "cellGeometry": "area",
            "axisDimensionProperties": [{"dimensionName": "row", "dimensionSize": 10}],
            "transformationParameterAvailability": False}
    assert errors(sub, [base]) != []
    complete = {**base, "checkPointAvailability": True, "pointInPixel": "center"}
    assert errors(sub, [complete]) != []  # falta checkPointDescription
    assert errors(sub, [{**complete, "checkPointDescription": "12 pontos"}]) == []


def test_bounding_box_requires_four_bounds(fields):
    sub = fields["mgb_extent_geographic"]
    assert errors(sub, [{"elementType": "boundingBox", "westBoundLongitude": -54}]) != []
    full = {"elementType": "boundingBox", "westBoundLongitude": -54.6, "eastBoundLongitude": -48.0,
            "southBoundLatitude": -26.7, "northBoundLatitude": -22.5}
    assert errors(sub, [full]) == []
    assert errors(sub, [{**full, "westBoundLongitude": -190}]) != []


def test_resolution_accepts_exactly_one(fields):
    sub = fields["mgb_spatial_resolution"]
    assert errors(sub, [{"equivalentScale": {"denominator": 25000}}]) == []
    assert errors(sub, [{"distance": {"value": 30, "uom": "m"}}]) == []
    assert errors(sub, [{"equivalentScale": {"denominator": 25000}, "distance": {"value": 30, "uom": "m"}}]) != []
    assert errors(sub, [{"equivalentScale": {"denominator": 0}}]) != []


def test_legal_constraints_need_access_or_use(fields):
    sub = fields["mgb_resource_constraints"]
    assert errors(sub, [{"constraintType": "legal"}]) != []
    assert errors(sub, [{"constraintType": "legal", "useConstraints": ["licence"]}]) == []
    assert errors(sub, [{"constraintType": "security"}]) != []
    assert errors(sub, [{"constraintType": "security", "classification": "unclassified"}]) == []


def test_metaquality_requires_related_element(fields):
    sub = fields["mgb_data_quality"]
    report = {"elementType": "DQ_Confidence", "result": [{"resultType": "descriptive", "statement": "ok"}]}
    item = {"scope": {"level": "dataset"}, "report": [report]}
    assert errors(sub, [item]) != []
    report["relatedElement"] = ["DQ_CompletenessOmission"]
    assert errors(sub, [item]) == []


def test_tight_coupling_requires_coupled_resource(fields):
    sub = fields["mgb_service"]
    svc = {"serviceType": {"name": "WMS"}, "couplingType": "tight"}
    assert errors(sub, svc) != []
    svc["coupledResource"] = [{"resourceReference": [{"title": "camada"}]}]
    assert errors(sub, svc) == []
    assert errors(sub, {"serviceType": {"name": "WMS"}, "coupledResource": svc["coupledResource"]}) != []


def test_lineage_requires_one_of_three(fields):
    sub = fields["mgb_lineage"]
    assert errors(sub, [{}]) != []
    assert errors(sub, [{"statement": "Vetorizado a partir de ortoimagens."}]) == []
