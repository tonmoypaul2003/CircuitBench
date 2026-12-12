# Desktop Settings

Open **Help → Settings** or press **Ctrl+,**. Search by a setting name or
category. New preference rows display their default and current source in a
tooltip and support individual and page resets. Existing project editing
controls retain their existing reset behavior.

| Area | Available controls |
| --- | --- |
| Keyboard Shortcuts | Edit schematic, installed plugin and Simulation commands. Validate conflicts within the supported command lists, and import or export JSON profiles. Restart to apply the bindings. |
| Canvas & Drawing | Default canvas grid display size, wheel zoom, grid visibility, and horizontal-first or vertical-first wire routing. Electrical coordinates stay on the project grid. |
| Files & Recovery | Project and export folders, periodic recovery snapshots, per-open-sheet snapshot retention and restoring saved document tabs at startup. Recovery writes separate .cwb files and never overwrites an open project. |
| Simulation Defaults | Temperature, absolute and relative tolerances, and transient step and stop for new schematics. A separate desktop ngspice timeout applies at execution. |
| Project Settings | Open the current schematic's Analysis Setup and project simulation options. Existing projects retain their stored values. |
| Solver Diagnostics | Query executable versions and exercise ngspice XSPICE conversion or the persistent Icarus runtime. Results describe the probes that ran. |
| Waveforms & Reports | Default bus radix, schematic export format, and the default PDF report sections. |
| Libraries & Models | Default model folder and an explicit import action reporting issues from the existing model importer. |
| Plugins | Compatibility and declared commands, recovery of removed plugins, optional boolean preferences, and a startup safe mode. |
| Performance & Storage | Live DC scheduling, timeline event label spacing, recent run display limit, and run storage folder. Display limits do not delete saved simulation results. |
| Accessibility | Desktop font scale on restart, schematic label scale, reduced notification and current-flow motion, and labels for all four scalar logic states. |

Plugin API 1 manifests may declare a `settings` object keyed by setting ID.
Each value supplies a text `label` and a boolean `default`. Commands can read
the saved value from the editor's QSettings using
`plugins/<plugin-id>/<setting-id>`. Older plugin packages remain valid.

Recovery covers schematic files. Unsaved standalone Verilog buffers use the
existing close and save workflow. The saved-tab list includes file-backed
top-level documents.
