#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gera ``geonode_mgb/schemas/mgb20.schema.json``.

Fonte: "Perfil de Metadados Geoespaciais do Brasil - Perfil MGB 2.0"
(IBGE / Diretoria de Serviço Geográfico do Exército, 2021, ISBN 978-65-87201-63-4),
dicionário de dados (Quadros 1-56), listas controladas (Quadros 57-82) e
apêndice de conformidade (Quadros 84-88).

Decisões de modelagem (ver README):

* Elementos que o GeoNode já possui nativamente (título, resumo, palavras-chave,
  extensão etc.) NÃO são duplicados: ficam em ``x-geonode-core-mapping``.
* Os demais elementos viram campos "esparsos" ``mgb_*`` (SparseHandler).
* Estruturas aninhadas do perfil (CI_Responsibility, CI_Citation...) viram objetos
  JSON reutilizáveis em ``$defs``; o carregador resolve os ``$ref`` antes de registrar
  (o schema que o GeoNode entrega ao cliente não carrega ``$defs``).

Uso:
    python tools/build_mgb_schema.py [--output CAMINHO] [--check]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

LOG = logging.getLogger("build_mgb_schema")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "geonode_mgb" / "schemas" / "mgb20.schema.json"
PREFIX = "mgb_"


# --------------------------------------------------------------------------- #
# Helpers de construção
# --------------------------------------------------------------------------- #
def ref(name: str, **extra) -> dict:
    node = {"$ref": f"#/$defs/{name}"}
    node.update(extra)
    return node


def text(title: str, description: str | None = None, **extra) -> dict:
    node = {"type": "string", "title": title}
    if description:
        node["description"] = description
    node.update(extra)
    return node


def number(title: str, description: str | None = None, **extra) -> dict:
    node = {"type": "number", "title": title}
    if description:
        node["description"] = description
    node.update(extra)
    return node


def integer(title: str, description: str | None = None, **extra) -> dict:
    node = {"type": "integer", "title": title}
    if description:
        node["description"] = description
    node.update(extra)
    return node


def boolean(title: str, description: str | None = None, **extra) -> dict:
    node = {"type": "boolean", "title": title}
    if description:
        node["description"] = description
    node.update(extra)
    return node


def array(items: dict, title: str, description: str | None = None, min_items: int | None = None, **extra) -> dict:
    node = {"type": "array", "title": title, "items": items}
    if description:
        node["description"] = description
    if min_items:
        node["minItems"] = min_items
    node.update(extra)
    return node


def obj(title: str, properties: dict, required: tuple | list = (), description: str | None = None, **extra) -> dict:
    node = {"type": "object", "title": title, "properties": properties}
    if description:
        node["description"] = description
    if required:
        node["required"] = list(required)
    node.update(extra)
    return node


def codelist(title: str, values: list[tuple[str, str]], description: str | None = None) -> dict:
    node = {"type": "string", "title": title, "oneOf": [{"const": v, "title": t} for v, t in values]}
    if description:
        node["description"] = description
    return node


def when(prop: str, value, then: dict) -> dict:
    """Condicional JSON Schema: se ``prop == value`` então ``then``."""
    return {"if": {"properties": {prop: {"const": value}}, "required": [prop]}, "then": then}


def field(node: dict, required: bool = False) -> dict:
    """Marca um campo de topo como tratado pelo SparseHandler do GeoNode."""
    out = dict(node)
    out["geonode:handler"] = "sparse"
    if required:
        out["geonode:required"] = True
    return out


