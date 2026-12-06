"""Small Qt tools that share the schematic editor's existing actions."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLineEdit, QListWidget, QToolButton, QVBoxLayout, QWidget,
)

from circuitbench.model import number, schematic_bounds
from circuitbench.commands import arrange_parts


def command_palette(editor, commands):
    dialog = QDialog(editor)
    dialog.setWindowTitle("Command palette")
    dialog.resize(470, 300)
    layout = QVBoxLayout(dialog)
    search = QLineEdit(placeholderText="Search commands, profiles, or part references")
    search.setAccessibleName("Search commands")
    results = QListWidget()
    layout.addWidget(search)
    layout.addWidget(results)
    entries = list(commands)

    def filter_entries(query):
        words = query.casefold().split()
        results.clear()
        for index, (label, detail, _) in enumerate(entries):
            value = f"{label} {detail}".casefold()
            if all(word in value for word in words):
                results.addItem(f"{label}   ·   {detail}")
                results.item(results.count() - 1).setData(Qt.ItemDataRole.UserRole, index)
        results.setCurrentRow(0)

    search.textChanged.connect(filter_entries)
    search.returnPressed.connect(lambda: dialog.accept() if results.currentItem() else None)
    results.itemActivated.connect(dialog.accept)
    down = QShortcut(QKeySequence("Down"), search)
    down.setContext(Qt.ShortcutContext.WidgetShortcut)
    down.activated.connect(results.setFocus)
    filter_entries("")
    search.setFocus()
    accepted = dialog.exec()
    selected = results.currentItem()
    callback = entries[selected.data(Qt.ItemDataRole.UserRole)][2] if accepted and selected else None
    dialog.deleteLater()
    if callback is not None:
        callback()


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


class CanvasTools(QFrame):
    def __init__(self, canvas, callbacks):
        super().__init__(canvas)
        self.setObjectName("selectionToolbar")
        self.buttons = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 3, 5, 3)
        row.setSpacing(3)
        for name, callback in callbacks.items():
            button = QToolButton()
            button.setText(name)
            button.clicked.connect(callback)
            row.addWidget(button)
            self.buttons[name] = button
        self.hide()


class WorkbenchTools:
    def __init__(self, editor, view):
        self.editor = editor
        self.minimap = CanvasMinimap(editor.canvas)
        self.minimap.hide()
        self.map_key = None
        self.context = CanvasTools(editor.canvas, {
            "Rotate": editor.rotate, "Edit value": editor.edit_selection,
            "Add marker": lambda: editor.set_mode("Mark I"),
            "Align": lambda: self.arrange("align"),
            "Distribute": lambda: self.arrange("distribute"),
        })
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
        commands.append(("Export CSV", "Waveform data", editor.export_waveform))
        command_palette(editor, commands)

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
        has_map = canvas.cell >= 27 and bool(project.parts or project.wires)
        minimap.setVisible(has_map)
        if has_map:
            minimap.move(max(0, canvas.width()-minimap.width()-10), 10)
            key = (origin.x(), origin.y(), canvas.cell, canvas.width(), canvas.height(),
                   tuple(project.wires), tuple((part.x, part.y) for part in project.parts))
            if key != self.map_key:
                self.map_key = key
                minimap.update()

        selected = [project.parts[i] for i in sorted(editor.selected_parts) if i < len(project.parts)]
        bar = self.context
        if (not selected or canvas.drag or editor.mode != "Select"
                or editor.selected_wires or editor.selected_junctions):
            bar.hide()
            return
        single = len(selected) == 1
        part = selected[0]
        for name, enabled in (("Rotate", single and part.kind != "G"), ("Edit value", single),
                              ("Add marker", single and part.kind not in "GNYZ"),
                              ("Align", not single), ("Distribute", len(selected) >= 3)):
            bar.buttons[name].setVisible(enabled)
        bar.adjustSize()
        bar.move(max(0, min(canvas.width()-bar.width(), round(origin.x()+part.x*canvas.cell-bar.width()/2))),
                 max(0, min(canvas.height()-bar.height(), round(origin.y()+part.y*canvas.cell-3*canvas.cell))))
        bar.show()
        bar.raise_()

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
