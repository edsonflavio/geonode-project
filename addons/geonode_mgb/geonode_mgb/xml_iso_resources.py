"""Resource-level ISO 19115-3 bindings for the MGB editor fields."""

from __future__ import annotations

from .xml_iso_objects import (
    NS, add, code, one, q, read_citation, read_ci_date, read_identifier,
    read_online, read_responsibility, text, texts, value, write_citation,
    write_ci_date, write_identifier, write_online,
)

NS.update({name: "http://standards.iso.org/iso/19115/-3/%s/1.0" % name
           for name in ("mmi", "mrs", "msr", "mrc", "mrd", "mrl", "mpc")})


def _object(parent, prop_prefix, prop_name, class_prefix, class_name):
    return add(add(parent, prop_prefix, prop_name), class_prefix, class_name)


def _items(parent, path, reader):
    return [reader(node) for node in parent.xpath(path, namespaces=NS)]


def write_extent(parent, mgb):
    description = mgb.get("mgb_extent_description")
    geographic = mgb.get("mgb_extent_geographic", [])
    vertical = mgb.get("mgb_extent_vertical", [])
    if not (description or geographic or vertical):
        return
    extent = _object(parent, "mri", "extent", "gex", "EX_Extent")
    if description:
        value(extent, "gex", "description", description)
    for item in geographic:
        kind = item["elementType"]
        if kind == "boundingBox":
            node = _object(extent, "gex", "geographicElement", "gex", "EX_GeographicBoundingBox")
            for key in ("westBoundLongitude", "eastBoundLongitude", "southBoundLatitude", "northBoundLatitude"):
                value(node, "gex", key, item[key], "Decimal")
        elif kind == "geographicDescription":
            node = _object(extent, "gex", "geographicElement", "gex", "EX_GeographicDescription")
            write_identifier(node, "gex", "geographicIdentifier", item["geographicIdentifier"])
        else:
            # A WKT/GML string needs a geometry parser before it can become a
            # gmw:GM_Object. The original value remains in the auxiliary record.
            continue
    for item in vertical:
        node = _object(extent, "gex", "verticalElement", "gex", "EX_VerticalExtent")
        value(node, "gex", "minimumValue", item["minimumValue"], "Real")
        value(node, "gex", "maximumValue", item["maximumValue"], "Real")
        ref = _object(node, "gex", "verticalCRSId", "mrs", "MD_ReferenceSystem")
        write_identifier(ref, "mrs", "referenceSystemIdentifier", item["verticalCRSId"])


def read_extent(identification):
    descriptions = []
    geographic = []
    vertical = []
    for extent in identification.xpath("./mri:extent/gex:EX_Extent", namespaces=NS):
        descriptions.extend(texts(extent, "./gex:description/gco:CharacterString"))
        for node in extent.xpath("./gex:geographicElement/*", namespaces=NS):
            if node.tag == q("gex", "EX_GeographicBoundingBox"):
                item = {"elementType": "boundingBox"}
                for key in ("westBoundLongitude", "eastBoundLongitude", "southBoundLatitude", "northBoundLatitude"):
                    raw = text(node, "./gex:%s/gco:Decimal" % key)
                    item[key] = float(raw) if raw is not None else None
                geographic.append(item)
            elif node.tag == q("gex", "EX_GeographicDescription"):
                identifier = one(node, "./gex:geographicIdentifier/mcc:MD_Identifier")
                geographic.append({"elementType": "geographicDescription",
                                   "geographicIdentifier": read_identifier(identifier)})
            else:
                raise ValueError("Extensão geográfica ISO sem mapeamento: " + node.tag)
        for node in extent.xpath("./gex:verticalElement/gex:EX_VerticalExtent", namespaces=NS):
            identifier = one(node, "./gex:verticalCRSId/mrs:MD_ReferenceSystem/mrs:referenceSystemIdentifier/mcc:MD_Identifier")
            vertical.append({
                "minimumValue": float(text(node, "./gex:minimumValue/gco:Real")),
                "maximumValue": float(text(node, "./gex:maximumValue/gco:Real")),
                "verticalCRSId": read_identifier(identifier),
            })
    result = {}
    if descriptions:
        if len(descriptions) != 1:
            raise ValueError("Descrição de extensão ISO ambígua")
        result["mgb_extent_description"] = descriptions[0]
    if geographic:
        result["mgb_extent_geographic"] = geographic
    if vertical:
        result["mgb_extent_vertical"] = vertical
    return result


def write_resolution(parent, items):
    for item in items:
        for key in ("equivalentScale", "distance", "vertical", "angularDistance"):
            if key not in item:
                continue
            node = _object(parent, "mri", "spatialResolution", "mri", "MD_Resolution")
            if key == "equivalentScale":
                frac = _object(node, "mri", key, "mri", "MD_RepresentativeFraction")
                value(frac, "mri", "denominator", item[key]["denominator"], "Integer")
            else:
                prop = add(node, "mri", key)
                tag = "Angle" if key == "angularDistance" else "Distance"
                measure = add(prop, "gco", tag)
                measure.set("uom", str(item[key]["uom"]))
                measure.text = str(item[key]["value"])