# --------------------------------------------------------------------------- #
# Listas controladas (Quadros 57-81 do Perfil MGB 2.0): (valor, rótulo pt-BR)
# --------------------------------------------------------------------------- #
CODELISTS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "association_type": ("Tipo de associação (DS_AssociationTypeCode)", [
        ("crossReference", "Referência cruzada"), ("largerWorkCitation", "Citação do trabalho principal"),
        ("partOfSeamlessDatabase", "Parte de base contínua"), ("stereoMate", "Par estereoscópico"),
        ("isComposedOf", "Composto de"), ("collectiveTitle", "Título coletivo"), ("series", "Série"),
        ("dependency", "Dependência"), ("revisionOf", "Revisão de")]),
    "classification": ("Classificação (MD_ClassificationCode)", [
        ("unclassified", "Não classificado"), ("restricted", "Reservado"), ("secret", "Secreto"),
        ("topSecret", "Ultrassecreto"), ("protected", "Protegido"), ("limitedDistribution", "Distribuição limitada")]),
    "restriction": ("Restrição (MD_RestrictionCode)", [
        ("copyright", "Direitos autorais"), ("patent", "Patente"), ("patentPending", "Aguardando patente"),
        ("trademark", "Marca registrada"), ("licence", "Licença"),
        ("intellectualPropertyRights", "Direitos de propriedade intelectual"), ("restricted", "Restrito"),
        ("otherRestrictions", "Outras restrições"), ("unrestricted", "Sem restrições"),
        ("licenceUnrestricted", "Licença não restringida"), ("licenceEndUser", "Licença de usuário final"),
        ("licenceDistributor", "Licença de distribuição"), ("private", "Privado"), ("confidential", "Confidencial")]),
    "maintenance_frequency": ("Frequência de manutenção (MD_MaintenanceFrequencyCode)", [
        ("continual", "Contínuo"), ("daily", "Diária"), ("weekly", "Semanal"), ("fortnightly", "Quinzenal"),
        ("monthly", "Mensal"), ("quarterly", "Trimestral"), ("biannually", "Bianual"), ("annually", "Anual"),
        ("asNeeded", "Conforme necessidade"), ("irregular", "Irregular"), ("periodic", "Periódica"),
        ("biennially", "Bienal"), ("quinquenal", "Quinquenal"), ("bimestral", "Bimestral")]),
    "cell_geometry": ("Geometria da célula (MD_CellGeometryCode)", [
        ("point", "Ponto"), ("area", "Área"), ("voxel", "Voxel"), ("stratum", "Camada")]),
    "dimension_name": ("Nome da dimensão (MD_DimensionNameTypeCode)", [
        ("row", "Linha"), ("column", "Coluna"), ("vertical", "Vertical"), ("track", "Trajetória"),
        ("crossTrack", "Perpendicular à trajetória"), ("line", "Linha de varredura"), ("sample", "Amostra"),
        ("time", "Tempo")]),
    "geometric_object_type": ("Tipo de objeto geométrico (MD_GeometricObjectTypeCode)", [
        ("complex", "Complexo"), ("composite", "Composto"), ("curve", "Curva"), ("point", "Ponto"),
        ("solid", "Sólido"), ("surface", "Superfície")]),
    "pixel_orientation": ("Posição da coordenada no pixel (MD_PixelOrientationCode)", [
        ("center", "Centro"), ("lowerLeft", "Inferior esquerdo"), ("lowerRight", "Inferior direito"),
        ("upperRight", "Superior direito"), ("upperLeft", "Superior esquerdo")]),
    "topology_level": ("Nível topológico (MD_TopologyLevelCode)", [
        ("geometryOnly", "Apenas geometria"), ("topology1D", "Topologia 1D"), ("planarGraph", "Grafo plano"),
        ("fullPlanarGraph", "Grafo plano completo"), ("surfaceGraph", "Grafo de superfície"),
        ("fullSurfaceGraph", "Grafo de superfície completo"), ("topology3D", "Topologia 3D"),
        ("fullTopology3D", "Topologia 3D completa"), ("abstract", "Abstrato")]),
    "coverage_content_type": ("Tipo de conteúdo (MD_CoverageContentTypeCode)", [
        ("image", "Imagem"), ("thematicClassification", "Classificação temática"),
        ("physicalMeasurement", "Medida física"), ("qualityInformation", "Informação de qualidade"),
        ("referenceInformation", "Informação de referência"), ("modelResult", "Resultado de modelo")]),
    "imaging_condition": ("Condição da imagem (MD_ImagingConditionCode)", [
        ("blurredImage", "Imagem embaçada"), ("cloud", "Nublada"), ("degradingObliquity", "Obliquidade degradante"),
        ("fog", "Neblina"), ("heavySmokeOrDust", "Forte fumaça ou poeira"), ("night", "Noturna"),
        ("rain", "Chuva"), ("semiDarkness", "Semiescuridão"), ("shadow", "Sombra"), ("snow", "Neve"),
        ("terrainMasking", "Obstrução de terreno")]),
    "dcp": ("Plataforma de computação distribuída (DCPList)", [
        ("XML", "XML"), ("CORBA", "CORBA"), ("JAVA", "JAVA"), ("COM", "COM"), ("SQL", "SQL"), ("SOAP", "SOAP"),
        ("Z3950", "Z3950"), ("HTTP", "HTTP"), ("FTP", "FTP"), ("WebServices", "Serviços web")]),
    "coupling_type": ("Tipo de acoplamento (SV_CouplingType)", [
        ("loose", "Fraco"), ("mixed", "Misto"), ("tight", "Forte")]),
    "date_type": ("Tipo da data (CI_DateTypeCode)", [
        ("creation", "Criação"), ("publication", "Publicação"), ("revision", "Revisão"),
        ("expiry", "Expiração"), ("nextUpdate", "Próxima atualização"), ("unavailable", "Não disponível"),
        ("deprecated", "Descontinuado"), ("distribution", "Distribuição")]),
    "online_function": ("Função do recurso online (CI_OnLineFunctionCode)", [
        ("download", "Download"), ("information", "Informação"), ("offlineAccess", "Acesso offline"),
        ("order", "Pedido"), ("search", "Busca"), ("completeMetadata", "Metadados"),
        ("browseGraphic", "Representação gráfica"), ("upload", "Upload"), ("browsing", "Navegação"),
        ("fileAccess", "Acesso a arquivos")]),
    "role": ("Papel desempenhado (CI_RoleCode)", [
        ("resourceProvider", "Provedor"), ("custodian", "Detentor"), ("owner", "Proprietário"),
        ("distributor", "Distribuidor"), ("originator", "Criador"), ("pointOfContact", "Contato"),
        ("processor", "Processador"), ("publisher", "Editor"), ("author", "Autor"), ("sponsor", "Patrocinador"),
        ("coAuthor", "Coautor"), ("collaborator", "Colaborador"), ("editor", "Revisor"),
        ("rightsHolder", "Detentor dos direitos"), ("contributor", "Contribuidor"), ("funder", "Financiador")]),
    "uf": ("Unidade da Federação (CI_UFCode)", [
        ("AC", "Acre"), ("AL", "Alagoas"), ("AM", "Amazonas"), ("AP", "Amapá"), ("BA", "Bahia"), ("CE", "Ceará"),
        ("DF", "Distrito Federal"), ("ES", "Espírito Santo"), ("GO", "Goiás"), ("MA", "Maranhão"),
        ("MG", "Minas Gerais"), ("MS", "Mato Grosso do Sul"), ("MT", "Mato Grosso"), ("PA", "Pará"),
        ("PB", "Paraíba"), ("PE", "Pernambuco"), ("PI", "Piauí"), ("PR", "Paraná"), ("RJ", "Rio de Janeiro"),
        ("RN", "Rio Grande do Norte"), ("RO", "Rondônia"), ("RR", "Roraima"), ("RS", "Rio Grande do Sul"),
        ("SC", "Santa Catarina"), ("SE", "Sergipe"), ("SP", "São Paulo"), ("TO", "Tocantins")]),
    "progress": ("Status do recurso (MD_ProgressCode)", [
        ("completed", "Concluído"), ("historicalArchive", "Arquivo histórico"), ("obsolete", "Obsoleto"),
        ("onGoing", "Em andamento"), ("planned", "Planejado"), ("required", "Requerido"),
        ("underDevelopment", "Em desenvolvimento"), ("superseded", "Substituído")]),
    "scope": ("Escopo (MD_ScopeCode)", [
        ("attribute", "Atributo"), ("attributeType", "Tipo de atributo"), ("collectionHardware", "Coleção de hardware"),
        ("dataset", "Conjunto de dados"), ("series", "Série"), ("nonGeographicDataset", "Conjunto de dados não geográfico"),
        ("feature", "Feição"), ("featureType", "Tipo de feição"), ("propertyType", "Tipo de propriedade"),
        ("fieldSession", "Sessão de campo"), ("software", "Software"), ("service", "Serviço"), ("model", "Modelo"),
        ("tile", "Tile"), ("metadata", "Metadados"), ("initiative", "Iniciativa"), ("sample", "Amostra"),
        ("document", "Documento"), ("repository", "Repositório"), ("collection", "Coleção"),
        ("application", "Aplicação")]),
    "evaluation_method_type": ("Tipo do método de avaliação (DQ_EvaluationMethodTypeCode)", [
        ("directInternal", "Direto interno"), ("directExternal", "Direto externo"), ("indirect", "Indireto")]),
}

