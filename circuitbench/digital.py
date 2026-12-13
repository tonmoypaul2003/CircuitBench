"""Pure Python digital circuits, timed stimulus and reusable chip interfaces."""
from dataclasses import asdict, dataclass, field
from itertools import product
import heapq
import json
from pathlib import Path
import re


def bits(value, width=1, radix=2):
    """Return an MSB-first four-state vector of the requested width."""
    if type(width) is not int or not 1 <= width <= 256:
        raise ValueError("Choose a bus width from 1 to 256.")
    if radix not in (2, 8, 10, 16):
        raise ValueError("Choose binary, octal, decimal or hexadecimal.")
    if isinstance(value, str):
        value = value.strip().lower().replace("_", "")
        if radix == 2 and value and set(value) <= set("01xz"):
            return value.rjust(width, value[0] if value[0] in "xz" else "0") if len(value) <= width else _overflow()
        value = int(value, 0 if value.startswith(("0b", "0o", "0x")) else radix)
    if type(value) is not int or not 0 <= value < 1 << width:
        return _overflow()
    return format(value, f"0{width}b")


def _overflow():
    raise ValueError("Value does not fit the unsigned bus width.")


def format_bits(vector, radix=2):
    if radix == 2 or any(bit in "xz" for bit in vector):
        return vector
    return format(int(vector, 2), {8: "o", 10: "d", 16: "X"}[radix])


def time_ps(value):
    """Integer arguments are picoseconds. Strings can carry an SI time unit."""
    if type(value) is int and value >= 0:
        return value
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(ps|ns|us|ms|s)", str(value))
    if match:
        magnitude, unit = match.groups()
        from decimal import Decimal
        count = Decimal(magnitude) * {"ps": 1, "ns": 1000, "us": 10**6, "ms": 10**9, "s": 10**12}[unit]
        if count == int(count):
            return int(count)
    raise ValueError("Use a nonnegative time representable in picoseconds.")


def clock(period, until, *, duty=0.5, start=0):
    period, limit, start = map(time_ps, (period, until, start))
    high = round(period * duty)
    if not 0 < high < period:
        raise ValueError("Clock high and low intervals must each be at least 1 ps.")
    for edge in range(start, limit + 1, period):
        yield edge, "1"
        if edge + high <= limit:
            yield edge + high, "0"


GATES = dict.fromkeys(("AND", "OR", "NAND", "NOR", "XOR", "XNOR", "ADD", "SUB",
                       "MUL", "DIV", "EQ", "LT", "SHL", "SHR"), 2)
STORAGE_GATES = frozenset(("DFF","TFF","JKFF","SRFF","SRLATCH","LATCH","COUNTER"))
GATES.update(BUF=1, NOT=1, TRI=2, MUX=3, DFF=3, TFF=3, JKFF=4, SRFF=4, SRLATCH=2,
             LATCH=2, COUNTER=3, CONCAT=2, SLICE=1)

# Gate-level sections from common IC families. Pin tuples are in gate input/output order.
IC_LIBRARY = {
    "7400": ("NAND", ((1,2,3),(4,5,6),(9,10,8),(12,13,11)), (7,14)),
    "7402": ("NOR", ((2,3,1),(5,6,4),(8,9,10),(11,12,13)), (7,14)),
    "7404": ("NOT", ((1,2),(3,4),(5,6),(9,8),(11,10),(13,12)), (7,14)),
}
for _part, _gate in (("7408","AND"), ("7432","OR"), ("7486","XOR")):
    IC_LIBRARY[_part] = (_gate, IC_LIBRARY["7400"][1], (7,14))


@dataclass
class Gate:
    kind: str
    inputs: tuple[str, ...]
    output: str
    delay: int = 0
    offset: int = 0


@dataclass
class Pin:
    name: str
    net: str
    direction: str
    side: str
    position: float = 0.5
    number: str = ""
    clock: bool = False
    active_low: bool = False


