"""Behavior tests: closing a viewer window must not end a chat's session."""
from unittest.mock import MagicMock

import pytest

from tui_gateway import server


@pytest.fixture
def close(monkeypatch):
    def run(row):
        db = MagicMock()
        db.get_session.return_value = row
        monkeypatch.setattr(server, "_get_db", lambda: db)
        notified = []
        monkeypatch.setattr(server, "_notify_session_boundary", lambda *a, **k: notified.append(a))
        agent = MagicMock()
        agent.session_id = "s1"
        server._finalize_session({"agent": agent, "history": [{"role": "user", "content": "x"}],
                                  "history_lock": None, "session_key": "s1"}, end_reason="ws_orphan_reap")
        assert notified
        agent.commit_memory_session.assert_called_once()
        return [c.args for c in db.end_session.call_args_list]

    return run


@pytest.mark.parametrize("source", ["telegram", "discord", "whatsapp", "slack", "signal", "email", "sms",
                                    "feishu", "qqbot", "irc", "teams", "line", "Telegram"])
def test_chat_sessions_stay_open(close, source):
    assert close({"id": "s1", "source": source}) == []


@pytest.mark.parametrize("source", ["tui", "cli", "desktop", "cron", "subagent", "local", "api_server", "webhook",
                                    "", None, "some-benchmark-run"])
def test_other_sessions_end(close, source):
    assert close({"id": "s1", "source": source}) == [("s1", "ws_orphan_reap")]


def test_session_without_row_ends(close):
    assert close(None) == [("s1", "ws_orphan_reap")]
