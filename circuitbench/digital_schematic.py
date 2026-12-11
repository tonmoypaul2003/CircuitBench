"""Translate the main schematic's electrical connectivity to a digital design."""
from . import digital, hdl
from .connectivity import connectivity

GROUPS = {
    "Digital · Gates": {
        "AND":"AND gate", "OR":"OR gate", "NAND":"NAND gate", "NOR":"NOR gate",
        "XOR":"XOR gate", "XNOR":"XNOR gate", "NOT":"NOT gate", "BUF":"Buffer",
        "TRI":"Tri-state buffer",
    },
    "Digital · Sequential": {
        "DFF":"D flip-flop", "JKFF":"JK flip-flop", "TFF":"T flip-flop",
        "SRFF":"SR flip-flop", "LATCH":"D latch", "SRLATCH":"SR latch",
        "COUNTER":"Binary counter",
    },
    "Digital · I/O": {
        "INPUT":"Logic toggle / bus input", "CLOCK":"Clock generator",
        "STIMULUS":"Timed logic input", "PROBE":"Logic probe", "DISPLAY7":"Seven-segment display",
    },
    "Digital · Arithmetic and buses": {
        "MUX":"Multiplexer", "ADD":"Adder", "SUB":"Subtractor", "MUL":"Multiplier",
        "DIV":"Divider", "EQ":"Equality comparator", "LT":"Less-than comparator",
        "SHL":"Left shift", "SHR":"Right shift", "CONCAT":"Bus join", "SLICE":"Bus slice",
    },
}
GROUPS["Digital · Logic ICs"] = {
    name:f"{name} · {kind}" for name,(kind,_,_) in digital.IC_LIBRARY.items()
}
NAMES = {kind: title for group in GROUPS.values() for kind,title in group.items()}
SHAPED = {"AND","OR","NAND","NOR","XOR","XNOR","NOT","BUF"}
ROLES = {
    "DFF":("D","CLK","RESET"), "TFF":("T","CLK","RESET"),
    "JKFF":("J","K","CLK","RESET"), "SRFF":("S","R","CLK","RESET"),
    "SRLATCH":("S","R"), "LATCH":("D","EN"), "COUNTER":("EN","CLK","RESET"),
    "MUX":("A","B","SEL"), "TRI":("A","EN"),
}


def pinout(kind, options):
    if kind in digital.IC_LIBRARY:
        _, sections, _ = digital.IC_LIBRARY[kind]
        inputs = sorted(pin for section in sections for pin in section[:-1])
        outputs = sorted(section[-1] for section in sections)
        return [str(pin) for pin in inputs+outputs], ["Left"]*len(inputs)+["Right"]*len(outputs)
    if kind == "HDL":
        pins = options["pins"]
        return [pin["name"] for pin in pins], [pin["side"] for pin in pins]
    if kind in ("INPUT","CLOCK","STIMULUS","PROBE","DISPLAY7"):
        return (["IN"],["Left"]) if kind in ("PROBE","DISPLAY7") else (["OUT"],["Right"])
    labels = ROLES.get(kind, tuple("AB"[:digital.GATES[kind]]))
    return [*labels,"Q"], [] if kind in SHAPED else ["Left"]*len(labels)+["Right"]