# Classes folha de DQ_Element (Quadro 51). Metaqualidade exige relatedElement.
QUALITY_ELEMENTS: list[tuple[str, str]] = [
    ("DQ_CompletenessCommission", "Completude: excesso"),
    ("DQ_CompletenessOmission", "Completude: omissão"),
    ("DQ_ConceptualConsistency", "Consistência conceitual"),
    ("DQ_DomainConsistency", "Consistência de domínio"),
    ("DQ_FormatConsistency", "Consistência de formato"),
    ("DQ_TopologicalConsistency", "Consistência topológica"),
    ("DQ_AbsoluteExternalPositionalAccuracy", "Acurácia posicional absoluta"),
    ("DQ_RelativeInternalPositionalAccuracy", "Acurácia posicional relativa"),
    ("DQ_GriddedDataPositionalAccuracy", "Acurácia do grid"),
    ("DQ_AccuracyOfATimeMeasurement", "Exatidão de uma medida de tempo"),
    ("DQ_TemporalConsistency", "Consistência temporal"),
    ("DQ_TemporalValidity", "Validade temporal"),
    ("DQ_ThematicClassificationCorrectness", "Acurácia da classificação"),
    ("DQ_NonQuantitativeAttributeCorrectness", "Acurácia de atributos não quantitativos"),
    ("DQ_QuantitativeAttributeAccuracy", "Acurácia de atributos quantitativos"),
    ("DQ_UsabilityElement", "Usabilidade"),
    ("DQ_Confidence", "Metaqualidade: confiança"),
    ("DQ_Representativity", "Metaqualidade: representatividade"),
    ("DQ_Homogeneity", "Metaqualidade: homogeneidade"),
]
METAQUALITY = ["DQ_Confidence", "DQ_Representativity", "DQ_Homogeneity"]

DATE_PATTERN = (
    r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01])"
    r"(T([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d+)?)?(Z|[+-]([01]\d|2[0-3]):[0-5]\d)?)?)?)?$"
)


