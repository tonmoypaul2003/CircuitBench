"""CircuitBench desktop entry point."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile

from PyQt6.QtCore import QEvent, QSignalBlocker, QItemSelectionModel, QPointF, QSettings, QTimer, Qt, QUrl
from PyQt6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFontDatabase, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog,
    QFormLayout, QGroupBox, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QAbstractItemView,
    QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTabBar, QTabWidget, QToolBar,
    QHBoxLayout, QVBoxLayout, QWidget,
)

from .preferences import folder, pref
from .notifications import DEFAULT_DELAY_MS, DEFAULT_POSITION, POSITIONS, Notification
from .desktop_theme import apply_desktop_theme
from .canvas import Canvas, engineering
from . import digital_canvas, hierarchy_editor
from circuitbench.digital_schematic import GROUPS as DIGITAL_GROUPS, NAMES as DIGITAL_NAMES, pinout
from circuitbench.model import (GENERIC_MODELS, Profile, Project, SOURCE_DEFAULTS, COMPONENT_SYMBOLS as SYMBOLS, WAVE_FIELDS, connectivity,
                     diode_model, example, marker_node, netlist, number, on_wire, part_parameters, source_tokens,
                     source_value, reusable_subcircuit)
from .inspector import SourcePreview
from .inspector_section import InspectorSection
from .keyboard_commands import SCHEMATIC_KEYS, apply_shortcuts, install_plot_shortcuts, show_shortcut_reference
from .engineering_table import EngineeringTable
from .plotting import PlotReportPage, ToolbarGroups, Waveform
from circuitbench.qucs_library import import_diodes
from circuitbench.waveforms import analysis_deck, bias_deck, bias_readings, load_plot, measurement_text, Plot, trim_bias_vectors
from circuitbench.spice_library import MODEL_PORTS, read_library
from .subcircuit_designer import SubcircuitDesigner
from circuitbench import EngineSession
from circuitbench.circuit import load as load_project
from circuitbench.commands import add_junction, edit_part, remove_selection, restore_snapshot, routed_move, transform_part
from circuitbench.simulation import discover_solver, prepare
from .simulation_worker import SimulationWorker


VERSION = "0.8.2-beta"

RUNTIME = Path(os.environ.get("CB_RUNTIME", Path(__file__).resolve().parent.parent / "runtime"))
BUNDLED_SOLVER = RUNTIME / "ngspice" / "bin" / "ngspice_con.exe"


class DiagnosticsLog(QPlainTextEdit):
    def __init__(self):
        super().__init__(readOnly=True)
        self.entries = []
        self.timestamps = False

    def display_entry(self, stamp, message):
        return "\n".join(f"[{stamp}] {line}" if line else "" for line in message.split("\n")) if self.timestamps else message

    def appendPlainText(self, message):
        if not message:
            return
        entry = (datetime.now().strftime("%H:%M:%S"),message)
        self.entries.append(entry)
        super().appendPlainText(self.display_entry(*entry))

    def setPlainText(self, message):
        self.clear()
        self.appendPlainText(message)

    def clear(self):
        self.entries.clear()
        super().clear()

    def show_timestamps(self, enabled):
        self.timestamps = enabled
        super().setPlainText("\n".join(self.display_entry(*entry) for entry in self.entries))
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())


class MarkerList(QListWidget):
    def selectionCommand(self, index, event=None):
        return QItemSelectionModel.SelectionFlag.NoUpdate


class Editor(QMainWindow):
    def __init__(self, *, editorial_only=False):
        super().__init__()
        self.handwriting_window = None
        self.engine = EngineSession(Project())
        self.path = None
        self.saved = self.project.dump()
        self.undo_stack, self.redo_stack = [], []
        self.mode = "Select"
        self.selected = None
        self.selected_parts, self.selected_wires, self.selected_junctions = set(), set(), set()
        self.selected_markers = set()
        self.readings = self.active_readings = None
        self.readings_revision = None
        self.process = None
        self.live_readings = None
        self.live_revision = None
        self.live_job = None
        self.live_timer = QTimer(self, singleShot=True, interval=400)
        self.live_timer.timeout.connect(self.start_live_dc)
        self.cancelled = False
        self.run_dir = None
        self.run_revision = None
        self.solver = discover_solver(BUNDLED_SOLVER)
        self.canvas = Canvas(self)
        self.setCentralWidget(self.canvas)
        self.resize(1260, 800)
        self.setDockNestingEnabled(True)
        self.catalog = []
        try:
            _, opamps, _ = read_library(RUNTIME / "models/basic_models/OpAmps/Op07.mod", number)
            self.bundled_opamp = opamps.get("OP07")
        except (OSError, ValueError):
            self.bundled_opamp = None
        self.placement_model = None
        self.placement_value = None
        self.marker_start = None
        self.markers_visible = True
        self.mode_actions = {}
        self.mode_group = QActionGroup(self)
        self.mode_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        tools = QToolBar("Project and simulation")
        tools.setObjectName("projectSimulationTools")
        tools.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tools.setMovable(False)
        self.addToolBar(tools)
        drawing_tools = QToolBar("Drawing tools")
        drawing_tools.setObjectName("drawingTools")
        drawing_tools.setMovable(False)
        drawing_tools.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, drawing_tools)
        file_menu = self.menuBar().addMenu("&File")
        tools.addAction(self.action(file_menu, "New", "Ctrl+N", self.new_document))
        tools.addAction(self.action(file_menu, "Open…", "Ctrl+O", self.open_project))
        tools.addAction(self.action(file_menu, "Save", "Ctrl+S", self.save))
        tools.addSeparator()
        self.action(file_menu, "Save as…", "Ctrl+Shift+S", lambda: self.save(True))
        examples = file_menu.addMenu("Examples")
        exports = file_menu.addMenu("Export")
        self.action(examples, "Load voltage divider example", "", lambda: self.replace(example()))
        self.action(examples, "Load RC filter AC example", "", self.load_ac_example)
        self.action(examples, "Load RC transient example", "", lambda: self.load_ac_example(True))
        edit = self.menuBar().addMenu("&Edit")
        self.action(edit, "Undo", "Ctrl+Z", lambda: self.restore(self.undo_stack, self.redo_stack))
        self.action(edit, "Redo", "Ctrl+Y", lambda: self.restore(self.redo_stack, self.undo_stack))
        self.clip_actions = {}
        for key in ("cut", "copy", "paste", "duplicate"):
            self.clip_actions[key] = self.action(edit, SCHEMATIC_KEYS[key][0], key,
                                                 lambda key=key: self.clip_selection(key))
        self.action(edit, "Rotate part", "R", self.rotate)
        self.action(edit, "Delete selection", "Del", self.delete)
        self.action(edit, "Create or edit diode model…", "", self.edit_model)
        draw = self.menuBar().addMenu("&Draw")
        for mode, shortcut in (("Select", "Esc"), ("Wire", "W"), ("Junction", "J")):
            action = self.action(drawing_tools, mode, shortcut,
                                 self.cancel_placement if mode == "Select" else lambda mode=mode: self.set_mode(mode))
            action.setCheckable(True)
            self.mode_group.addAction(action)
            self.mode_actions[mode] = action
            draw.addAction(action)
        drawing_tools.addAction(self.action(draw, "Part…", "P", self.focus_library))
        for title, kind, shortcut in (("Ground", "G", "ground"), ("Label", "N", "label")):
            action = self.action(drawing_tools, title, shortcut, lambda kind=kind: self.set_mode(kind))
            draw.addAction(action)
        draw_buttons = [drawing_tools.widgetForAction(action) for action in drawing_tools.actions()]
        width = max(button.sizeHint().width() for button in draw_buttons)
        height = max(button.sizeHint().height() for button in draw_buttons)
        for button in draw_buttons:
            button.setFixedSize(width,height)
        imports = self.menuBar().addMenu("&Import")
        if not editorial_only:
            drawing = self.action(imports, "Handwritten circuit…", "handwriting", self.toggle_handwritten)
            tools.addAction(drawing)
        self.action(imports, "Import model libraries…", "", self.open_library)
        self.action(imports, "Import Verilog subcircuit…", "", lambda: digital_canvas.import_module(self))
        self.action(draw, "Place empty SubCircuit…", "", lambda: hierarchy_editor.create(self))
        self.action(draw, "Build reusable subcircuit…", "", self.build_reusable_subcircuit)
        self.action(imports, "Import CWB as editable SubCircuit…", "", lambda: hierarchy_editor.import_cwb(self))
        self.action(imports, "Import CircuitBench subcircuit…", "", self.import_reusable_subcircuit)
        self.action(imports, "Import local ngspice starter pack", "", self.import_starter_pack)
        self.action(imports, "Import bundled Qucs-S diodes", "", self.import_bundled_diodes)
        self.action(imports, "Browse ngspice starter pack", "", lambda: QDesktopServices.openUrl(
            QUrl("https://ngspice.sourceforge.io/modelparams.html")))
        self.action(imports, "Browse Qucs-S libraries", "", lambda: QDesktopServices.openUrl(
            QUrl("https://github.com/ra3xdh/qucs_s/tree/current/library")))
        self.action(tools, "Rotate", "", self.rotate)
        from .analysis_setup import setup, export_canvas, annotation
        analysis = self.menuBar().addMenu("&Analysis")
        analysis_setup_action = self.action(analysis,"Analysis setup…","analysis",lambda: setup(self))
        self.action(exports,"Schematic diagram…","",lambda: export_canvas(self))
        self.action(draw,"Text annotation…","annotation",lambda: annotation(self))
        from . import engineering_notes
        notes = draw.addMenu("Engineering annotations")
        for kind, title in engineering_notes.KINDS.items():
            self.action(notes, title + "…", "", lambda kind=kind: engineering_notes.configure(self, kind))
        view = self.menuBar().addMenu("&View")
        from . import diagrams

        from .motif_inspector import MotifInspector
        self.action(view, "Motifs and nets…", "", lambda: MotifInspector(self).exec())
        diagram_menu = view.addMenu("Diagrams")
        self.action(diagram_menu, "Controller block diagram…", None, lambda: diagrams.controller(self))
        self.action(diagram_menu, "State machine from digital run…", None, lambda: diagrams.state_machine(self))
        self.action(diagram_menu, "CircuitBench architecture…", None, lambda: diagrams.architecture(self))
        dots = view.addAction("Canvas dots")
        dots.setCheckable(True)
        self.dots_action = dots
        def toggle_dots(enabled):
            self.show_dots = enabled
            self.theme_settings.setValue("canvas_dots", enabled)
            self.canvas.update()
        view.addAction(self.action(tools, "Fit schematic", "fit", self.fit_view))
        self.action(view, "Reset zoom", "", self.reset_view)
        theme_menu = view.addMenu("Theme")
        self.theme_settings = QSettings("CircuitBench", "CircuitBench")
        from circuitbench.hdl import configure_tool_paths

        configure_tool_paths(self.theme_settings.value("iverilog_path", "", type=str),
                             self.theme_settings.value("vvp_path", "", type=str))
        self.live_timer.setInterval(pref("live_delay", 400, self.theme_settings))
        self.show_dots = self.theme_settings.value("canvas_dots", True, type=bool)
        dots.setChecked(self.show_dots)
        dots.toggled.connect(toggle_dots)
        self.solver = self.theme_settings.value("solver_path", "", type=str) or self.solver
        self.install_notification_settings(view)
        self.theme_options = QActionGroup(self)
        for theme in ("System", "Light", "Dark"):
            action = self.action(theme_menu, theme, "", lambda theme=theme: self.set_theme(theme))
            action.setCheckable(True)
            self.theme_options.addAction(action)
        theme_menu.addSeparator()
        self.action(theme_menu,"Accent color…","",self.choose_accent_color)
        self.action(theme_menu,"Reset accent color","",self.reset_accent_color)
        self.set_theme(self.theme_settings.value("theme", "System"))
        tools.addSeparator()
        tools.addAction(analysis_setup_action)
        self.action(tools, "Netlist", "netlist", self.preview)
        self.run_action = self.action(tools, "Run", "run", self.run)
        tools.widgetForAction(self.run_action).setObjectName("runButton")
        self.cancel_action = self.action(tools, "Cancel run", "cancel", self.cancel)
        self.cancel_action.setEnabled(False)
        simulation = self.menuBar().addMenu("&Simulation")
        self.action(simulation, "New profile…", "", self.new_profile)
        self.action(simulation, "Duplicate active profile…", "", lambda: self.new_profile(True))
        self.action(simulation, "Remove active profile", "", self.remove_profile)
        simulation.addSeparator()
        self.action(simulation, "Choose ngspice executable…", "", self.choose_solver)
        self.action(simulation, "Session History…", "history", self.open_run_history)
        self.action(simulation, "Show plot", "F6", self.open_plots)
        self.action(imports, "Open saved waveform…", "", self.open_waveform)
        self.action(exports, "CSV data…", "", self.export_waveform)
        self.action(exports,"Active plot…","",lambda: self.export_plot_page(False))
        self.action(exports,"Plot page…","",self.export_plot_page)
        from .studies import install_studies
        install_studies(self, simulation, draw, imports)
        from .design_studies import install_design_tools
        install_design_tools(self,edit,simulation)
        markers = self.menuBar().addMenu("&Markers")
        for mode, title, key in (("Mark V", "Voltage", "voltage"),
                                 ("Mark VD", "Differential voltage", "differential"),
                                 ("Mark I", "Current into pin", "current"), ("Mark P","Power into component","power")):
            self.action(markers, title, key, lambda mode=mode: self.set_mode(mode))
        markers.addSeparator()
        show = self.action(markers, "Show markers", "", self.toggle_markers)
        show.setCheckable(True)
        show.setChecked(True)
        self.action(markers, "Remove last marker", "", self.remove_last_marker)
        self.action(markers, "Clear all markers", "", self.clear_markers)
        help_menu = self.menuBar().addMenu("&Help")
        if not editorial_only:
            self.action(help_menu, "Settings…", "Ctrl+,", self.show_settings)
            plugins_menu = help_menu.addMenu("Plugins")
            from .plugin_panel import populate_plugins

            plugins_menu.aboutToShow.connect(lambda: populate_plugins(self, plugins_menu))
            populate_plugins(self, plugins_menu)
            help_menu.addSeparator()
        self.action(help_menu, "Keyboard shortcuts…", "F1", self.shortcut_reference)
        from .update_dialog import check_for_updates
        self.pending_update = None
        self.action(help_menu, "Check for updates…", "", lambda: check_for_updates(self, VERSION))
        self.action(help_menu, "About CircuitBench…", "", self.show_about)

        library = QWidget()
        library_layout = QVBoxLayout(library)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a part or model")
        self.library = QListWidget()
        self.library.setDragEnabled(True)
        self.category = QComboBox()
        self.category.addItems(["All components", "Basic symbols", "Qucs-S models", "SPICE subcircuits",
                                "SPICE device models", *DIGITAL_GROUPS, "Digital · Verilog"])
        import_library = QPushButton("Import libraries…")
        import_library.clicked.connect(self.open_library)
        library_layout.addWidget(self.search)
        library_layout.addWidget(self.category)
        library_layout.addWidget(self.library)
        library_layout.addWidget(import_library)
        self.search.textChanged.connect(self.filter_library)
        self.category.currentIndexChanged.connect(lambda: self.filter_library(self.search.text()))
        self.library.itemClicked.connect(self.choose_part)
        self.library.itemActivated.connect(self.choose_part)
        self.search.returnPressed.connect(self.choose_first_part)
        self.filter_library("")
        self.library_dock = self.dock("Component library", library, Qt.DockWidgetArea.LeftDockWidgetArea)

        properties = QWidget()
        properties.setObjectName("inspectorBody")
        inspector_layout = QVBoxLayout(properties)
        inspector_layout.setContentsMargins(0, 0, 0, 0)
        inspector_layout.setSpacing(0)
        header = QWidget()
        header.setObjectName("inspectorHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 12, 8)
        header_layout.setSpacing(6)
        self.inspector_tabs = QTabBar()
        self.inspector_tabs.setObjectName("inspectorTabs")
        self.inspector_tabs.setAccessibleName("Inspector View")
        self.inspector_tabs.setDrawBase(False)
        self.inspector_tabs.setExpanding(False)
        self.inspector_tabs.addTab("Properties")
        self.inspector_tabs.addTab("Readings")
        header_layout.addWidget(self.inspector_tabs)
        self.inspector_title = QLabel("No selection")
        self.inspector_title.setObjectName("inspectorTitle")
        self.inspector_title.setWordWrap(True)
        header_layout.addWidget(self.inspector_title)
        inspector_layout.addWidget(header)
        self.inspector_symbol = QLabel()
        self.inspector_symbol.setAccessibleName("Schematic symbol")
        self.inspector_symbol.hide()
        inspector_pages = QStackedWidget()
        inspector_layout.addWidget(inspector_pages, 1)
        self.inspector_tabs.currentChanged.connect(inspector_pages.setCurrentIndex)
        details = QWidget()
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(12, 8, 12, 8)
        readings = QWidget()
        readings_layout = QVBoxLayout(readings)
        readings_layout.setContentsMargins(12, 8, 12, 8)
        inspector_pages.addWidget(details)
        inspector_pages.addWidget(readings)
        self.inspector_hint = QLabel("Select a component, marker, or annotation to inspect it.")
        self.inspector_hint.setObjectName("inspectorHint")
        self.inspector_hint.setWordWrap(True)
        detail_layout.addWidget(self.inspector_hint)
        self.parameter_section = InspectorSection("Parameters")
        form = QFormLayout(self.parameter_section.body)
        form.setContentsMargins(4, 5, 4, 8)
        detail_layout.addWidget(self.parameter_section)
        self.appearance_section = InspectorSection("Appearance and placement")
        appearance_layout = QVBoxLayout(self.appearance_section.body)
        appearance_layout.setContentsMargins(4, 5, 4, 8)
        detail_layout.addWidget(self.appearance_section)
        detail_layout.addStretch(1)
        self.inspector_metrics = QWidget()
        self.inspector_metrics.setObjectName("inspectorMetricBar")
        metrics_layout = QHBoxLayout(self.inspector_metrics)
        metrics_layout.setContentsMargins(8, 7, 8, 7)
        self.inspector_metric_values = {}
        for label in ("Voltage", "Current", "Power"):
            group = QVBoxLayout()
            caption = QLabel(label)
            caption.setProperty("readingCaption", True)
            value = QLabel()
            value.setProperty("readingValue", True)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            group.addWidget(caption)
            group.addWidget(value)
            metrics_layout.addLayout(group, 1)
            self.inspector_metric_values[label] = value
        readings_layout.addWidget(self.inspector_metrics)
        self.inspector_no_readings = QLabel("Run an operating-point analysis or enable Live DC to inspect readings.")
        self.inspector_no_readings.setObjectName("inspectorHint")
        self.inspector_no_readings.setWordWrap(True)
        readings_layout.addWidget(self.inspector_no_readings)
        self.inspector_readings = QLabel()
        self.inspector_readings.setWordWrap(True)
        self.inspector_readings.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.reading_section = InspectorSection("Pin readings")
        readout_layout = QVBoxLayout(self.reading_section.body)
        readout_layout.addWidget(self.inspector_readings)
        readings_layout.addWidget(self.reading_section)
        readings_layout.addStretch(1)
        self.source_panel = QWidget()
        self.source_panel_layout = QVBoxLayout(self.source_panel)
        self.source_panel_layout.setContentsMargins(0, 0, 0, 0)
        self.source_panel.hide()
        self.source_form = None
        self.inspector_status = QLabel()
        self.inspector_status.setWordWrap(True)
        readings_layout.insertWidget(0, self.inspector_status)
        self.ref = QLineEdit()
        from .workbench_tools import PrecisionValue

        self.value = PrecisionValue(self)
        self.value.setToolTip("Passive values: Up/Down steps by 1%; Shift steps by 10%")
        from PyQt6.QtWidgets import QStyle
        self.reset_value = self.value.addAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogResetButton),
            QLineEdit.ActionPosition.TrailingPosition,
        )
        self.reset_value.setText("Reset draft")
        self.reset_value.triggered.connect(lambda: self.value.setText(self.selected.value) if self.selected else None)
        self.reset_value.setToolTip("Restore the last applied value")
        self.value_caption = QLabel("Value")
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.apply = QPushButton("Apply")
        self.apply.setProperty("primaryAction", True)
        self.source_editor = QPushButton("Open source editor…")
        self.source_editor.clicked.connect(self.edit_source)
        self.apply.clicked.connect(self.apply_part)
        self.value.returnPressed.connect(self.apply_part)
        self.ref.returnPressed.connect(self.apply_part)
        form.addRow(self.inspector_symbol)
        form.addRow("Reference", self.ref)
        self.digital_parameters = QPushButton("Digital properties…")
        self.digital_parameters.clicked.connect(self.edit_selection)
        self.digital_parameters.hide()
        form.addRow(self.digital_parameters)
        form.addRow(self.value_caption, self.value)
        form.addRow(self.hint)
        self.inspector_validation = QLabel()
        self.inspector_validation.setObjectName("inlineValidation")
        self.inspector_validation.setTextFormat(Qt.TextFormat.PlainText)
        self.inspector_validation.setWordWrap(True)
        self.inspector_validation.hide()
        self.ref.textChanged.connect(self.inspector_validation.hide)
        self.value.textChanged.connect(self.inspector_validation.hide)
        form.addRow(self.inspector_validation)
        form.addRow(self.source_editor)
        form.addRow(self.source_panel)
        form.addRow(self.apply)
        self.profiles = QLabel()
        tools.addSeparator()
        self.profiles.setFrameShape(self.profiles.Shape.StyledPanel)
        self.profiles.setObjectName("analysisMode")
        tools.addWidget(self.profiles)
        labels = QPushButton("Selection appearance…")
        labels.clicked.connect(self.edit_label_appearance)
        appearance_layout.addWidget(labels)
        self.inspector_rotate = QPushButton("Rotate")
        self.inspector_rotate.clicked.connect(self.rotate)
        appearance_layout.addWidget(self.inspector_rotate)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(properties)
        self.properties_dock = self.dock("Inspector", scroll, Qt.DockWidgetArea.RightDockWidgetArea)
        self.action(edit, "Edit selected properties", "Alt+Return", self.edit_selection)

        self.tabs = QTabWidget()
        self.log = DiagnosticsLog()
        self.diagnostics = QWidget()
        log_layout = QVBoxLayout(self.diagnostics)
        controls_log = QHBoxLayout()
        clear_log = QPushButton("Clear")
        clear_log.clicked.connect(self.log.clear)
        timestamps = QCheckBox("Timestamps")
        timestamps.toggled.connect(self.log.show_timestamps)
        controls_log.addWidget(clear_log)
        controls_log.addWidget(timestamps)
        controls_log.addStretch()
        log_layout.addLayout(controls_log)
        log_layout.addWidget(self.log)
        from .netlist_editor import NetlistEditor
        self.netlist_tab = NetlistEditor(self)
        self.deck = self.netlist_tab.source
        self.tabs.addTab(self.diagnostics, "Diagnostics")
        self.results_log = QPlainTextEdit(readOnly=True)
        self.results_log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.results_log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        results_panel = QWidget()
        results_layout = QVBoxLayout(results_panel)
        clear_results = QPushButton("Clear")
        self.results_table = EngineeringTable(("Run", "Signal or measurement", "Value", "Unit", "Status"),
                                              numeric=(2,))
        clear_results.clicked.connect(self.results_log.clear)
        clear_results.clicked.connect(self.results_table.clear)
        results_bar = QHBoxLayout()
        results_selector = QTabBar()
        results_selector.setObjectName("resultsViewTabs")
        results_selector.setDrawBase(False)
        results_selector.setAccessibleName("Results view")
        results_selector.addTab("Table")
        results_selector.addTab("Text")
        results_bar.addWidget(results_selector)
        results_bar.addWidget(clear_results)
        self.testbench_report = QPushButton("Testbench report…")
        self.testbench_report.hide()
        self.testbench_report_action = None
        self.testbench_report.clicked.connect(
            lambda: self.testbench_report_action() if self.testbench_report_action else None)
        clear_results.clicked.connect(self.testbench_report.hide)
        results_bar.addWidget(self.testbench_report)
        for control in (self.results_table.copy, self.results_table.export):
            results_bar.addWidget(control)
        results_bar.addStretch()
        results_layout.addLayout(results_bar)
        result_views = QStackedWidget()
        result_views.addWidget(self.results_table)
        result_views.addWidget(self.results_log)
        results_selector.currentChanged.connect(result_views.setCurrentIndex)
        results_selector.currentChanged.connect(
            lambda index: self.results_table.set_table_actions_visible(index == 0))
        results_layout.addWidget(result_views)
        self.tabs.addTab(results_panel, "Results")
        self.tabs.addTab(self.netlist_tab, "Netlist")
        self.tabs.currentChanged.connect(self.sync_netlist)
        self.plot_window = QDialog(self)
        self.plot_window.setWindowTitle("CircuitBench Simulation")
        self.plot_window.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.plot_window.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        self.plot_window.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.plot_window.resize(1060, 670)
        plot_help = QShortcut(QKeySequence("F1"), self.plot_window)
        plot_help.activated.connect(lambda: show_shortcut_reference(self.plot_window, simulation=True))
        plots_layout = QVBoxLayout(self.plot_window)
        button = QPushButton("Add plot page")
        button.clicked.connect(self.duplicate_plot_page)
        global_tools = QWidget()
        controls = QHBoxLayout(global_tools)
        controls.setContentsMargins(0,0,0,0)
        controls.addWidget(button)
        close_page = QPushButton("Remove plot page")
        close_page.clicked.connect(lambda: self.close_plot_page(self.plot_pages.currentIndex()))
        controls.addWidget(close_page)
        studies_button = QPushButton("Simulation studies")
        studies_button.setMenu(self.studies_menu)
        controls.addWidget(studies_button)
        for control in (button,close_page,studies_button):
            control.setAutoDefault(False)
        history_tools = QWidget()
        history_layout = QHBoxLayout(history_tools)
        history_layout.setContentsMargins(0,0,0,0)
        history_layout.addStretch()
        self.plot_page_tools = QStackedWidget()
        self.empty_plot_page_tools = QWidget()
        self.plot_page_tools.addWidget(self.empty_plot_page_tools)
        self.plot_toolbar = ToolbarGroups(global_tools,self.plot_page_tools,history_tools)
        plots_layout.addWidget(self.plot_toolbar)
        self.plot_pages = QTabWidget()
        self.plot_pages.setTabsClosable(True)
        self.plot_pages.currentChanged.connect(self.sync_plot_page_tools)
        install_plot_shortcuts(self.plot_window, self.plot_pages, self.run_plot_command)
        self.plot_pages.tabCloseRequested.connect(self.close_plot_page)
        self.plot_pages.tabBarDoubleClicked.connect(self.rename_plot_page)
        plots_layout.addWidget(self.plot_pages,1)
        self.wave = Waveform()
        self.marker_list = MarkerList()
        self.marker_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.marker_list.itemClicked.connect(self.select_marker_item)
        self.marker_list.installEventFilter(self)
        self.marker_dock = self.dock("Measurement markers", self.marker_list, Qt.DockWidgetArea.RightDockWidgetArea)
        self.component_highlight = None
        self.component_list = QListWidget()
        self.component_list.currentItemChanged.connect(self.inspect_component)
        self.component_list.itemClicked.connect(lambda item: self.inspect_component(item,None)
                                                if self.component_highlight is None else None)
        self.component_dock = self.dock("Inserted components", self.component_list, Qt.DockWidgetArea.RightDockWidgetArea)
        self.bias_list = QListWidget()
        self.bias_list.itemSelectionChanged.connect(self.canvas.update)
        self.bias_list.itemDoubleClicked.connect(self.edit_reading_name)
        self.reading_nets = {}
        self.probed_net = None
        bias_panel = QWidget()
        bias_layout = QVBoxLayout(bias_panel)
        bias_layout.addWidget(self.bias_list)
        self.voltage_style_button = QPushButton("Voltage label appearance…")
        self.voltage_style_button.clicked.connect(self.edit_voltage_labels)
        bias_layout.addWidget(self.voltage_style_button)
        self.bias_dock = self.dock("Readings", bias_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        self.bias_action = self.action(simulation, "Show schematic readings", "", lambda: None)
        self.bias_action.setCheckable(True)
        self.bias_action.toggled.connect(self.canvas.update)
        self.bias_action.setChecked(True)
        tools.addAction(self.bias_action)
        apply_shortcuts(self.bias_action, SCHEMATIC_KEYS["readings"])
        self.flow_action = QAction("Show current flow", self, checkable=True)
        apply_shortcuts(self.flow_action, SCHEMATIC_KEYS["flow"])
        self.flow_action.setToolTip("Animate measured operating-point current at component terminals")
        self.flow_action.toggled.connect(self.update_current_flow)
        simulation.addAction(self.flow_action)
        tools.addAction(self.flow_action)
        self.flow_timer = QTimer(self, interval=40)
        self.flow_timer.timeout.connect(self.canvas.advance_current_flow)
        self.live_action = QAction("Live DC", self, checkable=True)
        self.live_action.toggled.connect(self.toggle_live_dc)
        simulation.addAction(self.live_action)
        self.action(edit,"Voltage label appearance…","",self.edit_voltage_labels)
        from .desktop04 import install
        install(self,view,edit,simulation,history_layout)
        self.output_dock = self.dock("Simulation output", self.tabs, Qt.DockWidgetArea.BottomDockWidgetArea)
        view.addSeparator()
        for panel in (self.library_dock, self.properties_dock, self.component_dock, self.marker_dock, self.bias_dock, self.output_dock):
            view.addAction(panel.toggleViewAction())
            panel.hide()
        from PyQt6.QtWidgets import QStyle
        for button, icon in (
            (import_library, QStyle.StandardPixmap.SP_DialogOpenButton),
            (self.apply, QStyle.StandardPixmap.SP_DialogApplyButton),
            (self.source_editor, QStyle.StandardPixmap.SP_FileDialogDetailedView),
            (labels, QStyle.StandardPixmap.SP_DialogResetButton),
            (self.voltage_style_button, QStyle.StandardPixmap.SP_FileDialogContentsView),
        ):
            button.setIcon(self.style().standardIcon(icon))
        self.workspace_ribbon = None
        self.workbench_tools = None
        if not editorial_only:
            self.install_workspace_ribbon(view, tools, drawing_tools, edit, draw, analysis, simulation, markers)
            from .workbench_tools import WorkbenchTools
            self.workbench_tools = WorkbenchTools(self, view)
        self.coordinates = QLabel("X 0   Y 0")
        self.coordinates.setMinimumWidth(100)
        self.statusBar().addPermanentWidget(self.coordinates)
        self.select(None)
        self.refresh()
        self.set_mode("Select")
        self.canvas.setFocus()
        self.apply_theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        if editorial_only:
            self.restrict_to_schematic_editing(tools, edit, draw, view)

    def shortcut_reference(self):
        show_shortcut_reference(self)

    def show_settings(self, category=None):
        from .settings_dialog import SettingsDialog
        from .update_dialog import check_for_updates
        dialog = SettingsDialog(self, lambda: check_for_updates(self, VERSION), category=category)
        dialog.exec()
        dialog.deleteLater()

    def install_workspace_ribbon(self, view, tools, drawing_tools, *menus):
        from .workspace_ribbon import WorkspaceRibbon
        panel_docks = (self.library_dock, self.component_dock, self.properties_dock,
                       self.output_dock, self.session_tree.parentWidget())
        panels = {dock.windowTitle(): dock.toggleViewAction() for dock in panel_docks}
        actions = {}
        def collect(surface):
            for action in surface.actions():
                if not action.isSeparator() and action.text():
                    actions.setdefault(action.text().replace("&", ""), action)
                    if action.menu() is not None:
                        collect(action.menu())

        for surface in (tools, drawing_tools, view, *menus):
            collect(surface)
        ribbon = WorkspaceRibbon(self, actions, panels)
        self.workspace_ribbon = ribbon
        from .plugin_panel import refresh_ribbon

        refresh_ribbon(self)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, ribbon)
        toggle = self.ribbon_action = QAction("CAD ribbon workspace", self, checkable=True)
        view.addSeparator()
        view.addAction(toggle)

        def use_ribbon(enabled):
            ribbon.setVisible(enabled)
            tools.setVisible(not enabled)
            drawing_tools.setVisible(not enabled)
            self.theme_settings.setValue("cad_ribbon_workspace", enabled)
            self.canvas.setFocus()

        toggle.toggled.connect(use_ribbon)
        enabled = self.theme_settings.value("cad_ribbon_workspace", True, type=bool)
        toggle.setChecked(enabled)
        if not enabled:
            use_ribbon(False)

    def restrict_to_schematic_editing(self, tools, edit, draw, view):
        editorial = {
            edit: {"Undo", "Redo", "Rotate part", "Delete selection"},
            draw: {"Select", "Wire", "Junction", "Part…", "Text annotation…"},
            view: {"Canvas dots", "Fit schematic", "Reset zoom", self.library_dock.windowTitle(),
                   self.properties_dock.windowTitle(), self.component_dock.windowTitle()},
        }

        def hide_action(action):
            if action.menu():
                for child in action.menu().actions():
                    hide_action(child)
            action.setShortcut(QKeySequence())
            action.setEnabled(False)
            action.setVisible(False)

        for heading in self.menuBar().actions():
            menu = heading.menu()
            if menu not in editorial:
                hide_action(heading)
                continue
            for action in menu.actions():
                if action.text().replace("&", "") not in editorial[menu]:
                    hide_action(action)
        for action in tools.actions():
            if action.text() not in {"Rotate", "Fit schematic"}:
                hide_action(action)
        for dock in (self.marker_dock, self.bias_dock, self.output_dock):
            self.removeDockWidget(dock)
            dock.hide()
        self.bias_action.setChecked(False)
        self.flow_action.setChecked(False)


    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle("About CircuitBench")
        box.setText(f"CircuitBench {VERSION}")
        box.setInformativeText(
            "CircuitBench is a desktop schematic editor and circuit simulator. "
            "Draw circuits, run DC, AC, and transient analyses with ngspice, "
            "and inspect or export the results in CircuitBench Simulation.\n\n"
            "Developer: Tonmoy Paul\n"
            "Special thanks to arwidcool and the BetterSPICE contributors for workflow inspiration.\n"
            "Licensed under GPL-3.0-only.")
        project = box.addButton("GitHub project", QMessageBox.ButtonRole.ActionRole)
        reference = box.addButton("BetterSPICE", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is reference:
            QDesktopServices.openUrl(QUrl("https://github.com/arwidcool/BetterSPICE"))
        if box.clickedButton() is project:
            QDesktopServices.openUrl(QUrl("https://github.com/tonmoypaul2003/CircuitBench"))

    def set_theme(self, preference):
        options = {"System": Qt.ColorScheme.Unknown, "Light": Qt.ColorScheme.Light, "Dark": Qt.ColorScheme.Dark}
        if preference not in options:
            preference = "System"
        self.theme_preference = preference
        self.theme_settings.setValue("theme", preference)
        for action in self.theme_options.actions():
            action.setChecked(action.text() == preference)
        QApplication.styleHints().setColorScheme(options[preference])
        self.apply_theme()

    def choose_accent_color(self):
        saved = self.theme_settings.value("accent_color","#2774b2",type=str)
        chosen = QColorDialog.getColor(QColor(saved),self,"CircuitBench accent color")
        if chosen.isValid():
            self.theme_settings.setValue("accent_color",chosen.name())
            self.apply_theme()

    def reset_accent_color(self):
        self.theme_settings.remove("accent_color")
        self.apply_theme()

    @property
    def project(self):
        return self.engine.project

    @project.setter
    def project(self, project):
        self.engine.activate(project)

    def apply_theme(self):
        self.dark_theme = (self.theme_preference == "Dark" or
                           (self.theme_preference == "System"
                            and QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark))
        QApplication.instance().setProperty("circuitbenchDark", self.dark_theme)
        accent = self.theme_settings.value("accent_color","",type=str)
        apply_desktop_theme(self,self.dark_theme,accent)
        digital_canvas.update_waveforms(self)
        if self.selected is not None:
            self.inspector_symbol.setPixmap(self.canvas.symbol_thumbnail(self.selected))
        self.canvas.update()

    def eventFilter(self, watched, event):
        if watched is self.marker_list and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Delete:
            self.delete()
            return True
        return super().eventFilter(watched, event)

    def select_marker_item(self, item):
        self.set_mode("Select")
        self.select_marker(self.marker_list.row(item),
                           bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier))

    def select_marker(self, index, extend):
        selected = self.selected_markers ^ {index} if extend else {index}
        groups = (self.selected_parts, self.selected_wires, self.selected_junctions) if extend else (set(), set(), set())
        self.set_selection(*groups, markers=selected)

    def refresh_markers(self):
        self.marker_list.clear()
        for index, marker in enumerate(self.project.markers):
            label = (f"p({marker['ref']})" if marker.get("power") else f"I({marker['ref']}:{marker['pin']+1})" if marker["kind"] == "I" else
                     marker["kind"] + " " + " / ".join(f"{x},{y}" for x, y in marker["points"]))
            if marker.get("name"):
                label = f"{marker['name']} · {label}"
            unit = "W" if marker.get("power") else "A" if marker["kind"]=="I" else "V"
            self.marker_list.addItem(f"{index+1}. {label} ({unit})")
        self.highlight_markers()

    def highlight_markers(self):
        for index in range(self.marker_list.count()):
            self.marker_list.item(index).setSelected(index in self.selected_markers)

    def update_current_flow(self):
        current = self.readings if self.readings_revision == self.project.dump(include_label_styles=False) else None
        self.canvas.flow_currents = current["currents"] if self.flow_action.isChecked() and current else ()
        if (not pref("reduce_motion", False, self.theme_settings)
                and any(entry["value"] for entry in self.canvas.flow_currents)):
            if not self.flow_timer.isActive():
                self.flow_timer.start()
        else:
            self.flow_timer.stop()
        self.canvas.update()

    def refresh_readings(self, revision):
        self.active_readings = self.readings if revision == self.readings_revision else None
        self.update_current_flow()
        if self.live_action.isChecked() and revision == self.live_revision:
            self.active_readings = self.live_readings
        self.part_powers = {}

        self.voltage_style_button.setEnabled(bool(self.active_readings))
        selected = self.bias_list.selectedItems()
        previous = selected[0].data(Qt.ItemDataRole.UserRole) if selected else None
        self.bias_list.clear()
        self.reading_nets = connectivity(self.project)

        def add_reading(text, net, pin=None):
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, (net, pin))
            self.bias_list.addItem(item)
            if (net, pin) == previous:
                self.bias_list.setCurrentItem(item)

        if not self.active_readings:
            for net in sorted(set(self.reading_nets.values())):
                add_reading("Ground" if net=="0" else self.project.node_display_names.get(net,net),net)
            self.refresh_inspector_readings()
            return

        for node in self.active_readings["nodes"]:
            name = "Ground" if node["net"] == "0" else self.project.node_display_names.get(node["net"],node["net"])
            add_reading(f"{name}    {engineering(node['value'], 'V')}", node["net"])
        self.part_powers = {}
        volts = {n["net"]: n["value"] for n in self.active_readings["nodes"]}
        currents = self.active_readings["currents"]
        from collections import Counter
        measured = Counter(current["part"] for current in currents)
        for current in currents:
            part = self.project.parts[current["part"]]
            pin, value = current["pin"], current["value"]
            pins = part.pins()
            index = current["part"]
            if all(self.reading_nets[p] in volts for p in pins):
                potential = volts[self.reading_nets[pins[pin]]]
                if len(pins) == 2 and pin == 0:
                    self.part_powers[index] = value * (potential - volts[self.reading_nets[pins[1]]])
                elif measured[index] == len(pins):
                    self.part_powers[index] = self.part_powers.get(index, 0) + value * potential
            terminal = part.port_names[pin] if pin < len(part.port_names) else f"pin {pin+1}"
            direction = " into" if value > 0 else " out of" if value < 0 else ""
            point = part.pins()[pin]
            add_reading(f"{part.ref} · {terminal}    {engineering(abs(value), 'A')}{direction}",
                        self.reading_nets[point], point)

        self.refresh_inspector_readings()

    def refresh_inspector_readings(self):
        part = self.selected
        reading = self.active_readings
        lines = []
        summary = {}
        if part is not None and reading:
            index = next((i for i, item in enumerate(self.project.parts) if item is part), -1)
            voltages = {node["net"]: node["value"] for node in reading["nodes"]}
            currents = {item["pin"]: item["value"] for item in reading["currents"] if item["part"] == index}
            for pin, point in enumerate(part.pins()):
                net = self.reading_nets.get(point)
                if net not in voltages:
                    continue
                label = part.port_names[pin] if pin < len(part.port_names) else f"Pin {pin + 1}"
                voltage = engineering(voltages[net], "V")
                lines.append(f"{label} · {net}    {voltage}")
                if pin in currents:
                    lines[-1] += f"    {engineering(currents[pin], 'A')}"
            pins = [self.reading_nets.get(point) for point in part.pins()]
            if len(pins) == 2 and all(net in voltages for net in pins):
                summary["Voltage"] = engineering(voltages[pins[0]] - voltages[pins[1]], "V")
            if 0 in currents:
                summary["Current"] = engineering(currents[0], "A")
            if index in self.part_powers:
                summary["Power"] = engineering(self.part_powers[index], "W")
        for key, label in self.inspector_metric_values.items():
            label.setText(summary.get(key, "—"))
        self.inspector_metrics.setVisible(bool(summary))
        self.inspector_no_readings.setVisible(not lines)
        self.inspector_readings.setText("\n".join(lines))
        self.reading_section.setVisible(bool(lines))
        self.inspector_readings.setVisible(bool(lines))

    def toggle_live_dc(self, enabled):
        self.live_timer.stop()
        self.live_revision = None
        self.live_readings = None
        if not enabled:
            self.stop_live_dc()
            self.inspector_status.clear()
        self.refresh()

    def stop_live_dc(self):
        if self.live_job is not None:
            process, folder, _, _ = self.live_job
            self.live_job = None
            if process.isRunning():
                process.kill()
                process.wait()
            process.deleteLater()
            folder.cleanup()

    def start_live_dc(self):
        if not self.live_action.isChecked() or self.process is not None:
            return
        revision = self.project.dump(include_label_styles=False)
        self.stop_live_dc()
        self.live_revision = revision
        self.live_readings = None
        folder = None
        try:
            if not self.solver:
                raise ValueError("Choose an ngspice executable to enable Live DC.")
            snapshot = Project.load(revision)
            if not any(part.kind == "G" for part in snapshot.parts):
                raise ValueError("Add a ground to preview DC readings.")
            if not any(part.kind in "VI" for part in snapshot.parts):
                raise ValueError("Add an independent source to preview DC readings.")
            snapshot.profiles[snapshot.active] = Profile("OP")
            prepared = prepare(snapshot, capture_bias=True)
            folder = tempfile.TemporaryDirectory(prefix="circuitbench-live-")
            prepared.write(Path(folder.name))
        except (OSError, ValueError) as error:
            if folder is not None:
                folder.cleanup()
            self.inspector_status.setText(f"Live DC · {error}")
            return
        process = SimulationWorker(self.solver, Path(folder.name), self)
        self.live_job = process, folder, revision, prepared.bias
        process.finished.connect(lambda: self.finish_live_dc(process, process.code))
        QTimer.singleShot(5000, lambda: self.expire_live_dc(process))
        self.inspector_status.setText("Live DC · Solving…")
        process.start()

    def expire_live_dc(self, process):
        if self.live_job and self.live_job[0] is process:
            self.stop_live_dc()
            self.inspector_status.setText("Live DC · Preview timed out. Use Run for the full analysis.")

    def finish_live_dc(self, process, code):
        if self.live_job is None or self.live_job[0] is not process:
            return
        _, folder, revision, metadata = self.live_job
        try:
            if not self.live_action.isChecked() or revision != self.project.dump(include_label_styles=False):
                return
            if code != 0:
                raise ValueError("ngspice did not complete the preview.")
            plot = load_plot(Path(folder.name) / "result.raw")
            if not plot.rows:
                raise ValueError("The preview returned no samples.")
            self.live_readings = bias_readings(plot, metadata)
            self.inspector_status.setText("Live DC · Blue positive, purple negative, grey near zero")
        except (OSError, ValueError):
            self.inspector_status.setText("Live DC · No operating point. Use Run to inspect engine diagnostics.")
        finally:
            self.stop_live_dc()
        self.refresh_readings(revision)
        self.canvas.update()

    def edit_voltage_labels(self):
        if not self.active_readings:
            return
        settings = self.project.voltage_labels
        dialog = QDialog(self)
        dialog.setWindowTitle("Voltage label appearance")
        form = QFormLayout(dialog)
        target = QComboBox()
        target.addItem("Default for all nodes", "*")
        for node in self.active_readings["nodes"]:
            target.addItem("Ground" if node["net"] == "0" else node["net"], node["net"])
        form.addRow("Apply to", target)
        inherit = QCheckBox("Use default for this node")
        form.addRow(inherit)
        automatic = QCheckBox("Use theme color")
        color_button = QPushButton()
        form.addRow(automatic, color_button)
        size, horizontal, vertical = QSpinBox(), QSpinBox(), QSpinBox()
        for spin, title, low, high in ((size, "Text size", 8, 48),
                                       (horizontal, "Horizontal offset", -500, 500),
                                       (vertical, "Vertical offset", -500, 500)):
            spin.setRange(low, high)
            spin.setSuffix(" px")
            form.addRow(title, spin)
        help_text = QLabel("Positive offsets move the label right and down.")
        form.addRow(help_text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        color = self.canvas.ink("#0f766e")

        def update_controls():
            custom = not inherit.isChecked()
            for widget in (automatic, size, horizontal, vertical):
                widget.setEnabled(custom)
            color_button.setEnabled(custom and not automatic.isChecked())
            color_button.setText(color.name())

        def choose_color():
            nonlocal color
            chosen = QColorDialog.getColor(color, dialog, "Voltage label color")
            if chosen.isValid():
                color = chosen
                automatic.setChecked(False)
                update_controls()

        def load_style():
            nonlocal color
            key = target.currentData()
            style = settings.get(key, settings.get("*", {"color": None, "size": 12, "x": 0, "y": 0}))
            color = QColor(style["color"]) if style["color"] else self.canvas.ink("#0f766e")
            inherit.setVisible(key != "*")
            inherit.setChecked(key != "*" and key not in settings)
            automatic.setChecked(style["color"] is None)
            size.setValue(style["size"])
            horizontal.setValue(style["x"])
            vertical.setValue(style["y"])
            update_controls()

        target.currentIndexChanged.connect(load_style)
        inherit.toggled.connect(update_controls)
        automatic.toggled.connect(update_controls)
        color_button.clicked.connect(choose_color)
        load_style()
        if dialog.exec():
            key = target.currentData()
            style = (None if inherit.isChecked() else
                     {"color": None if automatic.isChecked() else color.name(), "size": size.value(),
                      "x": horizontal.value(), "y": vertical.value()})
            if style != settings.get(key):
                self.checkpoint()
                if style is None:
                    settings.pop(key, None)
                else:
                    settings[key] = style
                self.refresh()

    def action(self, menu, title, key, callback):
        action = QAction(title, self)
        from PyQt6.QtWidgets import QStyle
        icons = {"Run":"SP_MediaPlay","Cancel run":"SP_MediaStop","Open…":"SP_DialogOpenButton",
                 "Save":"SP_DialogSaveButton","New":"SP_FileIcon","Analysis setup…":"SP_FileDialogDetailedView",
                 "Select":"SP_ArrowUp","Wire":"SP_ArrowRight","Junction":"SP_DialogApplyButton",
                 "Part…":"SP_FileDialogNewFolder","Ground":"SP_ArrowDown","Label":"SP_FileDialogInfoView",
                 "Rotate":"SP_BrowserReload","Fit schematic":"SP_TitleBarMaxButton","Netlist":"SP_FileDialogListView",
                 "Show schematic readings":"SP_FileDialogContentsView","Undo":"SP_ArrowBack","Redo":"SP_ArrowForward",
                 "Save as…":"SP_DialogSaveButton","Delete selection":"SP_TrashIcon",
                 "Session History…":"SP_DirIcon","Show plot":"SP_ComputerIcon"}
        if title in icons:
            action.setIcon(self.style().standardIcon(getattr(QStyle.StandardPixmap,icons[title])))
            action.setIconVisibleInMenu(True)
        if key in SCHEMATIC_KEYS:
            from .preferences import preferences
            from .settings_pages import shortcut_keys

            spec = SCHEMATIC_KEYS[key]
            apply_shortcuts(action, (spec[0], shortcut_keys("Schematic", key, spec[1], preferences())))
        elif key:
            action.setShortcut(key)
            action.setAutoRepeat(False)
        # Single-letter, Space and Escape commands apply to schematic editing.
        if key in ("cut", "copy", "paste", "duplicate", "fit", "ground", "label", "voltage", "analysis", "run", "annotation",
                   "F", "R", "P", "W", "J", "Del"):
            self.canvas.addAction(action)
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            if key in ("run", "voltage"):
                shortcuts = action.shortcuts()
                action.setShortcuts(shortcuts[:1])
                alias = QAction(self)
                alias.setShortcuts(shortcuts[1:])
                alias.setAutoRepeat(False)
                alias.triggered.connect(action.trigger)
                action.changed.connect(lambda: alias.setEnabled(action.isEnabled() and action.isVisible()))
                self.addAction(alias)
        action.triggered.connect(lambda checked=False: callback())
        menu.addAction(action)
        return action

    def dock(self, name, content, area):
        dock = QDockWidget(name, self)
        dock.setObjectName(name.replace(" ", "_").lower())
        dock.setWidget(content)
        self.addDockWidget(area, dock)
        return dock

    def filter_library(self, query):
        self.library.clear()
        query = query.casefold()
        if self.category.currentIndex() in (0, 1):
            for kind, (name, _) in SYMBOLS.items():
                if kind not in ("X","Q","M","J","S","DL") and query in name.casefold():
                    item = QListWidgetItem(name)
                    item.setData(Qt.ItemDataRole.UserRole, (kind, None, None))
                    self.library.addItem(item)
            source_parts = [("V", "AC voltage source (Vphase)", "AC"),
                            ("I", "AC current source (Iphase)", "AC")]
            for kind in ("V", "I"):
                source_parts.extend((kind, f"{kind}{name.lower()} · {label}", name)
                                    for name, label in (("SIN", "Sine"), ("PULSE", "Pulse"),
                                                        ("PWL", "Piecewise linear"), ("EXP", "Exponential")))
            for kind, title, mode in source_parts:
                if query in title.casefold():
                    item = QListWidgetItem(title)
                    item.setData(Qt.ItemDataRole.UserRole, (kind, None, SOURCE_DEFAULTS[mode]))
                    self.library.addItem(item)
        if self.category.currentIndex() in (0, 2):
            for entry in self.catalog:
                if query in f"{entry.name} {entry.description}".casefold():
                    item = QListWidgetItem(f"{entry.name}  ·  Qucs-S diode")
                    item.setToolTip(entry.description)
                    item.setData(Qt.ItemDataRole.UserRole, ("D", entry, None))
                    self.library.addItem(item)
        if self.category.currentIndex() in (0, 3):
            if query in "empty subcircuit reusable schematic":
                item = QListWidgetItem("Empty SubCircuit")
                item.setData(Qt.ItemDataRole.UserRole, ("X",None,"@empty"))
                self.library.addItem(item)
            subcircuits = self.project.subcircuits.copy()
            if self.bundled_opamp:
                subcircuits.setdefault("OP07", self.bundled_opamp)
            for name, model in subcircuits.items():
                opamp = name == "OP07" and model == self.bundled_opamp
                title = "OpAmp · OP07" if opamp else f"{name}  ·  {len(model['ports'])} ports"
                keywords = title + (" op amp operational amplifier" if opamp else "")
                if query in keywords.casefold():
                    item = QListWidgetItem(title)
                    item.setToolTip("IN+, IN−, V+, V−, OUT" if opamp else ", ".join(model["ports"]))
                    item.setData(Qt.ItemDataRole.UserRole, ("X", None, name))
                    self.library.addItem(item)
        if self.category.currentIndex() in (0, 1, 4):
            for name, model in sorted(self.project.device_models.items()):
                if self.category.currentIndex() == 1 and name not in GENERIC_MODELS:
                    continue
                kind, ports = MODEL_PORTS[model["type"]]
                family = SYMBOLS[kind][0]
                title = f"{name.removeprefix('GENERIC_')}  ·  {family} ({model['type']})" if name in GENERIC_MODELS else (
                    f"{name}  ·  {family} ({model['type']})")
                if query in title.casefold():
                    item = QListWidgetItem(title)
                    item.setToolTip(", ".join(ports))
                    item.setData(Qt.ItemDataRole.UserRole, (kind, None, name))
                    self.library.addItem(item)
        category = self.category.currentText()
        for group, parts in DIGITAL_GROUPS.items():
            if self.category.currentIndex() == 0 or category == group:
                for kind, title in parts.items():
                    if query in f"{kind} {title}".casefold():
                        item = QListWidgetItem(title)
                        item.setData(Qt.ItemDataRole.UserRole, ("DL",None,kind))
                        self.library.addItem(item)
        if self.category.currentIndex() == 0 or category == "Digital · Verilog":
            for name, model in self.project.digital_models.items():
                if query in name.casefold():
                    item = QListWidgetItem(f"{name} · Verilog")
                    item.setToolTip(", ".join(pin["name"] for pin in model["pins"]))
                    item.setData(Qt.ItemDataRole.UserRole, ("DL",None,"@"+name))
                    self.library.addItem(item)
        self.library.setCurrentRow(0)

    def focus_library(self):
        self.library_dock.show()
        self.search.setFocus()
        self.search.selectAll()

    def choose_first_part(self):
        item = self.library.currentItem()
        if item is not None:
            self.choose_part(item)

    def choose_part(self, item):
        kind, model, value = item.data(Qt.ItemDataRole.UserRole)
        if value=="@empty":
            hierarchy_editor.create(self)
            return
        self.set_mode(kind)
        self.placement_model = model
        self.placement_value = value
        if model is not None:
            self.statusBar().showMessage(f"Click the canvas to place {model.name} · Esc to stop")
        elif value is not None:
            self.statusBar().showMessage(f"Click the canvas to place an {item.text()} · Esc to stop")
        self.canvas.setFocus()

    def focus_digital_library(self):
        self.category.setCurrentText("Digital · Gates")
        self.focus_library()

    def digital_placement(self, part):
        from copy import deepcopy
        choice = self.placement_value or "AND"
        if choice.startswith("@"):
            part.value = "HDL"
            part.digital = deepcopy(self.project.digital_models[choice[1:]])
        else:
            part.value = choice
        part.port_names, part.port_sides = pinout(part.value,part.digital)
        return part

    def build_reusable_subcircuit(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose the source schematic",
                                             str(self.path or ""), "CircuitBench schematic (*.cwb)")
        if name:
            saved = SubcircuitDesigner.open_file(self, Path(name))
            if saved is not None:
                self.statusBar().showMessage(f"Saved reusable subcircuit to {saved.name}", 6500)

    def import_reusable_subcircuit(self):
        names, _ = QFileDialog.getOpenFileNames(self, "Import CircuitBench subcircuits",
                                               filter="CircuitBench schematic (*.cwb)")
        if names:
            self.show_library_import([Path(name) for name in names])

    def open_library(self):
        names, _ = QFileDialog.getOpenFileNames(
            self, "Import model libraries", folder("model_folder", self.theme_settings),
            filter="Model libraries (*.cwb *.lib *.mod *.cir *.sp *.spi *.sub *.txt);;All files (*)")
        if not names:
            return
        self.show_library_import([Path(name) for name in names])

    def import_starter_pack(self):
        root = RUNTIME / "models" / "basic_models"
        paths = [root / path for path in (
            "bipolar/BC546.lib", "bipolar/BC556.lib", "JFet/2SJ74.mod", "JFet/2SK170.mod",
            "MOS power/IRFP240_NVDMOS.mod", "MOS power/IRFP9240_PVDMOS.mod",
            "OpAmps/generic_opamp.lib", "OpAmps/Op07.mod",
        )]
        if not all(path.is_file() for path in paths):
            self.error("The local starter pack is missing. See fetch-ngspice-models.ps1 in the app folder, "
                       "or use Draw → Browse ngspice starter pack and import selected files.")
            return
        self.show_library_import(paths)

    def import_bundled_diodes(self):
        self.show_library_import([RUNTIME / "models" / "qucs-diodes.lib"])

    def show_library_import(self, paths):
        count, issues = self.import_library_files(paths)
        self.category.setCurrentIndex(0)
        self.search.clear()
        self.refresh()
        self.focus_library()
        if issues:
            self.error("\n".join([f"Imported {count} new definitions.", *issues]))
        else:
            self.statusBar().showMessage(f"Imported {count} new definitions from {len(paths)} files", 6000)

    def import_library_files(self, paths):
        models, subcircuits, issues = {}, {}, []
        count = 0
        for path in paths:
            try:
                if path.suffix.lower() == ".cwb":
                    name, entry = reusable_subcircuit(Project.load(path.read_text(encoding="utf-8-sig")))
                    before = subcircuits.get(name, self.project.subcircuits.get(name))
                    if before is None:
                        subcircuits[name] = entry
                    elif before != entry:
                        issues.append(f"{path.name}: a different definition of {name} is already loaded")
                    continue
                with path.open(encoding="utf-8-sig", errors="replace") as file:
                    qucs = file.read(256).lstrip().startswith("<Qucs Library")
                if qucs:
                    for entry in import_diodes(path, number):
                        if entry not in self.catalog:
                            self.catalog.append(entry)
                            count += 1
                    continue
                imported_models, imported_subcircuits, skipped = read_library(path, number)
                issues.extend(f"{path.name}: {message}" for message in skipped)
                for source, existing, pending in ((imported_models, self.project.device_models, models),
                                                   (imported_subcircuits, self.project.subcircuits, subcircuits)):
                    for name, entry in source.items():
                        before = pending.get(name, existing.get(name))
                        if (source is imported_models
                                and (name in self.project.diode_models or name in self.project.qucs_models)):
                            issues.append(f"{path.name}: model name {name} is already in use")
                        elif before is None:
                            pending[name] = entry
                        elif before != entry:
                            issues.append(f"{path.name}: a different definition of {name} is already loaded")
            except (OSError, ValueError, KeyError, TypeError) as error:
                issues.append(f"{path.name}: {error}")
        if models or subcircuits:
            self.checkpoint()
            self.project.device_models.update(models)
            self.project.subcircuits.update(subcircuits)
        self.filter_library(self.search.text())
        return count+len(models)+len(subcircuits), issues

    def drop_part(self, point):
        project = self.project
        touching = [(index, wire) for index, wire in enumerate(project.wires) if on_wire(point, wire)]
        splice = None
        if touching and self.mode in ("R", "C", "L", "V", "I", "D"):
            index, wire = touching[0]
            vertical = wire[0][0] == wire[1][0]
            dx, dy = (0, 2) if vertical else (2, 0)
            pins = (point[0]-dx, point[1]-dy), (point[0]+dx, point[1]+dy)
            anchors = {pin for part in project.parts for pin in part.pins()}
            anchors.update(project.junctions)
            anchors.update(end for i, segment in enumerate(project.wires) if i != index for end in segment)
            anchors.update(tuple(p) for marker in project.markers if marker["kind"] != "I" for p in marker["points"])
            if (len(touching) != 1 or any(not on_wire(pin, wire) for pin in pins)
                    or any(on_wire(anchor, pins) and anchor not in pins for anchor in anchors)):
                self.statusBar().showMessage("Drop onto a clear wire segment with room for both pins.", 5000)
                return False
            endpoints = sorted(wire)
            segments = [(a, b) for a, b in zip(endpoints, pins) if a != b]
            splice = index, segments, int(vertical)
        self.place_part(point, splice)
        return True

    def placement_subcircuit(self):
        if self.placement_value == "OP07":
            return self.project.subcircuits.get("OP07", self.bundled_opamp)
        return self.project.subcircuits.get(self.placement_value)

    def place_part(self, point, splice=None):
        label = None
        if self.mode == "N":
            from circuitbench.connectivity import normalized_label
            import re

            nodes = connectivity(self.project)
            try:
                current = marker_node(point, self.project, nodes)
            except ValueError:
                current = None
            used = set(nodes.values())
            index = 1
            while f"net{index}" in used:
                index += 1
            proposed = current if current and current != "0" else f"net{index}"
            label, accepted = QInputDialog.getText(
                self, "Place net label", f"Connected net: {current or 'new / unconnected'}\n"
                "Enter a name. Reusing a name joins those nets.", text=proposed)
            if not accepted:
                return
            label = normalized_label(label.strip())
            if not re.fullmatch(r"[a-z_][a-z0-9_+-]*", label):
                self.error("Use a letter or underscore followed by letters, digits, _, + or -.")
                return
            if label in used and label != current:
                response = QMessageBox.question(self, "Connect named nets",
                    f"Connect this location electrically to existing net {label}?")
                if response != QMessageBox.StandardButton.Yes:
                    return
        self.checkpoint()
        self.project.add(self.mode, point)
        part = self.project.parts[-1]
        if label is not None:
            part.value = label
        elif part.kind == "DL":
            self.digital_placement(part)
        elif self.placement_model is not None:
            part.value = self.project.register_qucs_diode(self.placement_model)
        elif self.placement_value is not None:
            part.value = self.placement_value
            if part.kind == "X":
                model = self.placement_subcircuit()
                self.project.subcircuits.setdefault(part.value, model)
                part.port_names = model["ports"].copy()
                part.port_sides = model.get("sides", []).copy()
                part.opamp_symbol = part.is_op07() and not part.port_sides
            elif part.kind in "QMJS":
                model = self.project.device_models[part.value]
                part.port_names = list(MODEL_PORTS[model["type"]][1])
        if splice:
            index, segments, part.rotation = splice
            self.project.wires[index:index+1] = segments
        self.select(part)
        self.refresh()

    def refresh_components(self):
        with QSignalBlocker(self.component_list):
            self.component_list.clear()
            for index,part in enumerate(self.project.parts):
                if part.kind in "GN":
                    continue
                item = QListWidgetItem(f"{part.ref}  ·  {part.value or SYMBOLS[part.kind][0]}")
                item.setData(Qt.ItemDataRole.UserRole,index)
                item.setToolTip(f"{SYMBOLS[part.kind][0]} at ({part.x}, {part.y})")
                self.component_list.addItem(item)
                if part is self.selected:
                    self.component_list.setCurrentItem(item)
        if not any(part is self.component_highlight for part in self.project.parts):
            self.component_highlight = None

    def inspect_component(self, item, previous):
        if item is None:
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        if index >= len(self.project.parts):
            return
        part = self.project.parts[index]
        self.select(part)
        self.bias_list.clearSelection()
        self.component_highlight = part
        self.properties_dock.show()
        center = self.canvas.origin() + QPointF(part.x,part.y)*self.canvas.cell
        if not self.canvas.rect().adjusted(30,30,-30,-30).contains(center.toPoint()):
            self.canvas.offset = -QPointF(part.x,part.y)*self.canvas.cell
        self.canvas.update()

    def refresh(self):
        live_session = getattr(self,"canvas_digital_session",None)
        if live_session is not None and self.project.dump()!=live_session.snapshot:
            self.digital_controls.close()
        self.refresh_components()
        self.filter_library(self.search.text())
        if getattr(self,"digital_revision",None) and self.project.dump()!=self.digital_revision:
            self.digital_values = {}
        if ((self.mode == "X" and self.placement_subcircuit() is None)
                or (self.mode=="DL" and (self.placement_value or "").startswith("@")
                    and self.placement_value[1:] not in self.project.digital_models)
                or (self.mode in ("Q", "M", "J", "S") and self.placement_value not in self.project.device_models)):
            self.set_mode("Select")
        enabled = self.project.analysis_plan.get("enabled",[self.project.active]).copy()
        if self.project.analysis_plan.get("parametric"):
            enabled.append("Parametric Sweep")
        self.profiles.setText("Analysis: " + ", ".join(enabled))
        if self.workspace_ribbon is not None:
            self.workspace_ribbon.set_analysis(self.profiles.text())
        revision = self.project.dump()
        self.refresh_markers()
        simulation_revision = self.project.dump(include_label_styles=False)
        self.refresh_readings(simulation_revision)
        if self.live_action.isChecked() and self.live_revision != simulation_revision:
            self.live_timer.start()
            self.inspector_status.setText("Live DC · Waiting for edits…")
        title = self.path.stem if self.path else "Untitled"
        self.setWindowTitle(f"{title}{' *' if revision != self.saved else ''} — CircuitBench")
        for index in range(self.plot_pages.count()):
            page = self.plot_pages.widget(index)
            suffix = "" if page.revision == simulation_revision else " · other revision"
            self.plot_pages.setTabText(index, page.title + suffix)
        self.canvas.update()
        self.sync_netlist()

    def cancel_placement(self):
        self.canvas.finish_annotation(save=False)
        self.canvas.drag = None
        self.canvas.label_drag = None
        self.canvas.move_preview = None
        self.set_mode("Select")
        self.canvas.setFocus()

    def set_mode(self, mode):
        self.mode = mode
        self.placement_model = None
        self.placement_value = None
        self.marker_start = None
        for key, action in self.mode_actions.items():
            action.setChecked(key == mode)
        self.canvas.begin = None
        if mode in SYMBOLS or mode in ("Text", "Engineering"):
            self.canvas.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.canvas.unsetCursor()
        messages = {"Engineering": "Click to place the annotation. Escape cancels.", "Text": "Click the schematic and type. Enter to keep it, Escape to cancel.",
                    "Select": "Drag empty space to box-select · Shift-drag extends · drag a selection to move",
                    "Mark V": "Click a wire or pin to mark its voltage relative to ground",
                    "Mark VD": "Click the positive wire or pin, then the negative wire or pin",
                    "Mark P": "Click a two-terminal component to measure power",
                    "Mark I": "Click a component pin to measure current into it",
                    "Wire": "Click two endpoints to route a wire · Esc to stop",
                    "Junction": "Click an intersection to connect the wires"}
        self.statusBar().showMessage(messages[mode] if mode in messages
                                     else f"Click the canvas to place {SYMBOLS[mode][0].lower()}")
        self.canvas.update()

    def reset_view(self):
        self.canvas.offset = QPointF()
        self.canvas.cell = float(pref("canvas_cell", 18, self.theme_settings))
        self.canvas.update()

    def fit_view(self):
        points = [pin for part in self.project.parts for pin in part.pins()]
        points.extend(point for wire in self.project.wires for point in wire)
        points.extend(tuple(note[:2]) for note in self.project.annotations)
        for note in self.project.annotations:
            if len(note) > 3 and note[3].get("engineering"):
                dx, dy = note[3]["span"]
                points.append((note[0]+dx, note[1]+dy))
        if not points:
            self.reset_view()
            return
        xs, ys = zip(*points)
        view = self.canvas
        view.cell = min(55., max(2., min(view.width() / (max(xs)-min(xs)+5),
                                          view.height() / (max(ys)-min(ys)+5))))
        view.offset = -QPointF((min(xs)+max(xs))/2, (min(ys)+max(ys))/2) * view.cell
        view.update()

    def select(self, part, wire=None):
        parts = {i for i, item in enumerate(self.project.parts) if item is part}
        self.set_selection(parts, {wire} if wire is not None else set(), set())

    def set_selection(self, parts, wires, junctions, *, markers=None):
        self.canvas.annotation_index = None
        self.selected_markers = markers if markers is not None else set()
        self.highlight_markers()
        self.selected_parts, self.selected_wires, self.selected_junctions = parts, wires, junctions
        count = len(parts)+len(wires)+len(junctions)+len(self.selected_markers)
        part = self.project.parts[next(iter(parts))] if count == 1 and parts else None
        self.selected = part
        self.inspector_validation.hide()
        self.update_inspector_heading()
        self.inspector_symbol.setVisible(part is not None)
        if part is not None:
            self.inspector_symbol.setPixmap(self.canvas.symbol_thumbnail(part))
        self.inspector_rotate.setEnabled(bool(part and part.kind != "G"))
        self.refresh_inspector_readings()
        if part is not self.component_highlight:
            self.component_highlight = None
        with QSignalBlocker(self.component_list):
            item = next((self.component_list.item(row) for row in range(self.component_list.count())
                         if count==1 and parts and self.component_list.item(row).data(Qt.ItemDataRole.UserRole) in parts),None)
            self.component_list.setCurrentItem(item)
        self.ref.setText(part.ref if part else "")
        self.value.setText(part.value if part else "")
        captions = {"R": "Resistance (Ω)", "C": "Capacitance (F)", "L": "Inductance (H)",
                    "V": "Source expression", "I": "Source expression", "D": "Diode model",
                    "N": "Net name", "X": "Subcircuit", "E":"Voltage gain", "U":"Transconductance (S)",
                    "F":"Sense source and gain", "H":"Sense source and gain (Ω)", "B":"V= or I= expression",
                    "Y":"Gate, output high, input thresholds, delay",
                    "Z":"Output high, input thresholds, delay", **dict.fromkeys("QMJS", "Device model")}
        self.value_caption.setText(captions.get(part.kind, "Value") if part else "Value")
        self.value.setVisible(bool(part and part.kind != "G"))
        self.value_caption.setVisible(bool(part and part.kind != "G"))
        is_source = bool(part and part.kind in "VI")
        self.source_editor.setVisible(is_source)
        self.digital_parameters.setVisible(bool(part and part.kind=="DL"))
        self.parameter_section.setVisible(part is not None)
        if self.source_form is not None:
            self.source_panel_layout.removeWidget(self.source_form)
            self.source_form.hide()
            self.source_form.deleteLater()
            self.source_form = None
        if is_source:
            self.source_form = QWidget()
            self.source_panel_layout.addWidget(self.source_form)
            self.build_source_form(self.source_form, part)
        self.source_panel.setVisible(is_source)
        self.hint.setText("Model: " + part.value if part and part.kind == "X" else
                          f"{count} items selected" if count > 1 else "")
        self.ref.setEnabled(part is not None)
        self.value.setEnabled(part is not None and part.kind not in ("DL","G","X","Q","M","J","S"))
        self.apply.setEnabled(part is not None)
        self.apply.setVisible(not is_source)
        self.value.setVisible(bool(part and part.kind != "G" and not is_source))
        self.value_caption.setVisible(bool(part and part.kind != "G" and not is_source))
        if len(wires) == 1 and count == 1 and self.plot_window.isVisible():
            first, last = self.project.wires[next(iter(wires))]
            net = self.reading_nets.get(first) or self.reading_nets.get(last)
            if net:
                self.reveal_net_trace(net)
        self.canvas.update()

    def update_inspector_heading(self):
        part = self.selected
        count = sum(map(len, (self.selected_parts, self.selected_wires,
                              self.selected_junctions, self.selected_markers)))
        note = getattr(self.canvas, "annotation_index", None) is not None
        self.inspector_title.setText(
            f"{part.ref} · {DIGITAL_NAMES.get(part.value,part.digital.get('top',part.value)) if part.kind=='DL' else SYMBOLS[part.kind][0]}" if part else
            "Text annotation" if note else "Marker" if count == 1 and self.selected_markers else
            "Wire" if count == 1 and self.selected_wires else
            "Junction" if count == 1 and self.selected_junctions else
            f"{count} items selected" if count else "No selection")
        self.inspector_tabs.setTabEnabled(1, part is not None)
        if part is None:
            self.inspector_tabs.setCurrentIndex(0)
        self.inspector_hint.setVisible(not (count or note))
        self.appearance_section.setVisible(bool(part or note or self.selected_markers))

    def schematic_context_menu(self, point, position):
        canvas = self.canvas
        canvas.annotation_index = None
        marker = canvas.marker_hit(position)
        hit = canvas.selection_hit(point)
        nets = self.reading_nets
        net = nets.get(point)
        if net is None:
            try:
                net = marker_node(point, self.project, nets)
            except ValueError:
                pass
        if marker is None:
            selected = (self.selected_parts, self.selected_wires, self.selected_junctions)
            if not any(found & current for found, current in zip(hit, selected)):
                self.set_selection(*hit)
        else:
            self.select_marker(marker, False)
        part = self.selected
        menu = QMenu(canvas)

        def action(title, callback, shortcut=None):
            item = menu.addAction(title)
            icon = icons.get(title)
            if icon:
                item.setIcon(self.style().standardIcon(getattr(QStyle.StandardPixmap, icon)))
            if shortcut:
                item.setShortcut(QKeySequence(shortcut))
            item.triggered.connect(lambda _: callback())
            return item

        from PyQt6.QtWidgets import QStyle
        icons = {
            "Properties": "SP_FileDialogDetailedView", "Edit value…": "SP_FileDialogDetailedView", "Copy node name": "SP_FileIcon",
            "Delete selection": "SP_TrashIcon", "Fit schematic": "SP_TitleBarMaxButton",
            "Show node in Readings": "SP_FileDialogContentsView",
            "Open source schematic": "SP_DialogOpenButton",
        }
        simulated = self.run_action.isVisible()
        if part is not None:
            action(f"Copy {part.ref} reference", lambda: QApplication.clipboard().setText(part.ref))
            title = "Edit value…" if part.kind not in "GXQMJSVI" else "Properties"
            action(title, self.edit_selection, "Alt+Return")
            action("Appearance and labels…", self.edit_label_appearance)
            if part.kind == "X" or part.kind == "DL":
                from .diagrams import pinout_sheet

                action("Pinout diagram…", lambda: pinout_sheet(self, part))
            if part.kind=="DL":
                action("Digital parameters…", lambda: digital_canvas.edit_part(self,part))
                if part.value=="INPUT":
                    action("Toggle logic input", lambda: digital_canvas.toggle(self,part))
            if part.kind in "VI":
                action("Source parameters…", self.edit_source)
            if part.kind == "X" and "source" in self.project.subcircuits.get(part.value, {}):
                from .studies import inspect_selected
                action("Open source schematic", lambda: inspect_selected(self))
            if part.kind != "G":
                rotate = action("Rotate", self.rotate, "R")
                rotate.setEnabled(part.kind=="DL" or not any(on_wire(pin, wire) for pin in part.pins() for wire in self.project.wires))
            if simulated and part.kind not in ("G","N","Y","Z","DL") and point not in part.pins():
                action("Place current marker", lambda: self.set_mode("Mark I"))
            if simulated and part.kind not in ("G","N","Y","Z","DL") and len(part.pins()) == 2:
                action("Add power marker", lambda: self.add_marker((part.x, part.y), "P", part=part))
        elif marker is not None:
            action("Marker properties…", self.edit_label_appearance, "Alt+Return")
        tools = self.workbench_tools
        if (tools and len(self.selected_parts) >= 2
                and not (self.selected_wires or self.selected_junctions or self.selected_markers)):
            action("Align horizontally", lambda: tools.arrange("align"))
            action("Distribute horizontally", lambda: tools.arrange("distribute")).setEnabled(
                len(self.selected_parts) >= 3
            )
        if marker is None and net is not None:
            if not menu.isEmpty():
                menu.addSeparator()
            from .diagrams import signal_path

            action("Signal path diagram…", lambda: signal_path(self, net))
            action("Select net wiring", lambda: self.select_net_wiring(net))
            action("Copy node name", lambda: QApplication.clipboard().setText(net))
            action("Show node in Readings", lambda: self.show_node_reading(net)).setEnabled(simulated)
            if simulated:
                action("Reveal waveform trace", lambda: self.reveal_net_trace(net, show=True))
            if net != "0":
                action("Rename net…", lambda: self.rename_schematic_net(point, net))
                action("Edit node display name…", lambda: self.edit_net_display_name(net))
            if simulated:
                action("Add voltage marker", lambda: self.add_marker(point, "V"))
                action("Start differential voltage marker", lambda: self.start_differential_at(point))
                if any(point in item.pins() for item in self.project.parts if item.kind not in "GNYZ"):
                    action("Add current marker…", lambda: self.add_marker(point, "I"))
            if point not in self.project.junctions and any(on_wire(point, wire) for wire in self.project.wires):
                action("Add junction", lambda: self.add_context_junction(point))
        if any(hit) or marker is not None:
            if not menu.isEmpty():
                menu.addSeparator()
            for key in ("cut", "copy", "duplicate"):
                menu.addAction(self.clip_actions[key])
            action("Delete selection", self.delete, "Delete")
        elif menu.isEmpty():
            action("Fit schematic", self.fit_view)
        if getattr(QApplication.instance(), "schematic_clipboard", None):
            menu.addAction(self.clip_actions["paste"])
        return menu

    def highlight_plot_trace(self, name):
        import re
        match = re.fullmatch(r"([vip])\(([^(),]+)\)(?: \[.*\])?", name, re.IGNORECASE)
        if not match:
            return
        kind, target = match.groups()
        self.probed_net = target.casefold() if kind.casefold() == "v" else None
        self.component_highlight = next((part for part in self.project.parts
                                        if part.ref.casefold() == target.casefold()), None) if not self.probed_net else None
        self.canvas.update()

    def reveal_net_trace(self, net, *, show=False):
        current = self.plot_pages.currentIndex()
        indices = [current] + [index for index in reversed(range(self.plot_pages.count())) if index != current]
        for index in indices:
            page = self.plot_pages.widget(index)
            if not hasattr(page, "subplots"):
                continue
            for number, subplot in enumerate(page.subplots):
                for row in range(subplot.traces.count()):
                    item = subplot.traces.item(row)
                    if item.text().casefold().split(" [", 1)[0] == f"v({net.casefold()})":
                        self.plot_pages.setCurrentIndex(index)
                        page.active.setCurrentIndex(number)
                        item.setCheckState(Qt.CheckState.Checked)
                        with QSignalBlocker(subplot.traces):
                            subplot.traces.setCurrentItem(item)
                        self.highlight_plot_trace(item.text())
                        if show:
                            self.open_plots()
                        return True
        if show:
            self.notify("Trace unavailable", f"No open plot contains V({net}).")
        return False

    def show_node_reading(self, net):
        self.bias_dock.show()
        for row in range(self.bias_list.count()):
            item = self.bias_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == (net, None):
                self.bias_list.setCurrentItem(item)
                break

    def start_differential_at(self, point):
        self.set_mode("Mark VD")
        self.add_marker(point)

    def add_context_junction(self, point):
        if point not in self.project.junctions:
            self.checkpoint()
            add_junction(self.project, point)
            self.refresh()

    def select_box(self, start, end, extend=False):
        def inside(point):
            return all(min(a, b) <= p <= max(a, b) for p, a, b in zip(point, start, end))

        parts = {i for i, part in enumerate(self.project.parts) if inside((part.x, part.y))}
        wires = {i for i, wire in enumerate(self.project.wires) if all(inside(p) for p in wire)}
        junctions = {i for i, point in enumerate(self.project.junctions) if inside(point)}
        if extend:
            parts |= self.selected_parts
            wires |= self.selected_wires
            junctions |= self.selected_junctions
        self.set_selection(parts, wires, junctions, markers=self.selected_markers if extend else None)

    def routed_move(self, dx, dy):
        return routed_move(self.project, self.selected_parts, self.selected_wires,
                           self.selected_junctions, dx, dy)

    def move_group(self, dx, dy):
        if not (dx or dy) or not (self.selected_parts or self.selected_wires or self.selected_junctions):
            return
        project, error = self.routed_move(dx, dy)
        if project is None:
            self.statusBar().showMessage(error, 5000)
            return
        self.checkpoint()
        self.project = project
        self.set_selection(self.selected_parts, self.selected_wires, self.selected_junctions,
                           markers=self.selected_markers)
        self.refresh()

    def checkpoint(self):
        self.undo_stack.append(self.project.dump())
        self.redo_stack.clear()

    def restore(self, source, target):
        restored = restore_snapshot(self.project, source, target)
        if restored is not None:
            self.project = restored
            self.select(None)
            self.refresh()

    def apply_part(self, *, hidden_parameters=None):
        if not self.selected:
            return False
        try:
            edit_part(self.project, self.selected.ref, new_reference=self.ref.text(),
                      value=self.value.text(), hidden_parameters=hidden_parameters,
                      before_edit=self.checkpoint)
        except (KeyError, ValueError) as error:
            self.inspector_validation.setText(str(error))
            self.inspector_validation.show()
            self.log.appendPlainText(str(error))
            return False
        self.inspector_validation.hide()
        self.refresh()
        return True

    def edit_source(self):
        part = self.selected
        if not part or part.kind not in "VI":
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{part.ref} source parameters")
        dialog.resize(430, dialog.height())
        self.build_source_form(dialog, part, dialog)
        dialog.exec()

    def build_source_form(self, target, part, dialog=None):
        form = QFormLayout(target)
        tokens = source_tokens(part.value)
        wave_index = next((index for index, token in enumerate(tokens)
                           if token.upper() in WAVE_FIELDS), len(tokens))
        existing_mode = tokens[wave_index].upper() if wave_index < len(tokens) else "None"
        clauses = [token.upper() for token in tokens[:wave_index]]
        dc = QLineEdit()
        ac = QLineEdit(objectName="acMagnitude")
        phase = QLineEdit("0")
        if "DC" in clauses and clauses.index("DC")+1 < len(clauses):
            dc.setText(tokens[clauses.index("DC")+1])
        elif len(clauses) == 1:
            dc.setText(tokens[0])
        if "AC" in clauses:
            index = clauses.index("AC")
            if index+1 < len(clauses):
                ac.setText(tokens[index+1])
            if index+2 < len(clauses):
                phase.setText(tokens[index+2])
        hidden = set(part.label_style.get("hidden_parameters",[]))
        original_hidden = hidden.copy()

        def add_parameter_row(layout, caption, field, key):
            row = QWidget()
            controls = QHBoxLayout(row)
            controls.setContentsMargins(0,0,0,0)
            controls.addWidget(field,1)
            visible = QCheckBox()
            visible.setAccessibleName(f"Show {caption} on canvas")
            visible.setToolTip(f"Show {caption} on canvas")
            visible.setChecked(key not in hidden)
            def update_visibility(checked):
                if checked:
                    hidden.discard(key)
                else:
                    hidden.add(key)
            visible.toggled.connect(update_visibility)
            controls.addWidget(visible)
            layout.addRow(caption,row)

        units = "V" if part.kind=="V" else "A"
        add_parameter_row(form,f"DC bias ({units})",dc,"dc")
        ac_group = QGroupBox("AC sweep")
        ac_fields = QFormLayout(ac_group)
        form.addRow(ac_group)
        add_parameter_row(ac_fields,f"AC magnitude ({units})",ac,"ac")
        add_parameter_row(ac_fields,"AC phase (°)",phase,"ac_phase")
        ac.setPlaceholderText("No AC excitation")
        transient = QGroupBox("Transient waveform")
        transient_fields = QFormLayout(transient)
        form.addRow(transient)
        modes = QComboBox()
        modes.addItems(["None", *WAVE_FIELDS])
        modes.setCurrentText(existing_mode)
        add_parameter_row(transient_fields,"Waveform",modes,"waveform")
        group = QWidget()
        fields = QFormLayout(group)
        transient_fields.addRow(group)
        preview = SourcePreview(units)
        transient_fields.addRow(QLabel("Source preview"))
        transient_fields.addRow(preview)
        inputs = []
        edited = {}

        def update_preview():
            preview.update_source(modes.currentText(), [field.text() for field in inputs], dc.text())

        dc.textChanged.connect(update_preview)

        def populate(mode):
            old_mode = edited.get("mode")
            if old_mode:
                edited[old_mode] = [field.text() for field in inputs]
            while fields.rowCount():
                fields.removeRow(0)
            inputs.clear()
            edited["mode"] = mode
            if mode == "None":
                update_preview()
                return
            values = edited.get(mode, source_tokens(SOURCE_DEFAULTS[mode])[1:])
            if mode == existing_mode and mode not in edited:
                values = tokens[wave_index+1:]
            if mode == "PWL" and mode not in edited:
                values = [" ".join(values)]
            for index, name in enumerate(WAVE_FIELDS[mode]):
                widget = QLineEdit(values[index] if index < len(values) else "")
                inputs.append(widget)
                widget.textChanged.connect(update_preview)
                if not dialog:
                    widget.returnPressed.connect(save_source)
                add_parameter_row(fields,name,widget,f"{mode}:{index}")
            update_preview()

        message = QLabel()
        message.setWordWrap(True)
        form.addRow(message)
        if dialog:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.rejected.connect(dialog.reject)
        else:
            buttons = QPushButton("Apply source parameters")
        form.addRow(buttons)

        def save_source():
            if self.selected is not part:
                return
            parts = []
            if dc.text().strip():
                parts.extend(("DC", dc.text().strip()))
            if ac.text().strip():
                parts.extend(("AC", ac.text().strip(), phase.text().strip() or "0"))
            if inputs:
                parts.extend((modes.currentText(), *(field.text().strip() for field in inputs)))
            value = " ".join(parts) if parts else "DC 0"
            try:
                source_value(value)
                self.value.setText(value)
                visibility = hidden if hidden!=original_hidden else None
                if not self.apply_part(hidden_parameters=visibility):
                    message.setText(self.inspector_validation.text())
                    return
            except ValueError as error:
                message.setText(str(error))
                return
            if dialog:
                dialog.accept()
            else:
                message.setText("Source parameters applied.")

        if dialog:
            buttons.accepted.connect(save_source)
        else:
            buttons.clicked.connect(save_source)
            for field in (dc, ac, phase):
                field.returnPressed.connect(save_source)
        populate(existing_mode)
        modes.currentTextChanged.connect(populate)

    def add_marker(self, point, kind=None, *, part=None):
        kind = kind or self.mode.removeprefix("Mark ")
        if kind == "P":
            candidates = [part] if part is not None else [p for p in self.project.parts if p.kind not in "YZ" and len(p.pins())==2
                          and (point in p.pins() or point==(p.x,p.y))]
            if candidates:
                self.checkpoint()
                self.project.markers.append({"kind":"I","ref":candidates[0].ref,"pin":0,"power":True})
                self.refresh()
            return
        if kind == "I":
            matches = [(part, index) for part in self.project.parts if part.kind not in ("G","N","Y","Z","DL")
                       for index, pin in enumerate(part.pins()) if pin == point]
            if not matches:
                self.statusBar().showMessage("Choose a component pin")
                return
            if len(matches) == 1:
                part, pin = matches[0]
            else:
                names = [f"{part.ref} · pin {pin+1}" for part, pin in matches]
                name, accepted = QInputDialog.getItem(self, "Choose current marker pin", "Pin",
                                                       names, editable=False)
                if not accepted:
                    return
                part, pin = matches[names.index(name)]
            marker = {"kind": kind, "ref": part.ref, "pin": pin}
        else:
            try:
                marker_node(point, self.project, connectivity(self.project))
            except ValueError as error:
                self.statusBar().showMessage(str(error))
                return
            if kind == "VD" and self.marker_start is None:
                self.marker_start = point
                self.statusBar().showMessage("Click the negative wire or pin")
                self.canvas.update()
                return
            points = [self.marker_start, point] if kind == "VD" else [point]
            marker = {"kind": kind, "points": [list(p) for p in points]}
        self.checkpoint()
        self.project.markers.append(marker)
        self.set_mode("Select")
        self.refresh()

    def toggle_markers(self):
        self.markers_visible = not self.markers_visible
        self.canvas.update()

    def remove_last_marker(self):
        if self.project.markers:
            self.checkpoint()
            self.project.markers.pop()
            self.selected_markers.discard(len(self.project.markers))
            self.refresh()

    def clear_markers(self):
        if self.project.markers:
            self.checkpoint()
            self.project.markers.clear()
            self.selected_markers.clear()
            self.refresh()

    def transform_selected(self, x, y, rotation, *, box_size=None):
        part = self.selected
        if not part:
            return
        snapshot = self.project.dump()
        try:
            transform_part(self.project, part, x, y, rotation, box_size=box_size)
        except (KeyError, ValueError) as error:
            self.error(str(error))
            return
        self.undo_stack.append(snapshot)
        self.redo_stack.clear()
        self.refresh()

    def rotate(self):
        if self.selected and self.selected.kind != "G":
            part = self.selected
            if part.kind!="DL" and any(on_wire(pin, wire) for pin in part.pins() for wire in self.project.wires):
                self.error("Remove the connected wires before rotating this part")
                return
            try:
                self.transform_selected(part.x, part.y, (part.rotation + 1) % 4)
            except ValueError as error:
                self.error(str(error))

    def edit_reading_name(self, item):
        net,pin = item.data(Qt.ItemDataRole.UserRole)
        if pin is None:
            self.edit_net_display_name(net)

    def rename_schematic_net(self, point, net):
        from circuitbench.commands import rename_net
        from circuitbench.digital_schematic import digital_net_names

        nodes = digital_net_names(self.project)
        current = marker_node(point, self.project, nodes) if nodes else net
        name, accepted = QInputDialog.getText(self, "Rename net", "Electrical net name", text=current)
        if not accepted or not name.strip():
            return
        snapshot = self.project.dump()
        try:
            rename_net(self.project, point, name)
        except ValueError as error:
            self.error(str(error))
            return
        self.undo_stack.append(snapshot)
        self.redo_stack.clear()
        self.refresh()

    def edit_net_display_name(self, net):
        if net == "0":
            return
        current = self.project.node_display_names.get(net,"")
        label,accepted = QInputDialog.getText(self,"Reading name","Display name for "+net,text=current)
        if accepted and label.strip()!=current:
            self.checkpoint()
            if label.strip():
                self.project.node_display_names[net] = label.strip()[:80]
            else:
                self.project.node_display_names.pop(net,None)
            self.refresh()

    def edit_label_appearance(self):
        part = self.selected
        marker = self.project.markers[next(iter(self.selected_markers))] if len(self.selected_markers)==1 else None
        index = getattr(self.canvas,"annotation_index",None)
        note = self.project.annotations[index] if index is not None and index<len(self.project.annotations) else None
        if part is None and marker is None and note is None:
            self.statusBar().showMessage("Select a part, marker or annotation first.",5000)
            return
        style = (part.label_style if part else marker.get("label_style",{}) if marker else note[3] if len(note)>3 else {}).copy()
        dialog = QDialog(self)
        dialog.setWindowTitle("Selection properties")
        form = QFormLayout(dialog)
        size = QSpinBox()
        size.setRange(6,48)
        size.setValue(style.get("size",12))
        form.addRow("Text size (px)",size)
        colors = [("color","Text color")]
        if marker:
            colors.append(("point_color","Point color"))
        elif part:
            colors.append(("symbol_color","Symbol color"))
        reset_legacy_color = set()
        for key,caption in colors:
            legacy = self.project.element_colors.get(part.ref) if part else None
            button = QPushButton(style.get(key) or legacy or "Choose color…")
            reset_color = QPushButton("Reset")
            reset_color.setAccessibleName(f"Reset {caption.lower()}")
            def reset_one(checked=False,k=key,b=button,reset=reset_color):
                style.pop(k,None)
                if legacy:
                    reset_legacy_color.add(k)
                b.setText("Choose color…")
                reset.setEnabled(False)
            reset_color.setEnabled(bool(style.get(key) or legacy))
            reset_color.clicked.connect(reset_one)
            def choose_color(checked=False,k=key,b=button,reset=reset_color):
                initial = style.get(k) or (legacy if k not in reset_legacy_color else None)
                color = QColorDialog.getColor(QColor(initial or "#173d37"),dialog)
                if color.isValid():
                    style[k] = color.name()
                    b.setText(color.name())
                    reset.setEnabled(True)
            button.clicked.connect(choose_color)
            row = QHBoxLayout()
            row.addWidget(button,1)
            row.addWidget(reset_color)
            form.addRow(caption,row)
        label_editor = None
        angle = None
        if marker or note:
            label_editor = QLineEdit(marker.get("name","") if marker else note[2])
            label_editor.setMaxLength(120)
            form.addRow("Marker name" if marker else "Annotation text",label_editor)
        if marker or part:
            angle = QComboBox()
            angle.addItems(["0°","90°","180°","270°"])
            angle.setCurrentIndex(style.get("rotation",0) if marker else part.rotation)
            form.addRow("Orientation",angle)
        flags = {}
        if part:
            options = (("value","Show net name"),) if part.kind=="N" else (
                () if part.kind=="G" else (("name","Show reference"),("value","Show value")))
        elif marker:
            options = (("name","Show marker ID"),("value","Show measurement and unit"),("fill","Filled pointer"),("mirror","Mirror pointer"))
        else:
            options = (("bold","Bold"),("italic","Italic"))
        for key,caption in options:
            check = QCheckBox(caption)
            check.setChecked(style.get(key,key not in ("bold","italic","mirror")))
            form.addRow(check)
            flags[key] = check
        parameter_checks = {}
        detail = None
        if part and part.kind not in "GN":
            detail = QCheckBox("Show individual parameters")
            detail.setChecked("hidden_parameters" in style)
            form.addRow(detail)
            panel = QWidget()
            parameter_layout = QVBoxLayout(panel)
            parameter_layout.setContentsMargins(5,5,5,5)
            hidden = set(style.get("hidden_parameters",[]))
            for key,name,value in part_parameters(self.project,part):
                check = QCheckBox(f"{name} = {value}")
                check.setChecked(key not in hidden)
                parameter_layout.addWidget(check)
                parameter_checks[key] = check
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            scroll.setFixedHeight(min(220,30+26*len(parameter_checks)))
            form.addRow("Parameters on canvas",scroll)
            master = flags["value"]
            master.setText("Show parameters")
            def update_controls():
                detail.setEnabled(master.isChecked())
                scroll.setEnabled(master.isChecked() and detail.isChecked())
            master.toggled.connect(update_controls)
            detail.toggled.connect(update_controls)
            update_controls()
            help_text = QLabel("Drag each visible label independently in Select mode.")
            help_text.setWordWrap(True)
            form.addRow(help_text)
        if note is None and options:
            reset = QPushButton("Reset label positions" if part else "Reset label position")
            def reset_positions():
                for key in ("offset","name_offset","value_offset","parameter_offsets"):
                    style.pop(key,None)
            reset.clicked.connect(reset_positions)
            form.addRow(reset)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            if part and part.kind!="DL" and angle.currentIndex()!=part.rotation and any(on_wire(pin,wire) for pin in part.pins() for wire in self.project.wires):
                self.error("Remove the connected wires before rotating this part")
                return
            if part and part.kind=="DL" and angle.currentIndex()!=part.rotation:
                previous = self.project.dump()
                try:
                    transform_part(self.project,part,part.x,part.y,angle.currentIndex())
                except ValueError as error:
                    self.error(str(error))
                    return
                self.undo_stack.append(previous)
                self.redo_stack.clear()
            else:
                self.checkpoint()
            style.update(size=size.value(),**{k:v.isChecked() for k,v in flags.items()})
            if part:
                if detail is not None:
                    if detail.isChecked():
                        hidden = set(style.get("hidden_parameters",[]))-parameter_checks.keys()
                        hidden.update(key for key,check in parameter_checks.items() if not check.isChecked())
                        style["hidden_parameters"] = sorted(hidden)
                    else:
                        style.pop("hidden_parameters",None)
                part.rotation = angle.currentIndex()
                if reset_legacy_color:
                    legacy = self.project.element_colors.pop(part.ref, None)
                    if legacy:
                        for key in ("color", "symbol_color"):
                            if key not in reset_legacy_color:
                                style.setdefault(key, legacy)
                part.label_style = style
            elif marker:
                style["rotation"] = angle.currentIndex()
                marker["name"] = label_editor.text().strip()
                marker["label_style"] = style
            else:
                note[2] = label_editor.text().strip() or note[2]
                note[3:] = [style]
            self.refresh()

    def select_net_wiring(self, net):
        nodes = self.reading_nets
        wires = {i for i, wire in enumerate(self.project.wires) if nodes.get(wire[0]) == net}
        junctions = {i for i, point in enumerate(self.project.junctions) if nodes.get(point) == net}
        self.set_selection(set(), wires, junctions)
        self.canvas.setFocus()

    def clip_selection(self, operation):
        from circuitbench.clipboard import capture, paste

        app = QApplication.instance()
        if operation == "paste":
            fragment = getattr(app, "schematic_clipboard", None)
            if fragment is None:
                self.statusBar().showMessage("Copy a schematic selection first.", 3000)
                return
        else:
            fragment = capture(self.project, self.selected_parts, self.selected_wires,
                               self.selected_junctions, self.selected_markers, self.canvas.annotation_index)
            if fragment is None:
                self.statusBar().showMessage("Select a part, wire, marker or annotation first.", 3000)
                return
            if operation in ("copy", "cut"):
                app.schematic_clipboard = fragment
                if operation == "cut":
                    self.delete()
                self.statusBar().showMessage("Selection copied. Use Ctrl+V to paste.", 3000)
                return

        before = self.project
        try:
            draft = paste(before, fragment)
        except ValueError as error:
            self.statusBar().showMessage(str(error), 5000)
            return

        def added(attr):
            return set(range(len(getattr(before, attr)), len(getattr(draft, attr))))

        self.checkpoint()
        self.project = draft
        self.set_mode("Select")
        self.select(None)
        self.refresh()
        self.set_selection(added("parts"), added("wires"), added("junctions"),
                           markers=added("markers") if not fragment.parts else set())
        if fragment.notes:
            self.canvas.annotation_index = len(draft.annotations)-1
            self.update_inspector_heading()
        self.canvas.setFocus()
        self.canvas.update()
        self.statusBar().showMessage("Selection pasted.", 3000)

    def delete(self):
        if getattr(self.canvas,"annotation_index",None) is not None:
            index = self.canvas.annotation_index
            self.checkpoint()
            if index >= len(self.project.annotations):
                self.canvas.annotation_index = None
                return
            self.project.annotations.pop(index)
            colors = {k:v for k,v in self.project.element_colors.items() if not k.startswith("text:")}
            for k,v in self.project.element_colors.items():
                if k.startswith("text:"):
                    i = int(k.split(":")[1])
                    if i!=index:
                        colors[f"text:{i-(i>index)}"] = v
            self.project.element_colors = colors
            self.canvas.annotation_index = None
            self.update_inspector_heading()
            self.refresh()
            return
        if self.selected_parts or self.selected_wires or self.selected_junctions or self.selected_markers:
            self.checkpoint()
            remove_selection(self.project, parts=self.selected_parts, wires=self.selected_wires,
                             junctions=self.selected_junctions, markers=self.selected_markers)
            self.select(None)
            self.refresh()

    def confirm_discard(self):
        if self.project.dump() == self.saved:
            return True
        choice = QMessageBox.question(self, "Unsaved schematic", "Save your changes?",
                                      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                      | QMessageBox.StandardButton.Cancel)
        return choice == QMessageBox.StandardButton.Discard or (
            choice == QMessageBox.StandardButton.Save and self.save())

    def replace(self, project, path=None):
        if not self.confirm_discard():
            return
        for part in project.parts:
            if not part.is_op07() or part.opamp_symbol or part.box_size is not None:
                continue
            old_pins = part.pins()
            part.opamp_symbol = True
            occupied = {pin for other in project.parts if other is not part for pin in other.pins()}
            occupied.update(project.junctions)
            occupied.update(tuple(point) for marker in project.markers if marker["kind"] != "I"
                            for point in marker["points"])
            if any(pin in occupied or any(on_wire(pin, wire) for wire in project.wires)
                   for pin in set(old_pins) ^ set(part.pins())):
                part.opamp_symbol = False
        controls = getattr(self,"digital_controls",None)
        if controls is not None:
            controls.close()
        self.project, self.path = project, path
        self.netlist_tab.clear()
        self.session_path = None
        self.report_bias = None
        self.untitled_history = None
        self.canvas.annotation_index = None
        from .desktop04 import refresh_history
        refresh_history(self)
        self.saved = project.dump() if path or not project.parts else Project().dump()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.select(None)
        self.set_mode("Select")
        self.reset_view()
        self.refresh()

    def toggle_handwritten(self):
        if self.handwriting_window is not None and self.handwriting_window.isVisible():
            self.handwriting_window.close()
        else:
            self.open_handwritten()

    def open_handwritten(self):
        if self.process is not None:
            self.statusBar().showMessage("Wait for the current simulation to finish.", 5000)
            return
        if self.handwriting_window is None:
            try:
                from handwritten.drawing_window import DrawingWindow
            except ModuleNotFoundError as error:
                if error.name not in {"handwritten", "cv2", "onnxruntime", "segno"}:
                    raise
                self.error("Install cb-gui[recognition] to use the handwriting tools.")
                return
            window=DrawingWindow(self,lambda:Editor(editorial_only=True))
            self.handwriting_window=window
            window.destroyed.connect(self.clear_handwriting_window)
            close_shortcut = QShortcut(QKeySequence("Ctrl+H"), window)
            close_shortcut.setAutoRepeat(False)
            close_shortcut.activated.connect(window.close)
        self.handwriting_window.show()
        self.handwriting_window.raise_()
        self.handwriting_window.activateWindow()

    def clear_handwriting_window(self):
        self.handwriting_window=None

    def new_document(self):
        workspace = getattr(self,"workspace",None)
        if workspace is not None:
            workspace.new_schematic()
        else:
            self.replace(Project())

    def open_project(self):
        workspace = getattr(self,"workspace",None)
        if workspace is not None:
            workspace.choose_document()
            return
        name, _ = QFileDialog.getOpenFileName(self, "Open schematic", filter="Workbench schematic (*.cwb)")
        if name:
            try:
                self.replace(load_project(name), Path(name))
            except (OSError, ValueError, TypeError, KeyError) as error:
                self.error(str(error))

    def load_ac_example(self, transient=False):
        project = example()
        load = project.parts[2]
        load.kind, load.ref, load.value = "C", "C1", "1u"
        project.parts[0].value = "PULSE 0 1 0 1n 1n 10m 20m" if transient else "DC 0 AC 1 0"
        project.active = "Transient" if transient else "AC sweep"
        self.replace(project)

    def save(self, save_as=False):
        path = self.path
        if not path or save_as:
            name, _ = QFileDialog.getSaveFileName(self, "Save schematic", folder("project_folder", self.theme_settings), filter="Workbench schematic (*.cwb)")
            if not name:
                return False
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".cwb")
        workspace = getattr(self,"workspace",None)
        if workspace is not None and workspace.find_path(path) not in (None,self):
            self.error("This schematic is already open in another tab.")
            return False
        try:
            self.project.save(path)
        except OSError as error:
            self.error(str(error))
            return False
        self.path, self.saved = path, self.project.dump()
        from .desktop04 import refresh_history
        refresh_history(self)
        self.refresh()
        self.notify("Schematic saved", path.name, level="success")
        return True

    def change_profile(self, name):
        if name in self.project.profiles and name != self.project.active:
            self.checkpoint()
            self.project.active = name
            self.refresh()

    def new_profile(self, copy_active=False):
        name, accepted = QInputDialog.getText(self, "Simulation profile", "Profile name")
        if not accepted:
            return
        from .analysis_setup import ANALYSIS_NAMES
        choices = {caption:mode for mode,caption in ANALYSIS_NAMES.items()}
        mode = self.project.profiles[self.project.active].mode
        if not copy_active:
            label, accepted = QInputDialog.getItem(self, "Simulation profile", "Analysis",
                                                   list(choices), editable=False)
            if not accepted:
                return
            mode = choices[label]
        snapshot = self.project.dump()
        try:
            self.project.add_profile(name, mode, copy_active)
        except ValueError as error:
            self.error(str(error))
            return
        self.undo_stack.append(snapshot)
        self.redo_stack.clear()
        self.refresh()
        self.edit_profile()

    def remove_profile(self):
        if len(self.project.profiles) == 1:
            self.error("Keep at least one simulation profile")
            return
        self.checkpoint()
        self.project.remove_active_profile()
        self.refresh()

    def edit_profile(self):
        current = self.project.profiles[self.project.active]
        dialog = QDialog(self)
        dialog.setWindowTitle("Analysis setup")
        form = QFormLayout(dialog)
        form.addRow("Active analysis", QLabel(self.project.active))
        fields = {}
        from .analysis_setup import ANALYSIS_FIELDS
        for key in ANALYSIS_FIELDS[current.mode]:
            widget = QSpinBox() if key=="points" else QLineEdit(getattr(current,key))
            if key=="points":
                widget.setRange(1,10000)
                widget.setValue(current.points)
            fields[key] = widget
            form.addRow(key.replace("_"," ").capitalize(),widget)
        if current.mode == "OP":
            form.addRow(QLabel("Calculate steady-state node voltages and branch currents."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            values = vars(current).copy()
            values.update({key: widget.value() if key=="points" else widget.text().strip() for key,widget in fields.items()})
            profile = Profile(**values)
            try:
                profile.directive()
            except ValueError as error:
                self.error(str(error))
                return
            self.checkpoint()
            self.project.profiles[self.project.active] = profile
            self.refresh()

    def edit_model(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Diode model")
        form = QFormLayout(dialog)
        name = QComboBox()
        name.setEditable(True)
        name.addItems(self.project.diode_models)
        current, emission = QLineEdit(), QLineEdit()

        def fill(key):
            values = self.project.diode_models.get(key, ("1e-14", "1"))
            current.setText(values[0])
            emission.setText(values[1])

        name.currentTextChanged.connect(fill)
        fill(name.currentText())
        form.addRow("Model name", name)
        form.addRow("Saturation current (A)", current)
        form.addRow("Emission coefficient", emission)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            key = name.currentText().strip().upper()
            values = (current.text().strip(), emission.text().strip())
            try:
                diode_model(key, *values)
            except ValueError as error:
                self.error(str(error))
                return
            self.checkpoint()
            self.project.diode_models[key] = values
            self.refresh()

    def edit_selection(self):
        if self.selected and self.selected.kind=="DL":
            digital_canvas.edit_part(self,self.selected)
            return
        if self.selected_markers or getattr(self.canvas,"annotation_index",None) is not None:
            self.edit_label_appearance()
        elif self.selected is not None:
            self.properties_dock.show()
            self.inspector_tabs.setCurrentIndex(0)
            self.parameter_section.setChecked(True)
            field = self.value if self.value.isVisible() and self.value.isEnabled() else self.ref
            field.setFocus()
            field.selectAll()

    def install_notification_settings(self, view):
        menu = view.addMenu("Notification placement")
        group = self.notification_placement_actions = QActionGroup(menu)
        group.setExclusive(True)
        saved = self.theme_settings.value("notification_placement", DEFAULT_POSITION, type=str)
        self.notification_placement = saved if saved in POSITIONS else DEFAULT_POSITION
        for key, label in POSITIONS.items():
            action = QAction(label, menu, checkable=True)
            action.setChecked(key == self.notification_placement)
            action.triggered.connect(lambda checked, position=key: self.set_notification_placement(position))
            action.setData(key)
            group.addAction(action)
            menu.addAction(action)
        saved_delay = self.theme_settings.value("notification_delay_ms", DEFAULT_DELAY_MS, type=int)
        self.notification_delay_ms = saved_delay if 500 <= saved_delay <= 60000 else DEFAULT_DELAY_MS
        self.action(view, "Notification fade-out delay…", "", self.edit_notification_delay)
        self.action(view, "Notification history…", "", self.show_notification_history)
        self.notification_history = []

    def edit_notification_delay(self):
        seconds, accepted = QInputDialog.getDouble(
            self, "Notification fade-out delay", "Show temporary messages for (seconds)",
            self.notification_delay_ms / 1000, 0.5, 60.0, 1,
        )
        if accepted:
            self.set_notification_delay(seconds)

    def set_notification_delay(self, seconds):
        self.notification_delay_ms = round(seconds * 1000)
        self.theme_settings.setValue("notification_delay_ms", self.notification_delay_ms)

    def set_notification_placement(self, placement):
        self.notification_placement = placement
        self.theme_settings.setValue("notification_placement", placement)
        for action in self.notification_placement_actions.actions():
            action.setChecked(action.data() == placement)
        for card in self.findChildren(Notification):
            card.set_placement(placement)

    def show_notification_history(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Notification history")
        dialog.resize(520, 320)
        layout = QVBoxLayout(dialog)
        history = QPlainTextEdit(readOnly=True)
        history.setAccessibleName("Recent notifications")
        history.setPlainText("\n\n".join(
            f"{stamp}   {title}\n{message}" for stamp, title, message in reversed(self.notification_history)
        ) or "No notifications in this session.")
        layout.addWidget(history)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        clear = buttons.addButton("Clear history", QDialogButtonBox.ButtonRole.ActionRole)
        clear.setEnabled(bool(self.notification_history))

        def clear_history():
            self.notification_history.clear()
            history.setPlainText("No notifications in this session.")
            clear.setEnabled(False)

        clear.clicked.connect(clear_history)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def show_output_tab(self, name):
        self.output_dock.show()
        index = next(i for i in range(self.tabs.count()) if self.tabs.tabText(i) == name)
        self.tabs.setCurrentIndex(index)
        self.activateWindow()

    def show_diagnostics(self):
        self.tabs.setCurrentWidget(self.diagnostics)

    def notify(self, title, message, *, level="info", action=None):
        self.notification_history.append((datetime.now().strftime("%H:%M:%S"), title, message))
        del self.notification_history[:-50]
        card = getattr(self, "_notification", None)
        if card is None:
            card = self._notification = Notification(self, self.notification_placement)
        card.fade.setDuration(0 if pref("reduce_motion", False, self.theme_settings) else 180)
        card.notify(title, message, level, self.notification_delay_ms, action)

    def error(self, message):
        self.log.appendPlainText(message)
        self.statusBar().showMessage(message, 6500)
        self.notify("Check the diagnostics", message[:300], level="error",
                    action=("View diagnostics", lambda: self.show_output_tab("Diagnostics")))

    def sync_netlist(self):
        if self.tabs.currentWidget() is self.netlist_tab:
            self.netlist_tab.sync()

    def preview(self):
        try:
            deck = netlist(self.project)
        except ValueError as error:
            self.error(str(error))
            return None
        self.show_output_tab("Netlist")
        self.netlist_tab.sync()
        return deck

    def choose_solver(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose ngspice executable")
        if name:
            self.set_solver_path(name)

    def reset_solver(self):
        self.set_solver_path("")

    def set_solver_path(self, path):
        self.theme_settings.setValue("solver_path", path)
        self.solver = path or discover_solver(BUNDLED_SOLVER)
        if self.live_action.isChecked():
            self.toggle_live_dc(True)
        self.statusBar().showMessage(f"Simulator: {self.solver or 'not found'}", 6000)

    def runs_root(self):
        custom = folder("runs_folder", self.theme_settings)
        return Path(custom) if custom else (self.path.parent if self.path else Path.home()) / "Simulation Runs"

    def open_run_history(self):
        from .desktop04 import show_history
        show_history(self)

    def append_run_diagnostics(self, folder):
        for name in ("stdout.log", "stderr.log"):
            path = folder / name
            if path.is_file():
                lines = path.read_text(encoding="utf-8",errors="replace").splitlines()
                if name=="stdout.log":
                    fourier = False
                    for i,line in enumerate(lines):
                        if line.lstrip().startswith("Fourier analysis for"):
                            fourier = True
                            lines[i] = ""
                        elif fourier and (not line.strip() or line.split()[0].isdigit()
                                          or line.lstrip().startswith(("No. Harmonics","Harmonic","---"))):
                            lines[i] = ""
                        else:
                            fourier = False
                message = "\n".join(lines).strip()
                if message:
                    self.log.appendPlainText(f"{name.removesuffix('.log').upper()} — {message}")

    def describe_run(self, plot, snapshot, assignment, folder, measurements):
        from .desktop04 import run_title
        profile = snapshot.profiles[snapshot.active]
        mode = profile.mode
        context = [f"{snapshot.active} — completed",f"Run: {run_title(folder)}",
                   f"Analysis: {profile.directive()}"]
        if (folder / "edited-netlist.txt").is_file():
            directive = (folder / "schematic.cir").read_text(encoding="ascii").rstrip().splitlines()[-2]
            context[0] = "Edited netlist — completed"
            context[2] = f"Analysis: {directive}"
        if assignment:
            context.append("Sweep: " + ", ".join(f"{key} = {value}" for key,value in assignment.items()))
        scalar = len(plot.rows)==1 and mode in ("OP","TF","PZ","SENS")
        readings = []
        if scalar:
            for name,unit,value in zip(plot.names,plot.units,plot.rows[0]):
                readings.append(f"  {name} [{unit}]: {value:.7g}" if value.imag else
                                f"  {name} = {engineering(value.real, {'voltage':'V','current':'A','power':'W'}.get(unit,unit))}")
        elif plot.rows:
            axis = plot.names[0]
            context.append(f"  {len(plot.rows):,} samples · {axis} from {plot.rows[0][0].real:.7g} to {plot.rows[-1][0].real:.7g}")
        selected = []
        if snapshot.markers and plot.rows and not (folder / "edited-netlist.txt").is_file():
            from copy import copy
            signals = []
            netlist(snapshot,signals)
            marked = copy(plot)
            marked.names, marked.units = plot.names.copy(),plot.units.copy()
            # For waveform runs, list marked channels without copying the waveform.
            marked.rows = [plot.rows[0].copy()] if scalar else []
            for column in marked.marker_columns(signals):
                name = marked.names[column]
                if scalar:
                    selected.append(f"  {name} = {marked.rows[0][column]:.7g}")
                else:
                    selected.append(f"  {name} — waveform in Simulation Plots")
        for name,result in measurements.items():
            selected.append(f"  {name} = {measurement_text(result)}")
        summary = ["Selected results",*dict.fromkeys(selected)] if selected else []
        self.log.appendPlainText("\n".join([*context,*summary]))
        output = [*context,*readings,*summary]
        if not scalar and plot.rows:
            output.extend(["Waveform channels (samples in Simulation Plots or CSV)",
                           *(f"  {name} [{unit}]" if unit else f"  {name}" for name,unit in zip(plot.names[1:],plot.units[1:]))])
        if mode=="FOURIER":
            from .design_studies import fourier_data
            heading,harmonics = fourier_data(folder/"stdout.log")
            output.extend([heading,"Harmonic\tFrequency (Hz)\tMagnitude\tPhase (°)\tRelative magnitude\tRelative phase (°)",
                           *("\t".join(row) for row in harmonics)])
        run = run_title(folder)
        rows = []
        if scalar:
            for name, unit, value in zip(plot.names, plot.units, plot.rows[0]):
                rows.append((run, name, f"{value:.7g}" if value.imag else f"{value.real:.7g}", unit, ""))
        elif plot.rows:
            rows.extend((run, name, "", unit, "Waveform")
                        for name, unit in zip(plot.names[1:], plot.units[1:]))
        for name, result in measurements.items():
            status = ("PASS" if result["passed"] else "FAIL") if "passed" in result else result.get("error", "")
            value = f'{result["value"]:.7g}' if "value" in result else ""
            rows.append((run, name, value, "", status))
        if mode == "AC":
            from circuitbench.waveforms import ac_excitation_missing
            if ac_excitation_missing(snapshot):
                notice = "No AC source is driving this sweep. Set a nonzero AC magnitude and rerun."
                self.log.appendPlainText(notice)
                output.append(notice)
        self.results_table.append_rows(rows)
        self.results_log.appendPlainText("\n".join(output)+"\n")

    def load_saved_run(self, folder):
        self.results_log.clear()
        self.results_table.clear()
        self.log.setPlainText(str(folder))
        self.append_run_diagnostics(folder)
        self.show_diagnostics()
        if (folder / "result.raw").is_file():
            snapshot = (folder / "project.cwb").read_text(encoding="utf-8")
            info_file = folder/"dataset.json"
            info = json.loads(info_file.read_text(encoding="utf8")) if info_file.is_file() else {}
            self.describe_run(load_plot(folder/"result.raw"),Project.load(snapshot),info.get("sweep",{}),
                              folder,info.get("measurements",{}))
            self.show_run_result(folder, snapshot)
            from .desktop04 import run_title
            page = self.plot_pages.currentWidget()
            page.title = run_title(folder)
            self.plot_pages.setTabText(self.plot_pages.currentIndex(),page.title)

    def run(self):
        from circuitbench.hierarchy import domains
        try:
            detected = domains(self.project)
        except ValueError as error:
            self.error(str(error))
            return
        target = self.project.analysis_plan.get("digital",{}).get("backend","auto")
        if target=="digital" or (target=="auto" and detected & {"digital","hdl"}):
            if "analog" in detected:
                self.error("This schematic combines analog and native digital parts. "
                           "Use an XSPICE equivalent for analog mixed-signal simulation.")
                return
            digital_canvas.run(self)
            return
        if self.process is not None:
            return
        from circuitbench.analysis import AnalysisBatch
        try:
            self.analysis_jobs = AnalysisBatch(self.project)
        except ValueError as error:
            self.error(str(error))
            return
        if self.live_job is not None:
            self.live_revision = None
        self.stop_live_dc()
        self.live_timer.stop()
        self.results_log.clear()
        self.results_table.clear()
        self.sweep_runs = []
        self.sweep_values = {}
        self.sweep_plan = self.project.analysis_plan.copy()
        self.run_next()

    def run_edited_netlist(self, text):
        from circuitbench.simulation import prepare_edited
        from circuitbench.analysis import AnalysisBatch

        if self.process is not None:
            self.error("Wait for the current run or cancel it first.")
            return
        try:
            prepared = prepare_edited(self.project, text)
        except ValueError as error:
            self.error(str(error))
            return
        self.stop_live_dc()
        self.live_timer.stop()
        self.results_log.clear()
        self.results_table.clear()
        self.sweep_runs = []
        self.sweep_values = {}
        self.sweep_plan = {}
        self.analysis_jobs = AnalysisBatch.single(self.project)
        self.run_next(prepared)

    def run_next(self, edited=None):
        job = self.analysis_jobs.next_job()
        project, label = job.project, job.label
        self.sweep_job = job.assignment is not None
        self.run_label = label
        try:
            deck = edited.deck if edited else netlist(project)
        except ValueError as error:
            self.error(str(error))
            self.analysis_jobs.finish("failed")
            return
        if deck is None:
            return
        if not self.solver:
            self.error("ngspice unavailable. Choose its executable from the Simulation menu.")
            return
        try:
            parent = self.runs_root()
            parent.mkdir(parents=True, exist_ok=True)
            from .analysis_setup import allocate_run
            from .desktop04 import session_folder
            folder = allocate_run(session_folder(self), self.path, label)
            prepared = edited or prepare(project, capture_bias=True, deck=deck)
            prepared.write(folder)
            revision = prepared.revision
        except (OSError, ValueError) as error:
            self.error(str(error))
            return
        self.run_dir = folder
        self.pending_revision = revision
        self.cancelled = False
        from .desktop04 import run_title
        self.log.appendPlainText(f"Run: {run_title(folder,label)}\nRun folder: {folder}\nEngine: {self.solver}")
        assignment = job.assignment or {}
        process = SimulationWorker(self.solver, folder, self, prepared=prepared, assignment=assignment,
                                   timeout=pref("simulation_timeout", 0, self.theme_settings) or None)
        self.process = process
        self.run_executable = self.solver
        process.finished.connect(lambda: self.finished(process.code))
        self.run_action.setEnabled(False)
        self.cancel_action.setEnabled(True)
        process.start()

    def cancel(self):
        if self.process is not None:
            self.cancelled = True
            self.process.kill()

    def finished(self, code):
        process, self.process = self.process, None
        if process is None:
            return
        process.deleteLater()
        self.run_action.setEnabled(True)
        self.cancel_action.setEnabled(False)
        status = "cancelled" if self.cancelled else "failed"
        try:
            self.append_run_diagnostics(self.run_dir)
            if process.error and not self.cancelled:
                raise ValueError(process.error)
            if code == 0 and not self.cancelled:
                raw = process.result.plot
                snapshot = Project.load(process.result.revision)
                assignment = process.assignment
                result_info = process.result.metadata
                if self.sweep_job:
                    self.describe_run(raw,snapshot,assignment,self.run_dir,result_info.get("measurements",{}))
                    (self.run_dir/"dataset.json").write_text(json.dumps(result_info,indent=2),encoding="utf8")
                    self.sweep_values[self.run_dir] = assignment
                    self.sweep_runs.append(self.run_dir)
                else:
                    self.publish_run_result(self.run_dir, process.result, assignment, self.run_label)
                self.engine.latest = process.result
                status = "completed"
            else:
                if self.cancelled:
                    self.log.appendPlainText("Simulation cancelled.")
                    self.notify("Simulation cancelled", "The run was stopped. Earlier results are still available.")
                else:
                    self.error(f"Simulation failed (exit {code})")
        except (OSError, ValueError) as error:
            self.error(str(error))
        if status != "completed":
            self.readings = None
            self.refresh()
        completion_error = False
        try:
            (self.run_dir / "status.json").write_text(json.dumps({
                "status": status, "exit_code": code, "executable": self.run_executable,
                "profile": self.run_label,
            }), encoding="utf-8")
        except OSError as error:
            completion_error = True
            self.error(str(error))

        from .desktop04 import refresh_history, show_sweep
        refresh_history(self)
        self.analysis_jobs.finish(status)
        if self.analysis_jobs:
            self.run_next()
        elif status=='completed' and self.sweep_runs:
            try:
                show_sweep(self)
            except (OSError,ValueError) as error:
                completion_error = True
                self.error(str(error))
        if status == "completed" and not completion_error and self.process is None:
            self.notify("Simulation complete", "Results are ready to inspect.", level="success",
                        action=("Show results", lambda: self.show_output_tab("Results")))
        if self.process is None and self.live_action.isChecked():
            self.refresh()

    def publish_run_result(self, folder, result, assignment, label):
        from copy import deepcopy
        from .desktop04 import run_title
        snapshot = Project.load(result.revision)
        self.describe_run(result.plot, snapshot, assignment, folder, result.metadata.get("measurements", {}))
        (folder / "dataset.json").write_text(json.dumps(result.metadata, indent=2), encoding="utf-8")
        self.show_run_result(folder, result.revision, plot=deepcopy(result.plot))
        page = self.plot_pages.currentWidget()
        page.title = run_title(folder, label)
        self.plot_pages.setTabText(self.plot_pages.currentIndex(), page.title)

    def run_scripted_analysis(self, snapshot, backend, **options):
        from .analysis_setup import allocate_run
        from .desktop04 import refresh_history, run_title, session_folder
        from circuitbench.simulation import SimulationCancelled, SimulationError, simulate_project

        if self.process is not None:
            raise SimulationError("Wait for the desktop simulation to finish or cancel it first.")
        folder = allocate_run(session_folder(self), self.path, snapshot.active)
        self.log.appendPlainText(f"Command run: {run_title(folder, snapshot.active)}")
        status, code = "failed", -1
        try:
            result = simulate_project(snapshot, backend, folder=folder, capture_bias=True, **options)
            self.append_run_diagnostics(folder)
            self.publish_run_result(folder, result, {}, snapshot.active)
            status, code = "completed", 0
            self.notify("Simulation complete", "Results are ready to inspect.", level="success",
                        action=("Show results", lambda: self.show_output_tab("Results")))
            if snapshot.profiles[snapshot.active].mode != "OP":
                self.open_plots()
            return result
        except (ValueError, OSError) as error:
            if isinstance(error, SimulationCancelled):
                status = "cancelled"
            self.append_run_diagnostics(folder)
            self.error(str(error))
            raise
        finally:
            (folder / "status.json").write_text(json.dumps({
                "status": status, "exit_code": code, "executable": self.solver,
                "profile": snapshot.active,
            }), encoding="utf-8")
            refresh_history(self)

    def show_run_result(self, folder, revision, *, plot=None):
        metadata = folder / "operating-point.json"
        operating_point = json.loads(metadata.read_text(encoding="utf-8")) if metadata.is_file() else None
        snapshot = Project.load(revision)
        if plot is None:
            plot = load_plot(folder / "result.raw")
        mode = snapshot.profiles[snapshot.active].mode
        if (folder / "edited-netlist.txt").is_file():
            snapshot.markers.clear()
            revision = snapshot.dump()
        if mode in ("PZ","SENS","TF") and len(plot.rows)==1:
            plot.title += " · operating point table"
        if mode=="FOURIER":
            from .design_studies import fourier_data, fourier_table
            summary, harmonics = fourier_data(folder/"stdout.log")
            if harmonics:
                title = "Fourier harmonics"
                page = QWidget()
                page.title, page.revision = title, snapshot.dump(include_label_styles=False)
                layout = QVBoxLayout(page)
                layout.addWidget(QLabel(summary))
                layout.addWidget(fourier_table(harmonics,page))
                self.plot_pages.addTab(page,title)
                magnitude_unit = next((unit for name,unit in zip(plot.names,plot.units)
                                       if name.lower()==f"v({snapshot.profiles[snapshot.active].output_node.lower()})"),"")
                plot = Plot("Fourier spectrum",["frequency","harmonic magnitude"],["frequency",magnitude_unit],
                            [[float(row[1]),float(row[2])] for row in harmonics])
                spectrum = self.add_plot_page(plot,page.revision,[1])
                self.wave, self.run_revision = spectrum.wave, page.revision
                spectrum.wave.x_scale = "Linear"
                self.open_plots()
                return
        self.show_plot(plot, revision, operating_point=operating_point,
                       open_window=mode not in ("OP", "DC"))
        dataset = folder / "dataset.json"
        if dataset.is_file():
            try:
                self.plot_pages.currentWidget().measurement_results = json.loads(
                    dataset.read_text(encoding="utf-8")).get("measurements", {})
            except (OSError, ValueError):
                pass
        if self.active_readings:
            self.report_bias = [self.bias_list.item(i).text() for i in range(self.bias_list.count())]
            self.bias_dock.show()

    def open_ac_source(self):
        self.return_to_schematic()
        sources = [part for part in self.project.parts if part.kind in "VI"]
        if not sources:
            self.statusBar().showMessage("Place a voltage or current source to drive the sweep.", 6000)
            return
        if len(sources) > 1:
            refs = [part.ref for part in sources]
            ref, accepted = QInputDialog.getItem(self, "Edit AC source", "Source", refs, 0, False)
            if not accepted:
                return
            source = sources[refs.index(ref)]
        else:
            source = sources[0]
        self.select(source)
        self.properties_dock.show()
        self.inspector_tabs.setCurrentIndex(0)
        self.parameter_section.setChecked(True)
        field = self.source_form.findChild(QLineEdit, "acMagnitude")
        field.setFocus()
        field.selectAll()

    def show_plot(self, plot, revision, *, operating_point=None, open_window=True):
        measurements = []
        snapshot = None
        if revision is not None:
            try:
                snapshot = Project.load(revision)
                revision = snapshot.dump(include_label_styles=False)
                netlist(snapshot, measurements)
            except (KeyError, TypeError, ValueError):
                measurements.clear()
        self.marker_values = {}
        if operating_point and len(plot.rows)==1:
            selected = []
            for index,measurement in enumerate(measurements):
                columns = plot.marker_columns([measurement])
                selected.extend(columns)
                if columns:
                    self.marker_values[index] = plot.rows[0][columns[0]].real
        else:
            selected = plot.marker_columns(measurements)
        self.readings_revision = revision
        self.readings = None
        if operating_point and len(plot.rows) == 1:
            self.readings = bias_readings(plot, operating_point)
            selected = trim_bias_vectors(plot, operating_point, selected)
        page = self.add_plot_page(plot, revision, selected or None)
        if revision and snapshot is not None and snapshot.active in snapshot.plot_layouts:
            from .studies import restore_layout
            restore_layout(page, snapshot.plot_layouts[snapshot.active])
            if operating_point and selected:
                for column in selected:
                    if not any(column in sub.wave.columns for sub in page.subplots):
                        traces = page.subplots[0].traces
                        traces.item(column).setCheckState(Qt.CheckState.Checked)
        self.wave, self.run_revision = page.wave, revision
        if snapshot is not None and snapshot.profiles[snapshot.active].mode == "AC":
            from circuitbench.waveforms import ac_excitation_missing
            if ac_excitation_missing(snapshot):
                page.show_notice("No AC source is driving this sweep. Set a nonzero AC magnitude and rerun.",
                                 "Edit source…", self.open_ac_source)
        self.refresh()
        if open_window:
            self.open_plots()
        else:
            self.plot_window.hide()

    def return_to_schematic(self):
        self.plot_window.hide()
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        self.canvas.setFocus()

    def open_plots(self):
        self.plot_toolbar.reflow()
        self.plot_window.show()
        self.plot_window.raise_()
        self.plot_window.activateWindow()
        page = self.plot_pages.currentWidget()
        if isinstance(page, PlotReportPage):
            page.wave.setFocus()
        else:
            self.plot_pages.setFocus()

    def run_plot_command(self, command):
        if command == "return":
            self.return_to_schematic()
            return
        tabs = self.plot_pages
        index = tabs.currentIndex()
        if command == "add_page":
            self.duplicate_plot_page()
        elif command == "close_page":
            self.close_plot_page(index)
        elif command in ("next_page", "previous_page") and tabs.count():
            step = 1 if command == "next_page" else -1
            tabs.setCurrentIndex((index + step) % tabs.count())
        else:
            page = tabs.currentWidget()
            if not isinstance(page, PlotReportPage):
                return
            page.run_keyboard_command(command)
            return
        page = tabs.currentWidget()
        if isinstance(page, PlotReportPage):
            page.wave.setFocus()

    def sync_plot_page_tools(self,index):
        page = self.plot_pages.widget(index)
        self.plot_page_tools.setCurrentWidget(getattr(page,"page_controls",self.empty_plot_page_tools))
        self.plot_page_tools.setVisible(hasattr(page,"page_controls"))
        self.plot_toolbar.reflow()

    def add_plot_page(self, plot, revision, selected=None):
        page = PlotReportPage(plot, selected)
        page.trace_selected.connect(self.highlight_plot_trace)
        page.revision = revision
        page.title = plot.title
        self.plot_page_tools.addWidget(page.page_controls)
        index = self.plot_pages.addTab(page, page.title)
        self.plot_pages.setCurrentIndex(index)
        return page

    def duplicate_plot_page(self):
        from .desktop04 import fresh_page
        fresh_page(self)

    def rename_plot_page(self, index):
        page = self.plot_pages.widget(index)
        if page is not None:
            name, accepted = QInputDialog.getText(self.plot_window, "Name plot page", "Title", text=page.title)
            if accepted and name.strip():
                page.title = name.strip()
                self.refresh()

    def close_plot_page(self, index):
        page = self.plot_pages.widget(index)
        if page is None:
            return
        self.plot_pages.removeTab(index)
        if hasattr(page,"page_controls"):
            self.plot_page_tools.removeWidget(page.page_controls)
            page.page_controls.deleteLater()
        if getattr(page,"plot",None) is self.wave.plot and hasattr(page,"wave"):
            current = self.plot_pages.currentWidget()
            if not hasattr(current,"wave"):
                current = next((self.plot_pages.widget(i) for i in range(self.plot_pages.count())
                                if hasattr(self.plot_pages.widget(i),"wave")),None)
            self.wave = current.wave if current is not None else Waveform()
            self.run_revision = current.revision if current is not None else None
        page.deleteLater()
        self.refresh()

    def open_waveform(self):
        name, _ = QFileDialog.getOpenFileName(self, "Open waveform", filter="ngspice raw file (*.raw)")
        if name:
            try:
                path = Path(name)
                snapshot = path.with_name("project.cwb")
                if path.name == "result.raw" and snapshot.exists() and path.with_name("operating-point.json").exists():
                    self.show_run_result(path.parent, snapshot.read_text(encoding="utf-8"))
                    self.open_plots()
                else:
                    self.show_plot(load_plot(path), snapshot.read_text(encoding="utf-8") if snapshot.exists() else None)
            except (OSError, ValueError) as error:
                self.error(str(error))

    def export_plot_page(self,whole_page=True):
        page = self.plot_pages.currentWidget()
        if hasattr(page,"choose_export"):
            page.choose_export(whole_page)
        else:
            self.error("Open a simulation plot first.")

    def export_waveform(self):
        page = self.plot_pages.currentWidget()
        plot = page.wave.plot if hasattr(page,"wave") else self.wave.plot
        if plot is None:
            self.error("Open or generate a waveform first")
            return
        name, _ = QFileDialog.getSaveFileName(self, "Export waveform", filter="CSV (*.csv)")
        if name:
            try:
                plot.export(name)
                self.notify("Waveform exported", Path(name).name, level="success",
                            action=("Open folder", lambda: QDesktopServices.openUrl(
                                QUrl.fromLocalFile(str(Path(name).resolve().parent)))))
            except OSError as error:
                self.error(str(error))

    def closeEvent(self, event):
        if self.process is not None:
            self.error("Cancel the active simulation before closing")
            event.ignore()
        elif not getattr(self,"_workspace_close_approved",False) and not self.confirm_discard():
            event.ignore()
        else:
            controls = getattr(self,"digital_controls",None)
            if controls is not None:
                controls.close()
            if self.pending_update is not None:
                from .updater import launch_installer

                try:
                    launch_installer(*self.pending_update)
                except OSError as error:
                    QMessageBox.warning(self, "CircuitBench update", str(error))
                    event.ignore()
                    return
                self.pending_update = None
            self.live_timer.stop()
            self.flow_timer.stop()
            self.stop_live_dc()
            event.accept()


def main():
    smoke_test = len(sys.argv) == 3 and sys.argv[1] == "--smoke-test"
    application = QApplication(sys.argv[:1] if smoke_test else sys.argv)
    application.setApplicationName("CircuitBench")
    application.setProperty("circuitbenchPluginSafeMode", pref("plugins_safe_mode", False))
    application.setApplicationVersion(VERSION)
    application.setStyle("Fusion")
    font = application.font()
    font.setFamily("Segoe UI")
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * pref("ui_scale", 100) / 100)
    application.setFont(font)
    application.setWindowIcon(QIcon(str(RUNTIME / "CircuitBench.ico")))
    from .workspace import Workspace
    window = Workspace()
    from PyQt6.QtGui import QCursor

    screen = application.screenAt(QCursor.pos()) or application.primaryScreen()
    if screen is not None:
        work_area = screen.availableGeometry()
        window.resize(window.size().boundedTo(work_area.size()))
    window.show()
    if screen is not None:
        frame = window.frameGeometry()
        frame.moveCenter(work_area.center())
        window.move(frame.topLeft())
    if smoke_test:
        from .smoke_test import verify

        return verify(application, window.tabs.currentWidget(), Path(sys.argv[2]))
    return application.exec()
