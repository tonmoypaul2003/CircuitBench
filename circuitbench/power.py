"""Electrical power calculated from transient terminal currents."""
from .model import connectivity
from .simulation import simulate_project
from .waveforms import bias_deck


def transient_rows(project, index, backend, *, cancel=None):
    deck,meta = bias_deck(project)
    plot = simulate_project(project, backend, deck=deck, timeout=20, cancel=cancel).plot
    columns = {n.lower():i for i,n in enumerate(plot.names)}
    nets = connectivity(project)
    pins = project.parts[index].pins()
    terminals = [(entry["pin"],columns[entry["vector"]]) for entry in meta["currents"] if entry["part"]==index]
    if not terminals or (len(pins)>2 and len(terminals)!=len(pins)):
        raise ValueError("Power requires independently measurable terminal currents.")
    voltages = [None if nets[p]=="0" else columns[f"v({nets[p]})"] for p in pins]
    rows = []
    for row in plot.rows:
        v = [row[c].real if c is not None else 0 for c in voltages]
        watts = sum(row[c].real*(v[i]-v[-1]) for i,c in terminals)
        rows.append([row[0],watts])
    return rows


def interval_power(rows, lo, hi):
    """Return time-weighted mean and peak power for sampled bounds."""
    points = [(row[0].real, row[1]) for row in rows if lo <= row[0].real <= hi]
    if len(points) < 2 or points[-1][0] <= points[0][0]:
        raise ValueError("Select at least two transient samples.")
    area = sum((b-a)*(u+v)/2 for (a,u),(b,v) in zip(points,points[1:]))
    return area/(points[-1][0]-points[0][0]), max(v for _,v in points)
