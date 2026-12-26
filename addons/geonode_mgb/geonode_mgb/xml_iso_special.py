"""ISO bindings for spatial representation, content, quality and services."""

from __future__ import annotations

from lxml import etree

from .xml_iso_objects import (
    NS, add, code, one, q, read_citation, read_identifier, read_online,
    text, value, write_citation, write_identifier, write_online,
)

NS.update({name: "http://standards.iso.org/iso/19115/-3/%s/1.0" % name
           for name in ("msr", "mrc")})
NS["srv"] = "http://standards.iso.org/iso/19115/-3/srv/2.0"
NS["mdq"] = "http://standards.iso.org/iso/19157/-2/mdq/1.0"


def _object(parent, prop_prefix, prop_name, class_prefix, class_name):
    return add(add(parent, prop_prefix, prop_name), class_prefix, class_name)


def _bool(value):
    return "true" if value else "false"


def _read_bool(value):
    return value.lower() == "true" if value is not None else None


def write_spatial(root, items):
    for item in items:
        kind = item["representationKind"]
        if kind == "vector":
            node = _object(root, "mdb", "spatialRepresentationInfo", "msr", "MD_VectorSpatialRepresentation")
            if item.get("topologyLevel"):
                code(node, "msr", "topologyLevel", "msr", "MD_TopologyLevelCode", item["topologyLevel"])
            for shape in item.get("geometricObjects", []):
                obj = _object(node, "msr", "geometricObjects", "msr", "MD_GeometricObjects")
                code(obj, "msr", "geometricObjectType", "msr", "MD_GeometricObjectTypeCode",
                     shape["geometricObjectType"])
                if "geometricObjectCount" in shape:
                    value(obj, "msr", "geometricObjectCount", shape["geometricObjectCount"], "Integer")
        else:
            mandatory = ("numberOfDimensions", "cellGeometry", "transformationParameterAvailability")
            if any(key not in item for key in mandatory):
                continue  # exact MGB object remains in the auxiliary record
            node = _object(root, "mdb", "spatialRepresentationInfo", "msr", "MD_GridSpatialRepresentation")
            value(node, "msr", "numberOfDimensions", item["numberOfDimensions"], "Integer")
            for dimension in item.get("axisDimensionProperties", []):
                axis = _object(node, "msr", "axisDimensionProperties", "msr", "MD_Dimension")
                code(axis, "msr", "dimensionName", "msr", "MD_DimensionNameTypeCode",
                     dimension["dimensionName"])
                value(axis, "msr", "dimensionSize", dimension["dimensionSize"], "Integer")
                if dimension.get("resolution"):
                    measure = add(add(axis, "msr", "resolution"), "gco", "Measure")
                    measure.set("uom", dimension["resolution"]["uom"])
                    measure.text = str(dimension["resolution"]["value"])
            code(node, "msr", "cellGeometry", "msr", "MD_CellGeometryCode", item["cellGeometry"])
            value(node, "msr", "transformationParameterAvailability",
                  _bool(item["transformationParameterAvailability"]), "Boolean")


