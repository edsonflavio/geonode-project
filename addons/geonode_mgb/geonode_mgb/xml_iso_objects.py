"""ISO 19115-3 object bindings shared by the MGB XML reader and writer."""

from __future__ import annotations

from lxml import etree

NS = {name: "http://standards.iso.org/iso/19115/-3/%s/1.0" % name
      for name in ("mdb", "mri", "cit", "gco", "mcc", "lan", "mco", "gex")}
CODELIST = "https://schemas.isotc211.org/resources/codelists/codelists.xml#"


def q(prefix, name):
    return "{%s}%s" % (NS[prefix], name)


def add(parent, prefix, name):
    return etree.SubElement(parent, q(prefix, name))


def value(parent, prefix, name, content, kind="CharacterString"):
    node = add(parent, prefix, name)
    add(node, "gco", kind).text = str(content)
    return node


def code(parent, prefix, name, code_prefix, code_name, content):
    node = add(parent, prefix, name)
    item = add(node, code_prefix, code_name)
    item.set("codeList", CODELIST + code_name)
    item.set("codeListValue", str(content))
    item.text = str(content)
    return node


def one(parent, path):
    matches = parent.xpath(path, namespaces=NS)
    if len(matches) > 1:
        raise ValueError("Elemento ISO duplicado: " + path)
    return matches[0] if matches else None


def text(parent, path):
    found = one(parent, path)
    return found.text.strip() if found is not None and found.text else None


def texts(parent, path):
    return [item.text.strip() for item in parent.xpath(path, namespaces=NS) if item.text]


def coded(parent, path):
    item = one(parent, path)
    return (item.get("codeListValue") or item.text) if item is not None else None


def _object(parent, prop_prefix, prop_name, class_prefix, class_name):
    return add(add(parent, prop_prefix, prop_name), class_prefix, class_name)


def write_identifier(parent, prefix, name, data):
    node = _object(parent, prefix, name, "mcc", "MD_Identifier")
    for key in ("code", "codeSpace", "description"):
        if data.get(key):
            value(node, "mcc", key, data[key])
    return node


def read_identifier(node):
    return {key: item for key in ("code", "codeSpace", "description")
            if (item := text(node, "./mcc:%s/gco:CharacterString" % key)) is not None}


def write_locale(parent, prefix, name, data):
    node = _object(parent, prefix, name, "lan", "PT_Locale")
    for key, class_name in (("language", "LanguageCode"), ("country", "CountryCode"),
                            ("characterEncoding", "MD_CharacterSetCode")):
        if data.get(key):
            code(node, "lan", key, "lan", class_name, data[key])
    return node


def read_locale(node):
    return {key: item for key, class_name in (("language", "LanguageCode"),
                                               ("country", "CountryCode"),
                                               ("characterEncoding", "MD_CharacterSetCode"))
            if (item := coded(node, "./lan:%s/lan:%s" % (key, class_name))) is not None}


def write_online(parent, prefix, name, data):
    node = _object(parent, prefix, name, "cit", "CI_OnlineResource")
    for key in ("linkage", "name"):
        if data.get(key):
            value(node, "cit", key, data[key])
    if data.get("function"):
        code(node, "cit", "function", "cit", "CI_OnLineFunctionCode", data["function"])
    return node


def read_online(node):
    result = {key: item for key in ("linkage", "name")
              if (item := text(node, "./cit:%s/gco:CharacterString" % key)) is not None}
    function = coded(node, "./cit:function/cit:CI_OnLineFunctionCode")
    if function:
        result["function"] = function
    return result


def _write_address(parent, data):
    node = _object(parent, "cit", "address", "cit", "CI_Address")
    for key in ("deliveryPoint", "city", "administrativeArea", "postalCode", "country", "electronicMailAddress"):
        contents = data.get(key, [])
        for content in contents if isinstance(contents, list) else [contents]:
            if content:
                value(node, "cit", key, content)


