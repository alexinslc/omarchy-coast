#!/usr/bin/env python3
"""Descriptor-safe I/O, bounded processes, and a pinned Coast .so build.

Paths are walked from / with O_NOFOLLOW. Reads are nonblocking and size-capped.
Writes go through an exclusive same-directory temp, fsync, and replace. Helper
processes run in their own group with a deadline and a live output cap.
"""

from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import re
import secrets
import select
import shlex
import signal
import stat
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

PLUGIN_ID = "io.github.alexinslc.coast"
REQUIRE_LINE = 'require("hypr.coast")'
SYSTEMD_UNIT = "omarchy-coast-watch.service"

GXX = "/usr/bin/g++"
PKG_CONFIG = "/usr/bin/pkg-config"
HYPRCTL = "/usr/bin/hyprctl"
SYSTEMCTL = "/usr/bin/systemctl"
OMARCHY = "/usr/bin/omarchy"
GIT = "/usr/bin/git"

ALLOWED_TOOLS = frozenset({GXX, PKG_CONFIG, HYPRCTL, SYSTEMCTL, OMARCHY, GIT})

PKG_CONFIG_PACKAGES = (
    "pixman-1",
    "libdrm",
    "hyprland",
    "libinput",
    "libudev",
    "wayland-server",
    "xkbcommon",
)
BUILD_FILES = (
    "src/plugin.cpp",
    "src/physics.cpp",
    "src/policy.cpp",
    "src/physics.hpp",
    "src/policy.hpp",
    "src/types.hpp",
)
CXX_SOURCES = ("src/plugin.cpp", "src/physics.cpp", "src/policy.cpp")
SRC_ALLOW = frozenset(Path(name).name for name in BUILD_FILES)
COMPILER_FLAGS = (
    "-O2",
    "-shared",
    "-fPIC",
    "-std=c++26",
    "-DWLR_USE_UNSTABLE",
    "-Wno-c++11-narrowing",
    "--no-gnu-unique",
)

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
READ_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW
WRITE_EXCL_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW
LOCK_FLAGS = os.O_RDWR | os.O_CREAT | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW

MAX_LUA_BYTES = 1 * 1024 * 1024
MAX_COAST_LUA_BYTES = 64 * 1024
MAX_UNIT_BYTES = 16 * 1024
MAX_HELPER_BYTES = 256 * 1024
MAX_JSON_BYTES = 16 * 1024
MAX_HYPRCTL_BYTES = 256 * 1024
MAX_COMPILE_LOG = 256 * 1024
MAX_GIT_ARCHIVE = 2 * 1024 * 1024
MAX_SO_BYTES = 32 * 1024 * 1024
MIN_SO_BYTES = 4096
MAX_ERROR_CHARS = 240
LOCK_TIMEOUT_SECONDS = 2.0
HYPRCTL_TIMEOUT = 5.0
COMPILE_TIMEOUT = 120.0
SYSTEMCTL_TIMEOUT = 10.0
GIT_TIMEOUT = 8.0
PKG_CONFIG_TIMEOUT = 5.0
OMARCHY_TIMEOUT = 15.0

_UNCHECKED = object()


class UnsafePath(RuntimeError):
    """Raised when a path cannot be used without following links or racing."""


class ProcessLimit(RuntimeError):
    """Raised when a helper process exceeds its deadline, output cap, or policy."""


class BuildError(RuntimeError):
    """Raised when the exact-tree build or artifact bind fails."""


def short_error(exc: BaseException | str) -> str:
    text = str(exc).replace("\0", "").replace("\r", " ").replace("\n", " ").strip()
    text = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text)
    if len(text) > MAX_ERROR_CHARS:
        text = text[: MAX_ERROR_CHARS - 3] + "..."
    return text or "operation failed"


def home_path() -> str:
    home = os.environ.get("HOME", "")
    if not home.startswith("/"):
        raise UnsafePath("HOME must be an absolute path")
    parts = Path(home).parts[1:]
    if not parts or any(part in {".", ".."} or "/" in part or not part for part in parts):
        raise UnsafePath("HOME contains an unsafe path component")
    return os.path.abspath(home)


def _xdg_path(env_name: str, default_under_home: tuple[str, ...], extra: tuple[str, ...] = ()) -> str:
    home = home_path()
    raw = os.environ.get(env_name)
    if raw:
        if not raw.startswith("/"):
            raise UnsafePath(f"{env_name} must be an absolute path")
        base = os.path.abspath(raw)
    else:
        base = os.path.join(home, *default_under_home)
    path = os.path.join(base, *extra) if extra else base
    parts = Path(path).parts[1:]
    if not parts or any(part in {".", ".."} or "/" in part or not part for part in parts):
        raise UnsafePath(f"{env_name} contains an unsafe path component")
    return os.path.abspath(path)


def hypr_dir() -> str:
    return _xdg_path("XDG_CONFIG_HOME", (".config",), ("hypr",))


def omarchy_config_dir() -> str:
    return _xdg_path("XDG_CONFIG_HOME", (".config",), ("omarchy",))


def plugin_dir() -> str:
    return os.path.join(omarchy_config_dir(), "plugins", PLUGIN_ID)


def share_dir() -> str:
    return _xdg_path("XDG_DATA_HOME", (".local", "share"), ("omarchy-coast",))


def state_dir() -> str:
    return _xdg_path("XDG_STATE_HOME", (".local", "state"), ("omarchy-coast",))


def systemd_user_dir() -> str:
    return _xdg_path("XDG_CONFIG_HOME", (".config",), ("systemd", "user"))


def runtime_dir() -> str:
    raw = os.environ.get("XDG_RUNTIME_DIR")
    if raw:
        if not raw.startswith("/"):
            raise UnsafePath("XDG_RUNTIME_DIR must be an absolute path")
        return os.path.abspath(raw)
    return f"/run/user/{os.getuid()}"


def hook_path() -> str:
    return os.path.join(omarchy_config_dir(), "hooks", "post-update.d", "rebuild-coast")


def so_path() -> str:
    return os.path.join(plugin_dir(), "coast.so")


