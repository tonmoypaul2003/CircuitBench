"""Main-canvas testbench regressions with native events and actual compiled HDL."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from circuitbench.digital_schematic import run_schematic
from circuitbench.digital_testbench import run_testbench
from circuitbench.model import Project
from tests.test_digital_schematic import block, connect
from tests.test_hdl_live import canvas_pulse, have_icarus


def inverter_bench():
    project = Project()
    a = block(project,"INPUT",0,0,width=4)
    gate = block(project,"NOT",12,0,width=4,delay="2ns")
    connect(project,a.pins()[0],"a")
    connect(project,gate.pins()[0],"a")
    connect(project,gate.pins()[-1],"y")
    project.analysis_plan = {"enabled":[], "digital": {
        "backend":"digital", "mode":"testbench", "duration":"20ns", "testbench":{
            "stimuli":[["5ns","a","A",16]],
            "expected":[["2ns","y","F",16],["6ns","y","F",16],["7ns","y","5",16]],
        }}}
    return project


class DigitalTestbenchTests(unittest.TestCase):
    def test_native_saved_pass_and_fail(self):
        project = inverter_bench()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.cwb"
            project.save(path)
            reopened = Project.load(path.read_text(encoding="utf-8"))
        baseline = reopened.dump()
        passed = run_testbench(reopened)
        self.assertEqual(passed.backend,"CB-Digital")
        self.assertTrue(passed.passed)
        self.assertEqual([row.observed for row in passed.checks],["1111","1111","0101"])
        failed = run_testbench(reopened,expected=[["7ns","y","4",16]])
        self.assertFalse(failed.passed)
        check, = failed.checks
        self.assertEqual((check.time_ps,check.signal,check.expected,check.observed),
                         (7000,"y","0100","0101"))
        self.assertEqual(passed.traces,failed.traces)
        self.assertEqual(reopened.dump(),baseline)
        self.assertEqual(run_schematic(reopened)[0]["y"][-1][1],"1111")

    def test_reject_invalid_rows(self):
        project = inverter_bench()
        for kwargs,message in [
            (dict(stimuli=[["1ns","y","1"]]),"controllable"),
            (dict(stimuli=[["5ns","a","A",16],["5ns","a","B",16]]),"More than one"),
            (dict(expected=[["21ns","y","1"]]),"exceeds"),
            (dict(expected=[["7ns","missing","0"]]),"Unknown signal"),
            (dict(expected=[]),"at least one"),
        ]:
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError,message):
                    run_testbench(project,**kwargs)

    @unittest.skipUnless(have_icarus(),"Icarus Verilog missing")
    def test_compiled_hdl_expected_values_and_saved_vcd(self):
        project,_,_ = canvas_pulse()
        report = run_testbench(project,duration=10,stimuli=[(1,"trigger",1)],
                               expected=[(3,"output",0),(4,"output",1),(6,"output",0)])
        self.assertTrue(report.passed)
        self.assertEqual(report.backend,"Icarus Verilog")
        self.assertIn((3.375,"1"),report.traces["output"])
        self.assertIn((5.625,"0"),report.traces["output"])
        failed = run_testbench(project,duration=10,stimuli=[(1,"trigger",1)],
                               expected=[(4,"output",0)])
        self.assertFalse(failed.passed)
        self.assertEqual(failed.checks[0].observed,"1")

    @unittest.skipUnless(have_icarus(), "Icarus Verilog missing")
    def test_imported_verilog_drives_the_canvas_and_reports_assertions(self):
        project = inverter_bench()
        code = """`timescale 1ns/1ps
module bench;
reg [3:0] data;
wire [3:0] result;
cb_schematic dut(.a(data), .y(result));
initial begin
    data = 4'ha;
    #3;
    if (result !== 4'h5) $fatal(1, "wrong output");
    $finish;
end
endmodule
"""
        config = project.analysis_plan["digital"]
        config["testbench"] = {"verilog_source": code, "verilog_top": "bench"}
        report = run_testbench(Project.load(project.dump()))
        self.assertTrue(report.passed, report.log)
        self.assertEqual(report.traces["y"][-1], (2000, "0101"))
        config["testbench"]["verilog_source"] = code.replace("4'h5", "4'h4")
        failed = run_testbench(project)
        self.assertFalse(failed.passed)
        self.assertIn("wrong output", failed.log)

    def test_default_pin_names_and_electrical_rename(self):
        from circuitbench.commands import rename_net
        from circuitbench.digital_schematic import digital_net_names
        from circuitbench.model import connectivity

        project = Project()
        left = block(project, "DFF", 0, 0)
        right = block(project, "DFF", 10, 0)
        nodes = digital_net_names(project)
        self.assertEqual([nodes[part.pins()[0]] for part in (left, right)], ["d1", "d2"])
        self.assertEqual([nodes[part.pins()[1]] for part in (left, right)], ["clk1", "clk2"])
        with self.assertRaisesRegex(ValueError, "different net"):
            rename_net(project, left.pins()[0], "d2")
        rename_net(project, left.pins()[0], "data")
        project = Project.load(project.dump())
        self.assertEqual(connectivity(project)[project.parts[0].pins()[0]], "data")
        self.assertEqual(digital_net_names(project)[project.parts[1].pins()[0]], "d2")
