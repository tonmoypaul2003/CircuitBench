"""Versioned schematic, connectivity compiler and SPICE export."""
from collections import Counter
from hashlib import sha256
from dataclasses import asdict, dataclass, field
from dataclasses import replace
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from .connectivity import connectivity, marker_node, normalized_label, on_wire, port_groups, shared_port_pins
from .electrical import ElectricalSnapshot, capture
from .plot_math import resolve_design, design_scalar
from .qucs_library import PARAMETERS
from .spice_library import MODEL_PORTS, model_statement, validate_subcircuit


SYMBOLS = {
    "R": ("Resistor", "1k"), "C": ("Capacitor", "1u"), "L": ("Inductor", "1m"),
    "V": ("Voltage source", "DC 5"), "I": ("Current source", "DC 1m"),
    "D": ("Diode", "DDEFAULT"), "G": ("Ground", ""), "N": ("Net label", "out"),
    "X": ("SPICE subcircuit", ""),
    "Q": ("Bipolar transistor", ""), "M": ("MOSFET", ""), "J": ("JFET", ""),
    "S": ("Voltage-controlled switch", ""),
}
COMPONENT_SYMBOLS = SYMBOLS | {
    "DL": ("Digital block", "AND"),
    "E": ("Voltage-controlled voltage", "1"), "U": ("Voltage-controlled current", "1m"),
    "F": ("Current-controlled current", "V1 1"), "H": ("Current-controlled voltage", "V1 1"),
    "B": ("Behavioral source", "V=0"),
    "Y": ("XSPICE two-input logic gate", "AND 5 1 3 1n"),
    "Z": ("XSPICE inverter", "5 1 3 1n"),
}
GENERIC_MODELS = {
    "GENERIC_NPN": ("NPN", {"IS": "1e-14", "BF": "100"}),
    "GENERIC_PNP": ("PNP", {"IS": "1e-14", "BF": "100"}),
    "GENERIC_NMOS": ("NMOS", {"LEVEL": "1", "VTO": "1", "KP": "1m"}),
    "GENERIC_PMOS": ("PMOS", {"LEVEL": "1", "VTO": "-1", "KP": "1m"}),
    "GENERIC_NJFET": ("NJF", {"VTO": "-2", "BETA": "1m"}),
    "GENERIC_PJFET": ("PJF", {"VTO": "2", "BETA": "1m"}),
    "GENERIC_SWITCH": ("SW", {"VT": "1", "VH": "0.1", "RON": "1", "ROFF": "1g"}),
}
MODELED_SYMBOLS = frozenset("QMJS")
TRANSISTOR_PINS = ((1, -2), (-2, 0), (1, 2))
SWITCH_PINS = ((-2, -1), (2, -1), (-1, 2), (1, 2))
SUFFIXES = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3,
            "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "": 1}
WAVE_FIELDS = {
    "SIN": ("Offset", "Amplitude", "Frequency (Hz)", "Delay (s)", "Damping (1/s)", "Phase (°)"),
    "PULSE": ("Low", "High", "Delay (s)", "Rise (s)", "Fall (s)", "Width (s)", "Period (s)"),
    "EXP": ("Initial", "Pulsed", "Rise delay (s)", "Rise time constant (s)",
            "Fall delay (s)", "Fall time constant (s)"),
    "PWL": ("Time/value pairs",),
}
SOURCE_DEFAULTS = {"DC": "DC 5", "AC": "DC 0 AC 1 0", "SIN": "SIN 0 1 1k 0 0 0",
                   "PULSE": "PULSE 0 1 0 1u 1u 500u 1m",
                   "EXP": "EXP 0 1 0 100u 1m 100u", "PWL": "PWL 0 0 1m 1 2m 0"}


def validate_plot_layouts(layouts):
    def finite(value):
        return type(value) in (int, float) and math.isfinite(value)

    def pair(value):
        return isinstance(value, (tuple, list)) and len(value) == 2 and all(map(finite, value))

    def strings(value):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)

    def color(value):
        return isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value)

    if not isinstance(layouts, dict):
        raise ValueError("Invalid saved plot layouts")
    for layout in layouts.values():
        if (not isinstance(layout, dict) or layout.get("tiles") not in (0, 1)
                or not strings(layout.get("expressions", [])) or not isinstance(layout.get("states"), list)
                or not 1 <= len(layout["states"]) <= 12):
            raise ValueError("Invalid saved plot page")
        for w in layout["states"]:
            if (not isinstance(w, dict) or not strings(w.get("columns"))
                    or not all(isinstance(w.get(k), str) for k in ("title","x","x_label","y_label"))
                    or w.get("x_scale") not in ("Automatic","Logarithmic","Linear")
                    or not all(type(w.get(k)) is bool for k in ("cursor","grid"))
                    or not all(type(w.get(k)) is int for k in ("presentation","tick_count","tick_precision","zoom"))
                    or not 2 <= w["tick_count"] <= 25 or not 0 <= w["tick_precision"] <= 16
                    or w["presentation"] not in (0,1,2) or not 25 <= w["zoom"] <= 800
                    or not isinstance(w.get("expression_guides",{}),dict)
                    or any(not isinstance(label,str) or len(label)>75
                           or not isinstance(entry,(list,tuple)) or len(entry)!=2
                           or entry[0] not in ("vline","hline","point")
                           or not isinstance(entry[1],(list,tuple)) or not entry[1]
                           or len(entry[1])>2 or (entry[0]=="point" and len(entry[1])!=2)
                           or not all(finite(value) for value in entry[1])
                           for label,entry in w.get("expression_guides",{}).items())
                    or type(w.get("cursor_step",1)) is not int or not 1<=w.get("cursor_step",1)<=10000
                    or w.get("keyboard_cursor","Live") not in ("Live","A","B")
                    or not pair(w.get("origin"))
                    or any(k not in w or (w[k] is not None and not color(w[k])) for k in ("grid_color","background"))
                    or any(k not in w or (w[k] is not None and not (pair(w[k]) and w[k][0]<w[k][1]))
                           for k in ("x_limits","y_limits"))
                    or not isinstance(w.get("colors"), dict) or not all(map(color,w["colors"].values()))
                    or not isinstance(w.get("styles"), dict)
                    or any(not isinstance(v,(tuple,list)) or len(v)!=2 or v[0] not in ("Solid","Dashed","Dotted","Dash-dot")
                           or not finite(v[1]) or not 0<v[1]<=30 for v in w["styles"].values())):
                raise ValueError("Invalid saved subplot settings")


def number(token):
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf])?",
                         token, re.I | re.ASCII)
    if not match:
        raise ValueError(f"Invalid SPICE number {token!r}")
    value = float(match[1]) * SUFFIXES[(match[2] or "").lower()]
    if not math.isfinite(value):
        raise ValueError(f"Nonfinite SPICE number {token!r}")
    return value


PORT_SIDES = ("Left", "Right", "Top", "Bottom")


def symbol_geometry(sides):
    counts = Counter(sides)
    width = max(2, counts["Top"], counts["Bottom"])
    height = max(2, counts["Left"], counts["Right"])
    used = Counter()
    offsets = []
    for side in sides:
        offset = 2*used[side]-counts[side]+1
        used[side] += 1
        offsets.append({"Left": (-width-1, offset), "Right": (width+1, offset),
                        "Top": (offset, -height-1), "Bottom": (offset, height+1)}[side])
    return width, height, offsets



