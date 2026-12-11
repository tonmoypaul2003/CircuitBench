# Contributing to CircuitBench

## Run from source on Windows

Python 3.12 x64 is the verified environment for the desktop executable. From the repository root, create a virtual environment, install the two packages, and start the desktop.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . -e packages/cb-gui
.\.venv\Scripts\python.exe app.py
```

For local handwriting development, add `-e packages/cb-extensions` to the install command. In installed distributions, `cb-gui[recognition]` brings in CB-Extensions. The extension retains the `handwritten` namespace and its separately provisioned model files. The source desktop can use the bundled ngspice runtime. Set the NGSPICE environment variable to select another executable. For engine-only development, install the root package with `python -m pip install -e .` and see the [Python API guide](docs/architecture/PYTHON-API.md).

## Run the checks

Run these from the repository root using the environment above.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest -q
.\.venv\Scripts\python.exe tests/regression/numerical_matrix.py
```

The numerical matrix requires Git history containing commit d36f965 and an available ngspice executable. It compares a representative set of analyses, waveform measurements, and design studies with the pre-split application. See the [migration report](docs/architecture/MIGRATION.md) for its coverage.

## Build the Windows executable

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build-windows.ps1 -Python .\.venv\Scripts\python.exe
```

The builder places the executable under `build/<version>/` and updates the root copy. Both are local artifacts. When changing the desktop, record the change and verification in [PROJECT-LOG.txt](PROJECT-LOG.txt). Keep generated files out of source commits.

Use [the repository map](docs/REPOSITORY-LAYOUT.md) to locate the relevant code. Put reusable circuit and simulation logic in CB-Engine and Qt presentation in CB-GUI. Use canonical package imports for new code.
