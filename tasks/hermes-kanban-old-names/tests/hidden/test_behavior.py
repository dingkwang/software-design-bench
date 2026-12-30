"""Older parameter names of the kanban tools."""
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from tools import kanban_tools
from tools.registry import registry


@pytest.fixture
def board(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for key in ("HERMES_KANBAN_TASK", "HERMES_KANBAN_DB", "HERMES_KANBAN_BOARD", "HERMES_KANBAN_RUN_ID"):
        monkeypatch.delenv(key, raising=False)
    from hermes_cli import kanban_db, kanban_db_connect
    kanban_db._INITIALIZED_PATHS.clear()
    kanban_db.init_db()
    return SimpleNamespace(db=kanban_db, connect=kanban_db_connect.connect_closing, tmp=tmp_path)


def _call(tool, **args):
    return json.loads(registry.dispatch(tool, args))


def _project(board):
    from hermes_cli import projects_db
    repo = board.tmp / "repo"
    repo.mkdir()
    with contextlib.closing(projects_db.connect()) as conn:
        return projects_db.create_project(conn, name="Widget", primary_path=str(repo))


@pytest.mark.parametrize("name", ["project", "project_id"])
def test_a_task_can_be_filed_under_a_project_with_both_names(board, name):
    project = _project(board)
    created = _call("kanban_create", title="x", assignee="builder", **{name: project})
    assert created.get("ok"), created
    with board.connect() as conn:
        assert board.db.get_task(conn, created["task_id"]).project_id == project


def test_create_still_takes_a_session_id(board):
    created = _call("kanban_create", title="x", assignee="builder", session_id="s-1")
    assert created.get("ok"), created


@pytest.mark.parametrize("name", ["filename", "title"])
def test_a_url_attachment_can_be_named_with_both_names(board, monkeypatch, name):
    @contextlib.contextmanager
    def stream(method, url, **kwargs):
        yield httpx.Response(200, headers={"content-type": "text/plain"}, content=b"data",
                             request=httpx.Request(method, url))
    monkeypatch.setattr(httpx, "stream", stream)
    monkeypatch.setattr("tools.url_safety.is_safe_url", lambda url: True)
    with board.connect() as conn:
        task = board.db.create_task(conn, title="t", assignee="builder")
    attached = _call("kanban_attach_url", task_id=task, url="https://example.com/raw/1", **{name: "report.txt"})
    assert "error" not in attached, attached
    with board.connect() as conn:
        assert [a.filename for a in board.db.list_attachments(conn, task)] == ["report.txt"]


@pytest.mark.parametrize("tool", [entry[0] for entry in kanban_tools._TOOLS])
def test_other_unknown_parameters_are_still_refused(tool):
    foreign = [] if tool in ("kanban_create",) else ["project_id", "session_id"]
    for name in ["misspelled_argument", *foreign]:
        if name in registry.get_schema(tool)["parameters"]["properties"]:
            continue
        error = _call(tool, **{name: "v"}).get("error", "")
        assert "unknown parameter" in error and name in error


def test_the_old_names_are_not_offered(board):
    for tool, name in (("kanban_create", "project_id"), ("kanban_attach_url", "title")):
        assert name not in registry.get_schema(tool)["parameters"]["properties"]
        refusal = _call(tool, misspelled_argument="v")["error"]
        assert name not in refusal.split("Valid parameters:")[1].replace("project,", "")
