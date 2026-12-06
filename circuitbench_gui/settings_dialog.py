"""Application-wide preferences for the CircuitBench desktop."""

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .notifications import POSITIONS


class SettingsDialog(QDialog):
    def __init__(self, editor, check_updates):
        super().__init__(editor)
        self.setWindowTitle("CircuitBench Settings")
        self.resize(690, 450)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        heading = QLabel("Settings", objectName="inspectorTitle")
        layout.addWidget(heading)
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
            self.add_toggle(workspace, editor.workbench_tools.command_action)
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

        if editor.workbench_tools:
            simulation = self.add_page("Simulation", "Manage the simulator and schematic overlays.")
            self.solver = QLineEdit(readOnly=True)
            self.refresh_solver(editor)
            simulation.addRow("ngspice executable", self.solver)
            self.add_button(simulation, "Browse…", lambda: self.change_solver(editor, editor.choose_solver))
            self.add_button(simulation, "Use automatic detection",
                            lambda: self.change_solver(editor, editor.reset_solver))
            self.add_toggle(simulation, editor.bias_action)
            self.add_toggle(simulation, editor.flow_action)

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
        self.categories.setCurrentRow(0)
        self.categories.setFocus()

        footer = QHBoxLayout()
        hint = QLabel("Changes apply immediately.", objectName="inspectorHint")
        footer.addWidget(hint, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)

    def add_page(self, title, description):
        self.categories.addItem(title)
        page = QWidget()
        self.pages.addWidget(page)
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
        return form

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
