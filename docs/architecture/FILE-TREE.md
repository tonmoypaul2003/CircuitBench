# File tree and function navigation

CB-GUI builds and renders schematics, then calls the headless CircuitBench API.
The engine compiles snapshots and runs ngspice, native digital logic, or Icarus.
The desktop invokes optional handwriting recognition and applies its schematic draft.
The current project model still stores electrical and graphical state together.
Bundled solver and model assets live under runtime/ and models/.

Run the navigation utility with --query before opening implementation files.
Use --file, --symbol, and --impact to inspect a narrower set of references.
The JSON index includes qualified symbols and source ranges. Static imports do not
capture dynamic calls. Feature ownership and associated tests are curated.

## Feature ownership

- **analysis.configuration** — [circuitbench_gui/analysis_setup.py](../../circuitbench_gui/analysis_setup.py) · `setup`
- **canvas.clipboard** — [circuitbench/clipboard.py](../../circuitbench/clipboard.py) · `paste`
- **canvas.interaction** — [circuitbench_gui/canvas.py](../../circuitbench_gui/canvas.py) · `Canvas.mousePressEvent`
- **device.parameters** — [circuitbench/model.py](../../circuitbench/model.py) · `part_parameters`
- **device.symbols** — [circuitbench_gui/canvas.py](../../circuitbench_gui/canvas.py) · `Canvas.draw_symbol`
- **digital.logic** — [circuitbench/digital_schematic.py](../../circuitbench/digital_schematic.py) · `compile_design`
- **digital.testbench** — [circuitbench/digital_testbench.py](../../circuitbench/digital_testbench.py) · `run_testbench`
- **electrical.connectivity** — [circuitbench/connectivity.py](../../circuitbench/connectivity.py) · `connectivity`
- **electrical.snapshot** — [circuitbench/electrical.py](../../circuitbench/electrical.py) · `capture`
- **handwriting.recognition** — [handwritten/vision.py](../../handwritten/vision.py) · `detect`
- **hdl.compilation** — [circuitbench/hdl.py](../../circuitbench/hdl.py) · `run`
- **project.serialization** — [circuitbench/model.py](../../circuitbench/model.py) · `Project.load`
- **simulation.cancellation** — [circuitbench/simulation.py](../../circuitbench/simulation.py) · `execute_run`
- **simulation.ngspice** — [circuitbench/simulation.py](../../circuitbench/simulation.py) · `NgspiceBackend`
- **subcircuit.hierarchy** — [circuitbench/hierarchy.py](../../circuitbench/hierarchy.py) · `child_project`
- **waveform.rendering** — [circuitbench_gui/plotting.py](../../circuitbench_gui/plotting.py) · `Waveform.paintEvent`
- **wire.routing** — [circuitbench/commands.py](../../circuitbench/commands.py) · `routed_move`

## First-party files

### root

Repository entry points

- [app.py](../../app.py) — Compatibility entry point for circuitbench_gui.app.
- [build-windows.ps1](../../build-windows.ps1) — build windows
- [fetch-ngspice-models.ps1](../../fetch-ngspice-models.ps1) — fetch ngspice models
- [pack-icarus.ps1](../../pack-icarus.ps1) — pack icarus
- [pyproject.toml](../../pyproject.toml) — pyproject
- [run.ps1](../../run.ps1) — run

### circuitbench

Headless API, electrical models, simulation and results

