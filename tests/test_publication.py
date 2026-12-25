import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from circuitbench.electrical import capture
from circuitbench.model import Part, Project, example, netlist
from circuitbench.motifs import recognize
from circuitbench.simulation import prepare_edited


class PublicationTests(unittest.TestCase):
    def test_annotations_have_no_electrical_effect(self):
        project = example()
        original = netlist(project)
        for kind in ("stage","current","resistance","math","voltage"):
            project.annotations.append([2,3,"V_CC",{"engineering":kind,"span":[4,2]}])
        restored = Project.load(project.dump())
        self.assertEqual(restored.annotations, project.annotations)
        self.assertEqual(netlist(restored), original)
        self.assertEqual(capture(restored), capture(Project.load(example().dump())))
        restored.annotations[0][3]["span"] = [0,0]
        with self.assertRaisesRegex(ValueError, "annotation"):
            Project.load(restored.dump())

    def test_motifs_use_terminals_and_family(self):
        project = Project()
        for index, (base, collector, emitter) in enumerate((("a","x","tail"),("b","y","tail"))):
            part = Part(f"Q{index+1}","Q",index*10,0,"GENERIC_NPN",port_names=["C","B","E"])
            project.parts.append(part)
            for name,point in zip((collector,base,emitter),part.pins()):
                project.add("N",point)
                project.parts[-1].value = name
        pair, = recognize(capture(project))
        self.assertEqual(pair.title,"Differential pair")
        self.assertEqual(dict(pair.connections)["Tail"],"tail")
        project.parts[2].value = "x"
        project.parts[6].value = "x"
        mirror, = recognize(capture(project))
        self.assertEqual(mirror.title,"Current mirror")
        project.parts[5].value = "top"
        project.parts[6].value = "bias"
        project.parts[7].value = "x"
        stack, = recognize(capture(project))
        self.assertEqual(stack.title,"Cascode candidate")
        self.assertEqual(dict(stack.connections)["Intermediate"],"x")

    def test_edited_deck_preserves_analysis_and_rejects_control_scripts(self):
        project = example()
        base = netlist(project)
        draft = base.replace("R2 out 0 1k","R2 out 0 3k")
        prepared = prepare_edited(project,draft)
        self.assertIn("R2 out 0 3k",prepared.solver_deck)
        self.assertIsNone(prepared.bias)
        self.assertEqual(netlist(project),base)
        for card in (".control", ".include other.cir", ".end", ".ac dec 10 1 1k"):
            with self.subTest(card=card), self.assertRaises(ValueError):
                prepare_edited(project,draft.replace(".op",card+"\n.op"))
        project.active = "AC sweep"
        with self.assertRaises(ValueError):
            prepare_edited(project,draft)


class PublicationGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        try:
            from PyQt6.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest("Requires PyQt6")
        cls.app = QApplication.instance() or QApplication([])

    def test_copy_latex_matches_current_export(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from PyQt6.QtWidgets import QWidget
        from circuitbench_gui.publication import PublicationDialog

        editor = QWidget()
        editor.project = example()
        editor.active_readings = None
        editor.path = None
        editor.statusBar = lambda: SimpleNamespace(showMessage=lambda *args: None)
        dialog = PublicationDialog(editor)
        dialog.resistor.setCurrentIndex(1)
        dialog.values.setChecked(False)
        clipboard = self.app.clipboard()
        original = clipboard.mimeData()
        from PyQt6.QtCore import QMimeData
        saved = QMimeData()
        for fmt in original.formats() if original else ():
            saved.setData(fmt, original.data(fmt))
        try:
            dialog.copy_button.click()
            self.assertIn("european resistors", clipboard.text())
            with tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / "figure.tex"
                with patch("circuitbench_gui.publication.QFileDialog.getSaveFileName",
                           return_value=(str(target), "TEX (*.tex)")):
                    dialog.save("tex")
                self.assertEqual(clipboard.text(), target.read_text(encoding="utf8"))
        finally:
            clipboard.setMimeData(saved)
            dialog.close()

    def test_vector_exports_and_style_controls(self):
        from circuitbench_gui.publication import Drawing, Options, STYLES
        project = example()
        project.annotations.append([0,5,"V_CC",{"engineering":"math","span":[0,0]}])
        project.annotations.append([0,7,"I_C",{"engineering":"current","span":[3,0]}])
        project.annotations.append([0,9,"Gain & bias",{"engineering":"stage","span":[6,4]}])
        drawing = Drawing(project,Options(iec=True))
        self.assertIn("european resistors", drawing.latex())
        self.assertIn("$V_{CC}$", drawing.latex())
        self.assertIn(r"Gain \& bias", drawing.latex())
        self.assertNotIn("bias", Drawing(project,Options(notes=False)).latex())
        with tempfile.TemporaryDirectory() as temp:
            for style in STYLES:
                drawing = Drawing(project,Options(style=style))
                for ext in ("svg","tex","png","pdf"):
                    path = Path(temp)/("diagram."+ext)
                    drawing.export(path)
                    self.assertGreater(path.stat().st_size,100)
                root = ElementTree.parse(Path(temp)/"diagram.svg").getroot()
                self.assertFalse(any(node.tag.endswith("image") for node in root.iter()))
                self.assertIn(r"\begin{circuitikz}", (Path(temp)/"diagram.tex").read_text(encoding="utf8"))