def valid_annotation_style(style):
    if not valid_label_style(style):
        return False
    kind = style.get("engineering")
    if kind is None:
        return True
    span = style.get("span")
    return (kind in ("current", "resistance", "voltage", "stage", "math")
            and isinstance(span, list) and len(span) == 2
            and all(type(n) is int and abs(n) <= 100 for n in span)
            and (kind == "math" or any(span)) and (kind != "stage" or all(span)))


def valid_label_style(style):
    if not isinstance(style,dict):
        return False
    parameters = style.get("hidden_parameters",[])
    parameter_offsets = style.get("parameter_offsets",{})
    if (not isinstance(parameters,list) or not all(isinstance(key,str) for key in parameters)
            or not isinstance(parameter_offsets,dict)):
        return False
    offsets = [style[k] for k in ("offset","name_offset","value_offset") if k in style]
    offsets.extend(parameter_offsets.values())
    return (type(style.get("size",12)) is int and 6<=style.get("size",12)<=48
            and all(isinstance(offset,list) and len(offset)==2
                    and all(type(v) in (int,float) and math.isfinite(v) for v in offset)
                    for offset in offsets)
            and all(k not in style or isinstance(style[k],str) and re.fullmatch(r"#[0-9a-fA-F]{6}",style[k])
                    for k in ("color","point_color","symbol_color"))
            and all(k not in style or type(style[k]) is bool for k in ("name","value","fill","bold","italic","mirror"))
            and type(style.get("rotation",0)) is int and 0<=style.get("rotation",0)<=3)

@dataclass
class Part:
    ref: str
    kind: str
    x: int
    y: int
    value: str
    rotation: int = 0
    port_names: list[str] = field(default_factory=list)
    legacy_pin_layout: bool = False
    opamp_symbol: bool = False
    port_sides: list[str] = field(default_factory=list)
    label_style: dict = field(default_factory=dict)
    digital: dict = field(default_factory=dict)

    box_size: tuple[int, int] | None = None

    def default_box_geometry(self):
        if self.port_sides:
            return symbol_geometry(self.port_sides)
        ports = self.box_offsets()
        return 2, max((abs(y) for _, y in ports), default=1) + 1, ports

    def box_geometry(self):
        width, height, ports = self.default_box_geometry()
        if self.box_size is None:
            return width, height, ports
        new_width = max(width, self.box_size[0])
        new_height = max(height, self.box_size[1])
        return new_width, new_height, [
            (x + (new_width-width)*(1 if x > 0 else -1) if abs(x)==width+1 else x,
             y + (new_height-height)*(1 if y > 0 else -1) if abs(y)==height+1 else y)
            for x, y in ports
        ]

    def is_op07(self):
        return self.kind == "X" and self.value == "OP07" and self.port_names == ["3", "2", "7", "4", "6"]

    def pins(self):
        if self.kind == "X" and not self.opamp_symbol:
            offsets = self.box_geometry()[2]
        elif self.port_sides:
            offsets = symbol_geometry(self.port_sides)[2]
        elif self.opamp_symbol:
            offsets = ((-3, -1), (-3, 1), (0, -3), (0, 3), (3, 0))
        elif self.kind == "DL":
            offsets = ((-3,0),(3,0)) if self.value in ("NOT","BUF") else ((-3,-1),(-3,1),(3,0))
        elif self.kind == "X" or self.legacy_pin_layout:
            offsets = self.box_offsets()
        elif self.kind=="Y":
            offsets = ((-2,-1),(-2,1),(2,0))
        elif self.kind in ("E","U"):
            offsets = SWITCH_PINS
        elif self.kind in MODELED_SYMBOLS:
            offsets = self.device_offsets()
        else:
            offsets = ((0, 0),) if self.kind in "GN" else ((-2, 0), (2, 0))
        result = []
        for x, y in offsets:
            for _ in range(self.rotation % 4):
                x, y = -y, x
            result.append((self.x + x, self.y + y))
        return result

    def device_offsets(self):
        if self.kind == "S":
            return SWITCH_PINS
        if self.kind == "M" and len(self.port_names) == 4:
            return (*TRANSISTOR_PINS, (3, 0))
        return TRANSISTOR_PINS

    def box_offsets(self):
        split = (len(self.port_names)+1)//2
        return [(-3, 2*i-split+1) for i in range(split)] + [
            (3, 2*i-(len(self.port_names)-split)+1) for i in range(len(self.port_names)-split)]


@dataclass
class Profile:
    mode: str = "OP"
    step: str = "10u"
    stop: str = "5m"
    start: str = "0"
    start_hz: str = "10"
    stop_hz: str = "100k"
    points: int = 50
    sweep_source: str = "V1"
    sweep_start: str = "0"
    sweep_stop: str = "10"
    sweep_step: str = "1"
    input_node: str = "in"
    output_node: str = "out"
    fourier_hz: str = "1k"

    def frequency_range(self):
        if not 0<number(self.start_hz)<number(self.stop_hz) or not 1<=self.points<=10000:
            raise ValueError("Use increasing positive frequencies and 1–10000 points per decade")
        return f"dec {self.points} {self.start_hz} {self.stop_hz}"

    def directive(self):
        if self.mode == "OP":
            return ".op"
        if self.mode == "DC":
            source = self.sweep_source.upper()
            if not re.fullmatch(r"[VI][A-Z0-9_]+", source, re.ASCII):
                raise ValueError("DC sweep needs a voltage or current source reference")
            start, stop, step = map(number, (self.sweep_start, self.sweep_stop, self.sweep_step))
            if not step or not 0 < (stop-start)/step <= 100000:
                raise ValueError("DC sweep step must reach the stop value within 100000 steps")
            return f".dc {source} {self.sweep_start} {self.sweep_stop} {self.sweep_step}"
        if self.mode in ("TRAN","FOURIER"):
            if not 0 < number(self.step) <= number(self.stop):
                raise ValueError("Transient step must be positive and no greater than stop time")
            if not 0 <= number(self.start) < number(self.stop):
                raise ValueError("Transient start must be nonnegative and below stop time")
            if self.mode=="FOURIER":
                if number(self.fourier_hz)<=0 or number(self.stop)-number(self.start)<1/number(self.fourier_hz):
                    raise ValueError("Fourier analysis needs a positive frequency and at least one period.")
                self.node(self.output_node)
            return f".tran {self.step} {self.stop} {self.start} {self.step}"
        if self.mode == "AC":
            return f".ac {self.frequency_range()}"
        if self.mode=="NOISE":
            if not re.fullmatch(r"[VI][A-Z0-9_]+",self.sweep_source,re.ASCII|re.I):
                raise ValueError("Noise needs an input voltage or current source reference.")
            return f".noise v({self.node(self.output_node)}) {self.sweep_source} {self.frequency_range()}"
        if self.mode=="PZ":
            return f".pz {self.node(self.input_node)} 0 {self.node(self.output_node)} 0 vol pz"
        if self.mode=="TF":
            if not re.fullmatch(r"[VI][A-Z0-9_]+",self.sweep_source,re.ASCII|re.I):
                raise ValueError("Select an independent input source.")
            return f".tf v({self.node(self.output_node)}) {self.sweep_source}"
        if self.mode=="SENS":
            return f".sens v({self.node(self.output_node)})"
        if self.mode=="DISTO":
            return f".disto {self.frequency_range()}"
        raise ValueError(f"Unknown analysis {self.mode}")

    @staticmethod
    def node(name):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_+-]*",name,re.ASCII):
            raise ValueError("Enter an existing circuit node name.")
        return name


