# CircuitBench architecture audit

The baseline is desktop commit d36f965. The existing README edits and Android directory are independent work. The Windows simulator fixture is bandpass.cwb in the workspace. The desktop format uses .cwb and the Project serializer defines its schema.

```mermaid
flowchart TD
    Editor --> Canvas
    Editor --> QtProcess[QProcess and saved runs]
    Editor --> Studies[Study dialogs]
    Studies --> Sp[ngspice subprocess]
    Editor --> Circuit[circuit model, geometry and compiler]
    Canvas --> Circuit
    Circuit --> Libraries[SPICE and Qucs parsers]
    Circuit --> Math[Expression and design-variable math]
    QtProcess --> Results[Raw parsing and measurements]
    Sp --> Results
    Results --> Circuit
    Results --> Math
```

| Module | Baseline responsibility and coupling |
|---|---|
| circuit, plot_math, results | Project, Part, Profile, versioned JSON, connectivity, routed movement, compilation, waveform and measurement algorithms. Pure Python. |
| spice_library, qucs_library | Model library parsing and validation. Pure Python. |
| app | Editor owns the project, undo, profile sequencing, logs and results. Live DC and standard runs each manage QProcess. |
| analysis_setup | Qt configuration and export mixed with sweep assignments, target mutation and run allocation. |
| design_studies, studies | Qt dialogs and reports mixed with Fourier parsing, Monte Carlo sampling, interpolation, FFT and visible-window measurement logic. |
| canvas, device_symbols, inspector, plotting | Qt interaction and painting. Canvas uses engine integer geometry but owns viewport conversion. Plotting mixes display interpolation with cursor state. |
| desktop04, workspace_ribbon, desktop_theme, keyboard_commands, engineering_table | Session selection and presentation, shared actions, style settings, shortcut bindings and result tables. |
| subcircuit_designer | Qt port and symbol editing over the reusable circuit model. |
| handwritten | Qt drawing and review, pure reconstruction helpers, optional OCR, OpenCV, ONNX and pairing dependencies. |
| runtime, build-windows.ps1, requirements | Bundled ngspice and models, PyInstaller packaging and desktop dependencies. |

## Migration sequence and risks

1. Capture existing tests and representative electrical outputs before moving modules.
2. Relocate pure modules with legacy aliases so existing imports retain identical class identities.
3. Extract analysis planning and use a shared simulation backend from the Python API and desktop. Preserve saved-run metadata, cancellation, and Qt-thread-only widget updates.
4. Verify independent installation and compare baseline output. Keep Qt widgets and optional recognition dependencies in the desktop boundary.

The highest-risk seams are QProcess cancellation, persistent result metadata, handoff to the existing plot viewer, and packaged simulator discovery. Preserve formats and numerical algorithms. Exercise desktop tests after each extraction. Existing coverage includes device models, hierarchical circuits, Fourier, sweeps and waveform operations. Additional checks should cover independent installation and concurrent engine sessions.
