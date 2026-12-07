# Shared workspace tabs checkpoint

Baseline 728b54b, desktop v0.8 beta. Source and builds remain local.

- Host one existing Editor per schematic tab to retain its undo history, viewport, selection, run results and active simulator.
- Host standalone Verilog files and per-instance embedded HDL in the same tab strip. Standalone Run compiles the saved file. Embedded Run applies the editor to its owning circuit and runs that circuit.
- Confirm Save, Discard or Cancel for dirty documents. Close owned source tabs with the circuit after prompting. Cancel leaves documents open.
- Acceptance tests cover creating/opening both document types, switching with edits, canceling unsaved closes, scoped Save/Run, and packaged startup.
- Next verification after interruption: run tests.test_workspace, then the default suite, numerical matrix, and Windows package smoke. Check PROJECT-LOG.txt and BUILD-VERIFICATION.json before recording completion.

## Implemented and tested

- Workspace starts with one normal schematic Editor, then hosts additional Editor instances as tabs. Each holds its own Project, viewport, undo history, and simulation state.
- Standalone Verilog files and embedded HDL share one document strip. Embedded source validation and application use the same implementation as the existing HDL dialog. A replaced or removed owning IC cannot be overwritten by its stale source tab.
- The GUI regressions exercise create/open, switching, keyboard Save, Cancel, Save and Discard, and Run routing. The optional Icarus test runs a standalone file without invoking the open schematic's simulator. Packaging smoke also opens and closes a code tab.
- The hierarchical schematic child editor and standalone digital workbench retain their existing workflows. There is no session restore across an application restart.

## Reported desktop repairs

The top-level menu now sits above the tabs. Fixed painting when an empty
SubCircuit has no pins. Added smaller digital symbols, base selection, canvas
readings, a hexadecimal seven-segment display and rerouting for connected
digital rotations. Digital waveform pages use the Simulation window and link to
the standard numeric plot tools. The digital state page remains the source for
exact four-state and wide-bus readings.

Icarus discovery now supports a local bundled runtime. Prepare it from an
MSYS2 UCRT64 installation with pack-icarus.ps1, then run build-windows.ps1.
The runtime is bundled from .build and is not stored in source control.
Package sources and licensing information are in docs/architecture/ICARUS.md.
