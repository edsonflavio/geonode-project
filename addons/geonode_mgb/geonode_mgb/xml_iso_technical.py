"""Technical MGB metadata represented in ISO 19115-3 modules."""

from __future__ import annotations

from .xml_iso_objects import (
    NS, add, code, one, q, read_citation, read_identifier, read_online,
    read_responsibility, text, value, write_citation, write_identifier,
    write_online, write_responsibility,
)

NS.update({name: "http://standards.iso.org/iso/19115/-3/%s/1.0" % name
           for name in ("mrd", "mrl", "mpc", "mrs", "gmw")})
NS["gml"] = "http://www.opengis.net/gml/3.2"


def _object(parent, prop_prefix, prop_name, class_prefix, class_name):
    return add(add(parent, prop_prefix, prop_name), class_prefix, class_name)


def write_reference_systems(root, items):
    for item in items:
        node = _object(root, "mdb", "referenceSystemInfo", "mrs", "MD_ReferenceSystem")
        write_identifier(node, "mrs", "referenceSystemIdentifier", item)


def read_reference_systems(root):
    return [read_identifier(item) for item in root.xpath(
        "./mdb:referenceSystemInfo/mrs:MD_ReferenceSystem/mrs:referenceSystemIdentifier/mcc:MD_Identifier",
        namespaces=NS,
    )]


def write_portrayal(root, items):
    for item in items:
        node = _object(root, "mdb", "portrayalCatalogueInfo", "mpc", "MD_PortrayalCatalogueReference")
        write_citation(node, "mpc", "portrayalCatalogueCitation", item)


def read_portrayal(root):
    return [read_citation(item) for item in root.xpath(
        "./mdb:portrayalCatalogueInfo/mpc:MD_PortrayalCatalogueReference/"
        "mpc:portrayalCatalogueCitation/cit:CI_Citation", namespaces=NS,
    )]


def write_distribution(root, items):
    for item in items:
        node = _object(root, "mdb", "distributionInfo", "mrd", "MD_Distribution")
        if item.get("description"):
            value(node, "mrd", "description", item["description"])
        for fmt in item.get("distributionFormat", []):
            fmt_node = _object(node, "mrd", "distributionFormat", "mrd", "MD_Format")
            write_citation(fmt_node, "mrd", "formatSpecificationCitation", fmt["formatSpecificationCitation"])
        for distributor in item.get("distributor", []):
            distributor_node = _object(node, "mrd", "distributor", "mrd", "MD_Distributor")
            write_responsibility(distributor_node, "mrd", "distributorContact", distributor["distributorContact"])
        for transfer in item.get("transferOptions", []):
            transfer_node = _object(node, "mrd", "transferOptions", "mrd", "MD_DigitalTransferOptions")
            if "transferSize" in transfer:
                value(transfer_node, "mrd", "transferSize", transfer["transferSize"], "Real")
            for online in transfer.get("onLine", []):
                write_online(transfer_node, "mrd", "onLine", online)
            for offline in transfer.get("offLine", []):
                medium = _object(transfer_node, "mrd", "offLine", "mrd", "MD_Medium")
                write_citation(medium, "mrd", "name", offline["name"])


def read_distribution(root):
    result = []
    for node in root.xpath("./mdb:distributionInfo/mrd:MD_Distribution", namespaces=NS):
        item = {}
        desc = text(node, "./mrd:description/gco:CharacterString")
        if desc:
            item["description"] = desc
        formats = []
        for fmt in node.xpath("./mrd:distributionFormat/mrd:MD_Format", namespaces=NS):
            citation = one(fmt, "./mrd:formatSpecificationCitation/cit:CI_Citation")
            formats.append({"formatSpecificationCitation": read_citation(citation)})
        if formats:
            item["distributionFormat"] = formats
        distributors = []
        for distributor in node.xpath("./mrd:distributor/mrd:MD_Distributor", namespaces=NS):
            responsibility = one(distributor, "./mrd:distributorContact/cit:CI_Responsibility")
            distributors.append({"distributorContact": read_responsibility(responsibility)})
        if distributors:
            item["distributor"] = distributors
        transfers = []
        for transfer in node.xpath("./mrd:transferOptions/mrd:MD_DigitalTransferOptions", namespaces=NS):
            data = {}
            size = text(transfer, "./mrd:transferSize/gco:Real")
            if size:
                data["transferSize"] = float(size)
            online = [read_online(n) for n in transfer.xpath("./mrd:onLine/cit:CI_OnlineResource", namespaces=NS)]
            if online:
                data["onLine"] = online
            offline = []
            for medium in transfer.xpath("./mrd:offLine/mrd:MD_Medium", namespaces=NS):
                citation = one(medium, "./mrd:name/cit:CI_Citation")
                offline.append({"name": read_citation(citation)})
            if offline:
                data["offLine"] = offline
            transfers.append(data)
        if transfers:
            item["transferOptions"] = transfers
        result.append(item)
    return result


