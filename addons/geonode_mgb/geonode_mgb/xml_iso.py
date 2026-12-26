"""Lossless MGB interchange in an ISO 19115-3:2016 metadata document.

The ordinary ISO elements carry the common discovery fields.  Values without
an implemented ISO binding travel in the explicitly versioned supplemental
information record; they are never silently dropped or interpreted as an ISO
element with a different meaning.
"""

from __future__ import annotations

import base64
import json
from datetime import date, datetime

from django.core.serializers.json import DjangoJSONEncoder
from jsonschema import Draft7Validator
from lxml import etree

from .conformity import is_filled
from .schema_loader import build_field_schemas, load_schema_file
from .xml_iso_objects import (
    read_mgb_standard, write_citation, write_constraints, write_locale, write_online, write_responsibility,
)
from .xml_iso_resources import (
    write_associated, write_extent, write_graphic, write_maintenance, write_resolution, write_usage,
)
from .xml_iso_technical import write_distribution, write_lineage, write_portrayal, write_reference_systems
from .xml_iso_special import read_service, write_content, write_quality, write_service, write_spatial

PREFIX = "MGB2-JSON-v1:"
PREFIX_V2 = "MGB2-JSON-v2:"
MAX_XML_BYTES = 2 * 1024 * 1024
MAPPED_FIELDS = frozenset((
    "mgb_metadata_identifier", "mgb_metadata_default_locale", "mgb_parent_metadata", "mgb_metadata_scope",
    "mgb_metadata_contact", "mgb_metadata_date_info", "mgb_metadata_standard", "mgb_metadata_profile",
    "mgb_metadata_linkage", "mgb_metadata_constraints", "mgb_status", "mgb_credit",
    "mgb_point_of_contact", "mgb_citation_identifier", "mgb_citation_responsible_party",
    "mgb_citation_series", "mgb_citation_isbn", "mgb_citation_issn", "mgb_citation_online_resource",
    "mgb_resource_locale", "mgb_resource_constraints",
))
NS = {
    "mdb": "http://standards.iso.org/iso/19115/-3/mdb/1.0",
    "mri": "http://standards.iso.org/iso/19115/-3/mri/1.0",
    "cit": "http://standards.iso.org/iso/19115/-3/cit/1.0",
    "gco": "http://standards.iso.org/iso/19115/-3/gco/1.0",
    "mcc": "http://standards.iso.org/iso/19115/-3/mcc/1.0",
    "lan": "http://standards.iso.org/iso/19115/-3/lan/1.0",
    "mco": "http://standards.iso.org/iso/19115/-3/mco/1.0",
    "gex": "http://standards.iso.org/iso/19115/-3/gex/1.0",
    "mmi": "http://standards.iso.org/iso/19115/-3/mmi/1.0",
    "mrs": "http://standards.iso.org/iso/19115/-3/mrs/1.0",
    "mrd": "http://standards.iso.org/iso/19115/-3/mrd/1.0",
    "mrl": "http://standards.iso.org/iso/19115/-3/mrl/1.0",
    "mpc": "http://standards.iso.org/iso/19115/-3/mpc/1.0",
    "gmw": "http://standards.iso.org/iso/19115/-3/gmw/1.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "msr": "http://standards.iso.org/iso/19115/-3/msr/1.0",
    "mrc": "http://standards.iso.org/iso/19115/-3/mrc/1.0",
    "mdq": "http://standards.iso.org/iso/19157/-2/mdq/1.0",
    "srv": "http://standards.iso.org/iso/19115/-3/srv/2.0",
}
CODELIST = "https://schemas.isotc211.org/resources/codelists/codelists.xml#"
SCHEMA = "https://schemas.isotc211.org/19115/-3/mdb/1.0/mdb.xsd"
CORE = frozenset(("title", "abstract", "purpose", "date", "date_type", "edition", "category", "attribution"))
TOPIC_CATEGORIES = frozenset((
    "farming", "biota", "boundaries", "climatologyMeteorologyAtmosphere", "economy", "elevation",
    "environment", "geoscientificInformation", "health", "imageryBaseMapsEarthCover",
    "intelligenceMilitary", "inlandWaters", "location", "oceans", "planningCadastre", "society",
    "structure", "transportation", "utilitiesCommunication", "extraTerrestrial", "disaster",
))


