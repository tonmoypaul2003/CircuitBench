"""Icarus Verilog integration and schematic-driven HDL stimuli."""
import ast
import operator
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .digital import bits, time_ps

IDENT = r"[A-Za-z_][A-Za-z0-9_$]*"


@dataclass(frozen=True)
class Port:
    name: str
    direction: str
    width: int = 1
    left: int = 0
    right: int = 0


def modules(path):
    """List ordinary module declarations for a top-module picker."""
    source = _source_text(path)
    return tuple(dict.fromkeys(re.findall(rf"\bmodule\s+({IDENT})", source)))


def _source_text(path):
    return re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"', " ",
                  Path(path).read_text(encoding="utf-8-sig"), flags=re.S)


_CONST_OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
              ast.Div:lambda a,b: (abs(a)//abs(b))*(-1 if (a<0)!=(b<0) else 1),
              ast.Mod:operator.mod,ast.LShift:operator.lshift,ast.RShift:operator.rshift}


def _integer(text, parameters):
    def literal(match):
        _,base,value = match.groups()
        return str(int(value.replace("_",""),{"b":2,"o":8,"d":10,"h":16}[base.lower()]))
    text = re.sub(r"(\d*)'[sS]?([bodhBODH])([a-fA-F0-9_]+)",literal,text)
    def visit(node):
        if isinstance(node,ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node,ast.Name) and node.id in parameters:
            return parameters[node.id]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            return -visit(node.operand) if isinstance(node.op,ast.USub) else visit(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in _CONST_OPS:
            a,b = visit(node.left),visit(node.right)
            if max(abs(a),abs(b))>1_000_000 or isinstance(node.op,(ast.LShift,ast.RShift)) and not 0<=b<=30:
                raise ValueError("Bus bound arithmetic is too large.")
            return _CONST_OPS[type(node.op)](a,b)
        raise ValueError("Use integer parameter defaults in port widths.")
    try:
        return visit(ast.parse(text.strip(),mode="eval").body)
    except (SyntaxError,ArithmeticError,RecursionError) as error:
        raise ValueError(f"Unsupported constant bus bound {text.strip()!r}.") from error


def ports(path, top):
    """Read ANSI or non-ANSI ports with constant integer bus bounds."""
    if not re.fullmatch(IDENT,top):
        raise ValueError("Choose a valid Verilog top module name.")
    source = _source_text(path)
    match = re.search(rf"\bmodule\s+{re.escape(top)}\b",source)
    if not match:
        raise ValueError(f"Module {top} was not found in the selected source.")
    header = source[match.end():].lstrip()

    def group(text):
        if not text.startswith("("):
            raise ValueError("Expected a module port list in parentheses.")
        depth = 0
        for index,char in enumerate(text):
            depth += (char=="(")-(char==")")
            if depth==0:
                return text[1:index],text[index+1:].lstrip()
        raise ValueError("Unterminated module declaration.")

    parameters = {}
    if header.startswith("#"):
        defaults,header = group(header[1:].lstrip())
        for entry in defaults.split(","):
            declaration = re.fullmatch(r".*?\b("+IDENT+r")\s*=\s*(.+)",entry.strip(),flags=re.S)
            if declaration:
                try:
                    parameters[declaration[1]] = _integer(declaration[2],parameters)
                except ValueError:
                    # Real and string defaults are valid if no port bound depends on them.
                    continue
    declaration,body = group(header)
    if not declaration.strip():
        return []
    body = re.split(r"\bendmodule\b",body,maxsplit=1)[0]
    for name,value in re.findall(r"\b(?:parameter|localparam)\s+(?:integer\s+)?("+IDENT+r")\s*=\s*([^;]+);",body):
        try:
            parameters[name] = _integer(value,parameters)
        except ValueError:
            continue

    def decode(entries):
        direction,bounds = None,(0,0)
        for entry in entries:
            entry = entry.strip()
            qualifier = re.match(r"^(input|output|inout)\b",entry)
            if qualifier:
                direction = qualifier[1]
                entry = entry[qualifier.end():].strip()
                entry = re.sub(r"^(?:(?:wire|reg|logic|signed|unsigned)\s+)*","",entry)
                bounds = (0,0)
            bus = re.match(r"^\[([^:\[\]]+):([^\[\]]+)\]\s*",entry)
            if bus:
                bounds = tuple(_integer(bound,parameters) for bound in bus.groups())
                entry = entry[bus.end():].strip()
            if not direction or not re.fullmatch(IDENT,entry):
                raise ValueError(f"Unsupported Verilog port declaration {entry!r}.")
            width = abs(bounds[0]-bounds[1])+1
            bits(0,width)
            yield Port(entry,direction,width,*bounds)

    entries = [entry.strip() for entry in declaration.split(",")]
    if all(re.fullmatch(IDENT,entry) for entry in entries):
        declarations = re.findall(r"(?m)(?:^|;)\s*((?:input|output|inout)\b[^;]+)",body)
        known = {port.name:port for line in declarations for port in decode(line.split(","))}
        if any(entry not in known for entry in entries):
            raise ValueError("A non-ANSI port is missing an input, output or inout declaration.")
        return [known[entry] for entry in entries]
    return list(decode(entries))


@dataclass
class HDLResult:
    compile_log: str
    run_log: str
    returncode: int
    vcd: dict[str, list]


def _tool(name, explicit=None, sibling=None):
    tool = explicit or os.environ.get(name.upper())
    if tool:
        return str(Path(tool).absolute()) if Path(tool).is_file() else shutil.which(tool) or tool
    if sibling:
        candidate = Path(sibling).with_name(name + Path(sibling).suffix)
        if candidate.is_file():
            return str(candidate)
    bundled = Path(os.environ.get("CB_ICARUS_ROOT",
        Path(__file__).resolve().parent.parent/"runtime"/"iverilog")) / "bin" / (name+".exe" if os.name=="nt" else name)
    if bundled.is_file():
        return str(bundled)
    tool = shutil.which(name)
    if not tool:
        raise ValueError(f"Install Icarus Verilog and put {name} on PATH, or set {name.upper()}.")
    return tool


def compiler_tools(iverilog=None, vvp=None):
    compiler = _tool("iverilog", iverilog)
    runtime = _tool("vvp", vvp, compiler)
    if os.name == "nt" and " " in str(Path(compiler).parent):
        # Windows Icarus 12 invokes its companion tools through an unquoted shell path.
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        ctypes.windll.kernel32.GetShortPathNameW(compiler, buffer, len(buffer))
        if buffer.value and " " not in str(Path(buffer.value).parent):
            compiler = buffer.value
    return compiler, runtime


def compiler_base_args(compiler, workspace):
    """Use a local companion-tool path where Windows Icarus cannot quote its installation."""
    if os.name!="nt" or " " not in str(Path(compiler).parent):
        return []
    library = Path(compiler).parent.parent / "lib" / "ivl"
    if not (library / "ivl.exe").is_file():
        return []
    shutil.copytree(library,workspace / "cb_icarus_lib")
    return ["-B",r".\cb_icarus_lib"]


def compiler_environment(compiler):
    """Expose compiler-side DLLs to companion tools in lib/ivl."""
    environment = os.environ.copy()
    environment["PATH"] = str(Path(compiler).parent)+os.pathsep+environment.get("PATH","")
    return environment


def read_vcd(path):
    """Read scalar and vector digital traces with hierarchical names."""
    names, traces, scope = {}, {}, []
    tick, at = 1, 0
    header = True
    pending = ""
    with Path(path).open(encoding="ascii", errors="replace") as source:
        for line in source:
            line = line.strip()
            if not line:
                continue
            if header:
                pending += " " + line
                if "$end" not in line:
                    continue
                fields = pending.split()
                pending = ""
                if fields[0] == "$scope":
                    scope.append(fields[2])
                elif fields[0] == "$upscope":
                    scope.pop()
                elif fields[0] == "$timescale":
                    value = "".join(fields[1:-1])
                    tick = 0.001 * int(value[:-2]) if value.endswith("fs") else time_ps(value)
                elif fields[0] == "$var" and fields[1] not in ("real","realtime","string"):
                    full = ".".join([*scope, fields[4].lstrip("\\")])
                    traces[full] = []
                    names.setdefault(fields[3], []).append((full,int(fields[2])))
                elif fields[0] == "$enddefinitions":
                    header = False
                continue
            if line.startswith("#"):
                at = int(line[1:]) * tick
            elif line[0] in "bB01xzXZ":
                if line[0] in "bB":
                    vector, label = line[1:].split()
                else:
                    vector, label = line[0], line[1:]
                for name,width in names.get(label, ()):
                    traces[name].append((at, bits(vector,width)))
    return traces


def run(sources, top, *, testbench=None, stimulus=None, duration="100ns",
        iverilog=None, vvp=None, timeout=20, dump="waves.vcd"):
    """Compile sources and run either a testbench file or generated timed stimuli."""
    if not re.fullmatch(IDENT, top):
        raise ValueError("Choose a valid top module name.")
    if testbench and stimulus is not None:
        raise ValueError("Choose a testbench file or generated stimuli.")
    files = [Path(path).resolve(strict=True) for path in sources]
    if not files:
        raise ValueError("Choose at least one HDL source.")
    if Path(dump).name != dump or not re.fullmatch(r"[\w.-]+\.vcd",dump):
        raise ValueError("Use a plain VCD filename in the run directory.")
    compiler, runtime = compiler_tools(iverilog,vvp)
    with TemporaryDirectory(prefix="cb-hdl-") as directory:
        workspace = Path(directory)
        if testbench:
            files.append(Path(testbench).resolve(strict=True))
        elif stimulus is not None:
            found = next((path for path in files if re.search(
                rf"\bmodule\s+{re.escape(top)}\b", path.read_text(encoding="utf-8-sig"))), None)
            if found is None:
                raise ValueError(f"Source files do not contain {top}.")
            pins = ports(found, top)
            bench = workspace / "cb_stimulus.v"
            bench.write_text(_stimulus_bench(top, pins, stimulus, time_ps(duration), dump), encoding="ascii")
            files.append(bench)
            top = "cb_stimulus"
        opts = dict(cwd=workspace, capture_output=True, text=True, errors="replace", timeout=timeout,
                    env=compiler_environment(compiler),
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        includes = [item for path in dict.fromkeys(path.parent for path in files) for item in ("-I",str(path))]
        compiled = subprocess.run([compiler,*compiler_base_args(compiler,workspace),"-g2012","-s",top,"-o","run.vvp",*includes,*map(str,files)], **opts)
        log = compiled.stdout + compiled.stderr
        if compiled.returncode and os.name == "nt" and " " in str(Path(compiler).parent):
            log += "\nIf Icarus cannot launch a companion tool, install it in a path without spaces (e.g. C:/iverilog)."
        if compiled.returncode:
            return HDLResult(log, "", compiled.returncode, {})
        executed = subprocess.run([runtime,"run.vvp"], **opts)
        trace = workspace / dump
        return HDLResult(log, executed.stdout + executed.stderr, executed.returncode,
                         read_vcd(trace) if trace.is_file() else {})


def _stimulus_bench(top, pins, stimulus, duration, dump):
    inputs = {p.name: p for p in pins if p.direction in ("input","inout")}
    if set(stimulus) - set(inputs):
        raise ValueError("Stimulus may drive only input and bidirectional ports.")
    lines = ["\x60timescale 1ps/1ps", "module cb_stimulus;"]
    links = []
    for i,pin in enumerate(pins):
        span = f"[{pin.left}:{pin.right}]" if pin.width > 1 else ""
        signal = f"p{i}"
        links.append(f".{pin.name}({signal})")
        lines.append(f"{'reg' if pin.direction == 'input' else 'wire'} {span} {signal};")
        if pin.direction == "inout":
            lines += [f"reg {span} drive{i};",f"assign {signal} = drive{i};"]
        if pin.name not in inputs:
            continue
        driver = f"drive{i}" if pin.direction == "inout" else signal
        initial = "z" if pin.direction == "inout" else "0"
        lines.append(f"initial begin {driver} = {pin.width}'b{bits(initial,pin.width)};")
        previous = 0
        for at, value in sorted(stimulus.get(pin.name, ()), key=lambda event: time_ps(event[0])):
            at = time_ps(at)
            if at > duration:
                raise ValueError(f"{pin.name} transition occurs after the run duration.")
            lines.append(f"#{at-previous} {driver} = {pin.width}'b{bits(value,pin.width)};")
            previous = at
        lines.append("end")
    lines.extend((f"{top} dut({', '.join(links)});",
                  f'initial begin $dumpfile("{dump}"); $dumpvars(0, dut); #{duration+1} $finish; end',
                  "endmodule"))
    return "\n".join(lines) + "\n"



def place_module(design, sources, top, instance, connections, *, pinout=None, embedded=None):
    """Place an ANSI HDL module on a digital schematic."""
    if embedded is not None:
        with TemporaryDirectory(prefix="cb-hdl-source-") as folder:
            paths = write_embedded(embedded,Path(folder))
            place_module(design,paths,top,instance,connections,pinout=pinout)
        design.hdl_blocks[-1].update(sources=[],embedded=dict(embedded))
        return
    paths = [Path(source).resolve(strict=True) for source in sources]
    pins = next((ports(path, top) for path in paths if re.search(
        rf"\bmodule\s+{re.escape(top)}\b", path.read_text(encoding="utf-8-sig"))), None)
    if not pins:
        raise ValueError("The top module must expose at least one port.")
    if not re.fullmatch(IDENT, instance) or instance.startswith("cb_"):
        raise ValueError("Use a Verilog identifier for the instance name.")
    if any(item["instance"] == instance for item in design.hdl_blocks):
        raise ValueError("Choose a unique instance name.")
    if set(connections) != {pin.name for pin in pins}:
        raise ValueError("Map every module port to a schematic signal.")
    widths = dict(design.nets)
    for pin in pins:
        net = connections[pin.name]
        if not net:
            raise ValueError("Signal names cannot be empty.")
        if net not in widths and pin.direction!="input":
            widths[net] = pin.width
        if widths.get(net) != pin.width:
            raise ValueError(f"Missing or incompatible signal for {pin.name}.")
    from dataclasses import asdict
    design.nets = widths
    design.hdl_blocks.append({
        "sources": list(map(str, paths)), "top": top, "instance": instance,
        "connections": dict(connections), "pins": [asdict(pin) for pin in pins],
        "pinout": [asdict(pin) for pin in pinout or ()],
    })


def _emit_gate(gate, names, widths, index):
    target = names[gate.output]
    signals = [names[name] for name in gate.inputs]
    lhs, *rest = signals
    kind = gate.kind
    width = widths[gate.output]
    delay = f"#{gate.delay} " if gate.delay else ""
    if kind in ("DFF","TFF","JKFF","SRFF","SRLATCH","LATCH","COUNTER"):
        storage = f"cb_state{index}"
        if kind == "SRLATCH":
            update = f"always @* case ({{{lhs},{rest[0]}}}) 2'b10: {storage} <= 1'b1; 2'b01: {storage} <= 1'b0; 2'b00: ; default: {storage} <= 1'bx; endcase"
        elif kind == "LATCH":
            update = f"always @* if ({rest[0]}) {storage} <= {lhs};"
        else:
            clock, reset = rest[-2:]
            action = {"DFF":lhs, "TFF":f"{lhs} ? ~{storage} : {storage}",
                      "COUNTER":f"{lhs} ? {storage}+1'b1 : {storage}"}.get(kind)
            if kind == "SRFF":
                action = f"{lhs} === 1'b1 && {rest[0]} === 1'b0 ? 1'b1 : {lhs} === 1'b0 && {rest[0]} === 1'b1 ? 1'b0 : {lhs} === 1'b0 && {rest[0]} === 1'b0 ? {storage} : 1'bx"
            if kind == "JKFF":
                action = f"({lhs} & ~{storage}) | (~{rest[0]} & {storage})"
            update = f"always @(posedge {clock} or posedge {reset}) {storage} <= {reset} ? {width}'d0 : ({action});"
        return [f"reg [{width-1}:0] {storage};",update,f"assign {delay}{target} = {storage};"]
    unary = {"BUF":lhs, "NOT":f"~{lhs}", "SLICE":f"{lhs}[{gate.offset} +: {width}]"}
    ops = {"AND":"&","OR":"|","XOR":"^","NAND":"&","NOR":"|","XNOR":"^",
           "ADD":"+","SUB":"-","MUL":"*","DIV":"/","EQ":"==","LT":"<","SHL":"<<","SHR":">>"}
    if kind in unary:
        value = unary[kind]
    elif kind in ops:
        value = f"({lhs} {ops[kind]} {rest[0]})"
        if kind in ("NAND","NOR","XNOR"):
            value = "~" + value
    elif kind=="MUX":
        value = f"{rest[1]} ? {rest[0]} : {lhs}"
    elif kind=="TRI":
        value = f"{rest[0]} ? {lhs} : {width}'bz"
    else:
        value = f"{{{lhs}, {rest[0]}}}"
    return [f"assign {delay}{target} = {value};"]


def write_embedded(sources, folder):
    if not isinstance(sources,dict) or not sources:
        raise ValueError("An HDL IC needs at least one source file.")
    paths = []
    for name,source in sources.items():
        if not re.fullmatch(r"[A-Za-z0-9_. -]+\.(?:v|sv|vh|svh)",name,re.I):
            raise ValueError("Use simple Verilog filenames for embedded sources.")
        if not isinstance(source,str):
            raise ValueError("Embedded HDL must be text.")
        path = folder / name
        path.write_text(source,encoding="utf-8")
        if path.suffix.lower() in (".v",".sv"):
            paths.append(path)
    return paths


def materialize_design(design, root):
    from copy import deepcopy

    design = deepcopy(design)
    groups = {}
    for block in design.hdl_blocks:
        if "embedded" in block:
            key = tuple(sorted(block["embedded"].items()))
            if key not in groups:
                folder = root / str(len(groups))
                folder.mkdir()
                groups[key] = write_embedded(block["embedded"],folder)
            block["sources"] = groups[key]
    return design


def run_design(design, *, duration="100ns", iverilog=None, vvp=None, timeout=20):
    with TemporaryDirectory(prefix="cb-embedded-") as directory:
        prepared = materialize_design(design,Path(directory))
        return _run_design(prepared,duration=duration,iverilog=iverilog,vvp=vvp,timeout=timeout)


def emit_instances(design,names,lines):
    sources = []
    for block in design.hdl_blocks:
        sources.extend(block["sources"])
        # Re-read the interface in case the source changed after placement.
        candidate = type(design)("Port validation",nets=dict(design.nets))
        place_module(candidate,block["sources"],block["top"],block["instance"],block["connections"])
        if candidate.hdl_blocks[0]["pins"] != block["pins"]:
            raise ValueError(f"{block['instance']} has a changed interface. Update its pin mapping.")
        mappings = [f".{pin}({names[net]})" for pin,net in block["connections"].items()]
        lines.append(f"{block['top']} {block['instance']}({', '.join(mappings)});")
    return list(dict.fromkeys(sources))


def _run_design(design, *, duration="100ns", iverilog=None, vvp=None, timeout=20):
    """Compile one connected gate/HDL schematic and return traces keyed by net name."""
    duration = time_ps(duration)
    names = {name: f"cb_net{i}" for i,name in enumerate(design.nets)}
    lines = ["\x60timescale 1ps/1ps", "module cb_schematic;"]
    for name,width in design.nets.items():
        storage = "reg" if name in design.inputs else "wire"
        if storage == "reg":
            lines.append(f"reg [{width-1}:0] {names[name]}_input;")
        lines.append(f"wire [{width-1}:0] {names[name]};")
        if storage == "reg":
            lines.append(f"assign {names[name]} = {names[name]}_input;")
            lines.append(f"initial begin {names[name]}_input = {width}'b{design.inputs[name]};")
            last = 0
            for at, net, value in sorted(design.stimulus,key=lambda item:item[0]):
                if net==name and at<=duration:
                    lines.append(f"#{at-last} {names[name]}_input = {width}'b{value};")
                    last = at
            lines.append("end")
    for index,gate in enumerate(design.gates):
        lines.extend(_emit_gate(gate,names,design.nets,index))
    sources = emit_instances(design,names,lines)
    lines.extend((f'initial begin $dumpfile("waves.vcd"); $dumpvars(0, cb_schematic); #{duration+1} $finish; end',
                  "endmodule"))
    with TemporaryDirectory(prefix="cb-schematic-") as directory:
        wrapper = Path(directory) / "schematic.v"
        wrapper.write_text("\n".join(lines)+"\n",encoding="ascii")
        result = run([wrapper,*dict.fromkeys(sources)],"cb_schematic",
                     iverilog=iverilog,vvp=vvp,timeout=timeout)
    if result.returncode == 0:
        result.vcd = {name: result.vcd.get(f"cb_schematic.{signal}", [])
                      for name,signal in names.items()}
    return result


def run_schematic_testbench(design, source, top, *, duration):
    """Compile an authored bench against a generated schematic DUT."""
    duration = time_ps(duration)
    with TemporaryDirectory(prefix="cb-schematic-bench-") as directory:
        workspace = Path(directory)
        design = materialize_design(design, workspace)
        names = {name: f"cb_net{i}" for i, name in enumerate(design.nets)}
        ports = [
            f"{'input' if name in design.inputs else 'output'} wire [{width-1}:0] \\{name} "
            for name, width in design.nets.items() if name != "0"
        ]
        lines = ["`timescale 1ps/1ps", "module cb_schematic(" + ", ".join(ports) + ");"]
        for name, width in design.nets.items():
            signal = names[name]
            lines.append(f"wire [{width-1}:0] {signal};")
            if name == "0":
                lines.append(f"assign {signal} = {width}'b0;")
            elif name in design.inputs:
                lines.append(f"assign {signal} = \\{name} ;")
            else:
                lines.append(f"assign \\{name} = {signal};")
        for index, gate in enumerate(design.gates):
            lines.extend(_emit_gate(gate, names, design.nets, index))
        sources = emit_instances(design, names, lines)
        lines.extend(('initial begin $dumpfile("waves.vcd"); $dumpvars; end',
                      f'initial #{duration+1} $fatal(1, "Testbench exceeded the configured duration");',
                      "endmodule"))
        dut = workspace / "schematic.v"
        dut.write_text("\n".join(lines) + "\n", encoding="ascii")
        bench = workspace / "testbench.sv"
        bench.write_text(source, encoding="utf-8")
        result = run([dut, *sources], top, testbench=bench)
    traces = {}
    for name, signal in names.items():
        matches = [events for path, events in result.vcd.items() if path.endswith("." + signal)]
        if len(matches) == 1:
            traces[name] = matches[0]
    return result, traces