def schematic_bounds(project):
    """Grid bounds of symbols, routed wires and junctions."""
    points = [point for wire in project.wires for point in wire]
    points.extend(project.junctions)
    for note in project.annotations:
        x, y = note[:2]
        points.append((x,y))
        if len(note) > 3 and note[3].get("engineering"):
            dx, dy = note[3]["span"]
            points.append((x+dx, y+dy))
    for part in project.parts:
        points.extend(part.pins())
        if part.kind == "X" and not part.opamp_symbol:
            half_width, half_height, _ = part.box_geometry()
            if part.rotation % 2:
                half_width, half_height = half_height, half_width
        elif part.port_sides:
            half_width, half_height, _ = symbol_geometry(part.port_sides)
            if part.rotation % 2:
                half_width, half_height = half_height, half_width
        else:
            half_width = half_height = 1
        points.extend(((part.x-half_width, part.y-half_height),
                       (part.x+half_width, part.y+half_height)))
    if not points:
        return None
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def center_generated_schematic(project):
    bounds = schematic_bounds(project)
    if bounds is None:
        return
    left, top, right, bottom = bounds
    dx, dy = -(left+right)//2, -(top+bottom)//2
    for part in project.parts:
        part.x += dx
        part.y += dy
    project.wires = [((a[0]+dx,a[1]+dy),(b[0]+dx,b[1]+dy)) for a,b in project.wires]
    project.junctions = [(x+dx,y+dy) for x,y in project.junctions]