# --------------------------------------------------------------------------- #
# Definições reutilizáveis ($defs)
# --------------------------------------------------------------------------- #
def build_defs() -> dict:
    d: dict = {}
    for key, (title, values) in CODELISTS.items():
        d[f"cl_{key}"] = codelist(title, values)

    # Tipos básicos (GCO / GML) -------------------------------------------------
    d["date_time"] = text(
        "Data/hora", "Selecione a data no calendário. A API também aceita datas ISO 8601 parciais (AAAA ou AAAA-MM).",
        format="date-time", pattern=DATE_PATTERN)
    d["language_code"] = text(
        "Idioma (ISO 639-2)", "Código de três letras da ISO 639-2.", pattern="^[a-z]{3}$", default="por",
        examples=["por", "eng", "spa", "fra", "deu", "ita", "chi"])
    d["country_code"] = text(
        "País (ISO 3166-1 alfa-3)", "Código de três letras da ISO 3166-1.", pattern="^[A-Z]{3}$", default="BRA",
        examples=["BRA", "USA", "CHN", "GBR", "ARG", "URY", "PRY", "DEU"])
    d["charset_code"] = text(
        "Código de caracteres (IANA)", "Valor registrado na IANA.", default="UTF-8",
        examples=["UTF-8", "ISO-8859-1", "US-ASCII", "Windows-1252", "ISO-8859-14"])
    d["uom"] = text(
        "Unidade de medida (UCUM)", "Símbolo da especificação UCUM.", minLength=1,
        examples=["m", "km", "s", "kg", "rad", "deg", "°C"])
    d["measure"] = obj("Medida", {
        "value": number("Valor"),
        "uom": ref("uom"),
    }, required=["value", "uom"], description="Valor real e sua unidade de medida (gco:Measure/Distance/Angle).")
    d["time_primitive"] = obj("Período ou instante", {
        "instant": ref("date_time", title="Instante"),
        "begin": ref("date_time", title="Início"),
        "end": ref("date_time", title="Fim"),
    }, description="Informe um instante OU um período (início e fim).",
        anyOf=[{"required": ["instant"]}, {"required": ["begin", "end"]}])

    # Identificadores, links, datas ------------------------------------------------
    d["identifier"] = obj("Identificador", {
        "code": text("Código", "Valor alfanumérico que identifica a instância no namespace.", minLength=1),
        "codeSpace": text("Espaço de nomes", "Ex.: EPSG."),
        "description": text("Descrição", "Ex.: WGS-84 para EPSG:4326."),
    }, required=["code"])
    d["online_resource"] = obj("Recurso online", {
        "linkage": text("Link", "URL do recurso. Ex.: http://www.inde.gov.br", format="uri"),
        "name": text("Nome"),
        "function": ref("cl_online_function", title="Função"),
    }, required=["linkage"])
    d["ci_date"] = obj("Data", {
        "date": ref("date_time", title="Valor da data"),
        "dateType": ref("cl_date_type", title="Tipo da data"),
    }, required=["date", "dateType"])

    # Responsáveis ----------------------------------------------------------------
    d["address"] = obj("Endereço", {
        "deliveryPoint": array(text("Ponto de entrega"), "Ponto de entrega", "Ex.: Av. Franklin Roosevelt, 166"),
        "city": text("Cidade"),
        "administrativeArea": ref("cl_uf", title="UF", description="Apenas para endereços no Brasil."),
        "postalCode": text("Código postal (CEP)"),
        "country": text("País"),
        "electronicMailAddress": array(text("E-mail", format="email"), "Endereços de e-mail"),
    })
    d["contact"] = obj("Contato", {
        "phone": array(text("Telefone"), "Telefones", "Números de telefone (CI_Telephone.number)."),
        "address": array(ref("address"), "Endereços"),
        "onlineResource": array(ref("online_resource"), "Páginas web"),
    })
    d["party"] = obj("Responsável", {
        "partyType": {"type": "string", "title": "Tipo", "oneOf": [
            {"const": "organisation", "title": "Organização"}, {"const": "individual", "title": "Indivíduo"}]},
        "name": text("Nome", minLength=1),
        "contactInfo": array(ref("contact"), "Informação de contato"),
    }, required=["partyType", "name"])
    d["responsibility"] = obj("Responsabilidade", {
        "role": ref("cl_role", title="Papel desempenhado"),
        "party": array(ref("party"), "Responsáveis", min_items=1),
    }, required=["role", "party"])

    # Citação ----------------------------------------------------------------------
    d["citation"] = obj("Citação", {
        "title": text("Título", minLength=1),
        "date": array(ref("ci_date"), "Datas"),
        "edition": text("Edição"),
        "identifier": array(ref("identifier"), "Identificadores"),
        "citedResponsibleParty": array(ref("responsibility"), "Partes responsáveis citadas"),
        "series": obj("Série", {"name": text("Nome da série", minLength=1)}, required=["name"]),
        "ISBN": text("ISBN"),
        "ISSN": text("ISSN"),
        "onlineResource": array(ref("online_resource"), "Recursos online"),
    }, required=["title"])

    # Extensão -----------------------------------------------------------------------
    d["geographic_element"] = obj("Elemento geográfico", {
        "elementType": {"type": "string", "title": "Tipo", "oneOf": [
            {"const": "boundingBox", "title": "Retângulo envolvente"},
            {"const": "boundingPolygon", "title": "Polígono envolvente"},
            {"const": "geographicDescription", "title": "Descrição geográfica"}]},
        "westBoundLongitude": number("Longitude oeste", minimum=-180, maximum=180),
        "eastBoundLongitude": number("Longitude leste", minimum=-180, maximum=180),
        "southBoundLatitude": number("Latitude sul", minimum=-90, maximum=90),
        "northBoundLatitude": number("Latitude norte", minimum=-90, maximum=90),
        "polygon": text("Polígono (WKT ou GML)", "Geometria (ponto, linha ou polígono)."),
        "geographicIdentifier": ref("identifier", title="Identificador geográfico"),
    }, required=["elementType"], allOf=[
        when("elementType", "boundingBox", {"required": [
            "westBoundLongitude", "eastBoundLongitude", "southBoundLatitude", "northBoundLatitude"]}),
        when("elementType", "boundingPolygon", {"required": ["polygon"]}),
        when("elementType", "geographicDescription", {"required": ["geographicIdentifier"]}),
    ])
    d["vertical_extent"] = obj("Extensão vertical", {
        "minimumValue": number("Valor mínimo"),
        "maximumValue": number("Valor máximo"),
        "verticalCRSId": ref("identifier", title="Datum vertical"),
    }, required=["minimumValue", "maximumValue", "verticalCRSId"])
    d["temporal_element"] = obj("Elemento temporal", {
        "extent": ref("time_primitive", title="Extensão"),
        "verticalExtent": ref("vertical_extent"),
        "spatialExtent": array(ref("geographic_element"), "Extensão espacial (espaço-temporal)"),
    }, required=["extent"])
    d["extent"] = obj("Extensão", {
        "description": text("Descrição"),
        "geographicElement": array(ref("geographic_element"), "Elementos geográficos"),
        "temporalElement": array(ref("temporal_element"), "Elementos temporais"),
        "verticalElement": array(ref("vertical_extent"), "Elementos verticais"),
    }, description="Pelo menos um dos quatro elementos deve estar presente.",
        anyOf=[{"required": ["description"]}, {"required": ["geographicElement"]},
               {"required": ["temporalElement"]}, {"required": ["verticalElement"]}])
    d["scope_description"] = obj("Descrição do escopo", {
        "attributes": text("Atributos"), "features": text("Feições"),
        "featureInstances": text("Instâncias de feição"), "attributeInstances": text("Instâncias de atributo"),
        "dataset": text("Conjunto de dados"), "other": text("Outra"),
    }, description="Selecione exatamente uma das seis opções.", minProperties=1, maxProperties=1)
    d["scope"] = obj("Escopo", {
        "level": ref("cl_scope", title="Nível do escopo"),
        "extent": array(ref("extent"), "Extensões"),
        "levelDescription": array(ref("scope_description"), "Descrição do nível"),
    }, required=["level"])

    # Resolução, restrições, manutenção, usos ---------------------------------------
    d["resolution"] = obj("Resolução espacial", {
        "equivalentScale": obj("Escala equivalente impressa", {
            "denominator": integer("Denominador", exclusiveMinimum=0)}, required=["denominator"]),
        "distance": ref("measure", title="Resolução planimétrica"),
        "vertical": ref("measure", title="Resolução altimétrica"),
        "angularDistance": ref("measure", title="Resolução angular"),
    }, description="Escolha um dos elementos.", minProperties=1, maxProperties=1)
    d["constraints"] = obj("Restrições", {
        "constraintType": {"type": "string", "title": "Tipo de restrição", "oneOf": [
            {"const": "general", "title": "Geral"}, {"const": "legal", "title": "Restrições legais"},
            {"const": "security", "title": "Restrições de segurança"}]},
        "useLimitation": array(text("Limitação de uso"), "Limitações de uso"),
        "reference": array(ref("citation"), "Referências"),
        "accessConstraints": array(ref("cl_restriction"), "Restrições de acesso"),
        "useConstraints": array(ref("cl_restriction"), "Restrições de uso"),
        "classification": ref("cl_classification", title="Classificação",
                              description="Regida pela Lei de Acesso à Informação (Lei 12.527/2011)."),
    }, required=["constraintType"], allOf=[
        when("constraintType", "legal", {"anyOf": [{"required": ["accessConstraints"]}, {"required": ["useConstraints"]}]}),
        when("constraintType", "security", {"required": ["classification"]}),
    ])
    d["maintenance"] = obj("Manutenção", {
        "maintenanceAndUpdateFrequency": ref("cl_maintenance_frequency", title="Frequência de manutenção"),
        "maintenanceDate": array(ref("ci_date"), "Datas de manutenção"),
        "maintenanceScope": array(ref("scope"), "Escopo da manutenção"),
    }, required=["maintenanceAndUpdateFrequency"])
    d["usage"] = obj("Uso específico", {
        "specificUsage": text("Uso específico", minLength=1),
        "additionalDocumentation": array(ref("citation"), "Documentação adicional"),
    }, required=["specificUsage"])
    d["associated_resource"] = obj("Recurso associado", {
        "name": ref("citation", title="Nome (citação)"),
        "associationType": ref("cl_association_type", title="Tipo de associação"),
    }, required=["name", "associationType"])
    d["browse_graphic"] = obj("Pré-visualização gráfica", {
        "fileName": text("Nome do arquivo", minLength=1),
        "linkage": array(ref("online_resource"), "Links"),
    }, required=["fileName"])
    d["locale"] = obj("Localidade", {
        "language": ref("language_code", title="Idioma"),
        "country": ref("country_code", title="País"),
        "characterEncoding": ref("charset_code", title="Código de caracteres"),
    }, required=["language", "characterEncoding"])

    # Representação espacial -----------------------------------------------------------
    d["spatial_representation"] = obj("Representação espacial", {
        "representationKind": {"type": "string", "title": "Tipo", "oneOf": [
            {"const": "grid", "title": "Matricial"}, {"const": "georectified", "title": "Matricial georretificada"},
            {"const": "vector", "title": "Vetorial"}]},
        "numberOfDimensions": integer("Número de dimensões", minimum=0),
        "axisDimensionProperties": array(obj("Propriedades do eixo", {
            "dimensionName": ref("cl_dimension_name", title="Nome da dimensão"),
            "dimensionSize": integer("Tamanho da dimensão", minimum=0),
            "resolution": ref("measure", title="Resolução"),
        }, required=["dimensionName", "dimensionSize"]), "Propriedades dos eixos", min_items=1),
        "cellGeometry": ref("cl_cell_geometry", title="Geometria da célula"),
        "transformationParameterAvailability": boolean("Parâmetros de transformação disponíveis"),
        "checkPointAvailability": boolean("Pontos de controle disponíveis"),
        "checkPointDescription": text("Descrição dos pontos de controle"),
        "pointInPixel": ref("cl_pixel_orientation", title="Posição da coordenada no pixel"),
        "topologyLevel": ref("cl_topology_level", title="Nível topológico"),
        "geometricObjects": array(obj("Objetos geométricos", {
            "geometricObjectType": ref("cl_geometric_object_type", title="Tipo de objeto geométrico"),
            "geometricObjectCount": integer("Contagem de objetos", exclusiveMinimum=0),
        }, required=["geometricObjectType"]), "Objetos geométricos"),
    }, required=["representationKind"], allOf=[
        when("representationKind", "grid", {"required": [
            "numberOfDimensions", "axisDimensionProperties", "cellGeometry", "transformationParameterAvailability"]}),
        when("representationKind", "georectified", {"required": [
            "numberOfDimensions", "axisDimensionProperties", "cellGeometry", "transformationParameterAvailability",
            "checkPointAvailability", "pointInPixel"]}),
        when("checkPointAvailability", True, {"required": ["checkPointDescription"]}),
    ])

    # Conteúdo ---------------------------------------------------------------------------
    d["content_info"] = obj("Conteúdo", {
        "contentKind": {"type": "string", "title": "Tipo de conteúdo", "oneOf": [
            {"const": "featureCatalogue", "title": "Catálogo de feições (vetorial)"},
            {"const": "coverage", "title": "Dados matriciais"},
            {"const": "image", "title": "Imagem"}]},
        "featureTypes": array(obj("Classe presente", {
            "featureTypeName": text("Nome da classe", minLength=1),
            "featureInstanceCount": integer("Contagem de objetos", exclusiveMinimum=0),
        }, required=["featureTypeName"]), "Classes presentes"),
        "featureCatalogueCitation": array(ref("citation"), "Citação do catálogo de feições"),
        "attributeDescription": text("Descrição do atributo"),
        "attributeGroups": array(obj("Grupo de atributos", {
            "contentType": array(ref("cl_coverage_content_type"), "Tipo de conteúdo", min_items=1),
            "attributes": array(obj("Banda/atributo", {
                "name": array(ref("identifier"), "Nome"),
                "isBand": boolean("É uma banda (MD_Band)"),
                "maxValue": number("Valor máximo"),
                "minValue": number("Valor mínimo"),
                "units": ref("uom", title="Unidade"),
                "bitsPerValue": integer("Bits por pixel"),
            }), "Bandas", min_items=1),
        }, required=["contentType", "attributes"]), "Grupos de atributos"),
        "illuminationElevationAngle": number("Ângulo de elevação de iluminação", minimum=-90, maximum=90),
        "illuminationAzimuthAngle": number("Azimute de iluminação", minimum=0, maximum=360),
        "imagingCondition": ref("cl_imaging_condition", title="Condição da imagem"),
        "cloudCoverPercentage": number("Cobertura de nuvens (%)", minimum=0, maximum=100),
    }, required=["contentKind"], allOf=[
        when("contentKind", "featureCatalogue", {"required": ["featureCatalogueCitation"]}),
        when("contentKind", "coverage", {"required": ["attributeDescription"]}),
        when("contentKind", "image", {"required": ["attributeDescription"]}),
    ])

    # Distribuição -----------------------------------------------------------------------
    d["distribution"] = obj("Distribuição", {
        "description": text("Descrição"),
        "distributionFormat": array(obj("Formato", {
            "formatSpecificationCitation": ref("citation", title="Citação da especificação do formato"),
        }, required=["formatSpecificationCitation"]), "Formatos de distribuição", min_items=1),
        "distributor": array(obj("Distribuidor", {
            "distributorContact": ref("responsibility", title="Contato do distribuidor"),
        }, required=["distributorContact"]), "Distribuidores"),
        "transferOptions": array(obj("Opção de transferência", {
            "transferSize": number("Tamanho da transferência (MB)", exclusiveMinimum=0),
            "onLine": array(ref("online_resource"), "Fontes online"),
            "offLine": array(obj("Mídia offline", {"name": ref("citation", title="Nome da mídia")},
                                 required=["name"]), "Mídias offline"),
        }), "Opções de transferência"),
    }, required=["distributionFormat"])

    # Linhagem -----------------------------------------------------------------------------
    d["lineage_source"] = obj("Insumo", {
        "sourceCitation": ref("citation", title="Citação do insumo"),
    }, required=["sourceCitation"], description="Em LI_Source, 'sourceStep' é omitido; descreva a etapa em processStep.")
    d["lineage"] = obj("Linhagem", {
        "statement": text("Declaração", "Prefira o campo nativo de declaração de qualidade/linhagem do GeoNode."),
        "scope": ref("scope", title="Escopo"),
        "source": array(ref("lineage_source"), "Insumos"),
        "processStep": array(obj("Etapa de produção", {
            "description": text("Descrição", minLength=1),
            "stepDateTime": ref("time_primitive", title="Data/hora da etapa"),
            "processor": array(ref("responsibility"), "Executores"),
            "reference": array(ref("citation"), "Referências"),
            "source": array(ref("lineage_source"), "Insumos da etapa"),
        }, required=["description"]), "Etapas de produção"),
    }, description="Pelo menos um entre declaração, insumo e etapa de produção.",
        anyOf=[{"required": ["statement"]}, {"required": ["source"]}, {"required": ["processStep"]}])

    # Qualidade ------------------------------------------------------------------------------
    d["quality_result"] = obj("Resultado", {
        "resultType": {"type": "string", "title": "Tipo de resultado", "oneOf": [
            {"const": "conformance", "title": "Conformidade"}, {"const": "quantitative", "title": "Quantitativo"},
            {"const": "descriptive", "title": "Descritivo"}]},
        "specification": ref("citation", title="Especificação"),
        "explanation": text("Explanação"),
        "pass": boolean("Conforme"),
        "value": array(text("Valor"), "Valores do resultado"),
        "valueUnit": ref("uom", title="Unidade do valor"),
        "valueRecordType": text("Tipo do valor"),
        "statement": text("Declaração"),
    }, required=["resultType"], allOf=[
        when("resultType", "conformance", {"required": ["specification", "pass"]}),
        when("resultType", "quantitative", {"required": ["value"]}),
        when("resultType", "descriptive", {"required": ["statement"]}),
    ])
    d["quality_report"] = obj("Relatório de qualidade", {
        "elementType": {"type": "string", "title": "Elemento de qualidade",
                        "oneOf": [{"const": v, "title": t} for v, t in QUALITY_ELEMENTS]},
        "relatedElement": array(text("Elemento relacionado"), "Elementos relacionados",
                                "Obrigatório para metaqualidade (confiança, representatividade, homogeneidade)."),
        "measure": obj("Medida", {
            "measureIdentification": ref("identifier", title="Identificador da medida"),
            "nameOfMeasure": array(text("Nome da medida", minLength=1), "Nomes da medida", min_items=1),
        }, required=["nameOfMeasure"]),
        "evaluationMethod": obj("Método de avaliação", {
            "dateTime": array(ref("date_time"), "Data/hora da avaliação"),
            "evaluationProcedure": ref("citation", title="Procedimento de avaliação"),
            "referenceDoc": array(ref("citation"), "Documentos de referência"),
            "evaluationMethodType": ref("cl_evaluation_method_type", title="Tipo do método"),
        }, required=["evaluationProcedure"]),
        "result": array(ref("quality_result"), "Resultados", min_items=1),
    }, required=["elementType", "result"], allOf=[
        {"if": {"properties": {"elementType": {"enum": METAQUALITY}}, "required": ["elementType"]},
         "then": {"required": ["relatedElement"]}},
    ])
    d["data_quality"] = obj("Qualidade de dados", {
        "scope": ref("scope", title="Escopo"),
        "report": array(ref("quality_report"), "Relatórios de qualidade", min_items=1),
    }, required=["scope", "report"])

    # Serviço ----------------------------------------------------------------------------------
    d["service"] = obj("Identificação de serviço", {
        "serviceType": obj("Tipo de serviço", {
            "name": text("Nome", "Ex.: visualização (WMS), download (WFS/WCS), descoberta (CSW).", minLength=1),
            "codeSpace": text("Espaço de nomes", "Ex.: urn:ogc:serviceType"),
        }, required=["name"]),
        "serviceTypeVersion": array(text("Versão"), "Versões do tipo de serviço"),
        "couplingType": ref("cl_coupling_type", title="Tipo de acoplamento"),
        "coupledResource": array(obj("Recurso acoplado", {
            "resourceReference": array(ref("citation"), "Referência do recurso", min_items=1),
            "operationName": text("Operação", "Nome de uma operação descrita em 'operations'."),
        }, required=["resourceReference"]), "Recursos acoplados"),
        "serviceStandard": array(ref("citation"), "Padrões do serviço"),
        "operations": array(obj("Operação", {
            "operationName": text("Nome da operação", minLength=1),
            "distributedComputingPlatform": array(ref("cl_dcp"), "Plataformas", min_items=1),
            "operationDescription": text("Descrição da operação"),
            "connectPoint": array(ref("online_resource"), "Pontos de conexão", min_items=1),
        }, required=["operationName", "distributedComputingPlatform", "connectPoint"]), "Operações do serviço"),
    }, required=["serviceType"], dependencies={"coupledResource": ["couplingType"]},
        allOf=[when("couplingType", "tight", {"required": ["coupledResource"]})])
    return d


