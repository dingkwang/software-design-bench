"""Behavior tests: MoA presets in the gateway /model picker."""
import types

import pytest
import yaml

from hermes_cli import model_switch

CFG = {"moa": {"default_preset": "default", "presets": {"default": {"enabled": True}, "smart": {"enabled": True}}}}


def _row(slug, models):
    return {"slug": slug, "name": slug.title(), "is_current": False, "is_user_defined": False,
            "models": models, "total_models": len(models), "source": "built-in"}


@pytest.fixture
def base(monkeypatch):
    rows = [_row("minimax", ["MiniMax-M3"]), _row("gemini", ["gemini-3-flash"])]
    monkeypatch.setattr(model_switch, "list_authenticated_providers", lambda **kw: [dict(r) for r in rows])
    return rows


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return tmp_path


def _config(monkeypatch, cfg):
    """A real config file, so it does not matter how the code reads the config."""
    import os
    from pathlib import Path

    path = Path(os.environ["HERMES_HOME"]) / "config.yaml"
    old = yaml.safe_load(path.read_text()) if path.exists() else {}
    path.write_text(yaml.safe_dump({**old, **cfg}, sort_keys=False))


def test_moa_row_comes_first(monkeypatch, base):
    _config(monkeypatch, CFG)
    out = model_switch.list_picker_providers(current_provider="minimax", max_models=50, include_moa=True)
    assert [r["slug"] for r in out] == ["moa", "minimax", "gemini"]
    moa = out[0]
    assert moa["name"] == "Mixture of Agents"
    assert moa["models"] == ["default", "smart"]
    assert moa["total_models"] == 2
    assert moa["is_current"] is False


def test_same_fields_as_cli_and_dashboard(monkeypatch, base):
    from hermes_cli import inventory

    _config(monkeypatch, CFG)
    ctx = inventory.ConfigContext(current_provider="moa", current_model="", current_base_url="",
                                  user_providers={}, custom_providers=[])
    cli = [r for r in inventory.build_models_payload(ctx)["providers"] if r["slug"] == "moa"]
    chat = [r for r in model_switch.list_picker_providers(current_provider="moa", include_moa=True)
            if r["slug"] == "moa"]
    assert len(cli) == len(chat) == 1
    for key in ("slug", "name", "is_current", "is_user_defined", "models", "total_models", "source",
                "authenticated", "auth_type", "warning"):
        assert chat[0][key] == cli[0][key], key


@pytest.mark.parametrize("current", ["moa", "MoA"])
def test_is_current(monkeypatch, base, current):
    _config(monkeypatch, CFG)
    out = model_switch.list_picker_providers(current_provider=current, include_moa=True)
    assert out[0]["is_current"] is True


def test_only_one_moa_row(monkeypatch):
    _config(monkeypatch, CFG)
    monkeypatch.setattr(model_switch, "list_authenticated_providers",
                        lambda **kw: [_row("minimax", ["m"]), _row("moa", ["stale"])])
    out = model_switch.list_picker_providers(include_moa=True)
    assert [r["slug"] for r in out] == ["moa", "minimax"]
    assert out[0]["models"] == ["default", "smart"]


def test_unreadable_config_changes_nothing(monkeypatch, base):
    def boom(*a, **k):
        raise RuntimeError("bad yaml")

    for name in ("load_config", "read_raw_config", "load_config_readonly"):
        monkeypatch.setattr(f"hermes_cli.config.{name}", boom, raising=False)
    out = model_switch.list_picker_providers(include_moa=True)
    assert [r["slug"] for r in out] == ["minimax", "gemini"]


def test_default_is_unchanged(monkeypatch, base):
    _config(monkeypatch, CFG)
    assert [r["slug"] for r in model_switch.list_picker_providers()] == ["minimax", "gemini"]


@pytest.mark.asyncio
async def test_gateway_picker_gets_presets(monkeypatch, base, tmp_path):
    from gateway.config import Platform
    from tests.gateway import test_model_command_async_offload as h

    monkeypatch.setattr("gateway.run._hermes_home", tmp_path)
    (tmp_path / "config.yaml").write_text("model:\n  default: gpt-5.5\n  provider: openrouter\n")
    _config(monkeypatch, CFG)
    seen = {}

    class Adapter(h._FakePickerAdapter):
        async def send_model_picker(self, **kwargs):
            seen.update(kwargs)
            return types.SimpleNamespace(success=True)

    runner = h._make_runner()
    runner.adapters = {Platform.TELEGRAM: Adapter()}
    monkeypatch.setattr(runner, "_thread_metadata_for_source", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(runner, "_reply_anchor_for_event", lambda *a, **k: None, raising=False)
    await runner._handle_model_command(h._make_event())
    assert seen["providers"][0]["slug"] == "moa"
