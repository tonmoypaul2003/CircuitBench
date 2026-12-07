import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from circuitbench import digital, hdl
from circuitbench.digital_schematic import NAMES, compile_design, pinout, run_schematic
from circuitbench.model import Part, Project


def block(project, kind, x, y, **options):
    project.add("DL",(x,y))
    part = project.parts[-1]
    part.value = kind
    part.digital = options
    part.port_names,part.port_sides = pinout(kind,options)
    return part


def connect(project, point, label):
    project.parts.append(Part("N"+str(len(project.parts)), "N", *point, label))


class DigitalSchematicTests(unittest.TestCase):
    def test_catalogue_compiles_after_save_and_reload(self):
        for index,kind in enumerate(NAMES):
            with self.subTest(kind=kind):
                project = Project()
                part = block(project,kind,0,0)
                design, mapping = compile_design(Project.load(project.dump()))
                self.assertIn(part.ref,mapping)
                if kind in digital.GATES:
                    self.assertEqual(design.gates[0].kind,kind)

    def test_wired_and_named_nets(self):
        project = Project()
        a = block(project,"INPUT",0,-4,initial="1")
        b = block(project,"INPUT",0,4,initial="1")
        gate = block(project,"NAND",12,0)
        for source,target in zip((a,b),gate.pins()):
            first = source.pins()[0]
            corner = (target[0],first[1])
            project.wires.extend([(first,corner),(corner,target)])
        connect(project,gate.pins()[-1],"q")
        traces,_ = run_schematic(Project.load(project.dump()))
        self.assertEqual(traces["q"][-1][1],"0")
        b.digital["initial"] = "0"
        traces,_ = run_schematic(project)
        self.assertEqual(traces["q"][-1][1],"1")

    def test_hdl_block_on_main_schematic(self):
        if not (os.environ.get("IVERILOG") or shutil.which("iverilog")):
            self.skipTest("Icarus Verilog missing")
        with TemporaryDirectory() as temp:
            source = Path(temp)/"alarm.v"
            source.write_text("module alarm(input clk, output ring); assign ring=clk; endmodule")
            project = Project()
            clock = block(project,"CLOCK",0,0,period="10ns")
            chip = block(project,"HDL",14,0,top="alarm",embedded={source.name:source.read_text()},
                         pins=[dict(name="clk",width=1,side="Left"),
                               dict(name="ring",width=1,side="Right")])
            source.unlink()
            connect(project,clock.pins()[0],"clock")
            connect(project,chip.pins()[0],"clock")
            connect(project,chip.pins()[1],"alarm")
            traces,_ = run_schematic(Project.load(project.dump()),duration="25ns")
            self.assertIn((5000,"1"),traces["alarm"])
            self.assertIn((10000,"0"),traces["alarm"])