# --------------------------------------------------------------------------- #
# Campos de topo (um por elemento do perfil sem equivalente nativo)
# --------------------------------------------------------------------------- #
def build_properties() -> dict:
    p: dict = {}

    def add(name: str, node: dict, required: bool = False) -> None:
        p[PREFIX + name] = field(node, required)

    # -- Metametadados (MD_Metadata, Quadro 1) --
    add("metadata_identifier", ref("identifier", title="Identificador do metadado",
        description="Identificador único da instância de metadado (MD_Metadata.metadataIdentifier)."), True)
    add("metadata_default_locale", ref("locale", title="Idioma e código de caracteres do metadado"), True)
    add("parent_metadata", ref("citation", title="Metadado de nível acima",
        description="Citação do metadado que agrega este registro, se houver."))
    add("metadata_scope", array(obj("Escopo do metadado", {"resourceScope": ref("cl_scope", title="Escopo do recurso")},
        required=["resourceScope"]), "Escopo do metadado", "Tipo de recurso que este metadado descreve.", min_items=1), True)
    add("metadata_contact", array(ref("responsibility"), "Responsável pelo metadado",
        "Entidade ou pessoa responsável pelas informações do metadado.", min_items=1), True)
    add("metadata_date_info", array(ref("ci_date"), "Datas do metadado",
        "Inclua pelo menos a data de criação.", min_items=1), True)
    add("metadata_standard", array(ref("citation"), "Padrão de metadados",
        "Ex.: ISO 19115-1:2014."))
    add("metadata_profile", array(ref("citation"), "Perfil de metadados", "Informe o título \"Perfil MGB 2.0\".",
        min_items=1, default=[{"title": "Perfil MGB 2.0"}]), True)
    add("metadata_linkage", array(ref("online_resource"), "Link do metadado"))
    add("metadata_constraints", array(ref("constraints"), "Restrições do metadado"))

    # -- Identificação (MD_Identification, Quadro 3) --
    add("status", array(ref("cl_progress"), "Status do recurso", min_items=1), True)
    add("credit", array(text("Crédito"), "Créditos", "Entidades ou pessoas que contribuíram com o recurso."))
    add("point_of_contact", array(ref("responsibility"), "Responsável pelo recurso",
        "Entidade ou pessoa responsável pelo recurso e formas de contato.", min_items=1), True)
    add("citation_identifier", array(ref("identifier"), "Identificadores do recurso (citação)"))
    add("citation_responsible_party", array(ref("responsibility"), "Partes responsáveis citadas"))
    add("citation_series", obj("Série", {"name": text("Nome da série", minLength=1)}, required=["name"]))
    add("citation_isbn", text("ISBN"))
    add("citation_issn", text("ISSN"))
    add("citation_online_resource", array(ref("online_resource"), "Recursos online da citação"))
    add("resource_locale", ref("locale", title="Idioma e código de caracteres do recurso",
        description="Obrigatório para conjuntos de dados geográficos e séries."))
    add("spatial_resolution", array(ref("resolution"), "Resolução espacial",
        "Obrigatória para CDG/série do Sistema Cartográfico Nacional (SCN)."))
    add("extent_description", text("Extensão: descrição", "Descrição textual da extensão (EX_Extent.description)."))
    add("extent_geographic", array(ref("geographic_element"), "Extensão: elementos geográficos adicionais",
        "Polígonos, identificadores geográficos ou retângulos adicionais ao nativo."))
    add("extent_vertical", array(ref("vertical_extent"), "Extensão vertical"))
    add("additional_documentation", array(ref("citation"), "Documentação adicional"))
    add("resource_maintenance", array(ref("maintenance"), "Manutenção do recurso",
        "Use para registrar frequência conforme a lista do MGB (inclui bimestral e quinquenal), datas e escopo."))
    add("graphic_overview", array(ref("browse_graphic"), "Pré-visualização gráfica"))
    add("resource_specific_usage", array(ref("usage"), "Uso específico"))
    add("resource_constraints", array(ref("constraints"), "Restrições do recurso"))
    add("associated_resource", array(ref("associated_resource"), "Recursos associados"))

    # -- Representação espacial e referência --
    add("spatial_representation", array(ref("spatial_representation"), "Representação espacial"))
    add("reference_system", array(ref("identifier"), "Sistema de referência",
        "Ex.: code=4674, codeSpace=EPSG (SIRGAS 2000 geográficas)."))

    # -- Conteúdo, catálogo de representação, distribuição --
    add("content_info", array(ref("content_info"), "Conteúdo"))
    add("portrayal_catalogue", array(ref("citation"), "Catálogo de representação"))
    add("distribution", array(ref("distribution"), "Distribuição"))

    # -- Linhagem e qualidade --
    add("lineage", array(ref("lineage"), "Linhagem do recurso"))
    add("data_quality", array(ref("data_quality"), "Qualidade de dados (ISO 19157)"))

    # -- Serviço --
    add("service", ref("service", title="Identificação de serviço web"))
    return p


