"""Edit and present a saved digital testbench in the desktop."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from circuitbench.digital_schematic import compile_design
from circuitbench.digital_testbench import prepare


class VectorTable(QWidget):
    def __init__(self, title, signals, rows, parent=None):
        super().__init__(parent)
        self.signals = sorted(signals)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(("Time","Signal",title,"Base"))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        row = QHBoxLayout()
        layout.addLayout(row)
        add = QPushButton("Add row")
        remove = QPushButton("Remove selected row")
        add.clicked.connect(lambda: self.add_row())
        remove.clicked.connect(self.remove_row)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch()
        for saved in rows:
            self.add_row(saved)
        if not rows:
            self.add_row()

    def add_row(self, saved=("","","",2)):
        at,name,value,*base = saved
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row,0,QTableWidgetItem(str(at)))
        self.table.setItem(row,2,QTableWidgetItem(str(value)))
        signals = QComboBox()
        signals.setEditable(True)
        signals.addItems(["",*self.signals])
        signals.setCurrentText(name)
        signals.setAccessibleName("Testbench signal")
        self.table.setCellWidget(row,1,signals)
        radix = QComboBox()
        for label,number in (("Binary",2),("Octal",8),("Decimal",10),("Hexadecimal",16)):
            radix.addItem(label,number)
        radix.setCurrentIndex(max(0,radix.findData(base[0] if base else 2)))
        self.table.setCellWidget(row,3,radix)

    def remove_row(self):
        row = self.table.currentRow()
        if row>=0:
            self.table.removeRow(row)

    def rows(self):
        result = []
        for row in range(self.table.rowCount()):
            at = self.table.item(row,0).text().strip()
            signal = self.table.cellWidget(row,1).currentText().strip()
            value = self.table.item(row,2).text().strip()
            radix = self.table.cellWidget(row,3).currentData()
            if at or signal or value:
                result.append([at,signal,value,radix])
        return result


def configure(parent, project, duration, saved):
    try:
        design,_ = compile_design(project,duration=duration)
    except (ValueError,OSError) as error:
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.warning(parent,"Digital testbench",str(error))
        return None
    dialog = QDialog(parent)
    dialog.setWindowTitle("Digital testbench")
    dialog.resize(720,420)
    layout = QVBoxLayout(dialog)
    caption = QLabel("Use named nets and times such as 10ns. Expected values use the last settled value at each specified time.")
    caption.setWordWrap(True)
    layout.addWidget(caption)
    tabs = QTabWidget()
    stimulus = VectorTable("Drive",{name for name in design.inputs if name!="0"},saved.get("stimuli",[]))
    expected = VectorTable("Expected",design.nets,saved.get("expected",[]))
    tabs.addTab(stimulus,"Timed stimuli")
    tabs.addTab(expected,"Expected outputs")
    layout.addWidget(tabs)
    message = QLabel()
    message.setWordWrap(True)
    layout.addWidget(message)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    layout.addWidget(buttons)
    result = None

    def save():
        nonlocal result
        draft = dict(stimuli=stimulus.rows(),expected=expected.rows())
        try:
            prepare(project,duration=duration,**draft)
        except (ValueError,OSError) as error:
            message.setText(str(error))
            return
        result = draft
        dialog.accept()

    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    dialog.exec()
    return result


def publish(editor, report, show_waveforms):
    """Show all assertions and allow inspection of the exact run's traces."""
    editor.show_output_tab("Results")
    passed = sum(check.passed for check in report.checks)
    summary = f"Digital testbench · {'PASS' if report.passed else 'FAIL'} · {passed}/{len(report.checks)} checks · {report.backend}"
    editor.results_log.appendPlainText(summary)
    editor.results_log.appendPlainText("\n".join(
        f"{check.time_ps} ps  {check.signal}  expected {check.expected}  observed {check.observed}  "
        f"{'PASS' if check.passed else 'FAIL'}" for check in report.checks))
    editor.results_table.append_rows([
        ("Digital testbench",f"{check.time_ps} ps · {check.signal}",
         f"{check.expected} → {check.observed}","logic","PASS" if check.passed else "FAIL")
        for check in report.checks])
    dialog = QDialog(editor)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle("Digital testbench results")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(summary))
    table = QTableWidget(len(report.checks),5)
    table.setHorizontalHeaderLabels(("Time (ps)","Signal","Expected","Observed","Status"))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for index,check in enumerate(report.checks):
        for col,value in enumerate((check.time_ps,check.signal,check.expected,check.observed,
                                    "PASS" if check.passed else "FAIL")):
            table.setItem(index,col,QTableWidgetItem(str(value)))
    layout.addWidget(table)
    row = QHBoxLayout()
    layout.addLayout(row)
    waveform = QPushButton("Open waveforms")
    waveform.clicked.connect(show_waveforms)
    row.addWidget(waveform)
    row.addStretch()
    close = QPushButton("Close")
    close.clicked.connect(dialog.close)
    row.addWidget(close)
    dialog.resize(740,440)
    dialog.show()
