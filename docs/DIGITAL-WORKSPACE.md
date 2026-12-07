# CircuitBench Digital

The main CircuitBench schematic supports digital parts and Verilog subcircuits. The Windows app bundles Python. Native digital simulation runs without an external simulator. Verilog runs use Icarus Verilog and its vvp runtime.

## Use the main schematic

1. Open **Digital → Browse digital components**. The Component library has separate categories for gates, sequential logic, I/O, arithmetic and buses, functional logic ICs, and imported Verilog.
2. Choose a part and click the main canvas to place it. Use the normal Wire tool, junctions, and net labels. Save the sheet as a regular .cwb project. Part settings are available from the right-click menu. Double-click a one-bit input to toggle it and refresh wire states.
3. Choose **Digital → Digital run duration** to set the stop time. **Run** automatically selects the digital simulator when the schematic contains native digital parts. It opens a digital waveform view. Wire colors show the last state. Gray is LOW, green is HIGH, red is unknown, and violet is high impedance.
4. Choose **Import → Import Verilog subcircuit**, select the .v or .sv files, and pick the top module. Drag port positions in the preview and place the chip on the main canvas. Its definition is reusable under **Digital · Verilog** in the project library. New imports embed the selected Verilog text in the project. Existing linked ICs still use their source paths. Double-click a placed IC to edit its stored source.
5. Wire clocks, toggles, data buses, gates and probes to the chip. Use ANSI-style declarations and literal bus widths for symbol import. A width mismatch identifies the affected net. Native digital and Verilog parts can interact on the same digital sheet. For analog simulation with ideal logic, use the existing XSPICE parts.