@dataclass
class Design:
    name: str = "Digital design"
    nets: dict[str, int] = field(default_factory=dict)
    inputs: dict[str, str] = field(default_factory=dict)
    gates: list[Gate] = field(default_factory=list)
    pins: list[Pin] = field(default_factory=list)
    positions: dict[str, list] = field(default_factory=dict)
    hdl_blocks: list[dict] = field(default_factory=list)
    stimulus: list[list] = field(default_factory=list)

    def signal(self, name, width=1):
        if not name or name in self.nets:
            raise ValueError("Signal names must be unique and nonempty.")
        bits(0, width)
        self.nets[name] = width
        return name

    def input(self, name, width=1, value=0, radix=2):
        initial = bits(value, width, radix)
        self.signal(name, width)
        self.inputs[name] = initial
        return name

    def gate(self, kind, inputs, output, width=None, *, delay=0, offset=0):
        kind, inputs = kind.upper(), tuple(inputs)
        if kind not in GATES or len(inputs) != GATES[kind]:
            raise ValueError("Choose a supported gate and its required input count.")
        if any(pin not in self.nets for pin in inputs):
            raise ValueError("Connect existing input signals first.")
        widths = [self.nets[pin] for pin in inputs]
        data = widths[:1] if kind in ("TRI","DFF","TFF","JKFF","SRFF","SRLATCH","LATCH","COUNTER") else widths
        if kind == "MUX":
            data = widths[:2]
        if kind in ("SHL","SHR"):
            data = widths[:1]
        if kind in ("TRI","DFF","TFF","JKFF","SRFF","SRLATCH","LATCH","COUNTER","MUX") and any(w != 1 for w in widths[len(data):]):
            raise ValueError("Control pins require single-bit signals.")
        if kind != "CONCAT" and len(set(data)) != 1:
            raise ValueError("Data input widths must match.")
        expected = 1 if kind in ("EQ","LT") else sum(widths) if kind == "CONCAT" else widths[0]
        width = expected if width is None else width
        if kind == "SLICE":
            if offset < 0 or offset + width > widths[0]:
                raise ValueError("Slice lies outside the input bus.")
        elif kind != "COUNTER" and width != expected:
            raise ValueError("Output width does not match the gate.")
        delay = time_ps(delay)
        if output in self.nets:
            if self.nets[output] != width:
                raise ValueError("Output driver width mismatch.")
        else:
            self.signal(output, width)
        self.gates.append(Gate(kind, inputs, output, delay, offset))
        return output

    def port(self, name, net, direction, *, side=None, position=0.5, number="", clock=False, active_low=False):
        side = side or ("left" if direction == "input" else "right")
        if (not name or net not in self.nets or direction not in ("input","output","inout")
                or side not in ("left","right","top","bottom") or not 0 <= position <= 1
                or any(p.name == name or (number and p.number == number) for p in self.pins)):
            raise ValueError("Choose a unique pin name and number, an existing net and a valid pin position.")
        if direction in ("input","inout") and net not in self.inputs:
            raise ValueError("Expose a stimulus signal as an input or bidirectional pin.")
        pin = Pin(name, net, direction, side, position, number, clock, active_low)
        self.pins.append(pin)
        return pin

    def place_chip(self, chip, instance, connections):
        """Flatten a reusable definition with unique nets and independent sequential state."""
        if not instance or set(connections) != {pin.name for pin in chip.pins}:
            raise ValueError("Map every chip pin to a signal name.")
        if chip.hdl_blocks:
            raise ValueError("Place Verilog modules directly in the design that runs them.")
        draft = self.loads(self.dumps())
        mapping = {}
        for pin in chip.pins:
            target = connections[pin.name]
            width = chip.nets[pin.net]
            if pin.net in mapping and mapping[pin.net] != target:
                raise ValueError("Pins sharing an internal net must share an external net.")
            if target not in draft.nets and pin.direction == "output":
                draft.signal(target, width)
            if draft.nets.get(target) != width:
                raise ValueError(f"Missing or incompatible connection for {pin.name}.")
            mapping[pin.net] = target
        for name, width in chip.nets.items():
            if name in mapping:
                continue
            target = f"{instance}.{name}"
            if name in chip.inputs:
                draft.input(target, width, chip.inputs[name])
            else:
                draft.signal(target, width)
            mapping[name] = target
        for gate in chip.gates:
            draft.gate(gate.kind, [mapping[name] for name in gate.inputs], mapping[gate.output],
                       chip.nets[gate.output], delay=gate.delay, offset=gate.offset)
        self.nets, self.inputs, self.gates = draft.nets, draft.inputs, draft.gates
        return mapping

    def place_ic(self, family, instance, connections):
        gate, sections, supplies = IC_LIBRARY[family.upper().replace("74HC","74")]
        chip = Design(family)
        for section in sections:
            for number in section[:-1]:
                chip.input(str(number))
                chip.port(str(number), str(number), "input", number=str(number))
            output = chip.gate(gate, map(str,section[:-1]), str(section[-1]))
            chip.port(output, output, "output", number=output)
        ports = {str(pin): net for pin, net in connections.items() if int(pin) not in supplies}
        return self.place_chip(chip, instance, ports)

    def dumps(self):
        return json.dumps({"version": 1, **asdict(self)}, indent=2)

    @classmethod
    def loads(cls, source):
        data = json.loads(source)
        if data.get("version") != 1:
            raise ValueError("Unknown digital project version.")
        design = cls(data["name"])
        for name, width in data["nets"].items():
            if name in data["inputs"]:
                design.input(name, width, data["inputs"][name])
            else:
                design.signal(name, width)
        for gate in data["gates"]:
            design.gate(**gate, width=design.nets[gate["output"]])
        for pin in data["pins"]:
            design.port(**pin)
        design.positions = data.get("positions", {})
        design.hdl_blocks = data.get("hdl_blocks", [])
        for at, name, value in data.get("stimulus", []):
            design.schedule(name, at, value)
        return design

    def schedule(self, name, at, value, *, radix=2):
        if name not in self.inputs:
            raise ValueError("Choose a controllable input signal.")
        self.stimulus.append([time_ps(at), name, bits(value, self.nets[name], radix)])

    def save(self, path):
        from tempfile import NamedTemporaryFile
        path = Path(path)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary.write(self.dumps().encode("utf-8"))
        scratch = Path(temporary.name)
        try:
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        return cls.loads(Path(path).read_text(encoding="utf-8-sig"))

    def issues(self):
        driven = set(self.inputs) | {gate.output for gate in self.gates}
        for block in self.hdl_blocks:
            driven.update(block["connections"][pin["name"]] for pin in block["pins"]
                          if pin["direction"] != "input")
        return [f"{name} has no driver." for name in self.nets if name not in driven]

    def truth_table(self, outputs, *, max_input_bits=12, inputs=None):
        if any(gate.kind in STORAGE_GATES for gate in self.gates):
            raise ValueError("Use a timed testbench for sequential circuits.")
        inputs = tuple(self.inputs if inputs is None else inputs)
        if len(set(inputs)) != len(inputs) or any(name not in self.inputs for name in inputs):
            raise ValueError("Truth table inputs must be distinct driveable signals.")
        if sum(self.nets[name] for name in inputs) > max_input_bits:
            raise ValueError("Too many input combinations for a truth table.")
        for row in product(*(range(1 << self.nets[name]) for name in inputs)):
            simulation = Simulator(self)
            for name, value in zip(inputs, row):
                simulation.set(name, value)
            simulation.run()
            yield dict(zip(inputs, row)), {name: simulation.values[name] for name in outputs}


