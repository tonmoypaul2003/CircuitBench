"""Public component queries."""
from .circuit import active


def list(project=None):
    return tuple((active() if project is None else project).parts)


def get(reference, project=None):
    for component in list(project):
        if component.ref.casefold() == reference.casefold():
            return component
    raise KeyError(reference)
