"""Plugin manager UI for locally supplied, trusted desktop extensions."""

from zipfile import BadZipFile

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QListWidget, QMessageBox, QPushButton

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
        self.items.currentItemChanged.connect(lambda current, _: self.toggle.setEnabled(current is not None))
        form.addRow(self.toggle)
        self.refresh()

    def refresh(self):
        self.items.clear()
        for plugin in self.engine.installed():
            status = "Enabled" if self.engine.enabled(plugin) else "Disabled"
            self.items.addItem(f"{plugin.name} {plugin.version} · {status}")
            self.items.item(self.items.count()-1).setData(Qt.ItemDataRole.UserRole, plugin)
        self.toggle.setEnabled(False)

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
        self.refresh()

    def toggle_selected(self):
        item = self.items.currentItem()
        if item is not None:
            plugin = item.data(Qt.ItemDataRole.UserRole)
            try:
                self.engine.set_enabled(plugin, not self.engine.enabled(plugin))
            except OSError as error:
                QMessageBox.warning(self.editor, "Could not change plugin state", str(error))
            self.refresh()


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


def launch(editor, engine, plugin, handler):
    try:
        engine.run(plugin, handler, editor)
    except Exception as error:
        QMessageBox.warning(editor, plugin.name, str(error))
