"""Attribute and variable names that model code may never use.

Each one is a step from an ordinary object towards the real interpreter.
"""
from patchsmith.sandbox.errors import SandboxSecurityError

FORBIDDEN_NAMES = frozenset({
    # From an object to its class, and from there to every other class.
    "__class__", "__base__", "__bases__", "__mro__", "mro", "__subclasses__",
    "__dict__", "__getattribute__",
    # From a function or a frame to the module it lives in.
    "__globals__", "__builtins__", "__closure__", "__self__", "__import__",
    "__loader__", "__spec__",
    "f_globals", "f_builtins", "f_back", "f_locals",
    "tb_frame", "gi_frame", "cr_frame", "ag_frame",
    # Code objects, which could be run without passing validate_ast.
    "__code__", "f_code", "gi_code", "cr_code", "ag_code",
    "__forward_code__", "_evaluate",
    # Library helpers that hand out attributes the checks never see.
    "__reduce__", "__reduce_ex__", "__match_args__", "_convert_",
})


def check_name(name) -> None:
    """Raise SandboxSecurityError if `name` may not be used.

    Only a real `str` is accepted: a subclass could override `__eq__` and
    `__hash__` to look harmless here and still name something forbidden.
    """
    if type(name) is not str:
        raise SandboxSecurityError("attribute names must be plain strings in the sandbox")
    if name in FORBIDDEN_NAMES:
        raise SandboxSecurityError(f"access to '{name}' is not allowed")
