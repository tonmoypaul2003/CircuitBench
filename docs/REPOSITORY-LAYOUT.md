# Desktop repository layout

| Location | Contents |
| --- | --- |
| circuitbench/ | Headless engine and public Python API |
| circuitbench_gui/ | Qt desktop application, dialogs and theme |
| compat/ | Opt-in aliases for legacy source scripts |
| handwritten/ | Optional handwriting recognition and canvas sharing |
| packages/cb-gui/ | Desktop Python package configuration |
| tests/ | Engine, electrical and GUI tests |
| tests/regression/ | Numerical comparison against the pre-split desktop |
| examples/python/ | Headless examples |
| docs/architecture/ | Architecture audit, migration report and API guide |
| reference/ | Design and interoperability research |
| runtime/ | Bundled solver, models and application resources |

Launch the source desktop with python app.py. app.py is the only Python file at the repository root. The packaged smoke test lives in circuitbench_gui/. Import application code from circuitbench or circuitbench_gui. Older scripts that import flat names such as circuit or results can add compat/ to PYTHONPATH alongside the repository root.

Run the suite from the repository root with python -m unittest -q. Set QT_QPA_PLATFORM=offscreen for a headless GUI test run. Run the optional pre-split comparison with python tests/regression/numerical_matrix.py.

Build output goes into build/<version>/, with an identical desktop executable at the root. The ignored .build/ directory holds staging and local verification artifacts.
