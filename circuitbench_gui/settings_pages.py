"""Functional settings pages shared by the desktop preferences dialog."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QKeySequenceEdit,
                             QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                             QVBoxLayout)

from .keyboard_commands import PLOT_KEYS, SCHEMATIC_KEYS
from .preferences import pref, recovery_dir

_DIAGNOSTICS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="solver-check")


def run_solver_checks(solver, digital):
    from circuitbench.hdl import compiler_tools

    try:
        tools = [(path, "-V") for path in compiler_tools()] if digital else [(solver, "--version")]
        if not tools[0][0]:
            return "No ngspice executable was found."
        output = []
        for path, version_flag in tools:
            result = subprocess.run([path, version_flag], capture_output=True, text=True,
                                    errors="replace", timeout=8,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            output.append(f"{path}\nExit status {result.returncode}\n{result.stdout}{result.stderr}".strip())
        if digital:
            from circuitbench.digital import Design
            from circuitbench.hdl_live import LiveVerilog

            design = Design()
            design.input("input_signal")
            design.gate("NOT", ["input_signal"], "output_signal")
            try:
                with LiveVerilog(design, timeout=8) as session:
                    session.transact(1000, {"input_signal": "1"})
                    passed = session.values["output_signal"] == "0"
                output.append("Live HDL input and output probe: " + ("passed" if passed else "unexpected output"))
            except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                output.append(f"Live HDL probe failed: {error}")
        else:
            with TemporaryDirectory(prefix="cb-solver-check-") as directory:
                folder = Path(directory)
                deck = folder / "probe.cir"
                deck.write_text(
                    "CircuitBench XSPICE diagnostic\n"
                    "Vin in 0 5\nAin [in] [din] adc\n"
                    "Aout [din] [out] dac\nRout out 0 1k\n"
                    ".model adc adc_bridge(in_low=1 in_high=3)\n"
                    ".model dac dac_bridge(out_low=0 out_high=5)\n"
                    ".control\nop\nprint v(out)\nquit\n.endc\n.end\n", encoding="ascii")
                result = subprocess.run([solver, "-n", "-b", deck.name], cwd=directory, capture_output=True,
                                        text=True, errors="replace", timeout=8,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                import re

                match = re.search(r"v\(out\)\s*=\s*([-+0-9.eE]+)", result.stdout)
                passed = result.returncode == 0 and match and abs(float(match[1])-5) < 1e-6
                output.append("XSPICE ADC/DAC probe: " + ("passed" if passed else "failed"))
                if not passed:
                    output.append(result.stdout + result.stderr)
        return "\n\n".join(output)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        return str(error)


def settings_pages(dialog, editor, plugins):
    settings = editor.theme_settings

    def change(key, value):
        settings.setValue(f"preferences/{key}", value)

    def field(form, key, title, default, validator=None):
        widget = QLineEdit(pref(key, default, settings))

        def save():
            value = widget.text().strip()
            if validator and not validator(value):
                QMessageBox.warning(dialog, title, "Enter a valid engineering value.")
                widget.setText(pref(key, default, settings))
                return
            change(key, value)

        widget.editingFinished.connect(save)
        dialog.preference(form, title, widget, lambda: (widget.setText(default), save()), key, default)
        return widget

    def integer(form, key, title, default, minimum, maximum, callback=None, suffix=""):
        widget = QSpinBox()
        widget.setRange(minimum, maximum)
        widget.setSuffix(suffix)
        widget.setKeyboardTracking(False)
        widget.setValue(pref(key, default, settings))

        def save(value):
            change(key, value)
            if callback:
                callback(value)

        widget.valueChanged.connect(save)
        dialog.preference(form, title, widget, lambda: widget.setValue(default), key, default)
        return widget

    def toggle(form, key, title, default, callback=None):
        widget = QCheckBox(checked=pref(key, default, settings))

        def save(value):
            change(key, value)
            if callback:
                callback(value)

        widget.toggled.connect(save)
        dialog.preference(form, title, widget, lambda: widget.setChecked(default), key, default)
        return widget

    def directory(form, key, title):
        widget = field(form, key, title, "")
        def browse():
            path = QFileDialog.getExistingDirectory(dialog, title, widget.text())
            if path:
                widget.setText(path)
                widget.editingFinished.emit()
        dialog.add_button(form, f"Browse for {title.lower()}…", browse)
        return widget

    def sheets():
        workspace = getattr(editor, "workspace", None)
        return [page for page in workspace.documents() if hasattr(page, "canvas")] if workspace else [editor]

    canvas = dialog.add_page("Canvas & Drawing", "Grid spacing and the default view scale for new schematics.")
    integer(canvas, "canvas_cell", "Default grid display size", 18, 9, 50, suffix=" px")
    integer(canvas, "canvas_zoom_step", "Wheel zoom per step", 15, 5, 75, suffix=" %")
    toggle(canvas, "vertical_wire_first", "Route wires vertically first", False)
    dialog.add_toggle(canvas, editor.dots_action)

    files = dialog.add_page("Files & Recovery", "Recovery snapshots are saved separately from project files.")
    directory(files, "project_folder", "Default project folder")
    directory(files, "export_folder", "Default export folder")
    integer(files, "recovery_minutes", "Recovery interval (0 disables)", 0, 0, 120, suffix=" min")
    integer(files, "recovery_count", "Recovery snapshots per open schematic", 1, 1, 25)
    toggle(files, "reopen_documents", "Reopen saved tabs on launch", False)

    def recover():
        path, _ = QFileDialog.getOpenFileName(dialog, "Open recovery snapshot", str(recovery_dir()),
                                              "Workbench schematic (*.cwb)")
        if path:
            try:
                from circuitbench.model import Project
                project = Project.load(Path(path).read_text(encoding="utf-8"))
                workspace = getattr(editor, "workspace", None)
                if workspace:
                    sheet = workspace.new_schematic()
                    sheet.project = project
                    sheet.refresh()
                else:
                    editor.replace(project)
                dialog.accept()
            except (ValueError, OSError) as error:
                QMessageBox.warning(dialog, "Recovery", str(error))

    dialog.add_button(files, "Open recovery snapshot…", recover)

    from circuitbench.model import number

    def numeric(test, blank=False):
        def valid(value):
            if not value:
                return blank
            try:
                return test(number(value))
            except (ValueError, OverflowError):
                return False
        return valid

    defaults = dialog.add_page("Simulation Defaults", "Applies to new schematics. Existing project settings are retained.")
    field(defaults, "temperature", "Temperature (°C, blank uses solver default)", "",
          numeric(lambda value: value > -273.15, True))
    for key, title in (("reltol", "Relative tolerance"), ("abstol", "Absolute tolerance")):
        field(defaults, key, title, "", numeric(lambda value: value > 0, True))
    field(defaults, "transient_step", "Transient step", "10u", numeric(lambda value: value > 0))
    field(defaults, "transient_stop", "Transient stop time", "5m", numeric(lambda value: value > 0))
    integer(defaults, "simulation_timeout", "Desktop simulation timeout (0 disables)", 0, 0, 86400, suffix=" s")

    project = dialog.add_page("Project Settings", "These settings belong to the current schematic and are saved with it.")
    from .analysis_setup import setup

    dialog.add_button(project, "Analysis setup…", lambda: setup(editor))
    for action in editor.menuBar().actions():
        submenu = action.menu()
        if submenu is None:
            continue
        for item in submenu.actions():
            if item.text().replace("&", "") in {"Simulation options…", "Design variables…"}:
                dialog.add_button(project, item.text().replace("&", ""), item.trigger)

    diagnostics = dialog.add_page("Solver Diagnostics", "Query executable versions and run a small XSPICE or live HDL probe.")
    text = QPlainTextEdit(readOnly=True)
    text.setMinimumHeight(160)
    diagnostics.addRow(text)
    timer = QTimer(dialog, interval=100)
    future = None

    def poll():
        if future is not None and future.done():
            timer.stop()
            text.setPlainText(future.result())

    timer.timeout.connect(poll)

    def test(digital):
        nonlocal future
        if future is not None and not future.done():
            return
        text.setPlainText("Checking executable…")
        future = _DIAGNOSTICS.submit(run_solver_checks, editor.solver, digital)
        timer.start()

    dialog.add_button(diagnostics, "Test ngspice", lambda: test(False))
    dialog.add_button(diagnostics, "Test Icarus and vvp", lambda: test(True))

    waves = dialog.add_page("Waveforms & Reports", "Defaults for new digital waveform pages and simulation reports.")
    radix = QComboBox()
    radix.addItems(["Binary", "Octal", "Decimal", "Hexadecimal"])
    radix.setCurrentText(pref("wave_radix", "Hexadecimal", settings))
    radix.currentTextChanged.connect(lambda value: change("wave_radix", value))
    dialog.preference(waves, "Default bus radix", radix, lambda: radix.setCurrentText("Hexadecimal"),
                      "wave_radix", "Hexadecimal")
    toggle(waves, "prefer_pdf_export", "Prefer PDF for schematic export", False)
    for key, label, default in (("report_schematic", "Include schematic and settings", True),
                                 ("report_data", "Include data points", False),
                                 ("report_bias", "Include operating-point results when available", False)):
        toggle(waves, key, label, default)

    libraries = dialog.add_page("Libraries & Models", "Choose a local model folder and import its compatible files into the active circuit.")
    model_folder = directory(libraries, "model_folder", "Model library folder")

    def scan_models():
        directory = Path(model_folder.text())
        if not model_folder.text() or not directory.is_dir():
            QMessageBox.warning(dialog, "Model folder", "Choose an existing directory first.")
            return
        paths = sorted(path for path in directory.iterdir()
                       if path.is_file() and path.suffix.lower() in {".lib", ".mod", ".sub", ".cir", ".sp", ".mdl"})
        count, issues = editor.import_library_files(paths)
        QMessageBox.information(dialog, "Model folder", f"Imported {count} entries.\n" + "\n".join(issues))

    dialog.add_button(libraries, "Import models from folder…", scan_models)

    performance = dialog.add_page("Performance & Storage", "Adjust Live DC scheduling and where new run artifacts are stored.")
    integer(performance, "history_rows", "Recent runs shown per session (0 shows all)", 0, 0, 5000)
    integer(performance, "wave_ticks", "Minimum spacing between event labels", 35, 20, 150, suffix=" px")
    integer(performance, "live_delay", "Live DC refresh delay", 400, 100, 10000,
            lambda value: [sheet.live_timer.setInterval(value) for sheet in sheets()], " ms")
    directory(performance, "runs_folder", "Simulation run folder")

    access = dialog.add_page("Accessibility", "Adjust schematic labels, desktop text, and animation.")
    integer(access, "canvas_label_scale", "Schematic label scale", 100, 75, 200,
            lambda _: [sheet.canvas.update() for sheet in sheets()], " %")
    integer(access, "ui_scale", "Desktop text scale (next launch)", 100, 85, 175, suffix=" %")
    toggle(access, "logic_level_labels", "Label all four digital states on waveform segments", False)
    toggle(access, "reduce_motion", "Reduce notification and current-flow motion", False,
           lambda _: [sheet.update_current_flow() for sheet in sheets()])

    if plugins is not None:
        toggle(plugins, "plugins_safe_mode", "Disable extensions on next launch", False)
        dialog.add_button(plugins, "Restore a removed plugin…", dialog.plugin_panel.restore_removed)
    shortcuts = dialog.add_page("Keyboard Shortcuts", "Set shortcut overrides. Reopen CircuitBench to apply changes.")
    dialog.add_button(shortcuts, "Customize shortcuts and profiles…", lambda: shortcut_dialog(dialog, settings))


def shortcut_dialog(parent, settings):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Keyboard shortcut profiles")
    layout = QVBoxLayout(dialog)
    scope, command, sequence = QComboBox(), QComboBox(), QKeySequenceEdit()
    scope.addItems(["Schematic", "Simulation"])
    for widget in (scope, command, sequence):
        layout.addWidget(widget)
    profiles = {"Schematic": schematic_shortcut_definitions(), "Simulation": PLOT_KEYS}

    def current():
        return profiles[scope.currentText()]

    def refresh_key():
        key = command.currentData()
        if key:
            sequence.setKeySequence(QKeySequence(shortcut_keys(scope.currentText(), key, current()[key][1], settings)[0]))

    def refresh_commands():
        command.clear()
        for key, (label, _) in current().items():
            command.addItem(label, key)
        refresh_key()

    scope.currentTextChanged.connect(refresh_commands)
    command.currentIndexChanged.connect(refresh_key)
    refresh_commands()

    def store():
        key = command.currentData()
        context = scope.currentText()
        value = sequence.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        try:
            validate_profile(context, {**shortcut_profile(context, settings), key: value})
        except ValueError as error:
            QMessageBox.warning(dialog, "Shortcut conflict", str(error))
            return
        settings.setValue(f"preferences/shortcut/{context}/{key}", value)

    def reset():
        settings.remove(f"preferences/shortcut/{scope.currentText()}/{command.currentData()}")
        refresh_key()

    def transfer(export):
        picker = QFileDialog.getSaveFileName if export else QFileDialog.getOpenFileName
        filename, _ = picker(dialog, "Shortcut profiles", filter="JSON (*.json)")
        if not filename:
            return
        path = Path(filename)
        try:
            if export:
                path.write_text(json.dumps({c: shortcut_profile(c, settings) for c in profiles}, indent=2), encoding="utf8")
            else:
                payload = json.loads(path.read_text(encoding="utf8"))
                if not isinstance(payload, dict) or set(payload) != set(profiles):
                    raise ValueError("Expected Schematic and Simulation shortcut profiles.")
                for context, bindings in payload.items():
                    validate_profile(context, bindings)
                for context, bindings in payload.items():
                    settings.remove(f"preferences/shortcut/{context}")
                    for key, value in bindings.items():
                        settings.setValue(f"preferences/shortcut/{context}/{key}", value)
                refresh_key()
        except (OSError, ValueError) as error:
            QMessageBox.warning(dialog, "Shortcut profiles", str(error))

    for caption, callback in (("Save shortcut", store), ("Reset shortcut", reset),
                              ("Import profile…", lambda: transfer(False)), ("Export profile…", lambda: transfer(True))):
        button = QPushButton(caption)
        button.clicked.connect(callback)
        layout.addWidget(button)
    dialog.exec()


def shortcut_profile(context, settings):
    settings.beginGroup(f"preferences/shortcut/{context}")
    try:
        return {key: settings.value(key, "", type=str) for key in settings.childKeys()}
    finally:
        settings.endGroup()


def shortcut_keys(context, key, defaults, settings):
    setting = f"preferences/shortcut/{context}/{key}"
    return (settings.value(setting, "", type=str),) if settings.contains(setting) else defaults


def plugin_shortcut_id(plugin, label):
    return f"plugin.{plugin.identifier}.{dict(plugin.commands)[label]}.{plugin.commands.index((label, dict(plugin.commands)[label]))}"


def schematic_shortcut_definitions():
    from .plugin_engine import PluginEngine

    return SCHEMATIC_KEYS | {
        plugin_shortcut_id(plugin, label): (f"{plugin.name} · {label}", ("",))
        for plugin in PluginEngine().installed()
        for label, _ in plugin.commands
    }


def validate_profile(context, bindings):
    defaults = schematic_shortcut_definitions() if context == "Schematic" else PLOT_KEYS
    if not isinstance(bindings, dict) or set(bindings) - defaults.keys():
        raise ValueError("Unknown command in shortcut profile.")
    seen = {}
    for key, (label, keys) in defaults.items():
        for value in ((bindings[key],) if key in bindings else keys):
            if not isinstance(value, str):
                raise ValueError("Shortcut values must be text.")
            if not value:
                continue
            sequence = QKeySequence.fromString(value, QKeySequence.SequenceFormat.PortableText)
            normalized = sequence.toString(QKeySequence.SequenceFormat.PortableText)
            if not normalized:
                raise ValueError(f"Invalid shortcut for {label}.")
            if normalized in seen and seen[normalized] != label:
                raise ValueError(f"{normalized} is already assigned to {seen[normalized]}.")
            seen[normalized] = label