class XMLISOError(ValueError):
    """Invalid or unsupported ISO/MGB exchange document."""


def q(prefix, name):
    return "{%s}%s" % (NS[prefix], name)


def child(parent, prefix, name):
    return etree.SubElement(parent, q(prefix, name))


def text_property(parent, prefix, name, value):
    prop = child(parent, prefix, name)
    child(prop, "gco", "CharacterString").text = str(value)
    return prop


def code_property(parent, prefix, name, code_prefix, code_name, value):
    prop = child(parent, prefix, name)
    code = child(prop, code_prefix, code_name)
    code.set("codeList", CODELIST + code_name)
    code.set("codeListValue", str(value))
    code.text = str(value)
    return prop


def _date_string(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if not value:
        raise XMLISOError("Data ISO obrigatória ausente")
    result = str(value)
    try:
        if "T" in result:
            datetime.fromisoformat(result.replace("Z", "+00:00"))
        else:
            date.fromisoformat(result)
    except ValueError as exc:
        raise XMLISOError("Data ISO inválida: " + result) from exc
    return result


def _ci_date(parent, value, kind):
    node = child(parent, "cit", "CI_Date")
    prop = child(node, "cit", "date")
    value = _date_string(value)
    child(prop, "gco", "DateTime" if "T" in value else "Date").text = value
    code_property(node, "cit", "dateType", "cit", "CI_DateTypeCode", kind or "publication")


def _payload(native, mgb, *, present_mgb=None, native_credit=False):
    data = {"format": 2, "native": native, "mgb": mgb,
            "presentMgb": sorted(present_mgb or ()), "nativeCredit": bool(native_credit)}
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, cls=DjangoJSONEncoder).encode("utf-8")
    return PREFIX_V2 + base64.b64encode(raw).decode("ascii")


def _category_code(category):
    if isinstance(category, str):
        return category
    if isinstance(category, dict):
        return category.get("id") or category.get("identifier") or category.get("name")
    return None


