import base64
import copy
import json
import os
from pathlib import Path

import pytest
from lxml import etree

from geonode_mgb.catalogue import patch_metadata_xml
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


SEMANTIC_MGB = {
    **MGB,
    "mgb_metadata_default_locale": {"language": "por", "country": "BRA", "characterEncoding": "UTF-8"},
    "mgb_parent_metadata": {"title": "Metadados da série"},
    "mgb_metadata_standard": [{"title": "ISO 19115-1:2014"}],
    "mgb_metadata_profile": [{"title": "Perfil MGB 2.0"}],
    "mgb_metadata_linkage": [{"linkage": "https://example.invalid/metadata", "function": "information"}],
    "mgb_metadata_constraints": [{"constraintType": "security", "classification": "unclassified"}],
    "mgb_status": ["completed"],
    "mgb_credit": ["Instituto produtor"],
    "mgb_point_of_contact": [{"role": "pointOfContact", "party": [{"partyType": "organisation", "name": "IBGE"}]}],
    "mgb_citation_identifier": [{"code": "urn:ibge:dataset:1"}],
    "mgb_citation_responsible_party": [{"role": "publisher", "party": [{"partyType": "organisation", "name": "IBGE"}]}],
    "mgb_citation_series": {"name": "Cartografia nacional"},
    "mgb_citation_isbn": "978-65-87201-63-4",
    "mgb_citation_issn": "1234-5678",
    "mgb_citation_online_resource": [{"linkage": "https://example.invalid/data", "name": "Download"}],
    "mgb_resource_locale": {"language": "por", "characterEncoding": "UTF-8"},
    "mgb_spatial_resolution": [{"equivalentScale": {"denominator": 25000}},
                               {"distance": {"value": 5, "uom": "m"}}],
    "mgb_extent_description": "Brasil",
    "mgb_extent_geographic": [{"elementType": "boundingBox", "westBoundLongitude": -74.0,
                               "eastBoundLongitude": -34.0, "southBoundLatitude": -34.0,
                               "northBoundLatitude": 6.0}],
    "mgb_extent_vertical": [{"minimumValue": 0, "maximumValue": 1000,
                             "verticalCRSId": {"code": "EPSG:5773"}}],
    "mgb_additional_documentation": [{"title": "Relatório de campo"}],
    "mgb_resource_maintenance": [{"maintenanceAndUpdateFrequency": "annually"}],
    "mgb_graphic_overview": [{"fileName": "https://example.invalid/preview.png"}],
    "mgb_resource_specific_usage": [{"specificUsage": "Planejamento"}],
    "mgb_associated_resource": [{"name": {"title": "Série de mapas"}, "associationType": "series"}],
    "mgb_reference_system": [{"code": "4674", "codeSpace": "EPSG"}],
    "mgb_distribution": [{"description": "Download digital",
                          "distributionFormat": [{"formatSpecificationCitation": {"title": "GeoPackage"}}],
                          "distributor": [{"distributorContact": {"role": "distributor", "party": [
                              {"partyType": "organisation", "name": "IBGE"}
                          ]}}],
                          "transferOptions": [{"transferSize": 10.5, "onLine": [{
                              "linkage": "https://example.invalid/geopackage"
                          }]}]}],
    "mgb_portrayal_catalogue": [{"title": "Catálogo de representação"}],
    "mgb_spatial_representation": [
        {"representationKind": "vector", "geometricObjects": [{"geometricObjectType": "surface"}]},
        {"representationKind": "grid", "numberOfDimensions": 2, "cellGeometry": "area",
         "axisDimensionProperties": [{"dimensionName": "row", "dimensionSize": 10},
                                     {"dimensionName": "column", "dimensionSize": 10}],
         "transformationParameterAvailability": False},
    ],
    "mgb_content_info": [
        {"contentKind": "featureCatalogue", "featureTypes": [{"featureTypeName": "Município"}],
         "featureCatalogueCitation": [{"title": "Catálogo de feições"}]},
        {"contentKind": "image", "attributeDescription": "Imagem multiespectral",
         "illuminationElevationAngle": 45.0},
    ],
}