The categorized library follows the [Qucs-S digital simulation workflow](https://qucs-s-help.readthedocs.io/en/latest/overview/simulation-types/digital.html). Native digital placement uses CircuitBench's schematic tools. The earlier .cbd tool is available under **Digital → Standalone digital workspace** for existing designs and separate HDL testbench runs.

## Digital readings and simulation plots

Digital waveforms open in the existing **CircuitBench Simulation** window. The state view labels each interval with 0, 1, X, Z or its bus value. Filter the signal list, then choose **Open plot tools** for the standard subplot, cursor, axis, expression and export controls. In the numerical plot, X and Z are gaps. Use the state view for exact wide-bus values. In the state view, use the shared **Time** ruler for physical time and **Events** for transition indices. Click a bus label to expand or collapse its bits. The base selector changes bus labels and the value column. Click the graph to inspect all visible values at one time, or right-click to clear the cursor. Fit resets the time range. Zoom and the pan slider let you inspect denser intervals.

Open **Digital properties** in the Inspector to change symbol size or the input base. Symbol size changes leave the electrical pins on their existing grid points. **Show schematic readings** controls value labels. A **Seven-segment display** observes a four-bit bus and shows hexadecimal 0–F.

An unused reset terminal on a clocked block defaults LOW. A reset with a wire attached requires a driver. In the [D-flip-flop example](../examples/digital/dff-clocked.cwb), Q samples D at 5, 15 and 25 ns.

The Windows package can include Icarus. It uses the embedded runtime automatically when available. The Python APIs launch Icarus for compilation and execution and still accept explicit tool paths. The import picker reads ANSI and non-ANSI ports and simple integer default expressions in bus widths. Advanced preprocessed or elaborated interfaces still require a wrapper.

## Analysis Setup and editable hierarchy

Use **Analysis Setup → Simulation domain** to select automatic detection, Digital Logic, or Analog / XSPICE. Digital Logic offers Timing, Truth table, Interactive, and Testbench modes. Set the digital duration in the same dialog. Native interactive controls keep sequential state across input changes. Run / Resume advances time, Pause freezes it, Step event advances one pending timestamp, and Stop closes the session. Double-click a logic input on the canvas to change it.

Choose **Draw → Place empty SubCircuit** or select **Empty SubCircuit** in the Component library. Place it and double-click it to open a child schematic with the standard canvas tools. Use **Edit ports** to map named external pins to internal nets. Choose the domain, direction, side, and width. Save to update the shared definition. A connected port can be renamed while staying at its current position. Moving, deleting, or changing the width of a connected port requires disconnecting it first.

Use **Import → Import CWB as editable SubCircuit** to embed an existing analog or digital project. If it has no port definition, map its external nets during import. The child editor can also export a reusable CWB. Digital hierarchy is evaluated recursively, and internal nets keep instance-qualified names.

**Interactive** also supports SubCircuit-ICs with Icarus installed. CircuitBench compiles the connected digital schematic once. Double-click a logic input to drive the running IC. Successive clock transitions preserve the compiled IC's state. Pause stops automatic time advancement, and Stop closes the simulator process. For HDL, Step advances to the next scheduled stimulus timestamp. Click **Live waveforms** to inspect both schematic nets and digital signals inside the placed IC. The view updates as the simulation advances. Filter by instance or signal and hover an edge to read its time. Icarus records transitions between canvas commands, even when a signal returns to its original level before the next command. **Timing** still provides the batch VCD workflow. Mixed native digital and analog components still require a compatible mixed-signal backend.

Open the [live counter demo](../examples/digital/live_counter.cwb) and press **Run**. Once Icarus is ready, toggle RESET low, turn EN on, and toggle CLK high, low, then high. The four-bit counter advances to 2 and the Q1 wire turns green. Stop closes the running process.

## Test a main-canvas schematic

1. Give the input and output nets names. A stimulus can drive a net attached to a controllable digital source. Assertions can observe any compiled digital net, including instance-qualified schematic nets.
2. In **Analysis Setup**, choose **Digital Logic → Testbench**, set the duration, and click **Edit timed testbench**. Enter time, signal, value and base in the **Timed stimuli** and **Expected outputs** tabs. For example, use 5ns, a, A, Hexadecimal as an input row.
3. Save Analysis Setup and the schematic. The bench is stored in the same CWB. Press **Run**. Each assertion reports its time, signal, expected value, observed value and PASS or FAIL.
4. Click **Open waveforms** in the result dialog to inspect the exact run used for the checks.

Try [the passing inverter bench](../examples/digital/testbench-pass.cwb) and [the failing inverter bench](../examples/digital/testbench-fail.cwb). Both run the same four-bit inverter. The failing example expects 4 at 7 ns, where the actual value is 5.

CB-Digital handles native logic. A schematic with a Verilog IC uses Icarus timing and checks its recorded schematic nets. Checks compare exact four-state values after the events at the named timestamp. The standalone Verilog tab still runs authored Verilog testbench files and their own assertions. Mixed analog/digital testbenches, tolerance windows, and custom HDL assertions in the canvas table are pending.

## Build and run a circuit

1. Add inputs and choose their widths. Select binary, octal, decimal or hexadecimal in the inspector before entering a value. The underlying signal is an unsigned, MSB-first four-state vector.
2. Add gates and choose their input signals and output name. Reuse an output net when modeling a driven bus. A conflicting drive resolves to X and a released drive to Z. Click Boolean to build a circuit from an expression such as A ^ B.
3. Move blocks on the canvas. Select a one-bit input to toggle it. Use **Set selected input** for buses. Use **Schedule transition** or **Add clock** to drive a signal over time. Enable, rising-edge clock and active-high reset are distinct counter inputs.
4. Click **Run** to process the whole finite stimulus schedule, or **Step** to advance one event timestamp. Reset clears the current run. Clear schedule removes planned stimulus. Click **Waveforms** for steps and bus values, or **Export VCD** for use in another viewer.
5. Save to a .cbd project. It stores topology, positions, pinouts, source references and stimulus. Keep HDL source files at their referenced locations.

Stimulus CSV accepts time, signal, value and optional radix. For example, the row below drives an eight-bit DATA input to hexadecimal FF at 25 ns.

| time | signal | value | radix |
| --- | --- | --- | --- |
| 25ns | DATA | FF | 16 |

**Truth table** enumerates the combinations for small combinational circuits. **Check outputs** reads a CSV with time, signal and expected columns from an independent set of assertions. Expected values use binary strings and can include X and Z.

## Build reusable chips

- For a digital chip, open **Pinout**, add named ports mapped to signals, enter optional pin numbers, and drag pins to their desired edges. Save the .cbd and select **Place chip** in a different digital project. Placement copies the instance logic with independent internal state. **Place IC** adds functional pin mappings for 7400, 7402, 7404, 7408, 7432 and 7486. Those models assume valid power and use ideal digital levels.
- For an analog chip, open **Digital → Build analog subcircuit**. Select a saved schematic, map external pins to its component-connected nets, and assign passive, input, output, bidirectional or power roles. The roles are descriptive. Arrange pins on the four edges and save as a reusable .cwb. Use the existing subcircuit importer to place it on the analog schematic.

## Run Verilog

Install Icarus Verilog and add the bin directory to PATH. Alternatively, set IVERILOG to the compiler path and VVP to the runtime path before launching CircuitBench. When the executables share a directory, specifying IVERILOG is enough. Some Windows Icarus packages require an installation path without spaces. For an MSYS2 installation, install the complete UCRT64 package with its dependencies.

- In **Verilog**, choose a source file and enter its module name. Generate a chip pinout and drag the pins. Use **Place on schematic** to assign every port to a digital net, attaching output nets to native gates when desired. Scheduled digital inputs become Verilog stimuli. Run the schematic for a chosen duration. View logs and captured signals in the workspace.
- To try a module by itself, leave Testbench blank and enter stimulus rows such as **clk,5ns,1,2**. Select duration and compile.
- For a handwritten testbench, select the design source and testbench file and enter the testbench module as Top module. Use $fatal to report a failure to CircuitBench. Write a dump to waves.vcd in the run directory to view it in the app.
- Python accepts a sequence of source files in hdl.run or hdl.place_module. Direct compilation uses Icarus's supported Verilog/SystemVerilog features. Automatic symbol generation reads ANSI-style directions and literal integer bus ranges. For parametrically sized ports, compile with a testbench or expose fixed-width ports through a wrapper.

## Python and Command

Use the CB-Engine API from standalone Python or paste calls in CircuitBench's Command console. In Ctrl+K, prefix a Python expression with >.

```
from circuitbench import digital
design = digital.Design("Half adder")
design.input("A")
design.input("B")
digital.boolean(design, "A ^ B", "SUM")
digital.boolean(design, "A & B", "CARRY")
design.schedule("A", "10ns", 1)
simulation = digital.Simulator(design)
assert simulation.testbench([("10ns", {"SUM": 1, "CARRY": 0})]) == []
simulation.export_vcd("half-adder.vcd")
```

See [the alarm clock Python example](../examples/digital/alarm_clock.py) for both testbench execution and a connected gate and HDL schematic. It checks the alarm at 00:01 and midnight rollover. Run it with **python examples/digital/alarm_clock.py** after installing the engine and Icarus.

## Scope of this beta

Native primitives include Boolean gates, multiplexers, tri-state buffers, arithmetic, comparisons, shifts, concatenation, slices, flip-flops, latches and counters. HDL blocks run in a batch using Icarus. The waveform viewer shows captured steps and bus values, and the native event simulator supports per-gate propagation delay. The broader library, analog/digital co-simulation, standalone graphical FSM and synthesis tools, and static timing analysis are planned work. Analog and digital designs have separate project types in this beta.

## References

- [Simulink subsystem ports](https://www.mathworks.com/help/simulink/ug/connect-subsystems.html)
- [Icarus Verilog installation guide](https://steveicarus.github.io/iverilog/usage/installation.html)
- [MSYS2 UCRT64 Icarus package](https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-iverilog)

### Resize a SubCircuit

Select a rectangular SubCircuit block, then drag a side or corner handle.
Hold Shift on a corner to keep the proportions to the nearest grid step, or
hold Ctrl to resize around the center. Press Esc to cancel a drag. CircuitBench
reroutes attached wires when possible and rejects a resize that would change
the circuit's connectivity. Undo and redo include both the new dimensions and
the wire changes. Each block saves its own dimensions with the project.

### Name nets on the canvas

Right-click a wire, junction, or pin and choose **Rename net** to set its electrical
name. Existing labels on that net update together. If you pick a name already in
use on another net, CircuitBench keeps the two nets separate and asks for a
different name. Unlabeled digital nets use pin names, with numbered variants
such as `d1`, `d2`, `clk1`, and `clk2` when the same pin role occurs on
multiple nets. Add an explicit name for signals you want to reference across
schematic changes.

### Run an imported Verilog testbench

Go to **Analysis Setup → Digital Logic → Testbench → Edit testbench →
Verilog testbench**. Import a self-contained `.v` or `.sv` file or paste its
source. Enter the testbench module name and instantiate the generated
`cb_schematic` DUT with the ports listed in the editor. The bench controls its
inputs in place of canvas input sources. Use `$fatal` for a failed check and
`$finish` to end the run within the configured duration.

For a schematic with a four-bit input net `a` and its inverted four-bit output
`y` delayed by 2 ns, use this bench:

~~~verilog
`timescale 1ns/1ps
module inverter_bench;
    reg [3:0] data;
    wire [3:0] inverted;
    cb_schematic dut(.a(data), .y(inverted));
    initial begin
        data = 4'hA;
        #3;
        if (inverted !== 4'h5) $fatal(1, "Unexpected inverter output");
        $finish;
    end
endmodule
~~~

CircuitBench saves the bench source with the project and runs it through
Icarus Verilog. Results show its exit status and simulator output. Open
**Waveforms** to inspect the captured schematic nets. Timed vector tables
remain available in the other two tabs.
