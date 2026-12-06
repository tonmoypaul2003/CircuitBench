# CB-Engine and CB-GUI migration

The desktop and Python entry points share the same circuit model, SPICE compiler, ngspice runner and waveform parser. The desktop keeps the editor, schematic painting, waveform viewer, preferences and workspace.

```mermaid
flowchart LR
  Python["Python callers"] --> API["circuitbench public API"]
  GUI["circuitbench_gui"] --> Engine["CB-Engine services"]
  API --> Engine
  Engine --> Backend["ngspice backend"]
```

## Migration mapping

| Previous location | Current location | Responsibility |
| --- | --- | --- |
| circuit.py | circuitbench/model.py | Project and component state, geometry, connectivity, persistence, SPICE compilation |
| results.py and plot_math.py | circuitbench/waveforms.py and circuitbench/plot_math.py | Rawfile parsing, measurements, expressions and design math |
| plotting.py | circuitbench/waveform_math.py and circuitbench_gui/plotting.py | Waveform calculations and Qt presentation |
| app.py and studies.py | circuitbench/analysis.py, simulation.py and circuitbench_gui/ | Analysis planning, run directories, backend and desktop orchestration |
| design_studies.py | circuitbench/study_math.py and circuitbench_gui/design_studies.py | Trial generation, results, Fourier parsing and study dialogs |
| spice_library.py and qucs_library.py | circuitbench/ | Model and library parsing |
| Remaining desktop modules | circuitbench_gui/ | Widgets, interaction and resources |
| handwritten/ | handwritten/ | Optional recognition, bound to the canonical model |

Legacy flat imports resolve to the relocated modules when compat/ is on PYTHONPATH. Current tests and application code import the packages directly. Existing CWB loading and serialization use the same schema and validation as before. No separate CBS format or fixture was found. Existing projects and saved desktop settings do not need migration.

## State and execution

An EngineSession owns its active Project and latest completed result. Use separate sessions for parallel callers. Each headless run serializes a snapshot, compiles the existing netlist and allocates its own temporary folder. The desktop uses the same services with its persistent history directories. A Qt worker invokes the backend for ordinary simulations and Live DC, and signals completion back to the GUI thread. Cancellation uses a threading event. The desktop holds an EngineSession for its project and latest simulation. Its undo and redo actions call the shared snapshot restoration service and retain their existing stack boundaries. Saved run browsing stays in the desktop.

## Verification and outstanding work

- The pre-migration offscreen suite passed 83 tests. The post-migration suite passed 86 with python -m unittest -q and QT_QPA_PLATFORM=offscreen.
- The divider and saved band-pass netlists and node assignments matched the captured baseline. Representative samples matched within 1e-12 absolute and 1e-9 relative tolerance. The desktop and headless API produced identical values across 151 frequencies and five vectors on the driven band-pass circuit.
- Both wheels built and installed locally. The engine ran the band-pass fixture with Python -I -S using the installed wheel and no Qt. The installed GUI launched offscreen. The frozen Windows build passed its smoke test, including library import, handwriting insertion, bias and AC runs, noise, design variables, and plot exports.
- Numerical baselines cover the divider and band-pass fixtures. Existing tests and the executable smoke cover other workflows. See the follow-up evidence and regression matrix below.

## Follow-up migration

- AnalysisBatch owns job order and stop-on-failure behavior. The engine assigns each parameter combination to its job before execution. The desktop advances the same batch through its existing per-run display and history workflow. The headless run_plan iterator uses the same queue.
- The engine owns pending, running, completed, failed and cancelled execution events. Headless callers can subscribe with a callback and Qt workers relay lifecycle events without moving widget updates off the GUI thread.
- Trial validation, per-trial execution, cancellation, failure capture, and yield and optimization summaries moved into the engine. Cancellation preserves successful partial results in the existing study.json layout. The desktop still chooses the session destination and renders the result.
- Tuning previews and transient power use cancellable background tasks. Waveform overlay alignment and transient power calculations use shared headless routines.
- Component edits, routed movement and snapshot restoration use shared commands. The desktop keeps its UI checkpoints so existing undo behavior is preserved. Independent callers can edit components and obtain routed schematic copies without a GUI.

## Remaining verification scope

The verification below covers representative offscreen views and electrical cases. Desktop-specific selection, clipboard, dialog, and undo-stack orchestration continue to use the existing Qt layer.

## Follow-up verification evidence

