"""Collapsible sections for the selection inspector."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget


class InspectorSection(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("inspectorSection")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = QToolButton()
        self.header.setObjectName("inspectorSectionHeader")
        self.header.setText(title)
        self.header.setAccessibleName(title)
        self.header.setCheckable(True)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.header)
        self.body = QWidget()
        self.body.setObjectName("inspectorSectionBody")
        layout.addWidget(self.body)
        self.header.toggled.connect(self.set_expanded)
        self.header.setChecked(True)

    def set_expanded(self, expanded):
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)

    def setChecked(self, checked):
        self.header.setChecked(checked)

    def isChecked(self):
        return self.header.isChecked()
