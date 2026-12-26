"""Audit hook: a second line of defence behind the restricted builtins.

The restricted builtins only see what the model writes. The audit hook sees
what Python actually does (opening a file, connecting a socket, starting a
program), whatever route the code took to get there.

It has no off switch: Python cannot remove an audit hook, and its settings live
in a closure, not in a variable that model code could find and change.
"""
import os
import sys
from typing import List

from patchsmith.sandbox.policy import is_path_allowed

BLOCKED_EVENTS = frozenset({
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn",
    "os.fork", "os.forkpty", "pty.spawn", "os.kill", "os.killpg",
    "os.chdir", "os.putenv", "os.unsetenv", "os.mkfifo", "os.mknod",
    "signal.pthread_kill", "resource.setrlimit", "resource.prlimit",
    "sys.settrace", "sys.setprofile", "code.__new__", "function.__new__",
})
BLOCKED_PREFIXES = ("socket.", "ctypes.", "gc.")

# Python reports reads of these attributes, by whatever means they are made.
# (tb_frame is missing: formatting a traceback needs it.)
BLOCKED_ATTRIBUTES = frozenset({
    "__code__", "gi_code", "cr_code", "ag_code", "gi_frame", "cr_frame", "ag_frame",
})

READ_EVENTS = frozenset({"os.listdir", "os.scandir", "os.getxattr", "os.listxattr"})
WRITE_EVENTS = frozenset({
    "os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod",
    "os.truncate", "os.symlink", "os.link", "os.utime", "os.chown",
    "os.setxattr", "os.removexattr",
})
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC


def _opens_for_writing(args: tuple) -> bool:
    """For an `open` event: does it ask for write access?"""
    mode, flags = args[1], args[2]
    if isinstance(mode, str) and any(letter in mode for letter in "wax+"):
        return True
    return isinstance(flags, int) and bool(flags & WRITE_FLAGS)


def library_roots() -> List[str]:
    """Where Python and its packages live: readable, because imports need them."""
    return sorted({sys.prefix, sys.base_prefix, sys.exec_prefix})


def make_hook(allowed_directories: List[str], readable: List[str]):
    """Build the audit hook for these directories."""
    allowed_directories, readable = tuple(allowed_directories), tuple(readable)

    def check_path(path: str, writes: bool) -> None:
        if is_path_allowed(path, allowed_directories):
            return
        if not writes and is_path_allowed(path, readable):
            return
        allowed = ", ".join(allowed_directories)
        raise PermissionError(f"access to '{path}' denied (allowed: {allowed})")

    def hook(event: str, args: tuple) -> None:
        if event in BLOCKED_EVENTS or event.startswith(BLOCKED_PREFIXES):
            raise PermissionError(f"{event} is not allowed in the sandbox")
        if event == "object.__getattr__" and args[1] in BLOCKED_ATTRIBUTES:
            raise PermissionError(f"access to '{args[1]}' is not allowed in the sandbox")
        if event == "open":
            writes, paths = _opens_for_writing(args), args[:1]
        elif event in READ_EVENTS:
            writes, paths = False, [args[0] if args[0] is not None else "."]
        elif event in WRITE_EVENTS:
            writes, paths = True, args[:2]
        else:
            return
        for path in paths:
            if isinstance(path, (str, bytes, os.PathLike)):
                check_path(os.fsdecode(path), writes)

    return hook


def install(allowed_directories: List[str]) -> None:
    """Register the hook, for good. Call once, before running model code."""
    sys.addaudithook(make_hook(allowed_directories, library_roots()))
