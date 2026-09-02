#!/usr/bin/env python3
"""Hostile-path tests for Coast I/O, process bounds, and exact-tree staging."""

from __future__ import annotations

import fcntl
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bin"))

import coast_lib  # noqa: E402


def elf_shared(size: int = 8192) -> bytes:
    data = bytearray(size)
    data[0:4] = b"\x7fELF"
    data[4] = 2
    data[5] = 1
    data[16:18] = (3).to_bytes(2, "little")
    return bytes(data)


class CoastLibTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.case = Path(self.temp.name)
        self.home = self.case / "home"
        self.runtime = self.case / "runtime"
        self.home.mkdir(mode=0o700)
        self.runtime.mkdir(mode=0o700)
        self.env = os.environ.copy()
        self.env["HOME"] = str(self.home)
        self.env["XDG_RUNTIME_DIR"] = str(self.runtime)
        for name in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
            self.env.pop(name, None)
        self._old_env = {key: os.environ.get(key) for key in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME")}
        os.environ["HOME"] = str(self.home)
        os.environ["XDG_RUNTIME_DIR"] = str(self.runtime)
        for name in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
            os.environ.pop(name, None)

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.temp.cleanup()

    def test_atomic_write_round_trip(self) -> None:
        path = self.home / "file.txt"
        with coast_lib.secure_dir(str(self.home), create=True) as fd:
            self.assertIsNotNone(fd)
            coast_lib.atomic_write(fd, "file.txt", b"hello\n", 0o600, expected=None)
        self.assertEqual(path.read_bytes(), b"hello\n")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_fifo_is_rejected_without_blocking(self) -> None:
        os.mkfifo(self.home / "fifo")
        started = time.monotonic()
        with coast_lib.secure_dir(str(self.home), create=False) as fd:
            with self.assertRaises(coast_lib.UnsafePath) as raised:
                coast_lib.read_regular(fd, "fifo", 64)
        self.assertIn("not a regular file", str(raised.exception))
        self.assertLess(time.monotonic() - started, 1.0)

    def test_symlink_read_is_rejected_and_target_unchanged(self) -> None:
        sentinel = self.case / "sentinel"
        sentinel.write_bytes(b"do not alter")
        (self.home / "link").symlink_to(sentinel)
        with coast_lib.secure_dir(str(self.home), create=False) as fd:
            with self.assertRaises(coast_lib.UnsafePath):
                coast_lib.read_regular(fd, "link", 64)
        self.assertEqual(sentinel.read_bytes(), b"do not alter")

    def test_atomic_write_replaces_symlink_instead_of_following(self) -> None:
        sentinel = self.case / "sentinel"
        sentinel.write_bytes(b"do not alter")
        (self.home / "coast.lua").symlink_to(sentinel)
        with coast_lib.secure_dir(str(self.home), create=False) as fd:
            coast_lib.atomic_write(fd, "coast.lua", b"new\n", 0o644)
        self.assertEqual(sentinel.read_bytes(), b"do not alter")
        self.assertTrue((self.home / "coast.lua").is_file())
        self.assertFalse((self.home / "coast.lua").is_symlink())
        self.assertEqual((self.home / "coast.lua").read_bytes(), b"new\n")

    def test_ancestor_symlink_is_rejected(self) -> None:
        outside = self.case / "outside"
        outside.mkdir()
        (outside / "input.lua").write_bytes(b"keep\n")
        config = self.home / ".config"
        config.mkdir()
        (config / "hypr").symlink_to(outside)
        with self.assertRaises(coast_lib.UnsafePath):
            coast_lib.open_abs_dir(str(config / "hypr"), create=False)
        self.assertEqual((outside / "input.lua").read_bytes(), b"keep\n")

    def test_edit_refuses_symlink_input_lua(self) -> None:
        sentinel = self.case / "sentinel"
        sentinel.write_bytes(b"hl.input({})\n")
        hypr = self.home / ".config" / "hypr"
        hypr.mkdir(parents=True)
        (hypr / "input.lua").symlink_to(sentinel)
        with self.assertRaises(coast_lib.UnsafePath):
            coast_lib.edit_text_file(
                str(hypr / "input.lua"),
                lambda text: text + 'require("hypr.coast")\n',
                max_bytes=4096,
            )
        self.assertEqual(sentinel.read_bytes(), b"hl.input({})\n")

    def test_held_lock_fails_within_a_bound(self) -> None:
        state = self.home / ".local" / "state" / "omarchy-coast"
        state.mkdir(parents=True)
        lock_path = state / ".operation.lock"
        lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with coast_lib.secure_dir(str(state), create=False) as fd:
                started = time.monotonic()
                with self.assertRaises(coast_lib.UnsafePath) as raised:
                    with coast_lib.operation_lock(fd):
                        pass
                self.assertIn("did not release its lock", str(raised.exception))
                self.assertLess(time.monotonic() - started, 3.0)
        finally:
            os.close(lock_fd)

    def test_hypr_integration_is_transactional(self) -> None:
        hypr = self.home / ".config" / "hypr"
        hypr.mkdir(parents=True)
        (hypr / "input.lua").write_text("hl.input({})\n", encoding="utf-8")
        (hypr / "autostart.lua").write_text("-- Extra autostart processes.\no.exec_on_start(\"unrelated\")\n", encoding="utf-8")
        coast_lib.ensure_hypr_integration()
        coast_lib.write_hypr_lua(
            {
                "enabled": True,
                "speed": 1.0,
                "distance": 22.0,
                "smoothness": 0.8,
                "easing": "inertia",
                "reverse_vertical": False,
                "reverse_horizontal": False,
                "touchpad": True,
            }
        )
        input_text = (hypr / "input.lua").read_text(encoding="utf-8")
        auto_text = (hypr / "autostart.lua").read_text(encoding="utf-8")
        self.assertIn('require("hypr.coast")', input_text)
        self.assertIn("hl.input", input_text)
        self.assertIn("unrelated", auto_text)
        self.assertIn("omarchy-coast/load-plugin", auto_text)
        self.assertTrue((hypr / "coast.lua").is_file())
        self.assertIn("tap_to_click = true", (hypr / "coast.lua").read_text(encoding="utf-8"))
        coast_lib.write_hypr_lua(
            {
                "enabled": True,
                "speed": 1.0,
                "distance": 22.0,
                "smoothness": 0.8,
                "easing": "inertia",
                "reverse_vertical": False,
                "reverse_horizontal": False,
                "touchpad": True,
                "tap_to_click": False,
            }
        )
        self.assertIn("tap_to_click = false", (hypr / "coast.lua").read_text(encoding="utf-8"))
        coast_lib.drop_hypr_integration()
        input_text = (hypr / "input.lua").read_text(encoding="utf-8")
        auto_text = (hypr / "autostart.lua").read_text(encoding="utf-8")
        self.assertNotIn('require("hypr.coast")', input_text)
        self.assertIn("hl.input", input_text)
        self.assertIn("unrelated", auto_text)
        self.assertNotIn("omarchy-coast/load-plugin", auto_text)
        self.assertFalse((hypr / "coast.lua").exists())

    def test_process_timeout_kills_grandchildren(self) -> None:
        original = coast_lib.ALLOWED_TOOLS
        marker = self.case / "child-lived"
        script = self.case / "spawn.sh"
        script.write_text(
            "#!/bin/sh\n"
            f'sleep 30 & echo $! > "{marker}.pid"\n'
            "wait\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        coast_lib.ALLOWED_TOOLS = frozenset({*original, "/bin/sh"})
        try:
            with self.assertRaises(coast_lib.ProcessLimit) as raised:
                coast_lib.bounded_run(
                    ["/bin/sh", str(script)],
                    timeout=0.4,
                    max_stdout=4096,
                    env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), "LC_ALL": "C"},
                )
            self.assertIn("timed out", str(raised.exception))
            time.sleep(0.2)
            pid_file = Path(str(marker) + ".pid")
            if pid_file.is_file():
                pid = int(pid_file.read_text().strip() or "0")
                if pid > 1:
                    try:
                        os.kill(pid, 0)
                        alive = True
                    except OSError:
                        alive = False
                    self.assertFalse(alive, "grandchild survived group kill")
        finally:
            coast_lib.ALLOWED_TOOLS = original

    def test_process_output_cap_kills_producer(self) -> None:
        original = coast_lib.ALLOWED_TOOLS
        coast_lib.ALLOWED_TOOLS = frozenset({*original, "/usr/bin/yes", "/bin/yes"})
        tool = "/usr/bin/yes" if Path("/usr/bin/yes").exists() else "/bin/yes"
        try:
            with self.assertRaises(coast_lib.ProcessLimit) as raised:
                coast_lib.bounded_run(
                    [tool, "x"],
                    timeout=2.0,
                    max_stdout=4096,
                    env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), "LC_ALL": "C"},
                )
            self.assertIn("exceeded cap", str(raised.exception))
        finally:
            coast_lib.ALLOWED_TOOLS = original

    def test_dirty_git_tree_is_rejected(self) -> None:
        repo = self.case / "plugin"
        repo.mkdir()
        (repo / "src").mkdir()
        for rel in coast_lib.BUILD_FILES:
            path = repo / rel
            path.parent.mkdir(exist_ok=True)
            path.write_text("// source\n", encoding="utf-8")
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "coast@test"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Coast"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "add", "src"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "src"], cwd=repo, check=True, capture_output=True)
        (repo / "src" / "plugin.cpp").write_text("// dirty\n", encoding="utf-8")
        with self.assertRaises(coast_lib.BuildError) as raised:
            coast_lib.stage_exact_tree(str(repo))
        self.assertIn("clean exact tree", str(raised.exception))

    def test_extra_src_file_is_rejected_without_git(self) -> None:
        repo = self.case / "plugin"
        (repo / "src").mkdir(parents=True)
        for rel in coast_lib.BUILD_FILES:
            (repo / rel).write_text("// source\n", encoding="utf-8")
        (repo / "src" / "evil.cpp").write_text("// extra\n", encoding="utf-8")
        with self.assertRaises(coast_lib.BuildError) as raised:
            coast_lib.stage_exact_tree(str(repo))
        self.assertIn("unexpected files", str(raised.exception))

    def test_clean_git_tree_stages_head_not_worktree(self) -> None:
        repo = self.case / "plugin"
        (repo / "src").mkdir(parents=True)
        for rel in coast_lib.BUILD_FILES:
            (repo / rel).write_text("// committed\n", encoding="utf-8")
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "coast@test"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Coast"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "add", "src"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "src"], cwd=repo, check=True, capture_output=True)
        staging_path, staging_fd, hashes, commit = coast_lib.stage_exact_tree(str(repo))
        try:
            self.assertRegex(commit or "", r"^[0-9a-f]{40}$")
            src_fd = os.open("src", coast_lib.DIR_FLAGS, dir_fd=staging_fd)
            try:
                data, _mode = coast_lib.read_regular(src_fd, "plugin.cpp", 4096)
            finally:
                os.close(src_fd)
            self.assertEqual(data, b"// committed\n")
            self.assertEqual(hashes["src/plugin.cpp"], coast_lib.sha256_bytes(b"// committed\n"))
        finally:
            os.close(staging_fd)
            coast_lib._remove_staging(staging_path)

    def test_artifact_must_be_elf_shared(self) -> None:
        self.assertTrue(coast_lib.is_elf_shared(elf_shared()))
        self.assertFalse(coast_lib.is_elf_shared(b"not elf"))
        self.assertFalse(coast_lib.is_elf_shared(b"\x7fELF" + b"\x00" * 16))

    def test_publish_and_open_bound_so(self) -> None:
        plugin = Path(coast_lib.plugin_dir())
        plugin.mkdir(parents=True)
        data = elf_shared()
        identity = coast_lib.artifact_identity(
            data,
            inputs={"src/plugin.cpp": "abc"},
            commit="0" * 40,
            compiler=coast_lib.GXX,
        )
        coast_lib.publish_artifact(str(plugin), data, identity)
        bound, path = coast_lib.open_bound_so()
        self.assertEqual(bound, data)
        self.assertEqual(path, str(plugin / "coast.so"))
        (plugin / "coast.so").write_bytes(elf_shared(9000))
        with self.assertRaises(coast_lib.BuildError):
            coast_lib.open_bound_so()

    def test_short_error_is_plain_ascii(self) -> None:
        text = coast_lib.short_error("<b>boom</b>\n" + ("x" * 400))
        self.assertNotIn("\n", text)
        self.assertTrue(text.startswith("<b>boom</b>"))
        self.assertLessEqual(len(text), 240)


if __name__ == "__main__":
    unittest.main()
