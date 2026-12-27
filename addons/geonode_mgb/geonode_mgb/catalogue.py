"""ISO 19139 catalogue integration for the MGB 2.0 sparse fields."""
from __future__ import annotations

import base64
import json
from typing import Iterable, Mapping

from lxml import etree

GMD = "http://www.isotc211.org/2005/gmd"
GCO = "http://www.isotc211.org/2005/gco"
MGB = "https://dados.gov.br/perfil/mgb/2.0"
NS = {"gmd": GMD, "gco": GCO, "mgb": MGB}


def _replace_text(parent, path, value):
    for node in parent.xpath(path, namespaces=NS):
        node.text = str(value)
    return bool(parent.xpath(path, namespaces=NS))


def _remove_marked(root):
    for node in root.xpath(".//mgb:MGB2Metadata", namespaces=NS):
        node.getparent().remove(node)


def _first_lineage(items: Iterable[Mapping]) -> str:
    for item in items:
        if not isinstance(item, Mapping):
            continue
        statement = item.get("statement")
        if statement:
            return str(statement)
        for step in item.get("processStep", []) or []:
            if isinstance(step, Mapping) and step.get("description"):
                return str(step["description"])
    return ""


def _resolution(fields):
    for item in fields.get("mgb_spatial_resolution", []) or []:
        equivalent = item.get("equivalentScale") if isinstance(item, Mapping) else None
        if isinstance(equivalent, Mapping) and equivalent.get("denominator"):
            return "scale", str(equivalent["denominator"])
        distance = item.get("distance") if isinstance(item, Mapping) else None
        if isinstance(distance, Mapping) and distance.get("value"):
            return "distance", str(distance["value"])
    return None


def patch_metadata_xml(xml_text: str, fields: Mapping) -> str:
    """Patch ISO 19139 XML without changing fields that GeoNode did not export."""
    if not xml_text:
        return xml_text
    try:
        root = etree.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except (etree.XMLSyntaxError, ValueError):
        return xml_text
    if root.tag != "{%s}MD_Metadata" % GMD:
        return xml_text

    _replace_text(root, "./gmd:metadataStandardName/gco:CharacterString", "Perfil MGB")
    _replace_text(root, "./gmd:metadataStandardVersion/gco:CharacterString", "2.0")

    for language in root.xpath("./gmd:language/gmd:LanguageCode", namespaces=NS):
        language.set("codeList", "http://www.loc.gov/standards/iso639-2/")
        language.set("codeListValue", "por")
        language.text = "por"

    statuses = fields.get("mgb_status") or []
    status = statuses[0] if statuses else None
    if status:
        for code in root.xpath(".//gmd:identificationInfo/gmd:MD_DataIdentification/gmd:status/gmd:MD_ProgressCode",
                               namespaces=NS):
            code.set("codeListValue", str(status))
            code.text = str(status)

    lineage = _first_lineage(fields.get("mgb_lineage", []) or [])
    if lineage:
        for statement in root.xpath(
            ".//gmd:dataQualityInfo/gmd:DQ_DataQuality/gmd:lineage/gmd:LI_Lineage/gmd:statement/gco:CharacterString",
            namespaces=NS,
        ):
            statement.text = lineage

    resolution = _resolution(fields)
    if resolution:
        kind, value = resolution
        if kind == "scale":
            identification = root.xpath(
                "./gmd:identificationInfo/gmd:MD_DataIdentification", namespaces=NS
            )
            if identification:
                existing = identification[0].xpath(
                    "./gmd:spatialResolution/gmd:MD_Resolution/gmd:equivalentScale/gmd:MD_RepresentativeFraction/gmd:denominator/gco:Integer",
                    namespaces=NS,
                )
                if existing:
                    existing[0].text = value

    references = fields.get("mgb_reference_system") or []
    if references:
        for reference in root.xpath("./gmd:referenceSystemInfo/gmd:MD_ReferenceSystem/gmd:referenceSystemIdentifier/gmd:RS_Identifier",
                                    namespaces=NS):
            item = references[0]
            code = item.get("code") if isinstance(item, Mapping) else None
            code_space = item.get("codeSpace") if isinstance(item, Mapping) else None
            code_nodes = reference.xpath("./gmd:code/gco:CharacterString", namespaces=NS)
            if code and code_nodes:
                code_nodes[0].text = str(code)
            if code_space:
                space_nodes = reference.xpath("./gmd:codeSpace/gco:CharacterString", namespaces=NS)
                if space_nodes:
                    space_nodes[0].text = str(code_space)

    _remove_marked(root)
    if fields:
        payload = base64.b64encode(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        marker = etree.Element("{%s}MGB2Metadata" % MGB)
        marker.set("profile", "MGB 2.0")
        marker.text = "MGB2-JSON-v2:" + payload.decode("ascii")
        root.append(marker)

    return etree.tostring(root, encoding="unicode", xml_declaration=False)
