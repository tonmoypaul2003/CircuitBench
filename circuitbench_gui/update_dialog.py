"""Qt workflow for checking, downloading, and applying an update."""
from http.client import HTTPException
import sys
from pathlib import Path

from PyQt6.QtCore import QEventLoop, Qt, pyqtSignal
from PyQt6.QtWidgets import QMessageBox, QProgressDialog

from . import updater
from .simulation_worker import TaskWorker


class UpdateWorker(TaskWorker):
    progress = pyqtSignal(int)

    def __init__(self, parent, task):
        super().__init__(lambda cancel: task(cancel, self.progress.emit), parent)

    def run(self):
        try:
            super().run()
        except HTTPException as error:
            self.error = ValueError(f"The GitHub connection ended unexpectedly. {error}")


def run_task(editor, label, task, total=0):
    worker = UpdateWorker(editor, task)
    progress = QProgressDialog(label, "Cancel", 0, total, editor)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    progress.canceled.connect(worker.cancelled.set)
    worker.progress.connect(progress.setValue, Qt.ConnectionType.QueuedConnection)
    loop = QEventLoop()
    worker.finished.connect(loop.quit, Qt.ConnectionType.QueuedConnection)
    progress.show()
    worker.start()
    loop.exec()
    worker.wait()
    result, error, cancelled = worker.result, worker.error, worker.cancelled.is_set()
    progress.close()
    progress.deleteLater()
    worker.deleteLater()
    if cancelled:
        if isinstance(result, Path):
            result.unlink(missing_ok=True)
        return None, True
    if error is not None:
        raise error
    return result, False


def check_for_updates(editor, current):
    try:
        release, cancelled = run_task(
            editor, "Checking GitHub for updates…", lambda _cancel, _progress: updater.newer_release(current)
        )
        if cancelled:
            return
        if release is None:
            QMessageBox.information(editor, "CircuitBench updates", "You are on the latest published version.")
            return
        if sys.platform != "win32" or not getattr(sys, "frozen", False):
            QMessageBox.information(
                editor, "CircuitBench updates",
                f"{release.tag} is available on GitHub Releases. Automatic installation is available in the Windows executable."
            )
            return
        answer = QMessageBox.question(
            editor, "CircuitBench update available",
            f"Download and install CircuitBench {release.tag}? CircuitBench will restart after installation.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        executable = Path(sys.executable).resolve()
        staged, cancelled = run_task(
            editor, f"Downloading CircuitBench {release.tag}…",
            lambda cancel, progress: updater.download(release, executable, cancel, progress), release.size,
        )
        if cancelled or staged is None:
            return
        editor.pending_update = executable, staged, release
        if not getattr(editor,"workspace",editor).close():
            editor.pending_update = None
            staged.unlink(missing_ok=True)
    except (OSError, ValueError) as error:
        QMessageBox.warning(editor, "CircuitBench update", str(error))
