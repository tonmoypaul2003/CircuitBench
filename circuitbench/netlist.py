"""Public SPICE compilation and export."""
from pathlib import Path
from .circuit import active
from .model import netlist


def generate(project=None):
    return netlist(active() if project is None else project)


def export(path, project=None):
    Path(path).write_text(generate(project), encoding="ascii")