- [circuitbench/__init__.py](../../circuitbench/__init__.py) — Public programming interface for the CircuitBench engineering engine.
- [circuitbench/analysis.py](../../circuitbench/analysis.py) — Analysis planning and persistent run allocation.
- [circuitbench/circuit.py](../../circuitbench/circuit.py) — Public circuit loading, storage and verification.
- [circuitbench/clipboard.py](../../circuitbench/clipboard.py) — Detached schematic selections for clipboard and duplicate operations.
- [circuitbench/commands.py](../../circuitbench/commands.py) — Shared component edits with validation before mutation.
- [circuitbench/component.py](../../circuitbench/component.py) — Public component queries.
- [circuitbench/connectivity.py](../../circuitbench/connectivity.py) — Electrical net extraction from a CircuitBench schematic document.
- [circuitbench/digital.py](../../circuitbench/digital.py) — Pure Python digital circuits, timed stimulus and reusable chip interfaces.
- [circuitbench/digital_schematic.py](../../circuitbench/digital_schematic.py) — Translate the main schematic's electrical connectivity to a digital design.
- [circuitbench/digital_session.py](../../circuitbench/digital_session.py) — Persistent interactive simulation over a main-canvas schematic snapshot.
- [circuitbench/digital_tables.py](../../circuitbench/digital_tables.py) — Digital table data shared by the desktop viewer and report export.
- [circuitbench/digital_testbench.py](../../circuitbench/digital_testbench.py) — Timed testbenches for native and Verilog-based digital schematics.
- [circuitbench/electrical.py](../../circuitbench/electrical.py) — Detached electrical inputs shared by the SPICE and digital compilers.
- [circuitbench/hdl.py](../../circuitbench/hdl.py) — Icarus Verilog integration and schematic-driven HDL stimuli.
- [circuitbench/hdl_live.py](../../circuitbench/hdl_live.py) — A persistent Icarus session for a connected digital schematic.
- [circuitbench/hierarchy.py](../../circuitbench/hierarchy.py) — Shared typed interfaces for embedded schematic definitions.
- [circuitbench/model.py](../../circuitbench/model.py) — Versioned schematic, connectivity compiler and SPICE export.
- [circuitbench/motifs.py](../../circuitbench/motifs.py) — Conservative structural matches. These describe wiring, not operating regions.
- [circuitbench/net.py](../../circuitbench/net.py) — Public electrical net queries.
- [circuitbench/netlist.py](../../circuitbench/netlist.py) — Public SPICE compilation and export.
- [circuitbench/overlays.py](../../circuitbench/overlays.py) — Combining saved and parametric simulation results.
- [circuitbench/plot_math.py](../../circuitbench/plot_math.py) — Evaluate numeric expressions over simulation samples.
- [circuitbench/power.py](../../circuitbench/power.py) — Electrical power calculated from transient terminal currents.
- [circuitbench/qucs_library.py](../../circuitbench/qucs_library.py) — Import discrete diode models from the Qucs-S 0.0.10 library format.
- [circuitbench/results.py](../../circuitbench/results.py) — Public result access and CSV export.
- [circuitbench/simulation.py](../../circuitbench/simulation.py) — Headless ngspice execution and saved run artifacts.
- [circuitbench/spice_library.py](../../circuitbench/spice_library.py) — Portable subset of self-contained ngspice subcircuit libraries.
- [circuitbench/state_diagram.py](../../circuitbench/state_diagram.py) — Infer state transitions observed in a digital simulation trace.
- [circuitbench/study_math.py](../../circuitbench/study_math.py) — study math
- [circuitbench/vcd.py](../../circuitbench/vcd.py) — Incremental reader for the scalar and vector VCD emitted by Icarus.
- [circuitbench/waveform_math.py](../../circuitbench/waveform_math.py) — waveform math
- [circuitbench/waveforms.py](../../circuitbench/waveforms.py) — Read a single ASCII ngspice plot and export vectors.

### circuitbench_gui

Qt application, construction, rendering and presentation

