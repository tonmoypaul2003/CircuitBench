"""Interactive native Python commands for the active schematic."""

import ast
import code
from inspect import signature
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
    ("Run operating point", "op()"),
    ("Run AC sweep", 'ac("10", "10k")'),
    ("Show Bode plot", "bode()"),
    ("Show waveform", "plot()"),
)


# Public schematic, simulation and results commands exposed by the desktop.
API_COMMANDS = (
    (cb.circuit.load, 'circuit.load("schematic.cwb")'),
    (cb.circuit.construct, 'circuit.construct("schematic.cwb")'),
    (cb.circuit.active, "circuit.active()"),
    (cb.circuit.describe, "circuit.describe()"),
    (cb.circuit.validate, "circuit.validate()"),
    (cb.circuit.save, 'circuit.save("schematic.cwb")'),
    (cb.circuit.move, "circuit.move(1, 0, parts=[0])"),
    (cb.component.list, "component.list()"),
    (cb.component.get, 'component.get("R1")'),
    (cb.component.edit, 'component.edit("R1", value="2k")'),
    (cb.net.list, "net.list()"),
    (cb.net.get, 'net.get("out")'),
    (cb.netlist.generate, "netlist.generate()"),
    (cb.netlist.export, 'netlist.export("schematic.cir")'),
    (cb.simulate, 'simulate(analysis="operating_point")'),
    (cb.results.latest, "results.latest()"),
    (cb.results.export, 'results.export("waveforms.csv")'),
)


def command_catalog():
    for function, template in API_COMMANDS:
        name = template.split("(", 1)[0]
        yield f"cb.{name}", f"{signature(function)} · {template}", template


def parse_api_call(source):
    try:
        call = ast.parse(source.strip(), mode="eval").body
    except SyntaxError:
        raise ValueError("Enter one API call, such as describe(). Use Ctrl+K and > for Python.") from None
    if not isinstance(call, ast.Call):
        raise ValueError("Enter one API call, such as describe(). Use Ctrl+K and > for Python.")
    name = ast.unparse(call.func).removeprefix("cb.")
    try:
        if any(keyword.arg is None for keyword in call.keywords):
            raise ValueError
        args = [ast.literal_eval(arg) for arg in call.args]
        kwargs = {keyword.arg: ast.literal_eval(keyword.value) for keyword in call.keywords}
        if len(kwargs) != len(call.keywords):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Use literal arguments in Commands. Use Ctrl+K and > for Python expressions.") from None
    return name, args, kwargs


class CommandBar(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.session = cb.EngineSession(editor.project)
        namespace = {
            "cb": cb, "plot": self.plot, "bode": self.bode, "run": editor.run,
            "describe": cb.circuit.describe, "parts": self.parts, "set_value": self.set_value,
            "op": self.operating_point, "ac": self.ac,
        }
        self.python = code.InteractiveConsole(namespace.copy())
        self.api = {name: function for name, function in namespace.items() if callable(function)}
        self.api.update((template.split("(", 1)[0], function) for function, template in API_COMMANDS)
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
        self.prompt = QLabel("API")
        row.addWidget(self.prompt)
        self.input = QLineEdit(placeholderText="Try describe() or choose an example")
        self.input.setAccessibleName("CircuitBench API command")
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
        if not line.strip():
            return
        if not self.history or line != self.history[-1]:
            self.history.append(line)
            self.history = self.history[-100:]
        self.history_index = len(self.history)
        self.draft = ""
        self.transcript.appendPlainText(f"API › {line}")

        def invoke():
            try:
                name, args, kwargs = parse_api_call(line)
                if name not in self.api:
                    raise ValueError(f"Unknown API command: {name}. Use Ctrl+K to browse commands.")
                result = self.api[name](*args, **kwargs)
                if isinstance(result, cb.simulation.SimulationResult):
                    print(f"{result.plot.title}: {len(result.plot.rows)} samples. Use plot(), bode(), or results.export().")
                elif result is not None:
                    print(result)
            except (ValueError, TypeError, KeyError, OSError) as error:
                print(str(error))

        self.execute(invoke)

    def run_python_line(self, line):
        self.transcript.appendPlainText(f"Python › {line}")
        try:
            compiled = compile(line, "<CircuitBench palette>", "single")
        except (SyntaxError, ValueError) as error:
            self.transcript.appendPlainText(str(error))
            return
        self.execute(lambda: self.python.runcode(compiled))

    def choose_script(self):
        name, _ = QFileDialog.getOpenFileName(self, "Run Python script", filter="Python scripts (*.py)")
        if name:
            self.run_script(Path(name))

    def run_script(self, path):
        self.transcript.appendPlainText(f"Running {path.name}")
        try:
            compiled = compile(path.read_bytes(), str(path), "exec")
        except (OSError, SyntaxError, ValueError) as error:
            self.transcript.appendPlainText(str(error))
            return
        self.execute(lambda: self.python.runcode(compiled))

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
