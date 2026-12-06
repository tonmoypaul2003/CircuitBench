import base64
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from circuitbench_gui import updater


class UpdaterTests(unittest.TestCase):
    def release_data(self, tag):
        url = f"https://github.com/{updater.REPOSITORY}/releases/download/{tag}/CircuitBench.exe"
        return {"tag_name": tag, "assets": [{
            "name": "CircuitBench.exe", "state": "uploaded", "size": 3,
            "digest": "sha256:" + sha256(b"exe").hexdigest(), "browser_download_url": url,
        }]}

    def test_release_requires_newer_version_and_verifiable_binary(self):
        data = self.release_data("v0.7.0-beta")
        with patch.object(updater, "request", return_value=BytesIO(json.dumps(data).encode())):
            self.assertIsNone(updater.newer_release("0.7.0-beta"))
        data = self.release_data("v0.7.0")
        with patch.object(updater, "request", return_value=BytesIO(json.dumps(data).encode())):
            self.assertEqual(updater.newer_release("0.7.0-beta").tag, "v0.7.0")
        with patch.object(updater, "request", return_value=BytesIO(json.dumps(self.release_data("v0.7.0.1")).encode())):
            self.assertEqual(updater.newer_release("0.7.0").tag, "v0.7.0.1")
        self.assertEqual(updater.version_key("0.7.0"), updater.version_key("0.7.0.0"))
        data["assets"][0]["digest"] = None
        with patch.object(updater, "request", return_value=BytesIO(json.dumps(data).encode())):
            with self.assertRaisesRegex(ValueError, "verifiable"):
                updater.newer_release("0.7.0-beta")

    def test_download_verifies_bytes_and_removes_cancelled_or_corrupt_files(self):
        release = updater.Release("v0.8.0", "https://github.com", 3, sha256(b"exe").hexdigest())
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "CircuitBench.exe"
            executable.write_bytes(b"original")
            progress = []
            with patch.object(updater, "request", return_value=BytesIO(b"exe")):
                staged = updater.download(release, executable, Event(), progress.append)
            self.assertEqual(staged.read_bytes(), b"exe")
            self.assertEqual(progress, [3])
            staged.unlink()
            with patch.object(updater, "request", return_value=BytesIO(b"bad")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    updater.download(release, executable, Event(), progress.append)
            cancel = Event()
            cancel.set()
            with patch.object(updater, "request", return_value=BytesIO(b"exe")):
                self.assertIsNone(updater.download(release, executable, cancel, progress.append))
            self.assertEqual(list(Path(directory).iterdir()), [executable])
            self.assertEqual(executable.read_bytes(), b"original")

    @unittest.skipUnless(sys.platform == "win32", "Windows replacement helper")
    def test_installer_replaces_file_and_requests_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "CircuitBench name & space.exe"
            staged = Path(directory) / "verified.download"
            target.write_bytes(b"original")
            staged.write_bytes(b"new")
            script = """
function Start-Process {
    param($FilePath, $WorkingDirectory)
    [IO.File]::WriteAllText("$FilePath.restarted", $env:PYINSTALLER_RESET_ENVIRONMENT)
}
""" + updater.INSTALL_SCRIPT.replace(
                "[void][Windows.Forms.MessageBox]::Show($message, 'CircuitBench update')",
                "[Console]::Error.WriteLine($message)",
            )
            script = script.replace("    Add-Type -AssemblyName System.Windows.Forms", "")
            args = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            env = dict(os.environ, CB_UPDATE_TARGET=str(target), CB_UPDATE_STAGE=str(staged),
                       CB_UPDATE_PID="2147483647", CB_UPDATE_SHA256=sha256(b"new").hexdigest())
            powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", args],
                                    env=env, capture_output=True, timeout=15,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(target.read_bytes(), b"new")
            self.assertEqual(Path(f"{target}.restarted").read_text(), "1")
            self.assertFalse(staged.exists())
            self.assertFalse(Path(f"{staged}.backup").exists())


class UpdaterDialogTests(unittest.TestCase):
    def test_help_action_checks_in_background_and_reports_current_version(self):
        from PyQt6.QtWidgets import QApplication
        from circuitbench_gui.app import Editor, VERSION

        application = QApplication.instance() or QApplication([])
        window = Editor()
        try:
            action = next(
                action for menu in window.menuBar().actions() if menu.menu()
                for action in menu.menu().actions() if action.text() == "Check for updates…"
            )
            with patch.object(updater, "newer_release", return_value=None) as check, patch(
                "circuitbench_gui.update_dialog.QMessageBox.information"
            ) as notify:
                action.trigger()
            check.assert_called_once_with(VERSION)
            self.assertIn("latest published version", notify.call_args.args[2])
            self.assertIsNone(window.pending_update)
        finally:
            window.close()
            application.processEvents()
