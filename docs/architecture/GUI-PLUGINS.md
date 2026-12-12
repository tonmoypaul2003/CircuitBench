# CircuitBench Settings and desktop plugins

Open **Help → Settings** or press **Ctrl+,**. Categories cover
appearance, workspace, CB-Engine runtimes, schematic readings, notifications,
plugins, and updates and help. ngspice, the Icarus compiler and vvp can use
automatic discovery or user-selected executable paths. Circuit-specific
analysis stays in the schematic and is accessible from the CB-Engine page.

## Install a plugin

Open **Help → Plugins → Manage plugins**, select **Install plugin ZIP** and confirm that
you trust its publisher. The plugin's commands appear under **Help → Plugins → Plugin
name**. Enabled plugins with ribbon commands also appear automatically in the
**Plugins** ribbon tab. Disable or remove a plugin in the manager to remove its
commands from the open schematic tabs. The removal action moves its files into
the local plugin directory's `.removed` folder. Already open plugin windows
may need to be closed separately.

Plugins run in the desktop Python process with the application's permissions.
Use trusted packages. The first API accepts local ZIP files containing Python
sources and resources. It does not install Python dependencies or replace an
already installed plugin ID.

## Package layout

```text
plugin.json
plugin/
  __init__.py
  further_modules.py
```

`plugin.json` has an integer `api` (currently 1), a unique lowercase `id`, display
`name`, `version`, and a `commands` object mapping labels to functions in
`plugin/__init__.py`. An optional `ribbon` array names commands to show in the Plugins ribbon.
CircuitBench reads that metadata when each sheet opens, and loads Python code
when a command is used. The engine passes the active editor to each function. A
plugin can open its own Qt dialog or use existing editor operations. Use
relative imports for its own modules. Qt and third-party packages must already
be available to the host. Editor internals beyond this command contract may
change across releases.

The handwriting example invokes the existing desktop handwriting workspace.
It demonstrates installing and running a command while preserving the built-in
handwriting entry point. From the repository root, package it with PowerShell:

```powershell
Push-Location examples/gui-plugins/handwriting
python -m zipfile -c ../../../.build/HandwritingTools.zip plugin.json plugin
Pop-Location
```
