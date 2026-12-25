import base64
import copy
import json
import os
from pathlib import Path

import pytest
from lxml import etree

from geonode_mgb.xml_iso import NS, XMLISOError, export_xml, import_xml


NATIVE = {
    "title": "Carta topográfica",
    "abstract": "Cobertura cartográfica brasileira",
    "date": "2026-12-25T10:30:00+00:00",
    "date_type": "publication",
    "purpose": "Planejamento territorial",
    "edition": "2",
    "category": {"id": "boundaries"},
    "language": "pt",
    "data_quality_statement": "Revisada em campo",
}
MGB = {
    "mgb_metadata_identifier": {"code": "urn:ibge:mgb:123", "codeSpace": "IBGE"},
    "mgb_metadata_date_info": [{"date": "2026-12-25T10:30:00+00:00", "dateType": "publication"}],
    "mgb_metadata_scope": [{"resourceScope": "dataset"}],
    "mgb_metadata_contact": [{"role": "pointOfContact", "party": [{
        "partyType": "organisation", "name": "IBGE", "contactInfo": [{"address": [{"electronicMailAddress": ["ibge@example.invalid"]}]}]
    }]}],
    "mgb_resource_constraints": [{"constraintType": "legal", "useLimitation": ["Uso autorizado"], "accessConstraints": ["licence"]}],
    "mgb_lineage": [{"processStep": [{"description": "Inspeção de campo"}]}],
    "mgb_data_quality": [{"scope": {"level": "dataset"}, "report": [{
        "elementType": "DQ_CompletenessOmission", "result": [{"resultType": "descriptive", "statement": "Aprovado"}]
    }]}],
}


@pytest.mark.parametrize("scope", ["dataset", "series", "service"])
def test_fixture_import(scope):
    document = (Path(__file__).parent / "fixtures" / "xml" / (scope + ".xml")).read_bytes()
    native, mgb = import_xml(document)
    assert native == NATIVE
    assert mgb["mgb_metadata_scope"] == [{"resourceScope": scope}]
    assert "mgb_data_quality" in mgb


@pytest.mark.parametrize("scope", ["dataset", "series", "service"])
def test_round_trip_preserves_native_and_complex_mgb(scope):
    mgb = copy.deepcopy(MGB)
    mgb["mgb_metadata_scope"][0]["resourceScope"] = scope
    if scope == "service":
        mgb["mgb_service"] = {"serviceType": {"name": "WMS"}}
    xml = export_xml(NATIVE, mgb, contact_name="IBGE", scope=scope)
    root = etree.fromstring(xml)
    assert root.tag == "{%s}MD_Metadata" % NS["mdb"]
    assert root.xpath("string(./mdb:metadataIdentifier/mcc:MD_Identifier/mcc:code/gco:CharacterString)", namespaces=NS) == "urn:ibge:mgb:123"
    native, parsed_mgb = import_xml(xml)
    assert native == NATIVE
    assert parsed_mgb == mgb


def test_partial_dates_remain_lossless_without_invalid_iso_date():
    mgb = {"mgb_metadata_date_info": [{"date": "2026", "dateType": "publication"}]}
    xml = export_xml(NATIVE, mgb, contact_name="IBGE")
    assert import_xml(xml)[1] == mgb
    assert b"<gco:Date>2026</gco:Date>" not in xml


def test_rejects_invalid_mgb_field_without_mutation():
    with pytest.raises(XMLISOError, match="mgb_metadata_identifier"):
        export_xml(NATIVE, {"mgb_metadata_identifier": {"description": "sem código"}}, contact_name="IBGE")


def test_rejects_legacy_external_and_malicious_xml():
    for xml, message in (
        (b"<gmd:MD_Metadata xmlns:gmd='http://www.isotc211.org/2005/gmd'/>", "19139"),
        (b"<!DOCTYPE x [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><x/>", "DTD"),
        (b"<x>", "malformado"),
    ):
        with pytest.raises(XMLISOError, match=message):
            import_xml(xml)


def test_rejects_unknown_payload_version_and_duplicate_identifier():
    xml = export_xml(NATIVE, MGB, contact_name="IBGE")
    root = etree.fromstring(xml)
    payload = root.xpath("./mdb:identificationInfo/mri:MD_DataIdentification/mri:supplementalInformation/gco:CharacterString", namespaces=NS)[0]
    value = json.loads(base64.b64decode(payload.text.split(":", 1)[1]))
    value["format"] = 2
    payload.text = "MGB2-JSON-v1:" + base64.b64encode(json.dumps(value).encode()).decode()
    with pytest.raises(XMLISOError, match="Versão"):
        import_xml(etree.tostring(root))
    root = etree.fromstring(xml)
    root.insert(0, copy.deepcopy(root[0]))
    with pytest.raises(XMLISOError, match="duplicado"):
        import_xml(etree.tostring(root))


def test_rejects_unmapped_iso_elements_and_invalid_calendar_dates():
    xml = export_xml(NATIVE, {}, contact_name="IBGE")
    root = etree.fromstring(xml)
    etree.SubElement(root, "{%s}distributionInfo" % NS["mdb"])
    with pytest.raises(XMLISOError, match="sem mapeamento"):
        import_xml(etree.tostring(root))
    native = {**NATIVE, "date": "2026-02-31T10:30:00+00:00"}
    with pytest.raises(XMLISOError, match="Data ISO inválida"):
        export_xml(native, {}, contact_name="IBGE")


@pytest.mark.parametrize("scope", ["dataset", "series", "service"])
def test_export_validates_against_official_iso_xsd_when_available(scope):
    """Run with MGB_ISO_SCHEMA_ROOT pointed at ISO-TC211/schemas checkout."""
    source = os.getenv("MGB_ISO_SCHEMA_ROOT")
    if not source:
        pytest.skip("Defina MGB_ISO_SCHEMA_ROOT para validar com o XSD oficial")
    root = Path(source)
    xlink = Path(os.environ["MGB_XLINK_XSD"])
    xml_schema = Path(os.environ["MGB_XML_XSD"])

    class OfflineResolver(etree.Resolver):
        def resolve(self, url, public_id, context):
            if url.endswith("/xlink.xsd"):
                return self.resolve_filename(str(xlink), context)
            if url.endswith("/xml.xsd"):
                return self.resolve_filename(str(xml_schema), context)
            for prefix in ("https://schemas.isotc211.org/", "http://schemas.isotc211.org/"):
                if url.startswith(prefix):
                    return self.resolve_filename(str(root / url[len(prefix):]), context)
            for prefix in ("https://schemas.opengis.net/gml/3.2.1/", "http://schemas.opengis.net/gml/3.2.1/"):
                if url.startswith(prefix):
                    return self.resolve_filename(str(root / "19136/-/gml/1.0" / url[len(prefix):]), context)
            return None

    parser = etree.XMLParser(no_network=True)
    parser.resolvers.add(OfflineResolver())
    schema = etree.XMLSchema(etree.parse(str(root / "19115/-3/mdb/1.0/mdb.xsd"), parser))
    mgb = copy.deepcopy(MGB)
    mgb["mgb_metadata_scope"][0]["resourceScope"] = scope
    xml = export_xml(NATIVE, mgb, contact_name="IBGE", scope=scope)
    assert schema.validate(etree.fromstring(xml)), str(schema.error_log)
