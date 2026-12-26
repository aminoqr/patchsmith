"""The modules model code sees: filtered copies, never the real ones.

A real module leaks everything it imported itself: `typing.sys` is the real
`sys`, and `sys.modules` is the whole program. A copy holds only the public
names, and any module among them must be on the allowlist as well.
"""
import _string
import functools
import operator
import string
import sys
import types
import typing
from typing import Callable, Dict

from patchsmith.sandbox.errors import SandboxSecurityError
from patchsmith.sandbox.names import check_name


class SafeModule(types.ModuleType):
    """A filtered copy of a module."""

    def __getattr__(self, name):
        raise AttributeError(
            f"module '{self.__name__}' has no attribute '{name}', "
            "or it is not allowed in the sandbox"
        )


# Some allowed modules can look up an attribute by its name, which would get
# around FORBIDDEN_NAMES. The versions below check the name first. They return
# plain functions on purpose: type(operator.attrgetter("x")) would otherwise
# give back the unguarded class.

def _attrgetter(*names):
    for name in names:
        for part in name.split(".") if type(name) is str else [name]:
            check_name(part)
    getter = operator.attrgetter(*names)
    return lambda obj: getter(obj)


def _methodcaller(name, *args, **kwargs):
    check_name(name)
    caller = operator.methodcaller(name, *args, **kwargs)
    return lambda obj: caller(obj)


def _update_wrapper(wrapper, wrapped, assigned=functools.WRAPPER_ASSIGNMENTS,
                    updated=functools.WRAPPER_UPDATES):
    """functools.update_wrapper, limited to the attributes it copies by default."""
    # `is`, not `==`: the model could pass an object that claims to be equal.
    if assigned is not functools.WRAPPER_ASSIGNMENTS or updated is not functools.WRAPPER_UPDATES:
        raise SandboxSecurityError("custom 'assigned' or 'updated' names are not allowed")
    if isinstance(wrapped, type):
        updated = ()  # a class's __dict__ holds the readers of forbidden attributes
    return functools.update_wrapper(wrapper, wrapped, assigned, updated)


def _wraps(wrapped, assigned=functools.WRAPPER_ASSIGNMENTS, updated=functools.WRAPPER_UPDATES):
    return lambda wrapper: _update_wrapper(wrapper, wrapped, assigned, updated)


def _get_field(self, field_name, args, kwargs):
    """string.Formatter.get_field, checking every attribute name in the field."""
    first, rest = _string.formatter_field_name_split(field_name)
    obj = self.get_value(first, args, kwargs)
    for is_attribute, key in rest:
        if is_attribute:
            check_name(key)
            obj = getattr(obj, key)
        else:
            obj = obj[key]
    return obj, first


def _make_formatter() -> type:
    """A copy of string.Formatter, not a subclass: super() would reach the original."""
    members = dict(vars(string.Formatter))
    members.pop("__dict__")
    members.pop("__weakref__")
    members["get_field"] = _get_field
    return type("Formatter", (), members)


# Real object -> its replacement, wherever it shows up. None removes it: these
# evaluate annotations given as text, without validate_ast ever seeing them.
_REPLACEMENTS = [
    (operator.attrgetter, _attrgetter),
    (operator.methodcaller, _methodcaller),
    (functools.update_wrapper, _update_wrapper),
    (functools.wraps, _wraps),
    (functools.singledispatch, None),
    (functools.singledispatchmethod, None),
    (string.Formatter, _make_formatter()),
    (typing.get_type_hints, None),
]


def _replace(value):
    """Swap an unsafe library object for its safe version (None: leave it out)."""
    for real, replacement in _REPLACEMENTS:
        if value is real:
            return replacement
    return value


class ModuleCopies:
    """Builds and remembers the filtered copy of each module."""

    def __init__(self, is_allowed: Callable[[str], bool]):
        self._is_allowed = is_allowed
        self._copies: Dict[str, SafeModule] = {}

    def get(self, name: str) -> SafeModule:
        """The copy of the already imported module `name`.

        If `name` itself is not allowed (`import os.path` with only "os.path"
        on the list), the copy holds nothing but its allowed submodules.
        """
        if name in self._copies:
            return self._copies[name]
        real = sys.modules[name]
        copy = self._copies[name] = SafeModule(name, real.__doc__)
        members = vars(copy)
        for attribute, value in list(vars(real).items()):
            if attribute.startswith("_"):
                continue
            if isinstance(value, types.ModuleType):
                source = self._allowed_module(f"{name}.{attribute}", value)
                if source:
                    members[attribute] = self.get(source)
            elif self._is_allowed(name) and (value is None or _replace(value) is not None):
                members[attribute] = _replace(value)
        if hasattr(real, "__all__"):
            copy.__all__ = [item for item in real.__all__ if item in members]
        return copy

    def _allowed_module(self, submodule: str, value: types.ModuleType):
        """The allowed name `value` can be imported under, or None."""
        for candidate in (submodule, value.__name__):
            if sys.modules.get(candidate) is value and self._is_allowed(candidate):
                return candidate
        return None

    def link(self, name: str) -> None:
        """After `import a.b.c`, make a.b.c reachable from the copy of `a`."""
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(self.get(parent), child, self.get(name))
            self.link(parent)
