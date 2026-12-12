"""Plugin manager UI for locally supplied, trusted desktop extensions."""

from zipfile import BadZipFile

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QFileDialog, QListWidget, QMessageBox, QPushButton, QStyle

from .plugin_engine import PluginEngine


class PluginPanel:
    def __init__(self, editor, form):
        self.editor = editor
        self.engine = PluginEngine()
        self.items = QListWidget()
        self.items.setAccessibleName("Installed desktop plugins")
        self.items.setMinimumHeight(100)
        form.addRow(self.items)
        install = QPushButton("Install plugin ZIP…")
        install.clicked.connect(self.install)
        form.addRow(install)
        self.toggle = QPushButton("Enable or disable selected plugin")
        self.toggle.clicked.connect(self.toggle_selected)
        self.remove = QPushButton("Remove selected plugin…")
        self.remove.clicked.connect(self.remove_selected)
        self.items.currentItemChanged.connect(self.selection_changed)
        form.addRow(self.toggle)
        form.addRow(self.remove)
        self.refresh()

    def refresh(self):
        self.items.clear()
        for plugin in self.engine.installed():
            status = "Enabled" if self.engine.enabled(plugin) else "Disabled"
            self.items.addItem(f"{plugin.name} {plugin.version} · {status}")
            self.items.item(self.items.count()-1).setData(Qt.ItemDataRole.UserRole, plugin)
        self.selection_changed(None, None)

    def selection_changed(self, current, _previous):
        self.toggle.setEnabled(current is not None)
        self.remove.setEnabled(current is not None)
        if current is not None:
            plugin = current.data(Qt.ItemDataRole.UserRole)
            self.toggle.setText("Disable plugin" if self.engine.enabled(plugin) else "Enable plugin")

    def changed(self):
        self.refresh()
        workspace = getattr(self.editor, "workspace", None)
        editors = workspace.documents() if workspace is not None else [self.editor]
        for editor in editors:
            if getattr(editor, "workspace_ribbon", None) is not None:
                refresh_ribbon(editor, self.engine)

    def remove_selected(self):
        item = self.items.currentItem()
        if item is None:
            return
        plugin = item.data(Qt.ItemDataRole.UserRole)
        answer = QMessageBox.question(self.editor, "Remove plugin", f"Remove {plugin.name} from CircuitBench?",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.engine.remove(plugin)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self.editor, "Could not remove plugin", str(error))
            return
        self.changed()

    def install(self):
        path, _ = QFileDialog.getOpenFileName(self.editor, "Install desktop plugin", filter="Plugin ZIP (*.zip)")
        if not path:
            return
        answer = QMessageBox.question(self.editor, "Trust this plugin?",
                                      "Plugins run Python code with CircuitBench's permissions. "
                                      "Install this ZIP only if you trust its publisher.",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.engine.install(path)
        except (OSError, ValueError, BadZipFile, RuntimeError) as error:
            QMessageBox.warning(self.editor, "Plugin installation failed", str(error))
            return
        self.changed()

    def toggle_selected(self):
        item = self.items.currentItem()
        if item is not None:
            plugin = item.data(Qt.ItemDataRole.UserRole)
            try:
                self.engine.set_enabled(plugin, not self.engine.enabled(plugin))
            except OSError as error:
                QMessageBox.warning(self.editor, "Could not change plugin state", str(error))
            self.changed()


def populate_plugins(editor, menu):
    menu.clear()
    menu.addAction("Manage plugins…", lambda: editor.show_settings("Plugins"))
    engine = PluginEngine()
    for plugin in engine.installed():
        if not engine.enabled(plugin):
            continue
        group = menu.addMenu(plugin.name)
        for title, handler in plugin.commands:
            group.addAction(title, lambda checked=False, p=plugin, h=handler: launch(editor, engine, p, h))


def refresh_ribbon(editor, engine=None):
    engine = engine or PluginEngine()
    groups = []
    icon = editor.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
    for plugin in engine.installed():
        if not plugin.ribbon or not engine.enabled(plugin):
            continue
        commands = dict(plugin.commands)
        actions = []
        for title in plugin.ribbon:
            action = QAction(icon, title, editor)
            action.setToolTip(f"{plugin.name} · {title}")
            action.triggered.connect(
                lambda checked=False, p=plugin, h=commands[title]: launch(editor, engine, p, h))
            actions.append(action)
        groups.append((plugin.name, actions))
    editor.workspace_ribbon.set_plugin_groups(groups)


def launch(editor, engine, plugin, handler):
    try:
        engine.run(plugin, handler, editor)
    except Exception as error:
        QMessageBox.warning(editor, plugin.name, str(error))
