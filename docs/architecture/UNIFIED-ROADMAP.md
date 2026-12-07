# Unified CircuitBench acceptance checklist

This repository tracks the Proteus and Qucs-S architecture requests against v0.8 beta. Status is based on executable behavior. The existing main Canvas, CB-Engine, Python API and CWB model remain the foundation.

| Requirement | Existing evidence | Implementation and acceptance |
| --- | --- | --- |
| Main canvas and library | app.py, canvas.py, digital_schematic.py | Preserve one canvas and wiring model for analog, digital, HDL, hierarchy and instruments. Open, edit, undo, save and rerun each kind. Add domain-aware probes and buses. |
| Circuit model, registry and API | model.py, circuitbench/__init__.py, commands.py | Versioned definitions for identity, symbols, pin domains and direction, properties, packages, electrical/digital/timing models, backend bindings, validation and documentation. Stable IDs, events, headless validation and simulation. Verify independent installations and legacy CWB/CBS where supported. |
| Analysis and backend routing | analysis.py, analysis_setup.py, simulation.py | Digital in the current Analysis Setup. Timing, truth table, interactive, and saved main-canvas testbench implemented. Extend single-event/time/clock steps, continuous, and breakpoint modes. Auto resolve nested analog/digital/mixed/HDL domains and allow explicit backend selection. Verify capability and incompatibility diagnostics. |
| Native simulation kernel | digital.py | Event ordering, delta cycles, vectors, 0/1/X/Z, sequential state and multi-driver resolution exist. Verify strength ordering, rise/fall, transport/inertial delay, setup/hold and pulse-width checks, feedback and initialization. |
| Interactive controls | digital_canvas.py | Batch run and toggle exist. Add persistent run/pause/resume/stop, manual stimulus and clocks, steps, conditions, throttled events and theme-configurable wire states. Verify state survives multiple input changes and pause. |
| Gates and sources | digital_schematic.py | AND, NAND, OR, NOR, XOR, XNOR, NOT, buffers, tri-state, clock, toggle and pattern are available. Add configurable fan-in, bidirectional/open-drain drivers, constant/pulse/pull/supply and drive strength/family. Verify tables, contention and timing. |
| Interactive I/O and displays | Digital library | Add switch, pushbutton, DIP, keypad, potentiometer, LED, seven-segment, hex, LCD and matrix. Verify interactive stimulus and rendering. |
| Sequential, timing and FSM | digital.py | D/JK/T/SR, D/SR latch, basic counter. Add master-slave/gated latch, up/down/ripple/synchronous/decade/ring/Johnson counters, SISO/SIPO/PISO/PIPO/universal registers, edge detector, delay, monostable, divider, FSM and sequence generator. Test clock/reset/enable/rollover. |
| Routing, arithmetic, memory and buses | Digital catalog | Add configurable MUX/DEMUX, binary/priority/BCD encoders, binary/BCD/display decoders, half/full adder, ALU, magnitude comparison, RAM/ROM/EEPROM/FIFO/register file, splitter, selector, extender and combiner. Verify exhaustive small truth tables, widths and memory sequencing. |
| IC families and analog library | Six functional 74xx chips and SPICE imports | Extend 74LS/HC/HCT/LV and CD4000 with characterized models, physical packages and multi-unit support. Include transformers, lines, IGBTs, comparators, regulators and amplifiers. Test against datasheets within model scope. |
| Editable schematic SubCircuit | model.py, subcircuit_designer.py, studies.py | Place empty instance, double-click editor using Canvas, map typed stable ports, embedded CWB import, library export, linked/missing-file tracking, convert selection, reusable shared definitions and independent copy. Verify saved edits and connected-port safety. |
| Hierarchy | Embedded source models and SPICE compiler | Recursively elaborate digital, analog and eventually mixed/HDL, keep independent instance state and hierarchical signal paths. Add navigation tree, tabs/breadcrumbs, internal probing, parameters, recursion/resource limits and stable pin geometry. Test multiple nested instances and connected pin rename/reposition/deletion/width changes. |
| HDL SubCircuit-IC | hdl.py, digital_canvas.py | Existing ANSI literal-width import, Icarus batch and live whole-schematic execution. Register a separate library kind and editor with embedded HDL by default, syntax, lines and indent, compile/testbench/logs, import/export and package metadata. Elaborate parameters/non-ANSI/macros using actual HDL tooling. Verify project portability and compiled bus widths. |
| HDL interactive runtime | Persistent whole-schematic Icarus process and batch VCD | Live single-solver input transactions and settled snapshots implemented. Live incremental VCD covers digital graph and HDL internals; track simulator phase observation, synchronized independent kernels, stronger settling diagnostics, live ALU/buses, and Verilator/GHDL adapters with export/testbench/assertion tooling. |
| Mixed-signal | Existing ngspice XSPICE gates | Domain/compiler bridge insertion, configurable ADC/DAC/threshold/supply families, Schmitt triggers, level shifters, voltage diagnostics. Verify analog–digital–analog round trip and synchronized traces. Track native cross-solver coordinator after XSPICE. |
| Analog analyses and lifecycle | ngspice, analysis.py, simulation.py | Preserve OP, DC/AC, transient, noise, transfer, poles/zeros, sensitivity, distortion, Fourier/FFT, temperature and parameter sweeps. Verify convergence controls, initial state, tolerances, timestep, model libraries, expansion, caching, diagnostics, pause/stop capabilities. |
| Instruments and communication | Waveform tools, analog sources | Engine acquisition and GUI controls for oscilloscope/triggers, logic analyzer, function/arbitrary/pattern generators, multimeter, frequency counter, Bode/spectrum/wattmeter, virtual terminal and UART/SPI/I2C models and decoders. Validate against known stimulus. |
| Result workbench | waveforms.py and existing GUI plots | Unify analog arrays and digital transitions with aligned axes, buses and radix, cursors/math/FFT, overlays, eye plots, measurements, protocol decoding and CSV/VCD/JSON. Test numeric agreement and interop. |
| Studies | study_math.py and analog UI | Preserve parameter/nested sweep, Monte Carlo, optimization, yield, sensitivity and automated measurements. Add worst-case, PVT/corner, stress and reliability with pass/fail across supported backends. Reproducible datasets and tolerance checks. |
| Recognition | handwritten/ and existing engine adapters | Preserve raster and ink recognition, OCR/CV, deterministic geometry and validation, introduce stroke model as evidence warrants. Compare saved recognition fixtures and connectivity. |
| Diagnostics | Existing validation and diagnostics panes | Structured severity/code/location with GUI navigation for floating inputs, contention, width/supply/voltage conflicts, disconnected/invalid nets, missing ground, rules, parameters, models, recursion, timing and unsupported backends. Test codes and highlights. |
| Testing and packaging | tests/, numerical_matrix.py, build-windows.ps1 | Run headless, GUI, compatibility, engine, backend, digital, mixed and numerical regressions. Compare against equivalent ngspice/LTspice, Logisim, Icarus/ModelSim, GHDL, Qucs/Proteus and datasheets as available. Measure runtime/memory before selecting acceleration. |
| Future scripting and processors | Existing Python Command and public API | Keep CB-Script's future parser on the same API. Track processor emulation as a later subsystem. Avoid new solver or language runtime in this milestone. |

