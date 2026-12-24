# -*- coding: utf-8 -*-
"""Carrega o schema do Perfil MGB 2.0 e o registra no ``MGBHandler`` do GeoNode.

O módulo de metadados do GeoNode (``geonode.metadata``) monta o JSON Schema servido em
``/api/v2/metadata/schema`` a partir de *handlers*. Campos novos entram pelo registro do
``MGBHandler`` (registro próprio de campos esparsos). Como o schema
entregue ao cliente não carrega ``$defs``, todos os ``$ref`` são resolvidos aqui.

Este módulo não importa Django nem GeoNode no nível de módulo, o que o torna testável
isoladamente e reutilizável por scripts.
"""
from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

LOGGER = logging.getLogger(__name__)

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "mgb20.schema.json"
FIELD_PREFIX = "mgb_"
ORDERING_MODES = ("none", "chain")
_REF_PREFIX = "#/$defs/"


class MGBSchemaError(Exception):
    """Erro de leitura, validação ou registro do schema MGB."""


@dataclass
class RegistrationReport:
    """Resultado do registro dos campos no MGBHandler."""

    registered: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failed


# --------------------------------------------------------------------------- #
# Leitura e validação
# --------------------------------------------------------------------------- #
def load_schema_file(path: str | Path | None = None) -> dict:
    """Lê o arquivo JSON do schema e valida a estrutura mínima."""
    target = Path(path) if path else DEFAULT_SCHEMA_PATH
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise MGBSchemaError(f"Não foi possível ler o schema em {target}: {exc}") from exc
    try:
        schema = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MGBSchemaError(f"JSON inválido em {target}: {exc}") from exc
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict) or not properties:
        raise MGBSchemaError(f"O schema em {target} não possui 'properties' ou está vazio.")
    return schema


