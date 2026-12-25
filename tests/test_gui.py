import os
from pathlib import Path
import tempfile
import unittest
from tests.test_workbench import QUCS_REFERENCE, SOLVER, STARTER_ROOT
from circuitbench.waveforms import Plot

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtCore import QPoint, QPointF, Qt, QTimer
    from PyQt6.QtGui import QColor, QImage
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QCheckBox, QComboBox, QSpinBox
    from circuitbench_gui.app import QApplication, Editor, example
except ModuleNotFoundError as error:
    if error.name != "PyQt6":
        raise
    QApplication = None


@unittest.skipUnless(QApplication, "Install PyQt6 to run GUI tests")
class GuiTests(unittest.TestCase):
    def test_connected_subcircuit_resize_snaps_and_preserves_wiring(self):
        from circuitbench.model import Part, Project, connectivity

        editor = self.window
        project = editor.project
        block = Part("X1", "X", 0, 0, "test", port_names=["IN", "OUT"])
        source = Part("V1", "V", -12, 0, "1")
        project.parts = [block, source]
        project.subcircuits["test"] = {"ports": ["IN", "OUT"], "body": ["R1 IN OUT 1k"]}
        project.wires = [(source.pins()[1], block.pins()[0])]
        editor.refresh()
        original = project.dump()
        self.click(0, 0)
        self.drag((2, 0), (6, 0))
        self.assertEqual((block.x, block.y, block.box_size), (2, 0, (4, 1)))
        self.assertEqual(block.pins()[0], (-3, 0))
        self.drag((-2, 0), (-6, 0))
        nodes = connectivity(project)
        self.assertEqual(nodes[block.pins()[0]], nodes[source.pins()[1]])
        self.assertEqual(Project.load(project.dump()).parts[0].pins(), block.pins())
        editor.restore(editor.undo_stack, editor.redo_stack)
        self.assertEqual(editor.project.parts[0].box_size, [4, 1])
        editor.restore(editor.undo_stack, editor.redo_stack)
        self.assertEqual(editor.project.dump(), original)
        editor.restore(editor.redo_stack, editor.undo_stack)
        self.assertEqual(editor.project.parts[0].box_size, [4, 1])
        self.click(2, 0)
        self.drag((6, 1), (10, 2), Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier)
        resized = editor.project.parts[0]
        self.assertEqual((resized.x, resized.y, resized.box_size), (2, 0, (8, 2)))
        checkpoint = editor.project.dump()
        canvas = editor.canvas
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=self.pixel(10, 2))
        QTest.mouseMove(canvas, self.pixel(12, 4))
        QTest.keyClick(canvas, Qt.Key.Key_Escape)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self.pixel(12, 4))
        self.assertEqual(editor.project.dump(), checkpoint)

    def test_digital_waveform_lanes_expand_buses_and_inspect_values(self):
        from circuitbench_gui import digital_canvas

        editor = self.window
        editor.digital_traces = {"clock":[(0,"0"),(5000,"1")],
                                 "data":[(0,"1010"),(5000,"0011")]}
        editor.digital_shown_until = 10000
        digital_canvas.waveforms(editor)
        page = editor.digital_waveform_page
        view = page.lane_view
        QTest.qWait(20)
        labels = lambda: {item.text() for item in editor.digital_waveform_scene.items() if hasattr(item,"text")}
        self.assertTrue({"A","3","Time","Events"} <= labels())
        bus = view.mapFromScene(QPointF(20,view.header+view.pitch*1.5))
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=bus)
        self.assertTrue({"data[3]","data[0]"} <= labels())
        sample = view.mapFromScene(QPointF(view.gutter+view.chart_width*.25,view.header+10))
        cursor_item = view.cursor_line
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=sample)
        self.assertIs(view.cursor_line, cursor_item)
        self.assertIn("Cursor",page.readout.text())
        page.radix.setCurrentText("Decimal")
        self.assertIn("10",labels())
        editor.plot_window.close()

    def test_digital_waveform_uses_simulation_window_and_plot_tools(self):
        from circuitbench_gui import digital_canvas
        from circuitbench_gui.plotting import PlotReportPage

        editor = self.window
        editor.digital_traces = {"clk":[(0,"0"),(5000,"1")],"probe":[(0,"x"),(5000,"z")]}
        editor.digital_shown_until = 10000
        digital_canvas.waveforms(editor)
        self.assertIs(editor.digital_waveform_dialog,editor.plot_window)
        self.assertIs(editor.plot_pages.currentWidget(),editor.digital_waveform_page)
        digital_canvas.open_numeric_plot(editor)
        self.assertIsInstance(editor.plot_pages.currentWidget(),PlotReportPage)
        self.assertIn("logic",editor.plot_pages.currentWidget().plot.units)
        editor.plot_window.close()

    def test_saved_testbench_editor_keeps_radix_and_validates_rows(self):
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget
        from unittest.mock import patch
        from circuitbench_gui.digital_testbench import configure
        from tests.test_digital_testbench import inverter_bench

        project = inverter_bench()
        saved = project.analysis_plan["digital"]["testbench"]

        def edit(dialog):
            tabs = dialog.findChild(QTabWidget)
            vectors = [tabs.widget(0),tabs.widget(1)]
            self.assertEqual(vectors[0].rows(),saved["stimuli"])
            self.assertEqual(vectors[1].rows(),saved["expected"])
            vectors[1].table.item(2,2).setText("4")
            buttons = dialog.findChild(QDialogButtonBox)
            buttons.button(QDialogButtonBox.StandardButton.Save).click()
            return dialog.result()

        with patch.object(QDialog,"exec",edit):
            result = configure(self.window,project,"20ns",saved)
        self.assertEqual(result["expected"][-1],["7ns","y","4",16])
        self.assertEqual(saved["expected"][-1],["7ns","y","5",16])

    def test_import_verilog_from_canvas_testbench_dialog(self):
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QTabWidget
        from unittest.mock import patch
        from circuitbench_gui.digital_testbench import configure
        from tests.test_digital_testbench import inverter_bench

        source = "module my_bench; initial $finish; endmodule"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bench.sv"
            path.write_text(source, encoding="utf-8")

            def edit(dialog):
                tabs = dialog.findChild(QTabWidget)
                tabs.setCurrentIndex(2)
                chooser = next(button for button in dialog.findChildren(QPushButton)
                               if button.text() == "Import Verilog…")
                chooser.click()
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                return dialog.result()

            with patch.object(QDialog, "exec", edit), patch(
                    "circuitbench_gui.digital_testbench.QFileDialog.getOpenFileName",
                    return_value=(str(path), "")):
                result = configure(self.window, inverter_bench(), "20ns", {})
        self.assertEqual(result, {"verilog_source": source, "verilog_top": "my_bench"})

    def test_main_canvas_testbench_result_opens_its_captured_waveforms(self):
        from PyQt6.QtWidgets import QDialog, QPushButton, QTableWidget
        from unittest.mock import patch
        from circuitbench_gui.analysis_setup import setup
        from tests.test_digital_testbench import inverter_bench

        editor = self.window
        editor.project = inverter_bench()
        original = editor.project.analysis_plan["digital"]["testbench"]

        def choose_testbench(dialog):
            backend = next(box for box in dialog.findChildren(QComboBox) if box.findData("digital")>=0)
            mode = next(box for box in dialog.findChildren(QComboBox) if box.findData("testbench")>=0)
            backend.setCurrentIndex(backend.findData("digital"))
            mode.setCurrentIndex(mode.findData("testbench"))
            self.assertTrue(next(button for button in dialog.findChildren(QPushButton)
                                 if button.text()=="Edit testbench…").isEnabled())
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog,"exec",choose_testbench):
            setup(editor)
        self.assertEqual(editor.project.analysis_plan["digital"]["testbench"],original)
        # Force one mismatching result to exercise the displayed failure fields.
        editor.project.analysis_plan["digital"]["testbench"]["expected"][-1][2] = "4"
        editor.run()
        for _ in range(80):
            if editor.testbench_report_action is not None:
                break
            QTest.qWait(25)
        self.assertIsNotNone(editor.testbench_report_action)
        self.assertFalse(editor.output_dock.isVisible())
        editor._notification.action.click()
        result = None
        for _ in range(80):
            result = next((dialog for dialog in editor.findChildren(QDialog)
                           if dialog.windowTitle()=="Digital testbench results"),None)
            if result is not None:
                break
            QTest.qWait(25)
        self.assertIsNotNone(result)
        try:
            table = result.findChild(QTableWidget)
            self.assertEqual([table.item(2,col).text() for col in range(5)],
                             ["7000","y","0100","0101","FAIL"])
            button = next(button for button in result.findChildren(QPushButton)
                          if button.text()=="Open waveforms")
            button.click()
            self.assertTrue(editor.digital_waveform_dialog.isVisible())
            self.assertIn((7000,"0101"),editor.digital_traces["y"])
        finally:
            result.close()
            if getattr(editor,"digital_waveform_dialog",None) is not None:
                editor.digital_waveform_dialog.close()

    def test_live_waveform_draws_internal_edges_between_canvas_commands(self):
        from PyQt6.QtWidgets import QPushButton
        from circuitbench_gui import digital_canvas
        from tests.test_hdl_live import canvas_pulse, have_icarus

        if not have_icarus():
            self.skipTest("Icarus Verilog missing")
        editor = self.window
        editor.project,source,chip = canvas_pulse()

        def wait_for(condition):
            for _ in range(100):
                if condition():
                    return
                QTest.qWait(30)
            self.fail("Live HDL waveform did not receive the expected transition")

        digital_canvas.interactive(editor,"1ns")
        controls = editor.digital_controls
        name = f"{chip.ref}.delayed"
        try:
            wait_for(lambda: editor.canvas_digital_session is not None)
            actions = {button.text():button for button in controls.findChildren(QPushButton)}
            actions["Live waveforms"].click()
            editor.digital_waveform_filter.setText(name)
            digital_canvas.toggle(editor,source)
            wait_for(lambda: editor.digital_values["trigger"]=="1")
            self.assertEqual(editor.digital_values["output"],"0")
            actions["Run / Resume"].click()
            wait_for(lambda: (5.625,"0") in editor.digital_traces.get(name,[]))
            actions["Pause"].click()
            self.assertEqual(editor.digital_values["output"],"0")
            tips = {item.toolTip() for item in editor.digital_waveform_scene.items()}
            self.assertIn(f"{name} → 1 at 3.375 ps",tips)
            self.assertIn(f"{name} → 0 at 5.625 ps",tips)
        finally:
            if editor.digital_controls is not None:
                controls.close()
            if getattr(editor,"digital_waveform_dialog",None) is not None:
                editor.digital_waveform_dialog.close()

    def test_canvas_live_hdl_process_retains_counter_state(self):
        from PyQt6.QtWidgets import QPushButton
        from circuitbench_gui import digital_canvas
        from tests.test_hdl_live import canvas_counter, have_icarus

        if not have_icarus():
            self.skipTest("Icarus Verilog missing")
        editor = self.window
        editor.project, refs = canvas_counter()
        parts = {part.ref:part for part in editor.project.parts}

        def wait_for(condition):
            for _ in range(100):
                if condition():
                    return
                QTest.qWait(30)
            self.fail("Live HDL UI did not report the expected state")

        digital_canvas.interactive(editor,"20ns")
        controls = editor.digital_controls
        try:
            wait_for(lambda: editor.canvas_digital_session is not None)
            simulation = editor.canvas_digital_session
            process = simulation.simulator
            self.assertEqual(editor.digital_values["count"],"0000")
            for index,signal in enumerate(("reset","en","clk","clk","clk"),1):
                digital_canvas.toggle(editor,parts[refs[signal]])
                wait_for(lambda: simulation.time==index)
            wait_for(lambda: editor.digital_values["count"]=="0010")
            stop = next(button for button in controls.findChildren(QPushButton) if button.text()=="Stop")
            stop.click()
            wait_for(lambda: not process.running)
        finally:
            if editor.digital_controls is not None:
                editor.digital_controls.close()

    def test_native_interactive_controls_preserve_state(self):
        from PyQt6.QtWidgets import QPushButton
        from circuitbench.model import Project
        from circuitbench_gui import digital_canvas
        from tests.test_digital_schematic import block, connect

        editor = self.window
        editor.project = Project()
        source = block(editor.project,"INPUT",0,0,initial="1")
        gate = block(editor.project,"NOT",10,0)
        connect(editor.project,source.pins()[0],"a")
        connect(editor.project,gate.pins()[0],"a")
        connect(editor.project,gate.pins()[1],"y")
        digital_canvas.interactive(editor,"100ns")
        controls = editor.digital_controls
        actions = {button.text():button for button in controls.findChildren(QPushButton)}
        session = editor.canvas_digital_session
        self.assertEqual(session.values["y"],"0")
        actions["Step event"].click()
        digital_canvas.toggle(editor,source)
        self.assertIs(editor.canvas_digital_session,session)
        self.assertEqual(session.values["y"],"1")
        actions["Run / Resume"].click()
        actions["Pause"].click()
        self.assertIs(editor.canvas_digital_session,session)
        actions["Stop"].click()
        self.assertIsNone(editor.canvas_digital_session)

    def test_edit_child_canvas_and_digital_analysis_setup(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox
        from circuitbench.model import Project
        from circuitbench_gui.analysis_setup import setup
        from circuitbench_gui import hierarchy_editor

        editor = self.window
        editor.project = Project()
        hierarchy_editor.create(editor)
        editor.place_part((0,0))
        part = editor.project.parts[-1]
        self.assertEqual(part.kind,"X")

        def edit_embedded(dialog):
            sheet = dialog.findChild(Editor)
            self.assertIs(sheet.centralWidget(),sheet.canvas)
            sheet.set_mode("DL")
            sheet.placement_value = "NOT"
            sheet.place_part((0,0))
            controls = dialog.findChild(QDialogButtonBox)
            controls.button(QDialogButtonBox.StandardButton.Save).click()
            return dialog.result()

        with patch.object(QDialog,"exec",edit_embedded):
            hierarchy_editor.open_child(editor,part)
        self.assertEqual(editor.project.subcircuits[part.value]["source"]["parts"][0]["value"],"NOT")

        def select_digital(dialog):
            for combo in dialog.findChildren(QComboBox):
                index = combo.findData("digital")
                if index>=0:
                    combo.setCurrentIndex(index)
                index = combo.findData("interactive")
                if index>=0:
                    combo.setCurrentIndex(index)
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog,"exec",select_digital):
            setup(editor)
        loaded = Project.load(editor.project.dump())
        self.assertEqual(loaded.analysis_plan["digital"]["mode"],"interactive")
        self.assertEqual(loaded.analysis_plan["digital"]["backend"],"digital")

    def test_main_canvas_digital_library_and_verilog_import(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QFileDialog, QInputDialog
        from circuitbench.model import Project
        from circuitbench_gui import digital_canvas

        editor = self.window
        editor.project = Project()
        editor.focus_digital_library()
        self.assertEqual(editor.category.currentText(),"Digital · Gates")
        gate = next(editor.library.item(i) for i in range(editor.library.count())
                    if editor.library.item(i).text()=="XOR gate")
        editor.choose_part(gate)
        editor.place_part((0,0))
        self.assertEqual(editor.project.parts[0].value,"XOR")
        self.assertTrue(editor.canvas.symbol_thumbnail(editor.project.parts[0]).width())
        source = Path(__file__).resolve().parents[1] / "examples/digital/alarm_clock.v"
        with patch.object(QFileDialog,"getOpenFileNames",return_value=([str(source)],"")), \
                patch.object(QInputDialog,"getItem",return_value=("alarm_clock.v  ·  alarm_clock",True)), \
                patch.object(QDialog,"exec",return_value=QDialog.DialogCode.Accepted):
            digital_canvas.import_module(editor)
        editor.place_part((15,0))
        result = Project.load(editor.project.dump())
        part = result.parts[-1]
        self.assertEqual(part.digital["top"],"alarm_clock")
        self.assertIn("alarm",part.port_names)
        self.assertEqual(len(part.pins()),len(part.digital["pins"]))
        self.assertIs(editor.centralWidget(),editor.canvas)

    def test_inspector_color_resets_canonical_preview_and_enter(self):
        from dataclasses import replace
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QPushButton, QLineEdit

        editor = self.window
        editor.project = example()
        part = next(part for part in editor.project.parts if part.ref == "R1")
        editor.select(part)
        editor.properties_dock.show()
        preview = editor.canvas.symbol_thumbnail(part).toImage()
        rotated = editor.canvas.symbol_thumbnail(replace(part, rotation=1)).toImage()
        self.assertEqual(preview, rotated)
        editor.ref.setText("R9")
        QTest.keyClick(editor.ref, Qt.Key.Key_Return)
        self.assertEqual(part.ref, "R9")
        part.label_style["color"] = "#ff0000"
        editor.project.element_colors["R9"] = "#1188cc"

        def reset_color(dialog, label):
            button = next(button for button in dialog.findChildren(QPushButton)
                          if button.accessibleName() == label)
            button.click()
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", lambda dialog: reset_color(dialog, "Reset symbol color")):
            editor.edit_label_appearance()
        self.assertNotIn("symbol_color", part.label_style)
        self.assertNotIn("R9", editor.project.element_colors)
        self.assertEqual(part.label_style["color"], "#ff0000")
        with patch.object(QDialog, "exec", lambda dialog: reset_color(dialog, "Reset text color")):
            editor.edit_label_appearance()
        self.assertNotIn("color", part.label_style)

        source = next(part for part in editor.project.parts if part.kind == "V")
        editor.select(source)
        ac = editor.source_form.findChild(QLineEdit, "acMagnitude")
        ac.setText("3")
        QTest.keyClick(ac, Qt.Key.Key_Return)
        self.assertIn("AC 3", source.value)

    def test_commands_dock_and_minimap_toggle(self):
        from PyQt6.QtCore import QSettings

        editor = self.window
        editor.project = example()
        tools = editor.workbench_tools
        with tempfile.TemporaryDirectory() as folder:
            original = editor.theme_settings
            editor.theme_settings = QSettings(str(Path(folder) / "workbench.ini"), QSettings.Format.IniFormat)
            try:
                editor.canvas.cell = 35
                tools.minimap_action.setChecked(False)
                self.assertTrue(tools.minimap.isHidden())
                tools.minimap_action.setChecked(True)
                self.assertFalse(tools.minimap.isHidden())
                self.assertIs(editor.centralWidget(), editor.canvas)
                self.assertIsNone(tools.command_bar)
                self.assertFalse(editor.output_dock.isVisible())
                console = tools.open_commands("describe()")
                self.assertEqual([editor.tabs.tabText(i) for i in range(editor.tabs.count())],
                                 ["Command", "Diagnostics", "Results", "Netlist"])
                self.assertIs(editor.tabs.currentWidget(), tools.command_tab)
                self.assertTrue(editor.output_dock.isVisible())
                self.assertEqual(console.input.text(), "describe()")
                editor.show_output_tab("Diagnostics")
                self.assertFalse(console.isVisible())
                self.assertIs(tools.open_commands(), console)
            finally:
                editor.theme_settings = original

    def test_command_palette_prefills_scripting_example(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QListWidget, QLineEdit

        editor = self.window

        def choose_example(dialog):
            dialog.findChild(QLineEdit).setText("set component value")
            item = dialog.findChild(QListWidget).currentItem()
            self.assertTrue(item.text().startswith("Set component value"))
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", choose_example):
            editor.workbench_tools.open_palette()
        self.assertEqual(editor.tabs.tabText(editor.tabs.currentIndex()), "Command")
        self.assertEqual(editor.workbench_tools.command_bar.input.text(), 'set_value("R1", "2k")')

    def test_palette_and_console_share_native_python(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QListWidget, QLineEdit

        editor = self.window
        editor.project = example()
        tools = editor.workbench_tools

        def choose(query, expected):
            def select(dialog):
                dialog.findChild(QLineEdit).setText(query)
                item = dialog.findChild(QListWidget).currentItem()
                self.assertTrue(item.text().startswith(expected))
                return QDialog.DialogCode.Accepted
            with patch.object(QDialog, "exec", select):
                tools.open_palette()

        choose("cb.component.get", "cb.component.get")
        console = tools.command_bar
        self.assertEqual(console.input.text(), 'component.get("R1")')
        console.submit()
        self.assertIn("Part(ref='R1'", console.transcript.toPlainText())
        console.input.setText('cb.component.edit("R1", value=str(99))')
        console.submit()
        self.assertEqual(next(p.value for p in editor.project.parts if p.ref == "R1"), "99")
        for line in ("from math import sqrt", "values = []", "for value in (4, 9):",
                     "    values.append(sqrt(value))", ""):
            console.input.setText(line)
            console.submit()
        choose("> print(values)", "Run Python")
        self.assertEqual(console.transcript.toPlainText().splitlines()[-1], "[2.0, 3.0]")

    def test_schematic_clipboard_shortcuts(self):
        editor = self.window
        editor.replace(example())
        editor.activateWindow()
        editor.canvas.setFocus()
        self.application.processEvents()
        original = editor.project.dump()
        editor.set_selection({1, 2}, {1}, set())
        def key(letter):
            QTest.keyClick(editor.canvas, letter, Qt.KeyboardModifier.ControlModifier)
            self.application.processEvents()
        key(Qt.Key.Key_C)
        self.assertEqual(editor.project.dump(), original)
        key(Qt.Key.Key_V)
        self.assertEqual(len(editor.project.parts), 7)
        self.assertEqual(len(editor.project.wires), 4)
        self.assertEqual(editor.selected_parts, {5, 6})
        self.assertEqual(editor.project.parts[5].pins()[1], editor.project.wires[-1][0])
        key(Qt.Key.Key_D)
        self.assertEqual(len({p.ref for p in editor.project.parts}), 9)
        key(Qt.Key.Key_X)
        self.assertEqual(len(editor.project.parts), 7)
        key(Qt.Key.Key_Z)
        self.assertEqual(len(editor.project.parts), 9)
        editor.set_selection(set(), {0}, set())
        key(Qt.Key.Key_D)
        self.assertEqual(len(editor.project.wires), 6)
        key(Qt.Key.Key_V)
        self.assertEqual(len(editor.project.parts), 11)

    def test_state_viewer_prefers_captured_registers(self):
        from circuitbench.model import Project
        from circuitbench_gui.digital_tables import selected_signals
        from circuitbench_gui.state_viewer import StateViewer
        from tests.test_digital_schematic import block, connect
        p = Project()
        gate = block(p, "DFF", 0, 0)
        connect(p, gate.pins()[-1], "stored")
        self.window.digital_revision = p.dump()
        traces = {"d": [(0, "0"), (2, "1")], "clock": [(0, "0"), (1, "1"), (2, "0")],
                  "stored": [(0, "x"), (1, "0"), (3, "1")]}
        self.assertEqual(selected_signals(self.window, traces), ("stored",))
        viewer = StateViewer(self.window, traces)
        self.assertEqual(viewer.names, ["stored"])
        self.assertEqual(len(viewer.data[0]), 2)
        viewer.use_signals(tuple(traces))
        self.assertEqual(len(viewer.data[0]), 3)
        self.assertEqual(selected_signals(self.window, traces), tuple(traces))
        viewer.deleteLater()

    def test_canvas_ctrl_shift_c_opens_commands_and_text_ctrl_c_copies(self):
        editor = self.window
        editor.activateWindow()
        editor.canvas.setFocus()
        self.application.processEvents()
        QTest.keyClick(editor.canvas, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        console = editor.workbench_tools.command_bar
        self.application.processEvents()
        self.assertIsNotNone(console)
        self.assertTrue(console.isVisible())
        console.input.setText("cb.circuit.describe()")
        console.input.selectAll()
        self.application.processEvents()
        clipboard = self.application.clipboard()
        previous = clipboard.mimeData()
        from PyQt6.QtCore import QMimeData
        snapshot = QMimeData()
        if previous is not None:
            for format_name in previous.formats():
                snapshot.setData(format_name, previous.data(format_name))
        try:
            QTest.keyClick(console.input, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(clipboard.text(), "cb.circuit.describe()")
        finally:
            clipboard.setMimeData(snapshot)
        active_tab = editor.tabs.currentWidget()
        editor.error("Test diagnostic")
        self.assertIs(editor.tabs.currentWidget(), active_tab)
        editor._notification.action.click()
        self.assertIs(editor.tabs.currentWidget(), editor.diagnostics)

    @unittest.skipUnless(SOLVER, "ngspice is needed for a live console simulation")
    def test_python_api_script_undo_and_bode(self):
        editor = self.window
        editor.load_ac_example()
        editor.solver = SOLVER
        console = editor.workbench_tools.open_commands()
        console.input.setText("describe()")
        QTest.keyClick(console.input, Qt.Key.Key_Return)
        self.assertIn("'components'", console.transcript.toPlainText())
        console.input.setText('set_value("R1", "2k")')
        QTest.keyClick(console.input, Qt.Key.Key_Return)
        self.assertEqual(next(p.value for p in editor.project.parts if p.ref == "R1"), "2k")
        editor.restore(editor.undo_stack, editor.redo_stack)
        self.assertEqual(next(p.value for p in editor.project.parts if p.ref == "R1"), "1k")
        with tempfile.TemporaryDirectory() as folder:
            editor.path = Path(folder) / "example.cwb"
            script = Path(folder) / "bode.py"
            script.write_text('result = ac("10", "1k")\nbode(result)\n',
                              encoding="utf-8")
            console.run_script(script)
        self.assertIsNotNone(console.session.latest, console.transcript.toPlainText())
        page = editor.plot_pages.currentWidget()
        self.assertIsNotNone(page, console.transcript.toPlainText())
        self.assertEqual([sub.presentation.currentIndex() for sub in page.subplots], [2, 1])
        editor.plot_window.hide()

    @unittest.skipUnless(SOLVER, "ngspice is needed for scripted run integration")
    def test_scripted_runs_follow_setup_and_publish_results(self):
        import json

        editor = self.window
        editor.project = example()
        editor.solver = SOLVER
        editor.project.profiles["AC sweep"].points = 3
        editor.project.analysis_plan = {"enabled": ["AC sweep"]}
        console = editor.workbench_tools.open_commands()

        with tempfile.TemporaryDirectory() as folder:
            editor.path = Path(folder) / "scripted.cwb"
            console.input.setText('cb.simulate(start="10", end="100")')
            console.submit()
            result = console.session.latest
            self.assertEqual(result.metadata["mode"], "AC")
            self.assertEqual(len(result.frequency), 4)
            self.assertTrue(any(abs(value) > 0 for value in result.voltage("out")))
            self.assertEqual(editor.tabs.tabText(editor.tabs.currentIndex()), "Command")
            self.assertTrue(editor.plot_window.isVisible())
            self.assertIn("Analysis: .ac", editor.results_log.toPlainText())
            self.assertIn("4 samples", console.transcript.toPlainText())
            self.assertNotIn("rows=[", console.transcript.toPlainText())
            self.assertEqual(editor.project.active, "Operating point")
            console.input.setText('cb.simulate(analysis="operating_point")')
            console.submit()
            self.assertEqual(console.session.latest.metadata["mode"], "OP")
            self.assertIn("Analysis: .op", editor.results_log.toPlainText())
            self.assertFalse(editor.plot_window.isVisible())
            statuses = list(editor.runs_root().rglob("status.json"))
            self.assertEqual(len(statuses), 2)
            for status in statuses:
                self.assertEqual(json.loads(status.read_text())["status"], "completed")
                self.assertTrue((status.parent / "dataset.json").is_file())

    def test_desktop_settings_apply_and_restore_preferences(self):
        from PyQt6.QtCore import QSettings
        from circuitbench_gui.settings_dialog import SettingsDialog

        editor = self.window
        original_settings = editor.theme_settings
        original_theme = editor.theme_preference
        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "desktop.ini"), QSettings.Format.IniFormat)
            editor.theme_settings = settings
            try:
                dialog = SettingsDialog(editor, lambda: None)
                self.assertEqual([dialog.categories.item(i).text() for i in range(dialog.categories.count())],
                                 ["Accessibility", "Appearance", "Canvas & Drawing", "CB-Engine",
                                  "Files & Recovery", "Keyboard Shortcuts", "Libraries & Models", "Notifications",
                                  "Performance & Storage", "Plugins", "Project Settings", "Schematic readings",
                                  "Simulation Defaults", "Solver Diagnostics", "Updates & Help",
                                  "Waveforms & Reports", "Workspace"])
                dialog.theme.setCurrentText("Dark")
                self.assertTrue(editor.dark_theme)
                dialog.theme.setCurrentText("Light")
                self.assertFalse(editor.dark_theme)
                dialog.categories.setCurrentRow(3)
                dialog.placement.setCurrentIndex(dialog.placement.findData("top-right"))
                dialog.delay.setValue(3.5)
                self.assertEqual(settings.value("notification_delay_ms", type=int), 3500)
                self.assertEqual(settings.value("notification_placement"), "top-right")
                self.assertEqual(editor.notification_placement_actions.checkedAction().data(), "top-right")
                dialog.close()
                reopened = SettingsDialog(editor, lambda: None)
                self.assertEqual(reopened.placement.currentData(), "top-right")
                self.assertEqual(reopened.delay.value(), 3.5)
                reopened.close()
            finally:
                editor.theme_settings = original_settings
                editor.set_theme(original_theme)

    def test_plot_response_modes_require_frequency_as_x_signal(self):
        editor = self.window
        for axis, expected in (("frequency", True), ("time", False), ("v-sweep", False)):
            with self.subTest(axis=axis):
                plot = Plot(axis, [axis, "v(out)"], [axis, "voltage"], [[1, 1], [10, 2]])
                subplot = editor.add_plot_page(plot, None).subplots[0]
                self.assertEqual(subplot.presentation.isEnabled(), expected)
                if expected:
                    subplot.presentation.setCurrentIndex(1)
                    subplot.x_axis.setCurrentIndex(1)
                    self.assertFalse(subplot.presentation.isEnabled())
                    self.assertEqual(subplot.presentation.currentIndex(), 0)
                    self.assertIn("Choose Frequency", subplot.x_axis.toolTip())
                    subplot.x_axis.setCurrentIndex(0)
                    self.assertTrue(subplot.presentation.isEnabled())
                else:
                    self.assertIn("frequency-domain", subplot.x_axis.toolTip())

    def test_notifications_keep_focus_and_offer_keyboard_dismissal(self):
        from PyQt6.QtWidgets import QToolButton

        editor = self.window
        editor.activateWindow()
        editor.canvas.setFocus()
        self.application.processEvents()
        focus = self.application.focusWidget()
        editor.notify("Schematic saved", "divider.cwb", level="success")
        card = editor._notification
        self.assertTrue(card.isVisible())
        self.assertEqual(card.accessibleName(), "Schematic saved")
        self.assertFalse(card.icon.pixmap().isNull())
        self.assertIs(self.application.focusWidget(), focus)
        close = card.findChild(QToolButton, "notificationDismiss")
        close.setFocus()
        QTest.keyClick(close, Qt.Key.Key_Space)
        self.assertFalse(card.isVisible())

        editor.error("Example failure")
        self.assertTrue(card.isVisible())
        self.assertEqual(card.icon.accessibleName(), "Error")
        self.assertFalse(card.timer.isActive())
        self.assertIn("Example failure", editor.log.toPlainText())
        self.assertFalse(editor.output_dock.isVisible())
        card.action.click()
        self.assertIs(editor.tabs.currentWidget(), editor.diagnostics)
        self.assertTrue(editor.output_dock.isVisible())

    def test_notification_action_opens_results_and_history_retains_message(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QPlainTextEdit, QPushButton

        editor = self.window
        editor.notify("Simulation complete", "Results are ready.", level="success",
                      action=("Show results", lambda: editor.show_output_tab("Results")))
        card = editor._notification
        self.assertTrue(card.action.isVisible())
        self.assertEqual(card.action.accessibleName(), "Show results")
        card.action.click()
        self.assertFalse(card.isVisible())
        self.assertTrue(editor.output_dock.isVisible())
        self.assertEqual(editor.tabs.tabText(editor.tabs.currentIndex()), "Results")
        shown = []

        def inspect(dialog):
            history = dialog.findChild(QPlainTextEdit)
            shown.append(history.toPlainText())
            next(button for button in dialog.findChildren(QPushButton)
                 if button.text() == "Clear history").click()
            self.assertIn("No notifications", history.toPlainText())

        with patch.object(QDialog, "exec", new=inspect):
            editor.show_notification_history()
        self.assertIn("Results are ready.", shown[0])
        self.assertEqual(editor.notification_history, [])

    def test_invalid_part_value_appears_inline_and_clears_on_edit(self):
        editor = self.window
        editor.project = example()
        part = next(part for part in editor.project.parts if part.ref == "R1")
        editor.select(part)
        editor.properties_dock.show()
        editor.value.setText("-1")
        self.assertFalse(editor.apply_part())
        self.assertTrue(editor.inspector_validation.isVisible())
        self.assertIn("positive", editor.inspector_validation.text())
        self.assertIn("positive", editor.log.toPlainText())
        self.assertEqual(part.value, "1k")
        editor.value.setText("2k")
        self.assertFalse(editor.inspector_validation.isVisible())
        self.assertTrue(editor.apply_part())
        self.assertEqual(part.value, "2k")

    def test_notification_paints_in_main_window_on_first_show(self):
        from circuitbench_gui.desktop_theme import desktop_colors

        editor = self.window
        editor.notify("Schematic saved", "divider.cwb", level="success")
        card = editor._notification
        self.application.processEvents()
        origin = card.icon.mapTo(editor, QPoint(0, 0))
        image = editor.grab().toImage()
        scale = image.devicePixelRatio()
        colors = {
            image.pixelColor(round((origin.x() + x) * scale), round((origin.y() + y) * scale)).name()
            for x in range(4, 19) for y in range(4, 19)
        }
        self.assertIn(desktop_colors(editor.dark_theme)["success"].lower(), colors)

    def test_first_plot_toolbar_wraps_and_notifications_stay_in_editor(self):
        from unittest.mock import patch
        from PyQt6.QtCore import QEvent
        from circuitbench_gui.notifications import Notification

        editor = self.window
        page = editor.add_plot_page(
            Plot("AC", ["frequency", "v(out)"], ["frequency", "voltage"], [[1, 1], [10, 2]]), None
        )
        editor.open_plots()
        self.application.processEvents()
        toolbar = editor.plot_toolbar
        self.assertFalse(toolbar.wide)
        self.assertGreaterEqual(page.page_controls.width(), page.page_controls.minimumSizeHint().width())
        editor.notify("Simulation complete", "Results are ready.", level="success")
        self.assertEqual(editor.plot_window.findChildren(Notification), [])
        self.assertFalse(editor._notification.timer.isActive())
        editor.return_to_schematic()
        card = editor._notification
        with patch.object(card, "underMouse", return_value=False), patch.object(
                editor, "isActiveWindow", return_value=True):
            card.eventFilter(editor, QEvent(QEvent.Type.WindowActivate))
            QTest.qWait(20)
            self.assertTrue(card.timer.isActive())
        self.assertIs(editor._notification.parentWidget(), editor)
        self.assertTrue(editor.rect().contains(editor._notification.geometry()))
        self.assertFalse(any(action.text().replace("&", "") == "Digital"
                             for action in editor.menuBar().actions()))

    def test_notification_placement_defaults_and_persists_across_windows(self):
        from unittest.mock import patch

        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QMenu

        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.Format.IniFormat)
            with patch("circuitbench_gui.app.QSettings", return_value=settings):
                editor = Editor()
                editor.show()
                try:
                    self.application.processEvents()
                    editor.notify("Saved", "divider.cwb")
                    card = editor._notification
                    self.assertEqual(card.duration, 2000)
                    self.assertEqual(card.x(), 6)
                    self.assertEqual(card.geometry().bottom(), editor.height() - 5)
                    menu = next(item for item in editor.findChildren(QMenu)
                                if item.title() == "Notification placement")
                    self.assertEqual(len(menu.actions()), 4)
                    self.assertEqual(next(item.text() for item in menu.actions() if item.isChecked()),
                                     "Bottom left")
                    next(item for item in menu.actions() if item.text() == "Top right").trigger()
                    self.assertEqual(card.y(), 4)
                    self.assertEqual(card.geometry().right(), editor.width() - 7)
                    with patch("circuitbench_gui.app.QInputDialog.getDouble", return_value=(3.5, True)):
                        editor.edit_notification_delay()
                    editor.notify("Saved", "divider.cwb")
                    self.assertEqual(card.duration, 3500)
                    card.timer.start(20)
                    QTest.qWait(400)
                    self.assertFalse(card.isVisible())
                    reopened = Editor()
                    self.assertEqual(reopened.notification_delay_ms, 3500)
                    self.assertEqual(reopened.notification_placement, "top-right")
                    reopened.close()
                finally:
                    editor.close()

    def test_zoomed_graph_pans_without_changing_cursor_or_pins(self):
        from PyQt6.QtGui import QAction

        editor = self.window
        for axis, xs in (("frequency", (10, 100, 1000)), ("time", (0, 1, 2))):
            with self.subTest(axis=axis):
                page = editor.add_plot_page(Plot("Sweep", [axis, "v(out)"], [axis, "voltage"],
                                                [[xs[0], 1], [xs[1], 2], [xs[2], 3]]), None, [1])
                editor.open_plots()
                self.application.processEvents()
                subplot = page.subplots[0]
                wave = subplot.wave
                subplot.zoom_slider.setValue(200)
                wave.cursor, wave.cursor_column = 1, 1
                wave.reference = (0, 1)
                wave.pins.append((1, 1, "Keep"))
                wave.pin_shapes.append("Circle")
                wave.repaint()
                start = wave.screen_axes[0].center().toPoint()
                before = wave.zoom_origin
                end = start + QPoint(18, 18)
                QTest.mousePress(wave, Qt.MouseButton.MiddleButton, pos=start)
                QTest.mouseMove(wave, end)
                QTest.mouseRelease(wave, Qt.MouseButton.MiddleButton, pos=end)
                self.assertLess(wave.zoom_origin[0], before[0])
                self.assertGreater(wave.zoom_origin[1], before[1])
                self.assertEqual(wave.reference, (0, 1))
                self.assertEqual((wave.cursor, wave.cursor_column), (1, 1))
                self.assertEqual(wave.pins, [(1, 1, "Keep")])
                self.assertEqual(wave.zoom, 200)
                pan = next(action for action in page.findChildren(QAction)
                           if action.text() == "Pan with left drag")
                pan.trigger()
                before = wave.zoom_origin
                QTest.mousePress(wave, Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(wave, start - QPoint(18, 18))
                QTest.mouseRelease(wave, Qt.MouseButton.LeftButton, pos=start - QPoint(18, 18))
                self.assertGreater(wave.zoom_origin[0], before[0])
                self.assertLess(wave.zoom_origin[1], before[1])
                self.assertEqual((wave.cursor, wave.cursor_column), (1, 1))
                fit = next(action for action in page.findChildren(QAction) if action.text() == "Fit data")
                fit.trigger()
                self.assertEqual(wave.zoom_origin, (0., 0.))
                self.assertEqual(wave.zoom, 100)

    def test_workbench_palette_precision_and_minimap(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QLineEdit, QWidget

        editor = self.window
        editor.project = example()
        editor.refresh()

        def find_r2(dialog):
            dialog.findChild(QLineEdit).setText("R2")
            return 1

        with patch.object(QDialog, "exec", new=find_r2):
            editor.workbench_tools.open_palette()
        self.assertEqual(editor.selected.ref, "R2")
        editor.canvas.repaint()
        point = (editor.selected.x, editor.selected.y)
        menu = editor.schematic_context_menu(point, QPointF(self.pixel(*point)))
        self.assertIn("Edit value…", [action.text() for action in menu.actions()])
        self.assertIsNone(editor.canvas.findChild(QWidget, "selectionToolbar"))
        QTest.keyClick(editor.value, Qt.Key.Key_Up)
        self.assertEqual(editor.value.text(), "1010")
        self.assertEqual(editor.selected.value, "1k")
        editor.reset_value.trigger()
        self.assertEqual(editor.value.text(), "1k")
        editor.select(None)
        editor.canvas.cell = 45
        editor.canvas.repaint()
        self.application.processEvents()
        minimap = editor.workbench_tools.minimap
        self.assertTrue(minimap.isVisible())
        before = editor.canvas.offset
        QTest.mousePress(minimap, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QTest.mouseMove(minimap, QPoint(50, 45))
        QTest.mouseRelease(minimap, Qt.MouseButton.LeftButton, pos=QPoint(50, 45))
        self.assertNotEqual(editor.canvas.offset, before)

    def test_context_menu_preserves_multi_selection_for_layout_tools(self):
        editor = self.window
        editor.project = example()
        editor.refresh()
        editor.set_selection({1, 2}, set(), set())
        part = editor.project.parts[1]
        point = part.x, part.y
        menu = editor.schematic_context_menu(point, QPointF(self.pixel(*point)))
        self.assertEqual(editor.selected_parts, {1, 2})
        actions = {action.text(): action for action in menu.actions()}
        self.assertTrue(actions["Align horizontally"].isEnabled())
        self.assertFalse(actions["Distribute horizontally"].isEnabled())

    def test_workbench_links_subplots_and_cross_probes(self):
        editor = self.window
        editor.project = example()
        editor.refresh()
        page = editor.add_plot_page(Plot("AC", ["frequency", "v(out)", "i(r1)"],
                                         ["frequency", "voltage", "current"],
                                         [[10, 1, .001], [100, 2, .002], [1000, 3, .003]]), None, [1, 2])
        first = page.subplots[0]
        second = page.add_subplot([1])
        page.active.setCurrentIndex(0)
        page.link_axes.setChecked(True)
        first.zoom_slider.setValue(200)
        self.assertEqual(first.wave.x_view(), second.wave.x_view())
        self.assertEqual(second.wave.zoom, 100)
        first.wave.zoom_origin = (.4, .2)
        first.wave.x_view_changed.emit()
        self.assertEqual(second.wave.x_view(), (.4, 200))
        second.link_group.setChecked(False)
        self.assertIsNone(second.wave.linked_x)
        self.assertTrue(editor.reveal_net_trace("out"))
        self.assertEqual(editor.probed_net, "out")
        first.traces.setCurrentRow(1)
        self.assertEqual(editor.component_highlight.ref, "R1")
        self.assertIsNone(editor.probed_net)

    def test_workbench_saves_and_restores_docks(self):
        from unittest.mock import patch
        from PyQt6.QtCore import QSettings

        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "layout.ini"), QSettings.Format.IniFormat)
            with patch("circuitbench_gui.app.QSettings", return_value=settings):
                editor = Editor()
                editor.show()
                editor.workbench_tools.preset("Draw")
                editor.workbench_tools.save_layout()
                editor.workbench_tools.preset("Debug")
                self.assertTrue(editor.output_dock.isVisible())
                editor.workbench_tools.restore_layout()
                self.assertTrue(editor.library_dock.isVisible())
                self.assertFalse(editor.output_dock.isVisible())
                editor.close()
                reopened = Editor()
                reopened.show()
                self.assertTrue(reopened.library_dock.isVisible())
                self.assertFalse(reopened.output_dock.isVisible())
                reopened.close()

    def test_escape_cancels_placement_from_ribbon_focus(self):
        from PyQt6.QtWidgets import QToolButton
        editor = self.window
        editor.show()
        editor.activateWindow()
        self.application.processEvents()
        for name, mode in (("Ground", "G"), ("Label", "N"), ("Wire", "Wire"), ("Junction", "Junction")):
            button = next(control for control in editor.workspace_ribbon.findChildren(QToolButton)
                          if control.defaultAction() and control.defaultAction().text() == name)
            button.setFocus()
            QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
            self.assertEqual(editor.mode, mode)
            QTest.keyClick(self.application.focusWidget(), Qt.Key.Key_Escape)
            self.assertEqual(editor.mode, "Select")

    def test_engineering_annotation_placement_and_undo(self):
        editor = self.window
        editor.replace(example())
        original = editor.project.dump()
        editor.pending_note = ("I_C", {"engineering":"current","span":[3,0]})
        editor.set_mode("Engineering")
        self.click(0,5)
        self.assertEqual(editor.project.annotations[0][2],"I_C")
        self.assertFalse(editor.canvas.grab().isNull())
        editor.restore(editor.undo_stack, editor.redo_stack)
        self.assertEqual(editor.project.dump(),original)

    def test_annotation_is_created_and_edited_in_place(self):
        from PyQt6.QtCore import QPointF
        from circuitbench_gui.analysis_setup import annotation
        editor = self.window
        editor.show()
        editor.activateWindow()
        self.application.processEvents()
        canvas = editor.canvas
        point = canvas.origin().toPoint()
        anchor = canvas.grid(QPointF(point))
        annotation(editor)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(editor.project.annotations, [])
        QTest.keyClicks(canvas.annotation_editor, "Filter")
        QTest.keyClick(canvas.annotation_editor, Qt.Key.Key_Return)
        self.assertEqual(editor.project.annotations, [[*anchor, "Filter"]])
        QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=point + QPoint(4, -4))
        self.assertEqual(canvas.annotation_editor.text(), "Filter")
        QTest.keyClicks(canvas.annotation_editor, "Discarded")
        QTest.keyClick(canvas.annotation_editor, Qt.Key.Key_Escape)
        self.assertEqual(editor.project.annotations, [[*anchor, "Filter"]])
        self.assertIsNone(canvas.annotation_editor)
        self.assertEqual(editor.mode, "Select")

    def test_workspace_ribbon_reuses_commands_and_restores_classic_tools(self):
        from PyQt6.QtGui import QAction
        from PyQt6.QtWidgets import QToolButton
        editor = self.window
        toggle = next(action for action in editor.findChildren(QAction)
                      if action.text() == "CAD ribbon workspace")
        original = toggle.isChecked()
        try:
            toggle.setChecked(True)
            ribbon = editor.workspace_ribbon
            self.assertFalse(ribbon.isHidden())
            self.assertEqual([ribbon.tabs.tabText(i) for i in range(3)], ["Draw", "Simulate", "View"])
            wire = next(button for button in ribbon.findChildren(QToolButton)
                        if button.defaultAction() is editor.mode_actions["Wire"])
            wire.click()
            self.assertEqual(editor.mode, "Wire")
            self.assertTrue(wire.isChecked())
            ribbon.tabs.setCurrentIndex(1)
            self.assertEqual(ribbon.stack.currentIndex(), 1)
            ribbon.expand.click()
            self.assertTrue(ribbon.stack.isHidden())
            self.assertEqual(editor.mode, "Wire")
            self.assertIsNotNone(next(button for button in ribbon.findChildren(QToolButton)
                                      if button.defaultAction() is editor.run_action))
            toggle.setChecked(False)
            self.assertTrue(ribbon.isHidden())
            self.assertTrue(editor.mode_actions["Wire"].isChecked())
        finally:
            toggle.setChecked(original)

    def test_plot_shortcuts_target_active_subplot_and_preserve_text_input(self):
        editor = self.window
        page = editor.add_plot_page(Plot("Transient", ["time", "v(out)"], ["time", "voltage"],
                                         [[0, 0], [1, 2], [2, 0]]), None, [1])
        page.add_subplot([1])
        editor.open_plots()
        self.application.processEvents()
        first, second = page.subplots
        QTest.keyClick(second.wave, Qt.Key.Key_G)
        self.assertTrue(first.wave.grid_visible)
        self.assertFalse(second.wave.grid_visible)
        QTest.keyClick(second.wave, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(page.expression.hasFocus())
        QTest.keyClicks(page.expression, "g c")
        self.assertEqual(page.expression.text(), "g c")
        self.assertFalse(second.wave.grid_visible)
        self.assertTrue(second.wave.cursor_enabled)

    def test_handwriting_shortcut_can_close_the_window_it_opens(self):
        editor = self.window
        editor.show()
        editor.activateWindow()
        editor.canvas.setFocus()
        self.application.processEvents()
        QTest.keyClick(editor.canvas, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
        self.application.processEvents()
        drawing = editor.handwriting_window
        self.assertIsNotNone(drawing)
        self.assertTrue(drawing.isVisible())
        QTest.keyClick(drawing.focusWidget() or drawing, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
        self.application.processEvents()
        self.assertTrue(editor.handwriting_window is None or not drawing.isVisible())

    def test_study_forms_select_temperature_without_code(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLineEdit, QPlainTextEdit
        from circuitbench_gui.design_studies import trial_setup

        self.window.project = example()
        defaults = {"target":"R1","min":"1k","max":"3k","count":21,"signal":"v(out)",
                    "goal":"5","pass_min":"4.5","pass_max":"5.5"}

        def submit(dialog):
            self.assertFalse(dialog.findChildren(QPlainTextEdit))
            combos = dialog.findChildren(QComboBox)
            combos[0].setCurrentIndex(combos[0].findData("@temperature"))
            self.assertIn("20",[field.text() for field in dialog.findChildren(QLineEdit)])
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            return dialog.result()

        with patch.object(QDialog,"exec",submit):
            for mode in ("Monte Carlo","Optimization"):
                settings = trial_setup(self.window,mode,defaults,["R1","@temperature"])
                self.assertEqual(settings["target"],"@temperature")
                self.assertEqual(settings["max"],"80")

    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = Editor()
        self.window.show()
        self.application.processEvents()

    def tearDown(self):
        self.window.saved = self.window.project.dump()
        self.window.close()

    def pixel(self, x, y):
        canvas = self.window.canvas
        origin = canvas.origin()
        return QPoint(round(origin.x() + x*canvas.cell), round(origin.y() + y*canvas.cell))

    def click(self, x, y):
        QTest.mouseClick(self.window.canvas, Qt.MouseButton.LeftButton, pos=self.pixel(x, y))

    def drag(self, start, end, modifier=Qt.KeyboardModifier.NoModifier):
        canvas = self.window.canvas
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, modifier, self.pixel(*start))
        QTest.mouseMove(canvas, self.pixel(*end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, modifier, self.pixel(*end))

    def test_study_layout_roundtrip_and_report(self):
        from unittest.mock import patch
        from circuitbench.model import Project
        from circuitbench_gui.studies import save_layout, report
        editor = self.window
        editor.project = example()
        editor.project.active = "Transient"
        plot = Plot("Transient", ["time", "v(out)"], ["time", "voltage"], [[0, 0], [1, 2]])
        editor.show_plot(plot, editor.project.dump())
        page = editor.plot_pages.currentWidget()
        page.add_expression("twice = multiply(v(out), 2)")
        page.add_subplot([2])
        page.tiles.setCurrentIndex(1)
        page.subplots[1].cursor_button.setChecked(False)
        save_layout(editor)
        saved = Project.load(editor.project.dump())
        editor.show_plot(plot, saved.dump())
        restored = editor.plot_pages.currentWidget()
        self.assertEqual(restored.plot.names[-1], "twice")
        self.assertEqual(restored.subplots[1].wave.columns, [2])
        self.assertFalse(restored.subplots[1].wave.cursor_enabled)
        self.assertEqual(restored.tiles.currentIndex(), 1)
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "report.pdf"
            with patch("circuitbench_gui.studies.report_selection",return_value=({"Schematic and settings"},[restored])), patch("circuitbench_gui.studies.QFileDialog.getSaveFileName", return_value=(str(pdf), "")):
                report(editor)
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))

    def test_transient_power_and_spectrum(self):
        import math
        from unittest.mock import patch
        from circuitbench_gui.studies import measurements, transient_power
        editor = self.window
        editor.project = example()
        editor.project.active = "Transient"
        with patch("circuitbench_gui.studies.choose", return_value="R1"), patch("circuitbench_gui.studies.prompt", side_effect=lambda *a: a[-1]):
            transient_power(editor)
        power = editor.plot_pages.currentWidget()
        self.assertAlmostEqual(power.plot.rows[-1][1], .025)
        self.assertIn("average 0.025 W", power.message.text())
        rows = [[i/1024, math.sin(2*math.pi*32*i/1024) + .1*math.sin(2*math.pi*64*i/1024)]
                for i in range(1025)]
        editor.add_plot_page(Plot("Transient", ["time", "out"], ["time", "voltage"], rows), None)
        with patch("circuitbench_gui.studies.choose", return_value="out"), patch("circuitbench_gui.studies.prompt", return_value="0,1"):
            measurements(editor, True)
        spectrum = editor.plot_pages.currentWidget()
        self.assertAlmostEqual(spectrum.plot.rows[32][1], 1)
        self.assertIn("10%", spectrum.message.text())

    def test_parameter_sweep_preserves_project(self):
        import time
        from circuitbench.model import Profile
        from circuitbench.waveforms import load_plot
        editor = self.window
        editor.project = example()
        editor.project.profiles["DC sweep"] = Profile("DC")
        editor.project.analysis_plan = dict(enabled=["DC sweep"], parametric=True,
                                            ref="R1",values=["1k","3k"],profile="Operating point")
        before = editor.project.dump()
        with tempfile.TemporaryDirectory() as folder:
            editor.path = Path(folder)/"Divider.cwb"
            editor.run()
            deadline = time.monotonic()+15
            while editor.process and time.monotonic()<deadline:
                QTest.qWait(10)
            self.assertIsNone(editor.process)
            runs = sorted(editor.runs_root().glob("*/*/Divider_*/status.json"))
            runs = [r.parent for r in runs]
            self.assertEqual(len(runs),3,editor.log.toPlainText())
            outputs = []
            for run in runs:
                result = load_plot(run/"result.raw")
                if "Parametric" in run.name:
                    outputs.append(result.rows[0][result.names.index("v(out)")].real)
            self.assertEqual(outputs,[5,2.5])
        self.assertEqual(editor.project.dump(),before)

    def test_plot_expression_crossings_cursor_and_last_page(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QPushButton
        editor = self.window
        page = editor.add_plot_page(Plot("Transient",["time","v(out)"],["time","voltage"],
                                         [[0,0],[1,2],[2,0]]),None,[1])
        editor.open_plots()
        self.application.processEvents()
        page.expression.setText("level = MAX(v(out))/2")
        page.expression.setFocus()
        QTest.keyClick(page.expression,Qt.Key.Key_Return)
        self.assertEqual(editor.plot_pages.count(),1)
        self.assertEqual(page.plot.names.count("level"),1)
        sub = page.subplots[0]
        with patch("circuitbench_gui.plotting.QInputDialog.getItem",side_effect=[("v(out)",True),("level",True)]), patch("circuitbench_gui.plotting.QInputDialog.getInt",return_value=(2,True)), patch("PyQt6.QtWidgets.QMessageBox.information"):
            sub.intersections()
        self.assertEqual([p[1] for p in sub.wave.pins],[.5,1.5])
        sub.wave.grab()
        QTest.keyClick(sub.wave,Qt.Key.Key_Right)
        buttons = {b.text():b for b in sub.tools.findChildren(QPushButton)}
        buttons["Set A"].click()
        self.assertIsNotNone(sub.wave.reference)
        buttons["Set A"].click()
        self.assertIsNone(sub.wave.reference)
        buttons["Set B"].click()
        buttons["Set B"].click()
        self.assertIsNone(sub.wave.cursor)
        editor.close_plot_page(0)
        editor.duplicate_plot_page()
        self.assertEqual(editor.plot_pages.count(),1)
        self.assertFalse(editor.plot_pages.currentWidget().plot.rows)

    def test_plot_expression_guides_and_exact_cutoff_cursors(self):
        editor = self.window
        plot = Plot("AC",["frequency","v(out)"],["frequency","voltage"],[[10,0],[100,2],[1000,0]])
        page = editor.add_plot_page(plot,None,[1])
        sub = page.subplots[0]
        editor.open_plots()
        self.application.processEvents()
        self.assertEqual(page.add_expression("F_l = [81.370, 0]"),"F_l")
        page.add_expression("threshold = hline(1.414)")
        page.add_expression("corner = point(81.370, 1.414)")
        self.assertEqual(page.wave.expression_guides["F_l"],("vline",(81.37,0.)))
        column = page.add_expression("Cutoff = minus3db(v(out))")
        self.assertAlmostEqual(page.plot.rows[0][column].real,2**.5)
        a = sub.cursor_at_x(81.37,1)
        b = sub.cursor_at_x(622.594,1)
        self.assertAlmostEqual(10**(1+a[0]),81.37)
        self.assertAlmostEqual(10**(1+b[0])-10**(1+a[0]),541.224)
        sub.wave.reference,sub.wave.fixed_b = a,b
        self.assertFalse(sub.wave.grab().isNull())
        sub.wave.keyboard_cursor,sub.wave.cursor_step = "A",2
        QTest.keyClick(sub.wave,Qt.Key.Key_Right)
        self.assertEqual(sub.wave.reference,(2,1))
        self.assertEqual(sub.wave.fixed_b,b)

    def test_parametric_setup_uses_range_if_value_list_is_empty(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QLineEdit
        from circuitbench_gui.analysis_setup import setup

        self.window.project = example()
        def configure(dialog):
            next(check for check in dialog.findChildren(QCheckBox) if check.text()=="Parametric Sweep").setChecked(True)
            next(field for field in dialog.findChildren(QLineEdit) if field.placeholderText()=="e.g. 0.5u, 3u, 10").setText("0.5u, 3u, 10")
            return 1
        with patch.object(QDialog,"exec",configure):
            setup(self.window)
        plan = self.window.project.analysis_plan
        self.assertEqual(plan["spacing"],"Linear range")
        self.assertEqual(len(plan["values"]),10)
        self.assertAlmostEqual(float(plan["values"][0]),.5e-6)
        self.assertAlmostEqual(float(plan["values"][-1]),3e-6)

    def test_set_b_locks_independently_of_a_and_live_cursor(self):
        from PyQt6.QtWidgets import QPushButton

        editor = self.window
        page = editor.add_plot_page(Plot("Transient",["time","v(out)"],["time","voltage"],
                                         [[0,0],[1,2],[2,0],[3,1]]),None,[1])
        editor.open_plots()
        self.application.processEvents()
        sub = page.subplots[0]
        wave = sub.wave
        wave.grab()
        rect = wave.screen_axes[0]
        start = QPoint(round(rect.left()+4),round(rect.center().y()))
        end = QPoint(round(rect.right()-4),round(rect.center().y()))
        buttons = {b.text():b for b in sub.tools.findChildren(QPushButton)}
        QTest.mouseClick(wave,Qt.MouseButton.LeftButton,pos=start)
        buttons["Set A"].click()
        a = wave.reference
        buttons["Set B"].click()
        QTest.mouseClick(wave,Qt.MouseButton.LeftButton,pos=end)
        b = wave.fixed_b
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertNotEqual(a,b)
        QTest.mouseClick(wave,Qt.MouseButton.LeftButton,pos=start)
        self.assertEqual((wave.reference,wave.fixed_b),(a,b))
        buttons["Set B"].click()
        self.assertIsNone(wave.fixed_b)
        self.assertEqual(wave.reference,a)

    def test_measurement_pin_cap_prioritizes_selected_minimum(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox
        from circuitbench_gui.studies import measurements

        editor = self.window
        page = editor.add_plot_page(
            Plot("Transient", ["time", "v(out)"], ["time", "voltage"],
                 [[0, 0], [1, 2], [2, 1], [3, 4]]), None, [1])
        editor.open_plots()

        def select_minimum(dialog):
            for check in dialog.findChildren(QCheckBox):
                check.setChecked(check.text() == "Minimum")
            return 1

        with patch("circuitbench_gui.studies.choose", return_value="v(out)"), patch("circuitbench_gui.studies.prompt", return_value="1,3"), \
                patch("circuitbench_gui.studies.QDialog.exec", select_minimum), \
                patch("circuitbench_gui.studies.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
                patch("circuitbench_gui.studies.QInputDialog.getInt", return_value=(1, True)):
            measurements(editor)
        self.assertEqual(page.wave.pins, [(1, 2, "Minimum")])

    def test_waveform_rms_only_pins_first_crossing(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox
        from circuitbench_gui.studies import measurements

        editor = self.window
        page = editor.add_plot_page(Plot("AC",["frequency","i(l1)"],["frequency","current"],
                                         [[1,0],[10,2],[100,2]]), None,[1])
        editor.open_plots()

        def select_rms(dialog):
            for check in dialog.findChildren(QCheckBox):
                check.setChecked(check.text()=="RMS")
            return 1

        with (patch("circuitbench_gui.studies.choose",return_value="i(l1)"),patch("circuitbench_gui.studies.prompt",return_value="1,100"),
              patch("circuitbench_gui.studies.QDialog.exec",select_rms),
              patch("circuitbench_gui.studies.QMessageBox.question",return_value=QMessageBox.StandardButton.Yes),
              patch("circuitbench_gui.studies.QInputDialog.getInt",return_value=(1,True))):
            measurements(editor)
        self.assertEqual([name for _,_,name in page.wave.pins],["RMS"])
        from circuitbench.plot_math import evaluate
        reading = evaluate("RMS(i(l1))",page.plot)[0].real
        self.assertAlmostEqual(page.wave.pins[0][1],reading/2)
        self.assertFalse(page.wave.pin_levels)
        self.assertIn(f"RMS: {reading:.7g}",page.message.text())

    def test_waveform_transient_cycle_measurements_offer_valid_edges(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox
        from circuitbench_gui.studies import measurements

        editor = self.window
        page = editor.add_plot_page(Plot("Transient",["time","v(out)"],["time","voltage"],
                                         [[0,0],[1,2],[2,0],[3,2],[4,0]]), None,[1])
        editor.open_plots()

        def select_cycle(dialog):
            expected = {"90-10% fall (s)","Period (s)","Frequency (Hz)","Duty cycle (%)"}
            self.assertTrue(expected <= {check.text() for check in dialog.findChildren(QCheckBox)})
            for check in dialog.findChildren(QCheckBox):
                check.setChecked(check.text() in expected)
            return 1

        with (patch("circuitbench_gui.studies.choose",return_value="v(out)"),patch("circuitbench_gui.studies.prompt",return_value="0,4"),
              patch("circuitbench_gui.studies.QDialog.exec",select_cycle),
              patch("circuitbench_gui.studies.QMessageBox.question",return_value=QMessageBox.StandardButton.No)):
            measurements(editor)
        self.assertIn("Period (s): 2",page.message.text())
        self.assertIn("Frequency (Hz): 0.5",page.message.text())
        self.assertIn("Duty cycle (%): 50",page.message.text())

    def test_waveform_measurements_integrate_visible_segments_only(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox
        from circuitbench_gui.studies import measurements

        editor = self.window
        page = editor.add_plot_page(
            Plot("Transient", ["time", "v(out)"], ["time", "voltage"],
                 [[0, 0], [1, 10], [2, 0]]), None, [1])
        page.subplots[0].set_axis_limits((0, 2), (0, 2))
        editor.open_plots()
        with patch("circuitbench_gui.studies.choose", return_value="v(out)"), patch("circuitbench_gui.studies.prompt", return_value="0,2"), \
                patch("circuitbench_gui.studies.QDialog.exec", return_value=1), \
                patch("circuitbench_gui.studies.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            measurements(editor)
        self.assertIn("Maximum: 2, Mean: 1, RMS: 5.773503", page.message.text())
        self.assertFalse(page.wave.pins)
        for console in (editor.log,editor.results_log):
            output = console.toPlainText()
            self.assertIn("Waveform measurements",output)
            self.assertIn("Maximum: 2",output)
            self.assertIn("Mean: 1",output)
            self.assertIn("RMS: 5.773503",output)
            self.assertNotIn("Sample count:",output)

    def test_nested_temperature_sweep_records_axes_and_values(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        from PyQt6.QtCore import QElapsedTimer

        editor = self.window
        editor.project = example()
        editor.project.design_variables = {"LOAD":"1k"}
        editor.project.parts[2].value = "{LOAD}"
        editor.project.analysis_plan = {"enabled":[],"parametric":True,"profile":"Operating point",
                                       "ref":"$LOAD","values":["1k","3k"],
                                       "second_ref":"@temperature","second_values":["20","50"]}
        with TemporaryDirectory(dir=".") as directory:
            editor.path = Path(directory).resolve()/"sweep.cwb"
            editor.run()
            timer = QElapsedTimer()
            timer.start()
            while editor.process is not None and timer.elapsed()<7000:
                self.application.processEvents()
                QTest.qWait(15)
            self.assertIsNone(editor.process)
            records = [json.loads((folder/"dataset.json").read_text()) for folder in editor.sweep_runs]
            self.assertEqual([r["sweep"] for r in records],[
                {"$LOAD":"1k","@temperature":"20"},{"$LOAD":"1k","@temperature":"50"},
                {"$LOAD":"3k","@temperature":"20"},{"$LOAD":"3k","@temperature":"50"}])
            self.assertEqual([r["samples"] for r in records],[1,1,1,1])
            self.assertIn("v(out)",[v["name"] for v in records[0]["vectors"]])
            self.assertEqual(editor.project.design_variables,{"LOAD":"1k"})
            self.assertEqual(editor.plot_pages.currentWidget().plot.rows,
                             [[1,5],[2,5],[3,7.5],[4,7.5]])

    def test_design_trials_record_reproducible_yield_and_optimization(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from circuitbench_gui.design_studies import run_trials,trial_values
        from circuitbench_gui.desktop04 import history_root

        editor = self.window
        editor.project = example()
        settings = dict(target="R1",min="1k",max="3k",count=3,signal="v(out)",goal="2.5",
                        seed=13,distribution="uniform",pass_min="2",pass_max="6")
        with TemporaryDirectory(dir=".") as directory:
            editor.path = Path(directory).resolve()/"study.cwb"
            with patch("circuitbench_gui.design_studies.trial_setup",return_value=settings):
                run_trials(editor,"Monte Carlo")
                run_trials(editor,"Optimization")
            records = {record["mode"]:record for record in (
                json.loads(path.read_text()) for path in history_root(editor).glob("*/*/study.json"))}
            self.assertEqual([row[0] for row in records["Monte Carlo"]["samples"]],trial_values(settings,"Monte Carlo"))
            self.assertEqual([row[0] for row in records["Optimization"]["samples"]],[1000,2000,3000])
            for (_,value),expected in zip(records["Optimization"]["samples"],[5,10/3,2.5]):
                self.assertAlmostEqual(value,expected,places=8)
            self.assertIn("Best tested value 3000",editor.plot_pages.currentWidget().message.text())
            self.assertEqual(editor.project.parts[1].value,"1k")

    @unittest.skipUnless(SOLVER, "Bundled ngspice is required")
    def test_design_study_cancel_keeps_completed_trials(self):
        import json
        from threading import Event
        from unittest.mock import patch

        from PyQt6.QtWidgets import QProgressDialog, QPushButton
        from circuitbench.simulation import NgspiceBackend, SimulationCancelled
        from circuitbench_gui.design_studies import run_trials
        from circuitbench_gui.desktop04 import history_root

        editor = self.window
        editor.project = example()
        editor.solver = str(SOLVER)
        original = editor.project.dump()
        settings = dict(target="R1", min="1k", max="3k", count=3, signal="v(out)")
        second_started = Event()

        class SlowSecondTrial(NgspiceBackend):
            calls = 0

            def execute(self, folder, *, cancel=None, timeout=None):
                self.calls += 1
                if self.calls == 2:
                    second_started.set()
                    if cancel.wait(3):
                        raise SimulationCancelled("Simulation cancelled.")
                return super().execute(folder, cancel=cancel, timeout=timeout)

        timer = QTimer(editor)

        def cancel_second_trial():
            if second_started.is_set():
                dialog = editor.findChild(QProgressDialog)
                dialog.findChild(QPushButton).click()
                timer.stop()

        timer.timeout.connect(cancel_second_trial)
        with tempfile.TemporaryDirectory(dir=".") as directory:
            editor.path = Path(directory).resolve() / "cancelled-study.cwb"
            try:
                timer.start(10)
                with patch("circuitbench_gui.design_studies.trial_setup", return_value=settings), patch(
                        "circuitbench_gui.simulation_worker.NgspiceBackend", SlowSecondTrial):
                    run_trials(editor, "Optimization")
            finally:
                timer.stop()
            path = next(history_root(editor).glob("*/*/study.json"))
            record = json.loads(path.read_text(encoding="utf8"))
        self.assertTrue(record["cancelled"])
        self.assertEqual(record["samples"], [[1000, 5]])
        self.assertEqual(record["failures"], [])
        self.assertEqual(editor.project.dump(), original)

    @unittest.skipUnless(SOLVER, "Bundled ngspice is required")
    def test_live_tuning_previews_without_editing_until_applied(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QLabel, QSlider
        from circuitbench_gui.design_studies import tune

        window = self.window
        window.solver = str(SOLVER)
        window.project = example()
        previews = []

        def interact(dialog, accept):
            def change():
                dialog.findChild(QSlider).setValue(100)

            def inspect_preview():
                labels = [label.text() for label in dialog.findChildren(QLabel)]
                if any("v(out) = 7.5" in label for label in labels):
                    previews.append(window.project.parts[2].value)
                    dialog.done(int(accept))
            poll = QTimer(dialog)
            poll.setInterval(20)
            poll.timeout.connect(inspect_preview)
            dialog.finished.connect(poll.stop)
            deadline = QTimer(dialog)
            deadline.setSingleShot(True)
            deadline.timeout.connect(dialog.reject)
            dialog.finished.connect(deadline.stop)
            QTimer.singleShot(0, change)
            poll.start()
            deadline.start(5000)
            return original_exec(dialog)

        original_exec = QDialog.exec
        with (patch("circuitbench_gui.design_studies.QInputDialog.getItem", return_value=("R2", True)),
              patch("circuitbench_gui.design_studies.QInputDialog.getText", return_value=("1k, 3k", True))):
            for accept in (False, True):
                with patch.object(QDialog, "exec", lambda dialog: interact(dialog, accept)):
                    tune(window)
                self.assertEqual(float(window.project.parts[2].value) if accept
                                 else window.project.parts[2].value, 3000 if accept else "1k")
        self.assertEqual(previews, ["1k", "1k"])

    def test_intersections_respect_visible_limits_and_cap(self):
        from unittest.mock import patch
        page = self.window.add_plot_page(
            Plot("Transient",["time","v(out)","level"],["time","voltage","voltage"],
                 [[0,0,1],[1,2,1],[2,0,1],[3,2,1],[4,0,1]]),None,[1,2])
        self.window.open_plots()
        sub = page.subplots[0]
        sub.set_axis_limits((1,4),(0,2))
        sub.wave.grab()
        with patch("circuitbench_gui.plotting.QInputDialog.getItem",side_effect=[("v(out)",True),("level",True)]), \
                patch("circuitbench_gui.plotting.QInputDialog.getInt",return_value=(1,True)), \
                patch("PyQt6.QtWidgets.QMessageBox.information"):
            sub.intersections()
        self.assertEqual([pin[1] for pin in sub.wave.pins],[1.5])
        sub.delete_pins({0})
        self.assertFalse(sub.wave.pins)

    def test_source_visibility_is_saved_without_changing_netlist(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox
        from circuitbench.model import Project, netlist

        editor = self.window
        editor.project = example()
        source = editor.project.parts[0]
        source.value = "DC 10 AC 2 15 SIN 1 2 1k 0 0 30"
        editor.refresh()
        editor.select(source)
        before = netlist(editor.project)

        def edit_dialog(dialog):
            controls = {check.accessibleName():check for check in dialog.findChildren(QCheckBox)}
            controls["Show AC phase (°) on canvas"].setChecked(False)
            controls["Show Damping (1/s) on canvas"].setChecked(False)
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            return 1

        with patch.object(QDialog,"exec",edit_dialog):
            editor.edit_source()

        restored = Project.load(editor.project.dump())
        self.assertEqual(restored.parts[0].label_style["hidden_parameters"],["SIN:4","ac_phase"])
        self.assertEqual(netlist(restored),before)
        editor.canvas.grab()
        keys = {key for key,_ in editor.canvas.label_hits}
        self.assertIn(("part",0,"param:ac"),keys)
        self.assertIn(("part",0,"param:SIN:2"),keys)
        self.assertNotIn(("part",0,"param:ac_phase"),keys)
        self.assertNotIn(("part",0,"param:SIN:4"),keys)

    def test_model_parameter_visibility_is_per_part(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog
        from circuitbench.model import Project

        editor = self.window
        editor.project.add("D",(1,1))
        editor.project.add("D",(5,1))
        diode,other = editor.project.parts
        editor.refresh()
        editor.select(diode)

        def edit_dialog(dialog):
            controls = {item.text():item for item in dialog.findChildren(QCheckBox)}
            controls["Show individual parameters"].setChecked(True)
            controls[next(label for label in controls if label.startswith("IS ="))].setChecked(False)
            return 1

        with patch.object(QDialog,"exec",edit_dialog):
            editor.edit_label_appearance()

        restored = Project.load(editor.project.dump())
        self.assertEqual(restored.parts[0].label_style["hidden_parameters"],["model:IS"])
        self.assertNotIn("hidden_parameters",other.label_style)

    def test_schematic_label_drag_preserves_connections(self):
        from circuitbench.model import Project, netlist
        self.window.project = example()
        self.window.project.markers = [{"kind":"V","points":[[5,-2]]}]
        self.window.refresh()
        canvas = self.window.canvas
        before = netlist(self.window.project)
        self.window.project.parts[1].label_style["offset"] = [0.25,0]
        for target in (("part",1,"name"),("part",1,"value"),("marker",0)):
            canvas.grab()
            hit = next(r for key,r in canvas.label_hits if key==target)
            start = hit.center().toPoint()
            end = start+QPoint(30,18)
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(canvas,end)
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
        restored = Project.load(self.window.project.dump())
        style = restored.parts[1].label_style
        self.assertEqual(style["offset"],[0.25,0])
        self.assertGreater(style["name_offset"][0],0.25)
        self.assertGreater(style["value_offset"][0],0.25)
        self.assertGreater(restored.markers[0]["label_style"]["offset"][0],0)
        self.assertEqual(netlist(restored),before)

    def test_click_jitter_does_not_move_part(self):
        self.window.project.add("R", (0, 0))
        self.window.refresh()
        canvas = self.window.canvas
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=self.pixel(.45, 0))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self.pixel(.60, 0))
        self.assertEqual((self.window.selected.x, self.window.selected.y), (0, 0))
        self.assertFalse(self.window.undo_stack)

    def test_bundled_opamp_is_searchable_and_embedded_on_placement(self):
        self.window.search.setText("opamp")
        self.assertEqual(self.window.library.count(), 1)
        self.assertNotIn("OP07", self.window.project.subcircuits)
        self.window.choose_first_part()
        self.click(0, 0)
        part = self.window.project.parts[0]
        self.assertEqual((part.kind, part.value, part.port_names), ("X", "OP07", ["3", "2", "7", "4", "6"]))
        self.assertIn("OP07", self.window.project.subcircuits)
        self.assertEqual(part.pins(), [(-3, -1), (-3, 1), (0, -3), (0, 3), (3, 0)])
        self.assertEqual(type(self.window.project).load(self.window.project.dump()).parts[0].pins(), part.pins())
        self.assertFalse(self.window.canvas.grab().isNull())
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertNotIn("OP07", self.window.project.subcircuits)

    def test_label_placement_prompts_and_confirms_existing_net(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox
        editor = self.window
        editor.replace(example())
        editor.set_mode("N")
        before = editor.project.dump()
        with patch("circuitbench_gui.app.QInputDialog.getText", return_value=("out", True)), \
             patch("circuitbench_gui.app.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            editor.place_part((40, 40))
        self.assertEqual(editor.project.dump(), before)
        with patch("circuitbench_gui.app.QInputDialog.getText", return_value=("fresh", True)):
            editor.place_part((40, 40))
        self.assertEqual(editor.project.parts[-1].value, "fresh")

    def test_mapped_transistor_import_diagnostics_and_save(self):
        from circuitbench_gui.subcircuit_designer import SubcircuitDesigner
        from circuitbench.model import Part, Project
        from tests.test_digital_schematic import connect
        source = Project()
        transistor = Part("Q1", "Q", 0, 0, "GENERIC_NPN", port_names=["C", "B", "E"])
        source.parts.append(transistor)
        for pin, name in zip(transistor.pins(), ("vcc", "inp", "vee")):
            connect(source, pin, name)
        dialog = SubcircuitDesigner(self.window, source, Path("core.cwb"), embedded=True)
        dialog.name.setText("CORE")
        self.assertIn("Q1 pin 2", dialog.table.cellWidget(1, 1).itemText(
            dialog.table.cellWidget(1, 1).findData("inp")))
        dialog.table.setCurrentCell(1, 0)
        dialog.remove_port()
        dialog.save_design()
        self.assertIn("dangling terminal on inp", dialog.message.text())
        self.assertFalse(dialog.copy_details.isHidden())
        self.assertEqual(dialog.affected_nets.currentText(), "inp")
        self.assertIsNone(source.subcircuit_design)
        dialog.add_port(dict(name="INP", net="inp", side="Left"))
        dialog.save_design()
        self.assertEqual(dialog.result(), 1)
        self.assertEqual(len(source.subcircuit_design["ports"]), 3)

    def test_reusable_cwb_import_and_symbol(self):
        from circuitbench_gui.subcircuit_designer import SubcircuitDesigner

        source = example()
        source.subcircuit_design = {"name": "DEMO_BLOCK", "ports": [
            {"name": "OUT", "net": "out", "side": "Right"},
            {"name": "RETURN", "net": "0", "side": "Bottom"},
        ]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.cwb"
            source.save(path)
            dialog = SubcircuitDesigner(self.window, source, path)
            self.assertEqual(dialog.rows()[0]["net"], "out")
            self.assertFalse(dialog.preview.grab().isNull())
            self.assertFalse(dialog.source_preview.grab().isNull())
            self.assertEqual(self.window.import_library_files([path]), (1, []))
            self.window.search.setText("DEMO_BLOCK")
            self.window.choose_first_part()
            self.click(0, 0)
            part = self.window.project.parts[0]
            self.assertEqual(part.port_names, ["OUT", "RETURN"])
            self.assertEqual(part.pins(), [(3, 0), (0, 3)])
            self.assertFalse(self.window.canvas.grab().isNull())
            self.assertEqual(type(source).load(self.window.project.dump()).parts[0].pins(), part.pins())

    def test_box_select_move_delete_and_undo(self):
        self.window.replace(example())
        original = self.window.project.dump()
        self.drag((-9, -4), (7, 4))
        self.assertEqual(len(self.window.selected_parts), 5)
        self.assertEqual(len(self.window.selected_wires), 3)
        self.drag((0, -2), (1, -1))
        self.assertEqual((self.window.project.parts[1].x, self.window.project.parts[1].y), (1, -1))
        self.assertIn("R2 out 0 1k", self.window.preview())
        self.window.delete()
        self.assertFalse(self.window.project.parts)
        self.assertFalse(self.window.project.wires)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertEqual(self.window.project.dump(), original)

    def test_select_shift_drag_from_component(self):
        self.window.replace(example())
        self.click(-6, 0)
        self.assertEqual(self.window.selected_parts, {0})
        self.drag((0, -2), (6, 1), Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.window.selected_parts, {0, 1, 2, 3})
        canvas = self.window.canvas
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                         self.pixel(0, -2))
        self.assertEqual(self.window.selected_parts, {0, 2, 3})
        self.assertEqual(set(self.window.mode_actions), {"Select", "Wire", "Junction"})

    def test_bulk_import_and_place_multiple_device_families(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = (Path(folder)/name for name in ("bjt.lib", "mos.mod"))
            first.write_text(".MODEL 2NTEST NPN (IS=1e-14\n+ BF=120)\n")
            second.write_text(".MODEL NMTEST NMOS (LEVEL=1 VTO=1 KP=1m)\n")
            self.assertEqual(self.window.import_library_files([first, second]), (2, []))
        self.window.search.setText("2NTEST")
        self.window.choose_first_part()
        self.click(0, 0)
        self.window.search.setText("NMTEST")
        self.window.choose_first_part()
        self.click(10, 0)
        self.assertEqual([part.port_names for part in self.window.project.parts],
                         [["C", "B", "E"], ["D", "G", "S", "B"]])

    @unittest.skipUnless(STARTER_ROOT.is_dir(), "Optional upstream model pack is unavailable")
    def test_import_local_starter_pack(self):
        self.window.import_starter_pack()
        self.assertIn("Imported 8 new definitions", self.window.statusBar().currentMessage())
        self.assertIn("BC546B", self.window.project.device_models)
        self.assertIn("OP07", self.window.project.subcircuits)

    def test_place_edit_wire_and_undo(self):
        self.window.set_mode("R")
        self.assertEqual(self.window.canvas.cursor().shape(), Qt.CursorShape.CrossCursor)
        self.click(0, 0)
        self.assertEqual(len(self.window.project.parts), 1)
        self.window.value.setText("2k")
        self.window.apply.click()
        self.assertEqual(self.window.project.parts[0].value, "2k")
        self.window.set_mode("Wire")
        self.assertEqual(self.window.canvas.cursor().shape(), Qt.CursorShape.ArrowCursor)
        self.click(2, 0)
        self.click(4, 2)
        self.assertEqual(len(self.window.project.wires), 2)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertFalse(self.window.project.wires)
        self.window.restore(self.window.redo_stack, self.window.undo_stack)
        self.assertEqual(len(self.window.project.wires), 2)

    @unittest.skipUnless(SOLVER, "ngspice is required for the open/save workflow")
    def test_open_edit_save_reopen_and_plot(self):
        from unittest.mock import patch

        import circuitbench as cb
        from circuitbench.circuit import load

        editor = self.window
        editor.solver = str(SOLVER)
        project = example()
        project.active = "AC sweep"
        project.analysis_plan = {"enabled": [project.active]}
        project.run_measurements = [["at_1k", "Value at X", "v(out)", "1k", ""]]
        with tempfile.TemporaryDirectory(dir=".") as directory:
            folder = Path(directory).resolve()
            original = folder / "divider.cwb"
            saved = folder / "edited.cwb"
            project.save(original)
            with patch("circuitbench_gui.app.QFileDialog.getOpenFileName", return_value=(str(original), "")):
                editor.open_project()
            self.assertEqual(editor.path, original)
            editor.select(next(part for part in editor.project.parts if part.ref == "R2"))
            editor.value.setText("3k")
            editor.apply.click()
            with patch("circuitbench_gui.app.QFileDialog.getSaveFileName", return_value=(str(saved.with_suffix("")), "")):
                self.assertTrue(editor.save(save_as=True))
            self.assertEqual(editor.path, saved)
            self.assertEqual(load(original).dump(), project.dump())
            self.assertEqual(load(saved).dump(), editor.project.dump())
            with patch("circuitbench_gui.app.QFileDialog.getOpenFileName", return_value=(str(saved), "")):
                editor.open_project()
            session = cb.EngineSession(backend=cb.NgspiceBackend(SOLVER))
            restored = cb.circuit.construct(saved, session=session)
            headless = session.simulate()
            self.assertTrue(cb.circuit.validate(restored).valid)
            editor.run()
            for _ in range(100):
                if editor.process is None:
                    break
                QTest.qWait(25)
            self.assertIsNone(editor.process, "AC sweep did not finish")
            self.assertIsNotNone(editor.engine.latest, editor.log.toPlainText())
            page = editor.plot_pages.currentWidget()
            self.assertTrue(editor.plot_window.isVisible())
            column = page.plot.names.index("v(out)")
            self.assertGreater(len(page.plot.rows), 1)
            self.assertAlmostEqual(page.plot.rows[0][column].real, .75, places=9)
            self.assertEqual(page.plot.rows, headless.plot.rows)
            self.assertEqual(page.plot.names, headless.plot.names)
            self.assertEqual(page.measurement_results, headless.metadata["measurements"])

    def test_component_list_selects_and_reveals_component(self):
        editor = self.window
        editor.project = example()
        editor.project.parts[0].x = 1000
        editor.refresh()
        self.assertEqual(editor.component_list.count(),3)
        editor.component_list.setCurrentRow(0)
        part = editor.project.parts[0]
        self.assertIs(editor.selected,part)
        self.assertIs(editor.component_highlight,part)
        self.assertEqual(editor.ref.text(),"V1")
        self.assertEqual(editor.canvas.offset.x(),-1000*editor.canvas.cell)
        self.click(part.x,part.y)
        self.assertIsNone(editor.component_highlight)

    def test_measurement_dialog_prefills_vector_and_analysis_interval(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QTableWidget
        from circuitbench_gui.design_studies import edit_run_measurements

        editor = self.window
        editor.project = example()
        editor.project.active = "AC sweep"
        def submit(dialog):
            next(button for button in dialog.findChildren(QPushButton) if button.text()=="Add row").click()
            table = dialog.findChild(QTableWidget)
            self.assertEqual(table.cellWidget(0,2).currentText(),"v(out)")
            self.assertEqual(table.cellWidget(0,3).text(),"10")
            self.assertEqual(table.cellWidget(0,4).text(),"100k")
            table.cellWidget(0,1).setText("Peak output")
            table.cellWidget(0,4).setText("50k")
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            return dialog.result()
        with patch.object(QDialog,"exec",submit):
            edit_run_measurements(editor)
        self.assertEqual(editor.project.run_measurements,[["Peak output","Maximum","v(out)","10","50k"]])

    def test_simulation_options_offer_nodes_and_disable_irrelevant_fields(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTableWidget
        from circuitbench_gui.design_studies import edit_options

        editor = self.window
        editor.project = example()
        def submit(dialog):
            table = dialog.findChild(QTableWidget)
            self.assertFalse(table.cellWidget(0,1).isEnabled())
            self.assertEqual(table.cellWidget(0,3).placeholderText(),"27")
            table.cellWidget(0,0).setCurrentText("Initial voltage")
            table.cellWidget(0,1).setCurrentText("out")
            self.assertTrue(table.cellWidget(0,1).isEnabled())
            self.assertFalse(table.cellWidget(0,2).isEnabled())
            table.cellWidget(0,3).setText("2")
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            return dialog.result()
        with patch.object(QDialog,"exec",submit):
            edit_options(editor)
        self.assertEqual(editor.project.simulation_options,{"ic":{"out":"2"}})

    @unittest.skipUnless(SOLVER, "Bundled ngspice is required")
    def test_fourier_harmonics_use_a_table_and_diagnostics_are_copyable(self):
        from PyQt6.QtWidgets import QTableWidget
        from circuitbench.model import Profile
        from circuitbench_gui.smoke_test import run_profile
        editor = self.window
        editor.solver = str(SOLVER)
        editor.project = example()
        editor.project.parts[0].value = "DC 0 SIN 0 1 1k 0 0 0"
        editor.project.profiles["Fourier test"] = Profile("FOURIER",stop="10m")
        editor.project.run_measurements = [["Output peak","Maximum","v(out)","",""]]
        with tempfile.TemporaryDirectory() as directory:
            run_profile(editor,self.application,Path(directory),"Fourier test")
            page = editor.plot_pages.currentWidget()
            self.assertEqual(page.plot.names,["frequency","harmonic magnitude"])
            self.assertEqual(page.wave.x_scale,"Linear")
            self.assertEqual(page.plot.rows[1][0],1000)
            self.assertIsNone(page.findChild(QTableWidget))
            table_page = editor.plot_pages.widget(editor.plot_pages.currentIndex()-1)
            table = table_page.findChild(QTableWidget)
            self.assertGreaterEqual(table.rowCount(),9)
            self.assertEqual(table.item(1,1).text(),"1000")
            log = editor.log.toPlainText()
            self.assertIn("Fourier test — completed",log)
            self.assertIn("Output peak = ",log)
            self.assertNotIn("Norm. Mag",log)
            self.assertIn("Run: ",log)
            results = editor.results_log.toPlainText()
            self.assertNotIn("time [time]",results)
            self.assertIn("Waveform channels",results)
            self.assertIn("Output peak = ",results)
            self.assertIn("Harmonic\tFrequency (Hz)",results)
            self.assertIn("1\t1000",results)
            editor.close_plot_page(editor.plot_pages.indexOf(page))
            self.assertIsNone(editor.wave.plot)
            editor.close_plot_page(editor.plot_pages.indexOf(table_page))
            editor.log.show_timestamps(True)
            self.assertRegex(editor.log.toPlainText(),r"\[\d{2}:\d{2}:\d{2}\] Fourier test")
            editor.log.show_timestamps(False)
            self.assertEqual(editor.log.toPlainText(),log)
            editor.log.clear()
            self.assertEqual(editor.log.toPlainText(),"")
            editor.log.show_timestamps(True)
            self.assertEqual(editor.log.toPlainText(),"")

    def test_example_preview_and_render(self):
        self.window.replace(example())
        self.assertIn("R2 out 0 1k", self.window.preview())
        self.assertFalse(self.window.canvas.grab().isNull())

    def test_sheet_first_workspace_and_context_panels(self):
        self.assertFalse(self.window.library_dock.isVisible())
        self.assertFalse(self.window.properties_dock.isVisible())
        self.assertFalse(self.window.output_dock.isVisible())
        self.window.focus_library()
        self.assertTrue(self.window.library_dock.isVisible())
        self.window.replace(example())
        self.window.select(self.window.project.parts[0])
        self.window.edit_selection()
        self.assertTrue(self.window.properties_dock.isVisible())
        self.window.fit_view()
        self.assertGreater(self.window.canvas.cell, 0)
        self.window.preview()
        self.assertTrue(self.window.output_dock.isVisible())

    @unittest.skipUnless(QUCS_REFERENCE.is_file(), "Qucs-S verification library unavailable")
    def test_find_and_place_qucs_diode(self):
        self.assertFalse(self.window.catalog)
        self.assertGreater(self.window.import_library_files([QUCS_REFERENCE])[0], 0)
        self.window.category.setCurrentIndex(2)
        self.window.search.setText("1N4148")
        self.assertGreater(self.window.library.count(), 0)
        self.window.choose_first_part()
        self.click(0, 0)
        part = self.window.project.parts[0]
        self.assertEqual(part.kind, "D")
        self.assertIn(part.value, self.window.project.qucs_models)
        self.window.set_mode("Wire")
        self.assertTrue(self.window.mode_actions["Wire"].isChecked())
        self.assertIsNone(self.window.placement_model)

    def test_ac_source_and_independent_plot_pages(self):
        self.window.search.setText("AC current source")
        self.window.choose_first_part()
        self.click(0, 0)
        self.assertEqual(self.window.project.parts[0].kind, "I")
        self.assertEqual(self.window.project.parts[0].value, "DC 0 AC 1 0")
        plot = Plot("AC Analysis", ["frequency", "v(in)", "v(out)"],
                    ["frequency", "voltage", "voltage"], [[10, 1, .8-.1j], [100, 1, .3-.4j]])
        self.window.show_plot(plot, self.window.project.dump())
        first = self.window.plot_pages.currentWidget()
        self.assertEqual(first.wave.columns, [2])
        first.traces.item(1).setCheckState(Qt.CheckState.Unchecked)
        first.traces.item(0).setCheckState(Qt.CheckState.Checked)
        self.window.duplicate_plot_page()
        second = self.window.plot_pages.currentWidget()
        second.presentation.setCurrentIndex(1)
        second.traces.item(0).setCheckState(Qt.CheckState.Unchecked)
        second.traces.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual((first.wave.presentation, first.wave.columns), (0, [1]))
        self.assertEqual((second.wave.presentation, second.wave.columns), (1, [2]))
        readouts = []
        second.wave.readout.connect(readouts.append)
        self.application.processEvents()
        second.wave.move_cursor(74)
        self.assertFalse(second.wave.grab().isNull())
        self.assertTrue(any("v(out)" in text and "frequency = 10" in text for text in readouts))

    def test_unified_plot_export_scope(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QPushButton

        plot = Plot("Transient", ["time", "v(out)"], ["time", "voltage"], [[0, 1], [1, 2]])
        self.window.show_plot(plot, self.window.project.dump())
        page = self.window.plot_pages.currentWidget()
        buttons = [b for b in page.page_controls.findChildren(QPushButton) if b.text().startswith("Export")]
        self.assertEqual([b.text() for b in buttons], ["Export plot…"])
        with tempfile.TemporaryDirectory() as temp, \
                patch("circuitbench_gui.plotting.QInputDialog.getItem") as scope, \
                patch("circuitbench_gui.plotting.QFileDialog.getSaveFileName") as save:
            save.return_value = (str(Path(temp) / "single"), "PNG image (*.png)")
            buttons[0].click()
            scope.assert_not_called()
            single = QImage(str(Path(temp) / "single.png"))
            self.assertFalse(single.isNull())
            page.add_subplot()
            scope.return_value = ("", False)
            self.window.export_plot_page()
            self.assertEqual(save.call_count, 1)
            options = scope.call_args.args[3]
            self.assertIn("Plot 2", options[1])
            scope.return_value = (options[1], True)
            save.return_value = (str(Path(temp) / "active.png"), "")
            page.run_keyboard_command("export")
            self.assertEqual(QImage(str(Path(temp) / "active.png")).size(), single.size())
            scope.return_value = (options[0], True)
            save.return_value = (str(Path(temp) / "page.png"), "")
            self.window.export_plot_page()
            self.assertGreater(QImage(str(Path(temp) / "page.png")).height(), single.height())

    def test_subplot_expression_pin_and_export(self):
        plot = Plot("AC Analysis", ["frequency", "v(in)", "v(out)"],
                    ["frequency", "voltage", "voltage"], [[10, 1, .8-.1j], [100, 1, .3-.4j]])
        self.window.show_plot(plot, self.window.project.dump())
        page = self.window.plot_pages.currentWidget()
        first = page.subplots[0]
        second = page.add_subplot([])
        column = page.add_expression("gain = db(v(out)/v(in))")
        self.assertNotIn(column, first.wave.columns)
        self.assertIn(column, second.wave.columns)
        self.assertEqual(second.pin_at(column, 99, "Cutoff"), 100)
        second.wave.title, second.wave.y_label = "Filtered response", "Gain (dB)"
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            single, full = directory / "single.png", directory / "full.png"
            page.export(single, whole_page=False)
            page.export(full)
            page.export(directory / "full.pdf")
            self.assertEqual(single.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            self.assertGreater(int.from_bytes(full.read_bytes()[20:24]),
                               int.from_bytes(single.read_bytes()[20:24]))
            self.assertTrue((directory / "full.pdf").read_bytes().startswith(b"%PDF-"))
        page.remove_subplot()
        self.assertEqual(page.subplots, [first])

    def test_grid_zoom_graph_pin_and_maximize(self):
        plot = Plot("Transient", ["time", "v(low)", "v(high)"], ["time", "voltage", "voltage"],
                    [[0, 1, 8], [.5, 2, 9], [1, 3, 10]])
        self.window.show_plot(plot, self.window.project.dump())
        page = self.window.plot_pages.currentWidget()
        subplot = page.subplots[0]
        subplot.traces.item(1).setCheckState(Qt.CheckState.Checked)
        subplot.zoom_slider.setValue(200)
        self.application.processEvents()
        self.assertEqual(subplot.wave.zoom, 200)
        self.assertEqual(subplot.zoom_readout.text(), "200%")
        with_grid = subplot.wave.grab().toImage()
        subplot.grid_density.setValue(12)
        self.assertEqual(subplot.wave.grid_density, 12)
        self.assertNotEqual(with_grid, subplot.wave.grab().toImage())
        subplot.grid_button.click()
        self.assertFalse(subplot.wave.grid_visible)
        self.assertFalse(subplot.grid_density.isEnabled())
        self.assertNotEqual(with_grid, subplot.wave.grab().toImage())
        subplot.set_axis_limits((.25, .75), (0, 10))
        with self.assertRaises(ValueError):
            subplot.set_axis_limits((2, 1), None)
        subplot.wave.grab()
        self.assertEqual(subplot.wave.screen_axes[4:], (.25, .75, 0, 10))
        self.assertFalse(subplot.auto_pin_button.isEnabled())
        bounds = subplot.wave.screen_axes[0]
        point = QPointF(bounds.center().x(), bounds.top()+bounds.height()*.1)
        QTest.mouseClick(subplot.wave, Qt.MouseButton.LeftButton, pos=point.toPoint())
        self.assertEqual(subplot.wave.cursor, 1)
        self.assertFalse(subplot.wave.pins)
        subplot.pin_shape.setCurrentText("Triangle")
        subplot.auto_pin_button.click()
        self.assertEqual(subplot.wave.pin_shapes[-1], "Triangle")
        self.assertEqual(subplot.wave.pins[-1], (2, 1, ""))
        self.assertEqual(subplot.wave.cursor, 1)
        subplot.cursor_button.click()
        self.assertIsNone(subplot.wave.cursor)
        self.assertFalse(subplot.auto_pin_button.isEnabled())
        QTest.mouseClick(subplot.wave, Qt.MouseButton.LeftButton, pos=point.toPoint())
        self.assertIsNone(subplot.wave.cursor)
        self.assertEqual(len(subplot.wave.pins), 1)
        subplot.cursor_button.click()
        QTest.mouseClick(subplot.wave, Qt.MouseButton.LeftButton, pos=point.toPoint())
        self.assertEqual(subplot.wave.cursor, 1)
        self.assertEqual(subplot.pin_at(1, .97, "End"), 1)
        subplot.wave.background = QColor("#27394d")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resized.png"
            page.export(path, whole_page=False)
            image = QImage(str(path))
            self.assertEqual(image.height(), 810)
            self.assertEqual(image.pixelColor(10, 100), QColor("#27394d"))
        self.assertTrue(self.window.plot_window.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint)

    def test_place_source_and_voltage_markers(self):
        self.window.replace(example())
        self.window.search.setText("Vsin")
        self.window.choose_first_part()
        self.click(0, 4)
        self.assertTrue(self.window.project.parts[-1].value.startswith("SIN "))
        self.window.set_mode("Mark VD")
        self.click(-2, -2)
        self.click(5, -2)
        self.assertEqual(self.window.project.markers, [{"kind": "VD", "points": [[-2, -2], [5, -2]]}])
        self.window.remove_last_marker()
        self.assertFalse(self.window.project.markers)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertEqual(len(self.window.project.markers), 1)

    def test_select_and_delete_measurement_markers(self):
        self.window.replace(example())
        self.window.project.markers = [
            {"kind": "V", "points": [[5, -2]]},
            {"kind": "VD", "points": [[-6, -2], [5, 2]]},
            {"kind": "I", "ref": "R2", "pin": 0},
        ]
        self.window.refresh()
        self.click(-6, -2)
        self.assertEqual(self.window.selected_markers, {1})
        self.assertTrue(self.window.marker_list.item(1).isSelected())
        QTest.mouseClick(self.window.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                         self.pixel(5, -2))
        self.assertEqual(len(self.window.selected_markers), 2)
        QTest.keyClick(self.window.canvas, Qt.Key.Key_Delete)
        self.assertEqual(len(self.window.project.markers), 1)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertEqual(len(self.window.project.markers), 3)
        self.window.marker_dock.show()
        item = self.window.marker_list.item(0)
        QTest.mouseClick(self.window.marker_list.viewport(), Qt.MouseButton.LeftButton,
                         pos=self.window.marker_list.visualItemRect(item).center())
        self.assertEqual(self.window.selected_markers, {0})
        QTest.keyClick(self.window.marker_list, Qt.Key.Key_Delete)
        self.assertEqual([marker["kind"] for marker in self.window.project.markers], ["VD", "I"])

    def test_xy_axes_and_tiled_layout(self):
        plot = Plot("DC sweep", ["sweep", "v(d)", "i(v1)"], ["voltage", "voltage", "current"],
                    [[0j, 0j, 0j], [1+0j, .6+0j, .001+0j], [2+0j, .7+0j, .01+0j]])
        page = self.window.add_plot_page(plot, None, [2])
        subplot = page.subplots[0]
        subplot.x_axis.setCurrentIndex(1)
        subplot.wave.resize(550, 320)
        subplot.wave.grab()
        self.assertEqual(subplot.wave.screen_axes[1], [0, .6, .7])
        self.assertEqual(subplot.pin_at(2, .58), .6)
        subplot.wave.trace_styles[2] = ("Dashed", 3)
        self.assertEqual(subplot.wave.trace_pen(2, None).widthF(), 3)
        subplot.wheel_zoom(1, .75, .5)
        self.assertEqual(subplot.wave.zoom, 125)
        subplot.set_axis_limits(None, None)
        self.assertEqual(subplot.wave.zoom, 100)
        subplot.zoom_out_button.click()
        self.assertEqual(subplot.wave.zoom, 80)
        subplot.wave.grab()
        self.assertLess(subplot.wave.screen_axes[4], 0)
        self.assertGreater(subplot.wave.screen_axes[5], .7)
        subplot.zoom_in_button.click()
        self.assertEqual(subplot.wave.zoom, 100)
        self.assertEqual(self.window.plot_window.windowTitle(), "CircuitBench Simulation")
        page.add_subplot([1])
        page.tiles.setCurrentIndex(1)
        self.assertIs(page.stack.itemAtPosition(0, 1).widget(), page.subplots[1])

    def test_drop_on_wire_inserts_component_and_keeps_undo(self):
        project = self.window.project
        project.wires.append(((0, -6), (0, 6)))
        self.window.set_mode("R")
        self.assertTrue(self.window.drop_part((0, 0)))
        self.assertEqual(project.parts[0].pins(), [(0, -2), (0, 2)])
        self.assertEqual(project.wires, [((0, -6), (0, -2)), ((0, 6), (0, 2))])
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertFalse(self.window.project.parts)
        self.assertEqual(self.window.project.wires, [((0, -6), (0, 6))])

    def test_voltage_label_appearance_keeps_readings_and_round_trips(self):
        self.window.replace(example())
        project = self.window.project
        self.window.readings = {"nodes": [{"net": "out", "point": [5, -2], "value": 5}], "currents": []}
        self.window.readings_revision = project.dump(include_label_styles=False)
        self.window.refresh()
        style = {"color": "#ae2060", "size": 20, "x": 35, "y": -25}
        project.voltage_labels["*"] = style.copy()

        def set_node_style():
            dialog = self.application.activeModalWidget()
            dialog.findChild(QComboBox).setCurrentIndex(1)
            dialog.findChildren(QCheckBox)[0].setChecked(False)
            dialog.findChildren(QSpinBox)[0].setValue(24)
            dialog.accept()

        QTimer.singleShot(0, set_node_style)
        self.window.edit_voltage_labels()
        self.assertEqual(project.voltage_labels["out"], {**style, "size": 24})
        self.assertEqual(self.window.active_readings["nodes"][0]["value"], 5)
        self.assertFalse(self.window.canvas.grab().isNull())
        self.assertEqual(type(project).load(project.dump()).voltage_labels, project.voltage_labels)
        self.window.restore(self.window.undo_stack, self.window.redo_stack)
        self.assertEqual(self.window.project.voltage_labels, {"*": style})
        self.assertIsNotNone(self.window.active_readings)

    @unittest.skipUnless(SOLVER, "Set NGSPICE to run the GUI simulation workflow")
    def test_live_netlist_draft_and_edited_operating_point(self):
        editor = self.window
        editor.replace(example())
        editor.preview()
        self.assertFalse(editor.deck.isReadOnly())
        editor.project.parts[2].value = "2k"
        editor.refresh()
        self.assertIn("R2 out 0 2k",editor.deck.toPlainText())
        editor.deck.setPlainText(editor.deck.toPlainText().replace("2k","3k"))
        with tempfile.TemporaryDirectory() as folder:
            editor.path = Path(folder)/"divider.cwb"
            editor.netlist_tab.apply.click()
            for _ in range(100):
                if editor.process is None:
                    break
                QTest.qWait(50)
            self.assertIsNone(editor.process)
            self.assertEqual(editor.engine.latest.voltage("out"), [7.5])
            self.assertEqual(editor.project.parts[2].value,"2k")
            self.assertIsNone(editor.active_readings)
            self.assertIn("R2 out 0 3k",(editor.run_dir/"schematic.cir").read_text())
            editor.project.parts[2].value = "4k"
            editor.refresh()
            self.assertIn("3k",editor.deck.toPlainText())
            self.assertFalse(editor.netlist_tab.apply.isEnabled())
            editor.netlist_tab.reset.click()
            self.assertIn("4k",editor.deck.toPlainText())

    def test_run_displays_result_and_persists_snapshot(self):
        self.window.replace(example())
        self.window.output_dock.hide()
        with tempfile.TemporaryDirectory() as folder:
            self.window.path = Path(folder) / "divider.cwb"
            self.window.run_action.trigger()
            for _ in range(100):
                if self.window.process is None:
                    break
                QTest.qWait(50)
            if self.window.process is not None:
                self.window.cancel()
                QTest.qWait(250)
                self.fail("ngspice did not finish within five seconds")
            self.assertFalse(self.window.output_dock.isVisible())
            self.assertEqual(self.window._notification.action.text(), "Show results")
            plot = self.window.wave.plot
            self.assertIsNotNone(plot, self.window.log.toPlainText())
            self.assertAlmostEqual(plot.rows[0][plot.names.index("v(out)")].real, 5)
            readings = self.window.active_readings
            self.assertAlmostEqual(next(node["value"] for node in readings["nodes"] if node["net"] == "out"), 5)
            self.assertAlmostEqual(readings["currents"][0]["value"], -.005)
            output_row = next(i for i, node in enumerate(readings["nodes"]) if node["net"] == "out")
            before = self.window.canvas.grab().toImage()
            self.window.bias_list.setCurrentRow(output_row)
            self.assertEqual(self.window.bias_list.currentItem().data(Qt.ItemDataRole.UserRole), ("out", None))
            self.assertNotEqual(before, self.window.canvas.grab().toImage())
            self.click(18, 12)
            self.assertFalse(self.window.bias_list.selectedItems())
            self.assertEqual(before, self.window.canvas.grab().toImage())
            part = self.window.project.parts[readings["currents"][0]["part"]]
            pin = part.pins()[readings["currents"][0]["pin"]]
            self.window.bias_list.setCurrentRow(len(readings["nodes"]))
            self.assertEqual(self.window.bias_list.currentItem().data(Qt.ItemDataRole.UserRole),
                             (self.window.reading_nets[pin], pin))
            self.assertFalse(self.window.plot_window.isVisible())
            self.window.open_plots()
            self.assertTrue(self.window.plot_window.isVisible())
            self.assertFalse(self.window.canvas.grab().isNull())
            self.window.checkpoint()
            self.window.project.parts[1].value = "2k"
            self.window.refresh()
            self.assertIsNone(self.window.active_readings)
            self.window.restore(self.window.undo_stack, self.window.redo_stack)
            self.assertEqual(self.window.active_readings, readings)
            self.assertTrue((self.window.run_dir / "project.cwb").is_file())
            self.assertIn('"completed"', (self.window.run_dir / "status.json").read_text())
            self.window.wave.plot = None
            self.window.load_saved_run(self.window.run_dir)
            self.assertEqual(self.window.wave.plot.rows, plot.rows)
