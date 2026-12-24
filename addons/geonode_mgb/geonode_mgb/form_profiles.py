"""Presentation profiles for GeoNode's schema-driven metadata editor."""
from __future__ import annotations

FORM_PROFILES = ("geonode", "mgb2", "mgb2_full")

# The eight MGB mandatory elements plus the most useful optional extensions.
# Core title, abstract, date, topic, license and contacts stay in GeoNode's
# native fields, so users do not enter them twice.
MGB2_FIELDS = (
    "mgb_metadata_identifier",
    "mgb_metadata_default_locale",
    "mgb_metadata_scope",
    "mgb_metadata_contact",
    "mgb_metadata_date_info",
    "mgb_metadata_profile",
    "mgb_status",
    "mgb_point_of_contact",
    "mgb_resource_locale",
    "mgb_spatial_resolution",
    "mgb_reference_system",
    "mgb_resource_constraints",
    "mgb_lineage",
)

# Labels already translated by GeoNode are left alone. These values in 5.1.1
# remain in English or are ambiguous in the Brazilian installation.
NATIVE_UI = {
    "attribution": ("Créditos do recurso", "Informe a instituição ou pessoa a creditar pela produção do recurso."),
    "constraints_other": ("Outras restrições", "Descreva outras condições de acesso ou uso, se houver."),
    "linkedresources": ("Recursos relacionados", "Adicione recursos do GeoNode relacionados a este recurso."),
    "contacts": ("Usuários vinculados no GeoNode", "Selecione os usuários da plataforma para proprietário, autoria e ponto de contato. Os responsáveis MGB podem incluir organizações externas."),
    "date_type": ("Tipo da data", "Indique se a data é de criação, publicação ou revisão do recurso."),
    "tkeywords": ("Palavras-chave de vocabulário controlado", "Selecione palavras-chave de um vocabulário controlado."),
}

CONTACT_ROLE_TITLES = {
    "processor": "Responsável pelo processamento",
    "publisher": "Publicador",
    "custodian": "Custodiante",
    "pointOfContact": "Ponto de contato",
    "distributor": "Distribuidor",
    "resource_user": "Usuário do recurso",
    "resource_provider": "Fornecedor do recurso",
    "originator": "Originador",
    "principal_investigator": "Pesquisador principal",
}

# Concrete examples for free-text inputs; enums and dates are rendered by
# their own widgets and therefore do not receive arbitrary placeholders.
MGB_TEXT_HINTS = {
    "mgb_metadata_identifier": "Identificador único deste registro de metadados, por exemplo, UUID da instituição.",
    "mgb_metadata_default_locale": "Informe idioma e codificação usados neste registro de metadados.",
    "mgb_metadata_contact": "Responsável pela criação ou manutenção deste registro de metadados.",
    "mgb_metadata_date_info": "Data de criação ou atualização deste registro de metadados.",
    "mgb_point_of_contact": "Pessoa ou organização responsável pelo recurso e seu papel.",
    "mgb_resource_locale": "Idioma e codificação do recurso descrito, quando aplicável.",
    "mgb_spatial_resolution": "Escala ou distância de resolução espacial do recurso.",
    "mgb_reference_system": "Referencial de coordenadas do recurso, por exemplo EPSG:4674.",
    "mgb_resource_constraints": "Condições legais ou de segurança aplicáveis ao recurso.",
    "mgb_lineage": "Origem dos dados e etapas de produção do recurso.",
    "mgb_service": "Preencha somente para recursos que descrevem um serviço web.",
}

