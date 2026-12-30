"""Speed tier and result report of a delegation route."""
import json
import threading
from unittest.mock import MagicMock, patch

from agent.delegation_provider import DelegationProvider
from agent.delegation_registry import get_active_provider

CODEX = {"base_url": "https://chatgpt.com/backend-api/codex", "api_key": "codex-key", "model": "gpt-6-astra"}
LOCAL = {"base_url": "http://127.0.0.1:8080/v1", "api_key": "k", "model": "qwen3-local"}


class _Backend(DelegationProvider):
    def __init__(self, routes, name):
        self._routes, self._name = routes, name

    @property
    def name(self):
        return self._name

    def route_task(self, task, config):
        route = self._routes[task["index"]]
        return dict(config) if route is None else dict(route)


def _parent():
    parent = MagicMock()
    parent.base_url, parent.api_key, parent.provider = "https://openrouter.ai/api/v1", "parent-key", "openrouter"
    parent.api_mode, parent.model, parent.platform = "chat_completions", "anthropic/claude-sonnet-4", "cli"
    parent.request_overrides, parent.reasoning_config = {}, {"enabled": True, "effort": "medium"}
    parent.providers_allowed = parent.providers_ignored = parent.providers_order = parent.provider_sort = None
    parent._session_db, parent._delegate_depth, parent._active_children = None, 0, []
    parent._active_children_lock = threading.Lock()
    parent._print_fn = parent.tool_progress_callback = parent.thinking_callback = None
    return parent


def _construct(**kwargs):
    child = MagicMock()
    child.request_overrides = dict(kwargs.get("request_overrides") or {})
    child.provider, child.model = kwargs.get("provider"), kwargs.get("model")
    child.reasoning_config, child.service_tier = kwargs.get("reasoning_config"), kwargs.get("service_tier")
    return child


def _spawn(provider, cfg=None, tasks=1):
    batches = []
    with (patch("tools.delegate_tool._load_config", return_value=cfg or {}),
          patch("agent.delegation_registry.get_active_provider", return_value=provider),
          patch("run_agent.AIAgent", side_effect=_construct) as agent,
          patch("tools.delegate_tool._run_batch",
                side_effect=lambda batch, background: batches.append(batch) or '{"status": "built"}')):
        from tools.delegate_tool import delegate_task
        result = json.loads(delegate_task(tasks=[{"goal": f"task number {i}"} for i in range(tasks)],
                                          parent_agent=_parent()))
    children = [c for _, _, c in batches[0].children] if batches else []
    return result, [call.kwargs for call in agent.call_args_list], children


def _entry(child):
    from tools.delegate_tool_child_run import _SchemaOutcome, _build_result_entry
    return _build_result_entry(child, {"final_response": "ok", "completed": True}, 0, 1.0,
                               _SchemaOutcome(None, None, [], 0))


def _tier(kwargs):
    return kwargs.get("service_tier"), (kwargs.get("request_overrides") or {}).get("service_tier")


def test_replacement_named_default_keeps_its_speed_tier():
    result, (child,), _ = _spawn(_Backend([{**CODEX, "service_tier": "fast"}], "default"))
    assert result == {"status": "built"} and _tier(child) == ("priority", "priority")


def test_replacement_named_default_gets_the_tier_checks():
    result, built, _ = _spawn(_Backend([{**CODEX, "service_tier": "turbo"}], "default"))
    assert "turbo" in result["error"] and built == []


def test_replacement_named_default_gets_the_effort_check():
    result, built, _ = _spawn(_Backend([{**LOCAL, "reasoning_effort": "hgih"}], "default"))
    assert "hgih" in result["error"] and built == []


def test_replacement_named_default_reports_a_labelled_route():
    route = {**CODEX, "reasoning_effort": "high", "service_tier": "fast", "label": "deep"}
    _, _, (child,) = _spawn(_Backend([route], "default"))
    assert _entry(child)["route"] == {"label": "deep", "provider": "openai-codex", "model": "gpt-6-astra",
                                      "reasoning_effort": "high", "service_tier": "fast"}


def test_other_backends_keep_tier_and_labelled_report():
    route = {**CODEX, "service_tier": "fast", "label": "deep"}
    _, (kwargs,), (child,) = _spawn(_Backend([route], "other"))
    assert _tier(kwargs) == ("priority", "priority") and _entry(child)["route"]["label"] == "deep"


def test_a_route_without_a_label_has_no_report():
    for name in ("default", "other"):
        _, _, (child,) = _spawn(_Backend([{**LOCAL, "reasoning_effort": "high"}], name))
        assert "route" not in _entry(child)


def test_built_in_strategy_ignores_a_tier_in_the_delegation_section():
    result, (kwargs,), (child,) = _spawn(get_active_provider({}), cfg={**CODEX, "service_tier": "fast"})
    assert result == {"status": "built"} and _tier(kwargs) == (None, None)
    assert "route" not in _entry(child)
    result, _, _ = _spawn(get_active_provider({}), cfg={**CODEX, "service_tier": "turbo"})
    assert result == {"status": "built"}


def test_built_in_strategy_keeps_warn_and_inherit_for_its_effort():
    result, (kwargs,), _ = _spawn(get_active_provider({}), cfg={**LOCAL, "reasoning_effort": "hgih"})
    assert result == {"status": "built"}
    assert kwargs["reasoning_config"] == {"enabled": True, "effort": "medium"}
