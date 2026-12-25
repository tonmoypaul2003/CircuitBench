"""Headless ngspice execution and saved run artifacts."""
from contextlib import nullcontext
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Event
from time import monotonic
from typing import Protocol

from .model import Project, netlist
from .waveforms import Plot, analysis_deck, bias_deck, load_plot, named_measurements


class SimulationError(ValueError):
    """The simulator failed or did not produce a readable result."""


class SimulationCancelled(SimulationError):
    """The caller cancelled an in-flight run."""


def discover_solver(bundled=None):
    """Resolve the environment override, an optional bundled executable, or PATH."""
    return (os.environ.get("NGSPICE")
            or (str(bundled) if bundled and Path(bundled).is_file() else None)
            or shutil.which("ngspice_con") or shutil.which("ngspice"))


@dataclass(frozen=True)
class PreparedRun:
    revision: str
    deck: str
    solver_deck: str
    bias: dict | None
    edited: bool = False

    def write(self, folder):
        (folder / "schematic.cir").write_text(self.deck, encoding="ascii")
        (folder / "circuit.cir").write_text(self.solver_deck, encoding="ascii")
        (folder / "project.cwb").write_text(self.revision, encoding="utf-8")
        if self.edited:
            (folder / "edited-netlist.txt").write_text("Edited SPICE run\n", encoding="ascii")
        if self.bias is not None:
            (folder / "operating-point.json").write_text(json.dumps(self.bias), encoding="utf-8")


def prepare_edited(project, deck):
    """Accept one generated analysis with edited cards, never user control scripts."""
    import re

    if not deck.isascii() or "\x00" in deck:
        raise ValueError("Use ASCII SPICE text.")
    lines = deck.splitlines()
    if len(lines) < 3 or not lines[0].strip() or lines[-1].strip().lower() != ".end":
        raise ValueError("Keep a title, one analysis card and a final .end line.")
    profile = project.profiles[project.active]
    directive = lines[-2].strip()
    expected = profile.directive().split()[0]
    if not directive or directive.split()[0].lower() != expected:
        raise ValueError(f"Keep the active {expected} analysis immediately before .end.")
    for index, line in enumerate(lines[1:-2], 2):
        if line.lstrip().startswith("*"):
            continue
        if re.search(r"(^|[;\s])\.(?!model\b|subckt\b|ends\b|param\b|temp\b|options\b|ic\b|nodeset\b|\d)\w+", line, re.I):
            raise ValueError(f"Line {index}: unsupported directive. Use one analysis and no control scripts or includes.")
    if not re.fullmatch(r"\.[a-zA-Z]+(?:[ \t]+[A-Za-z0-9_+.,()\-]+)*", directive):
        raise ValueError("Use a single analysis directive with plain SPICE arguments.")
    if expected == ".op" and directive.lower() != ".op":
        raise ValueError("Operating point takes no arguments.")
    text = "\n".join([*lines[:-2], directive.lower() if expected == ".op" else expected + directive[len(expected):], ".end", ""])
    return PreparedRun(project.dump(), text, analysis_deck(text, profile), None, edited=True)


def prepare(project, *, capture_bias=False, deck=None):
    revision = project.dump()
    snapshot = Project.load(revision)
    deck = netlist(snapshot) if deck is None else deck
    profile = snapshot.profiles[snapshot.active]
    solver_deck, bias = bias_deck(snapshot) if capture_bias and profile.mode == "OP" else (deck, None)
    return PreparedRun(revision, deck, analysis_deck(solver_deck, profile), bias)


@dataclass
class SimulationResult:
    plot: Plot
    revision: str
    metadata: dict
    stdout: str
    stderr: str

    def signal(self, name):
        for index, vector in enumerate(self.plot.names):
            if vector.casefold() == name.casefold():
                return [row[index] for row in self.plot.rows]
        raise KeyError(name)

    @property
    def time(self):
        return self.signal("time")

    @property
    def frequency(self):
        return self.signal("frequency")

    def voltage(self, node):
        return self.signal(f"v({node})")

    def current(self, reference):
        return self.signal(f"i({reference})")


