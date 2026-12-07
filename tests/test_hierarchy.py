import unittest

from circuitbench import DigitalSession
from circuitbench.digital_schematic import compile_design, run_schematic
from circuitbench.hierarchy import domains, import_definition, new_definition, update_definition
from circuitbench.model import Project, Part
from tests.test_digital_schematic import block, connect


class HierarchyTests(unittest.TestCase):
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