def read_spatial(root):
    result = []
    for wrapper in root.xpath("./mdb:spatialRepresentationInfo", namespaces=NS):
        if len(wrapper) != 1:
            raise ValueError("Representação espacial ISO inválida")
        node = wrapper[0]
        if node.tag == q("msr", "MD_VectorSpatialRepresentation"):
            item = {"representationKind": "vector"}
            topology = one(node, "./msr:topologyLevel/msr:MD_TopologyLevelCode")
            if topology is not None:
                item["topologyLevel"] = topology.get("codeListValue") or topology.text
            shapes = []
            for shape in node.xpath("./msr:geometricObjects/msr:MD_GeometricObjects", namespaces=NS):
                code_node = one(shape, "./msr:geometricObjectType/msr:MD_GeometricObjectTypeCode")
                data = {"geometricObjectType": code_node.get("codeListValue") or code_node.text}
                count = text(shape, "./msr:geometricObjectCount/gco:Integer")
                if count is not None:
                    data["geometricObjectCount"] = int(count)
                shapes.append(data)
            if shapes:
                item["geometricObjects"] = shapes
        elif node.tag == q("msr", "MD_GridSpatialRepresentation"):
            item = {"representationKind": "grid"}
            dimensions = text(node, "./msr:numberOfDimensions/gco:Integer")
            if dimensions is not None:
                item["numberOfDimensions"] = int(dimensions)
            axes = []
            for axis in node.xpath("./msr:axisDimensionProperties/msr:MD_Dimension", namespaces=NS):
                code_node = one(axis, "./msr:dimensionName/msr:MD_DimensionNameTypeCode")
                data = {"dimensionName": code_node.get("codeListValue") or code_node.text,
                        "dimensionSize": int(text(axis, "./msr:dimensionSize/gco:Integer"))}
                measure = one(axis, "./msr:resolution/gco:Measure")
                if measure is not None:
                    data["resolution"] = {"value": float(measure.text), "uom": measure.get("uom")}
                axes.append(data)
            if axes:
                item["axisDimensionProperties"] = axes
            geometry = one(node, "./msr:cellGeometry/msr:MD_CellGeometryCode")
            if geometry is not None:
                item["cellGeometry"] = geometry.get("codeListValue") or geometry.text
            transformed = text(node, "./msr:transformationParameterAvailability/gco:Boolean")
            if transformed is not None:
                item["transformationParameterAvailability"] = _read_bool(transformed)
        else:
            raise ValueError("Tipo de representação espacial ISO sem mapeamento: " + node.tag)
        result.append(item)
    return result


def _generic_name(parent, prefix, prop, content):
    wrapper = add(parent, prefix, prop)
    name = add(wrapper, "gco", "ScopedName")
    name.text = str(content["name"] if isinstance(content, dict) else content)
    if isinstance(content, dict) and content.get("codeSpace"):
        name.set("codeSpace", content["codeSpace"])


def _read_generic_name(parent, path):
    node = one(parent, path)
    if node is None:
        return None
    result = {"name": node.text}
    if node.get("codeSpace"):
        result["codeSpace"] = node.get("codeSpace")
    return result


def write_content(root, items):
    for item in items:
        kind = item["contentKind"]
        if kind == "featureCatalogue":
            node = _object(root, "mdb", "contentInfo", "mrc", "MD_FeatureCatalogueDescription")
            for feature in item.get("featureTypes", []):
                feature_node = _object(node, "mrc", "featureTypes", "mrc", "MD_FeatureTypeInfo")
                _generic_name(feature_node, "mrc", "featureTypeName", feature["featureTypeName"])
                if "featureInstanceCount" in feature:
                    value(feature_node, "mrc", "featureInstanceCount", feature["featureInstanceCount"], "Integer")
            for citation in item.get("featureCatalogueCitation", []):
                write_citation(node, "mrc", "featureCatalogueCitation", citation)
        else:
            class_name = "MD_ImageDescription" if kind == "image" else "MD_CoverageDescription"
            node = _object(root, "mdb", "contentInfo", "mrc", class_name)
            if item.get("attributeDescription"):
                value(node, "mrc", "attributeDescription", item["attributeDescription"], "RecordType")
            else:
                add(node, "mrc", "attributeDescription").set(q("gco", "nilReason"), "missing")
            for group in item.get("attributeGroups", []):
                group_node = _object(node, "mrc", "attributeGroup", "mrc", "MD_AttributeGroup")
                for content_type in group["contentType"]:
                    code(group_node, "mrc", "contentType", "mrc", "MD_CoverageContentTypeCode", content_type)
                for attribute in group["attributes"]:
                    class_name = "MD_Band" if attribute.get("isBand") else "MD_SampleDimension"
                    attr_node = _object(group_node, "mrc", "attribute", "mrc", class_name)
                    for identifier in attribute.get("name", []):
                        write_identifier(attr_node, "mrc", "name", identifier)
                    for key, prop, numeric in (("maxValue", "maxValue", "Real"),
                                               ("minValue", "minValue", "Real"),
                                               ("bitsPerValue", "bitsPerValue", "Integer")):
                        if key in attribute:
                            value(attr_node, "mrc", prop, attribute[key], numeric)
            if kind == "image":
                for key in ("illuminationElevationAngle", "illuminationAzimuthAngle"):
                    if key in item:
                        value(node, "mrc", key, item[key], "Real")
                if item.get("imagingCondition"):
                    code(node, "mrc", "imagingCondition", "mrc", "MD_ImagingConditionCode", item["imagingCondition"])
                if "cloudCoverPercentage" in item:
                    value(node, "mrc", "cloudCoverPercentage", item["cloudCoverPercentage"], "Real")


