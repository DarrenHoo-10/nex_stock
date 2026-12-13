"""Offline coverage for Nex CLI bootstrap, config reload and system settings."""

import json
import os
import subprocess
from unittest.mock import patch

import pytest

from src.config import Config, setup_env
from src.core.nex_credentials import load_nex_credentials, managed_credentials
from src.services.screening import daily
from src.services.system_config_service import ConfigValidationError, SystemConfigService
from src.services.user_config_service import _build_env


@pytest.fixture(autouse=True)
def isolated(tmp_path):
    env = tmp_path / ".env"
    env.write_text("LOG_LEVEL=INFO\n", encoding="utf-8")
    with patch.dict(os.environ, {"ENV_FILE": str(env)}), patch.dict(managed_credentials, clear=True):
        for key in ("TUSHARE_TOKEN", "BIYING_LICENCE", "REALTIME_SOURCE_PRIORITY"):
            os.environ.pop(key, None)
        Config.reset_instance()
        yield
        Config.reset_instance()


def response(provider):
    payload = json.dumps({"provider": provider, "credential": f"fixture-{provider}"})
    return subprocess.CompletedProcess([], 0, stdout=payload.encode())


def test_managed_pair_survives_reload_without_persistence_or_disclosure():
    with patch("subprocess.run", side_effect=[response("tushare"), response("biying")]) as cli:
        load_nex_credentials()
    assert [c.args[0][4] for c in cli.call_args_list] == ["provider=tushare", "provider=biying"]
    assert all(c.kwargs["timeout"] > 0 and c.kwargs["check"] for c in cli.call_args_list)
    assert not managed_credentials.keys() & os.environ.keys()
    service = SystemConfigService()
    settings = service.get_config()
    schema = {f["key"]: f for c in service.get_schema()["categories"] for f in c["fields"]}
    assert "fixture-" not in json.dumps(settings)
    for key in managed_credentials:
        item = next(i for i in settings["items"] if i["key"] == key)
        assert item["is_masked"] and item["value"] == settings["mask_token"]
        assert not item["schema"]["is_editable"] and not schema[key]["is_editable"]
        with pytest.raises(ConfigValidationError):
            service.import_env(config_version=settings["config_version"], content=f"{key}=replacement")
    service.update(config_version=settings["config_version"], reload_now=False, items=[
        {"key": "LOG_LEVEL", "value": "DEBUG"},
        *({"key": k, "value": settings["mask_token"]} for k in managed_credentials),
    ])
    assert service.export_env()["content"].strip() == "LOG_LEVEL=DEBUG"
    setup_env(override=True)
    config = Config.get_instance()
    assert config.tushare_token == daily._tushare_token() == "fixture-tushare"
    assert config.biying_licence == "fixture-biying"
    assert config.realtime_source_priority.startswith("tushare,biying,")
    assert _build_env({})["BIYING_LICENCE"] == "fixture-biying"
    assert _build_env({"TUSHARE_TOKEN": "personal"})["TUSHARE_TOKEN"] == "personal"


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired("nex", 15), subprocess.CalledProcessError(1, "nex"),
    FileNotFoundError(), response("tushare"), subprocess.CompletedProcess([], 0, stdout=b"fixture-invalid"),
    subprocess.CompletedProcess([], 0, stdout=b'{"provider":"biying","credential":""}'),
])
def test_bad_second_credential_stops_startup_without_partial_keys_or_echo(failure):
    with patch("subprocess.run", side_effect=[response("tushare"), failure]), pytest.raises(SystemExit) as error:
        load_nex_credentials()
    assert not managed_credentials
    assert "fixture" not in str(error.value)