@dataclass
class Project:
    parts: list[Part] = field(default_factory=list)
    wires: list[tuple] = field(default_factory=list)
    junctions: list[tuple] = field(default_factory=list)
    profiles: dict[str, Profile] = field(default_factory=lambda: {
        "Operating point": Profile(), "AC sweep": Profile("AC"), "Transient": Profile("TRAN")})
    active: str = "Operating point"
    diode_models: dict[str, tuple[str, str]] = field(
        default_factory=lambda: {"DDEFAULT": ("1e-14", "1")})
    qucs_models: dict[str, dict[str, str]] = field(default_factory=dict)
    subcircuits: dict[str, dict] = field(default_factory=dict)
    device_models: dict[str, dict] = field(default_factory=lambda: {
        name: {"type": family, "parameters": parameters.copy(), "flags": []}
        for name, (family, parameters) in GENERIC_MODELS.items()})
    markers: list[dict] = field(default_factory=list)
    voltage_labels: dict[str, dict] = field(default_factory=dict)
    element_colors: dict = field(default_factory=dict)
    node_display_names: dict = field(default_factory=dict)
    annotations: list = field(default_factory=list)
    design_variables: dict = field(default_factory=dict)
    simulation_options: dict = field(default_factory=dict)
    instance_variables: dict = field(default_factory=dict)
    analysis_plan: dict = field(default_factory=dict)
    run_measurements: list = field(default_factory=list)
    plot_layouts: dict = field(default_factory=dict)
    digital_models: dict = field(default_factory=dict)
    subcircuit_design: dict | None = None

    def register_qucs_diode(self, entry):
        stem = "QUCS_" + re.sub(r"[^A-Z0-9_]", "_", entry.name.upper())[:80]
        name = stem
        index = 2
        while name in self.diode_models or name in self.device_models or (name in self.qucs_models
                                            and self.qucs_models[name] != entry.parameters):
            name = f"{stem}_{index}"
            index += 1
        qucs_diode_model(name, entry.parameters)
        self.qucs_models[name] = entry.parameters.copy()
        return name

    def add(self, kind, point):
        used = {part.ref for part in self.parts}
        index = 1
        while f"{kind}{index}" in used:
            index += 1
        self.parts.append(Part(f"{kind}{index}", kind, *point, COMPONENT_SYMBOLS[kind][1]))

    def add_profile(self, name, mode, copy_active=False):
        name = name.strip()
        if not name or any(name.casefold() == key.casefold() for key in self.profiles):
            raise ValueError("Enter a unique profile name")
        profile = replace(self.profiles[self.active]) if copy_active else Profile(mode)
        profile.directive()
        self.profiles[name] = profile
        self.active = name

    def remove_active_profile(self):
        if len(self.profiles) == 1:
            raise ValueError("Keep at least one simulation profile")
        self.plot_layouts.pop(self.active, None)
        del self.profiles[self.active]
        self.active = next(iter(self.profiles))

    def dump(self, *, include_label_styles=True):
        data = asdict(self)
        for profile in data["profiles"].values():
            for key,default in (("input_node","in"),("output_node","out"),("fourier_hz","1k")):
                if profile[key]==default:
                    profile.pop(key)
        for part in data["parts"]:
            for option in ("opamp_symbol", "port_sides", "digital", "box_size"):
                if not part[option]:
                    del part[option]
        for part in data["parts"]:
            if not include_label_styles or not part["label_style"]:
                part.pop("label_style")
        if not include_label_styles:
            data.pop("node_display_names",None)
            data["annotations"] = [note[:3] for note in data["annotations"]]
            for marker in data["markers"]:
                marker.pop("label_style",None)
                marker.pop("name",None)
        if not include_label_styles or not self.plot_layouts:
            del data["plot_layouts"]
        for key in ("annotations","analysis_plan","element_colors","design_variables","simulation_options","instance_variables","run_measurements","node_display_names","digital_models"):
            if not data.get(key):
                data.pop(key,None)
        if self.subcircuit_design is None:
            del data["subcircuit_design"]
        if not include_label_styles or not self.voltage_labels:
            del data["voltage_labels"]
        return json.dumps({"version": 2, **data}, indent=2)

    @classmethod
    def load(cls, source, *, _depth=0):
        if _depth > 8:
            raise ValueError("Subcircuits can be nested up to eight levels.")
        data = json.loads(source)
        version = data.pop("version", None)
        if version not in (1, 2):
            raise ValueError("Unsupported project version")
        data["parts"] = [Part(**entry) for entry in data["parts"]]
        data["wires"] = [tuple(map(tuple, wire)) for wire in data["wires"]]
        data["junctions"] = list(map(tuple, data["junctions"]))
        data["profiles"] = {key: Profile(**value) for key, value in data["profiles"].items()}
        project = cls(**data)
        resolve_design(project.design_variables,number)
        if not isinstance(project.instance_variables,dict):
            raise ValueError("Invalid instance overrides")
        if (project.active not in project.profiles
                or any(p.kind not in COMPONENT_SYMBOLS or type(p.x) is not int or type(p.y) is not int
                       or type(p.rotation) is not int or not isinstance(p.value, str)
                       or type(p.legacy_pin_layout) is not bool
                       or type(p.opamp_symbol) is not bool or (p.opamp_symbol and not p.is_op07())
                       or (p.box_size is not None and (
                           p.kind != "X" or p.opamp_symbol or not isinstance(p.box_size, (list, tuple))
                           or len(p.box_size) != 2 or any(type(size) is not int or size < 1 for size in p.box_size)))
                       or not valid_label_style(p.label_style)
                       or not isinstance(p.digital, dict)
                       or not isinstance(p.port_sides, list)
                       or (p.port_sides and (p.kind not in ("X","DL") or p.opamp_symbol
                           or len(p.port_sides) != len(p.port_names)
                           or any(side not in PORT_SIDES for side in p.port_sides)))
                       or (p.legacy_pin_layout and p.kind not in MODELED_SYMBOLS)
                       or not isinstance(p.ref, str) for p in project.parts)
                or any(len(wire) != 2 or wire[0] == wire[1] for wire in project.wires)
                or any(len(point) != 2 or any(type(axis) is not int for axis in point)
                       for point in [*project.junctions, *(p for w in project.wires for p in w)])):
            raise ValueError("Invalid project geometry, active profile, or symbol")
        if not isinstance(project.annotations,list) or any(
                not isinstance(note,list) or len(note) not in (3,4) or type(note[0]) is not int or type(note[1]) is not int
                or not isinstance(note[2],str) or (len(note)==4 and not valid_annotation_style(note[3])) for note in project.annotations):
            raise ValueError("Invalid schematic text annotation")
        if (not isinstance(project.run_measurements,list) or len(project.run_measurements)>32
                or any(not isinstance(row,list) or len(row) not in (5, 7)
                       or any(not isinstance(cell,str) or len(cell)>100 for cell in row)
                       for row in project.run_measurements)):
            raise ValueError("Invalid saved run measurements")
        plan = project.analysis_plan
        if not isinstance(plan,dict) or (plan and (
                not isinstance(plan.get("enabled"),list) or not all(isinstance(n,str) for n in plan["enabled"])
                or (plan.get("parametric") and (not isinstance(plan.get("values"),list)
                    or not 1<=len(plan["values"])<=64 or not all(isinstance(v,str) for v in plan["values"])
                    or not all(isinstance(plan.get(k),str) for k in ("ref","profile")))))):
            raise ValueError("Invalid analysis setup")
        if not isinstance(project.element_colors,dict) or any(
                not isinstance(v,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",v)
                for v in project.element_colors.values()):
            raise ValueError("Invalid schematic item color")
        validate_plot_layouts(project.plot_layouts)
        for profile in project.profiles.values():
            profile.directive()
        for name, (current, emission) in project.diode_models.items():
            diode_model(name, current, emission)
        for name, parameters in project.qucs_models.items():
            qucs_diode_model(name, parameters)
        for name, model in project.subcircuits.items():
            if "source" in model:
                if set(model) != {"source", "ports", "sides"}:
                    raise ValueError(f"{name}: invalid schematic subcircuit")
                source_project = cls.load(json.dumps(model["source"]), _depth=_depth+1)
                design = validate_design(source_project)
                if (name, model["ports"], model["sides"]) != (
                        design["name"], [p["name"] for p in design["ports"]],
                        [p["side"] for p in design["ports"]]):
                    raise ValueError(f"{name}: subcircuit ports do not match its source")
            else:
                validate_subcircuit(name, model["ports"], model["body"], number, model.get("parameters"))
        if project.subcircuit_design is not None:
            validate_design(project, check_nets=False)
        for name, model in project.device_models.items():
            if name in project.diode_models or name in project.qucs_models:
                raise ValueError(f"Duplicate model name: {name}")
            model_statement(name, model, number)
        for part in project.parts:
            if part.kind == "X" and (part.port_names != project.subcircuits.get(part.value,{}).get("ports")
                                     or part.port_sides != project.subcircuits[part.value].get("sides", [])):
                raise ValueError(f"{part.ref}: subcircuit port order changed")
            if part.kind in "QMJS":
                model = project.device_models.get(part.value.upper())
                if not model or (part.kind, tuple(part.port_names)) != MODEL_PORTS[model["type"]]:
                    raise ValueError(f"{part.ref}: device model or port order changed")
        if not isinstance(project.node_display_names,dict) or any(
                not isinstance(name,str) or len(name)>80 for name in project.node_display_names.values()):
            raise ValueError("Invalid reading display name")
        for marker in project.markers:
            if not isinstance(marker.get("name",""),str) or len(marker.get("name",""))>120:
                raise ValueError("Invalid marker name")
            if not valid_label_style(marker.get("label_style",{})):
                raise ValueError("Invalid marker label style")
            if marker.get("kind") == "I":
                if not isinstance(marker.get("ref"), str) or type(marker.get("pin")) is not int:
                    raise ValueError("Invalid current marker")
                continue
            points = marker.get("points", [])
            if (marker.get("kind") not in ("V", "VD")
                    or len(points) != (2 if marker["kind"] == "VD" else 1)
                    or any(len(p) != 2 or any(type(v) is not int for v in p) for p in points)):
                raise ValueError("Invalid voltage marker")
        if not isinstance(project.voltage_labels, dict) or any(
                not isinstance(style, dict)
                or style.keys() != {"color", "size", "x", "y"}
                or (style["color"] is not None and (not isinstance(style["color"], str)
                    or not re.fullmatch(r"#[0-9a-fA-F]{6}", style["color"])))
                or type(style["size"]) is not int or not 8 <= style["size"] <= 48
                or any(type(style[axis]) is not int or not -500 <= style[axis] <= 500 for axis in ("x", "y"))
                for style in project.voltage_labels.values()):
            raise ValueError("Invalid voltage label appearance")
        if version == 1:
            project.preserve_connected_legacy_pins()
        return project

    def preserve_connected_legacy_pins(self):
        devices = [part for part in self.parts if part.kind in MODELED_SYMBOLS]
        if not devices:
            return
        for part in devices:
            part.legacy_pin_layout = True
        occupied = Counter(pin for part in self.parts for pin in part.pins())
        anchors = set(self.junctions)
        anchors.update(tuple(point) for marker in self.markers if marker["kind"] != "I"
                       for point in marker["points"])
        for part in devices:
            old_pins = part.pins()
            occupied.subtract(old_pins)
            part.legacy_pin_layout = False
            if any(occupied[point] or point in anchors or any(on_wire(point, wire) for wire in self.wires)
                   for point in (*old_pins, *part.pins())):
                part.legacy_pin_layout = True
            occupied.update(part.pins())

    def save(self, path):
        path = Path(path)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            try:
                file.write(self.dump())
                file.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)


def source_tokens(value):
    return value.replace("(", " ").replace(")", " ").replace(",", " ").split()


