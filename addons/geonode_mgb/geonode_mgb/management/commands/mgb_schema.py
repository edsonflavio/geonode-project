# -*- coding: utf-8 -*-
"""Ferramentas de apoio ao Perfil MGB 2.0.

    python manage.py mgb_schema validate [--schema CAMINHO]
    python manage.py mgb_schema dump-resolved [--schema CAMINHO] [--output ARQUIVO]
    python manage.py mgb_schema check-live [--base-url URL] [--token TOKEN]
    python manage.py mgb_schema conformity --pk 123 --kind series [--base-url URL] [--token TOKEN]
    python manage.py mgb_schema conformity --instance-file instancia.json --kind general

``check-live`` e ``conformity --pk`` usam apenas a API REST documentada do GeoNode
(``/api/v2/metadata/schema`` e ``/api/v2/metadata/instance/<pk>``). O token pode vir de
``--token`` ou da variável de ambiente ``GEONODE_API_TOKEN``.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from geonode_mgb.conformity import KINDS, check_conformity
from geonode_mgb.schema_loader import (
    MGBSchemaError,
    build_field_schemas,
    load_schema_file,
    validate_schema,
)

LOGGER = logging.getLogger(__name__)
HTTP_TIMEOUT = 30


class Command(BaseCommand):
    help = "Valida o schema do Perfil MGB 2.0, compara com o GeoNode em execução e checa conformidade."

    def add_arguments(self, parser) -> None:
        sub = parser.add_subparsers(dest="action", required=True)

        def common_schema(p) -> None:
            p.add_argument("--schema", default=getattr(settings, "MGB_SCHEMA_PATH", None),
                           help="Caminho do schema (padrão: o que acompanha o app).")

        def common_http(p) -> None:
            p.add_argument("--base-url", default=getattr(settings, "SITEURL", None),
                           help="URL base do GeoNode (padrão: settings.SITEURL).")
            p.add_argument("--token", default=os.environ.get("GEONODE_API_TOKEN"),
                           help="Token OAuth2 (Bearer). Padrão: variável GEONODE_API_TOKEN.")
            p.add_argument("--no-verify-ssl", action="store_true", help="Não verificar o certificado TLS.")

        p_validate = sub.add_parser("validate", help="Valida o arquivo de schema.")
        common_schema(p_validate)

        p_dump = sub.add_parser("dump-resolved", help="Imprime os subschemas já resolvidos ($ref expandidos).")
        common_schema(p_dump)
        p_dump.add_argument("--output", help="Grava em arquivo em vez de imprimir.")

        p_live = sub.add_parser("check-live", help="Compara o schema com /api/v2/metadata/schema do GeoNode.")
        common_schema(p_live)
        common_http(p_live)

        p_conf = sub.add_parser("conformity", help="Verifica o conjunto mínimo obrigatório (Quadros 84-88).")
        common_schema(p_conf)
        common_http(p_conf)
        p_conf.add_argument("--kind", choices=KINDS, default="general",
                            help="general=Q84, series=Q85, scn=Q86, service=Q87, service_coupled=Q88.")
        group = p_conf.add_mutually_exclusive_group(required=True)
        group.add_argument("--pk", help="PK ou UUID do recurso no GeoNode.")
        group.add_argument("--instance-file", help="JSON com a instância de metadados (modo offline).")
        p_conf.add_argument("--json", action="store_true", dest="as_json", help="Saída em JSON.")

    # ------------------------------------------------------------------ #
    def handle(self, *args: Any, **options: Any) -> None:
        action = options["action"]
        try:
            handler = {
                "validate": self._validate,
                "dump-resolved": self._dump_resolved,
                "check-live": self._check_live,
                "conformity": self._conformity,
            }[action]
            handler(options)
        except MGBSchemaError as exc:
            raise CommandError(str(exc)) from exc

    # ------------------------------------------------------------------ #
    def _validate(self, options: dict) -> None:
        schema = load_schema_file(options["schema"])
        problems = validate_schema(schema)
        if problems:
            raise CommandError("Schema inválido:\n - " + "\n - ".join(problems))
        required = [n for n, node in schema["properties"].items() if node.get("geonode:required")]
        self.stdout.write(self.style.SUCCESS(
            f"Schema válido: {len(schema['properties'])} campos mgb_*, {len(schema.get('$defs', {}))} definições, "
            f"{len(required)} obrigatórios do perfil."))

    def _dump_resolved(self, options: dict) -> None:
        schema = load_schema_file(options["schema"])
        fields = build_field_schemas(schema, strict_required=True)
        rendered = json.dumps(fields, ensure_ascii=False, indent=2)
        if options.get("output"):
            try:
                Path(options["output"]).write_text(rendered + "\n", encoding="utf-8")
            except OSError as exc:
                raise CommandError(f"Não foi possível gravar {options['output']}: {exc}") from exc
            self.stdout.write(self.style.SUCCESS(f"{len(fields)} campos gravados em {options['output']}"))
        else:
            self.stdout.write(rendered)

    # ------------------------------------------------------------------ #
    def _session(self, options: dict) -> tuple[requests.Session, str]:
        base_url = (options.get("base_url") or "").rstrip("/")
        if not base_url:
            raise CommandError("Informe --base-url (ou defina settings.SITEURL).")
        session = requests.Session()
        session.headers["Accept"] = "application/json"
        if options.get("token"):
            session.headers["Authorization"] = f"Bearer {options['token']}"
        session.verify = not options.get("no_verify_ssl", False)
        return session, base_url

    def _get_json(self, session: requests.Session, url: str) -> dict:
        try:
            response = session.get(url, timeout=HTTP_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            hint = " (informe --token)" if status in (401, 403) else ""
            raise CommandError(f"GET {url} falhou com HTTP {status}{hint}") from exc
        except requests.RequestException as exc:
            raise CommandError(f"Falha de rede em GET {url}: {exc}") from exc
        except ValueError as exc:
            raise CommandError(f"Resposta de {url} não é JSON válido: {exc}") from exc

    @staticmethod
    def _core_fields(schema: dict) -> dict[str, str]:
        """Mapeamento lógico -> campo nativo: arquivo do schema, sobrescrito por settings.MGB_CORE_FIELDS."""
        mapping = {k: v["field"] for k, v in schema.get("x-geonode-core-mapping", {}).items()}
        mapping.update(getattr(settings, "MGB_CORE_FIELDS", {}))
        return mapping

    def _check_live(self, options: dict) -> None:
        from geonode_mgb.form_profiles import fields_for_profile

        local = load_schema_file(options["schema"])
        session, base_url = self._session(options)
        live = self._get_json(session, f"{base_url}/api/v2/metadata/schema")
        live_props = live.get("properties")
        if not isinstance(live_props, dict):
            raise CommandError("A resposta de /api/v2/metadata/schema não contém 'properties'.")

        profile = getattr(settings, "METADATA_FORM_PROFILE", "mgb2")
        try:
            included = fields_for_profile(profile)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        expected = [name for name in local["properties"] if name not in getattr(settings, "MGB_EXCLUDE_FIELDS", ())
                    and (included is None or name in included) and profile != "geonode"]
        missing = [name for name in expected if name not in live_props]
        wrong_handler = [n for n in expected if n in live_props and live_props[n].get("geonode:handler") != "mgb"]
        core_missing = {k: native for k, native in self._core_fields(local).items() if native not in live_props}
        live_required = set(live.get("required", []))
        strict_on = [n for n in expected if n in live_required]

        self.stdout.write(f"Campos MGB esperados: {len(expected)} | presentes no GeoNode: {len(expected) - len(missing)}")
        self.stdout.write(f"Campos mgb_* marcados como obrigatórios no GeoNode: {len(strict_on)}"
                          + (" (MGB_STRICT_REQUIRED ativo)" if strict_on else " (adoção gradual)"))
        for name in missing:
            self.stderr.write(self.style.ERROR(f"  ausente no GeoNode: {name}"))
        for name in wrong_handler:
            self.stderr.write(self.style.WARNING(f"  handler inesperado em {name}: {live_props[name].get('geonode:handler')}"))
        for logical, native in core_missing.items():
            self.stderr.write(self.style.WARNING(
                f"  campo nativo '{native}' (mapeado de '{logical}') não existe no schema vivo; "
                f"ajuste x-geonode-core-mapping ou settings.MGB_CORE_FIELDS"))
        if missing:
            raise CommandError(
                "Há campos MGB ausentes. Confirme que 'geonode_mgb' está em INSTALLED_APPS, que o servidor foi "
                "reiniciado, que o MGBHandler consta em metadata_manager.handlers e consulte os logs (logger geonode_mgb).")
        self.stdout.write(self.style.SUCCESS("Schema vivo contém todos os campos do Perfil MGB 2.0."))

    # ------------------------------------------------------------------ #
    def _conformity(self, options: dict) -> None:
        if options.get("instance_file"):
            try:
                instance = json.loads(Path(options["instance_file"]).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise CommandError(f"Não foi possível ler {options['instance_file']}: {exc}") from exc
        else:
            session, base_url = self._session(options)
            instance = self._get_json(session, f"{base_url}/api/v2/metadata/instance/{options['pk']}")

        core_fields = self._core_fields(load_schema_file(options["schema"]))
        try:
            report = check_conformity(instance, options["kind"], core_fields)
        except (TypeError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        if options.get("as_json"):
            self.stdout.write(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        else:
            self.stdout.write(report.format())
        if not report.conforming:
            raise CommandError("Metadado não conforme com o Perfil MGB 2.0.")
