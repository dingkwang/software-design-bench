"""Behavior tests through agent.account_usage.fetch_account_usage(), which exists at base."""
from datetime import datetime, timezone

import httpx
import pytest

from agent.account_usage import fetch_account_usage

URL = "https://opencode.ai/zen/go/v1/usage"
PAYLOAD = {"usage": {
    "rolling": {"status": "ok", "percent": 3, "resetsAt": "2026-09-16T21:44:55.176Z"},
    "weekly": {"status": "ok", "percent": 41, "resetsAt": "2026-09-21T00:00:00.000Z"},
    "monthly": {"status": "ok", "percent": 12, "resetsAt": None}}}


@pytest.fixture
def server(monkeypatch, tmp_path):
    """Route every httpx.Client request to an in-memory server; no network, clean home."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    state = {"status": 200, "body": PAYLOAD, "requests": []}

    def handler(request):
        state["requests"].append(request)
        return httpx.Response(state["status"], json=state["body"])

    real = httpx.Client.__init__
    monkeypatch.setattr(httpx.Client, "__init__",
                        lambda self, *a, **k: real(self, *a, **{**k, "transport": httpx.MockTransport(handler)}))
    return state


def _fetch(**kw):
    return fetch_account_usage("opencode-go", **{"base_url": "https://opencode.ai/zen/go", "api_key": "go-key", **kw})


def test_three_windows_with_percent_and_reset(server):
    snap = _fetch()
    assert snap is not None and snap.provider == "opencode-go"
    assert [(w.label, w.used_percent) for w in snap.windows] == [
        ("Rolling window", 3.0), ("Weekly", 41.0), ("Monthly", 12.0)]
    assert snap.windows[1].reset_at == datetime(2026, 9, 21, tzinfo=timezone.utc)
    assert snap.windows[2].reset_at is None
    (request,) = server["requests"]
    assert str(request.url) == URL and request.headers["authorization"] == "Bearer go-key"


def test_missing_windows_are_left_out(server):
    server["body"] = {"usage": {"rolling": {"status": "ok"}, "monthly": {"percent": 0, "resetsAt": None}}}
    assert [(w.label, w.used_percent) for w in _fetch().windows] == [("Monthly", 0.0)]


def test_http_failure_does_not_raise(server):
    server["status"] = 500
    assert _fetch() is None


def test_no_key_means_no_block_and_no_request(server):
    assert _fetch(api_key=None) is None
    assert server["requests"] == []


def test_unknown_provider_still_has_no_block(server):
    assert fetch_account_usage("deepseek", base_url="https://api.deepseek.com", api_key="k") is None
    assert server["requests"] == []
