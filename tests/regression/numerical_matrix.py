"""Compare the installed ngspice backend through the baseline and current code."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
BASELINE = "d36f965"
ABS_TOL = 1e-12
REL_TOL = 1e-9


def cases(model):
    Part, example = model.Part, model.example

    divider = example()
    divider.run_measurements = [["bias", "Mean", "v(out)", "", "", "4.9", "5.1"]]
    sweep = example()
    sweep.add_profile("Voltage sweep", "DC")
    sweep.run_measurements = [["swept_voltage", "Value at X", "v(out)", "4.5", ""]]
    ac = example()
    ac.parts[2] = Part("C2", "C", 5, 0, "1u", 1)
    ac.parts[0].value = "DC 0 AC 2 90"
    ac.active = "AC sweep"
    ac.run_measurements = [["gain_at_1k", "Value at X", "v(out)", "1k", ""]]
    transient = example()
    transient.parts[2] = Part("C2", "C", 5, 0, "1u", 1)
    transient.parts[0].value = "PULSE 0 1 100u 1n 1n 10m 20m"
    transient.active = "Transient"
    transient.run_measurements = [
        ["rms", "RMS", "v(out)", "200u", "2m"],
        ["area", "Integral", "v(out)", "200u", "2m"],
        ["mean", "Mean", "v(out)", "200u", "2m"],
        ["missing", "RMS", "v(absent)", "", ""],
    ]
    return {"operating point": divider, "DC sweep": sweep, "AC sweep": ac, "transient": transient}


def circuit_data(solver, baseline):
    if baseline:
        import circuit as model
        import results as waveforms
        from studies import simulate
    else:
        import circuitbench as cb
        from circuitbench import model, waveforms
        engine = cb.EngineSession(backend=cb.NgspiceBackend(solver))
        from circuitbench.simulation import prepare

    data = {}
    for name, project in cases(model).items():
        if baseline:
            plot = simulate(SimpleNamespace(solver=solver), project)
            measurements = waveforms.named_measurements(plot, project.run_measurements)
            deck = model.netlist(project)
            solver_deck = waveforms.analysis_deck(deck, project.profiles[project.active])
        else:
            result = engine.simulate(project)
            plot = result.plot
            measurements = result.metadata["measurements"]
            prepared = prepare(project)
            deck, solver_deck = prepared.deck, prepared.solver_deck
        data[name] = {
            "netlist": deck.splitlines(),
            "solver deck": solver_deck.splitlines(),
            "nodes": sorted(model.connectivity(project).items()),
            "plot": [plot.title, plot.names, plot.units],
            "samples": [[(value.real, value.imag) for value in row] for row in plot.rows],
            "measurements": measurements,
        }
    return data


def study_data(solver, baseline, scratch):
    if baseline:
        from app import QApplication, Editor
        from circuit import example
        from desktop04 import history_root
        import design_studies
    else:
        from circuitbench.model import example
        from circuitbench_gui import design_studies
        from circuitbench_gui.app import QApplication, Editor
        from circuitbench_gui.desktop04 import history_root

    application = QApplication([])
    editor = Editor()
    editor.solver = solver
    editor.project = example()
    editor.path = scratch / "study.cwb"
    settings = dict(target="R1", min="1k", max="3k", count=5, signal="v(out)", goal="2.5",
                    seed=13, distribution="uniform", pass_min="2", pass_max="4")
    results = {}
    for mode in ("Monte Carlo", "Optimization"):
        if baseline:
            with patch.object(design_studies, "trial_setup", return_value=settings):
                design_studies.run_trials(editor, mode)
            record = next(
                record for path in history_root(editor).glob("*/*/study.json")
                if (record := json.loads(path.read_text(encoding="utf8")))["mode"] == mode
            )
        else:
            from circuitbench import NgspiceBackend
            from circuitbench.study_math import run_trials
            record = run_trials(editor.project, mode, settings, NgspiceBackend(solver))
            record_path = scratch / "engine-study.json"
            record_path.write_text(json.dumps(record), encoding="utf8")
            design_studies.open_study(editor, record_path)
        results[mode] = {"record": record, "summary": editor.plot_pages.currentWidget().message.text()}
    editor.saved = editor.project.dump()
    editor.close()
    application.processEvents()
    return results


def compare(baseline, current, path="matrix"):
    if isinstance(baseline, float) or isinstance(current, float):
        if not (isinstance(baseline, (float, int)) and isinstance(current, (float, int))
                and math.isfinite(baseline) and math.isfinite(current)
                and abs(baseline - current) <= ABS_TOL + REL_TOL * abs(baseline)):
            raise AssertionError(f"{path}: {baseline!r} vs {current!r}")
    elif type(baseline) is not type(current):
        raise AssertionError(f"{path}: types differ: {type(baseline)} vs {type(current)}")
    elif isinstance(baseline, dict) and baseline.keys() == current.keys():
        for key in baseline:
            compare(baseline[key], current[key], f"{path}/{key}")
    elif isinstance(baseline, list) and len(baseline) == len(current):
        for index, (expected, actual) in enumerate(zip(baseline, current)):
            compare(expected, actual, f"{path}/{index}")
    elif baseline != current:
        raise AssertionError(f"{path}: {str(baseline)[:200]} vs {str(current)[:200]}")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def baseline_sources(folder):
    paths = git("ls-tree", "--name-only", BASELINE).decode().splitlines()
    archive = git("archive", "--format=zip", BASELINE,
                  *[path for path in paths if path.endswith((".py", ".qss"))], "handwritten")
    with ZipFile(BytesIO(archive)) as files:
        files.extractall(folder)


def collect(source, scratch, solver, baseline):
    scratch.mkdir()
    output = scratch / "matrix.json"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", NGSPICE=solver, PYTHONPATH=str(source))
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--capture", str(output),
                    "--source", str(source), "--solver", solver,
                    *(["--baseline"] if baseline else [])],
                   cwd=scratch, env=env, check=True, timeout=120)
    return json.loads(output.read_text(encoding="utf8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver")
    parser.add_argument("--capture", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--source", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--baseline", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.capture:
        sys.path.insert(0, str(args.source))
        data = dict(circuits=circuit_data(args.solver, args.baseline),
                    studies=study_data(args.solver, args.baseline, args.capture.parent))
        args.capture.write_text(json.dumps(data, allow_nan=False), encoding="utf8")
        return
    bundled = ROOT / "runtime/ngspice/bin/ngspice_con.exe"
    solver = args.solver or os.environ.get("NGSPICE") or (bundled if bundled.is_file() else shutil.which("ngspice"))
    if not solver:
        parser.error("Supply an ngspice executable with --solver.")
    solver = str(Path(solver).resolve())
    with TemporaryDirectory(prefix="cb-matrix-") as directory:
        scratch = Path(directory)
        baseline = scratch / "baseline"
        baseline.mkdir()
        baseline_sources(baseline)
        expected = collect(baseline, scratch / "old", solver, True)
        actual = collect(ROOT, scratch / "new", solver, False)
        compare(expected, actual)
        for name, case in actual["circuits"].items():
            print(f"{name}: {len(case['samples']):,} rows × {len(case['plot'][1])} vectors, "
                  f"{len(case['measurements'])} measurement records")
        for mode, study in actual["studies"].items():
            print(f"{mode}: {len(study['record']['samples'])} trials. {study['summary']}")
    print(f"Matched {BASELINE} at atol={ABS_TOL:g}, rtol={REL_TOL:g}.")
    print(f"ngspice SHA-256: {sha256(Path(solver).read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