def source_value(value):
    tokens = source_tokens(value)
    if not tokens:
        raise ValueError("Source value is empty")
    if len(tokens) == 1:
        number(tokens[0])
        return "DC " + tokens[0]
    index, clauses = 0, []
    for clause in ("DC", "AC"):
        if index < len(tokens) and tokens[index].upper() == clause:
            first = index
            index += 1
            value = number(tokens[index] if index < len(tokens) else "")
            index += 1
            if clause == "AC" and value < 0:
                raise ValueError("AC magnitude must be nonnegative")
            if clause == "AC" and index < len(tokens) and tokens[index].upper() not in WAVE_FIELDS:
                number(tokens[index])
                index += 1
            clauses.append(" ".join(tokens[first:index]))
    if index < len(tokens) and tokens[index].upper() in WAVE_FIELDS:
        mode = tokens[index].upper()
        arguments = tokens[index+1:]
        values = list(map(number, arguments))
        if mode == "PWL":
            times = values[::2]
            if len(values) < 4 or len(values) % 2 or times[0] < 0 or any(a >= b for a, b in zip(times, times[1:])):
                raise ValueError("PWL needs at least two time/value pairs with increasing nonnegative times")
        elif len(values) != len(WAVE_FIELDS[mode]):
            raise ValueError(f"{mode} requires {', '.join(WAVE_FIELDS[mode])}")
        elif mode == "SIN" and (values[2] <= 0 or min(values[3:5]) < 0):
            raise ValueError("SIN frequency must be positive, with nonnegative delay and damping")
        elif mode == "PULSE" and (min(values[2:6]) < 0 or values[-1] <= 0):
            raise ValueError("PULSE timing must be nonnegative with a positive period")
        elif mode == "EXP" and (not 0 <= values[2] <= values[4] or min(values[3], values[5]) <= 0):
            raise ValueError("EXP needs ordered nonnegative delays and positive time constants")
        clauses.append(f"{mode}({' '.join(arguments)})")
        index = len(tokens)
    if index != len(tokens):
        raise ValueError("Use DC, AC, SIN, PULSE, EXP, or PWL source parameters")
    return " ".join(clauses)



def part_parameters(project, part):
    """Return stable display keys, labels and values for stored part inputs."""
    if part.kind in "VI":
        try:
            tokens = source_tokens(source_value(part.value))
        except ValueError:
            return []
        unit = "V" if part.kind=="V" else "A"
        fields = []
        if tokens and tokens[0].upper()=="DC":
            fields.append(("dc",f"DC bias ({unit})",tokens[1]))
            tokens = tokens[2:]
        if tokens and tokens[0].upper()=="AC":
            fields.append(("ac",f"AC magnitude ({unit})",tokens[1]))
            tokens = tokens[2:]
            phase = tokens.pop(0) if tokens and tokens[0].upper() not in WAVE_FIELDS else "0"
            fields.append(("ac_phase","AC phase (°)",phase))
        if tokens:
            mode,*values = tokens
            mode = mode.upper()
            fields.append(("waveform","Waveform",mode))
            if mode=="PWL":
                values = [" ".join(values)]
            fields.extend((f"{mode}:{i}",name,value) for i,(name,value) in enumerate(zip(WAVE_FIELDS[mode],values)))
        return fields
    if part.kind in "RCL":
        name = {"R":"Resistance (Ω)","C":"Capacitance (F)","L":"Inductance (H)"}[part.kind]
        return [("value",name,part.value)]
    if part.kind=="N":
        return [("value","Net name",part.value)]
    if part.kind=="G":
        return []
    model = part.value.upper()
    fields = [("model","Subcircuit" if part.kind=="X" else "Model",part.value)]
    if part.kind=="X":
        parameters = project.subcircuits.get(model,{}).get("parameters",{})
    elif model in project.device_models:
        device = project.device_models[model]
        parameters = device["parameters"]
        fields.extend((f"flag:{flag}",flag,"Enabled") for flag in device["flags"])
    elif model in project.qucs_models:
        parameters = project.qucs_models[model]
    elif model in project.diode_models:
        parameters = dict(zip(("IS","N"),project.diode_models[model]))
    else:
        parameters = {}
    return fields+[(f"model:{key}",key,str(value)) for key,value in parameters.items()]


def diode_model(name, current, emission):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name, re.ASCII):
        raise ValueError("Use an uppercase SPICE model name")
    if min(number(current), number(emission)) <= 0:
        raise ValueError("Diode model saturation current and emission coefficient must be positive")
    return f".model {name} D(IS={current} N={emission})"


def qucs_diode_model(name, parameters):
    if (not re.fullmatch(r"[A-Z][A-Z0-9_]*", name, re.ASCII)
            or parameters.keys() - PARAMETERS or not {"IS", "N"} <= parameters.keys()):
        raise ValueError("Invalid Qucs-S diode model")
    for value in parameters.values():
        number(value)
    if min(number(parameters["IS"]), number(parameters["N"])) <= 0:
        raise ValueError("Diode model saturation current and emission coefficient must be positive")
    fields = " ".join(f"{key}={parameters[key]}" for key in sorted(parameters))
    return f".model {name} D({fields})"


def translate_selection(project, selected_parts, selected_wires, selected_junctions, dx, dy,
                        *, reroute_terminals=False, vertical_first=False):
    def shifted(point):
        return point[0]+dx, point[1]+dy

    before = connectivity(project)
    old_nets = [before[pin] for part in project.parts for pin in part.pins()]
    wires = list(project.wires)
    moving_wires = [w for i, w in enumerate(wires) if i in selected_wires]
    fixed_wires = [w for i, w in enumerate(wires) if i not in selected_wires]
    moving = {pin for i in selected_parts for pin in project.parts[i].pins()}
    moving.update(pin for wire in moving_wires for pin in wire)
    moving.update(project.junctions[i] for i in selected_junctions)
    fixed = {pin for i, part in enumerate(project.parts) if i not in selected_parts for pin in part.pins()}
    fixed.update(pin for wire in fixed_wires for pin in wire)
    fixed.update(p for i, p in enumerate(project.junctions) if i not in selected_junctions)
    contacts = {p for p in moving if p in fixed or any(on_wire(p, wire) for wire in fixed_wires)}
    contacts.update(p for p in fixed if any(on_wire(p, wire) for wire in moving_wires))
    replacements = {}
    if reroute_terminals:
        stationary_pins = {pin for i, part in enumerate(project.parts) if i not in selected_parts
                           for pin in part.pins()}
        anchors = stationary_pins | set(project.junctions) | {
            tuple(point) for marker in project.markers if marker["kind"] != "I"
            for point in marker["points"]}
        for point in sorted(contacts):
            incident = [(i, wire) for i, wire in enumerate(wires) if on_wire(point, wire)]
            if len(incident) != 1 or point in anchors:
                continue
            index, wire = incident[0]
            if index in selected_wires or point not in wire:
                continue
            other = wire[1] if point == wire[0] else wire[0]
            if other in moving or any(p != other and on_wire(p, wire) for p in (fixed | anchors | moving) - {point}):
                continue
            replacements[point] = index, other

    for i in selected_parts:
        part = project.parts[i]
        part.x, part.y = shifted((part.x, part.y))
    for i in selected_wires:
        project.wires[i] = tuple(shifted(pin) for pin in wires[i])
    for i in selected_junctions:
        project.junctions[i] = shifted(project.junctions[i])
    existing = {frozenset(wire) for wire in project.wires}
    for contact in sorted(contacts):
        end = shifted(contact)
        replacement = replacements.get(contact)
        start = replacement[1] if replacement else contact
        bend = (start[0], end[1]) if vertical_first else (end[0], start[1])
        segments = [(a, b) for a, b in ((start, bend), (bend, end)) if a != b]
        if replacement and segments:
            original = replacement[0]
            existing.discard(frozenset(project.wires[original]))
            project.wires[original] = segments.pop(0)
            existing.add(frozenset(project.wires[original]))
        for a, b in segments:
            key = frozenset((a, b))
            if a != b and key not in existing:
                project.wires.append((a, b))
                existing.add(key)
    after = connectivity(project)
    new_nets = [after[pin] for part in project.parts for pin in part.pins()]
    pairs = set(zip(old_nets, new_nets))
    if (len(pairs) != len(set(old_nets)) or len(pairs) != len(set(new_nets))
            or any((a == "0") != (b == "0") for a, b in pairs)):
        raise ValueError("This move would change electrical connectivity. Edit the nearby wires first.")
    for marker in project.markers:
        if marker["kind"] != "I":
            marker["points"] = [
                list(shifted(p)) if tuple(p) in moving or any(on_wire(p, w) for w in moving_wires) else p
                for p in marker["points"]]