# --------------------------------------------------------------------------- #
# Correspondência com campos nativos do GeoNode (confirmar com `mgb_schema check-live`)
# --------------------------------------------------------------------------- #
CORE_MAPPING = {
    "title": {"field": "title", "mgb": "CI_Citation.title", "quadro": "36/2"},
    "abstract": {"field": "abstract", "mgb": "MD_Identification.abstract", "quadro": "3/3"},
    "purpose": {"field": "purpose", "mgb": "MD_Identification.purpose", "quadro": "3/4"},
    "date": {"field": "date", "mgb": "CI_Citation.date > CI_Date.date", "quadro": "41/2"},
    "date_type": {"field": "date_type", "mgb": "CI_Citation.date > CI_Date.dateType", "quadro": "41/3"},
    "edition": {"field": "edition", "mgb": "CI_Citation.edition", "quadro": "36/4"},
    "credit": {"field": "attribution", "mgb": "MD_Identification.credit", "quadro": "3/5"},
    "keywords": {"field": "keywords", "mgb": "MD_Keywords.keyword", "quadro": "4/2"},
    "topic_category": {"field": "category", "mgb": "MD_Identification.topicCategory", "quadro": "3/10",
                       "note": "O GeoNode aceita uma categoria; o MGB admite 1..n."},
    "spatial_representation_type": {"field": "spatial_representation_type",
                                    "mgb": "MD_Identification.spatialRepresentationType", "quadro": "3/8"},
    "extent": {"field": "extent", "mgb": "EX_GeographicBoundingBox", "quadro": "33/4-8"},
    "temporal_extent_start": {"field": "temporal_extent_start", "mgb": "EX_TemporalExtent.extent.begin",
                              "quadro": "34/2"},
    "temporal_extent_end": {"field": "temporal_extent_end", "mgb": "EX_TemporalExtent.extent.end",
                            "quadro": "34/2"},
    "lineage_statement": {"field": "data_quality_statement", "mgb": "LI_Lineage.statement", "quadro": "11/2"},
}


