"""How long WhatsApp and Weixin hold text back before they answer."""
import pytest

from gateway.config import Platform, PlatformConfig
from gateway.platforms.event import MessageEvent, MessageType
from gateway.platforms.weixin import WeixinAdapter
from gateway.session import SessionSource
from plugins.platforms.whatsapp.adapter import WhatsAppAdapter

ADAPTERS = [(WhatsAppAdapter, Platform.WHATSAPP), (WeixinAdapter, Platform.WEIXIN)]


def _delays(adapter_cls, platform, **extra):
    adapter = adapter_cls(PlatformConfig(enabled=True, extra=extra))
    source = SessionSource(platform=platform, chat_id="c", chat_type="dm", user_id="u")

    def after(length):
        event = MessageEvent(text="x" * length, message_type=MessageType.TEXT, source=source)
        event._last_chunk_len = length
        return adapter._text_batch_delay_for(event)
    return after(5), after(100_000)


@pytest.fixture(params=ADAPTERS, ids=["whatsapp", "weixin"])
def delays(request, monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return lambda short=None, split=None: _delays(*request.param, **{
        key: value for key, value in (("text_batch_delay_seconds", short), ("text_batch_split_delay_seconds", split))
        if value is not None})


def test_defaults(delays):
    assert delays() == (0.3, 1.0)


def test_configured_values(delays):
    assert delays("0.5", 1.5) == (0.5, 1.5)
    assert delays(2, 4) == (2.0, 4.0)


def test_values_above_the_maximum_are_lowered(delays):
    assert delays("2.5", 7) == (2.0, 4.0)


def test_zero_answers_each_message_at_once(delays):
    assert delays(0) == (0.0, 1.0)
    assert delays(0, 0) == (0.0, 0.0)


def test_the_wait_after_a_split_is_never_the_shorter_one(delays):
    assert delays(1.5) == (1.5, 1.5)
    assert delays(1.5, 0.2) == (1.5, 1.5)


@pytest.mark.parametrize("bad", ["garbage", "nan", "inf", -1, [], "-0.5"])
def test_unusable_values_mean_the_default(delays, bad):
    assert delays(bad, bad) == (0.3, 1.0)