def iter_refs(node: Any) -> Iterator[str]:
    """Percorre o schema devolvendo todos os valores de ``$ref``."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                yield from iter_refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from iter_refs(item)


def validate_schema(schema: Mapping[str, Any]) -> list[str]:
    """Valida o schema. Devolve a lista de problemas (vazia quando está tudo certo)."""
    problems: list[str] = []

    try:
        from jsonschema import Draft7Validator
        from jsonschema.exceptions import SchemaError
    except ImportError:  # jsonschema é dependência do GeoNode, mas não exigimos aqui
        LOGGER.warning("jsonschema não instalado: validação do metaschema ignorada.")
    else:
        try:
            Draft7Validator.check_schema(schema)
        except SchemaError as exc:
            problems.append(f"Metaschema Draft 7: {exc.message}")

    properties = schema.get("properties", {})
    defs = schema.get("$defs", {})

    for name in properties:
        if not name.startswith(FIELD_PREFIX):
            problems.append(f"Campo '{name}' não usa o prefixo '{FIELD_PREFIX}' (risco de colisão com campos nativos).")

    for reference in set(iter_refs(schema)):
        if not reference.startswith(_REF_PREFIX) or reference[len(_REF_PREFIX):] not in defs:
            problems.append(f"$ref sem definição correspondente: {reference}")

    if not problems:
        try:
            resolve_refs(properties, defs)
        except MGBSchemaError as exc:
            problems.append(str(exc))
    return problems


# --------------------------------------------------------------------------- #
# Resolução de $ref e construção dos subschemas
# --------------------------------------------------------------------------- #
def resolve_refs(node: Any, defs: Mapping[str, Any], _stack: tuple[str, ...] = ()) -> Any:
    """Devolve uma cópia de ``node`` com todos os ``$ref`` internos substituídos.

    Palavras-chave irmãs de ``$ref`` (título, descrição, default...) sobrescrevem as da
    definição, o que permite reutilizar uma definição com rótulos diferentes.
    """
    if isinstance(node, list):
        return [resolve_refs(item, defs, _stack) for item in node]
    if not isinstance(node, dict):
        return node

    if "$ref" in node:
        reference = node["$ref"]
        if not isinstance(reference, str) or not reference.startswith(_REF_PREFIX):
            raise MGBSchemaError(f"$ref não suportado (apenas '{_REF_PREFIX}<nome>'): {reference!r}")
        name = reference[len(_REF_PREFIX):]
        if name not in defs:
            raise MGBSchemaError(f"$ref para definição inexistente: {name}")
        if name in _stack:
            raise MGBSchemaError("Referência circular: " + " -> ".join(_stack + (name,)))
        resolved = copy.deepcopy(resolve_refs(defs[name], defs, _stack + (name,)))
        for key, value in node.items():
            if key != "$ref":
                resolved[key] = resolve_refs(value, defs, _stack)
        return resolved

    return {key: resolve_refs(value, defs, _stack) for key, value in node.items()}


def build_field_schemas(
    schema: Mapping[str, Any],
    *,
    ordering: str = "none",
    anchor: str = "abstract",
    strict_required: bool = False,
    exclude: Iterable[str] = (),
    include: Iterable[str] | None = None,
) -> dict[str, dict]:
    """Monta os subschemas prontos para o ``MGBHandler``.

    :param ordering: ``"none"`` (campos ao final, na ordem de registro) ou ``"chain"``
        (cada campo é posicionado após o anterior com ``geonode:after``; o primeiro após ``anchor``).
    :param anchor: campo nativo após o qual o primeiro campo MGB é colocado (modo ``chain``).
    :param strict_required: se ``False``, remove ``geonode:required`` (adoção gradual).
    :param exclude: nomes de campos ``mgb_*`` que não devem ser registrados.
    """
    if ordering not in ORDERING_MODES:
        raise MGBSchemaError(f"ordering inválido: {ordering!r} (use um de {ORDERING_MODES}).")

    defs = schema.get("$defs", {})
    excluded = set(exclude)
    included = set(include) if include is not None else None
    unknown = excluded - set(schema["properties"])
    if unknown:
        LOGGER.warning("MGB_EXCLUDE_FIELDS contém campos inexistentes: %s", ", ".join(sorted(unknown)))

    fields: dict[str, dict] = {}
    previous = anchor
    for name, node in schema["properties"].items():
        if name in excluded or (included is not None and name not in included):
            continue
        sub = resolve_refs(node, defs)
        from .form_profiles import prepare_mgb_field
        prepare_mgb_field(name, sub)
        sub["geonode:handler"] = "mgb"
        if not strict_required:
            sub.pop("geonode:required", None)
        if not sub.get("geonode:required", False):
            # Keep the top-level type visible to the editor while allowing null.
            # A filled value still follows every original business rule.
            kind = sub["type"]
            sub["type"] = [kind, "null"]
            if kind == "object":
                guarded = {key: sub.pop(key) for key in ("required", "allOf", "anyOf", "oneOf", "dependencies") if key in sub}
                if guarded:
                    sub["if"] = {"type": "object", "not": {"const": {}}}
                    sub["then"] = guarded
            elif kind == "array" and "minItems" in sub:
                minimum = sub.pop("minItems")
                sub["if"] = {"type": "array", "not": {"maxItems": 0}}
                sub["then"] = {"minItems": minimum}

        if ordering == "chain":
            sub["geonode:after"] = previous
            previous = name
        fields[name] = sub
    return fields


# --------------------------------------------------------------------------- #
# Registro no GeoNode
# --------------------------------------------------------------------------- #
def register_fields(registry: Any, fields: Mapping[str, dict]) -> RegistrationReport:
    """Registra os campos esparsos no registro próprio do addon."""
    register = getattr(registry, "register", None)
    if not callable(register):
        raise MGBSchemaError("O registro do MGBHandler não possui o método register(nome, subschema).")

    report = RegistrationReport()
    for name, subschema in fields.items():
        try:
            register(name, subschema)
        except Exception as exc:  # noqa: BLE001 - o registro do GeoNode pode lançar tipos próprios
            LOGGER.error("Falha ao registrar o campo %s: %s", name, exc, exc_info=True)
            report.failed[name] = f"{type(exc).__name__}: {exc}"
        else:
            report.registered.append(name)
    return report


def import_mgb_registry() -> Any:
    """Importa o registro exclusivo do MGBHandler."""
    try:
        from .handlers import mgb_field_registry
    except ImportError as exc:
        raise MGBSchemaError("Não foi possível importar o MGBHandler (GeoNode 5.1.x exigido).") from exc
    return mgb_field_registry


def register_mgb_fields(
    registry: Any = None,
    *,
    path: str | Path | None = None,
    ordering: str = "none",
    anchor: str = "abstract",
    strict_required: bool = False,
    exclude: Iterable[str] = (),
    include: Iterable[str] | None = None,
) -> RegistrationReport:
    """Fluxo completo: ler, validar, montar e registrar. Lança ``MGBSchemaError`` em falha estrutural."""
    schema = load_schema_file(path)
    problems = validate_schema(schema)
    if problems:
        raise MGBSchemaError("Schema MGB inválido:\n - " + "\n - ".join(problems))

    fields = build_field_schemas(
        schema, ordering=ordering, anchor=anchor, strict_required=strict_required, exclude=exclude, include=include
    )
    report = register_fields(registry if registry is not None else import_mgb_registry(), fields)
    LOGGER.info(
        "Perfil MGB 2.0: %d campos registrados, %d falhas (strict_required=%s, ordering=%s).",
        len(report.registered), len(report.failed), strict_required, ordering,
    )
    return report