- [circuitbench_gui/CircuitBench.qss](../../circuitbench_gui/CircuitBench.qss) — CircuitBench
- [circuitbench_gui/__init__.py](../../circuitbench_gui/__init__.py) — CircuitBench desktop presentation package.
- [circuitbench_gui/analysis_setup.py](../../circuitbench_gui/analysis_setup.py) — Desktop analysis selection, batch preparation and diagram export.
- [circuitbench_gui/app.py](../../circuitbench_gui/app.py) — CircuitBench desktop entry point.
- [circuitbench_gui/canvas.py](../../circuitbench_gui/canvas.py) — Schematic canvas using integer model coordinates.
- [circuitbench_gui/command_bar.py](../../circuitbench_gui/command_bar.py) — Interactive native Python commands for the active schematic.
- [circuitbench_gui/design_studies.py](../../circuitbench_gui/design_studies.py) — design studies
- [circuitbench_gui/desktop04.py](../../circuitbench_gui/desktop04.py) — Session history, sweep inspection and desktop presentation controls.
- [circuitbench_gui/desktop_theme.py](../../circuitbench_gui/desktop_theme.py) — Colors, Qt styles and toolbar glyphs for the desktop workbench.
- [circuitbench_gui/device_symbols.py](../../circuitbench_gui/device_symbols.py) — Schematic glyphs for discrete ngspice devices.
- [circuitbench_gui/diagrams.py](../../circuitbench_gui/diagrams.py) — CircuitBench document figures and focused engineering diagrams.
- [circuitbench_gui/digital_canvas.py](../../circuitbench_gui/digital_canvas.py) — Main-canvas digital symbols, part settings and simulation presentation.
- [circuitbench_gui/digital_lanes.py](../../circuitbench_gui/digital_lanes.py) — Compact digital signal lanes using CircuitBench plot colors and one time axis.
- [circuitbench_gui/digital_tables.py](../../circuitbench_gui/digital_tables.py) — Bind digital tables to the captured run and its selected state signals.
- [circuitbench_gui/digital_testbench.py](../../circuitbench_gui/digital_testbench.py) — Edit and present a saved digital testbench in the desktop.
- [circuitbench_gui/engineering_notes.py](../../circuitbench_gui/engineering_notes.py) — Non-electrical callouts stored with ordinary schematic annotations.
- [circuitbench_gui/engineering_table.py](../../circuitbench_gui/engineering_table.py) — Sortable tables with common clipboard and CSV actions.
- [circuitbench_gui/hierarchy_editor.py](../../circuitbench_gui/hierarchy_editor.py) — Edit an embedded definition with the normal schematic editor.
- [circuitbench_gui/inspector.py](../../circuitbench_gui/inspector.py) — Draw a source's configured waveform independently of simulation results.
- [circuitbench_gui/inspector_section.py](../../circuitbench_gui/inspector_section.py) — Collapsible sections for the selection inspector.
- [circuitbench_gui/keyboard_commands.py](../../circuitbench_gui/keyboard_commands.py) — Keyboard commands for the schematic and Simulation windows.
- [circuitbench_gui/motif_inspector.py](../../circuitbench_gui/motif_inspector.py) — Inspect the active sheet's electrical topology without editing the schematic.
- [circuitbench_gui/netlist_editor.py](../../circuitbench_gui/netlist_editor.py) — A per-document SPICE draft with explicit, single-analysis execution.
- [circuitbench_gui/notifications.py](../../circuitbench_gui/notifications.py) — Nonmodal desktop notifications anchored to the active work area.
- [circuitbench_gui/pinout_view.py](../../circuitbench_gui/pinout_view.py) — Interactive pin layout preview for imported Verilog components.
- [circuitbench_gui/plotting.py](../../circuitbench_gui/plotting.py) — Interactive simulation plots and export.
- [circuitbench_gui/plugin_engine.py](../../circuitbench_gui/plugin_engine.py) — Local plugin installation and lazy loading for the desktop edition.
- [circuitbench_gui/plugin_panel.py](../../circuitbench_gui/plugin_panel.py) — Plugin manager UI for locally supplied, trusted desktop extensions.
- [circuitbench_gui/preferences.py](../../circuitbench_gui/preferences.py) — Preferences shared by desktop settings and their consumers.
- [circuitbench_gui/publication.py](../../circuitbench_gui/publication.py) — Publication drawings in grid coordinates, independent of viewport and selection.
- [circuitbench_gui/settings_dialog.py](../../circuitbench_gui/settings_dialog.py) — Application-wide preferences for the CircuitBench desktop.
- [circuitbench_gui/settings_pages.py](../../circuitbench_gui/settings_pages.py) — Functional settings pages shared by the desktop preferences dialog.
- [circuitbench_gui/simulation_worker.py](../../circuitbench_gui/simulation_worker.py) — Qt notification adapters for the headless simulator.
- [circuitbench_gui/smoke_test.py](../../circuitbench_gui/smoke_test.py) — Verify the packaged editor and its embedded simulator.
- [circuitbench_gui/state_graph.py](../../circuitbench_gui/state_graph.py) — Render observed digital states as a self-contained SVG graph.
- [circuitbench_gui/state_viewer.py](../../circuitbench_gui/state_viewer.py) — A graph-first viewer for observed digital states.
- [circuitbench_gui/studies.py](../../circuitbench_gui/studies.py) — Desktop simulation studies and schematic inspection tools.
- [circuitbench_gui/subcircuit_designer.py](../../circuitbench_gui/subcircuit_designer.py) — Connect the nets of a saved schematic to a reusable block symbol.
- [circuitbench_gui/update_dialog.py](../../circuitbench_gui/update_dialog.py) — Qt workflow for checking, downloading, and applying an update.
- [circuitbench_gui/updater.py](../../circuitbench_gui/updater.py) — Download and apply official CircuitBench Windows releases.
- [circuitbench_gui/workbench_tools.py](../../circuitbench_gui/workbench_tools.py) — Small Qt tools that share the schematic editor's existing actions.
- [circuitbench_gui/workspace.py](../../circuitbench_gui/workspace.py) — Shared desktop tabs for independent schematics and Verilog documents.
- [circuitbench_gui/workspace_ribbon.py](../../circuitbench_gui/workspace_ribbon.py) — Compact command ribbon for the desktop schematic workspace.