def validate_design(project, *, check_nets=True):
    design = project.subcircuit_design
    if not isinstance(design, dict) or set(design) != {"name", "ports"}:
        raise ValueError("Use Build reusable subcircuit to assign ports to this schematic.")
    name, ports = design["name"], design["ports"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,39}", name, re.ASCII):
        raise ValueError("Use an ASCII letter followed by up to 39 letters, numbers or underscores for the name.")
    if not isinstance(ports, list) or not 0 <= len(ports) <= 16:
        raise ValueError("Assign up to 16 ports.")
    device_nets = set()
    if check_nets:
        nodes = connectivity(project)
        device_nets = {nodes[pin] for part in project.parts if part.kind not in "GN" for pin in part.pins()}
    used_names = set()
    used_ids = set()
    for port in ports:
        if (not isinstance(port, dict) or set(port)-{"description", "direction", "id", "domain", "width"} != {"name", "net", "side"}
                or port.get("direction", "Passive") not in ("Passive", "Input", "Output", "Bidirectional", "Power")
                or port.get("domain","analog") not in ("analog","digital","power","ground")
                or type(port.get("width",1)) is not int or not 1<=port.get("width",1)<=256
                or (port.get("domain","analog")!="digital" and port.get("width",1)!=1)
                or not isinstance(port.get("id",""),str)
                or not isinstance(port.get("description", ""), str) or len(port.get("description", "")) > 500):
            raise ValueError("Invalid subcircuit port.")
        title, net, side = port["name"], port["net"], port["side"]
        if (not isinstance(title, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]{0,23}", title, re.ASCII)
                or title.casefold() in used_names):
            raise ValueError("Use distinct port names starting with a letter. Letters, numbers, _, + and - are allowed.")
        if (not isinstance(net, str) or (check_nets and net not in device_nets)
                or side not in PORT_SIDES):
            raise ValueError(f"{title}: choose a net connected to a component and a valid side.")
        identity = port.get("id",title.casefold())
        if not identity or identity in used_ids:
            raise ValueError("Subcircuit port identifiers must be unique.")
        used_ids.add(identity)
        used_names.add(title.casefold())
    return design


def reusable_subcircuit(project):
    design = validate_design(project)
    name = design["name"]
    ports = design["ports"]
    source = json.loads(project.dump())
    from .hierarchy import domains
    domain = domains(project)
    if ports and domain == {"analog"}:
        emit_subcircuit(name, {"source": source}, 0)
    return name, {"source": source, "ports": [p["name"] for p in ports],
                  "sides": [p["side"] for p in ports]}


def emit_subcircuit(name, model, depth):
    if "source" in model and depth <= 8:
        project = Project.load(json.dumps(model["source"]))
        model = {"circuit": capture(project, depth=depth)}
    return _emit_electrical_subcircuit(name, model, depth)


def _emit_electrical_subcircuit(name, model, depth):
    if depth > 8:
        raise ValueError("Subcircuits can be nested up to eight levels.")
    if "circuit" in model:
        circuit = model["circuit"]
        if circuit.simulation_options:
            raise ValueError("Simulation options belong on the top-level schematic.")
        if circuit.ports is None:
            raise ValueError("Use Build reusable subcircuit to assign ports to this schematic.")
        if not circuit.ports:
            raise ValueError(f"{name}: assign external ports before SPICE simulation.")
        device_nets = {net for part in circuit.devices for net in part.terminals}
        port_map = {}
        for port in circuit.ports:
            if port.net not in device_nets:
                raise ValueError(f"{port.name}: choose a net connected to a component and a valid side.")
            port_map.setdefault(port.net, f"cbp_{len(port_map)+1}")
        elements, models, definitions, _ = compile_circuit(circuit, None, port_map, name, depth)
        return [*definitions, " ".join([".subckt", name, *port_map.values()]), *elements, *models,
                f".ends {name}"]
    parameters = model.get("parameters", {})
    validate_subcircuit(name, model["ports"], model["body"], number, parameters)
    defaults = ["params:", *(f"{key}={value}" for key, value in parameters.items())] if parameters else []
    return [" ".join([".subckt", name, *model["ports"], *defaults]), *model["body"], f".ends {name}"]


def simulation_cards(project):
    project = project if isinstance(project, ElectricalSnapshot) else capture(project)
    options = project.simulation_options
    if not isinstance(options,dict) or set(options)-{"temperature","ic","nodeset","couplings","reltol","abstol"}:
        raise ValueError("Unsupported simulation options")
    nodes = project.nets
    variables = resolve_design(project.design_variables,number)
    cards = []
    if "temperature" in options:
        temp = design_scalar(options["temperature"],variables,number)
        if temp<=-273.15:
            raise ValueError("Temperature must exceed absolute zero")
        cards.append(f".temp {temp:.15g}")
    for name in ("reltol","abstol"):
        if name in options:
            value = design_scalar(options[name],variables,number)
            if value<=0:
                raise ValueError(f"{name} must be positive")
            cards.append(f".options {name}={value:.15g}")
    for mode in ("ic","nodeset"):
        values = options.get(mode,{})
        if not isinstance(values,dict):
            raise ValueError(f"{mode} must map node names to values")
        for node,value in values.items():
            if node=="0" or node not in nodes:
                raise ValueError(f"Unknown or grounded {mode} node: {node}")
            cards.append(f".{mode} V({Profile.node(node)})={design_scalar(value,variables,number):.15g}")
    inductors = {p.ref.upper() for p in project.devices if p.kind=="L"}
    couplings = options.get("couplings",[])
    if not isinstance(couplings,list):
        raise ValueError("Couplings must be a list of [inductor, inductor, coefficient]")
    for i,entry in enumerate(couplings,1):
        if (not isinstance(entry,list) or len(entry)!=3
                or not all(isinstance(x,str) and x.upper() in inductors for x in entry[:2])
                or entry[0].upper()==entry[1].upper()):
            raise ValueError("A coupling needs two distinct existing inductors.")
        first,second,value = entry
        factor = design_scalar(value,variables,number)
        if not 0<factor<=1:
            raise ValueError("Coupling coefficient must be greater than zero and at most one.")
        cards.append(f"KCWB{i} {first} {second} {factor:.15g}")
    return cards


