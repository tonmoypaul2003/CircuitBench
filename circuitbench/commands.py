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
