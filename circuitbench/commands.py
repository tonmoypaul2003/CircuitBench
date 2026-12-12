"""Shared component edits with validation before mutation."""
from .model import number, source_value
from .plot_math import design_scalar, resolve_design


def edit_part(project, reference, *, new_reference=None, value=None, hidden_parameters=None,
              before_edit=None):
    part = next((item for item in project.parts if item.ref.casefold() == reference.casefold()), None)
    if part is None:
        raise KeyError(reference)
    ref = part.ref if new_reference is None else new_reference.strip()
    value = part.value if value is None else value.strip()
    if not ref or any(item is not part and item.ref.upper() == ref.upper() for item in project.parts):
        raise ValueError("Component references must be nonempty and unique")
    if part.kind in "VI":
        source_value(value)
    elif part.kind in "RCL":
        variables = resolve_design(project.design_variables, number)
        if design_scalar(value, variables, number) <= 0:
            raise ValueError("Component value must be positive")
    if before_edit is not None:
        before_edit()
    for marker in project.markers:
        if marker["kind"] in ("I", "P") and marker["ref"].upper() == part.ref.upper():
            marker["ref"] = ref
    if part.ref in project.instance_variables:
        project.instance_variables[ref] = project.instance_variables.pop(part.ref)
    part.ref, part.value = ref, value
    if hidden_parameters is not None:
        part.label_style["hidden_parameters"] = sorted(hidden_parameters)
        part.label_style["value"] = True
    return part


def routed_move(project, parts, wires, junctions, dx, dy):
    """Return a translated project using the editor's existing route preference."""
    from .model import Project, translate_selection

    snapshot = project.dump()
    for reroute, vertical in ((True, False), (True, True), (False, False), (False, True)):
        draft = Project.load(snapshot)
        try:
            translate_selection(draft, parts, wires, junctions, dx, dy,
                                reroute_terminals=reroute, vertical_first=vertical)
        except ValueError as error:
            reason = str(error)
        else:
            return draft, ""
    return None, reason


def restore_snapshot(project, source, target):
    """Restore a snapshot and move the current state to the opposite history stack."""
    from .model import Project

    if not source:
        return None
    restored = Project.load(source[-1])
    target.append(project.dump())
    source.pop()
    return restored


def wire_bend(start, end, *, vertical_first=False):
    return (start[0], end[1]) if vertical_first else (end[0], start[1])


def add_wire(project, start, end, *, vertical_first=False):
    """Add the orthogonal route used by the schematic editor."""
    start, end = tuple(start), tuple(end)
    bend = wire_bend(start, end, vertical_first=vertical_first)
    segments = [(a, b) for a, b in ((start, bend), (bend, end)) if a != b]
    project.wires.extend(segments)
    return segments


def add_junction(project, point):
    point = tuple(point)
    if point in project.junctions:
        return False
    project.junctions.append(point)
    return True


def remove_selection(project, *, parts=(), wires=(), junctions=(), markers=()):
    """Remove indexed objects and the electrical metadata tied to removed parts."""
    removed = {project.parts[index].ref.upper() for index in parts}
    project.instance_variables = {ref: value for ref, value in project.instance_variables.items()
                                  if ref.upper() not in removed}
    project.markers = [marker for index, marker in enumerate(project.markers)
                       if index not in markers
                       and (marker["kind"] != "I" or marker["ref"].upper() not in removed)]
    for name, selected in (("parts", parts), ("wires", wires), ("junctions", junctions)):
        setattr(project, name, [item for index, item in enumerate(getattr(project, name))
                                if index not in selected])