def export_xml(native, mgb, *, contact_name, scope="dataset"):
    """Build ISO 19115-3 XML; caller supplies the complete persisted field set."""
    _validate_mgb(mgb)
    if not native.get("title") or not native.get("abstract"):
        raise XMLISOError("title e abstract são obrigatórios para exportação ISO")
    if scope not in ("dataset", "series", "service"):
        raise XMLISOError("Escopo XML inválido: " + scope)
    root = etree.Element(q("mdb", "MD_Metadata"), nsmap=NS)
    root.set("{http://www.w3.org/2001/XMLSchema-instance}schemaLocation", NS["mdb"] + " " + SCHEMA)

    identifier = mgb.get("mgb_metadata_identifier")
    if identifier and identifier.get("code"):
        prop = child(root, "mdb", "metadataIdentifier")
        item = child(prop, "mcc", "MD_Identifier")
        text_property(item, "mcc", "code", identifier["code"])
        if identifier.get("codeSpace"):
            text_property(item, "mcc", "codeSpace", identifier["codeSpace"])
        if identifier.get("description"):
            text_property(item, "mcc", "description", identifier["description"])

    if mgb.get("mgb_metadata_default_locale"):
        write_locale(root, "mdb", "defaultLocale", mgb["mgb_metadata_default_locale"])
    if mgb.get("mgb_parent_metadata"):
        write_citation(root, "mdb", "parentMetadata", mgb["mgb_parent_metadata"])

    for scope_item in mgb.get("mgb_metadata_scope") or [{"resourceScope": scope}]:
        scope_node = child(child(root, "mdb", "metadataScope"), "mdb", "MD_MetadataScope")
        code_property(scope_node, "mdb", "resourceScope", "mcc", "MD_ScopeCode", scope_item["resourceScope"])
    for entry in mgb.get("mgb_metadata_contact") or [{"role": "pointOfContact", "party": [
        {"partyType": "organisation", "name": contact_name or "GeoNode"}
    ]}]:
        write_responsibility(root, "mdb", "contact", entry)

    dates = [item for item in mgb.get("mgb_metadata_date_info", [])
             if len(str(item.get("date", ""))) >= 10]
    if not dates:
        dates = [{"date": native.get("date"), "dateType": "publication"}]
    for entry in dates:
        _ci_date(child(root, "mdb", "dateInfo"), entry.get("date"), entry.get("dateType"))
    for key, prop in (("mgb_metadata_standard", "metadataStandard"),
                      ("mgb_metadata_profile", "metadataProfile")):
        for entry in mgb.get(key, []):
            write_citation(root, "mdb", prop, entry)
    for entry in mgb.get("mgb_metadata_linkage", []):
        write_online(root, "mdb", "metadataLinkage", entry)
    write_spatial(root, mgb.get("mgb_spatial_representation", []))
    write_reference_systems(root, mgb.get("mgb_reference_system", []))

    identification = child(child(root, "mdb", "identificationInfo"),
                           "srv" if scope == "service" else "mri",
                           "SV_ServiceIdentification" if scope == "service" else "MD_DataIdentification")
    citation = child(child(identification, "mri", "citation"), "cit", "CI_Citation")
    text_property(citation, "cit", "title", native["title"])
    _ci_date(child(citation, "cit", "date"), native.get("date"), native.get("date_type") or "publication")
    if native.get("edition"):
        text_property(citation, "cit", "edition", native["edition"])
    for entry in mgb.get("mgb_citation_identifier", []):
        from .xml_iso_objects import write_identifier
        write_identifier(citation, "cit", "identifier", entry)
    for entry in mgb.get("mgb_citation_responsible_party", []):
        write_responsibility(citation, "cit", "citedResponsibleParty", entry)
    if mgb.get("mgb_citation_series"):
        series = child(child(citation, "cit", "series"), "cit", "CI_Series")
        text_property(series, "cit", "name", mgb["mgb_citation_series"]["name"])
    extras = {key: value for key, value in native.items() if key not in CORE and is_filled(value)}
    record_mgb = {key: value for key, value in mgb.items() if key not in MAPPED_FIELDS}
    mapped_here = set(mgb) & MAPPED_FIELDS
    if scope == "service" and "mgb_resource_locale" in mgb:
        record_mgb["mgb_resource_locale"] = mgb["mgb_resource_locale"]
        mapped_here.discard("mgb_resource_locale")
    if any(len(str(item.get("date", ""))) < 10 for item in mgb.get("mgb_metadata_date_info", [])):
        record_mgb["mgb_metadata_date_info"] = mgb["mgb_metadata_date_info"]
    payload = _payload(extras, record_mgb, present_mgb=mapped_here,
                       native_credit=bool(native.get("attribution")))
    if scope == "service":
        text_property(citation, "cit", "otherCitationDetails", payload)
    for key, prop in (("mgb_citation_isbn", "ISBN"), ("mgb_citation_issn", "ISSN")):
        if mgb.get(key):
            text_property(citation, "cit", prop, mgb[key])
    for entry in mgb.get("mgb_citation_online_resource", []):
        write_online(citation, "cit", "onlineResource", entry)
    text_property(identification, "mri", "abstract", native["abstract"])
    if native.get("purpose"):
        text_property(identification, "mri", "purpose", native["purpose"])
    if native.get("attribution"):
        text_property(identification, "mri", "credit", native["attribution"])
    for entry in mgb.get("mgb_credit", []):
        text_property(identification, "mri", "credit", entry)
    for entry in mgb.get("mgb_status", []):
        code_property(identification, "mri", "status", "mcc", "MD_ProgressCode", entry)
    for entry in mgb.get("mgb_point_of_contact", []):
        write_responsibility(identification, "mri", "pointOfContact", entry)
    write_resolution(identification, mgb.get("mgb_spatial_resolution", []))
    category = _category_code(native.get("category"))
    if category:
        if category not in TOPIC_CATEGORIES:
            raise XMLISOError("Categoria temática fora da lista ISO: " + str(category))
        child(child(identification, "mri", "topicCategory"), "mri", "MD_TopicCategoryCode").text = category

    write_extent(identification, mgb)
    for entry in mgb.get("mgb_additional_documentation", []):
        write_citation(identification, "mri", "additionalDocumentation", entry)
    write_maintenance(identification, mgb.get("mgb_resource_maintenance", []))
    write_graphic(identification, mgb.get("mgb_graphic_overview", []))
    write_usage(identification, mgb.get("mgb_resource_specific_usage", []))

    for entry in mgb.get("mgb_resource_constraints", []):
        write_constraints(identification, "mri", "resourceConstraints", entry)
    write_associated(identification, mgb.get("mgb_associated_resource", []))
    if scope != "service" and mgb.get("mgb_resource_locale"):
        write_locale(identification, "mri", "defaultLocale", mgb["mgb_resource_locale"])

    # ISO supplementalInformation is a CharacterString.  This exchange record
    # is versioned so unsupported or corrupt records fail closed on import.
    if scope == "service":
        write_service(identification, mgb.get("mgb_service") or {"serviceType": {"name": "service"}})
    else:
        text_property(identification, "mri", "supplementalInformation", payload)
    write_content(root, mgb.get("mgb_content_info", []))
    write_distribution(root, mgb.get("mgb_distribution", []))
    write_quality(root, mgb.get("mgb_data_quality", []))
    write_lineage(root, mgb.get("mgb_lineage", []))
    write_portrayal(root, mgb.get("mgb_portrayal_catalogue", []))
    for entry in mgb.get("mgb_metadata_constraints", []):
        write_constraints(root, "mdb", "metadataConstraints", entry)
    document = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    if len(document) > MAX_XML_BYTES:
        raise XMLISOError("O XML exportado excede 2 MiB")
    return document