- With QT_QPA_PLATFORM=offscreen, python -m unittest -q passed 89 tests. A 12-test targeted run covered the headless import boundary, snapshot isolation, grouped sweep assignments and events, Monte Carlo and optimization values, mid-trial desktop cancellation, live tuning, transient power, component editing and undo.
- The desktop Cancel button interrupted the second trial in the targeted study test. The first trial remained in study.json at 5 V, the cancelled flag was set, and the original schematic was unchanged.
- Reran the driven band-pass comparison after the desktop session change. All 755 values across 151 frequencies and five vectors agreed exactly between the API and the desktop run.
- Rebuilt and installed both wheels. The installed engine executed a 5 V divider batch with Python -I -S and no Qt import. The installed GUI instantiated the editor with the same Project as its EngineSession.
- A local band-pass microbenchmark compared the best of five 500-call runs against 9d93a9e. Load, connectivity and netlist generation measured 204, 61 and 206 microseconds per call, compared with 199, 64 and 197 microseconds. GUI rendering and solver throughput were outside this benchmark.
- Light and dark offscreen editor and Simulation captures matched 9d93a9e pixel for pixel in all four representative views.
- The rebuilt Windows executable passed its frozen smoke test. The root and versioned binaries had the same SHA-256.

## Pre-split numerical regression matrix

Run `python tests/regression/numerical_matrix.py` from the repository root with Git, PyQt6 and ngspice available. Set NGSPICE or pass --solver to select a different executable. The runner extracts d36f965 into a temporary directory, uses the same ngspice binary for both sides, and compares baseline desktop results with the current engine. It leaves the working tree and packaged executable in place.

| Circuit and analysis | Rows | Vectors | Measurement records |
| --- | ---: | ---: | --- |
| Divider, operating point | 1 | 3 | Bias with pass limits |
| Divider, source-voltage DC sweep | 11 | 4 | Interpolated voltage |
| RC low-pass, phased AC sweep | 201 | 4 | Magnitude at 1 kHz |
| RC low-pass, pulse transient | 529 | 4 | Interval RMS, integral, mean and unavailable-vector error |

All 2,967 vector samples matched component-wise in real and imaginary parts at an absolute tolerance of 1e-12 plus 1e-9 times the baseline magnitude. Netlists, ngspice decks, node assignments, vector headers, measurement limits, verdicts and error text matched exactly. The seeded Monte Carlo study reproduced all five trials and 4/5 yield. The optimization reproduced all five trials and the best tested result of 2.5 V at 3 kΩ. Both study summaries matched exactly. The ngspice executable SHA-256 was 22d5cae2bd32b2e39157a8d27bf457122f68285b72a9ebefdf41551b628233ab.

The offscreen suite passed 90 tests. The added desktop workflow opened an existing CWB file, edited its resistor, saved a new CWB, reopened it and displayed the expected 0.75 V AC response. Existing wiring, move, undo/redo and study cancellation checks passed. The four pixel-identical light and dark captures remain the visual evidence for this source state because this pass changed only tests and documentation.

The matrix covers the listed fixtures and the bundled Windows solver. Noise, distortion, Fourier, pole-zero, sensitivity, transfer function, additional devices and solver versions are outside this pre-split comparison. Existing suite and smoke coverage for those features remains in place. Native-window appearance and interactive theme exploration are outside the offscreen check.

## Acceptance workflow

The desktop open/edit/save/reopen integration test now loads the same saved schematic into an independent EngineSession. It compares the desktop waveform names and every plotted value with the headless result, and checks that both routes expose the same named measurement. This fixture is generated from the built-in divider and does not depend on an external band-pass file. The earlier workspace band-pass comparison still provides evidence for a real saved design.

The circuit command boundary now includes orthogonal wiring, junction placement, deletion with electrical metadata cleanup, and single-part transforms that roll back if connectivity changes. Component placement already calls Project.add. Model and subcircuit parsers are shared, while import dialogs and placement workflows still coordinate their edits in CB-GUI. Run notifications cross the worker boundary. General project and edit subscriptions are outside the implemented event interface.

Existing schematics use .cwb. The loader does not key off the extension, but no separate historical .cbs schema or fixture is present in this repository. Compatibility with a distinct .cbs format is unverified.

The current command-boundary change passed 92 offscreen tests, including rollback of a transform that would merge nets. The d36f965 comparison passed again, and the earlier four visual states were reproduced pixel for pixel. Both new wheels installed locally and passed their isolated engine and offscreen desktop checks. The rebuilt executable passed the packaged smoke test and matched the SHA-256 of the root copy.