### handwritten

Optional recognition, drawing inputs and schematic reconstruction

- [handwritten/__init__.py](../../handwritten/__init__.py) — Handwritten circuit input for CircuitBench Desktop.
- [handwritten/canvas_sharing.py](../../handwritten/canvas_sharing.py) — Bridge the handwriting editor to its paired local browser canvas.
- [handwritten/component_values.py](../../handwritten/component_values.py) — Extract local text and cautiously associate engineering values with symbols.
- [handwritten/drawing_inputs.py](../../handwritten/drawing_inputs.py) — Shared drawing and annotation inputs for reconstruction.
- [handwritten/drawing_window.py](../../handwritten/drawing_window.py) — Handwritten circuit window embedded in CircuitBench Desktop.
- [handwritten/geometry.py](../../handwritten/geometry.py) — Validate handwritten page geometry.
- [handwritten/handwriting_ocr.py](../../handwritten/handwriting_ocr.py) — Offline TrOCR inference using Studio's existing ONNX CPU runtime.
- [handwritten/image_conversion.py](../../handwritten/image_conversion.py) — Read and normalize a handwritten circuit image.
- [handwritten/ink_tools.py](../../handwritten/ink_tools.py) — Geometry helpers for editable ink.
- [handwritten/lan_canvas.py](../../handwritten/lan_canvas.py) — Single-device LAN transport. Desktop owns and validates all canvas edits.
- [handwritten/model_paths.py](../../handwritten/model_paths.py) — Locate user-provided local models in source and packaged installations.
- [handwritten/pairing.py](../../handwritten/pairing.py) — Display a local canvas pairing link and its offline QR code.
- [handwritten/reconstruction.py](../../handwritten/reconstruction.py) — Recover wire nets from Studio geometry and symbol detections.
- [handwritten/schematic_bridge.py](../../handwritten/schematic_bridge.py) — Use the existing CircuitBench schematic editor for reviewed reconstruction.
- [handwritten/schematic_router.py](../../handwritten/schematic_router.py) — Route reviewed nets on CircuitBench's integer schematic grid.
- [handwritten/source_orientation.py](../../handwritten/source_orientation.py) — Infer source direction from marks inside the detected symbol.
- [handwritten/vector_io.py](../../handwritten/vector_io.py) — Editable SVG interchange for the vector shapes emitted by Studio.
- [handwritten/vision.py](../../handwritten/vision.py) — Raster tracing and optional CPU inference for CircuitBench Studio.
- [handwritten/web_canvas.html](../../handwritten/web_canvas.html) — web canvas
- [handwritten/windows_ocr.ps1](../../handwritten/windows_ocr.ps1) — windows ocr

