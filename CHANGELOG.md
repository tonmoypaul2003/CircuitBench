# CircuitBench releases

## Unreleased

- Added a verified two-stage CMOS op-amp example with follower and loop-gain testbenches.

### v0.8.2 beta

- Added Copy LaTeX to the publication preview and unified plot export with a scope choice for multi-plot pages.

- Added publication preview with three styles, editable CircuitikZ, vector SVG, PDF and PNG export.
- Added non-electrical engineering annotations and an analog motif and net inspector.
- Added live schematic netlist editing with explicit draft simulation and saved run metadata.

- Fixed transistor model compilation overwriting mapped external ports. Floating analog definitions validate without artificial bias paths. Added pin/net diagnostics, ordered port mapping and explicit label naming.

- Added schematic copy, cut, paste, duplicate and net wiring selection. Moved Commands to Ctrl+Shift+C.
- Defaulted digital state graphs and report tables to captured native storage outputs, with all signals available separately.

- Added the [CircuitBench research monograph](docs/research/README.md), numerical experiments and offline Python source reference.

- Added digital truth and state transition tables to the state viewer and PDF reports.

- Redesigned the state graph viewer with fit and zoom controls and a searchable signal sidebar.

- Generate the state graph immediately and allow adding or dropping signals from its viewer.

- Render observed digital states as a connected, exportable state graph.

- Sorted the Settings sidebar alphabetically.

- Expanded desktop Settings with search, shortcuts, recovery, simulation defaults and diagnostics, export and model preferences, plugin recovery, performance, and accessibility controls.

- Added automatic plugin ribbon contributions and a recovery-backed Remove plugin action.

- Added Settings and Plugins under Help, CB-Engine runtime preferences, and a trusted local GUI plugin ZIP manager.

- Indexed schematic wire contacts and reused junction geometry between canvas repaints.

- Documented focused maintenance and release workflows and added a read-only tracked duplicate audit.

- Added exportable signal-path, pinout, controller reference, architecture and testbench failure diagrams.
- Added observed state-machine diagrams from digital traces and a jump from failed checks to the waveform cursor.
- Centered the desktop workspace at startup and render the simulation report schematic as a document figure.

- Added a Qt Android packaging probe command for supported build hosts.

- Added a Qt for Python Android staging tool for the desktop workspace and shared engine. Android APK deployment and feature parity remain pending.

## v0.8.1 beta — 2026-12-11

- Established the file tree, qualified symbol index, feature ownership map,
  and local freshness check. These development tools add no runtime requirements.
- Baseline at `ef13f4a` passed 158 tests and matched the analog numerical
  reference at absolute tolerance 1e-12 and relative tolerance 1e-9.
- Consolidated batch and live VCD parsing. Existing trace APIs and time units remain compatible.
- Separated electrical net resolution from schematic contact extraction. Existing imports and project files remain compatible.
- Packaged optional handwriting tools as CB-Extensions. CB-GUI now declares the 0.8 beta version and a compatible CB-Engine range.
- Analog and digital compilation share detached, coordinate-free circuit snapshots, including embedded subcircuits. Existing project files and public compiler calls remain compatible.
- [Refactoring status](docs/architecture/REFACTORING-REPORT.md) records the
  package versions, source metrics and outstanding milestones.

## v0.8 beta

- Integrated native digital gates, flip-flops, logic ICs, clocks, and imported Verilog subcircuits into the main schematic canvas and component library.

- Added a desktop digital schematic workspace and pure Python APIs for four-state gates, buses, clocks, stimulus, reusable chips, logic IC sections, truth tables and digital waveforms.
- Added optional Icarus Verilog compilation, testbenches and ANSI top-module placement on a connected digital schematic.
- Added descriptive port directions to reusable analog subcircuits.
- Included an alarm clock example that checks the alarm and midnight rollover.


## 0.7.2 beta

- Added a searchable command palette, right-click selection actions, precision value stepping, and a schematic minimap.
- Added linked X-axis navigation, bidirectional schematic and trace probing, and saved workspace layouts.
- Applied Atlassian-inspired semantic colors and clearer control states across the editor, Inspector, Results, and Simulation.
- Notifications can open Results, Diagnostics, or an export folder. **View → Notification history** keeps the most recent 50 messages for the current session.
- Invalid component edits show a message next to the Inspector fields and keep full details in Diagnostics.

## 0.7.1 beta

- Pan zoomed simulation graphs by middle-dragging, or enable left-drag panning under **Axes**.
- Refreshed the desktop light and dark palettes, with a blue default accent, clearer control states, and matching menus, Inspector, and Simulation styling.
- Save, simulation and export feedback appears in dismissible notification cards. Notifications default to the bottom left, with four corner choices and a configurable fade-out delay under **View**. Temporary messages start fading after two seconds by default. Diagnostics retain the full details of reported errors.

## 0.7.0 beta

