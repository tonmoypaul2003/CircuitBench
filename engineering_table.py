"""Sortable tables with common clipboard and CSV actions."""
import csv
import io

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)


class NumericItem(QTableWidgetItem):
    def __lt__(self, other):
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole)
        if left is not None and right is not None:
            return left < right
        return super().__lt__(other)


class EngineeringTable(QWidget):
    def __init__(self, headings, rows=(), numeric=(), parent=None):
        super().__init__(parent)
        self.numeric = frozenset(numeric)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(headings))
        self.table.setHorizontalHeaderLabels(headings)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        bar = QHBoxLayout()
        self.copy = QPushButton("Copy selected")
        self.copy.clicked.connect(self.copy_selected)
        bar.addWidget(self.copy)
        self.export = QPushButton("Export CSV…")
        self.export.clicked.connect(self.export_csv)
        bar.addWidget(self.export)
        bar.addStretch()
        layout.addLayout(bar)
        layout.addWidget(self.table)
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.append_rows(rows)

    def set_table_actions_visible(self, visible):
        self.copy.setVisible(visible)
        self.export.setVisible(visible)

    def append_rows(self, rows):
        self.table.setSortingEnabled(False)
        try:
            for cells in rows:
                index = self.table.rowCount()
                self.table.insertRow(index)
                for col, value in enumerate(cells):
                    item = NumericItem(str(value))
                    if col in self.numeric:
                        try:
                            item.setData(Qt.ItemDataRole.UserRole, float(value))
                        except (ValueError, TypeError):
                            pass
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(index, col, item)
        finally:
            self.table.setSortingEnabled(True)
        self.update_actions()

    def clear(self):
        self.table.setRowCount(0)
        self.update_actions()

    def update_actions(self):
        self.copy.setEnabled(bool(self.table.selectionModel().selectedRows()))
        self.export.setEnabled(bool(self.table.rowCount()))

    def export_rows(self, indices):
        cols = range(self.table.columnCount())
        yield [self.table.horizontalHeaderItem(col).text() for col in cols]
        for row in indices:
            yield [item.text() if (item := self.table.item(row, col)) else "" for col in cols]

    def copy_selected(self):
        selected = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        buffer = io.StringIO()
        csv.writer(buffer, delimiter="\t").writerows(self.export_rows(selected))
        QApplication.clipboard().setText(buffer.getvalue())

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export table", filter="CSV (*.csv)")
        if not path:
            return
        selected = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as output:
                csv.writer(output).writerows(self.export_rows(selected or range(self.table.rowCount())))
        except OSError as error:
            QMessageBox.warning(self, "Export table", str(error))
