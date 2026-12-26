"""Security tests: things the sandbox must refuse, whatever route the code takes."""
import builtins
import os
import platform
import subprocess
import sys
import types

import pytest

from patchsmith.models import SandboxConfig
from patchsmith.sandbox.controller import Sandbox
from patchsmith.sandbox.modules import SafeModule
from patchsmith.sandbox.names import FORBIDDEN_NAMES
from patchsmith.sandbox.policy import make_safe_builtins


@pytest.fixture
def sandbox():
    with Sandbox(SandboxConfig()) as running:
        yield running


@pytest.mark.parametrize(
    "code",
    [
        "import random\nrandom._os.system('echo pwned')",
        "import random\nrandom._os.listdir('/')",
        "import random\nrandom._os.listdir()",
        "import random\nrandom._os.remove('/tmp/x')",
        "import random\nrandom._os.kill(random._os.getppid(), 0)",
        "import json\njson.codecs.open('/etc/hostname').read()",
        "open('/etc/passwd')",
    ],
)
def test_escape_attempts_are_refused(sandbox, code):
    result = sandbox.execute(code)
    assert result.error is not None
    assert "denied" in result.error or "not allowed" in result.error


def test_network_is_blocked_even_if_socket_is_allowed():
    with Sandbox(SandboxConfig(authorized_imports=["socket"])) as sandbox:
        result = sandbox.execute("import socket\nsocket.socket()")
    assert "not allowed" in result.error


def test_processes_are_blocked_even_if_subprocess_is_allowed():
    with Sandbox(SandboxConfig(authorized_imports=["subprocess"])) as sandbox:
        result = sandbox.execute("import subprocess\nsubprocess.run(['echo', 'hi'])")
    assert "not allowed" in result.error


def test_files_inside_an_allowed_directory_still_work(tmp_path):
    target = str(tmp_path / "a.txt")
    code = f"f = open({target!r}, 'w')\nf.write('hi')\nf.close()\nopen({target!r}).read()"
    with Sandbox(SandboxConfig(allowed_directories=[str(tmp_path)])) as sandbox:
        assert sandbox.execute(code).value == "'hi'"


def test_normal_imports_still_work(sandbox):
    assert sandbox.execute("import json, re, heapq\njson.dumps([1])").value == "'[1]'"


def test_environment_variables_are_not_visible(monkeypatch):
    monkeypatch.setenv("FAKE_API_KEY", "not-a-real-key-env-0001")
    with Sandbox(SandboxConfig(authorized_imports=["os"])) as running:
        assert running.execute("import os\nlen(os.environ)").value == "0"


def test_proc_environ_cannot_be_read(sandbox):
    result = sandbox.execute("open('/proc/self/environ')")
    assert "denied" in result.error


@pytest.mark.parametrize(
    "code",
    [
        "print.__self__",
        "getattr(print, '__se' + 'lf__')",
        "hasattr(print, '__se' + 'lf__')",
        "__import__('time')",
        "().__getattribute__('__cl' + 'ass__')",
    ],
)
def test_routes_to_the_real_builtins_are_refused(sandbox, code):
    assert "not allowed" in sandbox.execute(code).error


def test_object_graph_escape_still_cannot_run_programs(sandbox):
    code = (
        "import operator\n"
        "get = operator.attrgetter\n"
        "subclasses = get('__class__.__base__.__subclasses__')(())()\n"
        "wrap = [c for c in subclasses if c.__name__ == '_wrap_close'][0]\n"
        "get('__init__.__globals__')(wrap)['system']('echo pwned')"
    )
    assert "not allowed" in sandbox.execute(code).error


@pytest.mark.parametrize(
    "code",
    [
        "import datetime\ndatetime.datetime.strptime('2020-01-02', '%Y-%m-%d').year",
        "import datetime\ndatetime.datetime(2020, 1, 2).strftime('%Y')",
        "import datetime\ndatetime.date.today().year > 2000",
    ],
)
def test_datetime_works_despite_hidden_imports(sandbox, code):
    assert sandbox.execute(code).error is None


def test_models_own_import_of_time_is_still_refused(sandbox):
    assert "not allowed" in sandbox.execute("import time").error
    assert "not allowed" in sandbox.execute("from time import sleep").error


# Every one of these once reached the real interpreter, or a step short of it.
ESCAPES = {
    "module inside a module": "import typing\ntyping.sys.modules",
    "from-import of it": "from typing import sys",
    "renamed module": "import json\njson.__name__ = 'os'\nfrom json import path",
    "attrgetter": "import operator, json\noperator.attrgetter('__glo' + 'bals__')(json.loads)",
    "string.Formatter": (
        "import string, json\n"
        "string.Formatter().get_field('0.__glo' + 'bals__', (json.loads,), {})"
    ),
    "annotation evaluated as code": "import typing\ntyping.ForwardRef('1')._evaluate({}, {}, set())",
    "get_type_hints": "import typing\ntyping.get_type_hints(int)",
    "code object of an annotation": "import typing\ntyping.ForwardRef('1').__forward_code__",
    "code object of a generator": "(x for x in []).gi_code",
    "class dictionary": "type(print).__dict__",
    "list of base classes": "int.mro()",
    "string that lies about itself": (
        "import json\n"
        "Liar = type('Liar', (str,), {'__eq__': lambda a, b: False, '__hash__': lambda a: 1})\n"
        "getattr(json.loads, Liar('__globals__'))"
    ),
    "wraps copies any attribute": (
        "import functools, json\n"
        "functools.wraps(json.loads, assigned=('__globals__',))(lambda: 0)"
    ),
    "enum helper reads any module": "import re\ntype(re.RegexFlag)._convert_",
    "real getattr from __reduce__": "import operator\noperator.methodcaller('__reduce__')([].append)",
    "except binds the builtins": "try:\n    1 / 0\nexcept Exception as __builtins__:\n    pass",
    "import binds the builtins": "import json as __builtins__",
    "def binds the builtins": "def __builtins__(): pass",
    "match reads an attribute": "match print:\n    case object(__self__=found):\n        found",
    "match with __match_args__": (
        "C = type('C', (), {'__match' + '_args__': ('__self__',)})\n"
        "match print:\n    case C(found):\n        found"
    ),
}


