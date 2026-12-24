# -*- coding: utf-8 -*-
"""Verificação de conformidade com o Perfil MGB 2.0 (Apêndice 1, Quadros 84-88).

Opera sobre a *instância* de metadados de um recurso, no formato devolvido pelo GeoNode em
``/api/v2/metadata/instance/<pk>``. Caminhos em ``any_of`` são alternativas (basta uma preenchida);
``{nome}`` é substituído pelo campo nativo do GeoNode correspondente (ver ``x-geonode-core-mapping``).

A verificação cobre o conjunto mínimo obrigatório (item a/b do apêndice). A validação de domínio,
tipo e cardinalidade (item c) é feita pelo JSON Schema; a serialização em XML ISO 19115-3 (item d)
está fora do escopo deste módulo.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping

LOGGER = logging.getLogger(__name__)

PROFILE_TITLE = "Perfil MGB 2.0"

KIND_GENERAL = "general"                  # Quadro 84: recursos em geral, exceto serviços
KIND_SERIES = "series"                    # Quadro 85: CDG ou séries
KIND_SCN = "scn"                          # Quadro 86: CDG ou séries do Sistema Cartográfico Nacional
KIND_SERVICE = "service"                  # Quadro 87: serviços web sem recursos acoplados
KIND_SERVICE_COUPLED = "service_coupled"  # Quadro 88: serviços web com recursos acoplados
KINDS = (KIND_GENERAL, KIND_SERIES, KIND_SCN, KIND_SERVICE, KIND_SERVICE_COUPLED)

_NON_SERVICE = (KIND_GENERAL, KIND_SERIES, KIND_SCN)
_ALL = KINDS
_SERIES_UP = (KIND_SERIES, KIND_SCN)
_SERVICE_UP = (KIND_SERVICE, KIND_SERVICE_COUPLED)

DEFAULT_CORE_FIELDS = {
    "title": "title",
    "abstract": "abstract",
    "date": "date",
    "date_type": "date_type",
    "topic_category": "category",
    "spatial_representation_type": "spatial_representation_type",
    "extent": "extent",
    "temporal_extent_start": "temporal_extent_start",
}


@dataclass(frozen=True)
class Rule:
    code: str
    quadro: str
    label: str
    any_of: tuple[str, ...]
    kinds: tuple[str, ...]
    equals: str | None = None


RULES: tuple[Rule, ...] = (
    # Quadro 84 / 87 (linhas 1-9: metadado)
    Rule("Q84.1", "84/1", "Identificador do metadado", ("mgb_metadata_identifier.code",), _ALL),
    Rule("Q84.2", "84/2", "Idioma do metadado", ("mgb_metadata_default_locale.language",), _ALL),
    Rule("Q84.3", "84/3", "Código de caracteres do metadado", ("mgb_metadata_default_locale.characterEncoding",), _ALL),
    Rule("Q84.4", "84/4", "Escopo do metadado", ("mgb_metadata_scope.resourceScope",), _ALL),
    Rule("Q84.5", "84/5", "Papel do responsável pelo metadado", ("mgb_metadata_contact.role",), _ALL),
    Rule("Q84.6", "84/6", "Nome do responsável pelo metadado (organização ou indivíduo)",
         ("mgb_metadata_contact.party.name",), _ALL),
    Rule("Q84.7", "84/7", "Data do metadado", ("mgb_metadata_date_info.date",), _ALL),
    Rule("Q84.8", "84/8", "Tipo da data do metadado", ("mgb_metadata_date_info.dateType",), _ALL),
    Rule("Q84.9", "84/9", "Perfil de metadados = 'Perfil MGB 2.0'", ("mgb_metadata_profile.title",), _ALL,
         equals=PROFILE_TITLE),
    # Quadro 84 (10-15) e 87 (2-7): identificação do recurso/serviço
    Rule("Q84.10", "84/10", "Título do recurso", ("{title}",), _ALL),
    Rule("Q84.11", "84/11", "Data de referência do recurso", ("{date}",), _ALL),
    Rule("Q84.12", "84/12", "Tipo da data de referência do recurso", ("{date_type}",), _ALL),
    Rule("Q84.13", "84/13", "Resumo", ("{abstract}",), _ALL),
    Rule("Q84.14", "84/14", "Status do recurso", ("mgb_status",), _ALL),
    Rule("Q84.15", "84/15", "Nome do responsável pelo recurso", ("mgb_point_of_contact.party.name",), _ALL),
    # Quadro 85: CDG ou série
    Rule("Q85.2", "85/2", "Tipo de representação espacial", ("{spatial_representation_type}",), _SERIES_UP),
    Rule("Q85.3", "85/3", "Categoria temática", ("{topic_category}",), _SERIES_UP),
    Rule("Q85.4", "85/4", "Extensão (retângulo envolvente recomendado)",
         ("{extent}", "mgb_extent_geographic", "mgb_extent_description", "mgb_extent_vertical",
          "{temporal_extent_start}"), _SERIES_UP),
    Rule("Q85.5", "85/5", "Idioma do recurso", ("mgb_resource_locale.language",), _SERIES_UP),
    Rule("Q85.6", "85/6", "Código de caracteres do recurso", ("mgb_resource_locale.characterEncoding",), _SERIES_UP),
    # Quadro 86: CDG ou série do SCN
    Rule("Q86.2", "86/2", "Resolução espacial (escala, planimétrica, altimétrica ou angular)",
         ("mgb_spatial_resolution.equivalentScale.denominator", "mgb_spatial_resolution.distance",
          "mgb_spatial_resolution.vertical", "mgb_spatial_resolution.angularDistance"), (KIND_SCN,)),
    # Quadro 87: serviço
    Rule("Q87.8", "87/8", "Tipo de serviço", ("mgb_service.serviceType.name",), _SERVICE_UP),
    # Quadro 88: serviço com recursos acoplados
    Rule("Q88.2", "88/2", "Tipo de acoplamento", ("mgb_service.couplingType",), (KIND_SERVICE_COUPLED,)),
    Rule("Q88.3", "88/3", "Título do recurso acoplado",
         ("mgb_service.coupledResource.resourceReference.title",), (KIND_SERVICE_COUPLED,)),
)


@dataclass
class RuleResult:
    rule: Rule
    passed: bool
    detail: str = ""


@dataclass
class ConformityReport:
    kind: str
    results: list[RuleResult] = field(default_factory=list)

    @property
    def missing(self) -> list[RuleResult]:
        return [r for r in self.results if not r.passed]

    @property
    def conforming(self) -> bool:
        return not self.missing

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "conforming": self.conforming,
            "checked": len(self.results),
            "missing": [{"code": r.rule.code, "quadro": r.rule.quadro, "label": r.rule.label, "detail": r.detail}
                        for r in self.missing],
        }

    def format(self) -> str:
        lines = [f"Conformidade Perfil MGB 2.0 ({self.kind}): "
                 f"{len(self.results) - len(self.missing)}/{len(self.results)} elementos mínimos presentes"]
        for result in self.results:
            mark = "OK " if result.passed else "FALTA"
            suffix = f" - {result.detail}" if result.detail else ""
            lines.append(f"  [{mark}] Quadro {result.rule.quadro}: {result.rule.label}{suffix}")
        lines.append("RESULTADO: " + ("CONFORME" if self.conforming else "NÃO CONFORME"))
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Navegação na instância
# --------------------------------------------------------------------------- #
def _collect(node: Any, parts: list[str]) -> Iterator[Any]:
    """Percorre ``node`` seguindo ``parts``; listas são atravessadas de forma transparente."""
    if isinstance(node, list):
        for item in node:
            yield from _collect(item, parts)
        return
    if not parts:
        yield node
        return
    if isinstance(node, dict) and parts[0] in node:
        yield from _collect(node[parts[0]], parts[1:])


def is_filled(value: Any) -> bool:
    """Considera preenchido qualquer valor que não seja vazio (recursivamente)."""
    if value is None:
        return False
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return any(is_filled(v) for v in value)
    if isinstance(value, dict):
        return any(is_filled(v) for v in value.values())
    return True


def _leaf_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _resolve_path(path: str, core_fields: Mapping[str, str]) -> str | None:
    if path.startswith("{") and path.endswith("}"):
        return core_fields.get(path[1:-1])
    return path


def check_conformity(
    instance: Mapping[str, Any],
    kind: str = KIND_GENERAL,
    core_fields: Mapping[str, str] | None = None,
) -> ConformityReport:
    """Verifica o conjunto mínimo de elementos obrigatórios para o tipo de recurso ``kind``."""
    if kind not in KINDS:
        raise ValueError(f"kind inválido: {kind!r} (use um de {', '.join(KINDS)}).")
    if not isinstance(instance, Mapping):
        raise TypeError("A instância de metadados deve ser um objeto JSON (dict).")

    mapping = {**DEFAULT_CORE_FIELDS, **(core_fields or {})}
    report = ConformityReport(kind=kind)

    for rule in RULES:
        if kind not in rule.kinds:
            continue
        paths = [_resolve_path(p, mapping) for p in rule.any_of]
        if not any(paths):
            report.results.append(RuleResult(rule, False, "campo nativo do GeoNode não mapeado"))
            continue

        passed = False
        for path in filter(None, paths):
            values = list(_collect(instance, path.split(".")))
            if rule.equals is not None:
                passed = any(_leaf_text(v) == rule.equals for v in values)
            else:
                passed = any(is_filled(v) for v in values)
            if passed:
                break

        detail = ""
        if not passed:
            detail = "informe " + (" ou ".join(p for p in paths if p))
            if rule.equals is not None:
                detail += f" = '{rule.equals}'"
        report.results.append(RuleResult(rule, passed, detail))

    LOGGER.debug("Conformidade %s: %d/%d", kind, len(report.results) - len(report.missing), len(report.results))
    return report
