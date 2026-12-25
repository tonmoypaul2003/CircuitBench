"""A per-document SPICE draft with explicit, single-analysis execution."""
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from circuitbench.model import netlist


class NetlistEditor(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.generated = None
        self.revision = None
        self.source = QPlainTextEdit()
        self.source.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.source.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.source.setAccessibleName("Editable SPICE netlist")
        self.source.setPlaceholderText("Place and connect analog components to generate a netlist.")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.apply = QPushButton("Run edited netlist")
        self.apply.clicked.connect(self.run)
        self.reset = QPushButton("Regenerate")
        self.reset.setToolTip("Discard draft edits and regenerate from the active schematic.")
        self.reset.clicked.connect(self.regenerate)
        controls = QHBoxLayout()
        controls.addWidget(self.status, 1)
        controls.addWidget(self.reset)
        controls.addWidget(self.apply)
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self.source)
        self.source.textChanged.connect(self.update_status)

    @property
    def modified(self):
        return self.source.toPlainText() != (self.generated or "")

    def clear(self):
        self.generated = self.revision = None
        self.source.clear()
        self.update_status()

    def regenerate(self):
        self.generated = self.revision = None
        self.source.clear()
        self.sync()

    def sync(self):
        revision = self.editor.project.dump(include_label_styles=False)
        if revision == self.revision or self.modified:
            self.update_status()
            return
        try:
            generated = netlist(self.editor.project)
        except ValueError as error:
            self.generated = None
            self.revision = revision
            self.source.clear()
            self.status.setText(str(error))
            return
        self.generated = generated
        self.revision = revision
        self.source.setPlainText(generated)
        self.update_status()

    def update_status(self):
        stale = self.revision is not None and self.revision != self.editor.project.dump(include_label_styles=False)
        self.apply.setEnabled(bool(self.generated and self.modified and not stale))
        if self.modified and stale:
            self.status.setText("Schematic changed. Copy your edits before regenerating.")
        elif self.modified:
            self.status.setText("Draft only · Run edited netlist uses this text. Run uses the schematic.")
        elif self.generated:
            self.status.setText("Live schematic · Edit values or analysis arguments here.")
        else:
            self.status.setText("Generate a valid analog schematic first.")

    def run(self):
        self.sync()
        if self.apply.isEnabled():
            self.editor.run_edited_netlist(self.source.toPlainText())