- **Help → Check for updates** checks GitHub Latest and can install a newer checksum-verified release from the Windows executable.
- CB-Engine provides a standalone Python API for loading, validating and saving schematics, generating SPICE netlists and running ngspice headlessly.
- The desktop shares the engine model, simulation runner and numerical routines through CB-GUI. Existing schematics and desktop preferences stay compatible.

## 0.6.8 beta

- The desktop editor, menus, forms, Results tables, and Simulation window share a softer light and dark theme with a violet default accent.
- Inspector separates **Properties** and **Readings**. Select a component and open Readings to review voltage, current, power, and available pin values after an operating-point run or Live DC.
- **View → Theme** still controls light, dark, and custom accent preferences.

## 0.6.7 beta

- **Analysis setup** and **Netlist** are beside **Run**. The Simulate and View tabs include more existing commands with icons.
- Press **Escape** to return to Select from placement tools, including when a ribbon button has focus.
- Choose **Text annotation** or press **Shift+T**, then click on the schematic and type. Enter saves and Escape cancels. Double-click blank space to start a note, or an existing note to edit it.
- The Inspector uses compact collapsible sections for parameters, appearance, and pin readings. Controls follow the selected item.

## 0.6.6 beta

- The main editor opens with a CAD-style ribbon trial. **Draw**, **Simulate**, and **View** group existing commands. New, Open, Save, Run and the active analysis stay visible.
- **Collapse** frees drawing space. Click a ribbon tab to expand it again. On narrower windows, scroll the command row horizontally.
- Use **View → CAD ribbon workspace** to switch to the classic toolbars. CircuitBench remembers the choice. Open Component library or Inspector from the ribbon when needed.

## 0.6.5 beta

- Added schematic and Simulation shortcuts, including Space to run from the canvas and Space to pin in the active subplot.
- **Help → Keyboard shortcuts** and **F1** list both sets. Plot shortcuts preserve typing in expression fields.

## 0.6.4 beta

- The **Results** view groups Table, Text, Clear, Copy selected, and Export CSV on one row. Table actions appear in Table view.
- **Cursor tools** sits next to **Cursor** and appears while the cursor is on.
- The selected symbol sits above the reference field in the Inspector.
- Run an **Operating point** analysis, then toggle **Simulation → Show current flow** to animate conventional current at measured terminals. The schematic readings toggle works independently.
- Dependent sources use a polarity-marked diamond for voltage output and an arrow-marked diamond for current output. Their VCVS, VCCS, CCCS, or CCVS labels distinguish the control and output types.

## 0.6.3 beta

- The Inspector shows the selected symbol and separates AC sweep settings from the editable transient preview.
- Schematic placement and movement show alignment guides. Wire drawing highlights the target on the electrical grid.
- Plot controls are grouped by purpose. A/B readouts include delta units, hover crosshairs, and the existing pin-to-cursor workflow.
- An undriven AC sweep offers a link to the AC magnitude field.
- Results, Fourier harmonics, and sweep runs support sorting, row selection, clipboard copy, and CSV export.

## 0.6.2 beta

- Properties groups part parameters, appearance and available pin readings. Source waveform previews update as you edit the settings, before you apply them.
- Right-click a component, marker, wire or node to see its available editing and measurement actions. Pan with the middle mouse button.

## 0.6.1 beta

- The dockable Inspector brings component parameters, source editing, rotation, appearance, and available DC readings together.
- **Simulation → Live DC** refreshes operating-point readings after edits and colors wires by voltage polarity.
- Overlay a dashed reference trace from a saved waveform and set optional limits for automatic waveform measurements, including −3 dB bandwidth.

## 0.6

- Open **Import → Handwritten circuit** to draw or import a circuit sketch. Review reconstructed wiring and OCR values beside the source, then choose **OK** to open the result in the main schematic editor.
- Handwriting recognition loads optional model files from the local `models` folder. Existing `.cwb` files use the same format.

## 0.2 beta

- CircuitBench Simulation adds zoom in and out, a fit-to-data view, linear and logarithmic X axes, selectable X signals for V–I plots, and stacked or two-column subplots.
- Plot controls include line styles and thickness, pin marker shapes, editable axis titles and ticks, and customizable grid and background colors.
- Drag components from the library, insert two-terminal parts onto clear wires, and preview wire routing when moving connected parts.
- The desktop adds theme selection, operating-point readings and customizable voltage labels, individual marker selection, and a Help → About CircuitBench dialog.

## 0.1 beta

The first CircuitBench preview includes an independent schematic editor, SPICE model and subcircuit import, and the bundled ngspice 47 simulation engine. It supports DC operating points and sweeps, AC sweeps, and transient runs.

- Draw circuits with conventional device symbols, grouped selection, and voltage and current markers.
- Review results in a separate plot window with subplots, trace expressions, sample pins, and PNG and PDF export.
- Import the bundled ngspice starter pack and the Qucs-S diode catalog on demand.

Download `CircuitBench.exe` and run it on Windows x64. The application, Qt runtime, and ngspice are included in the single file. The beta build is unsigned.

The standalone Windows smoke test exercised model import, a 5 V divider operating point, a 201-point AC sweep, and PNG and PDF export.