def _read_address(node):
    result = {}
    for key in ("deliveryPoint", "city", "administrativeArea", "postalCode", "country", "electronicMailAddress"):
        found = texts(node, "./cit:%s/gco:CharacterString" % key)
        if found:
            result[key] = found if key in ("deliveryPoint", "electronicMailAddress") else found[0]
    return result


def _write_contact(parent, data):
    node = _object(parent, "cit", "contactInfo", "cit", "CI_Contact")
    for number in data.get("phone", []):
        value(_object(node, "cit", "phone", "cit", "CI_Telephone"), "cit", "number", number)
    for address in data.get("address", []):
        _write_address(node, address)
    for online in data.get("onlineResource", []):
        write_online(node, "cit", "onlineResource", online)


def _read_contact(node):
    result = {}
    phones = texts(node, "./cit:phone/cit:CI_Telephone/cit:number/gco:CharacterString")
    addresses = [_read_address(item) for item in node.xpath("./cit:address/cit:CI_Address", namespaces=NS)]
    online = [read_online(item) for item in node.xpath("./cit:onlineResource/cit:CI_OnlineResource", namespaces=NS)]
    if phones:
        result["phone"] = phones
    if addresses:
        result["address"] = addresses
    if online:
        result["onlineResource"] = online
    return result


def write_responsibility(parent, prefix, name, data):
    node = _object(parent, prefix, name, "cit", "CI_Responsibility")
    code(node, "cit", "role", "cit", "CI_RoleCode", data["role"])
    for party in data["party"]:
        kind = "CI_Individual" if party.get("partyType") == "individual" else "CI_Organisation"
        item = _object(node, "cit", "party", "cit", kind)
        if party.get("name"):
            value(item, "cit", "name", party["name"])
        for contact in party.get("contactInfo", []):
            _write_contact(item, contact)
    return node


def read_responsibility(node):
    result = {"role": coded(node, "./cit:role/cit:CI_RoleCode"), "party": []}
    for wrapper in node.xpath("./cit:party", namespaces=NS):
        if len(wrapper) != 1:
            raise ValueError("cit:party inválido")
        item = wrapper[0]
        party = {"partyType": "individual" if item.tag == q("cit", "CI_Individual") else "organisation"}
        name = text(item, "./cit:name/gco:CharacterString")
        if name:
            party["name"] = name
        contacts = [_read_contact(c) for c in item.xpath("./cit:contactInfo/cit:CI_Contact", namespaces=NS)]
        if contacts:
            party["contactInfo"] = contacts
        result["party"].append(party)
    return result


def write_ci_date(parent, prefix, name, data):
    node = _object(parent, prefix, name, "cit", "CI_Date")
    datum = data["date"]
    value(node, "cit", "date", datum, "DateTime" if "T" in str(datum) else "Date")
    code(node, "cit", "dateType", "cit", "CI_DateTypeCode", data["dateType"])
    return node


def read_ci_date(node):
    datum = text(node, "./cit:date/gco:DateTime") or text(node, "./cit:date/gco:Date")
    return {"date": datum, "dateType": coded(node, "./cit:dateType/cit:CI_DateTypeCode")}


def write_citation(parent, prefix, name, data):
    node = _object(parent, prefix, name, "cit", "CI_Citation")
    value(node, "cit", "title", data["title"])
    for datum in data.get("date", []):
        write_ci_date(node, "cit", "date", datum)
    if data.get("edition"):
        value(node, "cit", "edition", data["edition"])
    for item in data.get("identifier", []):
        write_identifier(node, "cit", "identifier", item)
    for item in data.get("citedResponsibleParty", []):
        write_responsibility(node, "cit", "citedResponsibleParty", item)
    if data.get("series"):
        series = _object(node, "cit", "series", "cit", "CI_Series")
        value(series, "cit", "name", data["series"]["name"])
    for key in ("ISBN", "ISSN"):
        if data.get(key):
            value(node, "cit", key, data[key])
    for item in data.get("onlineResource", []):
        write_online(node, "cit", "onlineResource", item)
    return node


