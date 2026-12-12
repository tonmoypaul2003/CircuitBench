"""Application-wide preferences for the CircuitBench desktop."""

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .notifications import POSITIONS


class SettingsDialog(QDialog):
    def __init__(self, editor, check_updates, *, category=None):
        super().__init__(editor)
        self.setWindowTitle("CircuitBench Settings")
        self.resize(820, 570)
        self.preference_rows = {}
        self.forms = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        heading = QLabel("Settings", objectName="inspectorTitle")
        layout.addWidget(heading)
        self.search = QLineEdit(placeholderText="Search settings…")
        self.search.setAccessibleName("Search settings")
        layout.addWidget(self.search)
        self.search.textChanged.connect(self.filter_settings)
        body = QHBoxLayout()
        body.setSpacing(20)
        layout.addLayout(body, 1)
        self.categories = QListWidget(objectName="settingsNavigation")
        self.categories.setAccessibleName("Settings categories")
        self.categories.setFixedWidth(155)
        body.addWidget(self.categories)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        self.categories.currentRowChanged.connect(self.pages.setCurrentIndex)

        appearance = self.add_page("Appearance", "Choose how the desktop looks.")
        self.theme = QComboBox()
        self.theme.addItems(["System", "Light", "Dark"])
        self.theme.setCurrentText(editor.theme_preference)
        self.theme.currentTextChanged.connect(editor.set_theme)
        appearance.addRow("&Theme", self.theme)
        self.accent = QPushButton()
        self.refresh_accent(editor)
        self.accent.clicked.connect(lambda: self.change_accent(editor, editor.choose_accent_color))
        reset = QPushButton("Use default")
        reset.clicked.connect(lambda: self.change_accent(editor, editor.reset_accent_color))
        actions = QHBoxLayout()
        actions.addWidget(self.accent)
        actions.addWidget(reset)
        appearance.addRow("Accent color", actions)

        workspace = self.add_page("Workspace", "Set up your drawing tools and dock panels.")
        self.add_toggle(workspace, editor.dots_action)
        if editor.workbench_tools:
            self.add_toggle(workspace, editor.ribbon_action)
            self.add_toggle(workspace, editor.workbench_tools.minimap_action)
            preset = QComboBox()
            preset.addItems(["Draw", "Debug", "Waveform Review"])
            apply = QPushButton("Apply layout")
            apply.clicked.connect(lambda: self.apply_preset(editor, preset.currentText()))
            actions = QHBoxLayout()
            actions.addWidget(preset, 1)
            actions.addWidget(apply)
            workspace.addRow("Layout preset", actions)
            self.add_button(workspace, "Save current layout", editor.workbench_tools.save_layout)
            self.add_button(workspace, "Restore saved layout", editor.workbench_tools.restore_layout)

        simulation = plugins = None
        if editor.workbench_tools:
            simulation = self.add_page("CB-Engine", "Manage the simulators used by the desktop. Per-circuit analysis options are saved with the schematic.")
            from circuitbench.hdl import configure_tool_paths

            paths = {}

            def change_tool(key, path):
                editor.theme_settings.setValue(key, path)
                paths[key].setText(path or "Automatic detection")
                configure_tool_paths(*(editor.theme_settings.value(name, "", type=str)
                                       for name in ("iverilog_path", "vvp_path")))

            def browse(key):
                path, _ = QFileDialog.getOpenFileName(self, "Choose simulator executable")
                if path:
                    change_tool(key, path)

            for key, label in (("iverilog_path", "Icarus compiler"), ("vvp_path", "Icarus runtime")):
                field = QLineEdit(editor.theme_settings.value(key, "", type=str) or "Automatic detection",
                                  readOnly=True)
                paths[key] = field
                actions = QHBoxLayout()
                actions.addWidget(field, 1)
                for caption, callback in (("Browse…", lambda k=key: browse(k)),
                                          ("Auto", lambda k=key: change_tool(k, ""))):
                    button = QPushButton(caption)
                    button.clicked.connect(callback)
                    actions.addWidget(button)
                simulation.addRow(label, actions)
            self.solver = QLineEdit(readOnly=True)
            self.refresh_solver(editor)
            simulation.addRow("ngspice executable", self.solver)
            self.add_button(simulation, "Browse…", lambda: self.change_solver(editor, editor.choose_solver))
            self.add_button(simulation, "Use automatic detection",
                            lambda: self.change_solver(editor, editor.reset_solver))
            from .analysis_setup import setup

            self.add_button(simulation, "Analysis setup for this schematic…", lambda: setup(editor))
            readings = self.add_page("Schematic readings", "Control simulation overlays on the active sheet.")
            self.add_toggle(readings, editor.bias_action)
            self.add_toggle(readings, editor.flow_action)
            self.add_toggle(readings, editor.live_action)

        if editor.workbench_tools:
            from .plugin_panel import PluginPanel

            plugins = self.add_page("Plugins", "Install and manage desktop extensions.")
            self.plugin_panel = PluginPanel(editor, plugins)

        notifications = self.add_page("Notifications", "Choose where messages appear and how long they stay visible.")
        self.placement = QComboBox()
        for key, label in POSITIONS.items():
            self.placement.addItem(label, key)
        self.placement.setCurrentIndex(self.placement.findData(editor.notification_placement))
        self.placement.currentIndexChanged.connect(
            lambda: editor.set_notification_placement(self.placement.currentData()))
        notifications.addRow("&Screen corner", self.placement)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(0.5, 60.0)
        self.delay.setDecimals(1)
        self.delay.setSingleStep(0.5)
        self.delay.setSuffix(" s")
        self.delay.setKeyboardTracking(False)
        self.delay.setValue(editor.notification_delay_ms / 1000)
        self.delay.valueChanged.connect(editor.set_notification_delay)
        notifications.addRow("&Fade-out delay", self.delay)
        self.add_button(notifications, "Notification history…", editor.show_notification_history)

        about = self.add_page("Updates & Help", "Check for updates and find keyboard shortcuts.")
        self.add_button(about, "Check for updates…", check_updates)
        self.add_button(about, "Keyboard shortcuts…", editor.shortcut_reference)
        self.add_button(about, "About CircuitBench…", editor.show_about)
        if editor.workbench_tools:
            from .settings_pages import settings_pages

            settings_pages(self, editor, plugins)
        self.sort_pages()
        selected = category or "Appearance"
        row = next((i for i in range(self.categories.count()) if self.categories.item(i).text() == selected), 0)
        self.categories.setCurrentRow(row)
        self.categories.setFocus()

        footer = QHBoxLayout()
        hint = QLabel("Changes apply immediately.", objectName="inspectorHint")
        footer.addWidget(hint, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)

    def sort_pages(self):
        entries = [(self.categories.item(i).text(), self.pages.widget(i), self.forms[i])
                   for i in range(self.categories.count())]
        self.categories.clear()
        self.forms.clear()
        for title, page, form in sorted(entries, key=lambda entry: entry[0].casefold()):
            self.pages.removeWidget(page)
            self.pages.addWidget(page)
            self.categories.addItem(title)
            self.forms.append(form)

    def add_page(self, title, description):
        self.categories.addItem(title)
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(QLabel(title, objectName="inspectorTitle"))
        subtitle = QLabel(description, objectName="inspectorHint", wordWrap=True)
        layout.addWidget(subtitle)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.addLayout(form)
        layout.addStretch(1)
        self.forms.append(form)
        return form

    def preference(self, form, label, widget, reset, key, default):
        row = QHBoxLayout()
        widget.setAccessibleName(label)
        default_text = default if default != "" else "automatic"
        settings = self.parent().theme_settings

        def explain():
            path = f"preferences/{key}"
            value = settings.value(path, default, type=type(default))
            source = "Application default" if value == default else "User preference"
            widget.setToolTip(f"{source} · Default: {default_text}")

        explain()
        signal = next((getattr(widget, name) for name in ("valueChanged", "toggled", "currentTextChanged", "editingFinished")
                       if hasattr(widget, name)), None)
        if signal is not None:
            signal.connect(lambda *_: explain())
        row.addWidget(widget, 1)
        reset_button = QPushButton("Reset")
        reset_button.setAccessibleName(f"Reset {label}")
        reset_button.clicked.connect(reset)
        row.addWidget(reset_button)
        form.addRow(label, row)
        self.preference_rows.setdefault(form, []).append(reset)
        if len(self.preference_rows[form]) == 1:
            self.add_button(form, "Reset preferences on this page", lambda: self.reset_page(form))

    def reset_page(self, form):
        for reset in self.preference_rows.get(form, ()):
            reset()

    def filter_settings(self, text):
        query = text.strip().casefold()
        first = None
        for i, form in enumerate(self.forms):
            item = self.categories.item(i)
            title = item.text().casefold()
            labels = (form.itemAt(j).widget() for j in range(form.count()))
            matched = not query or query in title or any(
                query in widget.text().replace("&", "").casefold() for widget in labels
                if isinstance(widget, (QLabel, QPushButton, QCheckBox)))
            item.setHidden(not matched)
            if matched and first is None:
                first = i
        if first is not None and (self.categories.currentItem() is None or self.categories.currentItem().isHidden()):
            self.categories.setCurrentRow(first)

    @staticmethod
    def add_button(form, title, callback):
        button = QPushButton(title)
        button.clicked.connect(callback)
        form.addRow(button)

    @staticmethod
    def add_toggle(form, action):
        toggle = QCheckBox(action.text(), checked=action.isChecked())
        toggle.toggled.connect(action.setChecked)
        action.toggled.connect(toggle.setChecked)
        form.addRow(toggle)

    def refresh_accent(self, editor):
        value = editor.theme_settings.value("accent_color", "", type=str)
        self.accent.setText(f"Choose accent ({value})…" if value else "Choose accent…")

    def change_accent(self, editor, callback):
        callback()
        self.refresh_accent(editor)

    def refresh_solver(self, editor):
        self.solver.setText(editor.solver or "No executable found")
        self.solver.setCursorPosition(0)
        self.solver.setToolTip(self.solver.text())

    def change_solver(self, editor, callback):
        callback()
        self.refresh_solver(editor)

    def apply_preset(self, editor, name):
        if name == "Waveform Review":
            self.accept()
        editor.workbench_tools.preset(name)
