"""Small Qt tools that share the schematic editor's existing actions."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (
    QDialog, QLineEdit, QListWidget, QVBoxLayout, QWidget,
)

from circuitbench.model import number, schematic_bounds
from circuitbench.commands import arrange_parts


def command_palette(editor, commands, run_python):
    dialog = QDialog(editor)
    dialog.setWindowTitle("Command palette")
    dialog.resize(550, 340)
    layout = QVBoxLayout(dialog)
    search = QLineEdit(placeholderText="Search actions or API calls · > Python line")
    search.setAccessibleName("Search commands")
    results = QListWidget()
    layout.addWidget(search)
    layout.addWidget(results)
    entries = list(commands)

    def filter_entries(query):
        words = query.casefold().split()
        results.clear()
        if query.lstrip().startswith(">"):
            line = query.lstrip()[1:].strip()
            if line:
                results.addItem(f"Run Python   ·   {line}")
                results.item(0).setData(Qt.ItemDataRole.UserRole, line)
                results.setCurrentRow(0)
            return
        matches = []
        for index, (label, detail, _) in enumerate(entries):
            name = label.casefold()
            if all(word in f"{name} {detail.casefold()}" for word in words):
                rank = (name != query.casefold(), not name.startswith(query.casefold()),
                        not all(word in name for word in words))
                matches.append((rank, index))
        for _, index in sorted(matches):
            label, detail, _ = entries[index]
            results.addItem(f"{label}   ·   {detail}")
            results.item(results.count() - 1).setData(Qt.ItemDataRole.UserRole, index)
        results.setCurrentRow(0)

    search.textChanged.connect(filter_entries)
    search.returnPressed.connect(lambda: dialog.accept() if results.currentItem() else None)
    results.itemActivated.connect(dialog.accept)
    def move_selection(delta):
        row = max(0, min(results.count() - 1, results.currentRow() + delta))
        if results.count():
            results.setCurrentRow(row)
    for key, delta in (("Up", -1), ("Down", 1)):
        shortcut = QShortcut(QKeySequence(key), search)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(lambda delta=delta: move_selection(delta))
    filter_entries("")
    search.setFocus()
    accepted = dialog.exec()
    selected = results.currentItem()
    choice = selected.data(Qt.ItemDataRole.UserRole) if accepted and selected else None
    dialog.deleteLater()
    if isinstance(choice, str):
        run_python(choice)
    elif choice is not None:
        entries[choice][2]()


class PrecisionValue(QLineEdit):
    """Step numeric passive drafts by 1% without applying the edit."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor

    def keyPressEvent(self, event):
        part = self.editor.selected
        if part and part.kind in "RCL" and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            try:
                value = number(self.text())
            except ValueError:
                pass
            else:
                direction = 1 if event.key() == Qt.Key.Key_Up else -1
                step = .1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else .01
                self.setText(f"{value * (1 + direction * step):.12g}")
                event.accept()
                return
        super().keyPressEvent(event)


class CanvasMinimap(QWidget):
    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setAccessibleName("Schematic minimap")
        self.setToolTip("Drag to navigate the schematic")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFixedSize(174, 110)
        self.mapping = None
        self.viewport = QRectF()
        self.grab_offset = QPointF()

    def paintEvent(self, event):
        canvas = self.canvas
        painter = QPainter(self)
        painter.fillRect(self.rect(), canvas.ink("#edf2f0"))
        painter.setPen(canvas.ink("#86a49b"))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        bounds = schematic_bounds(canvas.editor.project)
        if not bounds:
            self.mapping = None
            return
        x0, y0, x1, y1 = bounds
        area = self.rect().adjusted(8, 8, -8, -8)
        scale = min(area.width() / max(1, x1-x0+4), area.height() / max(1, y1-y0+4))
        center = QPointF(area.center())
        world_center = QPointF((x0+x1)/2, (y0+y1)/2)
        self.mapping = center, world_center, scale

        def project(x, y):
            return center + (QPointF(x, y)-world_center) * scale

        painter.setPen(QPen(canvas.ink("#0f766e"), 1.3))
        for first, last in canvas.editor.project.wires:
            painter.drawLine(project(*first), project(*last))
        for part in canvas.editor.project.parts:
            painter.drawEllipse(project(part.x, part.y), 2, 2)
        origin = canvas.origin()
        first = project(-origin.x()/canvas.cell, -origin.y()/canvas.cell)
        last = project((canvas.width()-origin.x())/canvas.cell, (canvas.height()-origin.y())/canvas.cell)
        painter.setClipRect(area)
        painter.setPen(QPen(canvas.ink("#1d56b3"), 1.6))
        self.viewport = QRectF(first, last)
        painter.drawRect(self.viewport.intersected(QRectF(area).adjusted(1, 1, -1, -1)))

    def navigate(self, point):
        if self.mapping:
            center, world_center, scale = self.mapping
            self.canvas.offset = -(world_center + (point-center)/scale) * self.canvas.cell
            self.canvas.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            self.grab_offset = point - self.viewport.center() if self.viewport.contains(point) else QPointF()
            self.navigate(point - self.grab_offset)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.navigate(event.position() - self.grab_offset)


