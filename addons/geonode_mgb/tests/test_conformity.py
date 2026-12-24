import copy

import pytest

from geonode_mgb.conformity import KINDS, check_conformity

ORG = [{"role": "pointOfContact", "party": [{"partyType": "organisation", "name": "Órgão X"}]}]


def general():
    return {
        "mgb_metadata_identifier": {"code": "abc-123"},
        "mgb_metadata_default_locale": {"language": "por", "characterEncoding": "UTF-8"},
        "mgb_metadata_scope": [{"resourceScope": "dataset"}],
        "mgb_metadata_contact": ORG,
        "mgb_metadata_date_info": [{"date": "2026-10-30", "dateType": "creation"}],
        "mgb_metadata_profile": [{"title": "Perfil MGB 2.0"}],
        "title": "Hidrografia", "date": "2026-01-01", "date_type": "publication", "abstract": "Resumo.",
        "mgb_status": ["completed"], "mgb_point_of_contact": ORG,
    }


def series():
    inst = general()
    inst.update({"spatial_representation_type": {"id": "vector", "label": "Vetorial"},
                 "category": {"id": "inlandWaters", "label": "Águas interiores"},
                 "extent": {"coords": [-54, -26, -48, -22]},
                 "mgb_resource_locale": {"language": "por", "characterEncoding": "UTF-8"}})
    return inst


def test_general_conforming():
    report = check_conformity(general(), "general")
    assert report.conforming and len(report.results) == 15


def test_minimum_counts_match_appendix():
    # Apêndice 1: 15 (geral); CDG/série 20 (com 1 opção de extensão) a 23; SCN 21+; serviços 15 e 17 aqui
    assert len(check_conformity(series(), "series").results) == 20
    assert len(check_conformity(series(), "scn").results) == 21


def test_missing_status_reported():
    inst = general()
    inst["mgb_status"] = []
    report = check_conformity(inst)
    assert [r.rule.code for r in report.missing] == ["Q84.14"]


def test_wrong_profile_title_fails():
    inst = general()
    inst["mgb_metadata_profile"] = [{"title": "Perfil MGB 2009"}]
    assert [r.rule.code for r in check_conformity(inst).missing] == ["Q84.9"]


def test_series_needs_locale_and_extent():
    inst = general()
    codes = {r.rule.code for r in check_conformity(inst, "series").missing}
    assert {"Q85.2", "Q85.3", "Q85.4", "Q85.5", "Q85.6"} <= codes
    assert check_conformity(series(), "series").conforming


def test_extent_accepts_any_alternative():
    inst = series()
    del inst["extent"]
    assert not check_conformity(inst, "series").conforming
    inst["mgb_extent_description"] = "Litoral do Paraná"
    assert check_conformity(inst, "series").conforming


def test_scn_resolution_alternatives():
    inst = series()
    assert [r.rule.code for r in check_conformity(inst, "scn").missing] == ["Q86.2"]
    for res in ({"equivalentScale": {"denominator": 50000}}, {"distance": {"value": 10, "uom": "m"}}):
        inst["mgb_spatial_resolution"] = [res]
        assert check_conformity(inst, "scn").conforming


def test_service_and_coupled():
    inst = general()
    assert [r.rule.code for r in check_conformity(inst, "service").missing] == ["Q87.8"]
    inst["mgb_service"] = {"serviceType": {"name": "WMS"}}
    assert check_conformity(inst, "service").conforming
    assert {r.rule.code for r in check_conformity(inst, "service_coupled").missing} == {"Q88.2", "Q88.3"}
    inst["mgb_service"].update({"couplingType": "tight",
                                "coupledResource": [{"resourceReference": [{"title": "camada"}]}]})
    assert check_conformity(inst, "service_coupled").conforming


def test_unmapped_core_field_is_reported(monkeypatch):
    import geonode_mgb.conformity as c
    monkeypatch.setattr(c, "DEFAULT_CORE_FIELDS", {k: v for k, v in c.DEFAULT_CORE_FIELDS.items() if k != "abstract"})
    report = check_conformity(general())
    assert any("não mapeado" in r.detail for r in report.missing)


def test_core_mapping_override():
    inst = general()
    inst["resumo"] = inst.pop("abstract")
    assert not check_conformity(inst).conforming
    assert check_conformity(inst, core_fields={"abstract": "resumo"}).conforming


def test_whitespace_and_empty_objects_count_as_empty():
    inst = copy.deepcopy(general())
    inst["title"] = "   "
    inst["mgb_point_of_contact"] = [{"role": "pointOfContact", "party": [{"name": ""}]}]
    assert {r.rule.code for r in check_conformity(inst).missing} == {"Q84.10", "Q84.15"}


def test_invalid_inputs():
    with pytest.raises(ValueError):
        check_conformity(general(), "xyz")
    with pytest.raises(TypeError):
        check_conformity([], "general")
    assert set(KINDS) == {"general", "series", "scn", "service", "service_coupled"}


def test_report_formats():
    text = check_conformity({}, "general").format()
    assert "NÃO CONFORME" in text and "Quadro 84/10" in text
    assert check_conformity(general()).as_dict()["conforming"] is True
