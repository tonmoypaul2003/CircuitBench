"""Select the state signals for an observed digital graph."""

from PyQt6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout

from circuitbench.digital_schematic import digital_net_names
from circuitbench.state_diagram import observed_transitions


_STORAGE = frozenset({"DFF", "JKFF", "TFF", "SRFF", "LATCH", "SRLATCH", "COUNTER"})


def default_signals(project, traces):
    if not traces:
        raise ValueError("Run a digital timing simulation or capture an interactive run first.")
    nets = digital_net_names(project)
    storage, clocks = set(), set()
    for part in project.parts:
        if part.kind != "DL":
            continue
        pins = part.pins()
        if part.value in _STORAGE:
            storage.add(nets.get(pins[-1]))
        elif part.value == "CLOCK":
            clocks.add(nets.get(pins[0]))

    varying, stable = [], []
    for name, events in traces.items():
        if name == "0" or name in clocks:
            continue
        first = None
        for _, value in events:
            if not value or set(value) - {"0", "1"}:
                continue
            if first is None:
                first = value
            elif value != first:
                varying.append(name)
                break
        else:
            if first is not None:
                stable.append(name)

    primary = sorted(storage.intersection(varying + stable))
    candidates = primary or sorted(varying, key=lambda name: ("." in name, name.casefold()))
    candidates += [name for name in sorted(stable) if name not in candidates]
    if not candidates:
        candidates = list(traces)
    chosen = []
    selected_graph = None
    for name in candidates:
        try:
            trial = observed_transitions(traces, [*chosen, name])
        except ValueError:
            continue
        if trial[0]:
            chosen.append(name)
            selected_graph = trial
            # Leave more complex combinations available for manual selection.
            if len(chosen) == min(6, max(1, len(primary or varying))):
                break
    if selected_graph is None:
        raise ValueError("No captured signal can produce a known state graph within the state limit.")
    return chosen, selected_graph


def state_controls(dialog, layout, traces, names, update):
    row = QHBoxLayout()
    included, available = QListWidget(), QListWidget()
    for title, widget in (("Included state signals", included), ("Available signals", available)):
        group = QVBoxLayout()
        label = QLabel(title)
        label.setBuddy(widget)
        group.addWidget(label)
        widget.setAccessibleName(title)
        widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        widget.setMaximumHeight(100)
        group.addWidget(widget, 1)
        row.addLayout(group, 1)
    layout.addLayout(row)

    controls = QHBoxLayout()
    add, drop = QPushButton("Add selected"), QPushButton("Drop selected")
    controls.addWidget(add)
    controls.addWidget(drop)
    status = QLabel("Generated from the captured run. Add or drop signals to redraw.")
    status.setWordWrap(True)
    layout.addLayout(controls)
    layout.addWidget(status)

    def refresh():
        included.clear()
        available.clear()
        included.addItems(names)
        available.addItems(sorted(set(traces) - set(names), key=str.casefold))

    def select(add_signals):
        widget = available if add_signals else included
        picked = {item.text() for item in widget.selectedItems()}
        if not picked:
            return
        selected = ([*names, *sorted(picked, key=str.casefold)] if add_signals
                    else [name for name in names if name not in picked])
        try:
            data = observed_transitions(traces, selected)
            if not data[0]:
                raise ValueError("These signals have no simultaneous known state.")
        except ValueError as error:
            status.setText(str(error))
            return
        names[:] = selected
        update(names, data)
        refresh()
        status.setText(f"{len(names)} state signals · {len(data[0])} observed states")

    add.clicked.connect(lambda: select(True))
    drop.clicked.connect(lambda: select(False))
    refresh()
