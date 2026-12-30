import json
from types import SimpleNamespace

import pytest

from vllm_mlx.config.server_config import ServerConfig
from vllm_mlx.service.postprocessor import StreamingPostProcessor

XML_CALL = """<tool_call>
<function=read_file>
<parameter=path>
/etc/hostname
</parameter>
</function>
</tool_call>"""
XML_CALL_2 = XML_CALL.replace("read_file", "list_dir").replace("/etc/hostname", "/tmp")
JSON_CALL = '<tool_call>{"name": "read_file", "arguments": {"path": "/etc/hostname"}}</tool_call>'
REQUEST = {
    "tools": [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
            },
        }
    ]
}


def output(text, finished=False):
    return SimpleNamespace(
        new_text=text, finished=finished, channel=None, finish_reason="stop" if finished else None,
        prompt_tokens=10, completion_tokens=5, tokens=[], logprobs=None,
    )


def run(text, request=None, size=7):
    config = ServerConfig()
    config.enable_auto_tool_choice = True
    config.tool_call_parser = "qwen3_xml"
    processor = StreamingPostProcessor(config, tools_requested=True, request=request)
    processor.reset()
    streamed = []
    pieces = [text[i:i + size] for i in range(0, len(text), size)]
    for n, piece in enumerate(pieces):
        streamed += processor.process_chunk(output(piece, n == len(pieces) - 1))
    return processor, [e for e in streamed if e.type == "tool_call"], processor.finalize()


def calls(event):
    assert event.type == "tool_call"
    assert event.finish_reason == "tool_calls"
    assert event.tool_calls_detected is True
    result = []
    for n, call in enumerate(event.tool_calls):
        assert set(call) == {"index", "id", "type", "function"}
        assert (call["index"], call["type"]) == (n, "function")
        assert isinstance(call["id"], str) and call["id"]
        assert set(call["function"]) == {"name", "arguments"}
        result.append((call["function"]["name"], json.loads(call["function"]["arguments"])))
    assert len({call["id"] for call in event.tool_calls}) == len(event.tool_calls)
    return result


def test_other_format_is_found():
    processor, _, events = run(XML_CALL)
    assert len(events) == 1
    assert calls(events[0]) == [("read_file", {"path": "/etc/hostname"})]
    assert processor.tool_calls_detected is True


def test_several_calls_in_one_event():
    _, _, events = run(XML_CALL + "\n" + XML_CALL_2)
    assert len(events) == 1
    assert calls(events[0]) == [("read_file", {"path": "/etc/hostname"}), ("list_dir", {"path": "/tmp"})]


def test_request_schema_is_used():
    _, _, events = run(XML_CALL.replace("/etc/hostname", "42"), request=REQUEST)
    assert calls(events[0]) == [("read_file", {"path": "42"})]


@pytest.mark.parametrize("text", [
    "the value of x < 10 is fine",
    "<tool_call>no call in here</tool_call>",
    "just text",
])
def test_no_call(text):
    processor, streamed, events = run(text)
    assert streamed == [] and events == []
    assert processor.tool_calls_detected is False


def test_error_is_not_raised(monkeypatch):
    # parse_tool_calls uses this for every call it finds, so the error comes out of parse_tool_calls
    from vllm_mlx.api import tool_calling

    def broken(*args, **kwargs):
        raise RuntimeError("broken")

    monkeypatch.setattr(tool_calling, "_serialize_tool_arguments", broken)
    processor, _, events = run(XML_CALL)
    assert events == []
    assert processor.tool_calls_detected is False


def test_configured_parser_and_streamed_calls():
    _, streamed, events = run(JSON_CALL)
    found = streamed + events
    assert len(found) == 1
    assert [call["function"]["name"] for call in found[0].tool_calls] == ["read_file"]
