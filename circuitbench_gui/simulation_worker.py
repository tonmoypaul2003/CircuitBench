"""Qt notification adapters for the headless simulator."""
from threading import Event

from PyQt6.QtCore import QThread, pyqtSignal

from circuitbench.simulation import NgspiceBackend, execute_run


class SimulationWorker(QThread):
    lifecycle = pyqtSignal(object)

    def __init__(self, executable, folder, parent, *, prepared=None, assignment=None, timeout=None):
        super().__init__(parent)
        self.backend = NgspiceBackend(executable)
        self.folder = folder
        self.prepared = prepared
        self.assignment = assignment
        self.timeout = timeout
        self.cancelled = Event()
        self.code = -1
        self.error = None
        self.result = None

    def kill(self):
        self.cancelled.set()

    def run(self):
        event = execute_run(self.backend, self.folder, prepared=self.prepared,
                            assignment=self.assignment, cancel=self.cancelled, timeout=self.timeout,
                            notify=self.lifecycle.emit)
        self.code, self.error, self.result = event.exit_code, event.error, event.result


class StudyWorker(QThread):
    progress = pyqtSignal(int)

    def __init__(self, solver, project, mode, settings, parent):
        super().__init__(parent)
        self.solver = solver
        self.project = project
        self.mode = mode
        self.settings = settings
        self.cancelled = Event()
        self.record = None
        self.error = None

    def run(self):
        from circuitbench.study_math import run_trials
        try:
            self.record = run_trials(self.project, self.mode, self.settings,
                                     NgspiceBackend(self.solver), cancel=self.cancelled,
                                     progress=self.progress.emit)
        except (OSError, ValueError) as error:
            self.error = str(error)


class TaskWorker(QThread):
    def __init__(self, task, parent):
        super().__init__(parent)
        self.task = task
        self.cancelled = Event()
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.task(self.cancelled)
        except (KeyError, OSError, ValueError) as error:
            self.error = error