def read_content(root):
    result = []
    for wrapper in root.xpath("./mdb:contentInfo", namespaces=NS):
        if len(wrapper) != 1:
            raise ValueError("Informação de conteúdo ISO inválida")
        node = wrapper[0]
        if node.tag == q("mrc", "MD_FeatureCatalogueDescription"):
            item = {"contentKind": "featureCatalogue"}
            features = []
            for feature in node.xpath("./mrc:featureTypes/mrc:MD_FeatureTypeInfo", namespaces=NS):
                name = _read_generic_name(feature, "./mrc:featureTypeName/gco:ScopedName")
                data = {"featureTypeName": name["name"]}
                count = text(feature, "./mrc:featureInstanceCount/gco:Integer")
                if count is not None:
                    data["featureInstanceCount"] = int(count)
                features.append(data)
            if features:
                item["featureTypes"] = features
            citations = [read_citation(c) for c in node.xpath("./mrc:featureCatalogueCitation/cit:CI_Citation", namespaces=NS)]
            if citations:
                item["featureCatalogueCitation"] = citations
        elif node.tag in (q("mrc", "MD_CoverageDescription"), q("mrc", "MD_ImageDescription")):
            item = {"contentKind": "image" if node.tag == q("mrc", "MD_ImageDescription") else "coverage"}
            description = text(node, "./mrc:attributeDescription/gco:RecordType")
            if description:
                item["attributeDescription"] = description
            if item["contentKind"] == "image":
                for key in ("illuminationElevationAngle", "illuminationAzimuthAngle", "cloudCoverPercentage"):
                    number = text(node, "./mrc:%s/gco:Real" % key)
                    if number is not None:
                        item[key] = float(number)
                condition = one(node, "./mrc:imagingCondition/mrc:MD_ImagingConditionCode")
                if condition is not None:
                    item["imagingCondition"] = condition.get("codeListValue") or condition.text
        else:
            raise ValueError("Tipo de conteúdo ISO sem mapeamento: " + node.tag)
        result.append(item)
    return result


def write_quality(root, items):
    for item in items:
        node = _object(root, "mdb", "dataQualityInfo", "mdq", "DQ_DataQuality")
        scope = _object(node, "mdq", "scope", "mcc", "MD_Scope")
        code(scope, "mcc", "level", "mcc", "MD_ScopeCode", item["scope"]["level"])
        for report in item["report"]:
            report_node = _object(node, "mdq", "report", "mdq", report["elementType"])
            measure = report.get("measure")
            if measure:
                measure_node = _object(report_node, "mdq", "measure", "mdq", "DQ_MeasureReference")
                if measure.get("measureIdentification"):
                    write_identifier(measure_node, "mdq", "measureIdentification", measure["measureIdentification"])
                for name in measure.get("nameOfMeasure", []):
                    value(measure_node, "mdq", "nameOfMeasure", name)
            evaluation = report.get("evaluationMethod")
            if evaluation:
                eval_node = _object(report_node, "mdq", "evaluationMethod", "mdq", "DQ_EvaluationMethod")
                for datum in evaluation.get("dateTime", []):
                    value(eval_node, "mdq", "dateTime", datum, "DateTime")
                if evaluation.get("evaluationProcedure"):
                    write_citation(eval_node, "mdq", "evaluationProcedure", evaluation["evaluationProcedure"])
                for citation in evaluation.get("referenceDoc", []):
                    write_citation(eval_node, "mdq", "referenceDoc", citation)
                if evaluation.get("evaluationMethodType"):
                    code(eval_node, "mdq", "evaluationMethodType", "mdq", "DQ_EvaluationMethodTypeCode",
                         evaluation["evaluationMethodType"])
            for result in report["result"]:
                kind = result["resultType"]
                class_name = {"conformance": "DQ_ConformanceResult", "quantitative": "DQ_QuantitativeResult",
                              "descriptive": "DQ_DescriptiveResult"}[kind]
                result_node = _object(report_node, "mdq", "result", "mdq", class_name)
                if kind == "conformance":
                    write_citation(result_node, "mdq", "specification", result["specification"])
                    if result.get("explanation"):
                        value(result_node, "mdq", "explanation", result["explanation"])
                    value(result_node, "mdq", "pass", _bool(result["pass"]), "Boolean")
                elif kind == "quantitative":
                    for number in result["value"]:
                        value(result_node, "mdq", "value", number, "Record")
                    if result.get("valueRecordType"):
                        value(result_node, "mdq", "valueRecordType", result["valueRecordType"], "RecordType")
                else:
                    value(result_node, "mdq", "statement", result["statement"])


