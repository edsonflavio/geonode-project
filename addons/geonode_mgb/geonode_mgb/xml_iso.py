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

PREFIX = "MGB2-JSON-v1:"
MAX_XML_BYTES = 2 * 1024 * 1024
NS = {
    "mdb": "http://standards.iso.org/iso/19115/-3/mdb/1.0",
    "mri": "http://standards.iso.org/iso/19115/-3/mri/1.0",
    "cit": "http://standards.iso.org/iso/19115/-3/cit/1.0",
    "gco": "http://standards.iso.org/iso/19115/-3/gco/1.0",
    "mcc": "http://standards.iso.org/iso/19115/-3/mcc/1.0",
    "lan": "http://standards.iso.org/iso/19115/-3/lan/1.0",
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


def _payload(native, mgb):
    data = {"format": 1, "native": native, "mgb": mgb}
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, cls=DjangoJSONEncoder).encode("utf-8")
    return PREFIX + base64.b64encode(raw).decode("ascii")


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

    scope_node = child(child(root, "mdb", "metadataScope"), "mdb", "MD_MetadataScope")
    code_property(scope_node, "mdb", "resourceScope", "mcc", "MD_ScopeCode", scope)
    contact = child(child(root, "mdb", "contact"), "cit", "CI_Responsibility")
    code_property(contact, "cit", "role", "cit", "CI_RoleCode", "pointOfContact")
    party = child(child(contact, "cit", "party"), "cit", "CI_Organisation")
    text_property(party, "cit", "name", contact_name or "GeoNode")

    dates = [item for item in mgb.get("mgb_metadata_date_info", [])
             if len(str(item.get("date", ""))) >= 10]
    if not dates:
        dates = [{"date": native.get("date"), "dateType": "publication"}]
    for entry in dates:
        _ci_date(child(root, "mdb", "dateInfo"), entry.get("date"), entry.get("dateType"))

    identification = child(child(root, "mdb", "identificationInfo"), "mri", "MD_DataIdentification")
    citation = child(child(identification, "mri", "citation"), "cit", "CI_Citation")
    text_property(citation, "cit", "title", native["title"])
    _ci_date(child(citation, "cit", "date"), native.get("date"), native.get("date_type") or "publication")
    if native.get("edition"):
        text_property(citation, "cit", "edition", native["edition"])
    text_property(identification, "mri", "abstract", native["abstract"])
    if native.get("purpose"):
        text_property(identification, "mri", "purpose", native["purpose"])
    if native.get("attribution"):
        text_property(identification, "mri", "credit", native["attribution"])
    category = _category_code(native.get("category"))
    if category:
        if category not in TOPIC_CATEGORIES:
            raise XMLISOError("Categoria temática fora da lista ISO: " + str(category))
        child(child(identification, "mri", "topicCategory"), "mri", "MD_TopicCategoryCode").text = category

    # ISO supplementalInformation is a CharacterString.  This exchange record
    # is versioned so unsupported or corrupt records fail closed on import.
    extras = {key: value for key, value in native.items() if key not in CORE and is_filled(value)}
    record_mgb = {key: value for key, value in mgb.items() if key != "mgb_metadata_identifier"}
    text_property(identification, "mri", "supplementalInformation", _payload(extras, record_mgb))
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
        "metadataIdentifier", "metadataScope", "contact", "dateInfo", "identificationInfo"
    )})
    ids = root.xpath("./mdb:identificationInfo/mri:MD_DataIdentification", namespaces=NS)
    if len(ids) != 1:
        raise XMLISOError("Esperada uma identificação mri:MD_DataIdentification")
    identification = ids[0]
    _only_children(identification, {q("mri", name) for name in (
        "citation", "abstract", "purpose", "credit", "topicCategory", "supplementalInformation"
    )})
    citations = identification.xpath("./mri:citation/cit:CI_Citation", namespaces=NS)
    if len(citations) != 1:
        raise XMLISOError("Esperada uma cit:CI_Citation")
    _only_children(citations[0], {q("cit", name) for name in ("title", "date", "edition")})
    payload = _one_text(identification, "./mri:supplementalInformation/gco:CharacterString")
    if not payload.startswith(PREFIX):
        raise XMLISOError("Registro MGB2-JSON-v1 ausente; importação externa requer mapeamento explícito")
    try:
        record = json.loads(base64.b64decode(payload[len(PREFIX):], validate=True))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise XMLISOError("Registro MGB inválido") from exc
    if (not isinstance(record, dict) or record.get("format") != 1
            or not isinstance(record.get("native"), dict) or not isinstance(record.get("mgb"), dict)):
        raise XMLISOError("Versão ou estrutura do registro MGB não suportada")
    native = record["native"]
    if any(key in CORE for key in native):
        raise XMLISOError("Registro MGB contém campo nativo duplicado")
    native = dict(native)
    native["title"] = _one_text(identification, "./mri:citation/cit:CI_Citation/cit:title/gco:CharacterString")
    native["abstract"] = _one_text(identification, "./mri:abstract/gco:CharacterString")
    for key, path in (
        ("purpose", "./mri:purpose/gco:CharacterString"),
        ("attribution", "./mri:credit/gco:CharacterString"),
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
    mgb = dict(record["mgb"])
    if "mgb_metadata_identifier" in mgb:
        raise XMLISOError("Identificador MGB duplicado no registro")
    identifiers = root.xpath("./mdb:metadataIdentifier/mcc:MD_Identifier", namespaces=NS)
    if len(identifiers) > 1:
        raise XMLISOError("Identificador MGB duplicado no XML")
    if identifiers:
        identifier = {"code": _one_text(identifiers[0], "./mcc:code/gco:CharacterString")}
        for key in ("codeSpace", "description"):
            found = identifiers[0].xpath("./mcc:%s/gco:CharacterString" % key, namespaces=NS)
            if len(found) > 1:
                raise XMLISOError("Elemento do identificador duplicado: " + key)
            if found and found[0].text:
                identifier[key] = found[0].text.strip()
        mgb["mgb_metadata_identifier"] = identifier
    scope_codes = root.xpath("./mdb:metadataScope/mdb:MD_MetadataScope/mdb:resourceScope/mcc:MD_ScopeCode", namespaces=NS)
    if len(scope_codes) != 1:
        raise XMLISOError("Esperado um escopo ISO do recurso")
    scope_code = scope_codes[0].get("codeListValue") or scope_codes[0].text
    stored_scopes = mgb.get("mgb_metadata_scope") or []
    if stored_scopes and stored_scopes[0].get("resourceScope") != scope_code:
        raise XMLISOError("Escopo ISO diverge do registro MGB")
    if not stored_scopes and scope_code != "dataset":
        raise XMLISOError("Escopo ISO sem registro MGB correspondente")
    stored_dates = [item for item in mgb.get("mgb_metadata_date_info", [])
                    if len(str(item.get("date", ""))) >= 10]
    header_dates = []
    for item in root.xpath("./mdb:dateInfo/cit:CI_Date", namespaces=NS):
        value = _one_text(item, "./cit:date/gco:DateTime | ./cit:date/gco:Date")
        kinds = item.xpath("./cit:dateType/cit:CI_DateTypeCode", namespaces=NS)
        kind = (kinds[0].get("codeListValue") or kinds[0].text) if len(kinds) == 1 else None
        header_dates.append({"date": value, "dateType": kind})
    if not stored_dates:
        native_date = native.get("date", "")
        if header_dates and native_date.endswith("T00:00:00+00:00") and "T" not in header_dates[0]["date"]:
            native_date = native_date[:10]
        stored_dates = [{"date": native_date, "dateType": "publication"}]
    if header_dates != stored_dates:
        raise XMLISOError("Datas ISO divergem do registro MGB ou da data nativa")
    _validate_mgb(mgb)
    return native, mgb
