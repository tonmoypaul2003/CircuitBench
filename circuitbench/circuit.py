"""Public circuit loading, storage and verification."""
from dataclasses import dataclass
from pathlib import Path

from .model import Project, connectivity, netlist


@dataclass(frozen=True)
class Validation:
    errors: tuple[str, ...] = ()

    @property
    def valid(self):
        return not self.errors


def load(path):
    return Project.load(Path(path).read_text(encoding="utf-8-sig"))


def construct(path=None, *, session=None):
    from . import default_session
    context = session if session is not None else default_session()
    return context.activate(load(path) if path is not None else Project())


def active(*, session=None):
    from . import default_session
    return (session if session is not None else default_session()).require_project()


def describe(project=None):
    project = active() if project is None else project
    return {"components": len(project.parts), "nets": len(set(connectivity(project).values())),
            "profiles": tuple(project.profiles), "active_profile": project.active}


def validate(project=None):
    project = active() if project is None else project
    try:
        netlist(project)
    except (ValueError, TypeError, KeyError) as error:
        return Validation((str(error),))
    return Validation()


def save(path, project=None):
    project = active() if project is None else project
    project.save(Path(path))


def move(dx, dy, *, parts=(), wires=(), junctions=(), project=None):
    """Return a translated copy. Selection arguments contain collection indices or points."""
    from .commands import routed_move

    project = active() if project is None else project
    draft, error = routed_move(project, set(parts), set(wires), set(junctions), dx, dy)
    if draft is None:
        raise ValueError(error)
    return draft
