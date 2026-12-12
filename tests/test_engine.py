"""Public headless API and dependency boundary regressions."""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

import circuitbench as cb
from circuitbench.model import example
from circuitbench.simulation import discover_solver


ROOT = Path(__file__).resolve().parents[1]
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

    def test_component_edit_checks_before_mutation_and_preserves_markers(self):
        project = example()
        project.markers.append({"kind": "I", "ref": "R1", "pin": 0, "power": True})
        before = project.dump()
        with self.assertRaises(ValueError):
            cb.component.edit("R1", project, new_reference="R2", value="2k")
        self.assertEqual(project.dump(), before)
        cb.component.edit("r1", project, new_reference="R3", value="2k")
        self.assertEqual(project.markers[-1]["ref"], "R3")
        self.assertIn("R3 n_cwb1 out 2k", cb.netlist.generate(project))

    def test_shared_wire_junction_and_removal_commands(self):
        from circuitbench.commands import add_junction, add_wire, remove_selection

        project = example()
        first = len(project.wires)
        self.assertEqual(add_wire(project, (50, 50), (52, 51)),
                         [((50, 50), (52, 50)), ((52, 50), (52, 51))])
        self.assertTrue(add_junction(project, (52, 50)))
        self.assertFalse(add_junction(project, (52, 50)))
        part_index = next(index for index, part in enumerate(project.parts) if part.ref == "R1")
        project.markers.append({"kind": "I", "ref": "R1", "pin": 0, "power": True})
        remove_selection(project, parts={part_index}, wires={first, first + 1},
                         junctions={len(project.junctions) - 1})
        self.assertEqual(len(project.wires), first)
        self.assertNotIn((52, 50), project.junctions)
        self.assertFalse(any(marker.get("ref") == "R1" for marker in project.markers))
        with self.assertRaises(KeyError):
            cb.component.get("R1", project)

    def test_arrange_parts_keeps_original_and_spaces_draft(self):
        from circuitbench.commands import arrange_parts
        from circuitbench.model import Part, Project

        project = Project()
        project.parts = [Part("R1", "R", 0, 0, "1k"), Part("R2", "R", 15, 10, "1k"),
                         Part("R3", "R", 40, 20, "1k")]
        before = project.dump()
        aligned = arrange_parts(project, {0, 1, 2}, "align")
        self.assertEqual([part.y for part in aligned.parts], [10, 10, 10])
        spaced = arrange_parts(aligned, {0, 1, 2}, "distribute")
        self.assertEqual([part.x for part in spaced.parts], [0, 20, 40])
        self.assertEqual(project.dump(), before)

    def test_transform_that_merges_nets_restores_project(self):
        from circuitbench.commands import transform_part
        from circuitbench.model import Part, Project

        project = Project()
        first = Part("R1", "R", 0, 0, "1k")
        project.parts = [first, Part("R2", "R", 10, 0, "1k")]
        before = project.dump()
        with self.assertRaisesRegex(ValueError, "would change electrical connectivity"):
            transform_part(project, first, 10, 0, 0)
        self.assertEqual(project.dump(), before)
        self.assertIs(project.parts[0], first)

    @unittest.skipUnless(SOLVER, "ngspice executable unavailable")
    def test_plan_and_design_trials_share_run_lifecycle(self):
        from circuitbench.analysis import run_plan
        from circuitbench.study_math import run_trials

        project = example()
        project.analysis_plan = dict(enabled=[], parametric=True, profile=project.active,
                                     ref="R1", values=["1k", "3k"])
        original = project.dump()
        backend = cb.NgspiceBackend(SOLVER)
        events = []
        runs = list(run_plan(project, backend, notify=events.append))
        self.assertEqual([event.state for event in events],
                         ["pending", "running", "completed"] * 2)
        self.assertEqual([job.assignment for job, _ in runs], [{"R1": "1k"}, {"R1": "3k"}])
        self.assertEqual([result.voltage("out")[0].real for _, result in runs], [5.0, 2.5])
        cancel = Event()

        def cancel_second(index):
            if index == 1:
                cancel.set()

        record = run_trials(project, "Optimization",
                            dict(target="R1", min="1k", max="3k", count=3, signal="v(out)"),
                            backend, cancel=cancel, progress=cancel_second)
        self.assertTrue(record["cancelled"])
        self.assertEqual(record["samples"], [(1000, 5)])
        self.assertEqual(record["failures"], [])
        self.assertEqual(project.dump(), original)


if __name__ == "__main__":
    unittest.main()


class ElectricalConnectivityTests(unittest.TestCase):
    def test_wire_index_matches_exact_contact_scans(self):
        from circuitbench.connectivity import on_wire, wire_contacts

        wires = [((4, 0), (0, 0)), ((2, 3), (2, -2)),
                 ((3, 3), (0, 0)), ((2, 1), (2, 1))]
        points = {(x, y) for x in range(-1, 6) for y in range(-3, 5)}
        indexed = tuple(wire_contacts(wires, points))
        expected = tuple((wire, tuple(p for p in sorted(points) if on_wire(p, wire)))
                         for wire in wires)
        self.assertEqual(indexed, expected)

    def test_abstract_terminals_and_legacy_import(self):
        from circuitbench.connectivity import connectivity, resolve_nets
        from circuitbench.model import connectivity as legacy_connectivity

        self.assertIs(connectivity, legacy_connectivity)
        self.assertEqual(resolve_nets(
            ["r1.a", "r1.b", "v1.a", "v1.b"],
            [("r1.a", "v1.a")],
            [("0", "r1.b"), ("0", "v1.b"), ("input", "v1.a")],
        ), {"r1.a": "input", "r1.b": "0", "v1.a": "input", "v1.b": "0"})


    def test_spice_snapshot_keeps_terminals_markers_and_values_after_document_edits(self):
        from circuitbench.electrical import capture
        from circuitbench.model import compile_circuit, example

        document = example()
        document.markers = [{"kind": "V", "points": [document.parts[1].pins()[1]]}]
        original = document.dump()
        snapshot = capture(document, include_markers=True)
        self.assertEqual(document.dump(), original)
        self.assertFalse(hasattr(snapshot.devices[0], "x"))
        self.assertFalse(hasattr(snapshot, "wires"))
        expected_measurements = []
        expected = compile_circuit(document, expected_measurements)
        document.parts[1].x += 20
        document.parts[1].value = "5k"
        document.markers.clear()
        measurements = []
        self.assertEqual(compile_circuit(snapshot, measurements), expected)
        self.assertEqual(measurements, expected_measurements)