def test_catalogue_patch_maps_mgb_and_preserves_full_fields():
    xml = b"""<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"
      xmlns:gco="http://www.isotc211.org/2005/gco">
      <gmd:language><gmd:LanguageCode codeListValue="eng">eng</gmd:LanguageCode></gmd:language>
      <gmd:metadataStandardName><gco:CharacterString>ISO 19115</gco:CharacterString></gmd:metadataStandardName>
      <gmd:metadataStandardVersion><gco:CharacterString>2003</gco:CharacterString></gmd:metadataStandardVersion>
      <gmd:referenceSystemInfo><gmd:MD_ReferenceSystem><gmd:referenceSystemIdentifier>
        <gmd:RS_Identifier><gmd:code><gco:CharacterString>4326</gco:CharacterString></gmd:code>
        <gmd:codeSpace><gco:CharacterString>EPSG</gco:CharacterString></gmd:codeSpace></gmd:RS_Identifier>
      </gmd:referenceSystemIdentifier></gmd:MD_ReferenceSystem></gmd:referenceSystemInfo>
      <gmd:identificationInfo><gmd:MD_DataIdentification>
        <gmd:status><gmd:MD_ProgressCode codeListValue="completed">completed</gmd:MD_ProgressCode></gmd:status>
      </gmd:MD_DataIdentification></gmd:identificationInfo>
      <gmd:dataQualityInfo><gmd:DQ_DataQuality><gmd:lineage><gmd:LI_Lineage>
        <gmd:statement><gco:CharacterString>Original</gco:CharacterString></gmd:statement>
      </gmd:LI_Lineage></gmd:lineage></gmd:DQ_DataQuality></gmd:dataQualityInfo>
    </gmd:MD_Metadata>"""
    fields = {
        "mgb_status": ["planned"],
        "mgb_lineage": [{"processStep": [{"description": "Conversao cartografica"}]}],
        "mgb_reference_system": [{"code": "4674", "codeSpace": "EPSG"}],
        "mgb_resource_maintenance": [{"maintenanceAndUpdateFrequency": "annually"}],
    }

    patched = patch_metadata_xml(xml, fields)
    root = etree.fromstring(patched.encode())
    ns = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco",
          "mgb": "https://dados.gov.br/perfil/mgb/2.0"}

    assert root.xpath("string(./gmd:metadataStandardName/gco:CharacterString)", namespaces=ns) == "Perfil MGB"
    assert root.xpath("string(./gmd:metadataStandardVersion/gco:CharacterString)", namespaces=ns) == "2.0"
    assert root.xpath("string(./gmd:language/gmd:LanguageCode/@codeListValue)", namespaces=ns) == "por"
    assert root.xpath("string(.//gmd:MD_ProgressCode/@codeListValue)", namespaces=ns) == "planned"
    assert root.xpath("string(.//gmd:statement/gco:CharacterString)", namespaces=ns) == "Conversao cartografica"
    assert root.xpath("string(.//gmd:referenceSystemIdentifier//gmd:code/gco:CharacterString)", namespaces=ns) == "4674"
    assert root.xpath("string(.//mgb:MGB2Metadata)", namespaces=ns).startswith("MGB2-JSON-v2:")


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


def test_semantic_iso_elements_for_contacts_citations_locale_and_constraints():
    xml = export_xml(NATIVE, SEMANTIC_MGB, contact_name="IBGE")
    root = etree.fromstring(xml)
    assert root.xpath("string(./mdb:defaultLocale/lan:PT_Locale/lan:language/lan:LanguageCode/@codeListValue)", namespaces=NS) == "por"
    assert root.xpath("string(./mdb:contact/cit:CI_Responsibility/cit:role/cit:CI_RoleCode/@codeListValue)", namespaces=NS) == "pointOfContact"
    assert root.xpath("string(./mdb:metadataProfile/cit:CI_Citation/cit:title/gco:CharacterString)", namespaces=NS) == "Perfil MGB 2.0"
    assert root.xpath("string(.//cit:ISBN/gco:CharacterString)", namespaces=NS) == "978-65-87201-63-4"
    assert root.xpath("string(.//mco:classification/mco:MD_ClassificationCode/@codeListValue)", namespaces={**NS, "mco": "http://standards.iso.org/iso/19115/-3/mco/1.0"}) == "unclassified"
    assert import_xml(xml)[1] == SEMANTIC_MGB