# Paths identify the specific field so examples remain correct for each context.
TEXT_PLACEHOLDERS = {
    "mgb_metadata_identifier.code": "Ex.: 550e8400-e29b-41d4-a716-446655440000",
    "mgb_metadata_identifier.codeSpace": "Ex.: identificador da instituição",
    "mgb_metadata_default_locale.language": "Ex.: por",
    "mgb_metadata_default_locale.characterEncoding": "Ex.: UTF-8",
    "mgb_resource_locale.language": "Ex.: por",
    "mgb_resource_locale.characterEncoding": "Ex.: UTF-8",
    "mgb_reference_system[].code": "Ex.: 4674",
    "mgb_reference_system[].codeSpace": "Ex.: EPSG",
    "mgb_metadata_contact[].party[].name": "Nome completo da pessoa ou organização",
    "mgb_point_of_contact[].party[].name": "Nome completo da pessoa ou organização",
    "mgb_metadata_contact[].party[].contactInfo[].address[].electronicMailAddress[]": "Ex.: contato@instituicao.gov.br",
    "mgb_point_of_contact[].party[].contactInfo[].address[].electronicMailAddress[]": "Ex.: contato@instituicao.gov.br",
    "mgb_lineage[].statement": "Descreva a origem e o processo de produção dos dados",
}


def fields_for_profile(profile: str) -> tuple[str, ...] | None:
    if profile not in FORM_PROFILES:
        raise ValueError(f"METADATA_FORM_PROFILE inválido: {profile!r}; use {', '.join(FORM_PROFILES)}")
    return MGB2_FIELDS if profile == "mgb2" else None


def prepare_mgb_field(name: str, subschema: dict) -> None:
    """Add accurate guidance without changing validation or stored values."""
    if name in MGB_TEXT_HINTS:
        subschema["description"] = MGB_TEXT_HINTS[name]
    if name == "mgb_metadata_identifier":
        properties = subschema["properties"]
        properties["codeSpace"]["description"] = "Identificador da instituição responsável pelo código."
        properties["description"]["description"] = "Detalhes opcionais sobre o identificador do metadado."

    def visit(node: object, path: str) -> None:
        if not isinstance(node, dict):
            return
        if node.get("type") == "string" and path in TEXT_PLACEHOLDERS and not any(
            key in node for key in ("enum", "oneOf", "const")
        ):
            node["ui:placeholder"] = TEXT_PLACEHOLDERS[path]
        for key, value in node.get("properties", {}).items():
            visit(value, f"{path}.{key}")
        if "items" in node:
            visit(node["items"], f"{path}[]")

    visit(subschema, name)


def prepare_native_fields(schema: dict, lang: str | None = None) -> None:
    if lang and not lang.lower().startswith("pt"):
        return
    for name, (title, description) in NATIVE_UI.items():
        if name in schema["properties"]:
            schema["properties"][name]["title"] = title
            schema["properties"][name]["description"] = description
    date_type = schema["properties"].get("date_type")
    if date_type is not None:
        date_type["default"] = "publication"
        for choice in date_type.get("oneOf", []):
            choice["title"] = {
                "creation": "Criação", "publication": "Publicação", "revision": "Revisão"
            }.get(choice.get("const"), choice.get("title"))
    contacts = schema["properties"].get("contacts", {}).get("properties", {})
    for name, title in CONTACT_ROLE_TITLES.items():
        if name in contacts:
            contacts[name]["title"] = title


def prepare_mgb_layout(schema: dict) -> None:
    """Restore section headings after GeoNode's label resolver localizes them."""
    titles = {
        "mgb_metadata_identifier": "Identificador do metadado",
        "mgb_metadata_default_locale": "Idioma e código de caracteres do metadado",
        "mgb_metadata_scope": "Escopo do metadado",
        "mgb_metadata_date_info": "Datas do metadado",
    }
    for name, title in titles.items():
        field = schema["properties"].get(name)
        if field is None:
            continue
        field["title"] = title
        if field.get("items", {}).get("type") == "object":
            field["items"]["title"] = "Data do metadado" if name == "mgb_metadata_date_info" else title
    date_field = schema["properties"].get("mgb_metadata_date_info")
    if date_field is not None:
        date_field["items"]["properties"]["dateType"]["default"] = "publication"