def read_citation(node):
    result = {"title": text(node, "./cit:title/gco:CharacterString")}
    for key in ("date", "identifier", "citedResponsibleParty", "onlineResource"):
        path, reader = {
            "date": ("./cit:date/cit:CI_Date", read_ci_date),
            "identifier": ("./cit:identifier/mcc:MD_Identifier", read_identifier),
            "citedResponsibleParty": ("./cit:citedResponsibleParty/cit:CI_Responsibility", read_responsibility),
            "onlineResource": ("./cit:onlineResource/cit:CI_OnlineResource", read_online),
        }[key]
        items = [reader(item) for item in node.xpath(path, namespaces=NS)]
        if items:
            result[key] = items
    for key in ("edition", "ISBN", "ISSN"):
        item = text(node, "./cit:%s/gco:CharacterString" % key)
        if item:
            result[key] = item
    series = one(node, "./cit:series/cit:CI_Series")
    if series is not None:
        result["series"] = {"name": text(series, "./cit:name/gco:CharacterString")}
    return result


def write_constraints(parent, prefix, name, data):
    kind = data["constraintType"]
    class_name = {"general": "MD_Constraints", "legal": "MD_LegalConstraints",
                  "security": "MD_SecurityConstraints"}[kind]
    node = _object(parent, prefix, name, "mco", class_name)
    for item in data.get("useLimitation", []):
        value(node, "mco", "useLimitation", item)
    for item in data.get("reference", []):
        write_citation(node, "mco", "reference", item)
    if kind == "legal":
        for key in ("accessConstraints", "useConstraints"):
            for item in data.get(key, []):
                code(node, "mco", key, "mco", "MD_RestrictionCode", item)
    if kind == "security" and data.get("classification"):
        code(node, "mco", "classification", "mco", "MD_ClassificationCode", data["classification"])
    return node


def read_constraints(node):
    kind = {q("mco", "MD_Constraints"): "general", q("mco", "MD_LegalConstraints"): "legal",
            q("mco", "MD_SecurityConstraints"): "security"}.get(node.tag)
    if kind is None:
        raise ValueError("Tipo de restrição ISO desconhecido")
    result = {"constraintType": kind}
    limitations = texts(node, "./mco:useLimitation/gco:CharacterString")
    if limitations:
        result["useLimitation"] = limitations
    refs = [read_citation(item) for item in node.xpath("./mco:reference/cit:CI_Citation", namespaces=NS)]
    if refs:
        result["reference"] = refs
    for key in ("accessConstraints", "useConstraints"):
        items = [item.get("codeListValue") or item.text
                 for item in node.xpath("./mco:%s/mco:MD_RestrictionCode" % key, namespaces=NS)]
        if items:
            result[key] = items
    classification = coded(node, "./mco:classification/mco:MD_ClassificationCode")
    if classification:
        result["classification"] = classification
    return result