def test_import_external_iso_without_addon_record_reads_standard_fields():
    root = etree.fromstring(export_xml(NATIVE, SEMANTIC_MGB, contact_name="IBGE"))
    info = root.xpath("./mdb:identificationInfo/mri:MD_DataIdentification", namespaces=NS)[0]
    supplement = info.xpath("./mri:supplementalInformation", namespaces=NS)[0]
    info.remove(supplement)
    native, mgb = import_xml(etree.tostring(root))
    assert native["title"] == NATIVE["title"]
    assert native["abstract"] == NATIVE["abstract"]
    assert native["attribution"] == "Instituto produtor"
    for key in ("mgb_metadata_identifier", "mgb_metadata_contact", "mgb_metadata_default_locale",
                "mgb_metadata_date_info", "mgb_metadata_profile", "mgb_citation_identifier",
                "mgb_point_of_contact", "mgb_resource_constraints"):
        assert mgb[key] == SEMANTIC_MGB[key]
    assert mgb["mgb_lineage"] == SEMANTIC_MGB["mgb_lineage"]
    assert mgb["mgb_reference_system"] == SEMANTIC_MGB["mgb_reference_system"]
    assert mgb["mgb_distribution"] == SEMANTIC_MGB["mgb_distribution"]
    assert mgb["mgb_portrayal_catalogue"] == SEMANTIC_MGB["mgb_portrayal_catalogue"]
    assert mgb["mgb_extent_geographic"] == SEMANTIC_MGB["mgb_extent_geographic"]
    assert mgb["mgb_spatial_representation"] == SEMANTIC_MGB["mgb_spatial_representation"]
    assert mgb["mgb_content_info"] == SEMANTIC_MGB["mgb_content_info"]
    assert mgb["mgb_data_quality"] == SEMANTIC_MGB["mgb_data_quality"]


def test_service_and_quality_iso_without_exchange_record():
    mgb = copy.deepcopy(MGB)
    mgb["mgb_metadata_scope"] = [{"resourceScope": "service"}]
    mgb["mgb_service"] = {
        "serviceType": {"name": "WMS", "codeSpace": "OGC"},
        "serviceTypeVersion": ["1.3.0"],
        "couplingType": "loose",
        "coupledResource": [{"resourceReference": [{"title": "Mapa de teste"}]}],
        "serviceStandard": [{"title": "Padrão de visualização"}],
        "operations": [{"operationName": "GetMap", "distributedComputingPlatform": ["HTTP"],
                        "connectPoint": [{"linkage": "https://example.invalid/wms"}]}],
    }
    mgb["mgb_resource_locale"] = {"language": "por", "characterEncoding": "UTF-8"}
    mgb["mgb_data_quality"] = [{"scope": {"level": "service"}, "report": [{
        "elementType": "DQ_ConceptualConsistency",
        "result": [{"resultType": "conformance", "specification": {"title": "Especificação"}, "pass": True}],
    }]}]
    xml = export_xml(NATIVE, mgb, contact_name="IBGE", scope="service")
    root = etree.fromstring(xml)
    assert root.xpath("count(./mdb:identificationInfo/srv:SV_ServiceIdentification)", namespaces=NS) == 1
    assert root.xpath("string(.//srv:serviceType/gco:ScopedName)", namespaces=NS) == "WMS"
    assert import_xml(xml)[1] == mgb
    citation = root.xpath("./mdb:identificationInfo/srv:SV_ServiceIdentification/mri:citation/cit:CI_Citation", namespaces=NS)[0]
    citation.remove(citation.xpath("./cit:otherCitationDetails", namespaces=NS)[0])
    _, external = import_xml(etree.tostring(root))
    assert external["mgb_service"] == mgb["mgb_service"]
    assert external["mgb_data_quality"] == mgb["mgb_data_quality"]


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
    value["format"] = 3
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
    mgb = copy.deepcopy(SEMANTIC_MGB)
    mgb["mgb_metadata_scope"][0]["resourceScope"] = scope
    if scope == "service":
        mgb["mgb_service"] = {"serviceType": {"name": "WMS", "codeSpace": "OGC"},
                              "operations": [{"operationName": "GetMap",
                                              "distributedComputingPlatform": ["HTTP"],
                                              "connectPoint": [{"linkage": "https://example.invalid/wms"}]}]}
        mgb["mgb_data_quality"] = [{"scope": {"level": "service"}, "report": [{
            "elementType": "DQ_ConceptualConsistency",
            "result": [{"resultType": "conformance", "specification": {"title": "Especificação"},
                        "pass": True}],
        }]}]
    xml = export_xml(NATIVE, mgb, contact_name="IBGE", scope=scope)
    assert schema.validate(etree.fromstring(xml)), str(schema.error_log)
