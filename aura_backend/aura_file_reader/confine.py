"""Shuts a process off from every network before it opens a stranger's file.

A seccomp filter that only lets ``socket()`` make local (AF_UNIX) sockets, which LibreOffice needs to
talk to itself. It holds for the process and everything it starts, and cannot be taken off again. The
filter follows ``aura_sandbox_broker/guest/confine.py``, which blocks one family; this allows one.
"""

from __future__ import annotations

import ctypes
import os
import platform
import resource

__all__ = ["confine", "hide_from_others"]

AF_UNIX = 1
EPERM, ENOSYS = 1, 38
PR_SET_DUMPABLE, PR_SET_SECCOMP, PR_SET_NO_NEW_PRIVS, SECCOMP_MODE_FILTER = 4, 22, 38, 2
RET_ALLOW, RET_ERRNO = 0x7FFF0000, 0x00050000
LOAD, JUMP_EQUAL, JUMP_AT_LEAST, RETURN = 0x20, 0x15, 0x35, 0x06
NR_OFFSET, ARCH_OFFSET, FIRST_ARGUMENT_OFFSET = 0, 4, 16

# machine -> (audit architecture, socket, io_uring_setup, ptrace, first number of a foreign ABI)
MACHINES = {
    "x86_64": (0xC000003E, 41, 425, 101, 0x40000000),
    "aarch64": (0xC00000B7, 198, 425, 117, 0x40000000),
}


class _Instruction(ctypes.Structure):
    _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8), ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]


class _Program(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint16), ("filter", ctypes.POINTER(_Instruction))]


def confine(*, largest_file: int = 400 * 1024 * 1024) -> None:
    """Raises rather than leave the process open: the caller must not go on."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (largest_file, largest_file))
    architecture, socket_call, uring_call, ptrace_call, foreign = MACHINES[platform.machine()]
    # Jumps count from the following instruction.
    steps = [
        (LOAD, 0, 0, ARCH_OFFSET),                 # 0
        (JUMP_EQUAL, 0, 8, architecture),          # 1  another ABI -> 10
        (LOAD, 0, 0, NR_OFFSET),                   # 2
        (JUMP_AT_LEAST, 6, 0, foreign),            # 3  x32 numbers -> 10
        (JUMP_EQUAL, 6, 0, uring_call),            # 4  -> 11
        (JUMP_EQUAL, 4, 0, ptrace_call),           # 5  -> 10
        (JUMP_EQUAL, 0, 2, socket_call),           # 6  anything else -> 9
        (LOAD, 0, 0, FIRST_ARGUMENT_OFFSET),       # 7
        (JUMP_EQUAL, 0, 1, AF_UNIX),               # 8  any other family -> 10
        (RETURN, 0, 0, RET_ALLOW),                 # 9
        (RETURN, 0, 0, RET_ERRNO | EPERM),         # 10
        (RETURN, 0, 0, RET_ERRNO | ENOSYS),        # 11
    ]
    instructions = (_Instruction * len(steps))(*[_Instruction(*step) for step in steps])
    program = _Program(len(steps), instructions)
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, None, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "no_new_privs")
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.byref(program), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "seccomp")


def hide_from_others() -> None:
    """The service's own memory and environment hold its secret. After this no other process of the
    same user can look at them through ``/proc``."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "dumpable")
    for name in ("READER_SECRET",):
        os.environ.pop(name, None)
