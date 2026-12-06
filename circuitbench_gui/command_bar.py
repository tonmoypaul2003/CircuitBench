"""Interactive native Python commands for the active schematic."""

import code
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QMenu, QToolButton, QVBoxLayout, QWidget,
)

import circuitbench as cb


COMMAND_EXAMPLES = (
    ("Describe circuit", "describe()"),
    ("List components", "parts()"),
    ("Set component value", 'set_value("R1", "2k")'),
    ("Run operating point", "result = op()"),
    ("Run AC sweep", 'result = ac("10", "10k")'),
    ("Show Bode plot", "bode()"),
    ("Show waveform", "plot()"),
)


class CommandBar(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.session = cb.EngineSession(editor.project)
        self.console = code.InteractiveConsole({
            "cb": cb, "plot": self.plot, "bode": self.bode, "run": editor.run,
            "describe": cb.circuit.describe, "parts": self.parts, "set_value": self.set_value,
            "op": self.operating_point, "ac": self.ac,
        })
        self.history = []
        self.history_index = 0
        self.draft = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(4)
        self.transcript = QPlainTextEdit(readOnly=True)
        self.transcript.setAccessibleName("Command output")
        self.transcript.setMaximumBlockCount(500)
        self.transcript.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.transcript, 1)

        row = QHBoxLayout()
        layout.addLayout(row)
        self.prompt = QLabel(">>>")
        row.addWidget(self.prompt)
        self.input = QLineEdit(placeholderText="Try describe() or choose an example")
        self.input.setAccessibleName("Python command")
        self.input.setFont(self.transcript.font())
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input, 1)
        examples = QToolButton(text="Examples")
        examples.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(examples)
        for label, text in COMMAND_EXAMPLES:
            menu.addAction(label, lambda checked=False, text=text: self.focus_command(text))
        examples.setMenu(menu)
        row.addWidget(examples)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.transcript.clear)
        row.addWidget(clear)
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

    def focus_command(self, text=None):
        if text is not None:
            self.input.setText(text)
            self.input.selectAll()
        self.input.setFocus()

    @staticmethod
    def parts():
        return {part.ref: part.value for part in cb.component.list()}

    @staticmethod
    def set_value(reference, value):
        return cb.component.edit(reference, value=str(value)).value

    @staticmethod
    def operating_point():
        return cb.simulate(analysis="operating_point")

    @staticmethod
    def ac(start="10", end="10k"):
        return cb.simulate(analysis="ac_sweep", start=start, end=end)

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
