"""Interactive native Python commands for the active schematic."""

import code
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QToolButton, QVBoxLayout, QWidget,
)

import circuitbench as cb


class CommandBar(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.session = cb.EngineSession(editor.project)
        self.console = code.InteractiveConsole({
            "cb": cb, "plot": self.plot, "bode": self.bode, "run": editor.run,
        })
        self.history = []
        self.history_index = 0
        self.draft = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(4)
        self.transcript = QPlainTextEdit(readOnly=True)
        self.transcript.setAccessibleName("Command output")
        self.transcript.setMaximumHeight(130)
        self.transcript.setMaximumBlockCount(500)
        self.transcript.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.transcript)
        self.transcript.hide()

        row = QHBoxLayout()
        layout.addLayout(row)
        self.prompt = QLabel(">>>")
        row.addWidget(self.prompt)
        self.input = QLineEdit(placeholderText="Python command · try cb.circuit.describe()")
        self.input.setAccessibleName("Python command")
        self.input.setFont(self.transcript.font())
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input, 1)
        self.output_button = QToolButton(text="Output", checkable=True)
        self.output_button.toggled.connect(self.transcript.setVisible)
        row.addWidget(self.output_button)
        script = QPushButton("Run script…")
        script.setToolTip("Run a trusted local Python script in this console session")
        script.clicked.connect(self.choose_script)
        row.addWidget(script)
        for key, delta in (("Up", -1), ("Down", 1)):
            shortcut = QShortcut(QKeySequence(key), self.input)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda delta=delta: self.recall(delta))
        abandon = QShortcut(QKeySequence("Escape"), self.input)
        abandon.setContext(Qt.ShortcutContext.WidgetShortcut)
        abandon.activated.connect(self.abandon)

    def abandon(self):
        self.console.resetbuffer()
        self.prompt.setText(">>>")
        self.input.clear()
        self.editor.canvas.setFocus()

    def recall(self, delta):
        if self.history_index == len(self.history):
            self.draft = self.input.text()
        self.history_index = max(0, min(len(self.history), self.history_index + delta))
        value = self.draft if self.history_index == len(self.history) else self.history[self.history_index]
        self.input.setText(value)

    def execute(self, operation):
        editor = self.editor
        project = editor.project
        if project is not self.session.project:
            self.session.activate(project)
        self.session.backend = cb.NgspiceBackend(editor.solver)
        previous = project.dump()
        output = StringIO()
        with cb.use_session(self.session), redirect_stdout(output), redirect_stderr(output):
            try:
                operation()
            except SystemExit:
                print("Use the window controls to exit CircuitBench.")
        if self.session.project is not project:
            candidate = self.session.project
            editor.replace(candidate)
            if editor.project is not candidate:
                self.session.activate(editor.project)
        elif project.dump() != previous:
            editor.undo_stack.append(previous)
            editor.redo_stack.clear()
            editor.select(None)
            editor.refresh()
        if output.getvalue():
            self.transcript.appendPlainText(output.getvalue().rstrip())

    def submit(self):
        line = self.input.text()
        self.input.clear()
        if not line and not self.console.buffer:
            return
        if line and (not self.history or line != self.history[-1]):
            self.history.append(line)
            self.history = self.history[-100:]
        self.history_index = len(self.history)
        self.draft = ""
        self.transcript.appendPlainText(f"{self.prompt.text()} {line}")
        self.output_button.setChecked(True)

        def push():
            more = self.console.push(line)
            self.prompt.setText("..." if more else ">>>")

        self.execute(push)

    def choose_script(self):
        name, _ = QFileDialog.getOpenFileName(self, "Run Python script", filter="Python scripts (*.py)")
        if name:
            self.run_script(Path(name))

    def run_script(self, path):
        self.console.resetbuffer()
        self.prompt.setText(">>>")
        self.transcript.appendPlainText(f"Running {path.name}")
        self.output_button.setChecked(True)
        try:
            compiled = compile(path.read_bytes(), str(path), "exec")
        except (OSError, SyntaxError, ValueError) as error:
            self.transcript.appendPlainText(str(error))
            return
        self.execute(lambda: self.console.runcode(compiled))

    def plot(self, result=None, *, node=None):
        """Display a result in the waveform viewer."""
        self.show_result(result, node)

    def bode(self, result=None, *, node=None):
        """Display magnitude in dB and phase in degrees on separate subplots."""
        self.show_result(result, node, bode=True)

    def show_result(self, result, node, *, bode=False):
        result = cb.results.latest() if result is None else result
        if result is None:
            raise ValueError("Use cb.simulate() before plotting.")
        selected = None
        if node is not None:
            nodes = (node,) if isinstance(node, str) else tuple(node)
            names = {name.casefold(): i for i, name in enumerate(result.plot.names)}
            selected = [names[f"v({item})".casefold()] for item in nodes]
        if bode and result.plot.names[0].casefold() != "frequency":
            raise ValueError("A Bode plot requires a frequency sweep.")
        page = self.editor.add_plot_page(result.plot, result.revision, selected)
        if bode:
            page.subplots[0].presentation.setCurrentIndex(2)
            page.add_subplot(selected).presentation.setCurrentIndex(1)
            page.active.setCurrentIndex(0)
        self.editor.open_plots()