def read_quality(root):
    result = []
    for node in root.xpath("./mdb:dataQualityInfo/mdq:DQ_DataQuality", namespaces=NS):
        scope_code = one(node, "./mdq:scope/mcc:MD_Scope/mcc:level/mcc:MD_ScopeCode")
        item = {"scope": {"level": scope_code.get("codeListValue") or scope_code.text}, "report": []}
        for wrapper in node.xpath("./mdq:report", namespaces=NS):
            if len(wrapper) != 1:
                raise ValueError("Relatório ISO de qualidade inválido")
            report_node = wrapper[0]
            report = {"elementType": etree.QName(report_node).localname, "result": []}
            measure = one(report_node, "./mdq:measure/mdq:DQ_MeasureReference")
            if measure is not None:
                data = {}
                identifier = one(measure, "./mdq:measureIdentification/mcc:MD_Identifier")
                if identifier is not None:
                    data["measureIdentification"] = read_identifier(identifier)
                names = [n.text for n in measure.xpath("./mdq:nameOfMeasure/gco:CharacterString", namespaces=NS)]
                if names:
                    data["nameOfMeasure"] = names
                report["measure"] = data
            evaluation = one(report_node, "./mdq:evaluationMethod/mdq:DQ_EvaluationMethod")
            if evaluation is not None:
                data = {}
                dates = [n.text for n in evaluation.xpath("./mdq:dateTime/gco:DateTime", namespaces=NS)]
                if dates:
                    data["dateTime"] = dates
                procedure = one(evaluation, "./mdq:evaluationProcedure/cit:CI_Citation")
                if procedure is not None:
                    data["evaluationProcedure"] = read_citation(procedure)
                refs = [read_citation(c) for c in evaluation.xpath("./mdq:referenceDoc/cit:CI_Citation", namespaces=NS)]
                if refs:
                    data["referenceDoc"] = refs
                method = one(evaluation, "./mdq:evaluationMethodType/mdq:DQ_EvaluationMethodTypeCode")
                if method is not None:
                    data["evaluationMethodType"] = method.get("codeListValue") or method.text
                report["evaluationMethod"] = data
            for prop in report_node.xpath("./mdq:result", namespaces=NS):
                if len(prop) != 1:
                    raise ValueError("Resultado ISO de qualidade inválido")
                res = prop[0]
                if res.tag == q("mdq", "DQ_ConformanceResult"):
                    specification = one(res, "./mdq:specification/cit:CI_Citation")
                    data = {"resultType": "conformance", "specification": read_citation(specification),
                            "pass": _read_bool(text(res, "./mdq:pass/gco:Boolean"))}
                    explanation = text(res, "./mdq:explanation/gco:CharacterString")
                    if explanation:
                        data["explanation"] = explanation
                elif res.tag == q("mdq", "DQ_QuantitativeResult"):
                    data = {"resultType": "quantitative", "value": [n.text for n in res.xpath(
                        "./mdq:value/gco:Record", namespaces=NS
                    )]}
                    record_type = text(res, "./mdq:valueRecordType/gco:RecordType")
                    if record_type:
                        data["valueRecordType"] = record_type
                elif res.tag == q("mdq", "DQ_DescriptiveResult"):
                    data = {"resultType": "descriptive", "statement": text(res, "./mdq:statement/gco:CharacterString")}
                else:
                    raise ValueError("Resultado ISO de qualidade sem mapeamento: " + res.tag)
                report["result"].append(data)
            item["report"].append(report)
        result.append(item)
    return result


