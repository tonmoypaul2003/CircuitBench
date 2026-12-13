"""Digital table data shared by the desktop viewer and report export."""

from dataclasses import dataclass

from .digital import bits, STORAGE_GATES
from .digital_schematic import compile_design
from .state_diagram import observed_transitions


@dataclass(frozen=True)
class DigitalTable:
    headings: tuple[str, ...]
    rows: tuple[tuple, ...]
    explanation: str


def combinational_truth_table(project):
    """Enumerate inputs for native, untimed combinational designs."""
    design, _ = compile_design(project)
    if design.hdl_blocks or design.stimulus:
        raise ValueError("HDL and timed circuits use observed signal combinations.")
    outputs = tuple(dict.fromkeys(gate.output for gate in design.gates))
    if not outputs:
        raise ValueError("The schematic has no combinational outputs.")
    inputs = tuple(name for name in design.inputs if name != "0")
    evaluated = design.truth_table(outputs, max_input_bits=8, inputs=inputs)
    return DigitalTable((*inputs, *outputs), tuple(
        tuple(bits(values[name], design.nets[name]) for name in inputs)
        + tuple(result[name].upper() for name in outputs)
        for values, result in evaluated
    ), "Exhaustive native combinational truth table. Values are binary.")


def storage_signals(project, traces):
    """Return observed native memory outputs in elaborated device order."""
    try:
        design, _ = compile_design(project)
    except ValueError:
        return ()
    return tuple(dict.fromkeys(gate.output for gate in design.gates
                               if gate.kind in STORAGE_GATES and gate.output in traces))


def observed_tables(traces, names):
    """Build state and transition tables independently of the graph drawing limit."""
    names = tuple(names)
    states, edges, first = observed_transitions(traces, names, limit=1024)
    order = {state: f"S{i}" for i, state in enumerate(states)}
    truth = DigitalTable(("State", *names, "First seen (ps)"), tuple(
        (order[state], *state, time) for state, time in states.items()
    ), "Known signal combinations observed in this run. X and Z intervals are excluded.")
    transitions = DigitalTable(("Present state", "Present values", "Next state", "Next values",
                                "Occurrences", "First seen (ps)"), tuple(
        (order[a], " / ".join(a), order[b], " / ".join(b), count, first[a, b])
        for (a, b), count in edges.items()
    ), "Observed transitions. Value order: " + ", ".join(names) + ".")
    return truth, transitions
