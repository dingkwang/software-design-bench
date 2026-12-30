"""Behavior test. Starts a real kernel with `launch_kernel`, the way `marimo run` does."""

from __future__ import annotations

import builtins
import queue
import sys
import textwrap
import types

import pytest

from marimo._ast.app import App
from marimo._ast.app_config import _AppConfig
from marimo._config.config import DEFAULT_CONFIG
from marimo._messaging.notification import CellNotification
from marimo._messaging.serde import deserialize_kernel_message
from marimo._runtime.commands import (
    AppMetadata,
    ExecuteCellsCommand,
    StopKernelCommand,
)
from marimo._runtime.runtime import launch_kernel

SINK = "designbench_print_sink"


@pytest.fixture
def seen(monkeypatch):
    """A module the notebook can import to hand values back to the test."""
    module = types.ModuleType(SINK)
    module.seen = {}
    monkeypatch.setitem(sys.modules, SINK, module)
    monkeypatch.setitem(sys.modules, "__main__", sys.modules["__main__"])
    return module.seen


def run_notebook(*cells: str) -> list[CellNotification]:
    """Run each cell as its own request; return the cell notifications."""
    control: queue.Queue = queue.Queue()
    stream: queue.Queue = queue.Queue()
    for index, code in enumerate(cells):
        control.put(
            ExecuteCellsCommand(
                cell_ids=[f"c{index}"], codes=[textwrap.dedent(code).strip()]
            )
        )
    control.put(StopKernelCommand())
    launch_kernel(
        control_queue=control,
        set_ui_element_queue=queue.Queue(),
        completion_queue=queue.Queue(),
        input_queue=queue.Queue(),
        stream_queue=stream,
        socket_addr=None,
        is_edit_mode=False,
        configs={},
        app_metadata=AppMetadata(
            query_params={},
            filename=None,
            cli_args={},
            argv=None,
            app_config=_AppConfig(),
        ),
        user_config=DEFAULT_CONFIG,
        virtual_file_storage=None,
        redirect_console_to_browser=False,
    )
    notifications = []
    while True:
        try:
            message = stream.get_nowait()
        except queue.Empty:
            break
        if message is None:
            continue
        op = deserialize_kernel_message(message)
        if isinstance(op, CellNotification):
            notifications.append(op)
    return notifications


def console(notifications: list[CellNotification]) -> dict[str, str]:
    """Text printed to the console of each cell."""
    out: dict[str, str] = {}
    for op in notifications:
        entries = op.console
        if entries is None:
            continue
        for entry in entries if isinstance(entries, list) else [entries]:
            out[op.cell_id] = out.get(op.cell_id, "") + str(entry.data)
    return out


def test_builtins_print_is_the_real_one(seen):
    """Numba and others need the C function, not a Python function in its place."""
    run_notebook(
        f"from {SINK} import seen",
        "import marimo as mo, types",
        "seen['builtin'] = isinstance(print, types.BuiltinFunctionType)",
    )
    assert seen == {"builtin": True}


def test_print_is_the_builtin(seen):
    run_notebook(
        f"from {SINK} import seen",
        "import builtins",
        "seen['same'] = print is builtins.print",
        """
        def f():
            return print
        seen['in_function'] = f() is builtins.print
        """,
    )
    assert seen == {"same": True, "in_function": True}


def test_print_is_the_builtin_when_only_marimo_is_imported(seen):
    run_notebook(
        f"from {SINK} import seen",
        "import builtins, threading\nimport marimo as mo",
        """
        t = threading.Thread(target=lambda: None)
        t.start()
        t.join()
        seen['same'] = print is builtins.print
        """,
    )
    assert seen == {"same": True}


def test_print_is_the_builtin_in_a_script(seen):
    app = App()

    @app.cell
    def _():
        import builtins as b

        same = print is b.print
        return (same,)

    _, defs = app.run()
    assert defs["same"] is True


def test_thread_output_goes_to_the_cell_that_started_it(seen):
    out = console(
        run_notebook(
            "import marimo as mo",
            """
            t1 = mo.Thread(target=lambda: print("from one"))
            t1.start()
            t1.join()
            """,
            """
            t2 = mo.Thread(target=lambda: print("from", "two", sep="-"))
            t2.start()
            t2.join()
            """,
        )
    )
    assert out == {"c1": "from one\n", "c2": "from-two\n"}


def test_function_defined_before_the_thread(seen):
    out = console(
        run_notebook(
            "import marimo as mo",
            """
            def work():
                print("hello")
            """,
            """
            t = mo.Thread(target=work)
            t.start()
            t.join()
            """,
        )
    )
    assert out == {"c2": "hello\n"}


def test_threads_that_overlap(seen):
    out = console(
        run_notebook(
            "import marimo as mo, threading",
            "started, release = threading.Event(), threading.Event()",
            """
            def slow():
                print("a")
                started.set()
                release.wait(10)
                print("b")
            slow_thread = mo.Thread(target=slow)
            slow_thread.start()
            """,
            """
            started.wait(10)
            quick = mo.Thread(target=lambda: print("quick"))
            quick.start()
            quick.join()
            release.set()
            slow_thread.join()
            """,
        )
    )
    assert out == {"c2": "a\nb\n", "c3": "quick\n"}


def test_own_print_of_the_notebook_is_kept(seen):
    out = console(
        run_notebook(
            f"from {SINK} import seen",
            "import marimo as mo",
            """
            lines = []
            def print(*args):
                lines.append(args)
            """,
            """
            t = mo.Thread(target=lambda: print("mine"))
            t.start()
            t.join()
            seen["lines"] = list(lines)
            """,
        )
    )
    assert seen == {"lines": [("mine",)]}
    assert out == {}


def test_builtins_print_is_not_replaced(seen):
    before = builtins.print
    run_notebook(
        "import marimo as mo",
        """
        t = mo.Thread(target=lambda: print("x"))
        t.start()
        t.join()
        """,
    )
    assert builtins.print is before