### compat

Legacy import and launch compatibility

- [compat/__init__.py](../../compat/__init__.py) — Opt-in adapters for historical CircuitBench module names.
- [compat/analysis_setup.py](../../compat/analysis_setup.py) — Compatibility entry point for circuitbench_gui.analysis_setup.
- [compat/canvas.py](../../compat/canvas.py) — Compatibility entry point for circuitbench_gui.canvas.
- [compat/circuit.py](../../compat/circuit.py) — Compatibility alias for circuitbench.model.
- [compat/design_studies.py](../../compat/design_studies.py) — Compatibility entry point for circuitbench_gui.design_studies.
- [compat/desktop04.py](../../compat/desktop04.py) — Compatibility entry point for circuitbench_gui.desktop04.
- [compat/desktop_theme.py](../../compat/desktop_theme.py) — Compatibility entry point for circuitbench_gui.desktop_theme.
- [compat/device_symbols.py](../../compat/device_symbols.py) — Compatibility entry point for circuitbench_gui.device_symbols.
- [compat/engineering_table.py](../../compat/engineering_table.py) — Compatibility entry point for circuitbench_gui.engineering_table.
- [compat/inspector.py](../../compat/inspector.py) — Compatibility entry point for circuitbench_gui.inspector.
- [compat/inspector_section.py](../../compat/inspector_section.py) — Compatibility entry point for circuitbench_gui.inspector_section.
- [compat/keyboard_commands.py](../../compat/keyboard_commands.py) — Compatibility entry point for circuitbench_gui.keyboard_commands.
- [compat/plot_math.py](../../compat/plot_math.py) — Compatibility alias for circuitbench.plot_math.
- [compat/plotting.py](../../compat/plotting.py) — Compatibility entry point for circuitbench_gui.plotting.
- [compat/qucs_library.py](../../compat/qucs_library.py) — Compatibility alias for circuitbench.qucs_library.
- [compat/results.py](../../compat/results.py) — Compatibility alias for circuitbench.waveforms.
- [compat/simulation_worker.py](../../compat/simulation_worker.py) — Compatibility entry point for circuitbench_gui.simulation_worker.
- [compat/spice_library.py](../../compat/spice_library.py) — Compatibility alias for circuitbench.spice_library.
- [compat/studies.py](../../compat/studies.py) — Compatibility entry point for circuitbench_gui.studies.
- [compat/subcircuit_designer.py](../../compat/subcircuit_designer.py) — Compatibility entry point for circuitbench_gui.subcircuit_designer.
- [compat/workspace_ribbon.py](../../compat/workspace_ribbon.py) — Compatibility entry point for circuitbench_gui.workspace_ribbon.

### packages

Distribution packaging

- [packages/cb-extensions/pyproject.toml](../../packages/cb-extensions/pyproject.toml) — pyproject
- [packages/cb-gui/pyproject.toml](../../packages/cb-gui/pyproject.toml) — pyproject

### tests

Verification