def _check_ancestor(fd: int, label: str, *, final: bool) -> None:
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode):
        raise UnsafePath(f"{label} is not a directory")
    uid = os.getuid()
    trusted_system = {0, 65534}
    if final:
        if info.st_uid != uid:
            raise UnsafePath(f"{label} is not owned by the current user")
        if info.st_mode & 0o022:
            raise UnsafePath(f"{label} is writable by another account")
        return
    if info.st_uid not in trusted_system | {uid}:
        raise UnsafePath(f"{label} has an untrusted owner")
    writable = info.st_mode & 0o022
    sticky_system = info.st_uid in trusted_system and bool(info.st_mode & stat.S_ISVTX)
    if writable and not sticky_system:
        raise UnsafePath(f"{label} is writable by another account")


def _check_leaf_dir(fd: int, label: str) -> None:
    _check_ancestor(fd, label, final=True)


def open_abs_dir(path: str, *, create: bool = False) -> int | None:
    if not os.path.isabs(path):
        raise UnsafePath("path must be absolute")
    parts = Path(os.path.abspath(path)).parts[1:]
    if not parts:
        raise UnsafePath("refusing filesystem root")
    fd = os.open("/", DIR_FLAGS)
    try:
        _check_ancestor(fd, "/", final=False)
        traversed = ""
        for index, part in enumerate(parts):
            if not part or part in {".", ".."} or "/" in part:
                raise UnsafePath("invalid path component")
            traversed = f"{traversed}/{part}"
            final = index == len(parts) - 1
            try:
                next_fd = os.open(part, DIR_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    os.close(fd)
                    return None
                _check_leaf_dir(fd, os.path.dirname(traversed) or "/")
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                    os.fsync(fd)
                    next_fd = os.open(part, DIR_FLAGS, dir_fd=fd)
                except OSError as exc:
                    raise UnsafePath(f"cannot securely create {traversed}: {exc.strerror}") from exc
            except OSError as exc:
                raise UnsafePath(f"unsafe directory component {traversed}: {exc.strerror}") from exc
            os.close(fd)
            fd = next_fd
            _check_ancestor(fd, traversed, final=final)
        return fd
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


@contextmanager
def secure_dir(path: str, *, create: bool = False) -> Iterator[int | None]:
    fd = open_abs_dir(path, create=create)
    try:
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


def entry_info(fd: int, name: str) -> os.stat_result | None:
    _require_name(name)
    try:
        return os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise UnsafePath(f"cannot inspect {name}: {exc.strerror}") from exc


def _require_name(name: str) -> None:
    if not name or name in {".", ".."} or "/" in name or "\0" in name:
        raise UnsafePath(f"invalid file name {name!r}")


def _require_regular(info: os.stat_result, name: str) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise UnsafePath(f"{name} is not a regular file")
    if info.st_uid != os.getuid():
        raise UnsafePath(f"{name} is not owned by the current user")


def _clear_nonblock(fd: int) -> None:
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags & ~os.O_NONBLOCK)


