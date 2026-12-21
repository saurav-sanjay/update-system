#!/usr/bin/env python3
"""Unit and pseudo-terminal UI tests for update-system."""

from __future__ import annotations

import fcntl
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import pty
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import termios
import threading
import time
import unittest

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

        for bad_args in (["--apt-only", "--snap-only"], ["--antigravity-only", "--no-antigravity"]):
            res = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), *bad_args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 2)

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
                self.assertEqual(installed.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/python3")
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


if __name__ == "__main__":
    unittest.main()
