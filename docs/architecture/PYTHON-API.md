# CB-Engine Python API

Install the engine with python -m pip install -e . from the repository root. Install the desktop with python -m pip install -e packages/cb-gui. Launch it with python app.py or circuitbench. The optional GUI recognition extra adds OpenCV and ONNX Runtime. CB-Engine has no mandatory third-party Python dependencies.

Pass an ngspice executable to NgspiceBackend, set NGSPICE or add ngspice to PATH. The source and packaged desktop can supply the bundled Windows runtime. For an installed GUI wheel, use CB_RUNTIME to point to an existing runtime directory or configure NGSPICE directly.

```python
import circuitbench as cb

project = cb.circuit.construct("bandpass.cwb")
print(cb.circuit.describe(project))
validation = cb.circuit.validate(project)
if not validation.valid:
    raise ValueError(validation.errors)
cb.netlist.export("bandpass.cir", project)
result = cb.simulate(project, analysis="ac_sweep", start=10, end=10000)
print(result.voltage("n3"))
```

Use a nonzero AC magnitude on at least one source for a driven AC response. The example under examples/python/bandpass.py accepts a schematic, node and optional solver path.

| API | Behavior |
| --- | --- |
| circuit.load(path) | Read a CWB schematic without activating it |
| circuit.construct(path=None, *, session=None) | Load or create a Project and activate it |
| circuit.active(*, session=None) | Return the current project or raise ValueError |
| circuit.describe(project=None) | Return component and net counts and profile names |
| circuit.validate(project=None) | Compile for verification and return Validation with valid and errors |
| circuit.save(path, project=None) | Save using the canonical CWB writer |
| netlist.generate(project=None) | Return a SPICE deck |
| netlist.export(path, project=None) | Write a SPICE deck |
| component.list(project=None), component.get(reference, project=None) | Inspect the canonical components |
| net.list(project=None), net.get(name, project=None) | Query electrical nets |
| simulate(circuit=None, *, analysis=None, start=None, end=None, timeout=60, cancel=None, notify=None, session=None) | Run a snapshot and return SimulationResult |
| results.latest(*, session=None) | Return the latest completed simulation or None |
| results.export(path, result=None) | Export waveform data to CSV |

Simulation accepts an existing Profile, a saved profile name or a solver mode. The aliases operating_point, ac_sweep, dc_sweep and transient map to the corresponding modes. Supply a configured Profile for modes that need extra options. Result access includes signal(name), voltage(node), current(reference), time, frequency, metadata, stdout and stderr. Signal lookup raises KeyError when a vector was not saved. Invalid projects can raise ValueError and file I/O can raise OSError. Backend failures raise SimulationError and cancellation raises SimulationCancelled.

Inject a backend when creating an EngineSession to test or extend process execution. Its execute method receives a prepared run directory, optional cancellation event and timeout, then writes stdout.log, stderr.log and the ngspice ASCII result.raw file and returns an exit code. Add reusable engineering code under circuitbench, keep Qt presentation under circuitbench_gui, and run python -m unittest with QT_QPA_PLATFORM=offscreen before packaging. Build wheels with python -m pip wheel --no-deps . ./packages/cb-gui.

## Batch runs, edits and notifications

- component.edit(reference, project=None, *, new_reference=None, value=None) changes an existing Part after validation and updates associated current and power markers. Invalid references raise KeyError and validation errors raise ValueError.
- circuit.move(dx, dy, *, parts=(), wires=(), junctions=(), project=None) takes zero-based part and wire indices and junction coordinates. It returns a routed copy using the desktop's routing rules and raises ValueError if no route is valid.
- circuitbench.analysis.run_plan(project, backend, *, timeout=60, cancel=None, notify=None) yields AnalysisJob and SimulationResult pairs in enabled-profile and sweep order. Each job carries its parameter assignment. Failure or cancellation stops the iterator.
- circuitbench.study_math.run_trials(project, mode, settings, backend, *, cancel=None, progress=None) returns the study record for Monte Carlo or Optimization. settings includes target, signal, min, max and count. Monte Carlo additionally accepts seed and distribution and requires pass_min and pass_max. progress receives the zero-based trial index. A cancelled study returns completed samples and failures so far.
- Pass notify=callback to simulate or run_plan. The callback receives a RunEvent synchronously on the calling thread with the state, run folder, exit code, and optional result or error. Headless run folders are temporary. The terminal event for each run is completed, failed, or cancelled.

## Shared schematic commands

The desktop delegates wire drawing, junction placement, indexed deletion and connection-preserving transforms to circuitbench.commands. Python callers can use those services directly with a Project. add_wire(project, start, end) returns the inserted orthogonal segments. add_junction(project, point) returns whether a junction was inserted. remove_selection(project, *, parts=(), wires=(), junctions=(), markers=()) takes index collections and removes associated current markers and instance variables. transform_part(project, part, x, y, rotation) rolls back a move that would change connectivity. Desktop tools still own selection, undo checkpoints and refresh.


## Live digital and HDL sessions

Use DigitalSession with an existing CWB schematic. For a sheet containing a
Verilog IC, Icarus is discovered the same way as for batch HDL.

```python
from circuitbench import DigitalSession, circuit

project = circuit.load("clocked-ic.cwb")
with DigitalSession(project, duration="100ns") as session:
    print(session.capabilities)
    session.set_inputs({"DL1": 0, "DL2": 1})
    session.step_event()
    print(session.time, session.values)
```

Adjust the input reference names to match the sheet. A multi-input update
takes effect at one timestamp. Live Icarus advances by one picosecond on a
manual drive; a native session settles at its current time. With Icarus,
step_event advances to the next scheduled stimulus timestamp, and values
contains the latest settled snapshot. In both cases advance accepts an
elapsed time. Call close explicitly when using a session outside a with block.


### Read live digital transitions

DigitalSession.trace_since(cursor=0) returns the next cursor and an immutable
sequence of transitions. Keep the returned cursor to avoid reading earlier
events again. Every transition carries time_fs as an integer and includes
its signal name and four-state value. Canvas nets use schematic names.
Digital internals use instance-qualified names, such as U1.delayed.

```python
with DigitalSession(project, duration="100ns") as session:
    cursor, initial = session.trace_since()
    session.set_input("DL1", 1)
    session.advance("20ns")
    cursor, updates = session.trace_since(cursor)
    for event in updates:
        print(event.time_fs, event.signal, event.value)
```

Check session.capabilities.live_trace before calling this method. The live
Icarus backend exposes transitions from time zero through the latest completed
command. It observes digital Icarus VCD signals. Real values, event declarations,
and simulator scheduling phases are outside this API.


## Timed main-canvas testbenches

Load a saved CWB and run its configured testbench with the same API the
desktop uses.

```python
from circuitbench import circuit, run_testbench

project = circuit.load("examples/digital/testbench-pass.cwb")
report = run_testbench(project)
assert report.passed
for check in report.checks:
    print(check.time_ps, check.signal, check.expected, check.observed, check.passed)
print(report.traces["y"])
```

Override the plan with duration, stimuli and expected keyword arguments.
Rows take time, exact net name, value and an optional radix (2, 8, 10 or 16).
An integer time is in picoseconds. Values use exact 0/1/X/Z comparison
using the trace state at or immediately before the check. The Report includes
the backend, times, individual results, canonical binary vectors, traces,
and solver diagnostics. Execution or configuration errors raise an exception
rather than becoming assertion failures.
