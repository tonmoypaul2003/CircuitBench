"""A graph-first viewer for observed digital states."""

from pathlib import Path

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMessageBox, QPushButton, QScrollArea, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from circuitbench.state_diagram import observed_transitions
from circuitbench.digital_tables import storage_signals
from .digital_tables import captured_project

from .desktop_theme import desktop_colors
from .digital_tables import STATE_TABLE, TRUTH_TABLE, digital_table
from .state_graph import render_state_graph


class GraphViewport(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.graph = QSvgWidget()
        self.graph.setAccessibleName("Observed state graph")
        self.setWidget(self.graph)
        self.scale = None
        self.current_zoom = 1.0
        self.scaled = lambda _: None

    def load(self, svg):
        self.graph.load(QByteArray(svg.encode("utf8")))
        self.resize_graph()

    def set_zoom(self, zoom):
        self.scale = zoom
        self.resize_graph()

    def zoom_by(self, ratio):
        self.set_zoom(max(.2, min(3, self.current_zoom * ratio)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.scale is None:
            self.resize_graph()

    def resize_graph(self):
        natural = self.graph.sizeHint()
        if natural.isEmpty():
            return
        room = self.viewport().size()
        self.current_zoom = self.scale if self.scale is not None else min(
            1.5, max(1, room.width()-12)/natural.width(), max(1, room.height()-12)/natural.height())
        size = natural * self.current_zoom
        if self.graph.size() != size:
            self.graph.resize(size)
        self.scaled(round(self.current_zoom * 100))


class StateViewer(QDialog):
    def __init__(self, editor, traces):
        super().__init__(editor)
        self.setWindowTitle("Observed state machine")
        area = editor.screen().availableGeometry()
        self.resize(min(1180, area.width()-36), min(720, area.height()-48))
        self.editor = editor
        self.traces = traces
        self.storage = storage_signals(captured_project(editor), traces)
        self.names = list(self.storage or traces)
        self.data = None
        self.colors = desktop_colors(getattr(editor, "dark_theme", False))
        self.setObjectName("stateViewer")
        colors = self.colors
        self.setStyleSheet(f"""
QDialog#stateViewer {{ background: {colors["sheet"]}; }}
QFrame#stateSidebar {{ background: {colors["panel"]}; border: 1px solid {colors["line"]}; border-radius: 10px; }}
QLabel#stateHeading {{ color: {colors["ink"]}; font-size: 21px; font-weight: 650; }}
QLabel#stateSection {{ color: {colors["ink"]}; font-weight: 600; }}
QListWidget#stateSignalList {{ background: {colors["sheet"]}; border: 1px solid {colors["line"]}; border-radius: 6px; }}
QListWidget#stateSignalList::item {{ padding: 5px 8px; }}
QScrollArea#stateViewport {{ background: {colors["panel"]}; border: 1px solid {colors["line"]}; border-radius: 10px; }}
""")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)
        header = QHBoxLayout()
        headings = QVBoxLayout()
        headings.setSpacing(4)
        self.heading = QLabel(objectName="stateHeading")
        headings.addWidget(self.heading)
        self.summary = QLabel(objectName="inspectorHint")
        headings.addWidget(self.summary)
        header.addLayout(headings, 1)
        self.show_signals = QPushButton("Signals", checkable=True, checked=True)
        self.show_signals.setAccessibleName("Show signal sidebar")
        self.show_signals.setToolTip("Show or hide the state signal controls")
        header.addWidget(self.show_signals, alignment=Qt.AlignmentFlag.AlignTop)
        self.export_button = QPushButton("Export SVG…")
        self.export_button.clicked.connect(self.export)
        header.addWidget(self.export_button, alignment=Qt.AlignmentFlag.AlignTop)
        outer.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)
        main = QVBoxLayout()
        main.setSpacing(6)
        self.tabs = QTabWidget()
        body.addWidget(self.tabs, 1)
        graph_page = QWidget()
        graph_page.setLayout(main)
        self.tabs.addTab(graph_page, "Graph")
        tools = QHBoxLayout()
        tools.addStretch(1)
        self.zoom = QLabel()
        self.zoom.setMinimumWidth(42)
        self.zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewport = GraphViewport()
        self.viewport.setObjectName("stateViewport")
        self.viewport.scaled = lambda percent: self.zoom.setText(f"{percent}%")
        self.zoom_buttons = []
        for title, accessible, callback in (
            ("Fit", "Fit graph to view", lambda: self.viewport.set_zoom(None)),
            ("−", "Zoom out", lambda: self.viewport.zoom_by(1/1.25)),
            ("+", "Zoom in", lambda: self.viewport.zoom_by(1.25)),
        ):
            button = QPushButton(title)
            button.setAccessibleName(accessible)
            button.clicked.connect(callback)
            tools.addWidget(button)
            self.zoom_buttons.append(button)
            if title == "−":
                tools.addWidget(self.zoom)
        main.addLayout(tools)
        main.addWidget(self.viewport, 1)
        self.empty_graph = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        self.empty_graph.setObjectName("inspectorHint")
        main.addWidget(self.empty_graph, 1)
        self.empty_graph.hide()

        self.table_tabs = {}
        self.table_selection = None
        for title, caption in ((TRUTH_TABLE, "Truth table"), (STATE_TABLE, "State truth table")):
            page = QWidget()
            box = QVBoxLayout(page)
            explanation = QLabel(wordWrap=True)
            box.addWidget(explanation)
            table = QTableWidget()
            table.setAccessibleName(title)
            table.setAlternatingRowColors(True)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.verticalHeader().hide()
            box.addWidget(table, 1)
            self.table_tabs[self.tabs.addTab(page, caption)] = title, explanation, table
        self.tabs.currentChanged.connect(self.show_table)

        sidebar = QFrame(objectName="stateSidebar")
        sidebar.setFixedWidth(264)
        body.addWidget(sidebar)
        self.show_signals.toggled.connect(sidebar.setVisible)
        panel = QVBoxLayout(sidebar)
        panel.setContentsMargins(12, 12, 12, 12)
        panel.setSpacing(8)
        panel.addWidget(QLabel("State signals", objectName="stateSection"))
        for label, signals in (("Storage outputs", self.storage), ("All signals", tuple(traces))):
            button = QPushButton(label)
            button.setEnabled(bool(signals))
            button.clicked.connect(lambda _, values=signals: self.use_signals(values))
            panel.addWidget(button)
        self.filter = QLineEdit(placeholderText="Search available signals…")
        self.filter.setAccessibleName("Search available signals")
        self.filter.textChanged.connect(self.refresh_available)
        self.included, self.drop, self.included_title = self.add_section(
            panel, "Included", "Drop selected", False)
        panel.addWidget(self.filter)
        self.available, self.add, self.available_title = self.add_section(
            panel, "Available", "Add selected", True)
        self.error = QLabel(wordWrap=True)
        self.error.hide()
        panel.addWidget(self.error)
        self.refresh_lists()
        self.redraw()

    def add_section(self, panel, name, caption, add):
        header = QHBoxLayout()
        title = QLabel(name, objectName="stateSection")
        header.addWidget(title, 1)
        button = QPushButton(caption)
        button.setEnabled(False)
        button.clicked.connect(lambda: self.change_signals(add))
        header.addWidget(button)
        panel.addLayout(header)
        widget = QListWidget(objectName="stateSignalList")
        widget.setAccessibleName(f"{name} signals")
        widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        widget.itemSelectionChanged.connect(lambda: button.setEnabled(bool(widget.selectedItems())))
        widget.itemDoubleClicked.connect(lambda _: self.change_signals(add))
        panel.addWidget(widget, 1 if add else 0)
        return widget, button, title

    def refresh_available(self):
        query = self.filter.text().strip().casefold()
        signals = sorted((name for name in self.traces if name not in self.names and query in name.casefold()),
                         key=str.casefold)
        self.available.clear()
        self.available.addItems(signals)
        self.available_title.setText(f"Available ({len(signals)})")
        self.add.setEnabled(False)

    def refresh_lists(self):
        self.included.clear()
        self.included.addItems(self.names)
        self.included_title.setText(f"Included ({len(self.names)})")
        self.included.setFixedHeight(min(140, max(40, self.included.sizeHintForRow(0) * len(self.names) + 10)))
        self.drop.setEnabled(False)
        self.refresh_available()

    def use_signals(self, names):
        self.names = list(names)
        self.error.hide()
        self.refresh_lists()
        self.redraw()

    def change_signals(self, add):
        picked = {item.text() for item in (self.available if add else self.included).selectedItems()}
        if not picked:
            return
        names = ([*self.names, *sorted(picked, key=str.casefold)] if add
                 else [name for name in self.names if name not in picked])
        if not names:
            self.error.setText("Keep at least one state signal in the graph.")
            self.error.show()
            return
        self.use_signals(names)

    def show_table(self, index):
        if index not in self.table_tabs:
            return
        title, caption, table = self.table_tabs[index]
        data_key = (index, tuple(self.names))
        if self.table_selection == data_key:
            return
        self.table_selection = data_key
        table.clear()
        table.setRowCount(0)
        table.setColumnCount(0)
        try:
            data = digital_table(self.editor, self.traces, self.names, title)
        except ValueError as error:
            caption.setText(str(error))
            return
        caption.setText(data.explanation if data.rows else f"No rows to display. {data.explanation}")
        table.setColumnCount(len(data.headings))
        table.setHorizontalHeaderLabels(data.headings)
        table.setRowCount(len(data.rows))
        for row, values in enumerate(data.rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, item)
        table.resizeColumnsToContents()

    def redraw(self):
        self.editor.state_table_selection = (self.traces, tuple(self.names))
        self.stored = bool(self.storage) and set(self.names) == set(self.storage)
        self.heading.setText("Observed state machine" if self.stored else "Observed signal combinations")
        self.show_table(self.tabs.currentIndex())
        try:
            data = observed_transitions(self.traces, self.names, limit=64)
            if not data[0]:
                raise ValueError("No time has known values for every included signal.")
        except ValueError as error:
            self.data = None
            self.summary.setText(f"{len(self.names)} included signals")
            self.empty_graph.setText(f"{error} Drop one or more signals to display a graph.")
            self.empty_graph.show()
            self.viewport.hide()
            self.export_button.setEnabled(False)
            for button in self.zoom_buttons:
                button.setEnabled(False)
            return
        self.data = data
        self.empty_graph.hide()
        self.viewport.show()
        self.export_button.setEnabled(True)
        for button in self.zoom_buttons:
            button.setEnabled(True)
        states, edges, _ = self.data
        counts = ((len(states), "stored state" if self.stored else "signal combination"), (len(edges), "transition"), (len(self.names), "signal"))
        self.summary.setText("  ·  ".join(f"{count} {label}{'s' if count != 1 else ''}" for count, label in counts))
        self.viewport.load(render_state_graph(self.names, *self.data, self.colors, heading=False, stored=self.stored))

    def export(self):
        if self.data is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export state graph", "state-diagram.svg", "SVG (*.svg)")
        if path:
            try:
                svg = render_state_graph(self.names, *self.data, desktop_colors(False), stored=self.stored)
                Path(path).write_text(svg, encoding="utf8", newline="\n")
            except OSError as error:
                QMessageBox.warning(self, "Export state graph", str(error))
