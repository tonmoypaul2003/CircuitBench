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


def add_wire(project, start, end):
    """Add the orthogonal route used by the schematic editor."""
    start, end = tuple(start), tuple(end)
    bend = end[0], start[1]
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


def transform_part(project, part, x, y, rotation):
    """Move or rotate a part while preserving the partition of connected terminals."""
    from .model import connectivity, on_wire

    original = part.x, part.y, part.rotation
    wire_count = len(project.wires)
    old_nodes = connectivity(project)
    terminals = [item for item in project.parts if item.kind != "N"]
    before = [old_nodes[pin] for item in terminals for pin in item.pins()]
    previous = part.pins()
    part.x, part.y, part.rotation = x, y, rotation
    try:
        for old, new in zip(previous, part.pins()):
            if old != new and any(on_wire(old, wire) for wire in project.wires):
                add_wire(project, old, new)
        new_nodes = connectivity(project)
        after = [new_nodes[pin] for item in terminals for pin in item.pins()]
        pairs = set(zip(before, after))
        if (len(pairs) != len(set(before)) or len(pairs) != len(set(after))
                or any((a == "0") != (b == "0") for a, b in pairs)):
            raise ValueError("This move would change electrical connectivity. Edit the wires first.")
    except (KeyError, ValueError):
        part.x, part.y, part.rotation = original
        del project.wires[wire_count:]
        raise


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
