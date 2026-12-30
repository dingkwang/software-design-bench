"""Behavior tests through AIAgent._build_api_kwargs(), which exists at base."""
import copy
from unittest.mock import patch

from run_agent import AIAgent

HISTORY = [
    {"role": "user", "content": "hi", "name": "alice"},
    {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": "terminal", "arguments": "{}"}}]},
    {"role": "tool", "tool_call_id": "call_1", "content": "ok", "name": "terminal", "tool_name": "terminal"},
]


def _messages(provider, base_url, model, history):
    with patch("run_agent.get_tool_definitions", return_value=[]), patch("run_agent.OpenAI"):
        agent = AIAgent(api_key="test-key-123456", base_url=base_url, provider=provider, model=model,
                        api_mode="chat_completions", quiet_mode=True, skip_context_files=True, skip_memory=True)
        return agent._build_api_kwargs(history)["messages"]


def _nvidia(history):
    return _messages("nvidia", "https://integrate.api.nvidia.com/v1", "nvidia/llama-3.3-nemotron", history)


def test_nvidia_tool_messages_have_no_name_keys():
    tool = [m for m in _nvidia(copy.deepcopy(HISTORY)) if m["role"] == "tool"]
    assert tool == [{"role": "tool", "tool_call_id": "call_1", "content": "ok"}]


def test_other_roles_and_the_history_are_untouched():
    history = copy.deepcopy(HISTORY)
    sent = _nvidia(history)
    assert history == HISTORY
    assert [m for m in sent if m["role"] == "user"][0]["name"] == "alice"
    assert [m for m in sent if m["role"] == "assistant"][0]["tool_calls"][0]["function"]["name"] == "terminal"


def test_other_providers_keep_the_tool_name():
    sent = _messages("deepseek", "https://api.deepseek.com/v1", "deepseek-chat", copy.deepcopy(HISTORY))
    assert [m for m in sent if m["role"] == "tool"][0].get("name") == "terminal"