def transform_part(project, part, x, y, rotation, *, box_size=None):
    """Move or rotate a part, rerouting exclusive terminal leads first."""
    from .connectivity import connectivity, on_wire

    original = part.x, part.y, part.rotation, part.box_size
    original_wires = list(project.wires)
    terminals = [item for item in project.parts if item.kind != "N"]
    old_nodes = connectivity(project)
    before = [old_nodes[pin] for item in terminals for pin in item.pins()]
    previous = part.pins()
    fixed = {pin for item in project.parts if item is not part for pin in item.pins()}
    fixed.update(project.junctions)
    fixed.update(tuple(point) for marker in project.markers if marker["kind"]!="I"
                 for point in marker["points"])
    endpoints = {point for wire in original_wires for point in wire}
    part.x, part.y, part.rotation = x, y, rotation
    if box_size is not None:
        part.box_size = box_size
    for reroute,vertical in ((True,False),(True,True),(False,False),(False,True)):
        project.wires[:] = original_wires
        removed,added = set(),[]
        for old,new in zip(previous,part.pins()):
            if old==new:
                continue
            incident = [(index,wire) for index,wire in enumerate(original_wires) if on_wire(old,wire)]
            start = old
            if not incident and old not in fixed:
                continue
            if reroute and len(incident)==1 and old not in fixed:
                index,wire = incident[0]
                if old in wire and index not in removed:
                    far = wire[1] if old==wire[0] else wire[0]
                    if not any(on_wire(anchor,wire) for anchor in
                               (fixed|endpoints|set(previous))-{old,far}):
                        start = far
                        removed.add(index)
            bend = (start[0],new[1]) if vertical else (new[0],start[1])
            added.extend((a,b) for a,b in ((start,bend),(bend,new)) if a!=b)
        project.wires[:] = [wire for index,wire in enumerate(original_wires) if index not in removed]+added
        new_nodes = connectivity(project)
        after = [new_nodes[pin] for item in terminals for pin in item.pins()]
        pairs = set(zip(before,after))
        if (len(pairs)==len(set(before))==len(set(after))
                and all((a=="0")== (b=="0") for a,b in pairs)):
            return
    part.x, part.y, part.rotation, part.box_size = original
    project.wires[:] = original_wires
    raise ValueError("This move would change electrical connectivity. Edit the wires first.")


def arrange_parts(project, indices, mode):
    """Return an independently validated draft for one undoable layout edit."""
    from statistics import median
    from .model import Project

    draft = Project.load(project.dump())
    ordered = sorted(indices, key=lambda i: (draft.parts[i].x, i))
    originals = [(draft.parts[i].x, draft.parts[i].y) for i in ordered]
    if mode == "align":
        y = round(median(y for _, y in originals))
        positions = [(x, y) for x, _ in originals]
    else:
        left, right = originals[0][0], originals[-1][0]
        positions = [(round(left + index * (right-left) / (len(ordered)-1)), y)
                     for index, (_, y) in enumerate(originals)]
    for index, previous, (x, y) in zip(ordered, originals, positions):
        if previous != (x, y):
            part = draft.parts[index]
            transform_part(draft, part, x, y, part.rotation)
    return draft


def rename_net(project, point, name):
    """Rename an existing net using the project's electrical label representation."""
    import re
    from .digital_schematic import digital_net_names
    from .connectivity import connectivity, marker_node, normalized_label
    from .model import Part

    name = normalized_label(name.strip())
    if not re.fullmatch(r"[a-z_][a-z0-9_+-]*", name, re.ASCII):
        raise ValueError("Use a letter or underscore followed by letters, digits, _, + or -.")
    nodes = connectivity(project)
    net = marker_node(point, project, nodes)
    if net == "0":
        raise ValueError("Ground must keep its name.")
    digital = digital_net_names(project, nodes)
    aliases = {net, marker_node(point, project, digital)}
    if any(value == name and nodes[pin] != net for pin, value in digital.items()) or (
            name in nodes.values() and name != net):
        raise ValueError(f"{name!r} already names a different net.")
    labels = [part for part in project.parts if part.kind == "N" and nodes[part.pins()[0]] == net]
    if labels:
        for part in labels:
            part.value = name
    else:
        used = {part.ref.casefold() for part in project.parts}
        index = 1
        while f"n{index}" in used:
            index += 1
        project.parts.append(Part(f"N{index}", "N", *point, name))
    if project.subcircuit_design:
        for port in project.subcircuit_design["ports"]:
            if port["net"] == net:
                port["net"] = name
    bench = project.analysis_plan.get("digital", {}).get("testbench", {})
    for key in ("stimuli", "expected"):
        if key in bench:
            bench[key] = [[at, name if signal in aliases else signal, value, *base]
                          for at, signal, value, *base in bench[key]]
    if net in project.node_display_names:
        project.node_display_names[name] = project.node_display_names.pop(net)
