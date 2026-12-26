"""Rules that decide what sandboxed code may do."""
import builtins
import sys
import os
import ast
from fnmatch import fnmatchcase
from typing import List

from patchsmith.models import SandboxConfig
from patchsmith.sandbox.errors import SandboxSecurityError
from patchsmith.sandbox.modules import ModuleCopies
from patchsmith.sandbox.names import FORBIDDEN_NAMES, check_name


def is_import_allowed(name: str, allowlist: List[str]) -> bool:
    """Return True if module `name` matches an entry of the allowlist.

    An entry is a glob pattern: "re" allows exactly "re", and
    "collections.*" allows "collections.abc" but not "collections" itself.
    """
    return any(fnmatchcase(name, pattern) for pattern in allowlist)


# Modules that Python's own C code imports behind the scenes on behalf of an
# allowed module (datetime.strptime needs _strptime, datetime.strftime needs time).
# Such an import arrives with fromlist == [] (an empty list); a `import x`
# statement passes None and `from x import y` passes a tuple, so the model's own
# `import time` is still refused.
HIDDEN_IMPORTS = frozenset({"_strptime", "time"})


def _is_hidden_import(name: str, fromlist) -> bool:
    return name in HIDDEN_IMPORTS and isinstance(fromlist, list) and not fromlist


def make_guarded_import(allowlist: List[str]):
    """Build a replacement for __import__ that enforces the allowlist.

    Model code gets a filtered copy of each module (see modules.py).
    """
    real_import = builtins.__import__
    copies = ModuleCopies(lambda name: is_import_allowed(name, allowlist))

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level > 0:
            raise SandboxSecurityError("relative imports are not allowed in the sandbox")
        if _is_hidden_import(name, fromlist):
            return real_import(name, None, None, fromlist, 0)
        if type(name) is not str or not is_import_allowed(name, allowlist):
            raise SandboxSecurityError(f"import of '{name}' is not allowed")
        real_import(name, None, None, fromlist or (), 0)
        copies.link(name)
        if not fromlist:
            return copies.get(name.partition(".")[0])
        module = copies.get(name)
        for item in fromlist:
            submodule = f"{name}.{item}"
            if item == "*" or item in vars(module):
                continue
            if submodule in sys.modules and is_import_allowed(submodule, allowlist):
                copies.link(submodule)
                continue
            # Python would fall back to sys.modules, so stop here.
            raise SandboxSecurityError(
                f"import of '{submodule}' is not allowed (or it does not exist)"
            )
        return module

    return guarded_import


DISABLED_BUILTINS = (
    "eval", "exec", "compile", "input", "breakpoint",
    "globals", "locals", "vars", "exit", "quit", "help",
    "license", "copyright", "credits",
)


def _disabled(name: str):
    """Build a stand-in for a forbidden builtin that always raises."""
    def stub(*args, **kwargs):
        raise SandboxSecurityError(f"builtin '{name}' is disabled in the sandbox")
    return stub


def make_safe_builtins(config: SandboxConfig) -> dict:
    """Return a copy of the builtins with dangerous ones disabled."""
    safe = dict(vars(builtins))
    for name in DISABLED_BUILTINS:
        safe[name] = _disabled(name)
    safe["__import__"] = make_guarded_import(config.authorized_imports)
    safe["open"] = make_guarded_open(config.allowed_directories)
    for name in ("__loader__", "__spec__"):
        safe.pop(name, None)
    for name in ATTRIBUTE_BUILTINS:
        safe[name] = _guard_attribute_builtin(getattr(builtins, name), name)

    return safe

def is_path_allowed(path: str, allowed_directories: List[str]) -> bool:
    """Return True if `path` resolves to a location inside an allowed directory."""
    real = os.path.realpath(path)
    for directory in allowed_directories:
        allowed = os.path.realpath(directory)
        if os.path.commonpath([real, allowed]) == allowed:
            return True
    return False


def make_guarded_open(allowed_directories: List[str]):
    """Build a replacement for open() that only touches allowed directories."""
    real_open = builtins.open

    def guarded_open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        if type(file) not in (str, bytes):
            raise SandboxSecurityError("open() accepts only file paths in the sandbox")
        path = os.fsdecode(file)
        if not is_path_allowed(path, allowed_directories):
            allowed = ", ".join(allowed_directories)
            raise SandboxSecurityError(f"access to '{path}' denied (allowed: {allowed})")
        return real_open(path, mode, buffering, encoding, errors, newline)

    return guarded_open


# getattr("__cl" + "ass__") builds the name at run time, so the AST check cannot
# see it. These wrappers check the final name instead.
ATTRIBUTE_BUILTINS = ("getattr", "hasattr", "setattr", "delattr")


def _guard_attribute_builtin(real_function, name: str):
    """Wrap getattr/hasattr/setattr/delattr so they refuse forbidden names."""
    def guarded(obj, attribute, *args):
        check_name(attribute)
        return real_function(obj, attribute, *args)
    guarded.__name__ = name
    return guarded


def _names_in(node: ast.AST):
    """Every identifier written directly in `node`.

    Reading all text fields, not only Name and Attribute, also covers the names
    bound by `import x as y`, `except E as y`, `def y`, `case y` and so on.
    """
    if isinstance(node, ast.Constant):
        return
    for _, value in ast.iter_fields(node):
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str):
                yield from item.split(".")


def validate_ast(code: str) -> None:
    """Raise SandboxSecurityError if code uses a name that can escape the sandbox.

    A SyntaxError from ast.parse is not caught here: the caller reports it.
    """
    for node in ast.walk(ast.parse(code)):
        line = getattr(node, "lineno", "?")
        for name in _names_in(node):
            if name in FORBIDDEN_NAMES:
                raise SandboxSecurityError(f"access to '{name}' is not allowed (line {line})")
        # `case C(x)` reads whichever attributes C.__match_args__ lists.
        if isinstance(node, ast.MatchClass) and node.patterns:
            raise SandboxSecurityError(
                f"positional class patterns are not allowed, name the attributes (line {line})"
            )
