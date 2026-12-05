"""Combining saved and parametric simulation results."""
from .waveforms import Plot
from .waveform_math import sample


def common_vectors(runs):
    first = runs[0][1]
    if len(first.rows)*(1+len(runs)) > 2_000_000:
        raise ValueError("Comparison exceeds the plot size limit.")
    common = [s for s in first.names if all(s in p.names for _, p in runs)]
    op = "operating point" in first.title.lower()
    if not op:
        common = [s for s in common if s != first.names[0]]
    return common


def overlay_plot(runs, title, signals):
    """Align traces on the first sweep axis, preserving existing interpolation."""
    first = runs[0][1]
    op = "operating point" in first.title.lower()
    if len(first.rows)*(1+len(runs)*len(signals))>2_000_000:
        raise ValueError("Comparison exceeds the plot size limit.")
    xs = [r[0].real for r in first.rows]
    rows = [[x] for x in xs]
    for label, plot in runs:
        if plot.title != first.title or plot.names[0] != first.names[0]:
            raise ValueError("Choose runs of the same analysis.")
        axis = [r[0].real for r in plot.rows]
        if not op and axis != xs and any(a >= b for a,b in zip(axis, axis[1:])):
            raise ValueError("Resampling requires an increasing sweep.")
        for signal in signals:
            ys = [r[plot.names.index(signal)] for r in plot.rows]
            for i,row in enumerate(rows):
                row.append(ys[i] if op or xs == axis else sample(axis,ys,xs[i]))
    names = [first.names[0]]+[f"{signal} [{label}]" for label,_ in runs for signal in signals]
    suffix = " operating point" if op else " · AC" if first.names[0].lower()=="frequency" else ""
    units = [first.units[first.names.index(signal)] for _,_plot in runs for signal in signals]
    return Plot(title+suffix,names,[first.units[0]]+units,rows)