def _resolve(drivers, width):
    result = []
    for index in range(width):
        active = {vector[index] for vector in drivers if vector[index] != "z"}
        result.append(next(iter(active)) if len(active) == 1 else "x" if active else "z")
    return "".join(result)


def _invert(value):
    return value.translate(str.maketrans("01z", "10x"))


def _sr(values, state):
    return {("0","0"): state, ("1","0"): "1", ("0","1"): "0"}.get(tuple(values), "x")


def _evaluate(gate, values, width, previous, state):
    kind = gate.kind
    if kind in ("DFF","TFF","JKFF","SRFF","COUNTER"):
        clock, reset = values[-2:]
        if reset == "1":
            return "0" * width
        if reset != "0":
            return "x" * width
        if previous[-2] != "0" or clock != "1":
            return state
        data = values[0].replace("z","x")
        if kind == "DFF":
            return data
        if kind == "SRFF":
            return _sr(values[:2], state)
        if kind == "JKFF":
            return {("0","0"): state, ("1","0"): "1", ("0","1"): "0",
                    ("1","1"): _invert(state)}.get(tuple(values[:2]), "x")
        if data == "0":
            return state
        if kind == "TFF":
            return _invert(state) if data == "1" else "x"
        return bits((int(state, 2) + 1) % (1 << width), width) if data == "1" and set(state) <= set("01") else "x" * width
    if kind == "SRLATCH":
        return _sr(values, state)
    if kind == "LATCH":
        return values[0].replace("z","x") if values[1] == "1" else state if values[1] == "0" else "x" * width
    if kind == "TRI":
        return values[0] if values[1] == "1" else "z" * width if values[1] == "0" else "x" * width
    if kind == "MUX":
        a, b, select = values
        if select in "01":
            return (a, b)[int(select)]
        return "".join(x if x == y else "x" for x,y in zip(a,b))
    if kind == "CONCAT":
        return "".join(values)
    if kind == "SLICE":
        stop = len(values[0]) - gate.offset
        return values[0][stop-width:stop]
    if kind == "BUF":
        return values[0]
    if kind == "NOT":
        return _invert(values[0])
    if kind in ("AND","NAND","OR","NOR","XOR","XNOR"):
        result = []
        for a,b in zip(*values):
            if kind in ("AND","NAND"):
                result.append("0" if "0" in (a,b) else "1" if a == b == "1" else "x")
            elif kind in ("OR","NOR"):
                result.append("1" if "1" in (a,b) else "0" if a == b == "0" else "x")
            else:
                result.append(str(int(a != b)) if a in "01" and b in "01" else "x")
        vector = "".join(result)
        return _invert(vector) if kind in ("NAND","NOR","XNOR") else vector
    if any(not set(value) <= set("01") for value in values):
        return "x" * width
    a, b = (int(v, 2) for v in values)
    import operator
    operations = {"ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul,
                  "DIV": operator.floordiv, "LT": operator.lt, "EQ": operator.eq,
                  "SHR": operator.rshift, "SHL": operator.lshift}
    if kind == "DIV" and not b:
        return "x" * width
    if kind in ("SHL","SHR") and b >= width:
        return "0" * width
    return bits(int(operations[kind](a,b)) % (1 << width), width)


