"""Collapsible navigation for the CircuitBench desktop workspace."""
from PyQt6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QSize, Qt, pyqtProperty
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QButtonGroup, QFrame, QPushButton, QVBoxLayout, QWidget

from .desktop_theme import action_icon


class WorkspaceSidebar(QWidget):
    RAIL = 58
    PANEL = 174
    NARROW_WINDOW = 1250

    def __init__(self, editor, settings, routes):
        super().__init__(editor)
        self.setObjectName("workspaceSidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.editor = editor
        self.settings = settings
        self.expanded = settings.value("sidebar_expanded", True, type=bool)
        self.reduced_motion = settings.value("sidebar_reduced_motion", False, type=bool)
        self._narrow = editor.width() < self.NARROW_WINDOW
        self.panel = QFrame(self)
        self.panel.setObjectName("workspaceSidebarPanel")
        self.panel.setFixedWidth(self.PANEL - 1)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(5)

        self.toggle = self.button("Collapse sidebar", "Collapse sidebar", "Sidebar collapse")
        self.toggle.clicked.connect(self.toggle_expanded)
        layout.addWidget(self.toggle)
        line = self.divider = QFrame()
        line.setObjectName("workspaceSidebarLine")
        line.setFixedHeight(1)
        layout.addWidget(line)

        self.group = QButtonGroup(self, exclusive=True)
        self.routes = {}
        for title, icon, description, callback in routes:
            button = self.button(title, description, icon)
            button.setCheckable(True)
            button.clicked.connect(callback)
            self.group.addButton(button)
            self.routes[title] = button
            layout.addWidget(button)
        self.select("Draw")
        layout.addStretch()
        self.animation = QPropertyAnimation(self, b"railWidth", self)
        self.animation.setDuration(210)
        self.sync_width(animate=False)
        editor.installEventFilter(self)

    def button(self, label, description, icon):
        button = QPushButton(label, self.panel)
        button.setObjectName("workspaceNavButton")
        button.setProperty("navGlyph", icon)
        button.setAccessibleName(label)
        button.installEventFilter(self)
        button.setAccessibleDescription(description)
        button.setToolTip(description)
        button.setIconSize(QSize(20, 20))
        button.setFixedHeight(38)
        return button

    def eventFilter(self, watched, event):
        if watched is self.editor and event.type() == QEvent.Type.Resize:
            narrow = event.size().width() < self.NARROW_WINDOW
            if narrow != self._narrow:
                self._narrow = narrow
                self.sync_width(animate=False)
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            buttons = [button for button in (self.toggle, *self.routes.values()) if button.isEnabled()]
            if watched in buttons:
                offset = -1 if event.key() == Qt.Key.Key_Up else 1
                buttons[(buttons.index(watched) + offset) % len(buttons)].setFocus()
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        self.panel.resize(self.PANEL - 1, event.size().height())
        super().resizeEvent(event)

    @pyqtProperty(int)
    def railWidth(self):
        return self.width()

    @railWidth.setter
    def railWidth(self, width):
        self.setFixedWidth(width)
        row_width = width - 17
        self.divider.setFixedWidth(row_width)
        for button in (self.toggle, *self.routes.values()):
            button.setFixedWidth(row_width)
            label = button.accessibleName() if width >= self.PANEL - 8 else ""
            if button.text() != label:
                button.setText(label)

    def select(self, title):
        self.routes[title].setChecked(True)

    def toggle_expanded(self):
        if not self._narrow:
            self.set_expanded(not self.expanded)

    def set_expanded(self, expanded):
        self.expanded = expanded
        self.settings.setValue("sidebar_expanded", expanded)
        self.sync_width()

    def set_reduced_motion(self, enabled):
        self.reduced_motion = enabled
        self.settings.setValue("sidebar_reduced_motion", enabled)
        self.sync_width(animate=False)

    def sync_width(self, animate=True):
        expanded = self.expanded and not self._narrow
        title = "Collapse sidebar" if expanded else "Expand sidebar"
        self.toggle.setAccessibleName(title)
        self.toggle.setToolTip("The sidebar is compact while the window is narrow." if self._narrow else title)
        self.toggle.setEnabled(not self._narrow)
        self.toggle.setProperty("navGlyph", "Sidebar collapse" if expanded else "Sidebar expand")
        self.refresh_icons(self.ink if hasattr(self, "ink") else QColor("#333333"))
        width = self.PANEL if expanded else self.RAIL
        self.animation.stop()
        if animate and not self.reduced_motion and width != self.width():
            self.animation.setEasingCurve(QEasingCurve.Type.OutCubic if expanded else QEasingCurve.Type.InOutCubic)
            self.animation.setStartValue(self.width())
            self.animation.setEndValue(width)
            self.animation.start()
        else:
            self.railWidth = width

    def refresh_icons(self, ink):
        self.ink = ink
        for button in (self.toggle, *self.routes.values()):
            button.setIcon(action_icon(button.property("navGlyph"), ink))