def behavioral_value(value, variables, nodes, renamed):
    match = re.fullmatch(r"([VI])\s*=\s*([A-Za-z0-9_ .+*/^(),{}-]{1,160})",value,re.I|re.ASCII)
    if not match:
        raise ValueError("Behavioral sources use V=expression or I=expression.")
    expression = match[2]
    expression = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}",
                        lambda m: f"({design_scalar(m[1],variables,number):.15g})",expression)
    if "{" in expression or "}" in expression:
        raise ValueError("Use {variable} for a named design value.")
    def check_voltage(match):
        names = [name.strip().lower() for name in match[1].split(",")]
        if len(names)>2 or any(name not in nodes for name in names):
            raise ValueError("Behavioral voltage references must be existing nodes.")
        return "v("+",".join(renamed.get(name,name) for name in names)+")"
    expression = re.sub(r"\bv\(([^()]*)\)",check_voltage,expression,flags=re.I)
    remainder = re.sub(r"\bv\([^()]+\)","0",expression,flags=re.I)
    remainder = re.sub(r"(?<![A-Za-z_])(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?(?:meg|[tgkmunpf])?", "",remainder,flags=re.I)
    if not set(re.findall(r"[A-Za-z_]+",remainder.lower()))<={
            "time","abs","sqrt","exp","log","ln","log10","sin","cos","tanh","min","max","pow","pi"}:
        raise ValueError("Unsupported behavioral source function or variable.")
    return f"{match[1].upper()}={expression}"


def netlist(project, measurements=None):
    _require_analog(project.parts)
    circuit = capture(project, include_markers=True)
    lines, models, definitions, refs = compile_circuit(circuit, measurements)
    profile = project.profiles[project.active]
    directive = profile.directive()
    if profile.mode in ("DC","NOISE","TF") and profile.sweep_source.upper() not in refs:
        raise ValueError(f"Analysis source {profile.sweep_source} is missing from the schematic")
    if profile.mode in ("NOISE","PZ","SENS","TF","FOURIER"):
        nodes = circuit.nets
        if profile.output_node.lower() not in nodes or (profile.mode=="PZ" and profile.input_node.lower() not in nodes):
            raise ValueError("Analysis needs existing named input/output nodes.")
    return "\n".join(["CircuitBench", *lines, *models, *definitions, *simulation_cards(circuit), directive, ".end", ""])


def _require_analog(parts):
    if any(part.kind == "DL" for part in parts):
        raise ValueError("Native digital parts use Digital simulation. Use the XSPICE gate models for SPICE circuits.")


class ConnectivityError(ValueError):
    """Electrical validation failure with affected source net names."""
    def __init__(self, message, nets):
        super().__init__(message)
        self.nets = tuple(dict.fromkeys(nets))


