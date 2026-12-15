"""Opt-in process-wide network restrictions for Crate Studio entry points."""

import ctypes as C
import errno
import os
import platform
import sys


def add_option(parser):
    parser.add_argument(
        "--offline", action="store_true", default=False,
        help="Require Linux x86-64 network restrictions (also CRATEPREP_OFFLINE=1)",
    )


def requested(args):
    value = os.environ.get("CRATEPREP_OFFLINE", "0")
    if value not in ("0", "1"):
        raise ValueError("CRATEPREP_OFFLINE must be 0 or 1")
    if not (args.offline or value == "1"):
        return False
    if getattr(args, "online", False) or getattr(args, "resolve_dois", False):
        raise ValueError("Offline mode forbids --online and --resolve-dois")
    return True


def restrict():
    """Install before opening project data. New threads and children inherit it."""
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise OSError("Offline enforcement requires x86-64 Linux")
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
    )
    try:
        lib = C.CDLL("libseccomp.so.2")
        lib.seccomp_init.argtypes = [C.c_uint32]
        lib.seccomp_init.restype = C.c_void_p
        lib.seccomp_release.argtypes = [C.c_void_p]
        lib.seccomp_load.argtypes = [C.c_void_p]
        lib.seccomp_attr_set.argtypes = [C.c_void_p, C.c_int, C.c_uint32]
        lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
        lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    except (OSError, AttributeError) as exc:
        raise OSError("Offline enforcement requires libseccomp.so.2") from exc

    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise OSError("Cannot initialize offline enforcement")
    try:
        # SCMP_FLTATR_CTL_TSYNC includes already-running library threads.
        if lib.seccomp_attr_set(ctx, 4, 1):
            raise OSError("Cannot synchronize offline enforcement")
        for name in (b"socket", b"connect", b"io_uring_setup"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, number, 0):
                raise OSError("Cannot configure offline enforcement")
        if lib.seccomp_load(ctx):
            raise OSError("Kernel rejected offline enforcement")
    finally:
        lib.seccomp_release(ctx)
