# CircuitBench user guide


## Workspace tabs

Use the **+** beside the document strip to create a schematic or Verilog source, or open existing files. **File → New** and **Open** also open tabs. Switching tabs keeps each schematic's viewport, edit history, and results, and each code tab's text and cursor. Use the close button or **Ctrl+W**. A modified document offers **Save**, **Discard**, or **Cancel**.

**Save** in a schematic tab saves that schematic. Save in a standalone Verilog tab writes that source file. Its **Run** button saves and runs the active source with Icarus. Double-clicking a placed HDL IC opens its source in the same strip. Save in that embedded editor applies the changes to the owning schematic, which must also be saved to store them on disk. **Run** applies the source and runs its owning schematic. Closing a schematic also checks its open IC source tabs for unsaved edits.


**Desktop v0.8 beta** adds the [Digital workspace and Verilog guide](docs/DIGITAL-WORKSPACE.md).

**Desktop source guide · v0.7.2 beta**

[Published Windows releases](https://github.com/tonmoypaul2003/CircuitBench/releases) · [Contributor setup](CONTRIBUTING.md)

## Desktop v0.7.2 beta

The desktop uses neutral light and dark surfaces with distinct colors for selection, focus and status. The existing theme and accent options apply throughout the editor and Simulation.

Use **Show results**, **View diagnostics**, or **Open folder** when a notification offers an action. **View → Notification history** keeps the latest 50 messages for the current session and offers **Clear history**. Notifications appear on the main window. To open the output dock, use a notification action or **View → Simulation output**. If an Inspector edit fails validation, read the message next to the fields and correct the input. The full message is also available in Diagnostics.

Open **Edit → Settings…** or press **Ctrl+,** to adjust appearance, workspace layout, the ngspice executable, schematic readings, current flow, and notifications. The same window provides update checks and keyboard help. Changes apply immediately. The default notification position is bottom left, with a 2-second delay.

In Simulation, the response display selector offers magnitude, phase, and decibels when Frequency is the X signal. Time-domain, DC and other plots without a frequency axis show their real values. Hover over **X signal** for details.

### Workbench tools

- Press **Ctrl+K** to search commands, component references, and analysis profiles. Press Enter to run the selected entry. Use Up and Down to choose a result while continuing to type.
- Right-click a component for Rotate, Edit value, or marker controls. With multiple parts selected, right-click a selected component for **Align horizontally** or **Distribute horizontally**. Connected edits are accepted only when the connectivity check passes. Undo reverts the whole layout edit.
- In the Inspector, Up and Down step numeric resistor, capacitor, and inductor drafts by 1%. Hold Shift for 10% steps. The reset icon restores the applied value. The source preview continues updating while its draft is edited.
- When zoomed in on a schematic, drag the minimap viewport to navigate. **View → Workspace layout** offers Draw, Debug, and Waveform Review. Save your dock arrangement there to restore it next time.
- In Simulation, **Link X axes** synchronizes pan and zoom horizontally across subplots with the same X signal, scale, and manual limits. Each keeps its Y range and A/B readings. Use **Axes → Include in linked X axes** to exclude a subplot.
- Select a voltage, current, or power trace to highlight its schematic net or part. Right-click a schematic net and choose **Reveal waveform trace** to locate it in an open plot. Selecting a wire while Simulation is visible also reveals a matching trace.

### Publication figures and engineering annotations

Choose **File → Export → Schematic diagram…**. Pick Textbook color, Analog CMOS or Monochrome, then adjust resistor style, line weight, grid, values, annotations and available operating-point voltages. Export SVG or PDF for vector graphics, PNG for an image, or LaTeX for editable CircuitikZ. The preview follows the current schematic geometry. Some custom and digital devices use labeled terminal blocks.

Use **Copy LaTeX** to paste the current figure directly into your article. **Export LaTeX** saves the same code as a file. For LaTeX, add `\usepackage{graphicx,circuitikz}` to the preamble and place `\input{Schematic.tex}` inside your figure. The fragment scales to the current line width. Keep the exported file beside your article or give its relative path.

Choose **Draw → Engineering annotations** for current arrows, polarity, looking-in resistance, shaded stages and math labels. Enter a label such as `V_CC`, set the span in grid units, then click the anchor. Negative spans reverse the direction. Double-click to edit, drag to move and use Delete to remove. These marks do not create electrical connections.

**View → Motifs and nets…** shows differential pairs, current mirrors and possible cascodes. Select a stage or terminal to highlight its devices and nets. Matches describe topology, not bias or gain.

### Live netlist

Open **Simulation output → Netlist**. The generated SPICE text follows schematic changes until you edit it. **Run edited netlist** runs the draft with the active analysis, while the ordinary Run button uses the schematic. Keep one analysis card immediately before `.end`. Control blocks and external includes are unsupported. The draft belongs to the open document and is not stored in the CWB. A schematic change retains the draft but blocks its execution until you regenerate. Copy any edits you want to keep before choosing **Regenerate**. Edited runs retain their deck in the run folder and omit schematic bias readings.

### Inspector and schematic view

The Inspector always displays each symbol in its standard orientation. Press **Enter** in a reference, value, or inline source field to apply the edit. **Selection appearance** lets you set and reset text and symbol colors independently. Use **View → Show schematic minimap** to control whether the minimap appears when zoomed in.

### Simulation commands and Python

On the canvas, use **Ctrl+C** to copy, **Ctrl+X** to cut, **Ctrl+V** to paste and **Ctrl+D** to duplicate without replacing the schematic clipboard. Select multiple parts and wires together to retain their relative positions. Right-click a net and choose **Select net wiring** for its wire segments and junctions. Pasted labels keep their names and therefore connect to the same named nets. The schematic clipboard is shared across open sheets within CircuitBench. Text editors retain their normal clipboard shortcuts.

While working on the schematic, press **Ctrl+Shift+C** to open **Simulation output → Command**. Inside text fields, **Ctrl+C** still copies the selected text. **View → Open Commands** and **Ctrl+backtick** also open the console. Select the adjacent **Diagnostics** tab for the engine log.

Commands runs native Python with the active project and CB-Engine API already available as `cb`. Enter accepts assignments, imports, API calls, and indented blocks. Submit an empty line to finish an indented block. **Up** and **Down** recall commands, and **Esc** clears a pending block.

```python
parts = cb.component.list()
print([part.ref for part in parts])
result = cb.simulate(analysis="ac_sweep", start=10, end=10_000)
bode(result, node="out")
```

**Ctrl+K** continues to list editable API examples, run Python lines prefixed with **>**, and open local Python scripts. It shares variables and output with the console. A successful `cb.simulate()` on the open schematic writes a saved run and fills Results. Sweeps also open the plot viewer. Without an explicit analysis, the command uses the active profile if enabled in Analysis Setup, or the first enabled profile. Use `run()` for the complete desktop plan with progress and cancellation. Direct Python calls wait for completion. The Windows executable includes Python.

See the [CB-Engine Python API guide](docs/python-api/CircuitBench-Python-API.pdf) for complete workflows, result formats, and headless examples.

## Desktop v0.7.1 beta

Use **View → Theme** to switch between Light, Dark, and System. **Accent color** customizes the highlight, and **Reset accent color** restores the default blue palette. Buttons, tabs, inputs, lists, and menus show distinct hover, selected, disabled, and keyboard focus states.

CircuitBench shows notifications when a schematic is saved, a simulation completes or stops, or a waveform CSV is exported. Hover over a temporary notification to keep it visible, or select **Dismiss notification** to close it. Error notifications stay visible until dismissed or superseded. The full error remains in **Simulation output → Diagnostics**. Notifications appear at the bottom left by default. Use **View → Notification placement** to choose a corner for the editor and Simulation window. Use **View → Notification fade-out delay** to set how long temporary notifications stay visible before fading. The default is 2 seconds. CircuitBench remembers both settings.

In Simulation, zoom into a graph, then middle-drag to pan horizontally or vertically. For a trackpad or a mouse without a middle button, enable **Axes → Pan with left drag**. Turn it off to resume left-drag cursor and pin controls. Use **Axes → Fit data** to restore the full view.

## Desktop v0.7.0 beta

The desktop and the standalone Python API share CB-Engine. Existing .cwb schematics open through the same desktop workflow. To validate or simulate a schematic from Python without Qt, see the [Python API guide](docs/architecture/PYTHON-API.md).

### Update CircuitBench on Windows

Choose **Help → Check for updates**. CircuitBench checks the GitHub release marked **Latest**. If that release has a newer version, you can download and install it directly from the packaged Windows app. The updater verifies the executable against GitHub's SHA-256 digest before asking the running application to close. Save any open edits when prompted. CircuitBench then replaces its executable and restarts.

The executable's folder must be writable. For a protected folder, use a writable location or follow your administrator's installation process. The updater compares version numbers, so a rebuild published under the same version is installed by downloading that executable manually. Source launches can check for updates but are updated through Git.

## Desktop v0.6.8 beta

- The desktop editor, menus, forms, Results tables, and Simulation window share a softer light and dark theme with a violet default accent.
- Inspector separates **Properties** and **Readings**. Select a component and open Readings to review voltage, current, power, and available pin values after an operating-point run or Live DC.
- **View → Theme** still controls light, dark, and custom accent preferences.

## Desktop v0.6.7 beta

- **Analysis setup** and **Netlist** are beside **Run**. The Simulate and View tabs include more existing commands with icons.
- Press **Escape** to return to Select from placement tools, including when a ribbon button has focus.
- Choose **Text annotation** or press **Shift+T**, then click on the schematic and type. Enter saves and Escape cancels. Double-click blank space to start a note, or an existing note to edit it.
- The Inspector uses compact collapsible sections for parameters, appearance, and pin readings. Controls follow the selected item.

## Desktop v0.6.6 beta

- The main editor opens with a CAD-style ribbon trial. **Draw**, **Simulate**, and **View** group existing commands. New, Open, Save, Run and the active analysis stay visible.
- **Collapse** frees drawing space. Click a ribbon tab to expand it again. On narrower windows, scroll the command row horizontally.
- Use **View → CAD ribbon workspace** to switch to the classic toolbars. CircuitBench remembers the choice. Open Component library or Inspector from the ribbon when needed.

## Desktop v0.6.5 beta

Open **Help → Keyboard shortcuts** or press **F1** for the in-app reference. Click the canvas to use schematic drawing shortcuts. Plot controls apply to the active subplot. When typing in an input field, ordinary keys remain available for editing.

### Schematic shortcuts

| Shortcut | Action |
|---|---|
| `F` / `Shift+F` | Fit schematic |
| `G` | Place ground |
| `L` | Place net label |
| `M` / `Ctrl+M` | Place voltage marker |
| `Ctrl+Shift+M` | Place differential voltage marker |
| `Ctrl+I` / `Ctrl+Alt+I` | Place current marker |
| `Ctrl+P` / `Ctrl+Alt+P` | Place power marker |
| `A` | Analysis setup |
| `Space` / `F5` | Run simulation |
| `Shift+F5` | Cancel active simulation |
| `Ctrl+H` / `Ctrl+Shift+H` | Open or close handwritten circuit window |
| `F6` | Open Simulation window |
| `Ctrl+L` | Preview netlist |
| `Esc` | Select / cancel drawing mode |
| `W` | Draw wire |
| `J` | Place junction |
| `P` | Find component |
| `R` | Rotate selected part |
| `Delete` | Delete selection |
| `Shift+T` | Add text annotation |
| `Alt+Return` | Edit selection properties |
| `Ctrl+Shift+R` | Toggle schematic readings |
| `Ctrl+Shift+F` | Toggle operating-point current flow |
| `Ctrl+Shift+Y` | Open Session History |
| `Ctrl+N` | New schematic |
| `Ctrl+O` | Open schematic |
| `Ctrl+S` | Save schematic |
| `Ctrl+Shift+S` | Save schematic as |
| `Ctrl+Z` | Undo |
| `Ctrl+Y` | Redo |
| `Arrow keys` | Move selected items |
| `F1` | Shortcut reference |

### Simulation shortcuts

| Shortcut | Action |
|---|---|
| `F` / `Shift+F` | Fit axes |
| `C` | Toggle cursor |
| `G` | Toggle grid |
| `T` | Add trace |
| `Space` | Pin the cursor point |
| `Ctrl+Space` | Set or clear A |
| `Ctrl+Shift+Space` | Arm or clear B |
| `Shift+C` | Cursor setup |
| `L` | Axis limits |
| `P` | Manage pinned points |
| `I` | Find intersections |
| `Esc` | Clear cursor readings |
| `+` / `=` | Zoom in |
| `-` | Zoom out |
| `Ctrl+Shift+N` | Add subplot |
| `Shift+F11` | Toggle focused subplot |
| `Alt+Down` | Select next subplot |
| `Alt+Up` | Select previous subplot |
| `Ctrl+N` | Add plot page |
| `Ctrl+W` | Close plot page |
| `Ctrl+Tab` | Select next plot page |
| `Ctrl+Shift+Tab` | Select previous plot page |
| `Ctrl+E` | Focus expression input |
| `Ctrl+Shift+E` | Export plot |
| `F6` / `Shift+F6` | Return to schematic |
| `Left / Right` | Step the live cursor, A, or B |
| `F1` | Shortcut reference |

## Desktop v0.6.4 beta

- The **Results** view groups Table, Text, Clear, Copy selected, and Export CSV on one row. Table actions appear in Table view.
- **Cursor tools** sits next to **Cursor** and appears while the cursor is on.
- The selected symbol sits above the reference field in the Inspector.
- Run an **Operating point** analysis, then toggle **Simulation → Show current flow** to animate conventional current at measured terminals. The schematic readings toggle works independently.
- Dependent sources use a polarity-marked diamond for voltage output and an arrow-marked diamond for current output. Their VCVS, VCCS, CCCS, or CCVS labels distinguish the control and output types.

## Desktop v0.6.3 beta

- In the **Inspector**, use **AC sweep → AC magnitude** for frequency-domain drive. Set **Transient waveform → Amplitude** and frequency for time-domain behavior. If an AC sweep has no drive, choose **Edit source…** above its graph to reach AC magnitude.
- Alignment guides appear when placing or moving parts. In Wire mode, a ring marks the grid point where the route will connect to a pin or wire.
- The simulation workspace groups actions under **Trace**, **Axes**, **Cursor tools**, and **Pins**. Place A or B at a pinned point in **Cursor tools → Cursor setup…**. The readout beneath the plot shows cursor values and differences in the applicable units.
- **Results → Table**, the Fourier table, and **Sweep runs…** support sorting, copying selected rows, and exporting CSV. Select rows to export a subset or clear selection to export the whole table. **Results → Text** retains the copyable transcript.

## Desktop v0.6.2 beta

- Open **View → Inspector** or right-click a component and choose **Properties**. Sections show the applicable parameters, appearance controls, and available voltage, current and power readings for the selection.
- Select a voltage or current source to preview DC, sine, pulse, exponential, or piecewise-linear input and edit its parameters in place. Choose **Apply source parameters** to save. The preview describes the configured source waveform.
- Right-click a node or a wire to inspect its readings, copy its name, edit its display label, or add available measurement markers. Right-click a component for its editing controls and a power marker where supported. Middle-drag still pans the canvas.

## Desktop v0.6.1 beta

- **View → Inspector** opens the dockable panel for the selected component. Edit its parameters, rotate it or open its appearance controls. An available DC operating point adds pin voltages, currents and power.
- **Simulation → Live DC** updates the preview after edits settle. Blue wires have positive DC voltage, purple wires have negative DC voltage, and grey wires are within 1 mV of zero. The preview does not add entries to Session History.
- **Reference trace…** overlays a saved waveform on the active subplot. The selected run must share the plot's original X axis. The reference uses linear interpolation where X ranges overlap.
- Under **Simulation studies → Automatic waveform measurements…**, optionally set lower and upper limits. Results show PASS or FAIL, including for −3 dB bandwidth when the frequency sweep contains both crossings.

## What's new in v0.5.3 beta

- **Simulation workspace.** The top bar holds subplot and export controls. Sweep runs and Saved waveforms sit at the far right. Select a graph to control it from the shared toolbar, or choose Focus plot to expand it.
- **Precision plotting.** Place A and B by X coordinate or from existing pins, choose which cursor the arrow keys move, and set the step in samples. Add line and point guides from the expression box and plot peak-relative −3 dB levels.
- **Schematic properties.** Edit marker names and pointer orientation, annotation text and formatting, and component label appearance. Double-click a node in Readings to edit its display name.
- **Simulation output.** Clear the Results pane from its toolbar. Export an A4 report with the schematic, component table, run settings, and selected plots.

Independent Python/PyQt6 schematic editor and ngspice front end. The [architecture proposal](reference/ARCHITECTURE-PROPOSAL.md) records how its workflow relates to the investigation.

Workbench source and tests are licensed under [GPL-3.0-only](LICENSE). See the [workflow coverage and roadmap](PARITY.md) for the original evidence, current functionality, and comparison gaps.

## Run

Open **CircuitBench.exe** on Windows x64. **Help → About CircuitBench** shows the installed version. The executable contains Python, Qt, ngspice 47, and the optional starter libraries. It extracts its runtime to a temporary directory at launch. Save schematics and simulation results separately in a location where you have write access.

To work from source, install PyQt6 with `python -m pip install -r requirements.txt` and run `python app.py` from this folder. The source tree uses the same bundled ngspice. Set `NGSPICE` or use **Simulation → Choose ngspice executable** to override it.

Use **File → Examples → Load voltage divider example**, then choose **Netlist** to inspect the circuit or press **F5** to run the operating point. A 10 V source feeding equal resistors produces 5 V on `v(out)`.

For a frequency-response example, choose **File → Examples → Load RC filter AC example**, confirm **AC sweep** in the Analysis box, and press **F5**. To build your own AC circuit, press **P** and place **Vphase** or **Iphase**. Both start with `DC 0 AC 1 0`, which specifies zero DC bias and a small-signal excitation of unit amplitude at 0°. Use **Analysis setup** to set sweep limits and points per decade.

Search the part library for **Vsin**, **Vpulse**, **Vpwl**, **Vexp**, or their current-source counterparts. Double-click a placed source and open **Source parameters** to edit DC bias, AC magnitude and phase, or the selected transient waveform using named inputs. AC phase and SIN phase affect different analyses. [ngspice source syntax](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)

- Drag a component from the library onto the schematic, or choose it and click to place it. A two-terminal part dropped onto a clear wire segment is inserted in series. Edit the selection in Properties. **W** routes wires between two grid points, **J** adds a junction, **R** rotates an unwired part, and **Esc** returns to selection. Scroll to zoom and middle-drag to pan.
- In **Select**, drag from empty space to draw a rectangle. **Shift-drag** extends the selection from anywhere and **Shift-click** toggles individual items. Drag a selected item to move the group, use arrow keys to nudge it, or press **Delete** to remove it. Connected wires preview their new route as you drag, and grid guides show alignment with nearby parts. Moves that would short or disconnect devices are rejected.
- Search **OpAmp** or **OP07** to place the bundled five-pin operational amplifier. Placement embeds the SPICE model in the schematic. Wire **IN+**, **IN−**, **V+**, **V−**, and **OUT**.
- Press **P** to search for a part, **Enter** to select it for placement, or **F** to fit the schematic.
- A crossing joins only at an explicit junction or an electrical endpoint. A shared net label connects matching names. Ground maps to SPICE node 0.
- Choose an analysis in Properties and configure it with **Profile**. **Run** generates a frozen project snapshot, a plain schematic netlist, and a solver input deck. Each job keeps its waveform, logs, and status in a unique run directory.
- Use the **Simulation** menu to create or duplicate named profiles, including DC source sweeps, and reopen prior results and logs through **Simulation → Session History…**.
- Use **Markers → Voltage** on a wire or pin, **Differential voltage** on the positive and negative nodes in that order, or **Current into pin** on a device terminal. Marked signals appear automatically on the next run. Use the same menu to hide, remove, or clear markers. Voltage markers are anchored to sheet positions, so check them after rewiring.
- Use **View → Theme** to choose System, Light, or Dark. The desktop remembers your choice. Open **View → Measurement markers** to select markers from the list, or click them on the schematic in **Select** mode. Shift-click to select multiple markers, press **Delete** to remove them, and use **Undo** to restore them.
- Operating-point runs label the schematic with node voltages and current arrows. The **Readings** panel lists the same values and directions. Select a reading to highlight its net on the schematic. Current readings also mark the measured terminal. Use **View → Show schematic readings** to toggle the labels. Operating-point and DC sweep results keep the schematic in view. Use **Simulation → Show plot** to open the result.
- In **Readings → Voltage label appearance**, set the color, text size, and horizontal or vertical offset for all nodes or for an individual node. Offsets are measured in pixels. These settings are saved with the schematic.
- Each run creates a page in the separate **CircuitBench Simulation** window. Use **Add plot page**, **Remove plot page**, **Add trace**, and **Remove trace** to manage what is visible. Trace colors and AC magnitude, dB, or phase are per page. Click or drag on the plot to read copyable sample values. Right-click to clear the current sample, or turn off **Cursor** to keep it hidden on the plot and in exports. Saved pins remain visible. CSV export uses the selected page's result vectors.

### Build reusable subcircuits

1. Draw and save the amplifier, filter, or other circuit as a `.cwb`. Add net labels to identify the intended signals. A circuit that needs external power should expose those power nets too.
2. Choose **Draw → Build reusable subcircuit** and select the saved schematic. Name the block and map each external port to a schematic net. Names such as `In+` and `Out-` are accepted. Ports mapped to the same net are internally connected, so a filter can expose both `In-` and `Out-` on one return wire. Use **Source schematic** to see the selected net highlighted. Under **Block symbol**, drag a pin to a side or use **Move up** and **Move down** to adjust port order.
3. Save the reusable block as a `.cwb`. In the destination circuit, choose **Import → Import CircuitBench subcircuit**. Find the block in the component library and place and wire it like any other part.

The destination schematic embeds the reusable block and its dependencies. You can nest reusable blocks and include imported SPICE models. Map the source schematic's ground net to a port if the block needs an external return. An unmapped ground stays global SPICE ground. To change a block already in use, edit its source and import it with a new name.

### Build and export a plot

- Use **Add subplot** and choose **Stacked** or **Two columns** to arrange plots on the same tab. Click a graph to make it active and bring its controls into the shared toolbar. Choose **Focus plot** to fill the pane with the active graph. Toggle it off to resume comparing subplots. The **Plot 1**, **Plot 2**, etc. selector controls where expressions are inserted and which plot is exported or removed. Each subplot has its own traces, colors, display mode, and labels.
- Click or drag near a trace, then use **Pin on graph** to save the cursor's last sample. For manual placement, select a trace and use **Pin by X** to enter a coordinate and optional label.
- Use **Fit data** to clear manual limits and zoom. Scroll over the graph or use the right-side **+**, **−**, and slider to zoom from 25% to 800%. **Fit data** returns to 100%. **Axis limits** provides per-axis fit, manual ranges, engineering suffixes, tick count and precision, and linear or logarithmic X. Choose **Linear** for a range that starts at zero.
- To inspect a **V–I curve**, select the device voltage as **X signal** and the device or pin current as the trace. The plot, cursor, pins, and exports use those coordinates.
- For a bandwidth measurement, open **Cursor setup…**, select A, and enter the lower cutoff X coordinate or select its pin. Repeat for B at the upper cutoff. The readout gives ΔX in the plotted X-axis units. Use **Arrow keys move** and **Step (samples)** for keyboard navigation.
- Add a vertical guide with `F_l = vline(81.370)` or `F_l = [81.370, 0]`. Use `hline(y)` for a horizontal guide or `point(x, y)` for a point. Use `minus3db(v(out))` for a half-power level in linear magnitude and `minus3db_db(db(v(out)))` for a peak-relative level on a dB trace.
- Choose a marker shape before pinning a sample. In **Appearance**, edit the selected trace's line pattern, width, and color, change the title and axis names, or choose plot and grid colors.
- Use the lower expression box to create as many derived traces as needed, one at a time. For example, enter `gain = db(v(out) / v(in))`, `double = multiply(v(out), 2)`, or `log_frequency = log10(frequency)`. Functions include `log`, `ln`, `loge` (natural log), `log10`, `db` (20 log₁₀ of magnitude), `abs`, `mag`, `real`, `imag`, `phase` (degrees), `sqrt`, `exp`, `sin`, `cos`, `pow`, and `multiply`. Undefined samples are shown as gaps. Use `trace("signal name")` for a signal name containing spaces or punctuation.
- **Export plot** opens the save dialog directly for a single subplot. With multiple subplots, choose the entire page or the selected subplot. Choose PNG or PDF in the save dialog. PDF reports contain up to two rows of plots per physical page. Exports include the current trace colors, labels, pins, and cursor. Choose **Save layout for active profile** to reuse plot settings when rerunning the analysis.

### Parameterized designs and simulation studies

- Open **Edit > Design variables** to add `BASE` with value `1k` and `LOAD` with expression `2 * BASE` in the table. Enter `{LOAD}` as a passive value. Select a reusable block and use **Edit > Instance parameters** to override its exposed variables for that instance.
- In **Analysis setup**, select one or more analyses. A component sweep can vary a passive reference, a design variable such as `$LOAD`, or `@temperature`. For a **Value list**, enter comma-separated values such as `0.5u, 1u, 3u`. For a **Linear range** or **Logarithmic range**, enter start, end, and point count, such as `0.5u, 3u, 10`. Add a second target to run every combination, up to 64. Each run saves a `dataset.json` manifest with the analysis mode, axis, vectors, units, sample count and sweep values.
- **Analysis setup** offers noise density, pole-zero and DC sensitivity referenced to ground, Fourier of a selected transient node, and small-signal distortion. Fourier opens a spectrum graph and a separate harmonics table with THD. The distortion plot displays the final spectrum written by ngspice.
- The part library includes controlled and behavioral sources and XSPICE gates with analog inputs and outputs. For current-controlled sources, enter the sensing voltage-source reference and gain, such as `V1 2`. Behavioral values use `V=` or `I=` followed by an expression, such as `V=2*v(in)`. In **Simulation > Simulation options**, add an **Inductor coupling** row, select `L1` and `L2`, and enter a coefficient such as `0.99`. The same editor accepts temperature, initial conditions, node sets, and solver tolerances. Imported model libraries can follow relative includes within the selected library directory.
- **Simulation > Design studies** includes a live tuning slider with Apply and Cancel, seeded Monte Carlo with a yield window, and bounded grid optimization. Each study varies one parameter. Yield and optimization use the selected signal’s final sample. Completed studies appear in **Session History** and retain their settings, results and solver errors.

**Automatic waveform measurements** saves named metrics with the schematic. Select a metric and signal from the dropdown, then review or edit the prefilled X bounds, and run an analysis or nested sweep. The run log and each run's `dataset.json` show the calculated values or the reason a reading is unavailable. **DC Transfer Function** in Analysis Setup reports the small-signal gain, input impedance and output impedance for the selected source and node.

### Numerical waveform analysis

The plot function menu includes `derivative(v(out))` for slew rate, `cumintegral(i(V1))` for accumulated charge, `unwrap(phase(v(out)))` for continuous phase in degrees, and `groupdelay(v(out)/v(in))` for group delay in seconds on a frequency sweep. Differentiation and integration use the simulation's original X values, including uneven spacing. Unwrapping assumes adjacent phase samples differ by less than 180° before wrapping. Cumulative integration skips gaps and resumes from the last total. Use the plot's linear X scale to inspect DC-inclusive spectra or the logarithmic scale for wide frequency ranges.

**Measure waveform** also offers signed slope extrema, mean slope and absolute integral. When both −3 dB edges are visible, it can report geometric center frequency and loaded Q. **RMS** weights each sample equally, matching the `RMS()` expression. The optional RMS annotation marks one visible crossing. Confirmed measurements appear in Diagnostics and Results.

### Inspect the schematic and simulation output

Open **View → Inserted components** to select a part and highlight it on the schematic. In **Properties → Selection appearance…**, adjust a selected part’s label visibility, size, colors, or orientation. Select a marker to name it, rotate or mirror its pointer, and set its appearance. Select a text annotation to edit the content and apply bold or italic. Labels can be repositioned by dragging.

Double-click a node in **Readings** to edit its display name. Circuit connectivity and SPICE node identifiers use the underlying net name.

**Diagnostics** shows the run name, analysis settings, solver messages, failures, and selected readings. **Results** shows scalar values, Fourier harmonics, measurements, and a waveform channel summary. Both panes have a **Clear** button. Open a plot or export CSV to inspect the full waveform samples.

## Draw on a paired tablet

1. In the Windows editor, choose **Handwritten circuit → Share canvas**. Connect both devices to the same trusted network, then scan the QR code or open the link on the tablet. Bookmark it to reuse it while your PC keeps the same local address.
2. Draw on the tablet with Apple Pencil, S Pen, or a finger. In **Pencil only** mode, one finger pans the zoomed page and two fingers pinch to zoom. Strokes, annotations, and edits appear on both screens.
3. Use **Circuit and annotation tools** on the tablet for **Trace image**, **Detect on canvas**, or **Construct circuit**. Construction opens a review on Windows. Confirm **Insert schematic** there, then simulate in the main editor.

Use **Save** in the Windows handwriting window to keep an editable sketch, or save the inserted schematic as a CircuitBench project. **Stop sharing** disconnects the tablet. Closing the handwriting window also ends sharing.

## Tests

Run `python -m unittest -v`. Core tests need only Python. The electrical tests run with ngspice and cover the divider operating point, RC step response and AC cutoff, and diode current. The offscreen PyQt tests exercise editing, undo/redo, rendering, and the Run action through waveform loading and persistence.

The Windows verification environment uses PyQt6 6.12.1 and the ngspice 47 console executable.

## Current scope

The default palette includes passives, independent sources, ground, net labels, one generic diode and generic BJTs, MOSFETs, JFETs and voltage-controlled switches. Qucs-S diode files are loaded on demand.

Discrete transistors have conventional schematic symbols. BJTs use collector at the top, base at the left, and emitter at the bottom. FETs use drain at the top, gate at the left, source at the bottom, and a right-hand bulk pin on four-terminal MOSFETs. Select a device to see its exact wire targets. Older connected devices retain their original wire endpoints, indicated by dotted leads on the new symbols.

**Import → Import model libraries** accepts multiple files in one selection, including SPICE `.MODEL` cards, self-contained `.SUBCKT` definitions, and supported Qucs-S diode records. Compatible definitions are imported and skipped items are listed in Diagnostics. SPICE library definitions are embedded in the project. For Qucs-S, placing a device embeds its translated model.

The SPICE importer supports numeric diode, BJT, MOSFET, VDMOS, JFET and voltage-controlled switch models. Subcircuits retain the declared order of 1–16 ports and use labeled symbols. Supported bodies include passive parts, DC sources, linear controlled sources, supported local semiconductor models, and simple arithmetic over numeric parameters. Nested subcircuits and arbitrary behavioral or simulator directives are outside this subset. [Qucs-S SPICE subcircuits](https://qucs-s-help.readthedocs.io/en/latest/subckts-and-ext-models/spice-models/using-spice-subckt-models.html)

Use **Import → Import local ngspice starter pack** to add the included bipolar, JFET, power MOSFET and op-amp models. **Import → Import bundled Qucs-S diodes** loads the included diode catalog on demand. The Import menu also links to the upstream collections. [ngspice model collections](https://ngspice.sourceforge.io/modelparams.html) · [Qucs-S library repository](https://github.com/ra3xdh/qucs_s/tree/current/library)

The verification catalog comes from the [Qucs-S Diodes library at commit 941b4b2](https://github.com/ra3xdh/qucs_s/blob/941b4b2a2774d5db581dfb3538c0b4f83165dcfc/library/Diodes.lib). The Draw menu and Fit command use the installed PSpice Schematics' menu resources as workflow references. See REA evidence record `ev_0472f9aa2fee7f87835f8dda5ec7c1bf3ec678503698b50ab99600a7ef6716a5` in the [installation evidence](reference/rea-evidence.json).

## Build the Windows executable

Use a supported 64-bit Python installation. The current Windows build was verified with Python 3.12. Install `requirements-build.txt` before building. Run `.\build-windows.ps1` from this folder to build `CircuitBench.exe`. The executable embeds the `runtime` directory and uses the native windowed bootloader. The [runtime notices](runtime/licenses/NOTICES.md) identify the embedded components. [PyInstaller usage](https://www.pyinstaller.org/en/stable/usage.html)

## Desktop simulation studies

Open **Simulation → Simulation studies** or use **Simulation studies** in the plot window.

- Click a trace and press **Set A** to anchor it. Press **Set B**, then click or drag on the trace to lock B. The readout gives the differences and, on a time axis, the reciprocal time difference. **Cursor** hides both lines for printing. **Save layout for active profile** stores the current page in the schematic. Save the project to keep it across sessions.
- **Measure waveform** uses a selected interval and can pin the contributing samples. **Frequency spectrum** resamples transient data onto a uniform grid and uses a Hann window. Its distortion estimate assumes a bin-centered fundamental that is the strongest tone. The window should contain several whole periods of the settled signal.
- **Analysis → Analysis setup** enables several analyses for one Run. Click a profile to edit its settings, or enable **Parametric Sweep**, select a base analysis and enter component values. Each job saves its snapshot, netlist, waveform and logs under **Simulation Runs** beside the schematic (in the user home folder for unsaved projects).
- Use **View → Canvas dots**, **Draw → Text annotation** and **File → Export → Schematic diagram** to prepare PNG or PDF diagrams.
- **Compare saved runs** overlays a common signal and lists value or profile changes. **Show operating-point power** annotates the schematic with signed watts. **Transient component power** plots instantaneous absorbed power and measures its average and peak over the chosen interval.
- **Export simulation report** opens a section picker. Choose the schematic and settings, operating-point readings when available, visible plot pages, and optional pinned data. The A4 PDF uses the selected run’s snapshot and the current plot presentation.
- In **Draw**, use **Schematic diagnostics** to locate connection problems. Use **Add part revision to library** to archive a reusable block in a folder, then **Browse reusable part library** to search and preview revisions before importing. Double-click an embedded schematic block to inspect its internal circuit and follow nested instances. The designer summarizes external pins, electrical nets and shared connections.

## Earlier desktop updates

The notes below document earlier releases. Use the workflows above for the current controls.

### Desktop v0.3 beta plot controls

Use **File → Examples** for the built-in circuits, **File → Export** for schematic diagrams, active plots, plot pages and CSV data, and **Import** for models, reusable parts and saved waveforms.

Click a waveform and use the left and right arrows to step through samples. **Set A** anchors the current sample. **Set B** activates the second cursor. Press the same button again to remove its marker. **Intersections** locates isolated crossings of two visible traces by interpolation between plotted samples. **Pinned points** lets you select a pin, replace its complete label or delete it.

The expression bar accepts typed formulas, offers the supported math functions, and can insert a selected or typed variable name. Press Enter to add the expression to the current subplot. After closing the last plot page, **Add plot page** can reopen its waveform.

### Desktop v0.4 beta

Analysis Setup controls the selections shown in the toolbar. Transient profiles accept a start time. A parametric batch produces one summary of the final sample versus component value. Use **Sweep runs** to open an individual waveform.

Double-click a pin to edit its label, color and coordinate precision. Intersection labels start at X1 with three decimals. **Simulation report** lets you choose schematic settings, data points, available operating-point readings and open plot pages for A4 PDF export.

Open **Simulation → Session History** for a maximized tree or **View → Session History** for the docked tree. **Simulation → New session** starts a new group for the current schematic. Session history uses the saved schematic path. Earlier flat run folders remain available through **Import → Open saved waveform**.

Select or drag annotation text on the canvas and press Delete to remove it. **Label appearance** in Edit and Properties works with annotations and component symbols. **Show schematic readings** toggles the net labels and operating-point overlay. Use the power marker on a two-terminal component. Positive watts indicate absorption and negative watts indicate delivery. AC uses average real power for peak-amplitude phasors.

### Desktop v0.4.2 beta

Power markers use lowercase **p**. Marker units are W for power, V for voltage and A for current. The schematic shows SI-scaled values after a matching operating-point run, and plot readouts show scaled values when inspecting samples.

In either session tree, Ctrl-click or Shift-click to select multiple runs or sessions. Press **Delete** or choose **Delete selected** and confirm. Deleting a session removes its saved runs. **Sweep runs** shows a table with component value, base analysis and session. **Saved waveforms** lists available runs for the current schematic. History and plot tabs use descriptive display labels while retaining the existing run directories.

### Desktop v0.4.3 beta

Drag a component or marker label in Select mode to reposition it. Labels start to the left. Select a part, marker or annotation and use **Label appearance** in Properties or Edit for text size and color. Parts have separate reference and value toggles. Markers can hide their ID or measurement and use filled or hollow points.

A denser plot grid adds axis ticks. The cursor guide dropdown offers vertical, horizontal or both directions, and the readout shows A, B and their differences. **Appearance → Chart text** controls the plot font. **Pinned points** controls per-point label size, text color and fill.

### Desktop v0.4.5 beta

**Intersections** asks for a maximum count and inserts up to that many new crossings inside the displayed axes. **Measure waveform** uses the active subplot, its axis assignments and its displayed trace values. Measurement pins use visible samples and honor a maximum count. Use Ctrl-click or Shift-click in **Pinned points** to select several pins, then press Delete, or use **Delete all**.

The grid shows separate sliders beside the X and Y axes. Axis Limits can also set the grid-on tick count for each axis and the common grid-off tick count. Each supports 2–25 ticks. Parametric plots include all available marker traces for each sweep value, and operating-point plots keep marker readings visible.

Press **F6** to switch between schematic and simulation, or **Shift+F6** to return from simulation. Use **Ctrl+M** for voltage, **Ctrl+Shift+M** for differential voltage, **Ctrl+Alt+I** for current and **Ctrl+Alt+P** for power.

## Desktop theme refresh

The light and dark themes use slate panels and quiet grid lines. The blue Run control stays prominent, and drawing tools use circuit-specific line icons alongside their names. Simulation defaults to teal and copper traces, while explicit chart and schematic colors retain precedence. Use **View → Theme** to choose System, Light or Dark.

### Customize the desktop theme

Edit **CircuitBench.qss** to change the shared Qt widget rules and the light and dark palettes. The palette also supplies the default schematic, plot, and toolbar icon colors. From a Windows release, place a copy of the file next to `CircuitBench.exe` and restart the app or reselect **View → Theme**. The executable includes defaults, so the stylesheet is optional for normal use. Menus and dropdowns use the theme’s rounded selection highlights.

### Control which parameters appear on the schematic

In **Source parameters**, the checkbox next to each input controls its canvas label. Changing one switches the source from its compact value string to individual labels. DC bias, AC magnitude, AC phase, waveform type and each waveform input can be shown independently.

For any part, open **Properties → Selection appearance…** and enable **Show individual parameters** to choose fields. Available fields include passive values and stored model or subcircuit parameters. Turn off **Show parameters** to hide the whole group or turn off **Show individual parameters** to restore the compact label. Drag individual labels in Select mode. Visibility and placement are saved per component.

### Accent color

Choose **View → Theme → Accent color** to tint the application, schematic and default traces from one saved color. Light and dark modes derive their own shades. **Reset accent color** restores the stylesheet palette. Per-plot and per-component color overrides continue to take precedence. Individual parameter labels use abbreviated names on the canvas, while editing dialogs retain the full parameter names.

## Handwritten circuits in v0.6

Open **Import → Handwritten circuit** or press **Ctrl+Shift+H**. Draw on the canvas, import an image, or open a Studio drawing JSON. Choose **Construct circuit** to trace and recognize the circuit. The left pane shows the source and review points. The right pane uses CircuitBench’s schematic editing tools so you can correct routes, values and models before continuing. Analysis and simulation are available in the main editor.

Choose **OK** to replace the main editor's schematic with the reviewed result. CircuitBench offers to save existing unsaved work before replacing it. Use **Save** and **Run** from the main editor as usual.

For automatic symbol detection, place your exported ONNX file at `models/best.onnx` beside the application. For local TrOCR handwriting recognition, place its files in `models/handwriting`. These weights are supplied separately. You can also open a Studio drawing with its companion annotation JSON or label the drawing manually with the Box tool.

### Reading a digital state diagram

The observed state viewer starts with captured outputs of native flip-flops, latches and counters. Changes to data inputs or the clock alone no longer create states. Unknown intervals break the transition chain. The graph counts distinct directed edges, while the transition table records occurrences. This is an observation of the run, not a proof that every reachable state was visited.

Use **Signals → All signals** for the complete signal combinations, or **Storage outputs** to restore the automatic projection. If no native storage output is available (for example an opaque HDL module), choose the relevant register signals manually. The simulation report uses the selection for that run.
