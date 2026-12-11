# CircuitBench refactoring status

## Baseline and first checkpoint

Baseline source is `ef13f4a`. The existing README modification and untracked
Android tree are outside this change. CB-Engine declares 0.8.0b0 and the GUI
distribution declares 0.7.2b0 with a strict engine dependency on 0.7.2b0.
The desktop runtime reports v0.8 beta. Recognition currently ships as the
`handwritten` package inside the GUI distribution.

Current execution paths use `circuitbench/simulation.py` for ngspice,
`digital_schematic.py` for native timing and HDL compilation, and
`digital_session.py` for interactive sessions. Qt controllers experience
different lifecycle contracts. `Project` and `Part` still combine model
and schematic data. The dominant GUI files are app.py, plotting.py and
canvas.py. The dominant model and extension files are model.py and
drawing_window.py. Preserve APIs and existing serialized semantics when
moving their responsibilities.

| Subsystem | Baseline physical lines |
| --- | ---: |
| CB-Engine Python | 5,120 |
| CB-GUI Python | 12,101 |
| Recognition Python | 3,523 |
| Production Python total above | 20,744 |
| Tests Python | 4,003 |
| docs Markdown | 562 |

Physical line counts include blank lines, use tracked files and group by
directory. Compatibility modules and entry points are outside this metric.

Baseline suite passed all 158 tests using isolated Qt settings and staged
Icarus. The numerical matrix matched d36f965 at absolute tolerance 1e-12 and
relative tolerance 1e-9. Operating point, DC, AC and transient plots and the
two engineering study cases matched. Full-suite time was 35.353 seconds.
Equivalent GUI screenshot pairs, resource usage, startup and interactive
latency baselines remain pending. The flagged release executable was
preserved and did not run for this work.

## Migration gates

- Phases 0–1. Baseline evidence and navigation completed. Use [FILE-TREE.md](FILE-TREE.md)
  and the curated [feature map](feature-ownership.json) for implementation ownership.
- Phase 2 started with a shared VCD parser. Batch reads stream into the
  existing result shape and live reads retain partial-line and exact-time
  behavior. The engine lost 15 physical lines. The 160-test suite passed.
  An identical 100,000-transition synthetic VCD took 0.114 s before and
  0.094 s after (minimum of three local runs). Broader cleanup remains open.
- Phase 3 began with `connectivity.resolve_nets`, which accepts terminal
  IDs, electrical links and labels. The schematic adapter supplies geometry
  contacts and preserves the original naming order and legacy model imports.
  All 161 tests passed and the numerical regression still matched d36f965.
- Phases 3–4 remaining. Separate an electrical snapshot from graphical state while
  keeping Project.load/dump compatible. Then converge backend dispatch and
  lifecycle. Verify engine imports, connectivity, numerical parity and HDL.
- Phases 5–7. Move graphical routing and interactions behind the editor's
  existing APIs, extract simulation controllers, and preserve plot objects.
  Verify the current Qt suite and equivalent before/after screenshots.
- Phases 8–9. Separate recognition packaging and audit resources, supported
  versions and wheel installation in isolated environments.
- Phase 10. Repeat baseline checks and complete the final report with measured
  performance and localized modification evidence.

The architecture migration remains open. [CHANGELOG.md](../../CHANGELOG.md)
records the phase changes. Baseline command outputs are local under .build.


## Optional package checkpoint and resumption

CB-Extensions has its own 0.8.0b0 distribution and retains the handwritten
import namespace. CB-GUI now declares 0.8.0b0 and accepts compatible 0.8
engine versions. All three wheels built and installed in an isolated folder.
The installed engine ran ngspice without GUI or AI imports and returned 5 V.
The installed GUI launched without recognition. After installing the extension,
the GUI opened the drawing window and both packaged support resources were present.
The wheels use separately provisioned models and solver binaries.

### Electrical snapshot checkpoint

Both compilers now receive a detached electrical snapshot through their
existing Project entry points. The snapshot records named nets, terminal
bindings, simulation parameters, models, recursive electrical subcircuits,
and resolved analog measurement targets. It omits graphical positions,
orientations, wire segments, symbol size and layout styling. The document
adapter retains the historical ordering of automatically assigned net
names. Saved .cwb files and public Project-based entry points are unchanged.

Verified 163 tests with Icarus and isolated Qt settings. The numerical
matrix matched d36f965 at absolute tolerance 1e-12 and relative tolerance
1e-9. Added snapshots that compile after schematic edits and a nested
digital case that forbids reading a schematic during compilation.

Next compare the ngspice worker, digital batch and live session lifecycle
paths before unifying execution. Start at `simulation.execute_run` and
`digital_session.DigitalSession`. Keep existing cancellation, run logging
and result persistence behavior. Graphical ownership and equivalent visual
captures also remain open. The Windows release executable was not rebuilt
or executed.
