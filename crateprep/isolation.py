"""Linux-only, one-process offline sandbox for a single Python step."""

from __future__ import annotations

import ctypes as C
import errno
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

BWRAP = "/usr/bin/bwrap"
PYTHON = "/usr/bin/python3"
PRLIMIT = "/usr/bin/prlimit"
LIB = "/usr/lib/x86_64-linux-gnu"
LOADER = "/lib64/ld-linux-x86-64.so.2"
# A deny-by-default filter, including for all networking and process creation.
ALLOW = """read write close fstat newfstatat stat lstat statx lseek pread64
readv writev mmap mprotect munmap mremap madvise brk rt_sigaction rt_sigprocmask
rt_sigreturn sigaltstack ioctl access faccessat faccessat2 open openat getdents64
readlink readlinkat getcwd chdir fchdir fcntl dup dup2 dup3 ftruncate fsync fdatasync
execve exit exit_group arch_prctl set_tid_address set_robust_list rseq futex
clock_gettime clock_nanosleep nanosleep gettimeofday getrusage times
getpid getppid gettid getuid geteuid getgid getegid getgroups getrandom
uname sysinfo sched_getaffinity prlimit64 getrlimit poll ppoll select pselect6
restart_syscall wait4""".split()
ENV = {"PATH": "/usr/bin", "LANG": "C.UTF-8", "TZ": "UTC"}


def policy(file):
    lib = C.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [C.c_uint32]
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_release.argtypes = [C.c_void_p]
    lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    lib.seccomp_export_bpf.argtypes = [C.c_void_p, C.c_int]
    ctx = lib.seccomp_init(0x00050000 | errno.EPERM)
    if not ctx:
        raise RuntimeError("Cannot initialize seccomp")
    try:
        for name in ALLOW:
            nr = lib.seccomp_syscall_resolve_name(name.encode())
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0) != 0:
                raise RuntimeError("Cannot allow " + name)
        if lib.seccomp_export_bpf(ctx, file.fileno()) != 0:
            raise RuntimeError("Cannot export seccomp policy")
        file.seek(0)
    finally:
        lib.seccomp_release(ctx)


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def runtime():
    if sys.platform != "linux" or platform.machine() != "x86_64" or os.geteuid() == 0:
        raise RuntimeError("Requires non-root Linux x86-64")
    for path in (BWRAP, PYTHON, PRLIMIT, LOADER):
        if not Path(path).is_file():
            raise RuntimeError("Unavailable runtime component " + path)

    def version(command):
        return subprocess.check_output(
            [command, "--version"], env=ENV, timeout=5, text=True
        ).strip()

    return dict(
        backend=version(BWRAP),
        python=version(PYTHON),
        kernel=platform.release(),
        python_sha256=sha(PYTHON),
        bwrap_sha256=sha(BWRAP),
        policy_sha256=hashlib.sha256(" ".join(ALLOW).encode()).hexdigest(),
    )


def execute(script, inputs, outputs, limits):
    """All paths refer to a private staging tree, never the caller's crate."""
    py = Path(PYTHON).resolve()
    stdlib = Path("/usr/lib") / py.name
    if not stdlib.is_dir():
        raise RuntimeError("Missing system Python standard library")
    with tempfile.TemporaryFile() as filt:
        policy(filt)
        cmd = [
            PRLIMIT,
            "--core=0",
            "--nofile=64",
            f"--cpu={limits['cpu_seconds']}",
            f"--as={limits['memory_mib'] * 1048576}",
            f"--fsize={limits['file_mib'] * 1048576}",
            "--",
            BWRAP,
            "--unshare-user",
            "--unshare-pid",
            "--unshare-uts",
            "--unshare-ipc",
            "--disable-userns",
            "--cap-drop",
            "ALL",
            "--new-session",
            "--die-with-parent",
            "--clearenv",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "--setenv",
            "TZ",
            "UTC",
            "--dir",
            "/work",
            "--chdir",
            "/work",
            "--ro-bind",
            str(py),
            PYTHON,
            "--ro-bind",
            str(stdlib),
            str(stdlib),
            "--ro-bind",
            LOADER,
            LOADER,
        ]
        for name in (
            "libc.so.6",
            "libm.so.6",
            "libz.so.1",
            "libexpat.so.1",
            "libcrypto.so.3",
            "libbz2.so.1.0",
            "liblzma.so.5",
            "libffi.so.8",
            "libuuid.so.1",
            "libpthread.so.0",
            "libdl.so.2",
            "libgcc_s.so.1",
        ):
            p = Path(LIB) / name
            if p.is_file():
                cmd += ["--ro-bind", str(p), "/lib/x86_64-linux-gnu/" + name]
        for path, host in inputs.items():
            cmd += ["--ro-bind", str(host), "/work/" + path]
        for path, host in outputs.items():
            cmd += ["--bind", str(host), "/work/" + path]
        cmd += [
            "--remount-ro",
            "/",
            "--seccomp",
            str(filt.fileno()),
            "--",
            PYTHON,
            "-I",
            "-S",
            "-B",
            "/work/" + script,
        ]
        try:
            with open(os.devnull, "r+b") as null:
                p = subprocess.run(
                    cmd,
                    env=ENV,
                    cwd="/",
                    pass_fds=(filt.fileno(),),
                    stdin=null,
                    stdout=null,
                    stderr=null,
                    timeout=limits["wall_seconds"],
                )
            return p.returncode
        except subprocess.TimeoutExpired:
            return None


PROBE = """import socket,os,errno
def denied(fn):
    try:fn()
    except OSError as e:
        if e.errno in (errno.EPERM, errno.EACCES,errno.EROFS):return
    raise SystemExit(2)
denied(socket.socket)
denied(os.fork)
denied(lambda:open('probe.py','ab'))
denied(lambda:open('extra','w'))
if os.path.exists('/proc/self') or os.path.exists('/etc/passwd'):raise SystemExit(3)
with open('ok','wb') as f:f.write(b'isolated')
"""


def preflight():
    info = runtime()
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        script = p / "probe.py"
        out = p / "ok"
        script.write_text(PROBE)
        out.touch()
        code = execute(
            "probe.py",
            {"probe.py": script},
            {"ok": out},
            dict(cpu_seconds=2, wall_seconds=5, memory_mib=128, file_mib=1),
        )
        if code != 0 or out.read_bytes() != b"isolated":
            raise RuntimeError(
                "Isolation preflight failed. Check Bubblewrap, seccomp and user namespace support."
            )
    return info
