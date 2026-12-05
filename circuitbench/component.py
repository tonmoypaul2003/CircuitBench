"""Public component queries."""
from .circuit import active


def list(project=None):
    return tuple((active() if project is None else project).parts)


def get(reference, project=None):
    for component in list(project):
        if component.ref.casefold() == reference.casefold():
            return component
    raise KeyError(reference)


def edit(reference, project=None, *, new_reference=None, value=None):
    """Validate and edit a component, retaining associated markers and variables."""
    from .commands import edit_part
    from .circuit import active
    return edit_part(active() if project is None else project, reference,
                     new_reference=new_reference, value=value)
