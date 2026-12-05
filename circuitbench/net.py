"""Public electrical net queries."""
from .circuit import active
from .model import connectivity


def list(project=None):
    return tuple(sorted(set(connectivity(active() if project is None else project).values())))


def get(name, project=None):
    points = tuple(point for point, net in connectivity(active() if project is None else project).items()
                   if net.casefold() == name.casefold())
    if not points:
        raise KeyError(name)
    return points