def digital_net_names(project, nodes=None):
    """Name unlabeled nets by their most informative digital pin."""
    from collections import Counter
    import re

    nodes = connectivity(project) if nodes is None else nodes
    explicit = {nodes[part.pins()[0]] for part in project.parts if part.kind in "GN"}
    if project.subcircuit_design:
        explicit.update(port["net"] for port in project.subcircuit_design["ports"])
    candidates = {}
    for part in project.parts:
        if part.kind != "DL":
            continue
        for point, pin in zip(part.pins(), part.port_names):
            name = "clk" if part.value == "CLOCK" else pin.lower()
            if not re.fullmatch(r"[a-z_][a-z0-9_]*", name, re.ASCII):
                continue
            priority = 2 if name == "clk" else 0 if name in ("in", "out") else 1
            net = nodes[point]
            if net not in candidates or priority > candidates[net][0]:
                candidates[net] = priority, name
    counts = Counter(name for _, name in candidates.values())
    indices = Counter()
    used = set(nodes.values())
    renamed = {}
    ordered_nets = dict.fromkeys(nodes[point] for point in sorted(nodes))
    for net in (name for name in ordered_nets if name in candidates):
        _, base = candidates[net]
        indices[base] += 1
        if net in explicit:
            continue
        name = f"{base}{indices[base]}" if counts[base] > 1 else base
        while name in used:
            indices[base] += 1
            name = f"{base}{indices[base]}"
        renamed[net] = name
        used.add(name)
    return {point: renamed.get(net, net) for point, net in nodes.items()}


