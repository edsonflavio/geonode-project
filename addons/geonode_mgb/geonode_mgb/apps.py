# -*- coding: utf-8 -*-
"""Configuração do app: registra os campos do Perfil MGB 2.0 no MGBHandler ao iniciar o Django.

Configurações (todas opcionais, em ``settings.py`` / ``local_settings.py`` do projeto):

    MGB_ENABLED = True               # False desativa o registro sem remover o app
    MGB_SCHEMA_PATH = None           # caminho de um schema alternativo (padrão: o que acompanha o app)
    MGB_SCHEMA_ORDERING = "none"     # "none" (ao final) ou "chain" (encadeia com geonode:after)
    MGB_SCHEMA_ANCHOR = "abstract"   # campo nativo após o qual o 1º campo MGB entra (modo "chain")
    MGB_STRICT_REQUIRED = False      # True aplica geonode:required aos elementos obrigatórios do perfil
    MGB_EXCLUDE_FIELDS = []          # campos mgb_* a não registrar
    MGB_FAIL_FAST = False            # True interrompe a inicialização se o registro falhar
"""
from __future__ import annotations

import logging

from django.apps import AppConfig
from django.core.exceptions import ImproperlyConfigured

LOGGER = logging.getLogger(__name__)


class MGBConfig(AppConfig):
    name = "geonode_mgb"
    label = "geonode_mgb"
    default_auto_field = "django.db.models.BigAutoField"
    verbose_name = "Perfil de Metadados Geoespaciais do Brasil (MGB 2.0)"

    _registered = False

    def ready(self) -> None:
        from django.conf import settings

        from .schema_loader import MGBSchemaError, register_mgb_fields
        from .handlers import MGBHandler, mgb_field_registry
        from .form_profiles import fields_for_profile
        from geonode.metadata.manager import metadata_manager

        if not getattr(settings, "MGB_ENABLED", True):
            LOGGER.info("Perfil MGB 2.0 desativado (MGB_ENABLED=False).")
            return
        if MGBConfig._registered:  # ready() pode ser chamado mais de uma vez em alguns runners
            return

        try:
            profile = getattr(settings, "METADATA_FORM_PROFILE", "mgb2")
            include = fields_for_profile(profile)
        except ValueError as exc:
            raise ImproperlyConfigured(str(exc)) from exc
        if profile == "geonode":
            LOGGER.info("Formulário de metadados nativo do GeoNode selecionado.")
            return

        fail_fast = bool(getattr(settings, "MGB_FAIL_FAST", False))
        try:
            report = register_mgb_fields(
                registry=mgb_field_registry,
                path=getattr(settings, "MGB_SCHEMA_PATH", None),
                ordering=getattr(settings, "MGB_SCHEMA_ORDERING", "none"),
                anchor=getattr(settings, "MGB_SCHEMA_ANCHOR", "abstract"),
                strict_required=bool(getattr(settings, "MGB_STRICT_REQUIRED", False)),
                exclude=getattr(settings, "MGB_EXCLUDE_FIELDS", ()),
                include=include,
            )
        except MGBSchemaError as exc:
            LOGGER.error("Perfil MGB 2.0 não foi registrado: %s", exc)
            if fail_fast:
                raise ImproperlyConfigured(f"Perfil MGB 2.0: {exc}") from exc
            return

        metadata_manager.add_handler("mgb", MGBHandler)
        MGBConfig._registered = True
        if report.failed:
            message = "; ".join(f"{name}: {err}" for name, err in report.failed.items())
            LOGGER.error("Perfil MGB 2.0: %d campo(s) não registrado(s): %s", len(report.failed), message)
            if fail_fast:
                raise ImproperlyConfigured(f"Perfil MGB 2.0: falha ao registrar campos: {message}")

        self._connect_catalogue_signal()

    @staticmethod
    def _connect_catalogue_signal() -> None:
        try:
            from django.db.models.signals import post_save
            from geonode.base.models import ResourceBase

            from .models import MGBField
            from .signals import patch_resource_catalogue
        except ImportError:
            LOGGER.info("Sincronização ISO do catálogo indisponível neste ambiente de teste.")
            return

        post_save.connect(
            lambda sender, instance, **kwargs: patch_resource_catalogue(instance),
            sender=MGBField,
            dispatch_uid="geonode_mgb.patch_mgb_field_catalogue",
            weak=False,
        )
        post_save.connect(
            lambda sender, instance, **kwargs: patch_resource_catalogue(instance),
            sender=ResourceBase,
            dispatch_uid="geonode_mgb.patch_resource_catalogue",
            weak=False,
        )
