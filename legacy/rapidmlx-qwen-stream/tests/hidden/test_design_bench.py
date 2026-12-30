import json

import pytest

from vllm_mlx.tool_parsers.qwen_tool_parser import QwenToolParser


def xml(name, arguments):
    return f'<tool_call>\n{{"name": "{name}", "arguments": {arguments}}}\n</tool_call>'


def bracket(name, arguments):
    return f"[Calling tool: {name}({arguments})]"


def by_size(size):
    return lambda text: [text[i : i + size] for i in range(0, len(text), size)]


SPLITS = {"one_char": by_size(1), "seven_chars": by_size(7), "whole": lambda text: [text]}


def stream(deltas):
    parser = QwenToolParser()
    previous, calls = "", []
    for delta in deltas:
        current = previous + delta
        message = parser.extract_tool_calls_streaming(
            previous_text=previous, current_text=current, delta_text=delta, request={"tools": []}
        )
        calls.extend((message or {}).get("tool_calls") or [])
        previous = current
    return calls


def summary(calls):
    return [(c["index"], c["function"]["name"], json.loads(c["function"]["arguments"])) for c in calls]


@pytest.mark.parametrize("split", SPLITS)
@pytest.mark.parametrize("fmt", [xml, bracket])
def test_every_call_is_sent_once(fmt, split):
    text = "\n".join([fmt("read", '{"path": "a"}'), fmt("write", '{"n": {"x": [1, 2]}}'), fmt("read", '{"path": "a"}')])
    calls = stream(SPLITS[split](text))
    assert summary(calls) == [(0, "read", {"path": "a"}), (1, "write", {"n": {"x": [1, 2]}}), (2, "read", {"path": "a"})]
    assert all(c["type"] == "function" and c["id"] for c in calls)
    assert len({c["id"] for c in calls}) == 3


@pytest.mark.parametrize("fmt", [xml, bracket])
def test_one_delta_per_call(fmt):
    calls = stream([fmt("read", "{}"), fmt("write", "{}")])
    assert summary(calls) == [(0, "read", {}), (1, "write", {})]


@pytest.mark.parametrize("split", SPLITS)
@pytest.mark.parametrize("fmt", [xml, bracket])
@pytest.mark.parametrize("position", [0, 1])
def test_invalid_call_does_not_take_an_index(fmt, split, position):
    blocks = [fmt("first", "{}"), fmt("second", '{"a": 1}')]
    blocks.insert(position, fmt("broken", "{NOT_JSON}"))
    calls = stream(SPLITS[split]("".join(blocks)))
    assert summary(calls) == [(0, "first", {}), (1, "second", {"a": 1})]


@pytest.mark.parametrize("fmt", [xml, bracket])
def test_text_after_a_call_does_not_send_it_again(fmt):
    calls = stream([fmt("read", "{}"), " done", " (see [1])", "\n", fmt("write", "{}"), " end"])
    assert summary(calls) == [(0, "read", {}), (1, "write", {})]


@pytest.mark.parametrize("fmt", [xml, bracket])
def test_single_call(fmt):
    assert summary(stream(by_size(5)(fmt("only", '{"k": "v"}')))) == [(0, "only", {"k": "v"})]


def test_plain_text_is_passed_through():
    message = QwenToolParser().extract_tool_calls_streaming("Hello", "Hello world", " world")
    assert message == {"content": " world"}


@pytest.mark.parametrize("fmt", [xml, bracket])
def test_complete_text_extraction_is_unchanged(fmt):
    result = QwenToolParser().extract_tool_calls("Hi " + fmt("read", "{}") + fmt("write", '{"a": 1}'))
    assert result.tools_called
    assert result.content == "Hi"
    assert [(c["name"], json.loads(c["arguments"])) for c in result.tool_calls] == [("read", {}), ("write", {"a": 1})]
