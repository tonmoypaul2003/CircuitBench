"""Electrical net extraction from a CircuitBench schematic document."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
import re


def on_wire(point, wire):
    (x, y), ((ax, ay), (bx, by)) = point, wire
    return ((x-ax)*(by-ay) == (y-ay)*(bx-ax)
            and min(ax, bx) <= x <= max(ax, bx) and min(ay, by) <= y <= max(ay, by))


def wire_contacts(wires, points):
    """Yield each wire's existing contacts in lexicographic coordinate order."""
    rows = defaultdict(list)
    columns = defaultdict(list)
    ordered = sorted(points)
    for x, y in ordered:
        rows[y].append(x)
        columns[x].append(y)

    for wire in wires:
        (ax, ay), (bx, by) = wire
        if ay == by:
            xs = rows[ay]
            start = bisect_left(xs, min(ax, bx))
            stop = bisect_right(xs, max(ax, bx))
            yield wire, tuple((x, ay) for x in xs[start:stop])
        elif ax == bx:
            ys = columns[ax]
            start = bisect_left(ys, min(ay, by))
            stop = bisect_right(ys, max(ay, by))
            yield wire, tuple((ax, y) for y in ys[start:stop])
        else:
            start = bisect_left(ordered, min(ax, bx), key=lambda point: point[0])
            stop = bisect_right(ordered, max(ax, bx), key=lambda point: point[0])
            yield wire, tuple(point for point in ordered[start:stop] if on_wire(point, wire))


def port_groups(model):
    """Return the physical pin indices for each distinct electrical port."""
    groups = {}
    for index, port in enumerate(model.get("source", {}).get("subcircuit_design", {}).get("ports", [])):
        groups.setdefault(port["net"], []).append(index)
    return list(groups.values())


def shared_port_pins(project, part):
    if part.kind != "X":
        return set()
    return {pin for group in port_groups(project.subcircuits.get(part.value, {}))
            if len(group) > 1 for pin in group}


def normalized_label(name):
    return name.lower().replace("−", "-")


def resolve_nets(terminals, links, labels):
    """Resolve electrical equivalence over ordered, hashable terminal IDs."""
    parent = {}

    def find(point):
        parent.setdefault(point, point)
        while parent[point] != point:
            parent[point] = parent[parent[point]]
            point = parent[point]
        return point

    def join(a, b):
        parent[find(b)] = find(a)

    points = tuple(terminals)
    for point in points:
        find(point)
    for left, right in links:
        join(left, right)
    anchors = {}
    for name, point in labels:
        join(anchors.setdefault(name, point), point)
    names = {}
    for name in sorted(anchors):
        names.setdefault(find(anchors[name]), name)
    used = set(anchors)
    for index, root in enumerate(sorted({find(point) for point in points}), 1):
        name = f"n{index}"
        while name in used:
            name += "_"
        names.setdefault(root, name)
    return {point: names[find(point)] for point in points}


def connectivity(project):
    """Translate saved schematic contacts into input for the electrical resolver."""
    points = {point for part in project.parts for point in part.pins()}
    points.update(point for wire in project.wires for point in wire)
    points.update(project.junctions)

    def links():
        for wire, contacts in wire_contacts(project.wires, points):
            for point in contacts:
                yield wire[0], point
        for part in project.parts:
            if part.kind == "X":
                pins = part.pins()
                for group in port_groups(project.subcircuits.get(part.value, {})):
                    for index in group[1:]:
                        yield pins[group[0]], pins[index]

    def labels():
        for part in project.parts:
            if part.kind in "GN":
                name = "0" if part.kind == "G" else normalized_label(part.value)
                if not re.fullmatch(r"[a-z_][a-z0-9_+-]*|0", name, re.ASCII):
                    raise ValueError(f"{part.ref}: invalid net label {part.value!r}. Start with a letter or _, "
                                     "then use letters, numbers, _, + or -.")
                yield name, part.pins()[0]

    return resolve_nets(points, links(), labels())


def marker_node(point, project, nodes):
    point = tuple(point)
    if point in nodes:
        return nodes[point]
    candidates = {nodes[wire[0]] for wire in project.wires if on_wire(point, wire)}
    if len(candidates) == 1:
        return candidates.pop()
    raise ValueError(f"Marker at {point} needs an unambiguous wire or pin")
