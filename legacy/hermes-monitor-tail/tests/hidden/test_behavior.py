"""The Ctrl+T monitor's detail view never waits for the gateway while it paints."""
import asyncio
import threading
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from hermes_cli import cli_subagent_monitor, gateway_tools
from hermes_cli.gateway_agent import GatewayAgent
from hermes_cli.gateway_client import GatewayRPCError
from hermes_cli.gateway_connection import GatewayConnection


class DesignBenchClock:
    """The time the monitor and its gateway view see; a poll moves it."""
    def __init__(self):
        self.now = time.time()

    def time(self):
        return self.now

    monotonic = time

    def __getattr__(self, name):
        return getattr(time, name)


class DesignBenchGateway:
    def __init__(self):
        self.events = asyncio.Queue()
        self.tails = 0
        self.text = "step 1\n"
        self.error = None

    async def rpc(self, method, *, _timeout=None, **params):
        if method == "subagent.list":
            return {"subagents": [{"subagent_id": "sa-1", "goal": "Audit the parser", "status": "running",
                                   "started_at": time.time(), "last_tool": "read_file"}], "delegations": []}
        if method == "subagent.tail":
            self.tails += 1
            if self.error:
                raise self.error
            return {"subagent_id": params["subagent_id"], "available": True, "text": self.text, "truncated": False}
        return {}


@pytest.fixture
def setup(monkeypatch):
    from tools import delegate_tool_registry
    monkeypatch.setattr(delegate_tool_registry, "_active_subagents", {})
    monkeypatch.setattr(cli_subagent_monitor.procs, "process_rows", lambda now: [])
    clock = DesignBenchClock()
    monkeypatch.setattr(cli_subagent_monitor, "time", clock)
    monkeypatch.setattr(gateway_tools, "time", clock)
    server = DesignBenchGateway()

    @asynccontextmanager
    async def connect():
        yield server
    connection = GatewayConnection(connect=connect)
    connection.start(5)
    connection.state("s")
    agent = GatewayAgent(connection=connection, session_id="s")
    gateway_tools.bind(agent)
    cli = SimpleNamespace(agent=agent, _agent_running=True, _invalidate=lambda: None)
    monitor = cli_subagent_monitor.SubagentMonitor(cli)
    monitor.refresh()
    yield monitor, server
    connection.close()
    gateway_tools._view = None


class DesignBenchScreen:
    def __init__(self, monitor, pipe):
        output = DummyOutput()
        output.get_size = lambda: Size(rows=14, columns=80)
        self.monitor, self.pipe, self.frames, self.clock = monitor, pipe, 0, cli_subagent_monitor.time
        monitor.app = self.app = cli_subagent_monitor.build_monitor_application(monitor, input=pipe, output=output)

        def painted(_app):
            self.frames += 1
        self.app.after_render += painted
        self.task = asyncio.create_task(self.app.run_async())

    async def until(self, condition):
        async with asyncio.timeout(5):
            while not condition():
                await asyncio.sleep(0.01)

    async def paint(self, times=1):
        for _ in range(times):
            before = self.frames
            self.app.invalidate()
            await self.until(lambda: self.frames > before)

    async def press(self, key):
        before = self.frames
        self.pipe.send_text(key)
        await self.until(lambda: self.frames > before)
        await self.paint()

    async def poll(self):
        """One poll of the background thread, some seconds after the last one."""
        self.clock.now += 5
        thread = threading.Thread(target=self.monitor.tick)
        thread.start()
        await self.until(lambda: not thread.is_alive())
        await self.paint()

    @property
    def text(self):
        return self.app.current_buffer.text


def _drive(monitor, scenario):
    async def run():
        with create_pipe_input() as pipe:
            screen = DesignBenchScreen(monitor, pipe)
            await screen.paint()
            await scenario(screen)
            pipe.send_text("\x03")
            await asyncio.wait_for(screen.task, 5)
    asyncio.run(run())


def test_painting_never_asks_and_the_poll_fetches(setup):
    monitor, server = setup

    async def scenario(screen):
        await screen.press("\r")
        await screen.paint(3)
        assert server.tails == 0
        await screen.poll()
        assert server.tails == 1 and screen.text == "step 1\n"
        await screen.paint(3)
        assert server.tails == 1
        server.text = "step 1\nstep 2\n"
        await screen.poll()
        assert server.tails == 2 and screen.text == "step 1\nstep 2\n"
    _drive(monitor, scenario)


def test_the_tail_is_fetched_only_while_the_detail_view_is_open(setup):
    monitor, server = setup

    async def scenario(screen):
        await screen.poll()
        assert server.tails == 0
        await screen.press("\r")
        await screen.poll()
        assert server.tails == 1
        await screen.press("\x1b")
        await screen.poll()
        assert server.tails == 1
        await screen.press("\r")
        await screen.poll()
        assert server.tails == 2
    _drive(monitor, scenario)


def test_steering_does_not_close_the_detail_view(setup):
    monitor, server = setup

    async def scenario(screen):
        await screen.press("\r")
        await screen.press("s")
        await screen.poll()
        assert server.tails == 1
        await screen.press("\x1b")
        await screen.poll()
        assert server.tails == 2 and screen.text == "step 1\n"
    _drive(monitor, scenario)


def test_a_failing_gateway_does_not_stop_the_view(setup):
    monitor, server = setup
    server.error = GatewayRPCError("unavailable")

    async def scenario(screen):
        await screen.press("\r")
        await screen.poll()
        await screen.paint(3)
        assert server.tails == 1
        server.error = None
        await screen.poll()
        assert screen.text == "step 1\n"
    _drive(monitor, scenario)
