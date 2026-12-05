"""Qt notification adapter for the headless simulator."""
from threading import Event

from PyQt6.QtCore import QThread

from circuitbench.simulation import NgspiceBackend, SimulationCancelled, SimulationError, read_run


class SimulationWorker(QThread):
    def __init__(self, executable, folder, parent, *, prepared=None, assignment=None):
        super().__init__(parent)
        self.backend = NgspiceBackend(executable)
        self.folder = folder
        self.prepared = prepared
        self.assignment = assignment
        self.cancelled = Event()
        self.code = -1
        self.error = None
        self.result = None

    def kill(self):
        self.cancelled.set()

    def run(self):
        try:
            self.code = self.backend.execute(self.folder, cancel=self.cancelled)
            if self.code == 0 and self.prepared is not None and not self.cancelled.is_set():
                self.result = read_run(self.folder, self.prepared, assignment=self.assignment)
        except SimulationCancelled:
            pass
        except (OSError, ValueError) as error:
            self.error = str(error)