- [tests/__init__.py](../../tests/__init__.py) — CircuitBench source regression suite.
- [tests/regression/numerical_matrix.py](../../tests/regression/numerical_matrix.py) — Compare the installed ngspice backend through the baseline and current code.
- [tests/test_digital.py](../../tests/test_digital.py) — test digital
- [tests/test_digital_repairs.py](../../tests/test_digital_repairs.py) — Regressions from the digital schematic and waveform screenshots.
- [tests/test_digital_schematic.py](../../tests/test_digital_schematic.py) — test digital schematic
- [tests/test_digital_testbench.py](../../tests/test_digital_testbench.py) — Main-canvas testbench regressions with native events and actual compiled HDL.
- [tests/test_engine.py](../../tests/test_engine.py) — Public headless API and dependency boundary regressions.
- [tests/test_file_index.py](../../tests/test_file_index.py) — Navigation files must match actual source paths and symbols.
- [tests/test_gui.py](../../tests/test_gui.py) — test gui
- [tests/test_gui_plugins.py](../../tests/test_gui_plugins.py) — test gui plugins
- [tests/test_hdl_live.py](../../tests/test_hdl_live.py) — test hdl live
- [tests/test_hierarchy.py](../../tests/test_hierarchy.py) — test hierarchy
- [tests/test_publication.py](../../tests/test_publication.py) — test publication
- [tests/test_state_diagram.py](../../tests/test_state_diagram.py) — test state diagram
- [tests/test_updater.py](../../tests/test_updater.py) — test updater
- [tests/test_vcd.py](../../tests/test_vcd.py) — test vcd
- [tests/test_workbench.py](../../tests/test_workbench.py) — test workbench
- [tests/test_workspace.py](../../tests/test_workspace.py) — Desktop multi-document acceptance checks.

### examples

Runnable examples

- [examples/cmos-opamp/CMOS op-amp follower.cwb](../../examples/cmos-opamp/CMOS op-amp follower.cwb) — CMOS op amp follower
- [examples/cmos-opamp/CMOS op-amp loop gain.cwb](../../examples/cmos-opamp/CMOS op-amp loop gain.cwb) — CMOS op amp loop gain
- [examples/cmos-opamp/design.py](../../examples/cmos-opamp/design.py) — Generate the editable amplifier and verify both benches with CB-Engine.
- [examples/digital/alarm_clock.py](../../examples/digital/alarm_clock.py) — Run from the repository root after installing CB-Engine and Icarus Verilog.
- [examples/digital/alarm_clock.v](../../examples/digital/alarm_clock.v) — alarm clock
- [examples/digital/alarm_clock_tb.v](../../examples/digital/alarm_clock_tb.v) — alarm clock tb
- [examples/digital/dff-clocked.cwb](../../examples/digital/dff-clocked.cwb) — dff clocked
- [examples/digital/live_counter.cwb](../../examples/digital/live_counter.cwb) — live counter
- [examples/digital/testbench-fail.cwb](../../examples/digital/testbench-fail.cwb) — testbench fail
- [examples/digital/testbench-pass.cwb](../../examples/digital/testbench-pass.cwb) — testbench pass
- [examples/gui-plugins/handwriting/plugin/__init__.py](../../examples/gui-plugins/handwriting/plugin/__init__.py) — Example plugin that opens the existing handwriting workspace.
- [examples/python/bandpass.py](../../examples/python/bandpass.py) — Run an existing CircuitBench schematic without the desktop.

### scripts

Developer tools

- [scripts/audit_tracked_files.py](../../scripts/audit_tracked_files.py) — Report identical tracked files without changing the workspace.
- [scripts/build_android_qt_probe.py](../../scripts/build_android_qt_probe.py) — Build a Qt Android packaging probe from a fresh CircuitBench staging tree.
- [scripts/stage_android_qt.py](../../scripts/stage_android_qt.py) — Stage the shared CircuitBench workspace for Qt for Python on Android.
- [scripts/update_file_index.py](../../scripts/update_file_index.py) — Generate and query the first-party CircuitBench source index.
