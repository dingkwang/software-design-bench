"""The model switch warning and the compressor agree on when compaction starts."""
import re
from types import SimpleNamespace

import pytest

from agent.context_compressor import ContextCompressor
from hermes_cli.context_switch_guard import merge_preflight_compression_warning
from hermes_cli.model_switch import ModelSwitchResult

WINDOWS = {"start-model": 200_000, "big-model": 1_000_000, "mid-model": 600_000, "small-model": 128_000,
           "tiny-model": 64_000}


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr("agent.context_compressor.get_model_context_length", lambda model, *a, **k: WINDOWS[model])
    monkeypatch.setattr("hermes_cli.context_switch_guard.resolve_display_context_length",
                        lambda model, *a, **k: WINDOWS[model])


def _compressor(**kwargs):
    return ContextCompressor(model="start-model", quiet_mode=True, config_context_length=200_000, **kwargs)


def _warning(compressor, model, tokens, provider="openrouter"):
    compressor.last_prompt_tokens = tokens
    result = ModelSwitchResult(success=True, new_model=model, target_provider=provider)
    merge_preflight_compression_warning(
        result, agent=SimpleNamespace(context_compressor=compressor, compression_enabled=True, base_url="", api_key=""))
    return result.warning_message or ""


def _quoted(text):
    return int(re.search(r"auto-compress at ~([\d,]+)", text).group(1).replace(",", ""))


CASES = [
    (dict(threshold_percent=0.5, threshold_tokens_cap=256_000), "big-model", "openrouter"),
    (dict(threshold_percent=0.5, threshold_tokens_cap=256_000), "small-model", "openrouter"),
    (dict(threshold_percent=0.5), "big-model", "openrouter"),
    (dict(threshold_percent=0.5), "small-model", "openrouter"),
    (dict(threshold_percent=0.5), "tiny-model", "openrouter"),
    (dict(threshold_percent=0.5, max_tokens=100_000), "mid-model", "openrouter"),
    (dict(threshold_percent=0.5, model_thresholds={"big": 0.3}), "big-model", "openrouter"),
    (dict(threshold_percent=0.5, model_thresholds={"nous:big": 0.3}), "big-model", "nous"),
    (dict(threshold_percent=0.5, model_thresholds={"nous:big": 0.3}), "big-model", "openrouter"),
    (dict(threshold_percent=0.5, model_thresholds={"start": 0.9}), "big-model", "openrouter"),
]


@pytest.mark.parametrize("config, model, provider", CASES)
def test_the_warning_quotes_the_trigger_the_switch_installs(config, model, provider):
    compressor = _compressor(**config)
    text = _warning(compressor, model, 5_000_000, provider)
    compressor.update_model(model, WINDOWS[model], provider=provider)
    assert _quoted(text) == compressor.threshold_tokens


@pytest.mark.parametrize("config, model, provider", CASES)
def test_the_warning_appears_from_that_trigger_on(config, model, provider):
    installed = _compressor(**config)
    installed.update_model(model, WINDOWS[model], provider=provider)
    assert _warning(_compressor(**config), model, installed.threshold_tokens, provider)
    assert not _warning(_compressor(**config), model, installed.threshold_tokens - 1, provider)


def test_known_values():
    assert _quoted(_warning(_compressor(threshold_percent=0.5, threshold_tokens_cap=256_000),
                            "big-model", 300_000)) == 256_000
    compressor = _compressor(threshold_percent=0.5, threshold_tokens_cap=256_000)
    compressor.update_model("big-model", 1_000_000, provider="openrouter")
    assert compressor.threshold_tokens == 256_000


def test_the_warning_changes_nothing():
    compressor = _compressor(threshold_percent=0.5, threshold_tokens_cap=256_000)
    fields = ("model", "provider", "context_length", "threshold_percent", "threshold_tokens")
    before = [getattr(compressor, name) for name in fields]
    _warning(compressor, "big-model", 300_000)
    assert [getattr(compressor, name) for name in fields] == before


def test_an_engine_that_knows_only_a_ratio_still_works():
    engine = SimpleNamespace(threshold_percent=0.5, context_length=200_000, last_prompt_tokens=0)
    assert _quoted(_warning(engine, "big-model", 600_000)) == 500_000