class SimulationBackend(Protocol):
    """Execute a prepared run directory and write run logs and result.raw."""

    def execute(self, folder: Path, *, cancel: Event | None = None,
                timeout: float | None = None) -> int: ...


class NgspiceBackend:
    def __init__(self, executable=None):
        self.executable = os.fspath(executable) if executable is not None else discover_solver()

    def execute(self, folder, *, cancel=None, timeout=None):
        """Execute a prepared directory and preserve stdout and stderr in run logs."""
        if not self.executable:
            raise SimulationError("Choose an ngspice executable first.")
        cancel = cancel if cancel is not None else Event()
        if cancel.is_set():
            raise SimulationCancelled("Simulation cancelled.")
        deadline = monotonic() + timeout if timeout is not None else None
        with (folder / "stdout.log").open("wb") as stdout, (folder / "stderr.log").open("wb") as stderr:
            with subprocess.Popen(
                [self.executable, "-n", "-b", "circuit.cir"], cwd=folder,
                stdout=stdout, stderr=stderr,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                while True:
                    if cancel.wait(.02):
                        process.kill()
                        raise SimulationCancelled("Simulation cancelled.")
                    if process.poll() is not None:
                        return process.returncode
                    if deadline is not None and monotonic() >= deadline:
                        process.kill()
                        raise SimulationError(f"Simulation timed out after {timeout:g} seconds.")


def read_run(folder, prepared, *, assignment=None):
    plot = load_plot(folder / "result.raw")
    snapshot = Project.load(prepared.revision)
    metadata = plot.describe(snapshot.active, folder.name, assignment, snapshot.profiles[snapshot.active].mode)
    if prepared.edited:
        metadata["edited_netlist"] = True
        metadata["directive"] = prepared.deck.rstrip().splitlines()[-2]
    if snapshot.run_measurements:
        metadata["measurements"] = named_measurements(plot, snapshot.run_measurements)
    return SimulationResult(plot, prepared.revision, metadata,
                            (folder / "stdout.log").read_text(encoding="utf-8", errors="replace"),
                            (folder / "stderr.log").read_text(encoding="utf-8", errors="replace"))


@dataclass(frozen=True)
class RunEvent:
    state: str
    folder: Path
    exit_code: int = -1
    result: SimulationResult | None = None
    error: str | None = None


def execute_run(backend, folder, *, prepared=None, assignment=None, cancel=None,
                timeout=None, notify=None):
    """Execute an existing run directory and emit ordered lifecycle notifications."""
    if notify is not None:
        notify(RunEvent("pending", folder))
        notify(RunEvent("running", folder))
    code = -1
    try:
        code = backend.execute(folder, cancel=cancel, timeout=timeout)
        if cancel is not None and cancel.is_set():
            raise SimulationCancelled("Simulation cancelled.")
        if code:
            event = RunEvent("failed", folder, code)
        else:
            result = read_run(folder, prepared, assignment=assignment) if prepared is not None else None
            event = RunEvent("completed", folder, code, result)
    except SimulationCancelled:
        event = RunEvent("cancelled", folder)
    except (OSError, ValueError) as error:
        event = RunEvent("failed", folder, code, error=str(error))
    if notify is not None:
        notify(event)
    return event


def simulate_project(project, backend, *, deck=None, timeout=60, cancel=None,
                     notify=None, assignment=None, folder=None, capture_bias=False):
    """Compile and execute in a caller-owned folder or a temporary workspace."""
    from tempfile import TemporaryDirectory

    prepared = prepare(project, deck=deck, capture_bias=capture_bias)
    workspace = TemporaryDirectory(prefix="cb-run-") if folder is None else nullcontext(folder)
    with workspace as directory:
        folder = Path(directory)
        prepared.write(folder)
        event = execute_run(backend, folder, prepared=prepared, assignment=assignment,
                            timeout=timeout, cancel=cancel, notify=notify)
        if event.state == "cancelled":
            raise SimulationCancelled("Simulation cancelled.")
        if event.state == "failed":
            stderr = folder / "stderr.log"
            detail = stderr.read_text(encoding="utf-8", errors="replace").strip() if stderr.is_file() else ""
            raise SimulationError(event.error or detail or
                                  f"ngspice produced no result (exit {event.exit_code}).")
        return event.result
