"""Desktop multi-document acceptance checks."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from circuitbench_gui.workspace import Workspace
except ModuleNotFoundError as error:
    if error.name!="PyQt6":
        raise
    QApplication = None

from circuitbench.model import Project
from tests.test_hdl_live import canvas_pulse, have_icarus


@unittest.skipUnless(QApplication,"Install PyQt6 to run GUI tests")
class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.workspace = Workspace()
        self.workspace.show()
        self.application.processEvents()

    def tearDown(self):
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Discard):
            self.workspace.close()
        self.application.processEvents()
        self.directory.cleanup()

    def test_menu_above_tabs_and_empty_subcircuit_renders(self):
        from circuitbench_gui import hierarchy_editor
        sheet = self.workspace.tabs.currentWidget()
        self.assertTrue(self.workspace.global_menu.isVisible())
        self.assertLess(self.workspace.global_menu.geometry().top(),self.workspace.tabs.geometry().top())
        self.assertFalse(sheet.menuBar().isVisible())
        hierarchy_editor.create(sheet)
        sheet.place_part((0,0))
        self.application.processEvents()
        self.assertFalse(sheet.canvas.grab().isNull())

    def test_open_switch_save_and_cancel_schematic_close(self):
        first = self.workspace.tabs.currentWidget()
        first.project.add("R",(1,2))
        first.canvas.cell = 37
        first.refresh()
        path = self.root/"second.cwb"
        Project().save(path)
        second = self.workspace.open_document(path)
        self.assertIs(self.workspace.open_document(path),second)
        second.project.add("C",(9,8))
        second.refresh()
        second.save()
        loaded = Project.load(path.read_text())
        self.assertEqual([part.kind for part in loaded.parts],["C"])
        self.workspace.tabs.setCurrentWidget(first)
        self.assertEqual(first.canvas.cell,37)
        self.assertEqual(first.project.parts[0].kind,"R")
        index = self.workspace.tabs.indexOf(first)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.workspace.close_tab(index))
        self.assertIs(self.workspace.tabs.widget(index),first)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Discard):
            self.assertTrue(self.workspace.close_tab(index))
        self.assertIs(self.workspace.tabs.currentWidget(),second)

    def test_new_save_open_switch_and_cancel_code_close(self):
        sheet = self.workspace.tabs.currentWidget()
        new = self.workspace.new_code()
        editor = next(iter(new.fields.values()))
        editor.setPlainText("module demo; endmodule")
        target = self.root/"demo.v"
        editor.setFocus()
        self.application.processEvents()
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(target),"")):
            QTest.keyClick(editor,Qt.Key.Key_S,Qt.KeyboardModifier.ControlModifier)
        self.assertFalse(new.dirty())
        self.assertEqual(target.read_text(),"module demo; endmodule")
        other_path = self.root/"another.sv"
        other_path.write_text("module another; endmodule")
        other = self.workspace.open_document(other_path)
        self.assertIs(self.workspace.open_document(other_path),other)
        field = other.fields["another.sv"]
        field.insertPlainText("// modified\n")
        position = field.textCursor().position()
        self.workspace.tabs.setCurrentWidget(sheet)
        self.workspace.tabs.setCurrentWidget(other)
        self.assertEqual(field.textCursor().position(),position)
        index = self.workspace.tabs.indexOf(other)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.workspace.close_tab(index))
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Save):
            self.assertTrue(self.workspace.close_tab(index))
        self.assertIn("// modified",other_path.read_text())

    def test_embedded_code_run_uses_owning_schematic(self):
        project,_,chip = canvas_pulse()
        owner = self.workspace.new_schematic(project)
        other = self.workspace.new_schematic()
        code = self.workspace.edit_hdl(owner,chip)
        self.assertIs(self.workspace.edit_hdl(owner,chip),code)
        field = code.fields["pulse.v"]
        field.setPlainText(field.toPlainText().replace("#2.375","#3.375"))
        with patch.object(owner,"run") as run, patch.object(other,"run") as foreign:
            code.run()
            run.assert_called_once_with()
            foreign.assert_not_called()
        self.assertIs(self.workspace.tabs.currentWidget(),owner)
        self.assertIn("#3.375",chip.digital["embedded"]["pulse.v"])
        self.assertFalse(code.dirty())
        self.assertNotEqual(owner.project.dump(),owner.saved)
        index = self.workspace.tabs.indexOf(owner)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.workspace.close_tab(index))
        self.assertIn(code,self.workspace.documents())
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Discard):
            self.assertTrue(self.workspace.close_tab(index))
        self.assertNotIn(code,self.workspace.documents())



    @unittest.skipUnless(have_icarus(),"Icarus Verilog missing")
    def test_run_standalone_code_uses_the_selected_file(self):
        source = self.root/"demo.v"
        source.write_text('module demo; initial begin $display("workspace source"); $finish; end endmodule')
        document = self.workspace.open_document(source)
        with patch.object(self.workspace.documents()[0],"run") as schematic_run:
            document.run()
            for _ in range(100):
                if document._future is None:
                    break
                QTest.qWait(30)
            schematic_run.assert_not_called()
        self.assertIn("Exit status 0",document.diagnostics.toPlainText())
        self.assertIn("workspace source",document.diagnostics.toPlainText())
