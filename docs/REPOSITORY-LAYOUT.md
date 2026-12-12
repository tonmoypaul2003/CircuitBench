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

## Workbench maintenance

Give each task one outcome and a short acceptance check. For architectural
work, record the plan before changing code. For a resumed task, start with
the current commit, open issue, or relevant project-log entry. Store decisions
and verification in short Markdown notes linked from the owning document.

Use the architecture symbol index to find the relevant modules, then read
the smallest useful source and test sections. Keep build logs in `.build/`
and read their summaries or failing sections first. Load the skills and
connectors needed for the current task. Developer-facing release notes and
diagnostics should retain exact commands, versions, and failure details.

Run `python scripts/audit_tracked_files.py` to review exact duplicates in the
source tree. It reads tracked files and leaves the working tree intact. Check
ownership before consolidating: examples, test fixtures, runtime licenses,
and compatibility files may be identical for separate reasons.

| Files | Location |
| --- | --- |
| Reusable source, maintained docs and fixtures | Tracked owner directory in the table above |
| Local staging, temporary build tools and logs | `.build/` |
| Desktop release executable | `build/<version>/CircuitBench.exe` and identical root copy |
| Android packaging output | `build/android/` |

For releases, build from committed source. Verify the staged executable before
copying it to the local distribution paths and uploading it. Record the
commit, build hash, verification, and release link in `PROJECT-LOG.txt`.