def write_service(identification, item):
    """Write the ISO 19119 service extension after inherited identification fields."""
    _generic_name(identification, "srv", "serviceType", item["serviceType"])
    for version in item.get("serviceTypeVersion", []):
        value(identification, "srv", "serviceTypeVersion", version)
    if item.get("couplingType"):
        code(identification, "srv", "couplingType", "srv", "SV_CouplingType", item["couplingType"])
    for coupled in item.get("coupledResource", []):
        node = _object(identification, "srv", "coupledResource", "srv", "SV_CoupledResource")
        for citation in coupled["resourceReference"]:
            write_citation(node, "srv", "resourceReference", citation)
        # ISO's operation link is a full operation object. The name alone
        # cannot form one; its exact value remains in the exchange record.
    for citation in item.get("serviceStandard", []):
        write_citation(identification, "srv", "serviceStandard", citation)
    for operation in item.get("operations", []):
        node = _object(identification, "srv", "containsOperations", "srv", "SV_OperationMetadata")
        value(node, "srv", "operationName", operation["operationName"])
        for platform in operation["distributedComputingPlatform"]:
            code(node, "srv", "distributedComputingPlatform", "srv", "DCPList", platform)
        if operation.get("operationDescription"):
            value(node, "srv", "operationDescription", operation["operationDescription"])
        for point in operation["connectPoint"]:
            write_online(node, "srv", "connectPoint", point)


def read_service(identification):
    if identification.tag != q("srv", "SV_ServiceIdentification"):
        return None
    service_type = _read_generic_name(identification, "./srv:serviceType/gco:ScopedName")
    if service_type is None:
        raise ValueError("Tipo de serviço ISO obrigatório ausente")
    item = {"serviceType": service_type}
    versions = [n.text for n in identification.xpath(
        "./srv:serviceTypeVersion/gco:CharacterString", namespaces=NS)]
    if versions:
        item["serviceTypeVersion"] = versions
    coupling = one(identification, "./srv:couplingType/srv:SV_CouplingType")
    if coupling is not None:
        item["couplingType"] = coupling.get("codeListValue") or coupling.text
    coupled = []
    for node in identification.xpath("./srv:coupledResource/srv:SV_CoupledResource", namespaces=NS):
        refs = [read_citation(c) for c in node.xpath(
            "./srv:resourceReference/cit:CI_Citation", namespaces=NS)]
        if refs:
            coupled.append({"resourceReference": refs})
    if coupled:
        item["coupledResource"] = coupled
    standards = [read_citation(c) for c in identification.xpath(
        "./srv:serviceStandard/cit:CI_Citation", namespaces=NS)]
    if standards:
        item["serviceStandard"] = standards
    operations = []
    for node in identification.xpath("./srv:containsOperations/srv:SV_OperationMetadata", namespaces=NS):
        entry = {"operationName": text(node, "./srv:operationName/gco:CharacterString"),
                 "distributedComputingPlatform": [p.get("codeListValue") or p.text for p in node.xpath(
                     "./srv:distributedComputingPlatform/srv:DCPList", namespaces=NS)],
                 "connectPoint": [read_online(p) for p in node.xpath(
                     "./srv:connectPoint/cit:CI_OnlineResource", namespaces=NS)]}
        description = text(node, "./srv:operationDescription/gco:CharacterString")
        if description:
            entry["operationDescription"] = description
        operations.append(entry)
    if operations:
        item["operations"] = operations
    return item