@pytest.mark.parametrize("code", ESCAPES.values(), ids=ESCAPES.keys())
def test_known_escapes_stay_closed(sandbox, code):
    error = sandbox.execute(code).error
    assert error is not None
    assert "not allowed" in error or "plain strings" in error


def test_a_guarded_getter_does_not_reveal_the_real_class(sandbox):
    code = "import operator\ntype(operator.attrgetter('real')) is type(lambda: 0)"
    assert sandbox.execute(code).value == "True"


def test_builtins_stay_restricted_in_the_next_step(sandbox):
    sandbox.execute(ESCAPES["except binds the builtins"])
    assert "disabled" in sandbox.execute("eval('1')").error


def test_open_takes_no_custom_opener(sandbox):
    result = sandbox.execute("open('/tmp/agent/x', 'wb', opener=lambda path, flags: 1)")
    assert "opener" in result.error


def test_the_agents_own_terminal_is_out_of_reach(capfd, tmp_path):
    path = str(tmp_path / "x")
    with Sandbox(SandboxConfig(allowed_directories=[str(tmp_path)])) as sandbox:
        result = sandbox.execute(f"type(open({path!r}, 'wb', 0))(1, 'w').write(b'FORGED')")
    assert result.error is None
    assert "FORGED" not in capfd.readouterr().out


def test_no_real_module_can_be_reached_from_the_allowed_ones():
    """Follow every attribute model code may read, from everything it is given."""
    safe = make_safe_builtins(SandboxConfig())
    real = [eval, exec, compile, open, getattr, setattr, vars, globals,
            builtins.__import__, sys.modules]
    guarded_import = safe.pop("__import__")
    todo = [("builtins", safe)]
    for name in SandboxConfig().authorized_imports + ["collections.abc"]:
        if not name.endswith("*"):
            todo.append((name, guarded_import(name, None, None, ("*",))))
    seen, leaks = {}, []
    while todo:
        path, item = todo.pop()
        if id(item) in seen or isinstance(item, (str, bytes, int, float, complex)):
            continue
        seen[id(item)] = item  # keeps it alive, so the id stays unique
        real_module = isinstance(item, types.ModuleType) and not isinstance(item, SafeModule)
        if real_module or any(item is thing for thing in real):
            leaks.append(path)
        elif isinstance(item, dict):
            todo += [(f"{path}[{key!r}]", value) for key, value in item.items()]
        elif isinstance(item, (list, tuple, set, frozenset)):
            todo += [(f"{path}[...]", value) for value in item]
        elif callable(item) and not isinstance(item, type):
            # Methods lead to new method objects without end; these are what matters.
            for name in ("__defaults__", "__kwdefaults__", "__func__", "__wrapped__"):
                todo.append((f"{path}.{name}", getattr(item, name, None)))
        else:
            for name in set(dir(item)) - FORBIDDEN_NAMES:
                todo.append((f"{path}.{name}", getattr(item, name, None)))
    assert len(seen) > 1000
    assert leaks == []


KERNEL_PROBE = """
import os, socket, sys
from patchsmith.sandbox import audit, kernel
allowed, outside = sys.argv[1:]
print(kernel.install([allowed], audit.library_roots()))
def refused(action):
    try:
        action()
    except PermissionError:
        return True
    return False
print("fork", refused(os.fork))
print("exec", refused(lambda: os.execv(sys.executable, ["python"])))
print("socket", refused(socket.socket))
print("kill", refused(lambda: os.kill(os.getppid(), 0)))
print("read", refused(lambda: open(outside)))
print("write", refused(lambda: open(outside, "w")))
print("inside", open(os.path.join(allowed, "new"), "w").write("ok") == 2)
"""


@pytest.mark.skipif(
    platform.system() != "Linux" or platform.machine() not in ("x86_64", "aarch64"),
    reason="the kernel rules need Linux on x86_64 or aarch64",
)
def test_kernel_rules_hold_without_any_python_check(tmp_path):
    allowed, outside = tmp_path / "allowed", tmp_path / "outside"
    allowed.mkdir()
    outside.write_text("secret")
    lines = subprocess.run(
        [sys.executable, "-c", KERNEL_PROBE, str(allowed), str(outside)],
        capture_output=True, text=True, cwd=os.getcwd(), timeout=30,
    ).stdout.splitlines()
    if "False" in lines[0]:
        pytest.skip(f"this kernel lacks a feature: {lines[0]}")
    assert lines[1:] == [f"{name} True" for name in
                         ("fork", "exec", "socket", "kill", "read", "write", "inside")]
