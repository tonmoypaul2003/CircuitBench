# CircuitBench

CircuitBench is a Windows desktop workbench for drawing schematics, running ngspice simulations, and analyzing waveforms. The same engineering engine is available as a standalone Python library.

## Desktop

**[Download for Windows x64](https://github.com/tonmoypaul2003/CircuitBench/releases/latest/download/CircuitBench.exe)** · [Release notes](https://github.com/tonmoypaul2003/CircuitBench/releases/latest)

1. Open CircuitBench.exe. The Windows build includes ngspice.
2. Choose **File → Examples → Load voltage divider example**.
3. Press **F5** to run and inspect the readings.

Draw circuits with built-in components, import SPICE models, and reuse your own subcircuits. Run operating-point, AC, DC, transient, and noise analyses, parameter sweeps, and design studies. Inspect waveforms with cursors and measurements, or export plots, data, and PDF reports.

## Python engine

Use CB-Engine to load and validate a .cwb schematic, generate a SPICE netlist, and run ngspice without Qt. See the [Python API](docs/architecture/PYTHON-API.md) and [band-pass example](examples/python/bandpass.py).

## Documentation

| Start here | Covers |
| --- | --- |
| [User guide](USER-GUIDE.md) | Schematic editing, simulation, keyboard shortcuts, and exports |
| [Contributing](CONTRIBUTING.md) | Source setup, tests, and Windows packaging |
| [Repository layout](docs/REPOSITORY-LAYOUT.md) | Source ownership and compatibility imports |
| [Changelog](CHANGELOG.md) | Desktop changes by version |

Developed by Tonmoy Paul. [GPL-3.0-only](LICENSE) · [Bundled runtime notices](runtime/licenses/NOTICES.md)
