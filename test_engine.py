"""Public headless API and dependency boundary regressions."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

import circuitbench as cb
from circuitbench.model import example
from circuitbench.simulation import discover_solver


ROOT = Path(__file__).resolve().parent
SOLVER = discover_solver(ROOT / "runtime/ngspice/bin/ngspice_con.exe")


class EngineTests(unittest.TestCase):
    def test_import_does_not_depend_on_desktop_modules(self):
        forbidden = {"PyQt6", "circuitbench_gui", "app", "canvas", "handwritten", "plotting"}
        for source in (ROOT / "circuitbench").glob("*.py"):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8-sig"))):
                modules = [item.name for item in node.names] if isinstance(node, ast.Import) else (
                    [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
                self.assertFalse({name.split(".")[0] for name in modules} & forbidden, source)
        run = subprocess.run([sys.executable, "-S", "-c", """
import sys
import circuitbench
assert not any(key.partition('.')[0] in ('PyQt6', 'circuitbench_gui', 'handwritten')
               for key in sys.modules)
"""], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_sessions_roundtrip_and_share_authoritative_model(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "divider.cwb"
            original = example()
            cb.circuit.save(path, original)
            first, second = cb.EngineSession(), cb.EngineSession()
            restored = cb.circuit.construct(path, session=first)
            cb.circuit.construct(path, session=second)
            self.assertEqual(original.dump(), restored.dump())
            self.assertIs(cb.circuit.active(session=first), restored)
            self.assertIsNot(first.project, second.project)
            self.assertTrue(cb.circuit.validate(restored).valid)
            self.assertEqual(cb.component.get("r1", restored).value, "1k")
            self.assertIn("out", cb.net.list(restored))
            self.assertIn("R1 n1 out 1k", cb.netlist.generate(restored))

    @unittest.skipUnless(SOLVER, "ngspice executable unavailable")
    def test_headless_spice_results_and_cancel_preserve_latest(self):
        project = example()
        session = cb.EngineSession(project, cb.NgspiceBackend(SOLVER))
        result = session.simulate(analysis="operating_point")
        self.assertAlmostEqual(result.voltage("out")[0].real, 5.0, places=9)
        self.assertAlmostEqual(result.current("v1")[0].real, -.005, places=9)
        self.assertEqual(result.metadata["mode"], "OP")
        cancelled = Event()
        cancelled.set()
        with self.assertRaises(cb.SimulationCancelled):
            session.simulate(cancel=cancelled)
        self.assertIs(cb.results.latest(session=session), result)


if __name__ == "__main__":
    unittest.main()
