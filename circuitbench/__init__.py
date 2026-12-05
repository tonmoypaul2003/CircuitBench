"""Public programming interface for the CircuitBench engineering engine."""
from contextvars import ContextVar
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from . import circuit, component, net, netlist, results
from .model import Part, Profile, Project
from .simulation import NgspiceBackend, SimulationBackend, SimulationCancelled, SimulationError, prepare, read_run


class EngineSession:
    """Own an active project and the most recent completed result."""

    def __init__(self, project: Project | None = None, backend: SimulationBackend | None = None):
        self.project = project
        self.backend = backend
        self.latest = None

    def activate(self, project: Project) -> Project:
        self.project = project
        self.latest = None
        return project

    def require_project(self):
        if self.project is None:
            raise ValueError("Construct a circuit or supply a project explicitly.")
        return self.project

    def simulate(self, circuit=None, *, analysis=None, start=None, end=None,
                 timeout=60, cancel=None):
        project = self.require_project() if circuit is None else circuit
        snapshot = Project.load(project.dump())
        profile = snapshot.profiles[snapshot.active]
        if isinstance(analysis, Profile):
            profile = replace(analysis)
        elif analysis in snapshot.profiles:
            snapshot.active = analysis
            profile = snapshot.profiles[analysis]
        elif analysis is not None:
            aliases = {"operating_point": "OP", "ac_sweep": "AC", "dc_sweep": "DC", "transient": "TRAN"}
            mode = aliases.get(analysis, analysis.upper())
            profile = replace(profile, mode=mode)
        ranges = {"AC": ("start_hz", "stop_hz"), "NOISE": ("start_hz", "stop_hz"),
                  "DISTO": ("start_hz", "stop_hz"), "TRAN": ("start", "stop"),
                  "FOURIER": ("start", "stop"), "DC": ("sweep_start", "sweep_stop")}
        if start is not None or end is not None:
            if profile.mode not in ranges:
                raise ValueError(f"{profile.mode} does not accept start or end.")
            first, last = ranges[profile.mode]
            values = {name: str(value) for name, value in ((first, start), (last, end)) if value is not None}
            profile = replace(profile, **values)
        snapshot.profiles[snapshot.active] = profile
        prepared = prepare(snapshot)
        backend = self.backend if self.backend is not None else NgspiceBackend()
        with TemporaryDirectory(prefix="cb-run-") as directory:
            folder = Path(directory)
            prepared.write(folder)
            code = backend.execute(folder, cancel=cancel, timeout=timeout)
            if code or not (folder / "result.raw").is_file():
                details = (folder / "stderr.log").read_text(encoding="utf-8", errors="replace").strip()
                raise SimulationError(details or f"ngspice produced no result (exit {code}).")
            self.latest = read_run(folder, prepared)
        return self.latest


_context = ContextVar("circuitbench_session", default=None)


def default_session():
    session = _context.get()
    if session is None:
        session = EngineSession()
        _context.set(session)
    return session


def simulate(circuit=None, *, analysis=None, start=None, end=None,
             timeout=60, cancel=None, session=None):
    context = default_session() if session is None else session
    return context.simulate(circuit, analysis=analysis, start=start, end=end,
                            timeout=timeout, cancel=cancel)