def build_schema() -> dict:
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "$id": "urn:geonode:metadata:profile:mgb:2.0",
        "title": "Perfil de Metadados Geoespaciais do Brasil - Perfil MGB 2.0",
        "description": "Campos do Perfil MGB 2.0 (base: ISO 19115-1:2014) para o editor de metadados do GeoNode. "
                       "Somente 'properties' é registrado no GeoNode; '$defs' é resolvido pelo carregador.",
        "x-mgb-profile": {
            "name": "Perfil MGB 2.0", "version": "2.0", "basedOn": "ISO 19115-1:2014",
            "publisher": "IBGE / Diretoria de Serviço Geográfico do Exército Brasileiro", "year": 2021,
            "isbn": "978-65-87201-63-4", "fieldPrefix": PREFIX,
        },
        "x-geonode-core-mapping": CORE_MAPPING,
        "$defs": build_defs(),
        "type": "object",
        "properties": build_properties(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true",
                        help="não grava; sai com 1 se o arquivo existente difere do gerado")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        rendered = json.dumps(build_schema(), ensure_ascii=False, indent=2) + "\n"
    except (TypeError, ValueError) as exc:
        LOG.error("Falha ao serializar o schema: %s", exc)
        return 2

    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.exists() else ""
        if current != rendered:
            LOG.error("%s está desatualizado em relação ao gerador.", args.output)
            return 1
        LOG.info("%s está em dia.", args.output)
        return 0

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    except OSError as exc:
        LOG.error("Não foi possível gravar %s: %s", args.output, exc)
        return 2
    LOG.info("Schema gravado em %s (%d bytes)", args.output, len(rendered.encode("utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