## Milestones

- [ ] Typed ports, shared definitions, editable child canvas, CWB import, recursive domain selection and Digital Analysis Setup.
- [ ] Portable, editable HDL IC and persistent native interactive runtime.
- [ ] Interactive compiled HDL, mixed-signal bridges and synchronized instruments/results.
- [ ] Catalog, verification, advanced studies and deferred extensions.

Advance each item only with its acceptance evidence. Put the next unverified action here when handing off work.


## First implementation checkpoint

- [x] Empty embedded SubCircuit placement, editing with the existing Canvas, apply/export, embedded CWB reuse, typed and identified ports, and shared definition updates.
- [x] Recursive digital schematic elaboration, hierarchical internal net names, independent internal gates, and protection against interface changes that would detach a connected pin.
- [x] Auto, Digital Logic and Analog/XSPICE in Analysis Setup, with duration, timing, basic truth tables and a native interactive session.
- [x] Embedded HDL source import and a tabbed source editor for placed ICs. ANSI literal-width interface extraction is still the supported symbol generation path.
- [x] Exercise native Run/Pause/Step/Stop and a live input change in the GUI regression test.
- [ ] Extend the live session with clock-step, breakpoints, and worker-owned native playback. Persist stable instance identifiers and add Make Independent before expanding the port editing UI.
- [x] Run a persistent compiled counter on the main canvas. Icarus keeps one process across two rising edges, checks enable and async reset, and exits on Stop. Scheduled live observations agree with batch timing at the sampled timestamps.
- [x] Observe a delayed internal HDL pulse between two live commands. Flush and read Icarus's own VCD stream incrementally; record exact femtosecond timestamps for root nets and instance-qualified digital signals. Verify both edges in the main-canvas waveform viewer and compare the visible output against batch.
- [ ] Expose trace export and triggering across native, HDL and mixed-signal sessions. Verify aligned analog/logic/bus data through a shared instrument and results interface. Independent solver synchronization remains separate work.
- [ ] Complete linked imports, selection-to-subcircuit conversion, indexed project navigation, analogue/digital bridges, and the remaining catalog, results and verification items above.

