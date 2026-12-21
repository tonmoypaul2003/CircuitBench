import unittest

from circuitbench import DigitalSession
from circuitbench.digital_schematic import compile_design, run_schematic
from circuitbench.hierarchy import domains, import_definition, new_definition, update_definition
from circuitbench.model import Project, Part, reusable_subcircuit, netlist, emit_subcircuit, ConnectivityError
from tests.test_digital_schematic import block, connect


class HierarchyTests(unittest.TestCase):
    def test_floating_transistor_ports_and_real_errors(self):
        child = Project()
        transistor = Part("Q1", "Q", 0, 0, "GENERIC_NPN", port_names=["C", "B", "E"])
        child.parts.append(transistor)
        for pin, name in zip(transistor.pins(), ("vcc", "inp", "vee")):
            connect(child, pin, name)
        child.subcircuit_design = {"name": "FLOATING", "ports": [
            dict(name=name, net=name, side="Left") for name in ("vcc", "inp", "vee")]}
        parent = Project()
        name = import_definition(parent, child)
        deck = emit_subcircuit(name, parent.subcircuits[name], 0)
        self.assertIn("Q1 cbp_1 cbp_2 cbp_3 GENERIC_NPN", deck)
        with self.assertRaisesRegex(ValueError, "ground reference"):
            netlist(child)
        child.subcircuit_design["ports"].pop(1)
        with self.assertRaises(ConnectivityError) as caught:
            reusable_subcircuit(child)
        self.assertIn("Q1 pin 2: dangling terminal on inp", str(caught.exception))
        self.assertIn("Recognized ports: vcc", str(caught.exception))
        self.assertIn("inp", caught.exception.nets)
        child.subcircuit_design["ports"].insert(1, dict(name="inp", net="inp", side="Left"))
        child.parts.append(Part("R1", "R", 20, 20, "1k"))
        with self.assertRaises(ConnectivityError) as caught:
            reusable_subcircuit(child)
        self.assertIn("disconnected from all ports and ground", str(caught.exception))
        self.assertIn("R1 pin 1", str(caught.exception))


    def test_empty_definition_and_cwb_reuse(self):
        parent = Project()
        definition = new_definition(parent)
        parent.parts.append(Part("X1","X",10,0,definition))
        self.assertEqual(Project.load(parent.dump()).subcircuits[definition]["ports"],[])
        child = Project()
        gate = block(child,"NOT",0,0)
        connect(child,gate.pins()[0],"in")
        connect(child,gate.pins()[1],"out")
        child.subcircuit_design = {"name":definition,"ports":[
            dict(id="src",name="A",net="in",side="Left",domain="digital",direction="Input"),
            dict(id="sink",name="Y",net="out",side="Right",domain="digital",direction="Output")]}
        update_definition(parent,definition,child)
        self.assertEqual(import_definition(parent,child),definition+"_2")
        source = block(parent,"INPUT",-10,0,initial="1")
        connect(parent,source.pins()[0],"input")
        connect(parent,parent.parts[0].pins()[0],"input")
        connect(parent,parent.parts[0].pins()[1],"output")
        sheet = Project.load(parent.dump())
        self.assertEqual(domains(sheet),{"digital"})
        traces,_ = run_schematic(sheet)
        self.assertEqual(traces["output"][-1][1],"0")
        live = DigitalSession(sheet)
        live.set_input(source.ref,0)
        self.assertEqual(live.values["output"],"1")
        self.assertEqual(live.time,0)

    def test_port_rename_keeps_connected_geometry(self):
        parent = Project()
        name = new_definition(parent)
        parent.parts.append(Part("X1","X",10,0,name))
        child = Project()
        gate = block(child,"NOT",0,0)
        connect(child,gate.pins()[0],"in")
        child.subcircuit_design = {"name":name,"ports":[
            dict(id="in1",name="A",net="in",side="Left",domain="digital")]}
        update_definition(parent,name,child)
        point = parent.parts[0].pins()[0]
        parent.wires.append(((point[0]-3,point[1]),point))
        child.subcircuit_design["ports"][0]["name"] = "DATA"
        update_definition(parent,name,child)
        self.assertEqual(parent.parts[0].pins()[0],point)
        self.assertEqual(parent.parts[0].port_names,["DATA"])
        child.subcircuit_design["ports"][0]["width"] = 2
        with self.assertRaisesRegex(ValueError,"connected"):
            update_definition(parent,name,child)
        self.assertEqual(parent.subcircuits[name]["source"]["subcircuit_design"]["ports"][0].get("width",1),1)

    def test_nested_independent_sequential_state(self):
        child = Project()
        gate = block(child,"DFF",0,0)
        rows = []
        for pin,name in zip(gate.pins(),("data","clk","rst","q")):
            connect(child,pin,name)
            rows.append(dict(name=name,net=name,side="Right" if name=="q" else "Left",
                             domain="digital",direction="Output" if name=="q" else "Input"))
        child.subcircuit_design = {"name":"CELL","ports":rows}
        parent = Project()
        name = import_definition(parent,child)
        model = parent.subcircuits[name]
        for i in range(2):
            part = Part(f"X{i+1}","X",20,i*15,name,port_names=model["ports"],port_sides=model["sides"])
            parent.parts.append(part)
            for pin,label in zip(part.pins(),("data","clk","rst",f"q{i}")):
                connect(parent,pin,label)
        for i,(label,value) in enumerate((("data","1"),("clk","0"),("rst","1"))):
            source = block(parent,"INPUT",0,i*10,initial=value)
            connect(parent,source.pins()[0],label)
        parent.subcircuit_design = {"name":"WRAPPER","ports":[
            dict(name="Q",net="q0",side="Right",domain="digital",direction="Output")]}
        wrapper = Project()
        name = import_definition(wrapper,parent)
        wrapper.parts.append(Part("XL","X",10,0,name,port_names=["Q"],port_sides=["Right"]))
        connect(wrapper,wrapper.parts[0].pins()[0],"left")
        design,_ = compile_design(wrapper)
        self.assertEqual(len(design.gates),2)
        self.assertIn("XL.q1",design.nets)


    def test_nested_digital_snapshot_compiles_without_loading_a_schematic(self):
        from unittest.mock import patch
        from circuitbench.electrical import capture

        child = Project()
        gate = block(child, "NOT", 0, 0, size=80)
        connect(child, gate.pins()[0], "in")
        connect(child, gate.pins()[1], "out")
        child.subcircuit_design = {"name": "INVERTER", "ports": [
            dict(name="A", net="in", side="Left", domain="digital"),
            dict(name="Y", net="out", side="Right", domain="digital"),
        ]}
        parent = Project()
        name = import_definition(parent, child)
        instance = Part("X1", "X", 12, 0, name, port_names=["A", "Y"], port_sides=["Left", "Right"])
        parent.parts.append(instance)
        source = block(parent, "INPUT", 0, 0, initial="1")
        connect(parent, source.pins()[0], "input")
        connect(parent, instance.pins()[0], "input")
        connect(parent, instance.pins()[1], "output")
        loaded = Project.load(parent.dump())
        snapshot = capture(loaded)
        expected, wires = compile_design(loaded)
        self.assertNotIn("size", snapshot.definitions[name]["circuit"].devices[0].digital)
        loaded.subcircuits.clear()
        with patch.object(Project, "load", side_effect=AssertionError("Compiler read schematic data")):
            design, actual_wires = compile_design(snapshot)
        self.assertEqual(design.dumps(), expected.dumps())
        self.assertEqual(actual_wires, wires)