def read_mgb_standard(root, identification, citation, *, native_credit=False):
    """Read MGB values represented by standard ISO 19115-3 elements."""
    result = {}
    singular = (
        ("mgb_metadata_identifier", root, "./mdb:metadataIdentifier/mcc:MD_Identifier", read_identifier),
        ("mgb_metadata_default_locale", root, "./mdb:defaultLocale/lan:PT_Locale", read_locale),
        ("mgb_parent_metadata", root, "./mdb:parentMetadata/cit:CI_Citation", read_citation),
        ("mgb_citation_series", citation, "./cit:series/cit:CI_Series", lambda node: {
            "name": text(node, "./cit:name/gco:CharacterString")
        }),
        ("mgb_resource_locale", identification, "./mri:defaultLocale/lan:PT_Locale", read_locale),
    )
    for key, parent, path, reader in singular:
        node = one(parent, path)
        if node is not None:
            result[key] = reader(node)
    plural = (
        ("mgb_metadata_contact", root, "./mdb:contact/cit:CI_Responsibility", read_responsibility),
        ("mgb_metadata_date_info", root, "./mdb:dateInfo/cit:CI_Date", read_ci_date),
        ("mgb_metadata_standard", root, "./mdb:metadataStandard/cit:CI_Citation", read_citation),
        ("mgb_metadata_profile", root, "./mdb:metadataProfile/cit:CI_Citation", read_citation),
        ("mgb_metadata_linkage", root, "./mdb:metadataLinkage/cit:CI_OnlineResource", read_online),
        ("mgb_point_of_contact", identification, "./mri:pointOfContact/cit:CI_Responsibility", read_responsibility),
        ("mgb_citation_identifier", citation, "./cit:identifier/mcc:MD_Identifier", read_identifier),
        ("mgb_citation_responsible_party", citation, "./cit:citedResponsibleParty/cit:CI_Responsibility", read_responsibility),
        ("mgb_citation_online_resource", citation, "./cit:onlineResource/cit:CI_OnlineResource", read_online),
    )
    for key, parent, path, reader in plural:
        items = [reader(node) for node in parent.xpath(path, namespaces=NS)]
        if items:
            result[key] = items
    scopes = [node.get("codeListValue") or node.text for node in root.xpath(
        "./mdb:metadataScope/mdb:MD_MetadataScope/mdb:resourceScope/mcc:MD_ScopeCode", namespaces=NS
    )]
    if scopes:
        result["mgb_metadata_scope"] = [{"resourceScope": item} for item in scopes]
    statuses = [node.get("codeListValue") or node.text for node in identification.xpath(
        "./mri:status/mcc:MD_ProgressCode", namespaces=NS
    )]
    if statuses:
        result["mgb_status"] = statuses
    credits = texts(identification, "./mri:credit/gco:CharacterString")
    if native_credit:
        credits = credits[1:]
    if credits:
        result["mgb_credit"] = credits
    for key, prop in (("mgb_citation_isbn", "ISBN"), ("mgb_citation_issn", "ISSN")):
        found = text(citation, "./cit:%s/gco:CharacterString" % prop)
        if found:
            result[key] = found
    for key, parent, path in (
        ("mgb_metadata_constraints", root, "./mdb:metadataConstraints"),
        ("mgb_resource_constraints", identification, "./mri:resourceConstraints"),
    ):
        items = []
        for prop in parent.xpath(path, namespaces=NS):
            if len(prop) != 1:
                raise ValueError("Restrição ISO inválida: " + key)
            items.append(read_constraints(prop[0]))
        if items:
            result[key] = items
    from .xml_iso_resources import (
        read_associated, read_extent, read_graphic, read_maintenance, read_resolution, read_usage,
    )

    result.update(read_extent(identification))
    for key, reader in (
        ("mgb_spatial_resolution", read_resolution),
        ("mgb_resource_maintenance", read_maintenance),
        ("mgb_graphic_overview", read_graphic),
        ("mgb_resource_specific_usage", read_usage),
        ("mgb_associated_resource", read_associated),
    ):
        items = reader(identification)
        if items:
            result[key] = items
    docs = [read_citation(node) for node in identification.xpath(
        "./mri:additionalDocumentation/cit:CI_Citation", namespaces=NS
    )]
    if docs:
        result["mgb_additional_documentation"] = docs
    from .xml_iso_technical import (
        read_distribution, read_lineage, read_portrayal, read_reference_systems,
    )
    for key, reader in (
        ("mgb_reference_system", read_reference_systems),
        ("mgb_distribution", read_distribution),
        ("mgb_lineage", read_lineage),
        ("mgb_portrayal_catalogue", read_portrayal),
    ):
        items = reader(root)
        if items:
            result[key] = items
    from .xml_iso_special import read_content, read_quality, read_spatial
    for key, reader in (("mgb_spatial_representation", read_spatial),
                        ("mgb_content_info", read_content), ("mgb_data_quality", read_quality)):
        items = reader(root)
        if items:
            result[key] = items
    return result