def _one_text(node, path):
    matches = node.xpath(path, namespaces=NS)
    if len(matches) != 1 or not matches[0].text:
        raise XMLISOError("Elemento ISO obrigatório ausente ou duplicado: " + path)
    return matches[0].text.strip()


def _only_children(node, allowed):
    unexpected = [element.tag for element in node if isinstance(element.tag, str) and element.tag not in allowed]
    if unexpected:
        raise XMLISOError("Elemento ISO sem mapeamento de importação: " + unexpected[0])


def _only_wrappers(root):
    for prop, concrete in (
        ("referenceSystemInfo", q("mrs", "MD_ReferenceSystem")),
        ("distributionInfo", q("mrd", "MD_Distribution")),
        ("resourceLineage", q("mrl", "LI_Lineage")),
        ("portrayalCatalogueInfo", q("mpc", "MD_PortrayalCatalogueReference")),
    ):
        for wrapper in root.xpath("./mdb:%s" % prop, namespaces=NS):
            if len(wrapper) != 1 or wrapper[0].tag != concrete:
                raise XMLISOError("Elemento ISO sem mapeamento de importação: mdb:" + prop)


def _validate_mgb(mgb):
    schemas = build_field_schemas(load_schema_file())
    for name, value in mgb.items():
        if name not in schemas:
            raise XMLISOError("Campo MGB desconhecido: " + name)
        if not is_filled(value):
            continue
        problems = list(Draft7Validator(schemas[name]).iter_errors(value))
        if problems:
            problem = problems[0]
            where = ".".join(map(str, problem.path))
            raise XMLISOError("%s%s: %s" % (name, "." + where if where else "", problem.message))


def _read_direct(root, identification, citation, *, native_credit=False):
    try:
        return read_mgb_standard(root, identification, citation, native_credit=native_credit)
    except ValueError as exc:
        raise XMLISOError(str(exc)) from exc