def compile_circuit(project, measurements, ports=None, scope="", depth=0):
    if not isinstance(project, ElectricalSnapshot):
        _require_analog(project.parts)
        project = capture(project, include_markers=ports is None, depth=depth)
    _require_analog(project.devices)
    nodes = project.nets
    devices = sorted(project.devices, key=lambda part: part.ref.upper())
    if not devices or (ports is None and "0" not in nodes):
        raise ValueError("Place electrical components and connect a ground reference")
    neighbors = {}
    pin_locations = {}
    refs, models, pin_counts = set(), set(), {}
    subcircuits = {}
    for ref,overrides in project.instance_variables.items():
        if not isinstance(overrides,dict) or not any(p.ref==ref and p.kind=="X" for p in devices):
            raise ValueError(f"Invalid subcircuit override for {ref}")
    lines = []
    names = {}
    if ports is not None:
        reserved = {value.lower() for value in ports.values()}
        for i, node in enumerate(sorted(nodes)):
            local = f"cbn_{i}"
            while local in reserved:
                local += "_"
            names[node] = ports.get(node, "0" if node == "0" else local)
    variables = resolve_design(project.design_variables,number)
    by_ref = {p.ref.upper(): p for p in devices}
    used_names = set(by_ref)
    used_nodes = set(nodes)
    sensors = {}
    reserved_model_names = set(project.device_models)|set(project.diode_models)|set(project.qucs_models)
    for index, marker in enumerate(project.markers if ports is None else (), 1):
        if marker["kind"] == "I":
            ref, pin = marker["ref"].upper(), marker["pin"]
            if ref not in by_ref or not 0 <= pin < len(by_ref[ref].terminals):
                raise ValueError(f"Current marker needs an existing pin on {ref}")
            groups = (project.definitions.get(by_ref[ref].value, {}).get("pin_groups", ())
                      if by_ref[ref].kind == "X" else ())
            if any(len(group) > 1 and pin in group for group in groups):
                raise ValueError(f"{ref}: use a current marker on an external component to measure a shared port")
            if (ref, pin) not in sensors:
                tag = f"cwb{index}"
                while f"V_{tag.upper()}" in used_names or f"n_{tag}" in used_nodes:
                    tag += "_"
                sensor, inner = f"V_{tag}", f"n_{tag}"
                used_names.add(sensor.upper())
                used_nodes.add(inner)
                sensors[ref, pin] = sensor, inner
            sensor, _ = sensors[ref, pin]
            if measurements is not None:
                if marker.get("power"):
                    pins = by_ref[ref].terminals
                    if len(pins)!=2:
                        raise ValueError("Power markers require a two-terminal component")
                    measurements.append((f"p({ref})", f"i({sensor.lower()})",
                                         [f"v({p})" for p in pins]))
                else:
                    measurements.append((f"I({ref}:{pin+1})", f"i({sensor.lower()})", None))
        else:
            if "error" in marker:
                raise ValueError(marker["error"])
            nets = marker["nets"]
            args = [f"v({node})" for node in nets]
            if measurements is not None:
                measurements.append((" − ".join(args), args[0], args[1] if len(args) == 2 else None))
    for part in devices:
        ref = part.ref.upper()
        if ref in refs or not re.fullmatch(part.kind + r"[A-Z0-9_]+", ref, re.ASCII):
            raise ValueError(f"Invalid or duplicate designator {part.ref}")
        refs.add(ref)
        terminals = list(part.terminals)
        pin_indices = list(range(len(terminals)))
        if part.kind == "X":
            groups = project.definitions.get(part.value, {}).get("pin_groups", ())
            if groups:
                pin_indices = [group[0] for group in groups]
                terminals = [terminals[i] for i in pin_indices]
        if part.kind in "RCLVIDEUFHB" and terminals[0] == terminals[1]:
            raise ValueError(f"{ref}: both pins are on the same net")
        for pin, node in zip(pin_indices, terminals):
            pin_locations.setdefault(node, []).append(f"{ref} pin {pin+1}")
            pin_counts.setdefault(node, []).append(ref)
            neighbors.setdefault(node, set()).update(terminals)
        value = part.value.strip()
        if part.kind in "RCL":
            concrete = design_scalar(value,variables,number)
            if concrete <= 0:
                raise ValueError(f"{ref}: value must be positive")
            try:
                number(value)
            except ValueError:
                value = f"{concrete:.15g}"
        elif part.kind in "EUFH":
            if part.kind in "FH":
                source,_,gain = value.partition(" ")
                if source.upper() not in by_ref or by_ref[source.upper()].kind!="V":
                    raise ValueError(f"{ref}: choose an existing voltage source and gain")
                value = f"{source.upper()} {design_scalar(gain,variables,number):.15g}"
            else:
                value = f"{design_scalar(value,variables,number):.15g}"
            if part.kind=="U":
                ref = "G"+ref
        elif part.kind=="B":
            value = behavioral_value(value,variables,nodes,names)
        elif part.kind in "YZ":
            tokens = value.split()
            gate = tokens.pop(0).lower() if part.kind=="Y" and tokens else "inverter"
            if (gate not in {"and","nand","or","nor","xor","xnor","inverter"} or len(tokens)!=4
                    or (part.kind=="Y" and gate=="inverter")):
                raise ValueError(f"{ref}: choose gate type, output high, input low/high and delay.")
            high,low,threshold,delay = (design_scalar(v,variables,number) for v in tokens)
            if not 0<=low<threshold<=high or delay<=0:
                raise ValueError(f"{ref}: require 0 ≤ input low < input high ≤ output high and positive delay.")
            stem = f"cbwl_{len(lines)}"
            while any(stem+suffix in used_nodes or (stem+suffix).upper() in reserved_model_names
                      or ("A"+stem+suffix).upper() in used_names for suffix in ("a","b","o","adc","gate","dac")):
                stem += "_"
            for suffix in ("a","b","o"):
                used_nodes.add(stem+suffix)
            for suffix in ("adc","gate","dac"):
                reserved_model_names.add((stem+suffix).upper())
            digital = [stem+"a",stem+"b"][:len(terminals)-1]
            if any(device==ref for device,_ in sensors):
                raise ValueError(f"{ref}: put current markers on an external component for XSPICE gates.")
            analog = [names.get(terminal,terminal) for terminal in terminals]
            input_bus = "["+" ".join(analog[:-1])+"]"
            digital_bus = "["+" ".join(digital)+"]"
            gate_input = digital[0] if gate=="inverter" else digital_bus
            lines.extend((f"A{stem}adc {input_bus} {digital_bus} {stem}adc",
                          f"A{stem}gate {gate_input} {stem}o {stem}gate",
                          f"A{stem}dac [{stem}o] [{analog[-1]}] {stem}dac"))
            models.update((f".model {stem}adc adc_bridge(in_low={low:.15g} in_high={threshold:.15g})",
                           f".model {stem}gate d_{gate}(rise_delay={delay:.15g} fall_delay={delay:.15g})",
                           f".model {stem}dac dac_bridge(out_low=0 out_high={high:.15g})"))
            continue
        elif part.kind in "VI":
            value = source_value(value)
        elif part.kind == "X":
            if value not in project.definitions or part.port_names != project.definitions[value]["ports"]:
                raise ValueError(f"{ref}: unknown subcircuit or mismatched port order")
            model = project.definitions[value]
            name = scoped_name(scope,value) if scope else value
            overrides = project.instance_variables.get(part.ref,{})
            pending = ""
            if overrides:
                if "circuit" in model:
                    source = model["circuit"]
                    if overrides.keys()-source.design_variables.keys():
                        raise ValueError(f"{ref}: unknown embedded design variable")
                    values = {**source.design_variables,
                              **{key: f"{design_scalar(value, variables, number):.15g}"
                                 for key, value in overrides.items()}}
                    name = scoped_name(scope or value,"instance/"+ref)
                    model = {**model, "circuit": replace(source, design_variables=values)}
                else:
                    if overrides.keys()-model.get("parameters",{}).keys():
                        raise ValueError(f"{ref}: unknown SPICE subcircuit parameter")
                    pending = "".join(f" {k}={design_scalar(v,variables,number):.15g}" for k,v in sorted(overrides.items()))
            subcircuits[name] = model
            value = name+pending
        elif value.upper() in project.device_models or part.kind in "QMJS":
            value = value.upper()
            model = project.device_models.get(value)
            model_pins = ("A", "K") if part.kind == "D" else tuple(part.port_names)
            if not model or (part.kind, model_pins) != MODEL_PORTS[model["type"]]:
                raise ValueError(f"{ref}: incompatible model or pin order")
            models.add(model_statement(value, model, number))
        else:
            value = value.upper()
            if value in project.qucs_models:
                models.add(qucs_diode_model(value, project.qucs_models[value]))
            elif value in project.diode_models:
                models.add(diode_model(value, *project.diode_models[value]))
            else:
                raise ValueError(f"{ref}: unknown diode model {value}")
        for index, (pin, terminal) in enumerate(zip(pin_indices, terminals)):
            if (ref, pin) in sensors:
                sensor, inner = sensors[ref, pin]
                lines.append(f"{sensor} {terminal} {inner} 0")
                terminals[index] = inner
        lines.append(" ".join([ref, *(names.get(pin, pin) for pin in terminals), value]))
    reached = {"0"} | set(ports or ())
    pending = list(reached)
    while pending:
        for node in neighbors.get(pending.pop(), set()) - reached:
            reached.add(node)
            pending.append(node)
    disconnected = sorted(neighbors.keys() - reached)
    dangling = [node for node, endpoints in pin_counts.items()
                if node != "0" and node not in (ports or ()) and len(endpoints) == 1]
    if disconnected or dangling:
        context = f"Subcircuit {scope}" if ports is not None else "Top-level circuit"
        recognized = ", ".join(f"{port.name} → {port.net}" for port in project.ports or ()
                               if ports is not None and port.net in ports)
        messages = [f"{context} validation failed.",
                    f"Recognized ports: {recognized or 'none'}. Ground: {'present' if '0' in neighbors else 'absent'}."]
        if disconnected:
            messages.append("Devices disconnected from " + ("all ports and ground" if ports is not None else "ground") + ":")
            messages.extend(f"  {node}: {', '.join(pin_locations[node])}" for node in disconnected)
        for node in dangling:
            messages.append(f"{pin_locations[node][0]}: dangling terminal on {node}")
        raise ConnectivityError("\n".join(messages), disconnected + dangling)
    definitions = []
    for name in sorted(subcircuits):
        definitions.extend(_emit_electrical_subcircuit(name,subcircuits[name],depth+1))
    return lines, sorted(models), definitions, refs


def scoped_name(scope, name):
    digest = sha256(f"{scope}/{name}".encode("ascii")).hexdigest()[:24]
    return f"CBW_{digest}"


def example():
    project = Project()
    project.parts = [
        Part("V1", "V", -6, 0, "DC 10 AC 1", 1),
        Part("R1", "R", 0, -2, "1k"), Part("R2", "R", 5, 0, "1k", 1),
        Part("N1", "N", 5, -2, "out"), Part("G1", "G", -6, 2, ""),
    ]
    project.wires = [((-6, -2), (-2, -2)), ((2, -2), (5, -2)), ((-6, 2), (5, 2))]
    return project
