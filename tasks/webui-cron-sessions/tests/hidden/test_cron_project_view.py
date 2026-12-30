"""Runs the real server and the real sessions.js against each other."""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# (session_id, project_id, number of messages, extra fields)
SESSIONS = [
    ("web1", None, 2, {}),
    ("web2", "work", 2, {}),
    ("cron_a", "cronjobs", 2, {"source_tag": "cron"}),
    ("cron_b", "cronjobs", 1, {}),
    ("run1", "work", 3, {"source_tag": "cron"}),
    ("cron_unassigned", None, 2, {"source_tag": "cron"}),
    ("cron_empty", "cronjobs", 0, {"source_tag": "cron"}),
]

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [file, base] = process.argv.slice(2);
class El {
  constructor() { this.children = []; this.dataset = {}; this.value = ''; this.className = ''; this.textContent = '';
    this.scrollTop = 0; this.clientHeight = 520;
    this.style = {setProperty() {}, removeProperty() {}};
    this.classList = {add() {}, remove() {}, toggle() {}, contains() { return false; }}; }
  appendChild(c) { this.children.push(c); return c; }
  insertBefore(c) { this.children.unshift(c); return c; }
  set innerHTML(v) { this.children = []; }
  get innerHTML() { return ''; }
  get firstChild() { return this.children[0] || null; }
  querySelector() { return null; } querySelectorAll() { return []; }
  matches() { return false; } contains() { return false; } closest() { return null; }
  addEventListener() {} removeEventListener() {} setAttribute() {} removeAttribute() {} remove() {} focus() {}
  getBoundingClientRect() { return {top: 0, left: 0, width: 0, height: 0}; }
}
const els = {};
const byId = id => els[id] || (els[id] = new El());
const store = {};
const ctx = {
  console: {...console, warn: (...a) => { console.error(...a); if (a[0] === 'renderSessionList') process.exit(1); }}, URL, URLSearchParams, Promise, Date, Math, JSON, Map, Set,
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  requestAnimationFrame: () => 0, cancelAnimationFrame() {},
  $: byId, S: {session: null, busy: false, messages: []}, INFLIGHT: {}, t: k => k, esc: s => s, showToast() {},
  localStorage: {getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; }},
  document: {createElement: () => new El(), getElementById: byId, querySelector: () => null, querySelectorAll: () => [],
    addEventListener() {}, removeEventListener() {}, body: new El(), documentElement: new El(), hidden: false, visibilityState: 'visible'},
  navigator: {}, location: {pathname: '/', search: '', href: base, origin: base}, history: {replaceState() {}, pushState() {}},
  EventSource: class { addEventListener() {} close() {} },
  addEventListener() {}, removeEventListener() {}, matchMedia: () => ({matches: false, addEventListener() {}}),
  api: async p => (await fetch(new URL(p, base))).json(),
};
ctx.window = ctx; ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
(async () => {
  const rows = el => [...(el.dataset.sid ? [el.dataset.sid] : []), ...el.children.flatMap(rows)];
  const out = {};
  for (const view of ['all', '__none__', 'cronjobs', 'work', 'other']) {
    ctx.__view = view === 'all' ? null : view;
    vm.runInContext('_activeProject = __view', ctx);
    await vm.runInContext('renderSessionList()', ctx);
    out[view] = rows(byId('sessionList')).sort();
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
"""


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    state = tmp_path_factory.mktemp("state")
    (state / "workspace").mkdir()
    (state / "cron").mkdir()
    sessions = state / "sessions"
    sessions.mkdir()
    now = time.time()
    for n, (sid, project, count, extra) in enumerate(SESSIONS):
        data = {
            "session_id": sid,
            "title": f"Session {sid}",
            "workspace": str(state / "workspace"),
            "model": "openai/gpt-5.4-mini",
            "created_at": now - n,
            "updated_at": now - n,
            "project_id": project,
            "profile": "default",
            "messages": [
                {"role": "user" if i % 2 == 0 else "assistant", "content": f"text {i}", "timestamp": now - n}
                for i in range(count)
            ],
            **extra,
        }
        (sessions / f"{sid}.json").write_text(json.dumps(data), encoding="utf-8")
    projects = [
        {"project_id": pid, "name": pid, "color": None, "profile": "default", "created_at": now}
        for pid in ("cronjobs", "work", "other")
    ]
    (state / "projects.json").write_text(json.dumps(projects), encoding="utf-8")
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_", "OPENAI", "ANTHROPIC"))}
    env.update(
        HERMES_WEBUI_PORT=str(port),
        HERMES_WEBUI_HOST="127.0.0.1",
        HERMES_WEBUI_STATE_DIR=str(state),
        HERMES_WEBUI_DEFAULT_WORKSPACE=str(state / "workspace"),
        HERMES_WEBUI_DEFAULT_MODEL="openai/gpt-5.4-mini",
        HERMES_HOME=str(state),
        HERMES_BASE_HOME=str(state),
        HERMES_CONFIG_PATH=str(state / "config.yaml"),
        HERMES_WEBUI_PASSWORD="",
        HERMES_WEBUI_TEST_NETWORK_BLOCK="1",
        AWS_EC2_METADATA_DISABLED="true",
    )
    log = open(state / "server.log", "w")
    proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env, stdout=log, stderr=log)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(base + "/health", timeout=2).read()
            break
        except OSError:
            assert proc.poll() is None, (state / "server.log").read_text()
            time.sleep(0.25)
    yield base, sessions
    proc.terminate()
    proc.wait(timeout=10)


def views(base):
    node = shutil.which("node")
    assert node, "node is required"
    script = ROOT / "static" / "sessions.js"
    run = subprocess.run([node, "-", str(script), base], input=HARNESS, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.splitlines()[-1])


@pytest.fixture(scope="module", params=["files", "index"])
def shown(request, server):
    base, sessions = server
    index = sessions / "_index.json"
    if request.param == "files":
        index.unlink(missing_ok=True)
    else:
        for _ in range(40):
            urllib.request.urlopen(base + "/api/sessions", timeout=10).read()
            if index.exists():
                break
            time.sleep(0.25)
        assert index.exists()
    return views(base)


def test_default_view_has_no_cron_sessions(shown):
    assert shown["all"] == ["web1", "web2"]


def test_unassigned_view_has_no_cron_sessions(shown):
    assert shown["__none__"] == ["web1"]


def test_project_view_shows_its_cron_sessions(shown):
    assert shown["cronjobs"] == ["cron_a", "cron_b"]


def test_project_view_shows_cron_and_other_sessions(shown):
    assert shown["work"] == ["run1", "web2"]


def test_other_project_is_empty(shown):
    assert shown["other"] == []
