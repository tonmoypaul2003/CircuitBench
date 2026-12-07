import os
import shutil
import unittest

from circuitbench import DigitalSession
from circuitbench.hdl_live import LiveVerilog
from circuitbench.model import Project
from tests.test_digital_schematic import block, connect


COUNTER = """module counter(input clk, reset, en, output reg [3:0] count);
always @(posedge clk or posedge reset)
  if (reset) count <= 0;
  else if (en) count <= count + 1;
endmodule
"""


def canvas_counter(*, scheduled=False):
    project = Project()
    pins = [dict(name=name,width=width,side="Left" if index<3 else "Right")
            for index,(name,width) in enumerate((("clk",1),("reset",1),("en",1),("count",4)))]
    chip = block(project,"HDL",20,0,top="counter",pins=pins,embedded={"counter.v":COUNTER})
    refs = {}
    for index,name in enumerate(("clk","reset","en")):
        source = block(project,"CLOCK" if scheduled and name=="clk" else "INPUT",
                       0,index*8,initial="1" if name=="reset" else "0")
        connect(project,source.pins()[0],name)
        refs[name] = source.ref
    for pin,row in zip(chip.pins(),pins):
        connect(project,pin,row["name"])
    return project, refs


def have_icarus():
    return bool(os.environ.get("IVERILOG") or shutil.which("iverilog"))


@unittest.skipUnless(have_icarus(),"Icarus Verilog missing")
class LiveHDLTests(unittest.TestCase):
    def test_persistent_clock_enable_reset_and_shutdown(self):
        project,ref = canvas_counter()
        with DigitalSession(Project.load(project.dump()),duration="20ns") as live:
            process = live.simulator
            pid = process.process_id
            self.assertIsInstance(process,LiveVerilog)
            self.assertTrue(live.capabilities.live_input)
            self.assertIn("stimulus",live.capabilities.event_step)
            self.assertEqual(live.values["count"],"0000")
            live.set_inputs({ref["reset"]:0,ref["en"]:1})
            live.set_input(ref["clk"],1)
            self.assertEqual((live.time,live.values["count"]),(2,"0001"))
            live.set_input(ref["clk"],0)
            live.set_input(ref["clk"],1)
            self.assertEqual(live.values["count"],"0010")
            live.set_inputs({ref["clk"]:0,ref["en"]:0})
            live.set_input(ref["clk"],1)
            self.assertEqual(live.values["count"],"0010")
            live.set_input(ref["reset"],1)
            self.assertEqual(live.values["count"],"0000")
            self.assertEqual(process.process_id,pid)
            self.assertTrue(process.running)
            with self.assertRaisesRegex(ValueError,"strictly increasing"):
                process.transact(live.time)
            self.assertTrue(process.running)
        self.assertFalse(process.running)
        self.assertFalse(os.path.exists(process._workspace.name))

    def test_unexpected_hdl_exit_releases_process_and_workspace(self):
        project,_ = canvas_counter()
        chip = project.parts[0]
        chip.digital["embedded"]["counter.v"] = COUNTER.replace(
            "endmodule","initial #3 $finish; endmodule")
        with DigitalSession(project) as live:
            proc = live.simulator
            directory = proc._workspace.name
            with self.assertRaisesRegex(ValueError,"ended before reporting"):
                live.advance("5ns")
            self.assertFalse(proc.running)
            self.assertFalse(os.path.exists(directory))

    def test_scheduled_clock_matches_batch_observations(self):
        from circuitbench.digital_schematic import run_schematic

        project,ref = canvas_counter(scheduled=True)
        for pin in project.parts:
            if pin.ref==ref["reset"]:
                pin.value = "STIMULUS"
                pin.digital.update(transitions=[["1ns","0"]])
            if pin.ref==ref["en"]:
                pin.digital["initial"]="1"
        traces,_ = run_schematic(project,duration="20ns")
        with DigitalSession(project,duration="20ns") as live:
            for at in (1000,5000,10000,15000,20000):
                live.step_event()
                self.assertEqual(live.time,at)
                latest = [value for tick,value in traces["count"] if tick<=at][-1]
                self.assertEqual(live.values["count"],latest)