def import_xml(source):
    """Return partial native/MGB changes from a document created by this addon."""
    if not isinstance(source, bytes) or len(source) > MAX_XML_BYTES:
        raise XMLISOError("O XML deve ter até 2 MiB")
    if b"<!DOCTYPE" in source.upper() or b"<!ENTITY" in source.upper():
        raise XMLISOError("DTD e entidades externas não são aceitas")
    try:
        root = etree.fromstring(source, parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))
    except etree.XMLSyntaxError as exc:
        raise XMLISOError("XML malformado: " + str(exc)) from exc
    if root.tag != q("mdb", "MD_Metadata"):
        raise XMLISOError("Esperado mdb:MD_Metadata da ISO 19115-3:2016; XML 19139 não é aceito nesta rota")
    if root.getroottree().docinfo.doctype:
        raise XMLISOError("DTD não é aceito")
    _only_children(root, {q("mdb", name) for name in (
        "metadataIdentifier", "defaultLocale", "parentMetadata", "metadataScope", "contact", "dateInfo",
        "metadataStandard", "metadataProfile", "metadataLinkage", "spatialRepresentationInfo",
        "referenceSystemInfo", "identificationInfo", "contentInfo", "distributionInfo", "dataQualityInfo", "resourceLineage",
        "portrayalCatalogueInfo", "metadataConstraints"
    )})
    _only_wrappers(root)
    ids = root.xpath("./mdb:identificationInfo/mri:MD_DataIdentification | "
                     "./mdb:identificationInfo/srv:SV_ServiceIdentification", namespaces=NS)
    if len(ids) != 1:
        raise XMLISOError("Esperada uma identificação de dados ou serviço")
    identification = ids[0]
    is_service = identification.tag == q("srv", "SV_ServiceIdentification")
    allowed_identification = {q("mri", name) for name in (
        "citation", "abstract", "purpose", "credit", "status", "pointOfContact", "topicCategory",
        "spatialResolution", "extent", "additionalDocumentation", "resourceMaintenance", "graphicOverview",
        "resourceSpecificUsage", "resourceConstraints", "associatedResource", "defaultLocale",
        "supplementalInformation"
    )}
    if is_service:
        allowed_identification |= {q("srv", name) for name in (
            "serviceType", "serviceTypeVersion", "couplingType", "coupledResource",
            "serviceStandard", "containsOperations")}
    _only_children(identification, allowed_identification)
    citations = identification.xpath("./mri:citation/cit:CI_Citation", namespaces=NS)
    if len(citations) != 1:
        raise XMLISOError("Esperada uma cit:CI_Citation")
    _only_children(citations[0], {q("cit", name) for name in (
        "title", "date", "edition", "identifier", "citedResponsibleParty", "series", "ISBN", "ISSN",
        "onlineResource", "otherCitationDetails"
    )})
    supplements = (citations[0].xpath("./cit:otherCitationDetails/gco:CharacterString", namespaces=NS)
                   if is_service else identification.xpath("./mri:supplementalInformation/gco:CharacterString", namespaces=NS))
    if len(supplements) > 1:
        raise XMLISOError("Informação suplementar duplicada")
    supplement = supplements[0].text.strip() if supplements and supplements[0].text else ""
    record = None
    if supplement.startswith((PREFIX, PREFIX_V2)):
        prefix = PREFIX_V2 if supplement.startswith(PREFIX_V2) else PREFIX
        try:
            record = json.loads(base64.b64decode(supplement[len(prefix):], validate=True))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise XMLISOError("Registro MGB inválido") from exc
        expected = 2 if prefix == PREFIX_V2 else 1
        if (not isinstance(record, dict) or record.get("format") != expected
                or not isinstance(record.get("native"), dict) or not isinstance(record.get("mgb"), dict)):
            raise XMLISOError("Versão ou estrutura do registro MGB não suportada")
    elif supplement.startswith("MGB2-JSON-"):
        raise XMLISOError("Versão do registro MGB não suportada")
    native = dict(record["native"]) if record else {}
    if any(key in CORE for key in native):
        raise XMLISOError("Registro MGB contém campo nativo duplicado")
    if supplement and record is None:
        native["supplemental_information"] = supplement
    native["title"] = _one_text(identification, "./mri:citation/cit:CI_Citation/cit:title/gco:CharacterString")
    native["abstract"] = _one_text(identification, "./mri:abstract/gco:CharacterString")
    for key, path in (
        ("purpose", "./mri:purpose/gco:CharacterString"),
        ("edition", "./mri:citation/cit:CI_Citation/cit:edition/gco:CharacterString"),
        ("category", "./mri:topicCategory/mri:MD_TopicCategoryCode"),
    ):
        found = identification.xpath(path, namespaces=NS)
        if len(found) > 1:
            raise XMLISOError("Elemento ISO duplicado: " + path)
        if found and found[0].text:
            if key == "category" and found[0].text.strip() not in TOPIC_CATEGORIES:
                raise XMLISOError("Categoria temática fora da lista ISO")
            native[key] = {"id": found[0].text.strip()} if key == "category" else found[0].text.strip()
    citation_dates = identification.xpath("./mri:citation/cit:CI_Citation/cit:date/cit:CI_Date", namespaces=NS)
    if citation_dates:
        date_value = _one_text(citation_dates[0], "./cit:date/gco:DateTime | ./cit:date/gco:Date")
        native["date"] = date_value if "T" in date_value else date_value + "T00:00:00+00:00"
        kinds = citation_dates[0].xpath("./cit:dateType/cit:CI_DateTypeCode", namespaces=NS)
        if kinds:
            native["date_type"] = kinds[0].get("codeListValue") or kinds[0].text
    credits = [item.text.strip() for item in identification.xpath("./mri:credit/gco:CharacterString", namespaces=NS)
               if item.text]
    if record and record["format"] == 1:
        mgb = dict(record["mgb"])
        if credits and (not mgb.get("mgb_credit") or credits[0] != mgb["mgb_credit"][0]):
            native["attribution"] = credits[0]
        if "mgb_metadata_identifier" in mgb:
            raise XMLISOError("Identificador MGB duplicado no registro")
        direct = _read_direct(root, identification, citations[0])
        if "mgb_metadata_identifier" in direct:
            mgb["mgb_metadata_identifier"] = direct["mgb_metadata_identifier"]
        scopes = direct.get("mgb_metadata_scope") or []
        if len(scopes) != 1:
            raise XMLISOError("Esperado um escopo ISO do recurso")
        if mgb.get("mgb_metadata_scope") and mgb["mgb_metadata_scope"][0] != scopes[0]:
            raise XMLISOError("Escopo ISO diverge do registro MGB")
        if not mgb.get("mgb_metadata_scope") and scopes[0]["resourceScope"] != "dataset":
            raise XMLISOError("Escopo ISO sem registro MGB correspondente")
        stored_dates = [item for item in mgb.get("mgb_metadata_date_info", [])
                        if len(str(item.get("date", ""))) >= 10]
        header_dates = direct.get("mgb_metadata_date_info") or []
        if not stored_dates:
            native_date = native.get("date", "")
            if header_dates and native_date.endswith("T00:00:00+00:00") and "T" not in header_dates[0]["date"]:
                native_date = native_date[:10]
            stored_dates = [{"date": native_date, "dateType": "publication"}]
        if header_dates != stored_dates:
            raise XMLISOError("Datas ISO divergem do registro MGB ou da data nativa")
    else:
        present = set(record.get("presentMgb", [])) if record else None
        if present is not None and (not isinstance(record.get("presentMgb"), list)
                                    or present - MAPPED_FIELDS):
            raise XMLISOError("Lista de campos MGB mapeados inválida")
        native_credit = bool(record.get("nativeCredit")) if record else bool(credits)
        if native_credit:
            if not credits:
                raise XMLISOError("Crédito nativo ausente no XML")
            native["attribution"] = credits[0]
        direct = _read_direct(root, identification, citations[0], native_credit=native_credit)
        if is_service:
            try:
                direct["mgb_service"] = read_service(identification)
            except ValueError as exc:
                raise XMLISOError(str(exc)) from exc
        mgb = dict(record["mgb"]) if record else {}
        for key, value in direct.items():
            if present is None or key in present:
                if key in mgb and key != "mgb_metadata_date_info":
                    raise XMLISOError("Campo MGB duplicado entre XML e registro: " + key)
                mgb.setdefault(key, value)
        if present is not None:
            missing = present - set(mgb)
            if missing:
                raise XMLISOError("Elemento ISO ausente para campo MGB: " + sorted(missing)[0])
        if "mgb_metadata_date_info" in mgb and "mgb_metadata_date_info" in direct:
            complete = [item for item in mgb["mgb_metadata_date_info"] if len(str(item.get("date", ""))) >= 10]
            expected = complete
            if not complete:
                fallback = native.get("date", "")
                observed = direct["mgb_metadata_date_info"]
                if observed and fallback.endswith("T00:00:00+00:00") and "T" not in observed[0]["date"]:
                    fallback = fallback[:10]
                expected = [{"date": fallback, "dateType": "publication"}]
            if expected != direct["mgb_metadata_date_info"]:
                raise XMLISOError("Datas ISO divergem do registro MGB")
    _validate_mgb(mgb)
    return native, mgb
