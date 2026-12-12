"""Plugin manager UI for locally supplied, trusted desktop extensions."""

from zipfile import BadZipFile

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog, QListWidget, QMessageBox, QPushButton, QStyle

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
        self.options = QPushButton("Plugin settings…")
        self.options.clicked.connect(self.show_options)
        form.addRow(self.options)
        self.refresh()

    def refresh(self):
        self.items.clear()
        for plugin in self.engine.installed():
            status = ("Paused in safe mode" if restricted() else "Enabled") if self.engine.enabled(plugin) else "Disabled"
            self.items.addItem(f"{plugin.name} {plugin.version} · {status}")
            item = self.items.item(self.items.count()-1)
            item.setData(Qt.ItemDataRole.UserRole, plugin)
            item.setToolTip("GUI plugin API 1 · " + ", ".join(title for title, _ in plugin.commands))
        self.selection_changed(None, None)

    def selection_changed(self, current, _previous):
        self.toggle.setEnabled(current is not None)
        self.remove.setEnabled(current is not None)
        self.options.setEnabled(current is not None and bool(current.data(Qt.ItemDataRole.UserRole).settings))
        if current is not None:
            plugin = current.data(Qt.ItemDataRole.UserRole)
            self.toggle.setText("Disable plugin" if self.engine.enabled(plugin) else "Enable plugin")

    def show_options(self):
        item = self.items.currentItem()
        if item is None:
            return
        plugin = item.data(Qt.ItemDataRole.UserRole)
        dialog = QDialog(self.editor)
        dialog.setWindowTitle(f"{plugin.name} settings")
        form = QFormLayout(dialog)
        for key, caption, default in plugin.settings:
            path = f"plugins/{plugin.identifier}/{key}"
            field = QCheckBox(checked=self.editor.theme_settings.value(path, default, type=bool))
            field.toggled.connect(lambda checked, name=path: self.editor.theme_settings.setValue(name, checked))
            form.addRow(caption, field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        dialog.exec()

    def changed(self):
        self.refresh()
        workspace = getattr(self.editor, "workspace", None)
        editors = workspace.documents() if workspace is not None else [self.editor]
        for editor in editors:
            if getattr(editor, "workspace_ribbon", None) is not None:
                refresh_ribbon(editor, self.engine)

    def restore_removed(self):
        packages = self.engine.removed()
        if not packages:
            QMessageBox.information(self.editor, "Restore plugin", "No removed plugins are available.")
            return
        names = {f"{plugin.name} {plugin.version} · {path.name}": path for plugin, path in packages}
        selection, ok = QInputDialog.getItem(self.editor, "Restore plugin", "Recovery copy", list(names), 0, False)
        if ok:
            try:
                self.engine.restore(names[selection])
            except (OSError, ValueError) as error:
                QMessageBox.warning(self.editor, "Could not restore plugin", str(error))
                return
            self.changed()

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
        if restricted() or not engine.enabled(plugin):
            continue
        group = menu.addMenu(plugin.name)
        for title, handler in plugin.commands:
            action = group.addAction(title, lambda checked=False, p=plugin, h=handler: launch(editor, engine, p, h))
            from .settings_pages import plugin_shortcut_id, shortcut_keys

            keys = shortcut_keys("Schematic", plugin_shortcut_id(plugin, title), (), editor.theme_settings)
            action.setShortcuts([QKeySequence(key) for key in keys if key])


def refresh_ribbon(editor, engine=None):
    engine = engine or PluginEngine()
    groups = []
    icon = editor.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
    for plugin in engine.installed():
        if restricted() or not plugin.ribbon or not engine.enabled(plugin):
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


def restricted():
    app = QApplication.instance()
    return bool(app and app.property("circuitbenchPluginSafeMode"))


def launch(editor, engine, plugin, handler):
    if restricted():
        return
    try:
        engine.run(plugin, handler, editor)
    except Exception as error:
        QMessageBox.warning(editor, plugin.name, str(error))