class Simulator:
    """Deterministic four-state event simulator with timestamp batching."""

    def __init__(self, design):
        from collections import defaultdict
        if design.hdl_blocks:
            raise ValueError("Run designs containing Verilog with circuitbench.hdl.run_design().")
        self.design = Design.loads(design.dumps())
        self.time = 0
        self.values = {name: "z" * width for name,width in design.nets.items()}
        self.history = []
        self._drivers = defaultdict(dict)
        self._listeners = defaultdict(set)
        self._queue = []
        self._seq = 0
        self._previous = {}
        self._state = {}
        for index, gate in enumerate(self.design.gates):
            for name in gate.inputs:
                self._listeners[name].add(index)
            self._previous[index] = ("x",) * len(gate.inputs)
            self._state[index] = "x" * design.nets[gate.output]
        for name,value in design.inputs.items():
            self.set(name, value)
        for at,name,value in design.stimulus:
            self.set(name, value, at=at)
        self._settle(set(range(len(self.design.gates))), 10000)

    def _push(self, at, name, driver, value):
        self._seq += 1
        heapq.heappush(self._queue, (at, self._seq, name, driver, value))

    def set(self, name, value, *, at=None, radix=2):
        if name not in self.design.inputs:
            raise ValueError("Choose a controllable input signal.")
        at = self.time if at is None else time_ps(at)
        if at < self.time:
            raise ValueError("Cannot schedule stimulus in the past.")
        self._push(at, name, "input", bits(value, self.design.nets[name], radix))

    def _settle(self, dirty, limit):
        events = 0
        while dirty or (self._queue and self._queue[0][0] == self.time):
            changed = set()
            while self._queue and self._queue[0][0] == self.time:
                _, _, name, driver, value = heapq.heappop(self._queue)
                self._drivers[name][driver] = value
                changed.add(name)
                events += 1
            for name in sorted(changed):
                value = _resolve(self._drivers[name].values(), self.design.nets[name])
                if value != self.values[name]:
                    self.values[name] = value
                    self.history.append((self.time, name, value))
                    dirty.update(self._listeners[name])
            for index in sorted(dirty):
                gate = self.design.gates[index]
                inputs = tuple(self.values[name] for name in gate.inputs)
                value = _evaluate(gate, inputs, self.design.nets[gate.output],
                                  self._previous[index], self._state[index])
                self._previous[index], self._state[index] = inputs, value
                self._push(self.time + gate.delay, gate.output, index, value)
                events += 1
            dirty.clear()
            if events > limit:
                raise ValueError("Event limit exceeded. Check feedback loops or reduce the run length.")
        return events

    def step(self, *, event_limit=10000):
        if not self._queue:
            return 0
        self.time = self._queue[0][0]
        return self._settle(set(), event_limit)

    def run(self, until=None, *, event_limit=100000):
        stop = None if until is None else time_ps(until)
        if stop is not None and stop < self.time:
            raise ValueError("End time precedes the current simulation time.")
        events = 0
        while self._queue and (stop is None or self._queue[0][0] <= stop):
            events += self.step(event_limit=max(0, event_limit-events))
        if stop is not None:
            self.time = stop
        return dict(self.values)

    def drive_clock(self, name, period, until, *, duty=0.5, start=None):
        for at,value in clock(period, until, duty=duty, start=self.time if start is None else start):
            self.set(name, value, at=at)

    def drive_sequence(self, name, sequence, *, radix=2):
        for at,value in sequence:
            self.set(name, value, at=at, radix=radix)

    def testbench(self, checks):
        failures = []
        for at, expected in sorted(checks, key=lambda item: time_ps(item[0])):
            self.run(at)
            for name, value in expected.items():
                target = bits(value, self.design.nets[name])
                if self.values[name] != target:
                    failures.append((self.time, name, target, self.values[name]))
        return failures

    def export_vcd(self, path):
        labels = {name: f"s{i}" for i,name in enumerate(self.design.nets)}
        lines = ["$timescale 1ps $end", "$scope module circuit $end"]
        lines.extend(f"$var wire {width} {labels[name]} \\{name.replace(' ','_')} $end"
                     for name,width in self.design.nets.items())
        lines.extend(("$upscope $end", "$enddefinitions $end", "#0", "$dumpvars"))
        lines.extend(f"b{'z'*width} {labels[name]}" for name,width in self.design.nets.items())
        lines.append("$end")
        previous = None
        for at,name,value in self.history:
            if previous != at:
                lines.append(f"#{at}")
                previous = at
            lines.append(f"b{value} {labels[name]}")
        Path(path).write_text("\n".join(lines)+"\n", encoding="utf-8")



def boolean(design, expression, output):
    """Build a one-bit or bitwise network from names, 0/1, ~, &, | and ^."""
    import ast

    draft = Design.loads(design.dumps())
    parsed = ast.parse(expression,mode="eval")

    def wire():
        index = len(draft.nets)
        while f"{output}.term{index}" in draft.nets:
            index += 1
        return f"{output}.term{index}"

    def compile_node(node):
        if isinstance(node,ast.Name) and node.id in draft.nets:
            return node.id
        if isinstance(node,ast.Constant) and type(node.value) is int and node.value in (0,1):
            return draft.input(wire(),value=node.value)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Invert):
            return draft.gate("NOT",[compile_node(node.operand)],wire())
        operators = {ast.BitAnd:"AND",ast.BitOr:"OR",ast.BitXor:"XOR"}
        if isinstance(node,ast.BinOp) and type(node.op) in operators:
            return draft.gate(operators[type(node.op)],
                              [compile_node(node.left),compile_node(node.right)],wire())
        raise ValueError("Use existing signal names, 0, 1, ~, &, | or ^.")

    root = compile_node(parsed.body)
    draft.gate("BUF",[root],output)
    design.nets,design.inputs,design.gates = draft.nets,draft.inputs,draft.gates
    return output
