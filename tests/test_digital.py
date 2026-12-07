import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from circuitbench import digital, hdl


class DigitalTests(unittest.TestCase):
    def test_vectors_and_truth_table(self):
        self.assertEqual(digital.bits("FF", 8, 16), "11111111")
        self.assertEqual(digital.format_bits("00001000", 8), "10")
        with self.assertRaises(ValueError):
            digital.bits("100", 2)
        design = digital.Design()
        design.input("a")
        design.input("b")
        design.gate("XOR", ["a","b"], "sum")
        design.gate("AND", ["a","b"], "carry")
        self.assertEqual([out for _,out in design.truth_table(["sum","carry"])], [
            {"sum":"0","carry":"0"}, {"sum":"1","carry":"0"},
            {"sum":"1","carry":"0"}, {"sum":"0","carry":"1"}])

    def test_bus_resolution(self):
        design = digital.Design()
        design.input("a", 4, "A", 16)
        design.input("b", 4, "5", 16)
        design.input("en_a", value=1)
        design.input("en_b")
        design.gate("TRI", ["a","en_a"], "bus")
        design.gate("TRI", ["b","en_b"], "bus")
        sim = digital.Simulator(design)
        self.assertEqual(sim.values["bus"],"1010")
        sim.set("en_b",1,at="1ns")
        sim.set("en_a",0,at="2ns")
        sim.set("en_b",0,at="3ns")
        self.assertEqual(sim.testbench([("1ns",{"bus":"xxxx"}),("2ns",{"bus":"0101"}),
                                       ("3ns",{"bus":"zzzz"})]), [])

    def test_chip_counter_clock_and_vcd(self):
        chip = digital.Design()
        for name in ("clk","enable","reset"):
            chip.input(name)
            chip.port(name,name,"input")
        chip.gate("COUNTER", ["enable","clk","reset"], "out",4)
        chip.port("Q","out","output",side="bottom",position=.25)
        with TemporaryDirectory() as directory:
            file = Path(directory)/"counter.cbd"
            chip.save(file)
            chip = digital.Design.load(file)
            self.assertEqual(chip.pins[-1].position,.25)
            design = digital.Design()
            for name in chip.inputs:
                design.input(name)
            design.place_chip(chip,"U1",dict(clk="clk",reset="reset",enable="enable",Q="count"))
            sim = digital.Simulator(design)
            sim.set("reset",1,at=1)
            sim.set("reset",0,at=5)
            sim.set("enable",1,at=5)
            sim.drive_clock("clk",10,40,start=10)
            self.assertEqual(sim.testbench([(20,{"count":2}),(40,{"count":4})]),[])
            vcd = Path(directory)/"waves.vcd"
            sim.export_vcd(vcd)
            self.assertEqual(hdl.read_vcd(vcd)["circuit.count"][-1],(40,"0100"))

    def test_delayed_circuit_and_feedback_limit(self):
        model = digital.Design()
        model.input("a")
        model.gate("NOT",["a"],"q",delay="2ns")
        sim = digital.Simulator(model)
        sim.set("a",1,at="4ns")
        self.assertEqual(sim.testbench([("2ns",{"q":1}),("5ns",{"q":1}),("6ns",{"q":0})]), [])

    def test_verilog_ports_and_real_execution(self):
        with TemporaryDirectory() as directory:
            directory = Path(directory)
            source = directory/"alarm.v"
            source.write_text("""
module alarm(input wire clk, reset, input [3:0] target,
             output reg [3:0] ticks, output wire buzzer);
always @(posedge clk or posedge reset)
    if (reset) ticks <= 0; else ticks <= ticks+1;
assign buzzer = (ticks == target);
endmodule
""")
            self.assertEqual([(pin.name,pin.width) for pin in hdl.ports(source,"alarm")],
                             [("clk",1),("reset",1),("target",4),("ticks",4),("buzzer",1)])
            if not shutil.which("iverilog"):
                import os
                if not os.environ.get("IVERILOG"):
                    self.skipTest("Icarus Verilog is unavailable")
            waves = hdl.run([source],"alarm",stimulus={
                "clk":list(digital.clock(10,40,start=10)),
                "reset":[(1,1),(5,0)],"target":[(0,2)]},duration=40)
            self.assertEqual(waves.returncode,0,waves.compile_log+waves.run_log)
            self.assertIn((20,"1"),waves.vcd["cb_stimulus.dut.buzzer"])
            design = digital.Design()
            design.input("clock")
            design.input("reset")
            design.input("target",4,2)
            for at,value in digital.clock(10,40,start=10):
                design.schedule("clock",at,value)
            design.schedule("reset",1,1)
            design.schedule("reset",5,0)
            hdl.place_module(design,[source],"alarm","U1",{"clk":"clock","reset":"reset",
                             "target":"target","ticks":"count","buzzer":"buzz"})
            design.gate("NOT",["buzz"],"quiet")
            connected = hdl.run_design(digital.Design.loads(design.dumps()),duration=40)
            self.assertEqual(connected.returncode,0,connected.compile_log+connected.run_log)
            self.assertIn((20,"0"),connected.vcd["quiet"])
            testbench = directory/"alarm_tb.v"
            testbench.write_text("""
module alarm_tb;
reg clk = 0, reset = 0;
wire [3:0] ticks;
wire buzzer;
alarm dut(clk, reset, 4'b0001, ticks, buzzer);
initial begin
  #1 reset=1;
  #1 reset=0;
  #1 clk=1;
  #1 if (buzzer !== 1'b1) $fatal(1, "alarm didn't trigger");
  $finish;
end
endmodule
""")
            result = hdl.run([source],"alarm_tb",testbench=testbench)
            self.assertEqual(result.returncode,0,result.compile_log+result.run_log)
