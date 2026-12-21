#!/usr/bin/env python3
"""Unit and pseudo-terminal UI tests for update-system."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest

IS_WIN = sys.platform == "win32"
if not IS_WIN:
    import fcntl
    import pty
    import termios

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "bin" / "update-system"
VERSION_FILE = REPO_ROOT / "VERSION"


def load_module():
    loader = importlib.machinery.SourceFileLoader("update_system_cli", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader("update_system_cli", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    loader.exec_module(mod)
    return mod


def build_synthetic_asar(dest: Path, package_json_obj: dict) -> None:
    """Create a minimal valid Electron .asar archive containing package.json."""
    payload = json.dumps(package_json_obj).encode("utf-8")
    tree = {
        "files": {
            "package.json": {
                "size": len(payload),
                "offset": "0",
            }
        }
    }
    json_bytes = json.dumps(tree).encode("utf-8")
    # Pad JSON header to 4-byte boundary as Electron ASAR expects
    pad = (-len(json_bytes)) % 4
    padded_json = json_bytes + (b"\x00" * pad)
    header_pickle_size = 8 + len(padded_json)
    asar_header = struct.pack(
        "<IIII",
        4,
        header_pickle_size,
        header_pickle_size - 4,
        len(json_bytes),
    ) + padded_json
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(asar_header + payload)


def run_pty_checklist(mod, items, keys: list[bytes], rows: int = 24, cols: int = 80):
    master_fd, slave_fd = pty.openpty()
    fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    pid = os.fork()
    if pid == 0:
        os.close(master_fd)
        os.setsid()
        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        if slave_fd > 2:
            os.close(slave_fd)
        res = mod.run_checklist("Test Select", items, lambda x: x, cancel_label="quit")
        if res is None:
            os._exit(42)
        os.write(1, ("RESULT:" + "|".join(res) + "\n").encode("utf-8"))
        os._exit(0)

    os.close(slave_fd)
    output = bytearray()
    ready_event = threading.Event()

    def reader():
        while True:
            try:
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    break
                output.extend(chunk)
                if b"Selected:" in output:
                    ready_event.set()
            except OSError:
                break

    t = threading.Thread(target=reader, daemon=True)
    t.start()

    ready_event.wait(timeout=3.0)
    time.sleep(0.03)
    for k in keys:
        os.write(master_fd, k)
        time.sleep(0.15 if k == b"\x1b" else 0.04)

    _, status = os.waitpid(pid, 0)
    t.join(timeout=2.0)
    os.close(master_fd)
    return os.waitstatus_to_exitcode(status), output.decode("utf-8", errors="replace")


class UpdateSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_module()

    def test_version_matches_file_and_cli(self) -> None:
        expected = VERSION_FILE.read_text(encoding="utf-8").strip()
        self.assertEqual(self.mod.__version__, expected)
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), f"update-system {expected}")

    def test_cli_flags_and_conflicts(self) -> None:
        args = self.mod.parse_args(["--no-antigravity", "--apt-only", "-n"])
        self.assertTrue(args.no_antigravity)
        self.assertTrue(args.apt_only)
        self.assertTrue(args.dry_run)

        mac_args = self.mod.parse_args(["--brew-only", "--greedy", "--no-macos"])
        self.assertTrue(mac_args.brew_only)
        self.assertTrue(mac_args.greedy)
        self.assertTrue(mac_args.no_macos)

        win_args = self.mod.parse_args(["--winget-only", "--include-unknown", "--no-winupdate"])
        self.assertTrue(win_args.winget_only)
        self.assertTrue(win_args.include_unknown)
        self.assertTrue(win_args.no_winupdate)

        for bad_args in (
            ["--apt-only", "--snap-only"],
            ["--apt-only", "--brew-only"],
            ["--brew-only", "--mas-only"],
            ["--macos-only", "--no-macos"],
            ["--winget-only", "--scoop-only"],
            ["--choco-only", "--winupdate-only"],
            ["--winupdate-only", "--no-winupdate"],
            ["--antigravity-only", "--no-antigravity"],
            ["--self-update", "--brew-only"],
        ):
            res = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), *bad_args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 2)

    @unittest.skipIf(IS_WIN, "POSIX PTY test")
    def test_checklist_pty_interactions(self) -> None:
        items = ["alpha", "beta", "gamma", "delta"]

        # Arrow down, Space, Arrow down, Space, Enter
        code, out = run_pty_checklist(self.mod, items, [b"\x1b[B", b" ", b"\x1b[B", b" ", b"\r"])
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT:beta|gamma", out)

        # vim j/k navigation + 'a' toggle all + 'n' clear + Space + Enter
        code, out = run_pty_checklist(self.mod, items, [b"a", b"a", b"n", b"j", b"k", b" ", b"\r"])
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT:alpha", out)

        # Cancel with 'q' and bare Esc
        code_q, _ = run_pty_checklist(self.mod, items, [b"q"])
        self.assertEqual(code_q, 42)

        code_esc, _ = run_pty_checklist(self.mod, items, [b"\x1b"])
        self.assertEqual(code_esc, 42)

        # Scrolling and truncation on a small terminal (10x45)
        long_items = [f"very-long-package-name-{i:02d} 1.2.3-ubuntu1 -> 1.2.4-ubuntu2" for i in range(25)]
        code, out = run_pty_checklist(self.mod, long_items, [b"\x1b[F", b" ", b"\r"], rows=10, cols=45)
        self.assertEqual(code, 0, out)
        self.assertIn(f"RESULT:{long_items[-1]}", out)

    def test_apt_and_snap_parsers(self) -> None:
        orig_run_cmd = self.mod.run_cmd

        def fake_run_cmd(cmd, *, capture=False, c_locale=False):
            key = tuple(cmd[:3])
            if key == ("apt-get", "-s", "dist-upgrade"):
                stdout = (
                    "Inst curl [8.5.0-1] (8.5.0-2 Ubuntu:26.04/resolute [amd64])\n"
                    "Inst libcurl4t64 [8.5.0-1] (8.5.0-2 Ubuntu:26.04/resolute [amd64])\n"
                    "Inst linux-image-7.0.0-49-generic (7.0.0-49.49 Ubuntu:26.04/resolute [amd64])\n"
                    "The following packages have been kept back:\n"
                    "  python3-foo\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if tuple(cmd[:2]) == ("apt-mark", "showauto"):
                return subprocess.CompletedProcess(cmd, 0, stdout="libcurl4t64\n", stderr="")
            if key == ("apt-get", "-s", "autoremove"):
                stdout = "Purg linux-headers-old [7.0.0-40]\nRemv libold1 [1.0]\n"
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if tuple(cmd[:2]) == ("snap", "list") and "--all" not in cmd:
                stdout = (
                    "Name Version Rev Tracking Publisher Notes\n"
                    "code fd90a6de 283 latest/stable vscode** disabled,classic\n"
                    "firefox 161.0 9303 latest/stable mozilla** -\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if tuple(cmd[:3]) == ("snap", "refresh", "--list"):
                stdout = (
                    "Name Version Rev Size Publisher Notes\n"
                    "firefox 162.0 9362 313MB mozilla** -\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if tuple(cmd[:3]) == ("snap", "list", "--all"):
                stdout = (
                    "Name Version Rev Tracking Publisher Notes\n"
                    "code 661626d0 282 latest/stable vscode** disabled,classic\n"
                    "code fd90a6de 283 latest/stable vscode** disabled,classic\n"
                    "firefox 161.0 9303 latest/stable mozilla** -\n"
                    "firefox 158.0 9113 latest/stable mozilla** disabled\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            raise AssertionError(f"Unexpected cmd: {cmd}")

        self.mod.run_cmd = fake_run_cmd
        try:
            failed: list[str] = []
            apt_updates, kept = self.mod.get_apt_updates(failed)
            self.assertEqual(failed, [])
            self.assertEqual(kept, ["python3-foo"])
            self.assertEqual(
                [(u.name, u.auto_installed) for u in apt_updates],
                [("curl", False), ("libcurl4t64", True)],
            )

            snap_ok, current_map = self.mod.get_snap_current_map(failed)
            self.assertTrue(snap_ok)
            self.assertEqual(current_map["firefox"], ("161.0", "9303"))
            snap_updates = self.mod.get_snap_updates(current_map, failed)
            self.assertEqual(len(snap_updates), 1)
            self.assertEqual(snap_updates[0].name, "firefox")
            self.assertEqual(snap_updates[0].detail, "313MB")

            cleanup = self.mod.get_cleanup_items(check_apt=True, check_snap=True, failed_steps=failed)
            kinds_targets = [(c.kind, c.target, c.revision) for c in cleanup]
            self.assertIn(("apt_autoremove", "", ""), kinds_targets)
            self.assertIn(("snap_remove", "code", "282"), kinds_targets)
            self.assertIn(("snap_remove", "firefox", "9113"), kinds_targets)
            self.assertNotIn(("snap_remove", "code", "283"), kinds_targets)
        finally:
            self.mod.run_cmd = orig_run_cmd

    @unittest.skipIf(IS_WIN, "POSIX tarball swap/chmod/symlink test")
    def test_antigravity_asar_html_and_install_flows(self) -> None:
        self.assertGreater(
            self.mod.parse_version_tuple("2.42.0"),
            self.mod.parse_version_tuple("2.41.1"),
        )
        self.assertEqual(self.mod.parse_version_tuple("2.10.0-beta"), (2, 10, 0))

        sample_html = (
            '<a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/'
            '2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz">Download</a>'
        )
        parsed = self.mod.parse_antigravity_download_html(sample_html, "linux-x64")
        self.assertEqual(
            parsed,
            (
                "2.42.0",
                "https://storage.googleapis.com/antigravity-public/antigravity-hub/"
                "2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz",
            ),
        )
        self.assertIsNone(self.mod.parse_antigravity_download_html(sample_html, "linux-arm"))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            asar_path = tmp_path / "resources" / "app.asar"
            build_synthetic_asar(asar_path, {"name": "antigravity", "version": "2.41.1"})
            self.assertEqual(self.mod.get_antigravity_installed_version(asar_path), "2.41.1")

            deep_root = tmp_path / "deep"
            (deep_root / "opt" / "Antigravity" / "resources").mkdir(parents=True)
            (deep_root / "opt" / "Antigravity" / "antigravity-app").write_text("bin", encoding="utf-8")
            (deep_root / "opt" / "Antigravity" / "resources" / "app.asar").write_text("asar", encoding="utf-8")
            self.assertEqual(self.mod.find_antigravity_root(deep_root), deep_root / "opt" / "Antigravity")

            cases = [
                ("nested_legacy", True, "antigravity", "Antigravity"),
                ("flat_legacy", False, "antigravity", ""),
                ("nested_242", True, "antigravity-app", "Antigravity-x64"),
            ]
            for label, nested, exec_name, folder_name in cases:
                src_root = tmp_path / f"src_{label}"
                payload = (src_root / folder_name) if nested else src_root
                payload.mkdir(parents=True)
                (payload / exec_name).write_text("#!/bin/sh\necho new\n", encoding="utf-8")
                (payload / "chrome-sandbox").write_text("sandbox", encoding="utf-8")

                tar_path = tmp_path / f"test_{label}.tar.gz"
                with tarfile.open(tar_path, "w:gz") as tf:
                    if nested:
                        tf.add(payload, arcname=folder_name)
                    else:
                        for child in payload.iterdir():
                            tf.add(child, arcname=child.name)

                install_dir = tmp_path / f"install_{label}"
                install_dir.mkdir()
                (install_dir / "antigravity").write_text("#!/bin/sh\necho old\n", encoding="utf-8")

                recorded_priv: list[list[str]] = []

                class FakeRunner:
                    def ensure_sudo(self) -> None:
                        pass

                    def as_root(self, cmd, *, capture=False):
                        recorded_priv.append(list(cmd))
                        if cmd[0] == "chown":
                            return subprocess.CompletedProcess(cmd, 0, "", "")
                        return self.outer_mod.run_cmd(cmd, capture=capture)

                FakeRunner.outer_mod = self.mod

                orig_download = self.mod.download_file
                orig_running = self.mod.is_antigravity_running
                self.mod.download_file = lambda url, dest, p=tar_path: bool(shutil.copyfile(p, dest))
                self.mod.is_antigravity_running = lambda: True
                failed: list[str] = []
                try:
                    item = self.mod.UpdateItem(
                        source="APP",
                        name="antigravity",
                        current="2.41.1",
                        target="2.42.0",
                        detail="tarball",
                        download_url="https://example.test/Antigravity.tar.gz",
                    )
                    restart_needed = self.mod.install_antigravity_update(
                        item, FakeRunner(), failed, install_dir=install_dir
                    )
                    self.assertTrue(restart_needed)
                    self.assertEqual(failed, [])
                    self.assertIn("echo new", (install_dir / exec_name).read_text(encoding="utf-8"))
                    self.assertTrue((install_dir / "antigravity").exists())
                    self.assertIn("echo new", (install_dir / "antigravity").read_text(encoding="utf-8"))
                    if exec_name == "antigravity-app":
                        self.assertTrue((install_dir / "antigravity").is_symlink())
                    self.assertEqual((install_dir / "chrome-sandbox").stat().st_mode & 0o7777, 0o4755)
                    self.assertFalse(install_dir.with_name(f"{install_dir.name}.bak").exists())
                    self.assertFalse(install_dir.with_name(f"{install_dir.name}.new").exists())
                    self.assertTrue(any(c[:2] == ["chown", "root:root"] for c in recorded_priv))
                finally:
                    self.mod.download_file = orig_download
                    self.mod.is_antigravity_running = orig_running

    @unittest.skipIf(IS_WIN, "POSIX mv rollback test")
    def test_antigravity_install_rollback_on_swap_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            payload = tmp_path / "payload"
            payload.mkdir()
            (payload / "antigravity-app").write_text("#!/bin/sh\necho new\n", encoding="utf-8")
            tar_path = tmp_path / "agy.tar.gz"
            with tarfile.open(tar_path, "w:gz") as tf:
                tf.add(payload, arcname="Antigravity-x64")

            install_dir = tmp_path / "antigravity"
            install_dir.mkdir()
            (install_dir / "antigravity").write_text("#!/bin/sh\necho keep-old\n", encoding="utf-8")

            class FailingSwapRunner:
                def __init__(self, mod):
                    self.mod = mod
                    self.mv_count = 0

                def ensure_sudo(self) -> None:
                    pass

                def as_root(self, cmd, *, capture=False):
                    if cmd[0] == "chown":
                        return subprocess.CompletedProcess(cmd, 0, "", "")
                    if cmd[0] == "mv":
                        self.mv_count += 1
                        # Fail on the 3rd mv (moving new_dir -> install_dir) to trigger rollback
                        if self.mv_count == 3:
                            return subprocess.CompletedProcess(cmd, 1, "", "simulated failure")
                    return self.mod.run_cmd(cmd, capture=capture)

            orig_download = self.mod.download_file
            self.mod.download_file = lambda url, dest: bool(shutil.copyfile(tar_path, dest))
            failed: list[str] = []
            try:
                item = self.mod.UpdateItem(
                    source="APP",
                    name="antigravity",
                    current="2.41.1",
                    target="2.42.0",
                    detail="tarball",
                    download_url="https://example.test/Antigravity.tar.gz",
                )
                self.mod.install_antigravity_update(
                    item, FailingSwapRunner(self.mod), failed, install_dir=install_dir
                )
                self.assertIn("antigravity install", failed)
                self.assertIn("keep-old", (install_dir / "antigravity").read_text(encoding="utf-8"))
                self.assertFalse(install_dir.with_name(f"{install_dir.name}.new").exists())
            finally:
                self.mod.download_file = orig_download

    @unittest.skipIf(IS_WIN, "Bash install.sh test")
    def test_piped_install_and_uninstall(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        script_bytes = SCRIPT_PATH.read_bytes()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(script_bytes)))
                self.end_headers()
                self.wfile.write(script_bytes)

            def log_message(self, format: str, *args) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                prefix_dir = Path(tmp) / "bin"
                shim_dir = Path(tmp) / "shims"
                shim_dir.mkdir()
                # Simulate an active version-manager shim pointing to an incompatible Python (< 3.10)
                fake_py = shim_dir / "python3"
                fake_py.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
                fake_py.chmod(0o755)

                install_script = (REPO_ROOT / "install.sh").read_text(encoding="utf-8")
                uninstall_script = REPO_ROOT / "uninstall.sh"
                env = os.environ.copy()
                env["UPDATE_SYSTEM_URL"] = f"http://127.0.0.1:{port}/bin/update-system"
                env["PATH"] = f"{shim_dir}:{prefix_dir}:{env.get('PATH', '')}"

                res = subprocess.run(
                    ["bash", "-s", "--", "--prefix", str(prefix_dir)],
                    input=install_script,
                    text=True,
                    env=env,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                installed = prefix_dir / "update-system"
                self.assertTrue(installed.is_file())
                shebang = installed.read_text(encoding="utf-8").splitlines()[0]
                self.assertTrue(shebang.startswith("#!"), shebang)
                shebang_py = shebang[2:].strip()
                if sys.platform.startswith("linux") and Path("/usr/bin/python3").is_file():
                    sys_py_ok = subprocess.run(
                        ["/usr/bin/python3", "-c", "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"],
                        check=False,
                    ).returncode == 0
                    if sys_py_ok:
                        self.assertEqual(shebang_py, "/usr/bin/python3")
                self.assertTrue(Path(shebang_py).is_file(), shebang_py)
                self.assertIn(f"update-system {self.mod.__version__}", res.stdout)

                # Running installed CLI must still succeed even with the incompatible shim first on PATH
                run_res = subprocess.run(
                    [str(installed), "--version"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(run_res.returncode, 0, run_res.stdout + run_res.stderr)
                self.assertEqual(run_res.stdout.strip(), f"update-system {self.mod.__version__}")

                un_res = subprocess.run(
                    ["bash", str(uninstall_script), "--prefix", str(prefix_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(un_res.returncode, 0, un_res.stdout + un_res.stderr)
                self.assertFalse(installed.exists())
        finally:
            server.shutdown()
            server.server_close()

    def test_deb_build_if_available(self) -> None:
        if not shutil.which("dpkg-deb"):
            self.skipTest("dpkg-deb not installed")
        with tempfile.TemporaryDirectory() as tmp:
            dist_dir = Path(tmp) / "dist"
            res = subprocess.run(
                ["make", "-C", str(REPO_ROOT), "deb", f"DIST_DIR={dist_dir}"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            deb_path = dist_dir / f"update-system_{self.mod.__version__}_all.deb"
            self.assertTrue(deb_path.is_file())
            contents = subprocess.run(
                ["dpkg-deb", "--contents", str(deb_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("./usr/bin/update-system", contents.stdout)
            extract_dir = Path(tmp) / "deb_extract"
            subprocess.run(["dpkg-deb", "-x", str(deb_path), str(extract_dir)], check=True)
            deb_bin = extract_dir / "usr" / "bin" / "update-system"
            self.assertEqual(deb_bin.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/python3")

    def test_brew_mas_and_softwareupdate_flows(self) -> None:
        orig_run_cmd = self.mod.run_cmd
        recorded_cmds: list[tuple[list[str], dict | None]] = []
        recorded_root: list[list[str]] = []

        def fake_run_cmd(cmd, *, capture=False, c_locale=False, extra_env=None):
            recorded_cmds.append((list(cmd), extra_env))
            if cmd[1:3] == ["outdated", "--json=v2"]:
                payload = {
                    "formulae": [
                        {
                            "name": "git",
                            "installed_versions": ["2.47.0"],
                            "current_version": "2.48.0",
                            "pinned": False,
                        },
                        {
                            "name": "openssl@3",
                            "installed_versions": ["3.3.0"],
                            "current_version": "3.4.0",
                            "pinned": True,
                        },
                    ],
                    "casks": [
                        {
                            "name": "iterm2",
                            "installed_versions": ["3.5.10"],
                            "current_version": "3.5.11",
                            "auto_updates": True,
                        }
                    ],
                }
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")
            if cmd[1:3] == ["list", "--cask"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="iterm2\nantigravity\n", stderr="")
            if cmd[1:3] == ["autoremove", "-n"]:
                stdout = "==> Would autoremove 2 unneeded formulae:\nlibfoo\nlibbar\n"
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if cmd[1:3] == ["cleanup", "-n"]:
                stdout = (
                    "Would remove: /opt/homebrew/Cellar/git/2.47.0 (30MB)\n"
                    "Would remove: /Users/dev/Library/Caches/Homebrew/git-2.47.0.tar.gz (10MB)\n"
                    "==> This operation would free approximately 40MB of disk space.\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if cmd[:2] == ["mas", "outdated"]:
                stdout = (
                    "497799835  Xcode (16.1 -> 16.2)\n"
                    "803453959  Slack for Desktop (App Store) (4.40.0 -> 4.41.0)\n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            if cmd[:2] == ["softwareupdate", "-l"]:
                stdout = (
                    "Software Update Tool\n\n"
                    "Finding available software\n"
                    "Software Update found the following new or updated software:\n"
                    "* Label: Command Line Tools for Xcode-16.2\n"
                    "\tTitle: Command Line Tools for Xcode, Version: 16.2, Size: 748632KiB, Recommended: YES, \n"
                    "* Label: macOS Sequoia 15.3.1-24D70\n"
                    "\tTitle: macOS Sequoia 15.3.1, Version: 15.3.1, Size: 1712345KiB, Recommended: YES, Action: restart, \n"
                )
                return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        class RecordingRunner:
            is_root = False

            def ensure_sudo(self) -> None:
                pass

            def as_root(self, cmd, *, capture=False):
                recorded_root.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        self.mod.run_cmd = fake_run_cmd
        try:
            failed: list[str] = []
            brew_bin = "/opt/homebrew/bin/brew"
            brew_updates, pinned = self.mod.get_brew_updates(brew_bin, greedy=True, failed_steps=failed)
            self.assertEqual(failed, [])
            self.assertEqual(pinned, ["openssl@3"])
            self.assertEqual([(u.source, u.name, u.detail) for u in brew_updates], [
                ("BREW", "git", ""),
                ("CASK", "iterm2", "auto-updates"),
            ])
            self.assertIn("--greedy", recorded_cmds[0][0])
            self.assertEqual(recorded_cmds[0][1], {"HOMEBREW_NO_AUTO_UPDATE": "1"})
            self.assertTrue(self.mod.is_antigravity_managed_by_brew(brew_bin))

            mas_updates = self.mod.get_mas_updates(failed)
            self.assertEqual(
                [(u.identifier, u.name, u.current, u.target) for u in mas_updates],
                [
                    ("803453959", "Slack for Desktop (App Store)", "4.40.0", "4.41.0"),
                    ("497799835", "Xcode", "16.1", "16.2"),
                ],
            )

            macos_updates = self.mod.get_macos_updates(failed)
            self.assertEqual(len(macos_updates), 2)
            self.assertFalse(macos_updates[0].requires_restart)
            self.assertTrue(macos_updates[1].requires_restart)
            self.assertTrue(self.mod.is_macos_os_upgrade(macos_updates[1]))
            self.assertIn("restart", macos_updates[1].detail)

            legacy_items = self.mod.parse_softwareupdate_list(
                "* Safari15.0CatalinaAuto-15.0\n\tSafari (15.0), 102400K [recommended] [restart]\n"
            )
            self.assertEqual(len(legacy_items), 1)
            self.assertEqual(legacy_items[0].name, "Safari")
            self.assertTrue(legacy_items[0].requires_restart)

            # Verify formatting handles empty current version cleanly
            self.assertIn("15.3.1", self.mod.format_update_item(macos_updates[1]))
            self.assertNotIn("-> 15.3.1", self.mod.format_update_item(macos_updates[1]))

            cleanup = self.mod.get_cleanup_items(check_brew=True, brew_bin=brew_bin, failed_steps=failed)
            self.assertEqual([c.kind for c in cleanup], ["brew_autoremove", "brew_clean"])
            self.assertIn("2 unused formula", cleanup[0].label)
            self.assertIn("2 item(s)", cleanup[1].label)
            self.assertIn("40MB", cleanup[1].label)

            # Install selected updates: brew/mas must NEVER use sudo; softwareupdate MUST use sudo.
            recorded_cmds.clear()
            recorded_root.clear()
            selected = brew_updates + mas_updates + [macos_updates[1]]
            restart_needed, macos_reboot = self.mod.install_selected_updates(
                selected,
                RecordingRunner(),
                failed,
                brew_bin=brew_bin,
                greedy=True,
                os_name="Darwin",
            )
            self.assertFalse(restart_needed)
            self.assertTrue(macos_reboot)
            self.assertEqual(failed, [])
            non_root_cmds = [c for c, _ in recorded_cmds]
            self.assertIn([brew_bin, "upgrade", "--formula", "git"], non_root_cmds)
            self.assertIn([brew_bin, "upgrade", "--cask", "--greedy", "iterm2"], non_root_cmds)
            self.assertIn(["mas", "upgrade", "803453959", "497799835"], non_root_cmds)
            self.assertEqual(recorded_root, [["softwareupdate", "-i", "macOS Sequoia 15.3.1-24D70"]])

            # Cleanup runs brew unprivileged
            recorded_cmds.clear()
            recorded_root.clear()
            self.mod.run_selected_cleanup(cleanup, RecordingRunner(), failed, brew_bin=brew_bin)
            self.assertEqual(recorded_root, [])
            self.assertEqual(
                [c for c, _ in recorded_cmds],
                [[brew_bin, "autoremove"], [brew_bin, "cleanup"]],
            )

            self.assertTrue(self.mod.check_reboot_required(os_name="Darwin", macos_reboot_needed=True))
            self.assertFalse(self.mod.check_reboot_required(os_name="Darwin", macos_reboot_needed=False))
        finally:
            self.mod.run_cmd = orig_run_cmd

    def test_macos_antigravity_html_version_and_dmg_install(self) -> None:
        sample_html = (
            '<a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/'
            '2.42.0-6194469217894400/darwin-arm/Antigravity.dmg">Apple Silicon</a>'
            '<a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/'
            '2.42.0-6194469217894400/darwin-x64/Antigravity.dmg">Intel</a>'
        )
        self.assertEqual(
            self.mod.parse_antigravity_download_html(sample_html, "darwin-arm", artifact_name="Antigravity.dmg"),
            (
                "2.42.0",
                "https://storage.googleapis.com/antigravity-public/antigravity-hub/"
                "2.42.0-6194469217894400/darwin-arm/Antigravity.dmg",
            ),
        )
        self.assertEqual(
            self.mod.parse_antigravity_download_html(sample_html, "darwin-x64", artifact_name="Antigravity.dmg")[0],
            "2.42.0",
        )

        sample_plist = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict><key>system-entities</key><array>'
            '<dict><key>dev-entry</key><string>/dev/disk4</string></dict>'
            '<dict><key>mount-point</key><string>/Volumes/Antigravity 2.42.0</string></dict>'
            '</array></dict></plist>'
        )
        self.assertEqual(
            self.mod.parse_hdiutil_mount_point(sample_plist),
            Path("/Volumes/Antigravity 2.42.0"),
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            app_dir = tmp_path / "Antigravity.app"
            build_synthetic_asar(app_dir / "Contents" / "Resources" / "app.asar", {"version": "2.41.1"})
            self.assertEqual(self.mod.get_antigravity_version_for_dir(app_dir, os_name="Darwin"), "2.41.1")

            # Info.plist fallback when app.asar is absent
            plist_app = tmp_path / "Fallback.app"
            (plist_app / "Contents").mkdir(parents=True)
            (plist_app / "Contents" / "Info.plist").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<plist version="1.0"><dict>'
                '<key>CFBundleShortVersionString</key><string>2.40.5</string>'
                '</dict></plist>',
                encoding="utf-8",
            )
            self.assertEqual(self.mod.get_antigravity_version_for_dir(plist_app, os_name="Darwin"), "2.40.5")

            # Simulated DMG mount containing new Antigravity.app
            mount_dir = tmp_path / "mount"
            new_bundle = mount_dir / "Antigravity.app"
            (new_bundle / "Contents" / "MacOS").mkdir(parents=True)
            (new_bundle / "Contents" / "MacOS" / "Antigravity").write_text("new-app", encoding="utf-8")
            (app_dir / "Contents" / "MacOS").mkdir(parents=True)
            (app_dir / "Contents" / "MacOS" / "Antigravity").write_text("old-app", encoding="utf-8")

            mount_plist = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<plist version="1.0"><dict><key>system-entities</key><array>'
                f'<dict><key>mount-point</key><string>{mount_dir}</string></dict>'
                '</array></dict></plist>'
            )

            detached: list[list[str]] = []
            orig_run_cmd = self.mod.run_cmd
            orig_download = self.mod.download_file
            orig_running = self.mod.is_antigravity_running
            orig_machine = self.mod.platform.machine

            def fake_mac_run_cmd(cmd, *, capture=False, c_locale=False, extra_env=None):
                if cmd[:2] == ["sysctl", "-n"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout="1\n", stderr="")
                if cmd[:2] == ["hdiutil", "attach"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout=mount_plist, stderr="")
                if cmd[:2] == ["hdiutil", "detach"]:
                    detached.append(list(cmd))
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                if cmd[0] == "ditto":
                    shutil.copytree(cmd[1], cmd[2], symlinks=True)
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                if cmd[0] == "xattr":
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                return orig_run_cmd(cmd, capture=capture, c_locale=c_locale, extra_env=extra_env)

            class LocalUserRunner:
                is_root = False

                def ensure_sudo(self) -> None:
                    raise AssertionError("sudo should not be requested for user-owned .app")

                def as_root(self, cmd, *, capture=False):
                    raise AssertionError(f"Unexpected sudo call: {cmd}")

            self.mod.run_cmd = fake_mac_run_cmd
            self.mod.download_file = lambda url, dest: bool(dest.write_bytes(b"dmg") or True)
            self.mod.is_antigravity_running = lambda install_dir=None, os_name=None: True
            self.mod.platform.machine = lambda: "x86_64"
            failed: list[str] = []
            try:
                # Rosetta 2 detection returns darwin-arm
                self.assertEqual(self.mod.get_antigravity_macos_arch(), "darwin-arm")

                item = self.mod.UpdateItem(
                    source="APP",
                    name="antigravity",
                    current="2.41.1",
                    target="2.42.0",
                    detail="dmg",
                    download_url="https://example.test/Antigravity.dmg",
                )
                restart = self.mod.install_antigravity_macos_update(
                    item, LocalUserRunner(), failed, install_dir=app_dir
                )
                self.assertTrue(restart)
                self.assertEqual(failed, [])
                self.assertEqual(
                    (app_dir / "Contents" / "MacOS" / "Antigravity").read_text(encoding="utf-8"),
                    "new-app",
                )
                self.assertFalse(app_dir.with_name(f"{app_dir.name}.bak").exists())
                self.assertFalse(app_dir.with_name(f"{app_dir.name}.new").exists())
                self.assertTrue(any(c[:2] == ["hdiutil", "detach"] for c in detached))

                # Rollback test: fail on 2nd mv (new -> install_dir) and confirm detach still runs
                detached.clear()
                (app_dir / "Contents" / "MacOS" / "Antigravity").write_text("keep-old", encoding="utf-8")
                mv_calls = 0

                def fake_fail_swap(cmd, *, capture=False, c_locale=False, extra_env=None):
                    nonlocal mv_calls
                    if cmd[0] == "mv":
                        mv_calls += 1
                        if mv_calls == 2:
                            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
                    return fake_mac_run_cmd(cmd, capture=capture, c_locale=c_locale, extra_env=extra_env)

                self.mod.run_cmd = fake_fail_swap
                self.mod.install_antigravity_macos_update(
                    item, LocalUserRunner(), failed, install_dir=app_dir
                )
                self.assertIn("antigravity install", failed)
                self.assertEqual(
                    (app_dir / "Contents" / "MacOS" / "Antigravity").read_text(encoding="utf-8"),
                    "keep-old",
                )
                self.assertFalse(app_dir.with_name(f"{app_dir.name}.new").exists())
                self.assertTrue(any(c[:2] == ["hdiutil", "detach"] for c in detached))
            finally:
                self.mod.run_cmd = orig_run_cmd
                self.mod.download_file = orig_download
                self.mod.is_antigravity_running = orig_running
                self.mod.platform.machine = orig_machine

    def test_status_spinner_non_tty_and_tty(self) -> None:
        import io
        import re
        from contextlib import redirect_stdout

        # Non-TTY: prints plain [INFO] + [OK] with elapsed time, no carriage returns or ANSI frames.
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.mod.StatusSpinner("Querying Apple Software Update") as sp:
                sp.finish("Up to date")
        non_tty_out = re.sub(r"\x1b\[[0-9;]*m", "", buf.getvalue())
        self.assertIn("[INFO] Querying Apple Software Update...", non_tty_out)
        self.assertIn("[OK] Querying Apple Software Update — Up to date", non_tty_out)
        self.assertNotIn("\r", non_tty_out)

        # TTY (PTY child): emits animated spinner with slow hint, clears line cleanly, logs summary.
        if IS_WIN:
            return
        master_fd, slave_fd = pty.openpty()
        fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
        pid = os.fork()
        if pid == 0:
            os.close(master_fd)
            os.dup2(slave_fd, 1)
            if slave_fd > 1:
                os.close(slave_fd)
            with self.mod.StatusSpinner(
                "Querying Apple Software Update",
                slow_hint="use --no-macos to skip",
                slow_after_sec=0.05,
            ) as sp:
                time.sleep(0.25)
                sp.finish("1 update(s) available")
            sys.stdout.flush()
            os._exit(0)

        os.close(slave_fd)
        captured = bytearray()
        while True:
            try:
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    break
                captured.extend(chunk)
            except OSError:
                break
        _, status = os.waitpid(pid, 0)
        os.close(master_fd)
        tty_out = captured.decode("utf-8", errors="replace")
        self.assertEqual(os.waitstatus_to_exitcode(status), 0, tty_out)
        self.assertIn("Querying Apple Software Update", tty_out)
        self.assertIn("use --no-macos to skip", tty_out)
        self.assertIn("1 update(s) available", tty_out)

    def test_self_update_parsing_notes_and_standalone_replace(self) -> None:
        release_json = json.dumps(
            {
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/saurav-sanjay/update-system/releases/tag/v9.9.9",
                "body": (
                    "# Release Notes — v9.9.9\n\n"
                    "**Release Date:** 2026-12-22\n"
                    "## Highlights\n"
                    "- **Faster checks**: Cut startup time in half.\n"
                    "- Added new widgets.\n"
                    "---\n"
                    "## Installation\n"
                    "curl ...\n"
                ),
            }
        )
        info = self.mod.parse_self_release_json(release_json, current_version="1.1.1")
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.latest, "9.9.9")
        self.assertEqual(info.tag, "v9.9.9")
        highlights = self.mod.summarize_release_notes(info.notes, max_lines=5)
        self.assertEqual(highlights, ["Faster checks: Cut startup time in half.", "Added new widgets."])

        # Same or older version returns None
        self.assertIsNone(self.mod.parse_self_release_json(release_json, current_version="9.9.9"))
        self.assertIsNone(self.mod.parse_self_release_json(release_json, current_version="10.0.0"))

        # Shebang preservation and verification
        new_script = '#!/usr/bin/env python3\n__version__ = "9.9.9"\nprint("ok")\n'
        self.assertIsNone(self.mod.verify_downloaded_script(new_script, "9.9.9"))
        self.assertIsNotNone(self.mod.verify_downloaded_script(new_script, "8.0.0"))
        self.assertIsNotNone(self.mod.verify_downloaded_script("def broken(:\n", "9.9.9"))
        preserved = self.mod.replace_script_shebang(new_script, "#!/opt/homebrew/bin/python3")
        self.assertEqual(preserved.splitlines()[0], "#!/opt/homebrew/bin/python3")

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "update-system"
            target.write_text('#!/opt/homebrew/bin/python3\n__version__ = "1.1.1"\n', encoding="utf-8")
            target.chmod(0o755)
            mode, resolved_target, _ = self.mod.detect_self_install_mode(target)
            self.assertEqual(mode, "standalone")
            self.assertEqual(resolved_target, target)

            orig_check = self.mod.check_self_update
            orig_download = self.mod.download_file
            self.mod.check_self_update = lambda **kw: info
            self.mod.download_file = lambda url, dest: bool(dest.write_text(new_script, encoding="utf-8") or True)
            try:
                rc_dry = self.mod.run_self_update(self.mod.Runner(), dry_run=True, script_path=target)
                self.assertEqual(rc_dry, 0)
                self.assertIn('__version__ = "1.1.1"', target.read_text(encoding="utf-8"))

                rc = self.mod.run_self_update(self.mod.Runner(), dry_run=False, script_path=target)
                self.assertEqual(rc, 0)
                updated_text = target.read_text(encoding="utf-8")
                self.assertEqual(updated_text.splitlines()[0], "#!/opt/homebrew/bin/python3")
                self.assertIn('__version__ = "9.9.9"', updated_text)
                if not IS_WIN:
                    self.assertEqual(target.stat().st_mode & 0o755, 0o755)
            finally:
                self.mod.check_self_update = orig_check
                self.mod.download_file = orig_download

            # Git symlink mode refuses overwrite and prints git pull hint
            if not IS_WIN:
                fake_repo = Path(tmp) / "repo"
                (fake_repo / ".git").mkdir(parents=True)
                (fake_repo / "bin").mkdir()
                repo_bin = fake_repo / "bin" / "update-system"
                repo_bin.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
                link_path = Path(tmp) / "link-bin"
                link_path.symlink_to(repo_bin)
                mode_link, _, repo_root = self.mod.detect_self_install_mode(link_path)
                self.assertEqual(mode_link, "git_link")
                self.assertEqual(repo_root, fake_repo)

    def test_windows_winget_scoop_choco_and_winupdate_flows(self) -> None:
        winget_sample = (
            "   - \r   \\ \r                                                                      \r"
            "\x1b[1mName                      Id                      Version      Available    Source\x1b[0m\n"
            "----------------------------------------------------------------------------------\n"
            "Git                       Git.Git                 2.47.0       2.48.0       winget\n"
            "Windows Terminal          Microsoft.WindowsTerm…  1.20.11781   1.21.2911    msstore\n"
            "2 upgrades available.\n"
            "The following packages have an upgrade available, but require explicit targeting for upgrade:\n"
            "Name                      Id                      Version      Available    Source\n"
            "----------------------------------------------------------------------------------\n"
            "Node.js                   OpenJS.NodeJS.LTS       20.18.0      22.12.0      winget\n"
        )
        winget_items, pinned_winget = self.mod.parse_winget_upgrade_output(winget_sample)
        self.assertEqual(pinned_winget, ["OpenJS.NodeJS.LTS"])
        self.assertEqual(
            [(it.source, it.name, it.current, it.target, it.detail) for it in winget_items],
            [
                ("WINGET", "Git", "2.47.0", "2.48.0", ""),
                ("WINGET", "Windows Terminal", "1.20.11781", "1.21.2911", "msstore"),
            ],
        )

        scoop_sample = (
            "Name       Installed Version  Latest Version  Missing Dependencies  Info\n"
            "----       -----------------  --------------  --------------------  ----\n"
            "jq         1.7.0              1.7.1                                 \n"
            "nodejs-lts 20.18.0            22.12.0                               Held package\n"
        )
        scoop_items, held_scoop = self.mod.parse_scoop_status_output(scoop_sample)
        self.assertEqual(held_scoop, ["nodejs-lts"])
        self.assertEqual([(it.source, it.name, it.current, it.target) for it in scoop_items], [
            ("SCOOP", "jq", "1.7.0", "1.7.1"),
        ])

        choco_sample = (
            "7zip|24.08|24.09|false\n"
            "git|2.47.0|2.48.0|true\n"
            "Chocolatey v2.3.0\n"
        )
        choco_items, pinned_choco = self.mod.parse_choco_outdated_output(choco_sample)
        self.assertEqual(pinned_choco, ["git"])
        self.assertEqual([(it.source, it.name, it.current, it.target) for it in choco_items], [
            ("CHOCO", "7zip", "24.08", "24.09"),
        ])

        # Single JSON object (PowerShell ConvertTo-Json quirk) and array both parse cleanly.
        single_wu = json.dumps({
            "Id": "abc-123",
            "Title": "2026-12 Cumulative Update for Windows 11",
            "KB": "5048667",
            "Size": 52428800,
            "RebootMayBeRequired": True,
        })
        wu_items = self.mod.parse_windows_updates_json(single_wu)
        self.assertEqual(len(wu_items), 1)
        self.assertEqual(wu_items[0].source, "WIN")
        self.assertEqual(wu_items[0].target, "KB5048667")
        self.assertTrue(wu_items[0].requires_restart)
        self.assertIn("restart", wu_items[0].detail)

        # Tag alignment formatting handles [WINGET] without collapsing spaces.
        self.assertTrue(self.mod.format_update_item(winget_items[0]).startswith("[WINGET] Git"))

        # Scoop cleanup discovery + non-admin guard for choco/WIN + winget/scoop commands.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apps_dir = tmp_path / "apps"
            (apps_dir / "jq" / "1.7.0").mkdir(parents=True)
            (apps_dir / "jq" / "1.7.1").mkdir(parents=True)
            cache_dir = tmp_path / "cache"
            cache_dir.mkdir()
            (cache_dir / "jq#1.7.1.zip").write_bytes(b"x" * 2048)

            failed: list[str] = []
            cleanup = self.mod.get_cleanup_items(
                check_scoop=True,
                scoop_apps_dir=apps_dir,
                scoop_cache_dir=cache_dir,
                failed_steps=failed,
            )
            self.assertEqual([c.kind for c in cleanup], ["scoop_cleanup", "scoop_cache"])
            self.assertIn("2 old app version", cleanup[0].label)
            self.assertIn("1 file(s)", cleanup[1].label)

            orig_run_cmd = self.mod.run_cmd
            recorded: list[list[str]] = []

            def fake_win_run_cmd(cmd, *, capture=False, c_locale=False, extra_env=None):
                recorded.append(list(cmd))
                if cmd[:3] == ["winget", "list", "--id"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout="Google.Antigravity 2.41.1\n", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            class NonAdminRunner:
                is_root = False

            self.mod.run_cmd = fake_win_run_cmd
            try:
                self.assertTrue(self.mod.is_antigravity_managed_by_winget("winget"))
                recorded.clear()
                failed.clear()
                self.mod.install_selected_updates(
                    [winget_items[0], scoop_items[0], choco_items[0], wu_items[0]],
                    NonAdminRunner(),
                    failed,
                    winget_bin="winget",
                    scoop_bin="scoop",
                    choco_bin="choco",
                    ps_bin="powershell.exe",
                    os_name="Windows",
                )
                self.assertIn(
                    [
                        "winget", "upgrade", "--id", "Git.Git", "--exact", "--silent",
                        "--accept-package-agreements", "--accept-source-agreements",
                    ],
                    recorded,
                )
                self.assertIn(["scoop", "update", "jq"], recorded)
                self.assertIn("choco upgrade (requires Administrator)", failed)
                self.assertIn("Windows Update install (requires Administrator)", failed)
                # Ensure choco and Windows Update install commands were NOT executed non-elevated.
                self.assertFalse(any(c[0] == "choco" for c in recorded))
                self.assertFalse(any(c[0] == "powershell.exe" for c in recorded))

                recorded.clear()
                failed.clear()
                self.mod.run_selected_cleanup(cleanup, NonAdminRunner(), failed, scoop_bin="scoop")
                self.assertEqual(recorded, [["scoop", "cleanup", "*"], ["scoop", "cache", "rm", "*"]])
            finally:
                self.mod.run_cmd = orig_run_cmd

    def test_windows_antigravity_html_arch_and_install(self) -> None:
        sample_html = (
            '<a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/'
            '2.42.0-6194469217894400/windows-x64/Antigravity-x64.exe">Windows x64</a>'
            '<a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/'
            '2.42.0-6194469217894400/windows-arm/Antigravity-arm64.exe">Windows ARM64</a>'
        )
        self.assertEqual(
            self.mod.parse_antigravity_download_html(sample_html, "windows-x64", artifact_name="Antigravity-x64.exe"),
            (
                "2.42.0",
                "https://storage.googleapis.com/antigravity-public/antigravity-hub/"
                "2.42.0-6194469217894400/windows-x64/Antigravity-x64.exe",
            ),
        )
        self.assertEqual(
            self.mod.parse_antigravity_download_html(sample_html, "windows-arm", artifact_name="Antigravity-arm64.exe")[0],
            "2.42.0",
        )

        # Emulated ARM64 detection via PROCESSOR_ARCHITEW6432
        orig_wow = os.environ.get("PROCESSOR_ARCHITEW6432")
        orig_arch = os.environ.get("PROCESSOR_ARCHITECTURE")
        try:
            os.environ["PROCESSOR_ARCHITEW6432"] = "ARM64"
            os.environ["PROCESSOR_ARCHITECTURE"] = "AMD64"
            self.assertEqual(self.mod.get_antigravity_windows_arch(), ("windows-arm", "Antigravity-arm64.exe"))
        finally:
            if orig_wow is None:
                os.environ.pop("PROCESSOR_ARCHITEW6432", None)
            else:
                os.environ["PROCESSOR_ARCHITEW6432"] = orig_wow
            if orig_arch is None:
                os.environ.pop("PROCESSOR_ARCHITECTURE", None)
            else:
                os.environ["PROCESSOR_ARCHITECTURE"] = orig_arch

        orig_run_cmd = self.mod.run_cmd
        orig_download = self.mod.download_file
        executed: list[list[str]] = []

        def fake_win_agy_cmd(cmd, *, capture=False, c_locale=False, extra_env=None):
            executed.append(list(cmd))
            if cmd[0] == "tasklist":
                return subprocess.CompletedProcess(
                    cmd, 0, stdout='"Antigravity.exe","1234","Console","1","200,000 K"\n', stderr=""
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        self.mod.run_cmd = fake_win_agy_cmd
        self.mod.download_file = lambda url, dest: bool(dest.write_bytes(b"MZexe") or True)
        failed: list[str] = []
        try:
            self.assertTrue(self.mod.is_antigravity_running(os_name="Windows"))
            item = self.mod.UpdateItem(
                source="APP",
                name="antigravity",
                current="2.41.1",
                target="2.42.0",
                detail="exe",
                download_url="https://example.test/Antigravity-x64.exe",
            )
            restart = self.mod.install_antigravity_windows_update(item, failed)
            self.assertTrue(restart)
            self.assertEqual(failed, [])
            self.assertTrue(any(c[-1] == "/S" and c[0].endswith(".exe") for c in executed))
        finally:
            self.mod.run_cmd = orig_run_cmd
            self.mod.download_file = orig_download

        self.assertTrue(self.mod.check_reboot_required(os_name="Windows", windows_reboot_needed=True))
        self.assertFalse(self.mod.check_reboot_required(os_name="Windows", windows_reboot_needed=False))


if __name__ == "__main__":
    unittest.main()
