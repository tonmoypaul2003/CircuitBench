"""Regressions from the digital schematic and waveform screenshots."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from circuitbench.commands import transform_part
from circuitbench.digital_schematic import run_schematic
from circuitbench.hdl import ports
from circuitbench.model import Project, connectivity
from tests.test_digital_schematic import block, connect


class DigitalRepairTests(unittest.TestCase):
    def test_flip_flop_samples_data_without_reset_connection(self):
        project = Project()
        data = block(project,"STIMULUS",0,0,initial="1",transitions=[("7ns","0"),("17ns","1")])
        clock = block(project,"CLOCK",0,8,period="10ns")
        gate = block(project,"DFF",12,0)
        for point,name in ((data.pins()[0],"data"),(clock.pins()[0],"clk"),
                           (gate.pins()[0],"data"),(gate.pins()[1],"clk"),(gate.pins()[-1],"q")):
            connect(project,point,name)
        traces,_ = run_schematic(project,duration="28ns")
        # Rising edges arrive at 5, 15 and 25 ns. Data changes do not directly drive Q.
        self.assertEqual([(at,value) for at,value in traces["q"] if value in ("0","1")],
                         [(5000,"1"),(15000,"0"),(25000,"1")])

    def test_display_requires_and_observes_four_bit_bus(self):
        project = Project()
        source = block(project,"INPUT",0,0,width=4,initial="F",radix=16)
        display = block(project,"DISPLAY7",12,0)
        connect(project,source.pins()[0],"digit")
        connect(project,display.pins()[0],"digit")
        self.assertEqual(run_schematic(project)[0]["digit"][-1][1],"1111")
        source.digital.update(width=1,initial="0")
        with self.assertRaisesRegex(ValueError,"Bus width mismatch"):
            run_schematic(project)

    def test_connected_rotation_reroutes_lead(self):
        project = Project()
        source = block(project,"INPUT",0,0)
        gate = block(project,"NOT",12,0)
        old = gate.pins()[0]
        project.wires.append((source.pins()[0],old))
        transform_part(project,gate,12,0,1)
        self.assertNotIn(old,{point for wire in project.wires for point in wire})
        nodes = connectivity(project)
        self.assertEqual(nodes[source.pins()[0]],nodes[gate.pins()[0]])

    def test_non_ansi_and_parameterized_interface(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"adder.v"
            path.write_text("""module adder(a,b,sum,carry);
input [WIDTH-1:0] a,b;
output [WIDTH-1:0] sum;
output carry;
parameter WIDTH=4;
endmodule
module ansi #(parameter W=8)(input logic [W/2-1:0] x, output wire [W-1:0] y);
endmodule""")
            self.assertEqual([(p.name,p.direction,p.width) for p in ports(path,"adder")],
                             [("a","input",4),("b","input",4),("sum","output",4),("carry","output",1)])
            self.assertEqual([p.width for p in ports(path,"ansi")],[4,8])
