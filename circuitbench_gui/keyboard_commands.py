"""Keyboard commands for the schematic and Simulation windows."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication,
                             QComboBox, QDialog, QDialogButtonBox, QLineEdit, QPlainTextEdit,
                             QTabWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget)


SCHEMATIC_KEYS = {
    "fit": ("Fit schematic", ("F", "Shift+F")),
    "ground": ("Place ground", ("G",)),
    "label": ("Place net label", ("L",)),
    "voltage": ("Place voltage marker", ("M", "Ctrl+M")),
    "differential": ("Place differential voltage marker", ("Ctrl+Shift+M",)),
    "current": ("Place current marker", ("Ctrl+I", "Ctrl+Alt+I")),
    "power": ("Place power marker", ("Ctrl+P", "Ctrl+Alt+P")),
    "analysis": ("Analysis setup", ("A",)),
    "run": ("Run simulation", ("Space", "F5")),
    "cancel": ("Cancel active simulation", ("Shift+F5",)),
    "handwriting": ("Open or close handwritten circuit window", ("Ctrl+H", "Ctrl+Shift+H")),
    "plots": ("Open Simulation window", ("F6",)),
    "netlist": ("Preview netlist", ("Ctrl+L",)),
    "select": ("Select / cancel drawing mode", ("Esc",)),
    "wire": ("Draw wire", ("W",)),
    "junction": ("Place junction", ("J",)),
    "part": ("Find component", ("P",)),
    "rotate": ("Rotate selected part", ("R",)),
    "copy": ("Copy selection", ("Ctrl+C",)),
    "cut": ("Cut selection", ("Ctrl+X",)),
    "paste": ("Paste selection", ("Ctrl+V",)),
    "duplicate": ("Duplicate selection", ("Ctrl+D",)),
    "commands": ("Open Commands", ("Ctrl+Shift+C", 'Ctrl+`')),
    "delete": ("Delete selection", ("Delete",)),
    "annotation": ("Add text annotation", ("Shift+T",)),
    "properties": ("Edit selection properties", ("Alt+Return",)),
    "readings": ("Toggle schematic readings", ("Ctrl+Shift+R",)),
    "flow": ("Toggle operating-point current flow", ("Ctrl+Shift+F",)),
    "history": ("Open Session History", ("Ctrl+Shift+Y",)),
    "new": ("New schematic", ("Ctrl+N",)),
    "open": ("Open schematic", ("Ctrl+O",)),
    "save": ("Save schematic", ("Ctrl+S",)),
    "save_as": ("Save schematic as", ("Ctrl+Shift+S",)),
    "undo": ("Undo", ("Ctrl+Z",)),
    "redo": ("Redo", ("Ctrl+Y",)),
}
PLOT_KEYS = {
    "fit": ("Fit axes", ("F", "Shift+F")),
    "cursor": ("Toggle cursor", ("C",)),
    "grid": ("Toggle grid", ("G",)),
    "trace": ("Add trace", ("T",)),
    "pin": ("Pin the cursor point", ("Space",)),
    "cursor_a": ("Set or clear A", ("Ctrl+Space",)),
    "cursor_b": ("Arm or clear B", ("Ctrl+Shift+Space",)),
    "setup": ("Cursor setup", ("Shift+C",)),
    "limits": ("Axis limits", ("L",)),
    "pins": ("Manage pinned points", ("P",)),
    "intersections": ("Find intersections", ("I",)),
    "clear_cursor": ("Clear cursor readings", ("Esc",)),
    "zoom_in": ("Zoom in", ("+", "=")),
    "zoom_out": ("Zoom out", ("-",)),
    "add_subplot": ("Add subplot", ("Ctrl+Shift+N",)),
    "focus_subplot": ("Toggle focused subplot", ("Shift+F11",)),
    "next_subplot": ("Select next subplot", ("Alt+Down",)),
    "previous_subplot": ("Select previous subplot", ("Alt+Up",)),
    "add_page": ("Add plot page", ("Ctrl+N",)),
    "close_page": ("Close plot page", ("Ctrl+W",)),
    "next_page": ("Select next plot page", ("Ctrl+Tab",)),
    "previous_page": ("Select previous plot page", ("Ctrl+Shift+Tab",)),
    "expression": ("Focus expression input", ("Ctrl+E",)),
    "export": ("Export active plot", ("Ctrl+Shift+E",)),
    "return": ("Return to schematic", ("F6", "Shift+F6")),
}


def apply_shortcuts(action, spec):
    action.setShortcuts([QKeySequence(key) for key in spec[1]])
    action.setAutoRepeat(False)


def install_plot_shortcuts(window, tabs, run_command):
    from .preferences import preferences
    from .settings_pages import shortcut_keys

    shortcuts = []
    settings = preferences()
    for name, (_, keys) in PLOT_KEYS.items():
        for key in shortcut_keys("Simulation", name, keys, settings):
            if not key:
                continue
            shortcut = QShortcut(QKeySequence(key), window)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(lambda command=name: run_command(command))
            shortcuts.append((shortcut, name))

    def update(focused):
        in_window = focused is not None and QWidget.window(focused) is window
        widget = focused if in_window else None
        editing = item_view = button = False
        while widget is not None and widget is not window:
            editing |= isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox))
            item_view |= isinstance(widget, QAbstractItemView)
            button |= isinstance(widget, QAbstractButton)
            widget = widget.parentWidget()
        page = tabs.currentWidget()
        for shortcut, name in shortcuts:
            global_control = name in ("return", "next_page", "previous_page")
            page_control = name in ("add_page", "close_page")
            available = global_control or (not editing and (page_control or hasattr(page, "subplots")))
            if item_view and name not in ("return", "next_page", "previous_page", "add_page", "close_page",
                                          "next_subplot", "previous_subplot", "expression", "export"):
                available = False
            if button and name == "pin":
                available = False
            shortcut.setEnabled(in_window and available)

    app = QApplication.instance()
    def focus_changed(_, focused):
        update(focused)

    app.focusChanged.connect(focus_changed)
    tabs.currentChanged.connect(lambda _: update(app.focusWidget()))
    window.destroyed.connect(lambda: app.focusChanged.disconnect(focus_changed))
    update(app.focusWidget())


def show_shortcut_reference(parent, simulation=False):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Keyboard shortcuts")
    dialog.resize(590, 550)
    layout = QVBoxLayout(dialog)
    tabs = QTabWidget()
    for title, mapping, extra in (
        ("Schematic", SCHEMATIC_KEYS, (("Arrow keys", "Move selection"),)),
        ("Simulation", PLOT_KEYS, (("Left / Right", "Step the live cursor, A, or B"),)),
    ):
        rows = [(" / ".join(keys), label) for label, keys in mapping.values()]
        rows.extend((*extra, ("F1", "Open keyboard shortcut reference")))
        view = QTextBrowser()
        view.setHtml("<table cellspacing='0' cellpadding='6' width='100%'>" +
                     "".join(f"<tr><td><b>{key}</b></td><td>{label}</td></tr>" for key, label in rows) +
                     "</table>")
        tabs.addTab(view, title)
    tabs.setCurrentIndex(int(simulation))
    layout.addWidget(tabs)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
