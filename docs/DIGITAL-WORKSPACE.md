# CircuitBench Digital

CircuitBench v0.8 beta adds a digital workspace under **Digital → Digital workspace**. The Windows app bundles Python. The native digital engine runs with no external simulator. Verilog runs use Icarus Verilog and its vvp runtime.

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