class WorkbenchTools:
    def __init__(self, editor, view):
        self.editor = editor
        self.minimap = CanvasMinimap(editor.canvas)
        self.minimap.hide()
        self.map_key = None
        self.minimap_action = view.addAction("Show schematic minimap")
        self.minimap_action.setCheckable(True)
        self.minimap_action.setChecked(editor.theme_settings.value("schematic_minimap", True, type=bool))
        self.minimap_action.toggled.connect(self.set_minimap)
        self.command_tab = QWidget()
        self.command_layout = QVBoxLayout(self.command_tab)
        self.command_layout.setContentsMargins(0, 0, 0, 0)
        self.command_bar = None
        editor.tabs.setTabText(editor.tabs.indexOf(editor.diagnostics), "Diagnostics / Commands")
        editor.diagnostics.addTab(self.command_tab, "Commands")
        editor.diagnostics.currentChanged.connect(self.init_commands)
        editor.action(view, "Open Commands", "Ctrl+`", self.open_commands)
        canvas_commands = QShortcut(QKeySequence("Ctrl+C"), editor.canvas)
        canvas_commands.setContext(Qt.ShortcutContext.WidgetShortcut)
        canvas_commands.activated.connect(self.open_commands)
        editor.action(view, "Command palette…", "Ctrl+K", self.open_palette)
        layouts = view.addMenu("Workspace layout")
        for label in ("Draw", "Debug", "Waveform Review"):
            layouts.addAction(label, lambda checked=False, name=label: self.preset(name))
        layouts.addSeparator()
        layouts.addAction("Save my layout", self.save_layout)
        layouts.addAction("Restore my layout", self.restore_layout)
        state = editor.theme_settings.value("saved_workspace")
        if state:
            editor.restoreState(state)

    def set_minimap(self, enabled):
        self.editor.theme_settings.setValue("schematic_minimap", enabled)
        self.sync_canvas()

    def init_commands(self):
        if self.editor.diagnostics.currentWidget() is self.command_tab and self.command_bar is None:
            from .command_bar import CommandBar
            self.command_bar = CommandBar(self.editor)
            self.command_layout.addWidget(self.command_bar)

    def open_commands(self, text=None):
        self.editor.output_dock.show()
        self.editor.tabs.setCurrentWidget(self.editor.diagnostics)
        self.editor.diagnostics.setCurrentWidget(self.command_tab)
        self.editor.activateWindow()
        self.init_commands()
        self.command_bar.focus_command(text)
        return self.command_bar

    def run_script(self):
        self.open_commands().choose_script()

    def run_python(self, line):
        self.open_commands().run_python_line(line)

    def open_palette(self):
        editor = self.editor
        actions = {}

        def collect(surface, context):
            for action in surface.actions():
                label = action.text().replace("&", "").strip()
                if not label or not action.isEnabled() or not action.isVisible():
                    continue
                if action.menu():
                    collect(action.menu(), label)
                elif not action.isSeparator() and label != "Command palette…":
                    detail = action.shortcut().toString()
                    actions.setdefault((label, context), (label, f"{context} {detail}".strip(), action.trigger))

        collect(editor.menuBar(), "")
        commands = list(actions.values())
        commands.extend((name, "Analysis profile", lambda name=name: editor.change_profile(name))
                        for name in editor.project.profiles)
        commands.extend((part.ref, "Go to component", lambda index=index: self.select_part(index))
                        for index, part in enumerate(editor.project.parts))
        from .command_bar import COMMAND_EXAMPLES, command_catalog
        commands.extend((label, "Commands · Insert Python example", lambda text=text: self.open_commands(text))
                        for label, text in COMMAND_EXAMPLES)
        commands.extend((name, detail, lambda text=text: self.open_commands(text))
                        for name, detail, text in command_catalog())
        commands.append(("Run Python script…", "Python", self.run_script))
        commands.append(("Export CSV", "Waveform data", editor.export_waveform))
        command_palette(editor, commands, self.run_python)

    def select_part(self, index):
        editor = self.editor
        part = editor.project.parts[index]
        editor.set_selection({index}, set(), set())
        editor.canvas.offset = -QPointF(part.x, part.y) * editor.canvas.cell
        editor.canvas.update()
        editor.properties_dock.show()

    def arrange(self, mode):
        editor = self.editor
        indices = set(editor.selected_parts)
        if len(indices) < (3 if mode == "distribute" else 2):
            return
        try:
            draft = arrange_parts(editor.project, indices, mode)
        except (KeyError, ValueError) as error:
            editor.error(str(error))
            return
        if draft.dump() != editor.project.dump():
            editor.checkpoint()
            editor.project = draft
            editor.set_selection(indices, set(), set())
            editor.refresh()

    def sync_canvas(self):
        editor = self.editor
        canvas = editor.canvas
        project = editor.project
        origin = canvas.origin()
        minimap = self.minimap
        has_map = (self.minimap_action.isChecked() and canvas.cell >= 27
                   and bool(project.parts or project.wires))
        minimap.setVisible(has_map)
        if has_map:
            minimap.move(max(0, canvas.width()-minimap.width()-10), 10)
            key = (origin.x(), origin.y(), canvas.cell, canvas.width(), canvas.height(),
                   tuple(project.wires), tuple((part.x, part.y) for part in project.parts))
            if key != self.map_key:
                self.map_key = key
                minimap.update()

    def preset(self, name):
        editor = self.editor
        panels = {
            "Draw": (editor.library_dock, editor.properties_dock),
            "Debug": (editor.bias_dock, editor.output_dock, editor.properties_dock),
            "Waveform Review": (editor.output_dock, editor.session_tree.parentWidget()),
        }[name]
        for dock in editor.findChildren(type(editor.output_dock)):
            if dock.parent() is editor:
                dock.setVisible(dock in panels)
        if name == "Waveform Review":
            editor.show_output_tab("Results")
            editor.open_plots()

    def save_layout(self):
        self.editor.theme_settings.setValue("saved_workspace", self.editor.saveState())
        self.editor.notify("Workspace saved", "Restore it from the View menu.", level="success")

    def restore_layout(self):
        editor = self.editor
        state = editor.theme_settings.value("saved_workspace")
        if not state or not editor.restoreState(state):
            editor.notify("No workspace layout", "Save a layout from the View menu first.")
