"""Shared typed interfaces for embedded schematic definitions."""

from dataclasses import dataclass
import json
from uuid import uuid4

from .model import PORT_SIDES, Project, connectivity, reusable_subcircuit


@dataclass(frozen=True)
class Port:
    id: str
    name: str
    net: str
    side: str
    domain: str = "analog"
    direction: str = "Passive"
    width: int = 1
    description: str = ""

    @classmethod
    def read(cls, row):
        return cls(row.get("id", row["name"].casefold()), row["name"], row["net"], row["side"],
                   row.get("domain","analog"), row.get("direction","Passive"), row.get("width",1),
                   row.get("description",""))


@dataclass(frozen=True)
class Instance:
    reference: str
    definition: str

    @classmethod
    def read(cls, part):
        if part.kind != "X":
            raise ValueError("Select a schematic subcircuit instance.")
        return cls(part.ref,part.value)


def domains(project, depth=0):
    if depth>8:
        raise ValueError("Subcircuits can be nested up to eight levels.")
    result = set()
    for part in project.parts:
        if part.kind in ("G","N"):
            continue
        if part.kind=="DL":
            result.add("hdl" if part.value=="HDL" else "digital")
        elif part.kind=="X":
            model = project.subcircuits[part.value]
            if "source" in model:
                child = Project.load(json.dumps(model["source"]))
                result.update(domains(child,depth+1))
            else:
                result.add("analog")
        else:
            result.add("analog")
    return result


def child_project(project, part):
    instance = Instance.read(part)
    model = project.subcircuits[instance.definition]
    if "source" not in model:
        raise ValueError("This SPICE library model has no editable schematic.")
    return Project.load(json.dumps(model["source"]))


def new_definition(project):
    names = project.subcircuits
    index = next(i for i in range(1,len(names)+2) if f"BLOCK{i}" not in names)
    child = Project(subcircuit_design={"name":f"BLOCK{index}","ports":[]})
    name, model = reusable_subcircuit(child)
    names[name] = model
    return name


def update_definition(parent, name, child):
    """Validate a draft and update all instances atomically after attachment checks."""
    from .model import on_wire

    old = parent.subcircuits[name]
    previous = Project.load(json.dumps(old["source"]))
    old_ports = [Port.read(row) for row in previous.subcircuit_design["ports"]]
    child = Project.load(child.dump())
    child.subcircuit_design["name"] = name
    for row in child.subcircuit_design["ports"]:
        row.setdefault("id",next((port.id for port in old_ports if port.name==row["name"]),None)
                       or uuid4().hex)
    _, model = reusable_subcircuit(child)
    new_ports = [Port.read(row) for row in child.subcircuit_design["ports"]]
    by_id = {port.id: i for i,port in enumerate(new_ports)}
    from dataclasses import replace
    updates = []
    for part in parent.parts:
        if part.kind!="X" or part.value!=name:
            continue
        draft = replace(part,port_names=model["ports"].copy(),port_sides=model["sides"].copy())
        for port, point in zip(old_ports,part.pins()):
            attached = (any(on_wire(point,wire) for wire in parent.wires)
                        or point in parent.junctions
                        or any(point in other.pins() for other in parent.parts if other is not part))
            index = by_id.get(port.id)
            if attached and (index is None or draft.pins()[index]!=point or new_ports[index].width!=port.width
                             or new_ports[index].domain!=port.domain):
                raise ValueError(f"{part.ref}.{port.name} is connected. Disconnect it before moving, "
                                 "removing or changing its electrical interface.")
        updates.append((part,draft))
    parent.subcircuits[name] = model
    for part,draft in updates:
        part.port_names,part.port_sides = draft.port_names,draft.port_sides


def import_definition(parent, source):
    """Embed a port-defined CWB project, allocating a fresh definition name if needed."""
    child = Project.load(source.dump())
    if child.subcircuit_design is None:
        raise ValueError("Map the source schematic's external ports first.")
    name = child.subcircuit_design["name"]
    if name in parent.subcircuits:
        base = name[:34]
        index = 2
        while f"{base}_{index}" in parent.subcircuits:
            index += 1
        child.subcircuit_design["name"] = f"{base}_{index}"
    name, model = reusable_subcircuit(child)
    parent.subcircuits[name] = model
    return name