Evidence lives in tests/test_hierarchy.py, tests/test_digital_schematic.py and the main-canvas GUI tests. The supplied architecture excerpt has a truncated middle section. The shared page did not expose its full text through browsing, so this checklist maps the visible specification and cannot certify coverage of omitted text.


## Live HDL checkpoint

- Engine API: DigitalSession.capabilities reports the backend, live input support, event-step semantics and observation scope. DigitalSession.set_inputs stages a simultaneous drive group. DigitalSession.close or its context manager stops and joins the runtime.
- Runtime: compile the connected schematic once with Icarus, using emitted Verilog for its native logic and direct HDL instances. A generated controller receives drive/advance/stop commands over pipes. Drives commit at integer picoseconds and the controller samples 1 fs later. Manual drives advance 1 ps; Step uses the next scheduled stimulus timestamp. The user can pause at observation boundaries.
- Verification: tests/test_hdl_live.py checks process affinity, counter/state retention, enable, reset, atomic drive groups, scheduled clock agreement, clean context exit and cleanup after an unexpected HDL finish. The GUI regression checks real Icarus through canvas toggles and Stop. Existing HDL batch tests remain in place.
- Scope: The controller uses one Icarus scheduler. It exposes digital VCD transitions through each completed command, including intermediate times and HDL internals. Scope is limited to dumpable digital signals and Icarus's VCD observations. It does not expose simulator regions, real-valued signals, independent solver synchronization, or analog/SPICE co-simulation.

## Live trace checkpoint

The persistent Icarus process itself produces the trace. A flush precedes each
successful state frame, and the engine reads only newly appended bytes. The
API reports integer femtoseconds. The desktop draws all observed signals on a
shared picosecond axis using the trace timestamps rather than the polling time.
No batch replay is used for live capture.

The acceptance fixture drives a pulse at 1 ps and reads again at 10 ps.
Both snapshots are low, but U1.delayed rises at 3.375 ps and falls at 5.625 ps.
The observed output agrees with batch at both edges. The GUI test inspects
those timestamps in the open waveform view. The initial architecture handoff
remains incomplete and does not establish global scope coverage.


## Main-canvas testbench checkpoint

- [x] Analysis Setup saves timed stimuli and expected named outputs to the CWB. The engine validates net names, input ownership, value width/radix, duration and conflicting stimuli.
- [x] CB-Digital and Icarus timing backends produce the same testbench report format, with one verdict per expected output. Open Waveforms uses the evaluated run's in-memory traces.
- [x] Verify native passing/failing examples, save/reopen, invalid rows, matching headless results, compiled HDL and the desktop waveform button.
- [ ] Add assertion windows, edge-based check timing and larger cross-backend suites. Next, define an edge-triggered expectation on a switching signal, and prove it against both backend traces using the shared report API. The standalone Verilog testbench path remains separate and intact.

This checkpoint covers the supplied requirement for exact timed values on a digital sheet. It does not reconcile the omitted sections of the original architecture or close mixed-signal verification.

## Shared document tabs checkpoint

- [x] Use one workspace tab strip for multiple independent schematics, standalone Verilog files, and embedded IC source.
- [x] Preserve state on tab switches and prompt on close. Route Save and Run to the active tab or its owning circuit. Preserve the existing child-schematic editor and simulation flows.
- [ ] Add non-modal hierarchy tabs and a shared project navigation tree. Next, test opening a nested schematic tab and committing it against the same revision and connected-port protections used by the current editor. Track optional session restore separately.

See [workspace implementation and evidence](WORKSPACE-TABS.md).
