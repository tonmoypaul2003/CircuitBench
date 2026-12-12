"""Bind digital tables to the captured run and its selected state signals."""

from circuitbench.digital_tables import combinational_truth_table, observed_tables
from circuitbench.model import Project


TRUTH_TABLE = "Digital truth table"
STATE_TABLE = "State transition truth table"


def selected_signals(editor, traces):
    selection = getattr(editor, "state_table_selection", None)
    return tuple(selection[1]) if selection is not None and selection[0] is traces else tuple(traces)


def captured_project(editor):
    revision = getattr(editor, "digital_revision", None)
    return Project.load(revision) if revision else editor.project


def digital_table(editor, traces, names, title):
    if title == TRUTH_TABLE:
        try:
            return combinational_truth_table(captured_project(editor))
        except ValueError:
            pass
    truth, states = observed_tables(traces, names)
    return truth if title == TRUTH_TABLE else states
