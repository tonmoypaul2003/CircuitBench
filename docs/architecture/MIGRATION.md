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

Legacy root imports resolve to the relocated modules. Existing CWB loading and serialization use the same schema and validation as before. No separate CBS format or fixture was found. Existing projects and saved desktop settings do not need migration.

## State and execution

An EngineSession owns its active Project and latest completed result. Use separate sessions for parallel callers. Each headless run serializes a snapshot, compiles the existing netlist and allocates its own temporary folder. The desktop uses the same services with its persistent history directories. A Qt worker invokes the backend for ordinary simulations and Live DC, and signals completion back to the GUI thread. Cancellation uses a threading event. The desktop retains its project reference, undo stack and history presentation.

## Verification and outstanding work

- The pre-migration offscreen suite passed 83 tests. The post-migration suite passed 86 with python -m unittest -q and QT_QPA_PLATFORM=offscreen.
- The divider and saved band-pass netlists and node assignments matched the captured baseline. Representative samples matched within 1e-12 absolute and 1e-9 relative tolerance. The desktop and headless API produced identical values across 151 frequencies and five vectors on the driven band-pass circuit.
- Both wheels built and installed locally. The engine ran the band-pass fixture with Python -I -S using the installed wheel and no Qt. The installed GUI launched offscreen. The frozen Windows build passed its smoke test, including library import, handwriting insertion, bias and AC runs, noise, design variables, and plot exports.
- Numerical baselines cover the divider and band-pass fixtures. Existing tests and the executable smoke cover other workflows. Full interactive visual parity, a per-analysis numerical baseline, and comparable performance benchmarks remain unverified.
- Design-study loops still run through desktop controllers, with synchronous execution in some study paths. Sweep history and undo/redo still live in the desktop. A shared command and event layer and a public batch study API remain open. The GUI uses lower-level engine services directly for these workflows.

Next migration phase covers asynchronous study orchestration and engine-owned run events while retaining the existing dialogs and saved run layout.
