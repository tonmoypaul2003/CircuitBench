"""Timed testbenches for native and Verilog-based digital schematics."""

from bisect import bisect_right
from dataclasses import dataclass

from .digital import bits, time_ps
from .digital_schematic import compile_design, digital_net_names, simulate_design
from .connectivity import connectivity


@dataclass(frozen=True)
class Vector:
    time_ps: int
    signal: str
    value: str


@dataclass(frozen=True)
class Check:
    time_ps: int
    signal: str
    expected: str
    observed: str

    @property
    def passed(self):
        return self.expected == self.observed


@dataclass(frozen=True)
class Report:
    backend: str
    duration_ps: int
    checks: tuple[Check, ...]
    traces: dict[str, list]
    log: str
    exit_status: int = 0

    @property
    def passed(self):
        return self.exit_status == 0 and all(check.passed for check in self.checks)


def prepare(project, *, duration, stimuli, expected):
    """Resolve named nets, normalize radix and merge testbench input events."""
    limit = time_ps(duration)
    if limit <= 0:
        raise ValueError("Testbench duration must be positive.")
    design,_ = compile_design(project,duration=limit)
    nodes = connectivity(project)
    named = digital_net_names(project, nodes)
    legacy_names = {net: named[point] for point, net in nodes.items()}

    def vectors(rows, role):
        result = []
        for index,row in enumerate(rows,1):
            try:
                at,signal,value,*base = row
                at = time_ps(at)
                if at > limit:
                    raise ValueError("Timestamp exceeds the run duration.")
                if signal not in design.nets:
                    signal = legacy_names.get(signal, signal)
                if signal not in design.nets:
                    raise ValueError(f"Unknown signal {signal!r}.")
                if role=="Stimulus" and (signal=="0" or signal not in design.inputs):
                    raise ValueError(f"{signal!r} is not a controllable input.")
                if len(base)>1:
                    raise ValueError("Use time, signal, value and optional base.")
                result.append(Vector(at,signal,bits(value,design.nets[signal],int(base[0]) if base else 2)))
            except (ValueError,TypeError) as error:
                raise ValueError(f"{role} row {index}: {error}") from error
        return sorted(result,key=lambda item:item.time_ps)

    changes = vectors(stimuli,"Stimulus")
    checks = vectors(expected,"Expected output")
    if not checks:
        raise ValueError("Add at least one expected output row.")
    overrides = {}
    for event in changes:
        key = (event.time_ps,event.signal)
        if key in overrides:
            raise ValueError(f"More than one stimulus sets {event.signal} at {event.time_ps} ps.")
        overrides[key] = event.value
    # Explicit bench drives take precedence over a canvas source at the same timestamp.
    design.stimulus = [[at,net,value] for at,net,value in design.stimulus if (at,net) not in overrides]
    for event in changes:
        if event.time_ps==0:
            # Set the initial driver before HDL or native startup, avoiding a zero-time glitch.
            design.inputs[event.signal] = event.value
        else:
            design.schedule(event.signal,event.time_ps,event.value)
    return design,limit,checks


def prepare_saved(project, *, duration, saved):
    """Validate either supported main-canvas testbench configuration."""
    source = saved.get("verilog_source")
    if source is not None:
        import re
        from .hdl import IDENT
        if not isinstance(source, str) or not source.strip() or len(source) > 1_000_000:
            raise ValueError("Import a nonempty Verilog testbench up to 1 MB.")
        top = saved.get("verilog_top", "")
        if not isinstance(top, str) or not re.fullmatch(IDENT, top) or top == "cb_schematic":
            raise ValueError("Enter the testbench top module name, distinct from cb_schematic.")
        limit = time_ps(duration)
        if limit <= 0:
            raise ValueError("Testbench duration must be positive.")
        design, _ = compile_design(project, duration=limit)
        return design, limit, []
    return prepare(project, duration=duration, stimuli=saved.get("stimuli", []),
                   expected=saved.get("expected", []))


def run_testbench(project, *, duration=None, stimuli=None, expected=None):
    """Execute one timing run and sample its traces at or before each check timestamp.

    Rows are (time, exact signal name, value[, radix]). Numeric time arguments
    use integer picoseconds. Four-state vectors compare exactly, including X and Z.
    """
    config = project.analysis_plan.get("digital",{})
    saved = config.get("testbench",{})
    duration = config.get("duration", "100ns") if duration is None else duration
    if stimuli is None and expected is None and "verilog_source" in saved:
        from .hdl import run_schematic_testbench
        design, limit, _ = prepare_saved(project, duration=duration, saved=saved)
        result, traces = run_schematic_testbench(
            design, saved["verilog_source"], saved["verilog_top"], duration=limit)
        log = result.compile_log + result.run_log
        status = result.returncode
        if not traces and not status:
            status = 1
            log += "\nNo schematic traces captured. Instantiate cb_schematic in the testbench."
        return Report("Icarus Verilog", limit, (), traces, log, status)
    design,limit,checks = prepare(project,duration=config.get("duration","100ns") if duration is None else duration,
                                  stimuli=saved.get("stimuli",[]) if stimuli is None else stimuli,
                                  expected=saved.get("expected",[]) if expected is None else expected)
    traces,log = simulate_design(design,duration=limit)
    results = []
    for check in checks:
        samples = traces.get(check.signal,[])
        index = bisect_right(samples,check.time_ps,key=lambda sample:sample[0])
        observed = samples[index-1][1] if index else "unobserved"
        results.append(Check(check.time_ps,check.signal,check.value,observed))
    return Report("Icarus Verilog" if design.hdl_blocks else "CB-Digital",
                  limit,tuple(results),traces,log)
