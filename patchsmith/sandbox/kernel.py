"""Kernel rules for the worker: the last line of defence.

The checks written in Python share a process with the code they check, so a
clever enough trick could get past them. The Linux kernel cannot be talked
round from inside the process, and neither rule can be undone once it is set:

- seccomp refuses the system calls that start programs, open network
  connections or touch other processes;
- Landlock refuses files outside the allowed directories.

Only the standard library is used (ctypes calls the C library). On a system
without these features the other layers still apply.
"""
import ctypes
import errno
import os
import platform
import struct
from typing import Dict, List

PR_SET_NO_NEW_PRIVS, PR_SET_SECCOMP, SECCOMP_MODE_FILTER = 38, 22, 2

# Per processor: its identifier in seccomp data, and the refused system calls.
_COMMON_CALLS = {"pidfd_send_signal": 424, "io_uring_setup": 425, "clone3": 435}
_ARCHITECTURES: Dict[str, tuple] = {
    "x86_64": (0xC000003E, {
        "socket": 41, "connect": 42, "clone": 56, "fork": 57, "vfork": 58,
        "execve": 59, "kill": 62, "ptrace": 101, "rt_sigqueueinfo": 129,
        "tkill": 200, "tgkill": 234, "rt_tgsigqueueinfo": 297,
        "process_vm_readv": 310, "process_vm_writev": 311, "execveat": 322,
        **_COMMON_CALLS,
    }),
    "aarch64": (0xC00000B7, {
        "ptrace": 117, "kill": 129, "tkill": 130, "tgkill": 131,
        "rt_sigqueueinfo": 138, "socket": 198, "connect": 203, "clone": 220,
        "execve": 221, "rt_tgsigqueueinfo": 240, "process_vm_readv": 270,
        "process_vm_writev": 271, "execveat": 281,
        **_COMMON_CALLS,
    }),
}

# The filter is a tiny program for the kernel's BPF machine.
LOAD, JUMP_IF_EQUAL, JUMP_IF_AT_LEAST, RETURN = 0x20, 0x15, 0x35, 0x06
ALLOW = 0x7FFF0000
REFUSE = 0x00050000 | errno.EPERM  # the call fails with "Operation not permitted"
X32_CALLS = 0x40000000  # x86_64 has a second numbering that starts here

# Landlock: system call numbers (the same on both processors) and access rights.
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
RULE_PATH = 1
READ_FILE, READ_DIR = 1 << 2, 1 << 3
READ_ONLY_FILES = ["/etc/localtime", "/dev/null"]


def _rights(version: int) -> int:
    """Every file right this Landlock version knows, as a bit mask."""
    return (1 << {1: 13, 2: 14, 3: 15, 4: 15}.get(version, 16)) - 1


def build_filter(architecture: int, calls: List[int]) -> bytes:
    """The seccomp program: refuse `calls` and foreign numberings, allow the rest."""
    def step(code, value, if_true=0, if_false=0):
        return struct.pack("HBBI", code, if_true, if_false, value)

    refuse, allow = step(RETURN, REFUSE), step(RETURN, ALLOW)
    program = [step(LOAD, 4), step(JUMP_IF_EQUAL, architecture, 1, 0), refuse]
    program += [step(LOAD, 0), step(JUMP_IF_AT_LEAST, X32_CALLS, 0, 1), refuse]
    for number in calls:
        program += [step(JUMP_IF_EQUAL, number, 0, 1), refuse]
    return b"".join(program + [allow])


def restrict_calls(libc) -> bool:
    """Install the seccomp filter. Returns False if this system has none."""
    if platform.machine() not in _ARCHITECTURES:
        return False
    architecture, calls = _ARCHITECTURES[platform.machine()]
    program = ctypes.create_string_buffer(build_filter(architecture, list(calls.values())))
    count = len(program) // 8
    header = struct.pack("HxxxxxxQ", count, ctypes.addressof(program))
    return libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, header, 0, 0) == 0


def restrict_files(libc, writable: List[str], readable: List[str]) -> bool:
    """Allow only these files and directories. Returns False without Landlock."""
    version = libc.syscall(CREATE_RULESET, None, 0, 1)
    if version < 1 or platform.machine() not in _ARCHITECTURES:
        return False
    everything = _rights(version)
    ruleset = libc.syscall(CREATE_RULESET, struct.pack("Q", everything), 8, 0)
    if ruleset < 0:
        return False
    rules = [(path, everything) for path in writable]
    rules += [(path, READ_FILE | READ_DIR) for path in readable]
    rules += [(path, READ_FILE) for path in READ_ONLY_FILES]
    try:
        for path, rights in rules:
            if not os.path.exists(path):
                continue
            descriptor = os.open(path, os.O_PATH | os.O_CLOEXEC)
            rule = struct.pack("=Qi", rights, descriptor)
            failed = libc.syscall(ADD_RULE, ruleset, RULE_PATH, rule, 0)
            os.close(descriptor)
            if failed:
                return False
        return libc.syscall(RESTRICT_SELF, ruleset, 0) == 0
    finally:
        os.close(ruleset)


def install(writable: List[str], readable: List[str]) -> Dict[str, bool]:
    """Apply both rules to this process, for good. Says which ones took effect."""
    if platform.system() != "Linux":
        return {"files": False, "calls": False}
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)  # required before either rule
    # Files first: the seccomp filter must come last, once setup is over.
    return {
        "files": restrict_files(libc, writable, readable),
        "calls": restrict_calls(libc),
    }
