"""Detached electrical inputs shared by the SPICE and digital compilers."""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
import json
import re

from .connectivity import connectivity, marker_node, port_groups


@dataclass(frozen=True)
class ElectricalDevice:
    ref: str
    kind: str
    value: str
    port_names: tuple[str, ...]
    terminals: tuple[str, ...]
    digital: dict


@dataclass(frozen=True)
class ElectricalPort:
    name: str
    net: str
    domain: str
    width: int


@dataclass(frozen=True)
class ElectricalSnapshot:
    """One circuit level with named nets and detached electrical metadata."""

    devices: tuple[ElectricalDevice, ...]
    nets: frozenset[str]
    explicit_nets: frozenset[str]
    wired_nets: frozenset[str]
    net_order: tuple[str, ...]
    pin_counts: dict[str, int]
    definitions: dict
    ports: tuple[ElectricalPort, ...] | None
    markers: tuple[dict, ...]
    design_variables: dict
    instance_variables: dict
    simulation_options: dict
    device_models: dict
    diode_models: dict
    qucs_models: dict


def device_input(part, terminals):
    keys = ("width", "delay", "duty", "embedded", "initial", "offset", "out_width",
            "period", "radix", "sources", "top", "transitions")
    options = {key: deepcopy(part.digital[key]) for key in keys if key in part.digital}
    if "pins" in part.digital:
        options["pins"] = [{key: pin[key] for key in ("name", "width")}
                           for pin in part.digital["pins"]]
    return ElectricalDevice(part.ref, part.kind, part.value, tuple(part.port_names), terminals, options)


def capture(project, *, include_markers=False, depth=0):
    """Resolve contacts at the document boundary and capture nested definitions."""
    from .model import Project

    if depth > 8:
        raise ValueError("Subcircuits can be nested up to eight levels.")
    nodes = connectivity(project)
    pins = [(part, tuple(nodes[point] for point in part.pins())) for part in project.parts]
    devices = tuple(device_input(part, terminals)
                    for part, terminals in pins if part.kind not in "GN")

    definitions = {}
    for part in devices:
        if part.kind != "X" or part.value in definitions or part.value not in project.subcircuits:
            continue
        model = project.subcircuits[part.value]
        if "source" in model:
            child = Project.load(json.dumps(model["source"]))
            definitions[part.value] = {
                "ports": tuple(model["ports"]),
                "pin_groups": port_groups(model),
                "circuit": capture(child, depth=depth+1),
            }
        else:
            definitions[part.value] = {
                "ports": tuple(model["ports"]),
                "body": deepcopy(model["body"]),
                "parameters": deepcopy(model.get("parameters", {})),
            }
    ports = None
    if project.subcircuit_design is not None:
        ports = tuple(ElectricalPort(port["name"], port["net"], port.get("domain", "analog"), port.get("width", 1))
                      for port in project.subcircuit_design["ports"])
    explicit = {terminals[0] for part, terminals in pins if part.kind in "GN"}
    explicit.update(port.net for port in ports or ())

    markers = []
    for marker in project.markers if include_markers else ():
        if marker["kind"] == "I":
            markers.append({key: marker[key] for key in ("kind", "ref", "pin", "power") if key in marker})
        else:
            try:
                markers.append({"kind": marker["kind"], "nets": tuple(
                    marker_node(point, project, nodes) for point in marker["points"])})
            except ValueError as error:
                markers.append({"kind": marker["kind"], "error": str(error)})

    return ElectricalSnapshot(
        devices, frozenset(nodes.values()), frozenset(explicit),
        frozenset(nodes[wire[0]] for wire in project.wires),
        tuple(dict.fromkeys(nodes[point] for point in sorted(nodes))),
        dict(Counter(net for _, terminals in pins for net in terminals)),
        definitions, ports, tuple(markers), deepcopy(project.design_variables),
        deepcopy(project.instance_variables), deepcopy(project.simulation_options),
        deepcopy(project.device_models), deepcopy(project.diode_models), deepcopy(project.qucs_models),
    )


def digital_names(devices, nets, explicit, order):
    """Return digital aliases for the supplied electrical nets."""
    candidates = {}
    for part in devices:
        if part.kind != "DL":
            continue
        for net, pin in zip(part.terminals, part.port_names):
            name = "clk" if part.value == "CLOCK" else pin.lower()
            if not re.fullmatch(r"[a-z_][a-z0-9_]*", name, re.ASCII):
                continue
            priority = 2 if name == "clk" else 0 if name in ("in", "out") else 1
            if net not in candidates or priority > candidates[net][0]:
                candidates[net] = priority, name
    counts = Counter(name for _, name in candidates.values())
    indices = Counter()
    used = set(nets)
    renamed = {}
    for net in order:
        if net not in candidates:
            continue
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
    return {net: renamed.get(net, net) for net in nets}
