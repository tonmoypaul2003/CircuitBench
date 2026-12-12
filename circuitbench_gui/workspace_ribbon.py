"""Compact command ribbon for the desktop schematic workspace."""
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSizePolicy, QScrollArea, QStackedWidget,
                             QTabBar, QToolBar, QToolButton, QVBoxLayout, QWidget)


class WorkspaceRibbon(QToolBar):
    def __init__(self, editor, actions, panels):
        super().__init__("Workspace ribbon", editor)
        self.setObjectName("workspaceRibbon")
        self.setMovable(False)
        self.setFloatable(False)
        self.toggleViewAction().setVisible(False)
        content = QWidget()
        content.setObjectName("workspaceBody")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(3)
        header = QHBoxLayout()
        header.setSpacing(4)
        for name in ("New", "Open…", "Save", "Analysis setup…", "Netlist", "Run"):
            header.addWidget(self.command(actions[name], compact=True))
        self.tabs = QTabBar()
        self.tabs.setObjectName("workspaceTabs")
        self.tabs.setAccessibleName("Workspace commands")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        header.addWidget(self.tabs)
        self.analysis = QLabel()
        self.analysis.setObjectName("analysisMode")
        self.analysis.setTextFormat(Qt.TextFormat.PlainText)
        self.analysis.setMaximumWidth(280)
        self.analysis.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.analysis.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.analysis, 1)
        self.expand = QToolButton()
        self.expand.setText("Collapse")
        self.expand.setAccessibleName("Collapse or expand command ribbon")
        self.expand.setCheckable(True)
        self.expand.setChecked(True)
        header.addWidget(self.expand)
        layout.addLayout(header)

        self.plugin_page = None
        self.stack = QStackedWidget()
        self.stack.setObjectName("workspaceCommands")
        layout.addWidget(self.stack)
        groups = (
            ("Draw", (
                ("Draft", ("Select", "Wire", "Junction")),
                ("Insert", ("Part…", "Ground", "Label", "Text annotation…")),
                ("Edit", ("Rotate", "Undo", "Redo", "Delete selection")),
                ("Library", ("Component library", "Inserted components")),
            )),
            ("Simulate", (
                ("Setup", ("Analysis setup…", "Netlist", "Simulation options…")),
                ("Run", ("Run", "Cancel run", "Show plot")),
                ("Measurements", ("Voltage", "Differential voltage", "Current into pin", "Power into component")),
                ("Results", ("Simulation output", "Session History…", "Export simulation report")),
                ("Studies", ("Automatic waveform measurements…", "Compare saved runs")),
            )),
            ("View", (
                ("Canvas", ("Fit schematic", "Reset zoom", "Canvas dots")),
                ("Readings", ("Show schematic readings", "Show current flow", "Live DC")),
                ("Panels", ("Component library", "Inspector", "Inserted components", "Simulation output", "Session Tree")),
                ("Appearance", ("Light", "Dark", "Accent color…")),
            )),
        )
        for tab, sections in groups:
            self.tabs.addTab(tab)
            self.stack.addWidget(self.page(sections, actions | panels))
        self.tabs.currentChanged.connect(self.stack.setCurrentIndex)
        self.tabs.tabBarClicked.connect(lambda _: self.expand.setChecked(True))
        self.expand.toggled.connect(self.set_expanded)
        self.addWidget(content)

    def set_plugin_groups(self, groups):
        active = self.plugin_page is not None and self.stack.currentWidget() is self.plugin_page
        if self.plugin_page is not None:
            index = self.stack.indexOf(self.plugin_page)
            self.stack.removeWidget(self.plugin_page)
            self.tabs.removeTab(index)
            self.plugin_page.deleteLater()
            self.plugin_page = None
        if groups:
            self.plugin_page = self.page(groups)
            for _, actions in groups:
                for action in actions:
                    action.setParent(self.plugin_page)
            self.stack.addWidget(self.plugin_page)
            index = self.tabs.addTab("Plugins")
            if active:
                self.tabs.setCurrentIndex(index)

    def set_analysis(self, text):
        self.analysis.setToolTip(text)
        self.analysis.setText(self.analysis.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, self.analysis.maximumWidth() - 20))

    def set_expanded(self, expanded):
        self.stack.setVisible(expanded)
        self.expand.setText("Collapse" if expanded else "Expand")

    @staticmethod
    def command(action, compact=False):
        button = QToolButton()
        button.setDefaultAction(action)
        button.setIconSize(QSize(16 if compact else 19, 16 if compact else 19))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if compact else
                                  Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setProperty("ribbonCommand", True)
        if action.text() == "Run":
            button.setObjectName("runButton")
        return button

    def page(self, sections, actions=None):
        strip = QWidget()
        strip.setObjectName("workspaceStrip")
        row = QHBoxLayout(strip)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(7)
        for caption, names in sections:
            group = QFrame()
            group.setObjectName("workspaceGroup")
            layout = QVBoxLayout(group)
            layout.setContentsMargins(6, 2, 6, 1)
            layout.setSpacing(2)
            commands = QHBoxLayout()
            commands.setSpacing(3)
            for name in names:
                commands.addWidget(self.command(actions[name] if actions is not None else name))
            layout.addLayout(commands, 1)
            title = QLabel(caption)
            title.setObjectName("workspaceGroupTitle")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(title)
            row.addWidget(group)
        row.addStretch(1)
        viewport = QScrollArea()
        viewport.setObjectName("workspaceScroll")
        viewport.setFrameShape(QFrame.Shape.NoFrame)
        viewport.setWidgetResizable(True)
        viewport.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        viewport.setFixedHeight(87)
        viewport.setWidget(strip)
        return viewport
