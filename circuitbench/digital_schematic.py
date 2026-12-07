"""Translate the main schematic's electrical connectivity to a digital design."""
from . import digital, hdl
from .model import connectivity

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
        "STIMULUS":"Timed logic input", "PROBE":"Logic probe",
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
    if kind in ("INPUT","CLOCK","STIMULUS","PROBE"):
        return (["IN"],["Left"]) if kind=="PROBE" else (["OUT"],["Right"])
    labels = ROLES.get(kind, tuple("AB"[:digital.GATES[kind]]))
    return [*labels,"Q"], [] if kind in SHAPED else ["Left"]*len(labels)+["Right"]


def compile_design(project, *, duration="100ns"):
    design = digital.Design("Schematic")
    nodes = connectivity(project)
    parts = [part for part in project.parts if part.kind=="DL"]
    if not parts:
        raise ValueError("Place a digital component first.")
    analog = [part.ref for part in project.parts if part.kind not in ("DL","N","G")]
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
    for nets in wires.values():
        for net in nets:
            widths.setdefault(net,1)
    for net,width in widths.items():
        if net=="0":
            design.input(net,width,0)
        else:
            design.signal(net,width)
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
            hdl.place_module(design,options["sources"],options["top"],part.ref,mapping)
        elif kind in digital.IC_LIBRARY:
            gate,sections,_ = digital.IC_LIBRARY[kind]
            assigned = dict(zip(map(int,part.port_names),nets))
            for section in sections:
                design.gate(gate,[assigned[number] for number in section[:-1]],assigned[section[-1]])
        elif kind!="PROBE":
            design.gate(kind,nets[:-1],nets[-1],widths[nets[-1]],
                        delay=options.get("delay","0ps"),offset=options.get("offset",0))
    return design, wires


def run_schematic(project, *, duration="100ns"):
    design,_ = compile_design(project,duration=duration)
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
