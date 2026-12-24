import json
from io import StringIO
from unittest import mock

import pytest
from django.core.management import CommandError, call_command
from geonode_mgb.schema_loader import DEFAULT_SCHEMA_PATH


def test_ready_registers_all_fields_non_strict():
    from geonode_mgb.handlers import mgb_field_registry as registry

    fields = {name: item["schema"] for name, item in registry.fields().items()}
    assert len(fields) == 38
    assert all(n.startswith("mgb_") for n in fields)
    assert not any("geonode:required" in s for s in fields.values())  # MGB_STRICT_REQUIRED=False


def test_ready_is_idempotent():
    from django.apps import apps
    from geonode_mgb.handlers import mgb_field_registry as registry

    apps.get_app_config("geonode_mgb").ready()  # segunda chamada não deve duplicar nem lançar
    assert len(registry.fields()) == 38


def run(*args):
    out, err = StringIO(), StringIO()
    call_command("mgb_schema", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_cmd_validate():
    out, _ = run("validate")
    assert "Schema válido: 38 campos" in out and "8 obrigatórios" in out


def test_cmd_dump_resolved_to_file(tmp_path):
    target = tmp_path / "resolved.json"
    run("dump-resolved", "--output", str(target))
    data = json.loads(target.read_text(encoding="utf-8"))
    assert len(data) == 38 and data["mgb_status"]["geonode:required"] is True
    assert "$ref" not in target.read_text(encoding="utf-8")


def test_cmd_conformity_offline(tmp_path):
    inst = tmp_path / "i.json"
    inst.write_text(json.dumps({"title": "x"}), encoding="utf-8")
    with pytest.raises(CommandError, match="não conforme"):
        run("conformity", "--instance-file", str(inst))
    with pytest.raises(CommandError, match="Não foi possível ler"):
        run("conformity", "--instance-file", str(tmp_path / "nao.json"))


class _Resp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(response=self)

    def json(self):
        return self._payload


def live_schema(include_mgb=True):
    props = {n: {"geonode:handler": "mgb"} for n in json.load(open(
        DEFAULT_SCHEMA_PATH, encoding="utf-8"))["properties"]} if include_mgb else {}
    props.update({k: {} for k in ["title", "abstract", "purpose", "date", "date_type", "edition", "attribution",
                                  "keywords", "category", "spatial_representation_type", "extent",
                                  "temporal_extent_start", "temporal_extent_end", "data_quality_statement"]})
    return {"properties": props, "required": ["title"]}


def test_cmd_check_live_ok():
    with mock.patch("requests.Session.get", return_value=_Resp(live_schema())):
        out, err = run("check-live", "--base-url", "http://gn.test")
    assert "todos os campos" in out and err == ""


def test_cmd_check_live_missing_fields():
    with mock.patch("requests.Session.get", return_value=_Resp(live_schema(include_mgb=False))):
        with pytest.raises(CommandError, match="campos MGB ausentes"):
            run("check-live", "--base-url", "http://gn.test")


def test_cmd_check_live_http_errors():
    with mock.patch("requests.Session.get", return_value=_Resp({}, status=401)):
        with pytest.raises(CommandError, match="--token"):
            run("check-live", "--base-url", "http://gn.test")
    import requests
    with mock.patch("requests.Session.get", side_effect=requests.ConnectionError("sem rede")):
        with pytest.raises(CommandError, match="Falha de rede"):
            run("check-live", "--base-url", "http://gn.test")


def test_cmd_check_live_respects_excluded_fields(monkeypatch):
    from django.conf import settings
    monkeypatch.setattr(settings, "MGB_EXCLUDE_FIELDS", ["mgb_status"], raising=False)
    live = live_schema()
    del live["properties"]["mgb_status"]
    with mock.patch("requests.Session.get", return_value=_Resp(live)):
        out, err = run("check-live", "--base-url", "http://gn.test")
    assert "Campos MGB esperados: 37" in out
    assert err == ""