def read_regular(fd: int, name: str, limit: int) -> tuple[bytes, int]:
    _require_name(name)
    try:
        file_fd = os.open(name, READ_FLAGS, dir_fd=fd)
    except OSError as exc:
        raise UnsafePath(f"cannot safely read {name}: {exc.strerror}") from exc
    try:
        info = os.fstat(file_fd)
        _require_regular(info, name)
        if info.st_size > limit:
            raise UnsafePath(f"{name} exceeds the {limit}-byte limit")
        _clear_nonblock(file_fd)
        chunks: list[bytes] = []
        remaining = limit + 1
        while remaining:
            chunk = os.read(file_fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            raise UnsafePath(f"{name} exceeds the {limit}-byte limit")
        return data, stat.S_IMODE(info.st_mode)
    finally:
        os.close(file_fd)


def read_path(path: str, limit: int) -> tuple[bytes, int]:
    parent = str(Path(path).parent)
    name = Path(path).name
    with secure_dir(parent, create=False) as fd:
        if fd is None:
            raise UnsafePath(f"missing directory for {name}")
        return read_regular(fd, name, limit)


def _verify_expected(fd: int, name: str, expected: bytes | None | object) -> None:
    existing = entry_info(fd, name)
    if expected is _UNCHECKED:
        if existing is not None and stat.S_ISDIR(existing.st_mode):
            raise UnsafePath(f"{name} is a directory")
        return
    if expected is None:
        if existing is not None:
            _require_regular(existing, name)
            raise UnsafePath(f"{name} appeared or changed before commit")
        return
    assert isinstance(expected, bytes)
    if existing is None:
        raise UnsafePath(f"{name} disappeared before commit")
    current, _mode = read_regular(fd, name, max(len(expected), 1))
    if current != expected:
        raise UnsafePath(f"{name} changed before commit")


def atomic_write(
    fd: int,
    name: str,
    data: bytes,
    mode: int = 0o600,
    *,
    expected: bytes | None | object = _UNCHECKED,
) -> None:
    _require_name(name)
    if b"\0" in data and name.endswith((".lua", ".service", ".json", ".txt")):
        raise UnsafePath(f"{name} payload contains a NUL byte")
    _verify_expected(fd, name, expected)
    temp_name = f".{name}.tmp-{os.getpid()}-{secrets.token_hex(8)}"
    temp_fd: int | None = None
    try:
        temp_fd = os.open(temp_name, WRITE_EXCL_FLAGS, mode & 0o777, dir_fd=fd)
        info = os.fstat(temp_fd)
        if not stat.S_ISREG(info.st_mode):
            raise UnsafePath("temporary file is not regular")
        if info.st_nlink != 1:
            raise UnsafePath("temporary file is hard-linked")
        if info.st_uid != os.getuid():
            raise UnsafePath("temporary file has the wrong owner")
        view = memoryview(data)
        while view:
            written = os.write(temp_fd, view)
            if written <= 0:
                raise UnsafePath(f"short write while creating {name}")
            view = view[written:]
        os.fchmod(temp_fd, mode & 0o777)
        os.fsync(temp_fd)
        os.close(temp_fd)
        temp_fd = None
        _verify_expected(fd, name, expected)
        os.replace(temp_name, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    except OSError as exc:
        raise UnsafePath(f"cannot atomically write {name}: {exc.strerror}") from exc
    finally:
        if temp_fd is not None:
            os.close(temp_fd)
        try:
            os.unlink(temp_name, dir_fd=fd)
        except FileNotFoundError:
            pass


def remove_regular(
    fd: int,
    name: str,
    *,
    expected: bytes | None | object = _UNCHECKED,
) -> None:
    _require_name(name)
    if expected is not _UNCHECKED:
        _verify_expected(fd, name, expected)
    info = entry_info(fd, name)
    if info is None:
        return
    _require_regular(info, name)
    try:
        os.unlink(name, dir_fd=fd)
        os.fsync(fd)
    except OSError as exc:
        raise UnsafePath(f"cannot remove {name}: {exc.strerror}") from exc


@contextmanager
def operation_lock(state_fd: int, name: str = ".operation.lock") -> Iterator[None]:
    _require_name(name)
    try:
        lock_fd = os.open(name, LOCK_FLAGS, 0o600, dir_fd=state_fd)
    except OSError as exc:
        raise UnsafePath(f"cannot safely open operation lock: {exc.strerror}") from exc
    try:
        info = os.fstat(lock_fd)
        _require_regular(info, name)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise UnsafePath("another Coast operation did not release its lock") from exc
                time.sleep(0.025)
        yield
    finally:
        os.close(lock_fd)


def write_path(path: str, data: bytes, *, max_bytes: int, mode: int = 0o600, create_parent: bool = True) -> None:
    if len(data) > max_bytes:
        raise UnsafePath(f"{Path(path).name} exceeds the {max_bytes}-byte limit")
    parent = str(Path(path).parent)
    name = Path(path).name
    with secure_dir(parent, create=create_parent) as fd:
        if fd is None:
            raise UnsafePath(f"missing directory for {name}")
        atomic_write(fd, name, data, mode)


def edit_text_file(
    path: str,
    transform: Callable[[str], str],
    *,
    max_bytes: int,
    missing_ok: bool = False,
    default_mode: int = 0o644,
) -> None:
    parent = str(Path(path).parent)
    name = Path(path).name
    with secure_dir(parent, create=True) as fd:
        if fd is None:
            raise UnsafePath(f"missing directory for {name}")
        info = entry_info(fd, name)
        if info is None:
            if not missing_ok:
                raise UnsafePath(f"{name} is missing")
            original = ""
            prior: bytes | None = None
            mode = default_mode
        else:
            prior, mode = read_regular(fd, name, max_bytes)
            original = prior.decode("utf-8")
        updated = transform(original)
        if not updated.endswith("\n"):
            updated += "\n"
        payload = updated.encode("utf-8")
        if len(payload) > max_bytes:
            raise UnsafePath(f"{name} exceeds the {max_bytes}-byte limit")
        if payload == (prior or b""):
            return
        atomic_write(fd, name, payload, mode, expected=prior)


def _kill_group(pid: int) -> None:
    if pid <= 1:
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def verify_system_tool(path: str) -> None:
    if path not in ALLOWED_TOOLS:
        raise ProcessLimit(f"refusing to execute {path}")
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise ProcessLimit(f"missing tool {path}: {exc.strerror}") from exc
    if stat.S_ISLNK(st.st_mode):
        target = os.path.realpath(path)
        if not (target.startswith("/usr/") or target.startswith("/bin/")):
            raise ProcessLimit(f"{path} points outside system directories")
        try:
            st = os.stat(target)
        except OSError as exc:
            raise ProcessLimit(f"unsafe tool {path}: {exc.strerror}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise ProcessLimit(f"{path} is not a regular file")
    if st.st_uid != 0:
        raise ProcessLimit(f"{path} is not root-owned")
    if st.st_mode & 0o022:
        raise ProcessLimit(f"{path} is writable by another account")


def child_env(*keys: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "LANG": "C",
        "HOME": home_path(),
    }
    allowed = {
        "HYPRLAND_INSTANCE_SIGNATURE",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "XDG_STATE_HOME",
        "XDG_DATA_HOME",
        "WAYLAND_DISPLAY",
        "XDG_SESSION_TYPE",
        "USER",
        "LOGNAME",
    }
    for key in keys:
        if key not in allowed:
            continue
        val = os.environ.get(key)
        if not val:
            continue
        if key == "HYPRLAND_INSTANCE_SIGNATURE" and not re.fullmatch(r"[0-9A-Za-z_]+", val):
            continue
        if key.endswith("_DIR") or key.endswith("_HOME"):
            if not val.startswith("/"):
                continue
        env[key] = val
    if extra:
        env.update(extra)
    return env


def bounded_run(
    argv: list[str],
    *,
    timeout: float,
    max_stdout: int,
    max_stderr: int | None = None,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
) -> subprocess.CompletedProcess[bytes]:
    if max_stderr is None:
        max_stderr = max_stdout
    if not argv:
        raise ProcessLimit("empty command")
    for arg in argv:
        if "\0" in arg:
            raise ProcessLimit("NUL in argument")
    verify_system_tool(argv[0])
    if cwd is not None and not os.path.isabs(cwd):
        raise ProcessLimit("cwd must be absolute")
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=env if env is not None else child_env(),
        start_new_session=True,
        close_fds=True,
    )
    assert proc.stdout is not None and proc.stderr is not None
    fdout = proc.stdout.fileno()
    fderr = proc.stderr.fileno()
    os.set_blocking(fdout, False)
    os.set_blocking(fderr, False)
    stdout_b = bytearray()
    stderr_b = bytearray()
    deadline = time.monotonic() + timeout
    open_fds = {fdout, fderr}
    timed_out = False
    exceeded = False
    try:
        while open_fds and proc.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            ready, _, _ = select.select(list(open_fds), [], [], remaining)
            if not ready:
                timed_out = True
                break
            for fd in ready:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    open_fds.discard(fd)
                    continue
                bucket = stdout_b if fd == fdout else stderr_b
                limit = max_stdout if fd == fdout else max_stderr
                bucket.extend(chunk)
                if len(bucket) > limit:
                    exceeded = True
                    break
            if exceeded:
                break
        while open_fds and not timed_out and not exceeded:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            ready, _, _ = select.select(list(open_fds), [], [], min(0.05, remaining))
            if not ready:
                break
            for fd in ready:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    open_fds.discard(fd)
                    continue
                bucket = stdout_b if fd == fdout else stderr_b
                limit = max_stdout if fd == fdout else max_stderr
                bucket.extend(chunk)
                if len(bucket) > limit:
                    exceeded = True
                    break
            if exceeded:
                break
        if timed_out or exceeded:
            _kill_group(proc.pid)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                _kill_group(proc.pid)
                proc.wait(timeout=1)
            if timed_out:
                raise ProcessLimit(f"command timed out after {timeout:.0f}s: {argv[0]}")
            raise ProcessLimit(f"command output exceeded cap: {argv[0]}")
        if proc.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_group(proc.pid)
                raise ProcessLimit(f"command timed out after {timeout:.0f}s: {argv[0]}")
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                _kill_group(proc.pid)
                raise ProcessLimit(f"command timed out after {timeout:.0f}s: {argv[0]}") from None
    except BaseException:
        if proc.poll() is None:
            _kill_group(proc.pid)
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        raise
    finally:
        proc.stdout.close()
        proc.stderr.close()
    code = proc.returncode if proc.returncode is not None else 1
    return subprocess.CompletedProcess(argv, code, bytes(stdout_b), bytes(stderr_b))


def hyprctl(*args: str) -> subprocess.CompletedProcess[bytes]:
    env = child_env("HYPRLAND_INSTANCE_SIGNATURE", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE")
    return bounded_run(
        [HYPRCTL, *args],
        timeout=HYPRCTL_TIMEOUT,
        max_stdout=MAX_HYPRCTL_BYTES,
        env=env,
    )


def is_elf_shared(data: bytes) -> bool:
    if len(data) < 20 or data[:4] != b"\x7fELF":
        return False
    if data[5] == 1:
        endian = "little"
    elif data[5] == 2:
        endian = "big"
    else:
        return False
    e_type = int.from_bytes(data[16:18], endian)
    return e_type == 3


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pkg_config_flags() -> list[str]:
    env = child_env(extra={"PKG_CONFIG_LIBDIR": "/usr/lib/pkgconfig:/usr/share/pkgconfig:/usr/lib64/pkgconfig"})
    proc = bounded_run(
        [PKG_CONFIG, "--cflags", *PKG_CONFIG_PACKAGES],
        timeout=PKG_CONFIG_TIMEOUT,
        max_stdout=16 * 1024,
        env=env,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
        raise BuildError(detail or "pkg-config failed (install the hyprland package)")
    flags: list[str] = []
    for tok in proc.stdout.decode("utf-8", "replace").split():
        if tok in {"-pthread"} or tok.startswith("-D") or tok.startswith("-f"):
            flags.append(tok)
            continue
        if tok.startswith("-I"):
            path = tok[2:]
            if not path.startswith("/usr/"):
                raise BuildError(f"pkg-config include path is not under /usr: {path}")
            flags.append(tok)
            continue
        raise BuildError(f"unexpected pkg-config flag: {tok}")
    return flags


def _git_env() -> dict[str, str]:
    return child_env(
        extra={
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_OPTIONAL_LOCKS": "0",
        }
    )


def _git(plugin_fd: int, args: list[str], *, max_stdout: int, timeout: float = GIT_TIMEOUT) -> subprocess.CompletedProcess[bytes]:
    work = f"/proc/{os.getpid()}/fd/{plugin_fd}"
    return bounded_run(
        [GIT, "-c", "core.hooksPath=/dev/null", "-C", work, *args],
        timeout=timeout,
        max_stdout=max_stdout,
        env=_git_env(),
    )


def _is_git_worktree(plugin_fd: int) -> bool:
    try:
        proc = _git(plugin_fd, ["rev-parse", "--is-inside-work-tree"], max_stdout=64)
    except (ProcessLimit, UnsafePath, OSError):
        return False
    return proc.returncode == 0 and proc.stdout.strip() == b"true"


def _require_clean_tree(plugin_fd: int) -> str:
    status = _git(
        plugin_fd,
        ["status", "--porcelain=v1", "-uall", "--", "src", "Makefile"],
        max_stdout=64 * 1024,
    )
    if status.returncode != 0:
        raise BuildError("git status failed on the plugin checkout")
    if status.stdout.strip():
        raise BuildError("plugin checkout is not a clean exact tree; commit or revert src/ and Makefile")
    listed = _git(plugin_fd, ["ls-files", "--", "src"], max_stdout=16 * 1024)
    if listed.returncode != 0:
        raise BuildError("git ls-files failed on src/")
    tracked = {line.decode("utf-8", "replace") for line in listed.stdout.splitlines() if line}
    if tracked != set(BUILD_FILES):
        raise BuildError("src/ at HEAD is not the exact Coast source set")
    head = _git(plugin_fd, ["rev-parse", "HEAD"], max_stdout=64)
    if head.returncode != 0 or not re.fullmatch(rb"[0-9a-f]{40}", head.stdout.strip()):
        raise BuildError("plugin checkout has no exact HEAD commit")
    return head.stdout.strip().decode("ascii")


def _extract_archive(archive: bytes, staging_fd: int) -> dict[str, str]:
    try:
        tf = tarfile.open(fileobj=io.BytesIO(archive), mode="r:")
    except tarfile.TarError as exc:
        raise BuildError(f"git archive is not a tar: {exc}") from exc
    allowed = set(BUILD_FILES)
    seen: set[str] = set()
    hashes: dict[str, str] = {}
    try:
        src_fd = None
        try:
            os.mkdir("src", 0o700, dir_fd=staging_fd)
            os.fsync(staging_fd)
            src_fd = os.open("src", DIR_FLAGS, dir_fd=staging_fd)
            _check_leaf_dir(src_fd, "staging/src")
            for member in tf.getmembers():
                name = member.name.lstrip("./")
                if member.isdir():
                    continue
                if name not in allowed:
                    raise BuildError(f"git archive contained unexpected path {name}")
                if not member.isreg():
                    raise BuildError(f"git archive member {name} is not a regular file")
                if member.size > MAX_HELPER_BYTES:
                    raise BuildError(f"git archive member {name} is too large")
                extracted = tf.extractfile(member)
                if extracted is None:
                    raise BuildError(f"git archive member {name} could not be read")
                data = extracted.read(member.size + 1)
                if len(data) != member.size:
                    raise BuildError(f"git archive member {name} size mismatch")
                dest_fd = src_fd if name.startswith("src/") else staging_fd
                dest_name = Path(name).name
                atomic_write(dest_fd, dest_name, data, 0o644, expected=None)
                seen.add(name)
                hashes[name] = sha256_bytes(data)
        finally:
            if src_fd is not None:
                os.close(src_fd)
    finally:
        tf.close()
    missing = [name for name in BUILD_FILES if name not in seen]
    if missing:
        raise BuildError("git archive is missing " + ", ".join(missing))
    return hashes


def _copy_named_sources(plugin_fd: int, staging_fd: int) -> dict[str, str]:
    try:
        src_live = os.open("src", DIR_FLAGS, dir_fd=plugin_fd)
    except OSError as exc:
        raise BuildError(f"cannot open src/: {exc.strerror}") from exc
    try:
        names = os.listdir(src_live)
        extra = [name for name in names if name not in SRC_ALLOW and not name.startswith(".")]
        if extra:
            raise BuildError("src/ has unexpected files: " + ", ".join(sorted(extra)))
        os.mkdir("src", 0o700, dir_fd=staging_fd)
        os.fsync(staging_fd)
        src_stage = os.open("src", DIR_FLAGS, dir_fd=staging_fd)
        try:
            _check_leaf_dir(src_stage, "staging/src")
            hashes: dict[str, str] = {}
            for rel in BUILD_FILES:
                name = Path(rel).name
                data, _mode = read_regular(src_live, name, MAX_HELPER_BYTES)
                atomic_write(src_stage, name, data, 0o644, expected=None)
                hashes[rel] = sha256_bytes(data)
            return hashes
        finally:
            os.close(src_stage)
    finally:
        os.close(src_live)


def _make_staging() -> tuple[str, int]:
    runtime = runtime_dir()
    with secure_dir(runtime, create=False) as runtime_fd:
        if runtime_fd is None:
            raise BuildError("XDG_RUNTIME_DIR is missing")
        name = f"omarchy-coast-build-{secrets.token_hex(8)}"
        os.mkdir(name, 0o700, dir_fd=runtime_fd)
        os.fsync(runtime_fd)
        fd = os.open(name, DIR_FLAGS, dir_fd=runtime_fd)
        try:
            _check_leaf_dir(fd, name)
        except Exception:
            os.close(fd)
            raise
        return os.path.join(runtime, name), fd


def _remove_staging(path: str) -> None:
    parent = str(Path(path).parent)
    name = Path(path).name
    if not name.startswith("omarchy-coast-build-"):
        return
    try:
        parent_fd = open_abs_dir(parent, create=False)
    except UnsafePath:
        return
    if parent_fd is None:
        return
    try:
        try:
            dir_fd = os.open(name, DIR_FLAGS, dir_fd=parent_fd)
        except OSError:
            return
        try:
            for entry in os.listdir(dir_fd):
                if entry == "src":
                    src_fd = os.open("src", DIR_FLAGS, dir_fd=dir_fd)
                    try:
                        for inner in os.listdir(src_fd):
                            try:
                                os.unlink(inner, dir_fd=src_fd)
                            except IsADirectoryError:
                                pass
                            except OSError:
                                pass
                    finally:
                        os.close(src_fd)
                    try:
                        os.rmdir("src", dir_fd=dir_fd)
                    except OSError:
                        pass
                else:
                    try:
                        os.unlink(entry, dir_fd=dir_fd)
                    except IsADirectoryError:
                        pass
                    except OSError:
                        pass
        finally:
            os.close(dir_fd)
        try:
            os.rmdir(name, dir_fd=parent_fd)
            os.fsync(parent_fd)
        except OSError:
            pass
    finally:
        os.close(parent_fd)


def stage_exact_tree(plugin_root: str) -> tuple[str, int, dict[str, str], str | None]:
    plugin_fd = open_abs_dir(plugin_root, create=False)
    if plugin_fd is None:
        raise BuildError(f"plugin directory is missing: {plugin_root}")
    staging_path = ""
    staging_fd = -1
    try:
        commit: str | None = None
        if _is_git_worktree(plugin_fd):
            commit = _require_clean_tree(plugin_fd)
            archive = _git(
                plugin_fd,
                ["archive", "--format=tar", "HEAD", "--", *BUILD_FILES],
                max_stdout=MAX_GIT_ARCHIVE,
            )
            if archive.returncode != 0:
                raise BuildError("git archive of the exact HEAD tree failed")
            staging_path, staging_fd = _make_staging()
            hashes = _extract_archive(archive.stdout, staging_fd)
        else:
            staging_path, staging_fd = _make_staging()
            hashes = _copy_named_sources(plugin_fd, staging_fd)
        return staging_path, staging_fd, hashes, commit
    except Exception:
        if staging_fd >= 0:
            os.close(staging_fd)
        if staging_path:
            _remove_staging(staging_path)
        raise
    finally:
        os.close(plugin_fd)


def pinned_compile(staging_path: str, staging_fd: int) -> bytes:
    flags = _pkg_config_flags()
    output = "coast.so.tmp"
    argv = [GXX, *COMPILER_FLAGS, *flags, *CXX_SOURCES, "-o", output]
    env = child_env(extra={"TMPDIR": staging_path, "PKG_CONFIG_LIBDIR": "/usr/lib/pkgconfig:/usr/share/pkgconfig:/usr/lib64/pkgconfig"})
    proc = bounded_run(
        argv,
        timeout=COMPILE_TIMEOUT,
        max_stdout=MAX_COMPILE_LOG,
        max_stderr=MAX_COMPILE_LOG,
        env=env,
        cwd=staging_path,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
        raise BuildError(detail or "g++ failed")
    data, _mode = read_regular(staging_fd, output, MAX_SO_BYTES)
    if len(data) < MIN_SO_BYTES:
        raise BuildError("compiler produced an implausibly small artifact")
    if not is_elf_shared(data):
        raise BuildError("compiler did not produce an ELF shared object")
    return data


def artifact_identity(data: bytes, *, inputs: dict[str, str], commit: str | None, compiler: str) -> dict[str, Any]:
    return {
        "sha256": sha256_bytes(data),
        "size": len(data),
        "commit": commit,
        "inputs": inputs,
        "compiler": compiler,
        "plugin": PLUGIN_ID,
    }


def publish_artifact(plugin_root: str, data: bytes, identity: dict[str, Any]) -> None:
    if not is_elf_shared(data) or len(data) < MIN_SO_BYTES or len(data) > MAX_SO_BYTES:
        raise BuildError("refusing to publish a non-shared ELF artifact")
    payload = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_JSON_BYTES:
        raise BuildError("artifact identity exceeds the size limit")
    with secure_dir(state_dir(), create=True) as state_fd:
        if state_fd is None:
            raise BuildError("cannot create the Coast state directory")
        with operation_lock(state_fd):
            with secure_dir(plugin_root, create=False) as plugin_fd:
                if plugin_fd is None:
                    raise BuildError("plugin directory disappeared before publish")
                atomic_write(plugin_fd, "coast.so", data, 0o755)
                published, _mode = read_regular(plugin_fd, "coast.so", MAX_SO_BYTES)
                if sha256_bytes(published) != identity["sha256"]:
                    raise BuildError("published coast.so does not match the bound artifact")
            with secure_dir(share_dir(), create=True) as share_fd:
                if share_fd is None:
                    raise BuildError("cannot create the Coast share directory")
                atomic_write(share_fd, "artifact.json", payload, 0o600)


def read_identity() -> dict[str, Any] | None:
    with secure_dir(share_dir(), create=False) as share_fd:
        if share_fd is None or entry_info(share_fd, "artifact.json") is None:
            return None
        data, _mode = read_regular(share_fd, "artifact.json", MAX_JSON_BYTES)
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BuildError("artifact identity is not valid JSON") from exc
    if not isinstance(parsed, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(parsed.get("sha256", ""))):
        raise BuildError("artifact identity is missing a sha256")
    return parsed


def open_bound_so() -> tuple[bytes, str]:
    identity = read_identity()
    if identity is None:
        raise BuildError("no bound Coast artifact; run install.sh")
    path = so_path()
    with secure_dir(plugin_dir(), create=False) as plugin_fd:
        if plugin_fd is None:
            raise BuildError("plugin directory is missing")
        data, _mode = read_regular(plugin_fd, "coast.so", MAX_SO_BYTES)
    if not is_elf_shared(data):
        raise BuildError("coast.so is not an ELF shared object")
    digest = sha256_bytes(data)
    if digest != identity["sha256"] or len(data) != int(identity.get("size", -1)):
        raise BuildError("coast.so does not match the bound artifact identity")
    return data, path


def build_exact(plugin_root: str) -> dict[str, Any]:
    staging_path, staging_fd, hashes, commit = stage_exact_tree(plugin_root)
    try:
        data = pinned_compile(staging_path, staging_fd)
        identity = artifact_identity(data, inputs=hashes, commit=commit, compiler=GXX)
        publish_artifact(plugin_root, data, identity)
        return identity
    finally:
        os.close(staging_fd)
        _remove_staging(staging_path)


def copy_helper(plugin_root: str, relative: str, dest_name: str, mode: int) -> None:
    source = Path(relative)
    with secure_dir(os.path.join(plugin_root, str(source.parent)), create=False) as src_fd:
        if src_fd is None:
            raise UnsafePath(f"missing helper directory for {relative}")
        data, _mode = read_regular(src_fd, source.name, MAX_HELPER_BYTES)
    with secure_dir(share_dir(), create=True) as dest_fd:
        if dest_fd is None:
            raise UnsafePath("cannot create the Coast share directory")
        atomic_write(dest_fd, dest_name, data, mode)


def install_share_helpers(plugin_root: str) -> None:
    copy_helper(plugin_root, "bin/coast_lib.py", "coast_lib.py", 0o644)
    copy_helper(plugin_root, "hooks/cleanup", "cleanup", 0o755)
    copy_helper(plugin_root, "hooks/watch", "watch", 0o755)
    copy_helper(plugin_root, "hooks/load-plugin", "load-plugin", 0o755)


def systemd_unit_body() -> bytes:
    watch = os.path.join(share_dir(), "watch")
    return (
        "[Unit]\n"
        "Description=Unload Coast when the Omarchy plugin folder is removed\n"
        "[Service]\n"
        "Type=simple\n"
        "Restart=on-failure\n"
        "RestartSec=2\n"
        f"ExecStart={watch} --foreground\n"
        "TimeoutStopSec=5\n"
        "KillMode=control-group\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    ).encode("utf-8")


def write_systemd_unit() -> None:
    body = systemd_unit_body()
    if len(body) > MAX_UNIT_BYTES:
        raise UnsafePath("systemd unit exceeds the size limit")
    with secure_dir(systemd_user_dir(), create=True) as fd:
        if fd is None:
            raise UnsafePath("cannot create the systemd user directory")
        atomic_write(fd, SYSTEMD_UNIT, body, 0o644)
    try:
        verify_system_tool(SYSTEMCTL)
        bounded_run(
            [SYSTEMCTL, "--user", "daemon-reload"],
            timeout=SYSTEMCTL_TIMEOUT,
            max_stdout=16 * 1024,
            env=child_env("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME"),
        )
        bounded_run(
            [SYSTEMCTL, "--user", "enable", "--now", SYSTEMD_UNIT],
            timeout=SYSTEMCTL_TIMEOUT,
            max_stdout=16 * 1024,
            env=child_env("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME"),
        )
    except ProcessLimit:
        pass


def disable_systemd_unit() -> None:
    unit_present = False
    with secure_dir(systemd_user_dir(), create=False) as fd:
        if fd is not None and entry_info(fd, SYSTEMD_UNIT) is not None:
            unit_present = True
            remove_regular(fd, SYSTEMD_UNIT)
    if not unit_present:
        return
    try:
        verify_system_tool(SYSTEMCTL)
        bounded_run(
            [SYSTEMCTL, "--user", "disable", "--now", SYSTEMD_UNIT],
            timeout=SYSTEMCTL_TIMEOUT,
            max_stdout=16 * 1024,
            env=child_env("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME"),
        )
        bounded_run(
            [SYSTEMCTL, "--user", "daemon-reload"],
            timeout=SYSTEMCTL_TIMEOUT,
            max_stdout=16 * 1024,
            env=child_env("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME"),
        )
    except (ProcessLimit, FileNotFoundError, OSError):
        pass


def _strip_require(text: str) -> str:
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if line.strip() != REQUIRE_LINE]
    return "".join(kept)


def _ensure_require(text: str) -> str:
    if REQUIRE_LINE in text.splitlines() or any(line.strip() == REQUIRE_LINE for line in text.splitlines()):
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"\n{REQUIRE_LINE}\n"


def is_coast_autostart(line: str) -> bool:
    return PLUGIN_ID in line or "omarchy-coast/watch" in line or "omarchy-coast/cleanup" in line or "omarchy-coast/load-plugin" in line


def autostart_line() -> str:
    load = shlex.quote(os.path.join(share_dir(), "load-plugin"))
    watch = shlex.quote(os.path.join(share_dir(), "watch"))
    cmd = f"test -x {load} && {load}; test -x {watch} && {watch}"
    return "o.exec_on_start(" + json.dumps(cmd) + ")"


def _ensure_autostart(text: str) -> str:
    lines = [line for line in text.splitlines(keepends=True) if not is_coast_autostart(line)]
    body = "".join(lines)
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    if body and not body.endswith("\n"):
        body += "\n"
    if not body:
        body = "-- Extra autostart processes.\n"
    return body + f"\n{autostart_line()}\n"


def _drop_autostart(text: str) -> str:
    lines = [line for line in text.splitlines(keepends=True) if not is_coast_autostart(line)]
    body = "".join(lines)
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    return body


def _backup_name(name: str) -> str:
    return f"{name}.bak-{time.time_ns()}-{secrets.token_hex(8)}"


def _snapshot_to_state(state_fd: int, src_fd: int | None, name: str, limit: int) -> str | None:
    if src_fd is None or entry_info(src_fd, name) is None:
        token = _backup_name(f"{name}.absent")
        atomic_write(state_fd, token, b"", 0o600, expected=None)
        return token
    data, mode = read_regular(src_fd, name, limit)
    token = _backup_name(name)
    atomic_write(state_fd, token, data, mode, expected=None)
    return token


def write_hypr_lua(values: dict[str, Any]) -> None:
    tap = "true" if values.get("tap_to_click", True) else "false"
    body = (
        "-- Generated by Coast. Adjust in the bar panel or edit this file.\n"
        "hl.config({\n"
        "  input = {\n"
        "    touchpad = {\n"
        f"      tap_to_click = {tap},\n"
        "    },\n"
        "  },\n"
        "  plugin = {\n"
        "    coast = {\n"
        f"      enabled = {'true' if values['enabled'] else 'false'},\n"
        f"      speed = {float(values['speed']):.4f},\n"
        f"      distance = {float(values['distance']):.4f},\n"
        f"      smoothness = {float(values['smoothness']):.4f},\n"
        f"      easing = {json.dumps(str(values['easing']))},\n"
        f"      reverse_vertical = {'true' if values['reverse_vertical'] else 'false'},\n"
        f"      reverse_horizontal = {'true' if values['reverse_horizontal'] else 'false'},\n"
        f"      touchpad = {'true' if values['touchpad'] else 'false'},\n"
        "    },\n"
        "  },\n"
        "})\n"
    ).encode("utf-8")
    if len(body) > MAX_COAST_LUA_BYTES:
        raise UnsafePath("coast.lua exceeds the size limit")
    with secure_dir(state_dir(), create=True) as state_fd, secure_dir(hypr_dir(), create=True) as hypr_fd:
        if state_fd is None or hypr_fd is None:
            raise UnsafePath("cannot open Hyprland or Coast state directories")
        with operation_lock(state_fd):
            prior = None
            if entry_info(hypr_fd, "coast.lua") is not None:
                prior, mode = read_regular(hypr_fd, "coast.lua", MAX_COAST_LUA_BYTES)
            else:
                mode = 0o644
            _snapshot_to_state(state_fd, hypr_fd, "coast.lua", MAX_COAST_LUA_BYTES)
            atomic_write(hypr_fd, "coast.lua", body, mode, expected=prior)


def ensure_hypr_integration() -> None:
    with secure_dir(state_dir(), create=True) as state_fd, secure_dir(hypr_dir(), create=True) as hypr_fd:
        if state_fd is None or hypr_fd is None:
            raise UnsafePath("cannot open Hyprland or Coast state directories")
        with operation_lock(state_fd):
            _snapshot_to_state(state_fd, hypr_fd, "input.lua", MAX_LUA_BYTES)
            _snapshot_to_state(state_fd, hypr_fd, "autostart.lua", MAX_LUA_BYTES)
            if entry_info(hypr_fd, "input.lua") is None:
                atomic_write(hypr_fd, "input.lua", (REQUIRE_LINE + "\n").encode("utf-8"), 0o644, expected=None)
            else:
                prior, mode = read_regular(hypr_fd, "input.lua", MAX_LUA_BYTES)
                updated = _ensure_require(prior.decode("utf-8")).encode("utf-8")
                if updated != prior:
                    if len(updated) > MAX_LUA_BYTES:
                        raise UnsafePath("input.lua exceeds the size limit")
                    atomic_write(hypr_fd, "input.lua", updated, mode, expected=prior)
            if entry_info(hypr_fd, "autostart.lua") is None:
                body = f"-- Extra autostart processes.\n{autostart_line()}\n".encode("utf-8")
                atomic_write(hypr_fd, "autostart.lua", body, 0o644, expected=None)
            else:
                prior, mode = read_regular(hypr_fd, "autostart.lua", MAX_LUA_BYTES)
                updated = _ensure_autostart(prior.decode("utf-8")).encode("utf-8")
                if updated != prior:
                    if len(updated) > MAX_LUA_BYTES:
                        raise UnsafePath("autostart.lua exceeds the size limit")
                    atomic_write(hypr_fd, "autostart.lua", updated, mode, expected=prior)


def drop_hypr_integration() -> None:
    with secure_dir(state_dir(), create=True) as state_fd, secure_dir(hypr_dir(), create=False) as hypr_fd:
        if state_fd is None:
            return
        with operation_lock(state_fd):
            if hypr_fd is not None:
                if entry_info(hypr_fd, "input.lua") is not None:
                    prior, mode = read_regular(hypr_fd, "input.lua", MAX_LUA_BYTES)
                    updated = _strip_require(prior.decode("utf-8")).encode("utf-8")
                    if updated != prior:
                        atomic_write(hypr_fd, "input.lua", updated, mode, expected=prior)
                if entry_info(hypr_fd, "autostart.lua") is not None:
                    prior, mode = read_regular(hypr_fd, "autostart.lua", MAX_LUA_BYTES)
                    updated = _drop_autostart(prior.decode("utf-8")).encode("utf-8")
                    if updated != prior:
                        atomic_write(hypr_fd, "autostart.lua", updated, mode, expected=prior)
                if entry_info(hypr_fd, "coast.lua") is not None:
                    remove_regular(hypr_fd, "coast.lua")


def drop_hook() -> None:
    path = hook_path()
    parent = str(Path(path).parent)
    with secure_dir(parent, create=False) as fd:
        if fd is None:
            return
        if entry_info(fd, "rebuild-coast") is not None:
            remove_regular(fd, "rebuild-coast")


def install_update_hook(plugin_root: str) -> None:
    hook = os.path.join(plugin_root, "hooks", "rebuild-coast")
    bounded_run(
        [OMARCHY, "hook", "install", "post-update", hook],
        timeout=OMARCHY_TIMEOUT,
        max_stdout=16 * 1024,
        env=child_env("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"),
    )


def unload_mapped_coast() -> None:
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return
    try:
        verify_system_tool(HYPRCTL)
    except ProcessLimit:
        return
    expected = so_path()
    try:
        proc = hyprctl("plugin", "list", "-j")
    except (ProcessLimit, FileNotFoundError, OSError):
        return
    if proc.returncode != 0:
        hyprctl("plugin", "unload", expected)
        return
    paths = [expected]
    try:
        parsed = json.loads(proc.stdout.decode("utf-8"))
        if isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                if item.get("name") != "coast":
                    continue
                for key in ("path", "filename"):
                    value = item.get(key)
                    if isinstance(value, str) and value.startswith("/"):
                        paths.append(value)
    except json.JSONDecodeError:
        pass
    seen: set[str] = set()
    for path in paths:
        if path in seen:
            continue
        seen.add(path)
        hyprctl("plugin", "unload", path)


def load_bound_plugin() -> None:
    _data, path = open_bound_so()
    proc = hyprctl("plugin", "load", path)
    again, _again_path = open_bound_so()
    if sha256_bytes(again) != sha256_bytes(_data):
        hyprctl("plugin", "unload", path)
        raise BuildError("coast.so changed between bind and load; refusing to keep it mapped")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
        raise BuildError(detail or "hyprctl plugin load failed")


def plugin_is_mapped() -> bool:
    try:
        proc = hyprctl("plugin", "list", "-j")
    except (ProcessLimit, FileNotFoundError, OSError):
        return False
    if proc.returncode != 0 or not proc.stdout.strip():
        return b"Plugin coast " in proc.stdout
    try:
        plugins = json.loads(proc.stdout.decode("utf-8"))
    except json.JSONDecodeError:
        return b"Plugin coast " in proc.stdout
    return any(isinstance(p, dict) and p.get("name") == "coast" for p in plugins)


def empty_share_dir() -> None:
    path = share_dir()
    with secure_dir(path, create=False) as fd:
        if fd is None:
            return
        for name in os.listdir(fd):
            info = entry_info(fd, name)
            if info is None:
                continue
            if stat.S_ISREG(info.st_mode):
                remove_regular(fd, name)
                continue
            if not stat.S_ISDIR(info.st_mode) or name != "__pycache__":
                continue
            sub = os.open(name, DIR_FLAGS, dir_fd=fd)
            try:
                _check_leaf_dir(sub, name)
                for inner in os.listdir(sub):
                    inner_info = os.stat(inner, dir_fd=sub, follow_symlinks=False)
                    if stat.S_ISREG(inner_info.st_mode) and inner_info.st_uid == os.getuid():
                        os.unlink(inner, dir_fd=sub)
                os.fsync(sub)
            finally:
                os.close(sub)
            os.rmdir(name, dir_fd=fd)
            os.fsync(fd)
    parent = str(Path(path).parent)
    leaf = Path(path).name
    with secure_dir(parent, create=False) as parent_fd:
        if parent_fd is None:
            return
        try:
            os.rmdir(leaf, dir_fd=parent_fd)
            os.fsync(parent_fd)
        except OSError:
            pass


def run_cleanup() -> int:
    if os.geteuid() == 0:
        print("coast-cleanup: refusing to run as root", file=sys.stderr)
        return 1
    try:
        unload_mapped_coast()
        disable_systemd_unit()
        drop_hypr_integration()
        drop_hook()
        empty_share_dir()
    except (UnsafePath, ProcessLimit, BuildError) as exc:
        print(f"coast-cleanup: {short_error(exc)}", file=sys.stderr)
        return 1
    return 0


def run_load_plugin() -> int:
    if os.geteuid() == 0:
        print("coast-load: refusing to run as root", file=sys.stderr)
        return 1
    try:
        with secure_dir(plugin_dir(), create=False) as fd:
            if fd is None:
                return 0
        if plugin_is_mapped():
            open_bound_so()
            return 0
        load_bound_plugin()
    except (UnsafePath, ProcessLimit, BuildError) as exc:
        print(f"coast-load: {short_error(exc)}", file=sys.stderr)
        return 1
    return 0
