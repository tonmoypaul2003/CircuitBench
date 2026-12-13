"""Detached schematic selections for clipboard and duplicate operations."""
from copy import deepcopy
from dataclasses import dataclass
from .connectivity import wire_contacts


@dataclass
class Fragment:
    parts: list
    wires: list
    junctions: list
    markers: list
    notes: list
    colors: dict
    overrides: dict
    models: dict


def capture(project, parts, wires, junctions, markers, note=None):
    if note is not None:
        parts = wires = junctions = markers = ()
    if note is None and not (parts or wires or junctions or markers):
        return None
    chosen = [project.parts[i] for i in sorted(parts)]
    refs = {part.ref for part in chosen}
    colors = {ref: project.element_colors[ref] for ref in refs if ref in project.element_colors}
    if note is not None and f"text:{note}" in project.element_colors:
        colors[None] = project.element_colors[f"text:{note}"]
    models = {}
    for part in chosen:
        for attr in {"X": ("subcircuits",), "D": ("diode_models", "qucs_models")}.get(
                part.kind, ("device_models",) if part.kind in "QMJS" else ()):
            if part.value in getattr(project, attr):
                models[attr, part.value] = getattr(project, attr)[part.value]
    return deepcopy(Fragment(chosen, [project.wires[i] for i in sorted(wires)],
        [project.junctions[i] for i in sorted(junctions)],
        [m for i, m in enumerate(project.markers) if i in markers or m.get("ref") in refs],
        [project.annotations[note]] if note is not None else [], colors,
        {k:v for k,v in project.instance_variables.items() if k in refs}, models))


def free_offset(project, fragment):
    """Avoid joining existing wires or landing a contact on an existing pin."""
    def contacts(obj):
        return ({pin for part in obj.parts for pin in part.pins()}
                | set(obj.junctions) | {p for wire in obj.wires for p in wire})

    fixed, moving = contacts(project), contacts(fragment)
    centers = {(p.x, p.y) for p in project.parts}
    notes = {tuple(note[:2]) for note in project.annotations}
    for step in range(1, 257):
        for dx, dy in ((4*step, 4*step), (-4*step, 4*step), (4*step, -4*step)):
            if any((p.x+dx, p.y+dy) in centers for p in fragment.parts):
                continue
            if any((x+dx, y+dy) in notes for x,y,*_ in fragment.notes):
                continue
            shifted = {(x+dx,y+dy) for x,y in moving}
            if fixed & shifted or any(points for _, points in wire_contacts(project.wires, shifted)):
                continue
            if fragment.wires and any(points for _, points in wire_contacts(
                    fragment.wires, {(x-dx,y-dy) for x,y in fixed})):
                continue
            return dx, dy
    raise ValueError("No clear placement found for the copied selection.")


def paste(project, fragment):
    """Return a new document. No mutation escapes a rejected paste."""
    draft = deepcopy(project)
    item = deepcopy(fragment)
    dx, dy = free_offset(project, item)
    for (attr, name), model in item.models.items():
        if getattr(draft, attr).setdefault(name, model) != model:
            raise ValueError(f"The destination has a different model named {name}.")
    used = {p.ref.upper() for p in project.parts}
    renamed = {}
    for part in item.parts:
        ref = part.ref
        number = 1
        while part.ref.upper() in used:
            part.ref = f"{part.kind}{number}"
            number += 1
        used.add(part.ref.upper())
        renamed[ref] = part.ref
        part.x += dx
        part.y += dy
        if ref in item.overrides:
            draft.instance_variables[part.ref] = item.overrides[ref]
        if ref in item.colors:
            draft.element_colors[part.ref] = item.colors[ref]
    for part in item.parts:
        if part.kind in ("F","H","K"):
            part.value = " ".join(renamed.get(token,token) for token in part.value.split())
    for marker in item.markers:
        if "ref" in marker:
            marker["ref"] = renamed.get(marker["ref"],marker["ref"])
            if marker["ref"].upper() not in used:
                raise ValueError("Copy the measured component with its current marker.")
        else:
            marker["points"] = [[x+dx,y+dy] for x,y in marker["points"]]
    draft.parts.extend(item.parts)
    draft.wires.extend(tuple((x+dx,y+dy) for x,y in w) for w in item.wires)
    draft.junctions.extend((x+dx,y+dy) for x,y in item.junctions)
    draft.markers.extend(item.markers)
    for x,y,*rest in item.notes:
        if None in item.colors:
            draft.element_colors[f"text:{len(draft.annotations)}"] = item.colors[None]
        draft.annotations.append([x+dx,y+dy,*rest])
    return draft
