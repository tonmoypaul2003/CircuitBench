"""Run from the repository root after installing CB-Engine and Icarus Verilog."""
from pathlib import Path
from circuitbench import digital, hdl

here = Path(__file__).resolve().parent
source = here / "alarm_clock.v"
test = hdl.run([source], "alarm_clock_tb", testbench=here / "alarm_clock_tb.v")
assert test.returncode == 0, test.compile_log + test.run_log
assert "PASS: alarm and midnight rollover" in test.run_log

design = digital.Design("Alarm clock")
for name in ("clk", "reset", "enable"):
    design.input(name, value=int(name == "enable"))
design.input("alarm_hour", 5)
design.input("alarm_minute", 6, 1)
hdl.place_module(design, [source], "alarm_clock", "U1",
                 {port.name: port.name for port in hdl.ports(source, "alarm_clock")})
# A native gate connected to an HDL output on the same simulation graph.
design.gate("NOT", ("alarm",), "alarm_inactive")
design.schedule("reset", "1ns", 1)
design.schedule("reset", "2ns", 0)
for at, value in digital.clock("10ns", "650ns", start="5ns"):
    design.schedule("clk", at, value)
result = hdl.run_design(design, duration="650ns")
assert result.returncode == 0, result.compile_log + result.run_log
assert (595000, "1") in result.vcd["alarm"]
assert (595000, "0") in result.vcd["alarm_inactive"]
print("PASS: gate and HDL block see the same alarm transition")
