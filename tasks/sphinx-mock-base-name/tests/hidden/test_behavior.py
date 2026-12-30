"""Behavior tests: names of mocked classes."""
import sys
from typing import List, Optional

import pytest

from sphinx.ext.autodoc.mock import ismock, mock
from sphinx.util.typing import restify, stringify

from .test_ext_autodoc import do_autodoc

SOURCE = '''
import fakelib.nn
from fakelib.nn import Module

class Kernel(fakelib.nn.Module):
    """doc"""

class Nested(fakelib.nn.Module.Inner):
    """doc"""

class Two(Module, fakelib.Other):
    """doc"""
'''


@pytest.fixture
def fake():
    with mock(["fakelib"]):
        import fakelib.nn
        yield fakelib


def test_restify(fake):
    assert restify(fake.nn.Module) == ":py:class:`fakelib.nn.Module`"
    assert restify(fake.nn.Module.Inner) == ":py:class:`fakelib.nn.Module.Inner`"
    assert restify(List[fake.nn.Module]).endswith("[:py:class:`fakelib.nn.Module`]")
    assert ":py:class:`fakelib.nn.Module`" in restify(Optional[fake.nn.Module])


def test_stringify(fake):
    assert stringify(fake.nn.Module) == "fakelib.nn.Module"
    assert stringify(fake.nn.Module.Inner) == "fakelib.nn.Module.Inner"
    assert stringify(List[fake.nn.Module]) == "List[fakelib.nn.Module]"


def test_mocks_still_work(fake):
    assert ismock(fake) and ismock(fake.nn.Module) and ismock(fake.nn.Module())
    assert repr(fake.nn.Module) == "fakelib.nn.Module"
    assert repr(fake.nn.Module.method) == "fakelib.nn.Module.method"
    assert len(fake.nn.Module) == 0 and list(fake.nn.Module) == []

    class Sub(fake.nn.Module):
        """docstring"""

        def meth(self):
            return 1

    assert Sub.__name__ == "Sub" and Sub.__doc__ == "docstring" and Sub().meth() == 1

    @fake.decorator
    def func():
        """docstring"""

    assert func.__sphinx_decorator_args__[0].__doc__ == "docstring"


@pytest.mark.sphinx("html", testroot="ext-autodoc")
@pytest.mark.parametrize("name, bases", [
    ("Kernel", ["fakelib.nn.Module"]),
    ("Nested", ["fakelib.nn.Module.Inner"]),
    ("Two", ["fakelib.nn.Module", "fakelib.Other"]),
])
def test_bases(app, tmp_path, monkeypatch, name, bases):
    (tmp_path / "fake_target.py").write_text(SOURCE)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "fake_target", raising=False)
    app.config.autodoc_mock_imports = ["fakelib"]
    lines = do_autodoc(app, "class", "fake_target." + name, {"show-inheritance": None})
    [line] = [line for line in lines if "Bases:" in line]
    assert line.strip() == "Bases: " + ", ".join(":py:class:`%s`" % b for b in bases)
    monkeypatch.delitem(sys.modules, "fake_target", raising=False)