def _write_scope(parent, prefix, name, scope):
    node = _object(parent, prefix, name, "mcc", "MD_Scope")
    code(node, "mcc", "level", "mcc", "MD_ScopeCode", scope["level"])
    return node


def _read_scope(node):
    code_node = one(node, "./mcc:level/mcc:MD_ScopeCode")
    return {"level": code_node.get("codeListValue") or code_node.text}


def _write_source(parent, data):
    node = _object(parent, "mrl", "source", "mrl", "LI_Source")
    write_citation(node, "mrl", "sourceCitation", data["sourceCitation"])


def _read_source(node):
    citation = one(node, "./mrl:sourceCitation/cit:CI_Citation")
    return {"sourceCitation": read_citation(citation)}


def _write_time(parent, data):
    wrapper = add(parent, "mrl", "stepDateTime")
    sequence = len(wrapper.getroottree().xpath("//*[@gml:id]", namespaces=NS)) + 1
    if data.get("instant"):
        node = add(wrapper, "gml", "TimeInstant")
        node.set(q("gml", "id"), "mgb-step-time-%s" % sequence)
        add(node, "gml", "timePosition").text = data["instant"]
    else:
        node = add(wrapper, "gml", "TimePeriod")
        node.set(q("gml", "id"), "mgb-step-time-%s" % sequence)
        add(node, "gml", "beginPosition").text = data["begin"]
        add(node, "gml", "endPosition").text = data["end"]


def _read_time(node):
    instant = text(node, "./gml:TimeInstant/gml:timePosition")
    if instant:
        return {"instant": instant}
    begin = text(node, "./gml:TimePeriod/gml:beginPosition")
    end = text(node, "./gml:TimePeriod/gml:endPosition")
    if begin and end:
        return {"begin": begin, "end": end}
    raise ValueError("Instante/período ISO sem mapeamento")


def write_lineage(root, items):
    for item in items:
        node = _object(root, "mdb", "resourceLineage", "mrl", "LI_Lineage")
        if item.get("statement"):
            value(node, "mrl", "statement", item["statement"])
        if item.get("scope"):
            _write_scope(node, "mrl", "scope", item["scope"])
        for source in item.get("source", []):
            _write_source(node, source)
        for step in item.get("processStep", []):
            step_node = _object(node, "mrl", "processStep", "mrl", "LI_ProcessStep")
            value(step_node, "mrl", "description", step["description"])
            if step.get("stepDateTime"):
                _write_time(step_node, step["stepDateTime"])
            for processor in step.get("processor", []):
                write_responsibility(step_node, "mrl", "processor", processor)
            for citation in step.get("reference", []):
                write_citation(step_node, "mrl", "reference", citation)
            for source in step.get("source", []):
                _write_source(step_node, source)


def read_lineage(root):
    result = []
    for node in root.xpath("./mdb:resourceLineage/mrl:LI_Lineage", namespaces=NS):
        item = {}
        statement = text(node, "./mrl:statement/gco:CharacterString")
        if statement:
            item["statement"] = statement
        scope = one(node, "./mrl:scope/mcc:MD_Scope")
        if scope is not None:
            item["scope"] = _read_scope(scope)
        sources = [_read_source(s) for s in node.xpath("./mrl:source/mrl:LI_Source", namespaces=NS)]
        if sources:
            item["source"] = sources
        steps = []
        for step in node.xpath("./mrl:processStep/mrl:LI_ProcessStep", namespaces=NS):
            data = {"description": text(step, "./mrl:description/gco:CharacterString")}
            time = one(step, "./mrl:stepDateTime")
            if time is not None:
                data["stepDateTime"] = _read_time(time)
            processors = [read_responsibility(p) for p in step.xpath("./mrl:processor/cit:CI_Responsibility", namespaces=NS)]
            references = [read_citation(c) for c in step.xpath("./mrl:reference/cit:CI_Citation", namespaces=NS)]
            sources = [_read_source(s) for s in step.xpath("./mrl:source/mrl:LI_Source", namespaces=NS)]
            if processors:
                data["processor"] = processors
            if references:
                data["reference"] = references
            if sources:
                data["source"] = sources
            steps.append(data)
        if steps:
            item["processStep"] = steps
        result.append(item)
    return result