def compile_design(project, *, duration="100ns", _ports=(), _depth=0):
    from .hierarchy import Port, child_project
    if _depth>8:
        raise ValueError("Subcircuits can be nested up to eight levels.")
    design = digital.Design("Schematic")
    nodes = digital_net_names(project)
    parts = [part for part in project.parts if part.kind=="DL"]
    instances = [part for part in project.parts if part.kind=="X" and
                 "source" in project.subcircuits[part.value]]
    if not parts and not instances:
        raise ValueError("Place a digital component first.")
    analog = [part.ref for part in project.parts if part.kind not in ("DL","N","G") and part not in instances]
    if analog:
        raise ValueError("Digital simulation requires a digital-only schematic. Analog parts present: " +
                         ", ".join(analog))
    wires = {part.ref: [nodes[point] for point in part.pins()] for part in parts}
    widths = {}

    def require(net, width):
        digital.bits(0,width)
        if net in widths and widths[net]!=width:
            raise ValueError(f"Bus width mismatch on {net}: {widths[net]} and {width} bits.")
        widths[net] = width

    for part in parts:
        kind, options = part.value,part.digital
        nets = wires[part.ref]
        width = options.get("width",1)
        if kind=="HDL":
            for net,pin in zip(nets,options["pins"]):
                require(net,pin["width"])
        elif kind in digital.IC_LIBRARY:
            for net in nets:
                require(net,1)
        elif kind == "DISPLAY7":
            require(nets[0],4)
        elif kind == "PROBE":
            continue
        elif kind == "CLOCK":
            require(nets[0],1)
        elif kind in ("INPUT","STIMULUS"):
            require(nets[0],width)
        else:
            roles = ROLES.get(kind,())
            for i,net in enumerate(nets[:-1]):
                control = roles and roles[i] in ("CLK","RESET","EN","SEL","J","K","S","R","T")
                require(net, 1 if control else width)
            out = {"CONCAT":width*2,"SLICE":options.get("out_width",1),"LT":1,"EQ":1}.get(kind,width)
            require(nets[-1],out)
    children = []
    for instance in instances:
        child = child_project(project,instance)
        ports = [Port.read(row) for row in child.subcircuit_design["ports"]]
        nested,_ = compile_design(child,duration=duration,_ports=ports,_depth=_depth+1)
        binding = {}
        for port,point in zip(ports,instance.pins()):
            parent_net = nodes[point]
            require(parent_net,nested.nets[port.net])
            binding[port.net] = parent_net
        children.append((instance,nested,binding))
    for port in _ports:
        if port.domain=="digital":
            require(port.net,port.width)
        else:
            widths.setdefault(port.net,1)
    for nets in wires.values():
        for net in nets:
            widths.setdefault(net,1)
    for net,width in widths.items():
        if net=="0":
            design.input(net,width,0)
        else:
            design.signal(net,width)
    uses = {}
    for part in project.parts:
        for pin in part.pins():
            net = nodes[pin]
            uses[net] = uses.get(net,0)+1
    for part in parts:
        if part.value in ("DFF","TFF","JKFF","SRFF","COUNTER"):
            reset = wires[part.ref][-2]
            if uses[reset]==1 and not any(reset==nodes[wire[0]] for wire in project.wires):
                design.inputs[reset] = "0"
    for part in parts:
        kind,options = part.value,part.digital
        nets = wires[part.ref]
        if kind in ("INPUT","CLOCK","STIMULUS"):
            net = nets[0]
            if net in design.inputs:
                raise ValueError(f"Multiple stimulus sources drive {net}.")
            radix = options.get("radix",2)
            design.inputs[net] = digital.bits(options.get("initial","0"),widths[net],radix)
            if kind=="CLOCK":
                period = options.get("period","10ns")
                start = digital.time_ps(period)//2
                limit = digital.time_ps(duration)
                if limit//max(1,digital.time_ps(period))>10000:
                    raise ValueError("Clock run is limited to 10,000 cycles. Reduce the duration.")
                for at,value in digital.clock(period,duration,start=start,duty=options.get("duty",.5)):
                    design.schedule(net,at,value)
            elif kind=="STIMULUS":
                for at,value in options.get("transitions",[]):
                    design.schedule(net,at,value,radix=radix)
        elif kind=="HDL":
            mapping = {pin["name"]:net for pin,net in zip(options["pins"],nets)}
            hdl.place_module(design,options.get("sources",[]),options["top"],part.ref,mapping,
                             embedded=options.get("embedded"))
        elif kind in digital.IC_LIBRARY:
            gate,sections,_ = digital.IC_LIBRARY[kind]
            assigned = dict(zip(map(int,part.port_names),nets))
            for section in sections:
                design.gate(gate,[assigned[number] for number in section[:-1]],assigned[section[-1]])
        elif kind not in ("PROBE","DISPLAY7"):
            design.gate(kind,nets[:-1],nets[-1],widths[nets[-1]],
                        delay=options.get("delay","0ps"),offset=options.get("offset",0))
    for instance,nested,binding in children:
        prefix = instance.ref + "."
        for name,width in nested.nets.items():
            if name in binding:
                continue
            external = "0" if name=="0" else prefix+name
            binding[name] = external
            if external=="0":
                if external not in design.nets:
                    design.input(external,width)
                elif design.nets[external]!=width:
                    raise ValueError("Ground width mismatch inside a digital subcircuit.")
            else:
                design.signal(external,width)
        for name,value in nested.inputs.items():
            net = binding[name]
            if name=="0" and net=="0":
                continue
            if net in design.inputs:
                raise ValueError(f"Multiple stimulus sources drive {net}.")
            design.inputs[net] = value
        for at,name,value in nested.stimulus:
            design.schedule(binding[name],at,value)
        for gate in nested.gates:
            design.gate(gate.kind,[binding[name] for name in gate.inputs],binding[gate.output],
                        nested.nets[gate.output],delay=gate.delay,offset=gate.offset)
        for block in nested.hdl_blocks:
            mapped = {pin:binding[net] for pin,net in block["connections"].items()}
            safe_instance = instance.ref + "_child_" + block["instance"]
            hdl.place_module(design,block["sources"],block["top"],safe_instance,mapped,
                             embedded=block.get("embedded"))
    return design, wires


def run_schematic(project, *, duration="100ns"):
    design,_ = compile_design(project,duration=duration)
    return simulate_design(design,duration=duration)


def simulate_design(design, *, duration):
    """Return digital signal traces and solver diagnostics for one timing run."""
    if design.hdl_blocks:
        result = hdl.run_design(design,duration=duration)
        if result.returncode:
            raise ValueError(result.compile_log + result.run_log or f"Icarus exited with status {result.returncode}.")
        return result.vcd, result.compile_log + result.run_log
    sim = digital.Simulator(design)
    sim.run(duration)
    traces = {name: [(0,"z"*width)] for name,width in design.nets.items()}
    for at,name,value in sim.history:
        traces[name].append((at,value))
    return traces, "\n".join(design.issues())