def read_resolution(identification):
    result = []
    for node in identification.xpath("./mri:spatialResolution/mri:MD_Resolution", namespaces=NS):
        frac = text(node, "./mri:equivalentScale/mri:MD_RepresentativeFraction/mri:denominator/gco:Integer")
        if frac is not None:
            result.append({"equivalentScale": {"denominator": int(frac)}})
            continue
        for key in ("distance", "vertical", "angularDistance"):
            tag = "Angle" if key == "angularDistance" else "Distance"
            item = one(node, "./mri:%s/gco:%s" % (key, tag))
            if item is not None:
                result.append({key: {"value": float(item.text), "uom": item.get("uom")}})
                break
    return result


def write_maintenance(parent, items):
    for item in items:
        node = _object(parent, "mri", "resourceMaintenance", "mmi", "MD_MaintenanceInformation")
        code(node, "mmi", "maintenanceAndUpdateFrequency", "mmi", "MD_MaintenanceFrequencyCode",
             item["maintenanceAndUpdateFrequency"])
        for date_info in item.get("maintenanceDate", []):
            write_ci_date(node, "mmi", "maintenanceDate", date_info)
        # Nested scope extents/descriptions require additional bindings.
        for scope in item.get("maintenanceScope", []):
            scope_node = _object(node, "mmi", "maintenanceScope", "mcc", "MD_Scope")
            code(scope_node, "mcc", "level", "mcc", "MD_ScopeCode", scope["level"])


def read_maintenance(identification):
    result = []
    for node in identification.xpath("./mri:resourceMaintenance/mmi:MD_MaintenanceInformation", namespaces=NS):
        item = {"maintenanceAndUpdateFrequency": one(node, "./mmi:maintenanceAndUpdateFrequency/mmi:MD_MaintenanceFrequencyCode").get("codeListValue")}
        dates = _items(node, "./mmi:maintenanceDate/cit:CI_Date", read_ci_date)
        scopes = [{"level": code_node.get("codeListValue") or code_node.text} for code_node in node.xpath(
            "./mmi:maintenanceScope/mcc:MD_Scope/mcc:level/mcc:MD_ScopeCode", namespaces=NS
        )]
        if dates:
            item["maintenanceDate"] = dates
        if scopes:
            item["maintenanceScope"] = scopes
        result.append(item)
    return result


def write_graphic(parent, items):
    for item in items:
        node = _object(parent, "mri", "graphicOverview", "mcc", "MD_BrowseGraphic")
        value(node, "mcc", "fileName", item["fileName"])
        for online in item.get("linkage", []):
            write_online(node, "mcc", "linkage", online)


def read_graphic(identification):
    result = []
    for node in identification.xpath("./mri:graphicOverview/mcc:MD_BrowseGraphic", namespaces=NS):
        item = {"fileName": text(node, "./mcc:fileName/gco:CharacterString")}
        links = _items(node, "./mcc:linkage/cit:CI_OnlineResource", read_online)
        if links:
            item["linkage"] = links
        result.append(item)
    return result


def write_usage(parent, items):
    for item in items:
        node = _object(parent, "mri", "resourceSpecificUsage", "mri", "MD_Usage")
        value(node, "mri", "specificUsage", item["specificUsage"])
        for citation in item.get("additionalDocumentation", []):
            write_citation(node, "mri", "additionalDocumentation", citation)


def read_usage(identification):
    result = []
    for node in identification.xpath("./mri:resourceSpecificUsage/mri:MD_Usage", namespaces=NS):
        item = {"specificUsage": text(node, "./mri:specificUsage/gco:CharacterString")}
        docs = _items(node, "./mri:additionalDocumentation/cit:CI_Citation", read_citation)
        if docs:
            item["additionalDocumentation"] = docs
        result.append(item)
    return result


def write_associated(parent, items):
    for item in items:
        node = _object(parent, "mri", "associatedResource", "mri", "MD_AssociatedResource")
        write_citation(node, "mri", "name", item["name"])
        code(node, "mri", "associationType", "mri", "DS_AssociationTypeCode", item["associationType"])


def read_associated(identification):
    result = []
    for node in identification.xpath("./mri:associatedResource/mri:MD_AssociatedResource", namespaces=NS):
        citation = one(node, "./mri:name/cit:CI_Citation")
        association = one(node, "./mri:associationType/mri:DS_AssociationTypeCode")
        result.append({"name": read_citation(citation),
                       "associationType": association.get("codeListValue") or association.text})
    return result
