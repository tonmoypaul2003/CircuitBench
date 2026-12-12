"""Infer state transitions observed in a digital simulation trace."""

from collections import Counter
from heapq import merge
from itertools import groupby


def observed_transitions(traces, signals, *, limit=24):
    """Return states, edge counts and first observed times in picoseconds.

    Apply simultaneous signal updates atomically. Ignore unknown or incomplete
    states and break the transition chain across those intervals.
    """
    signals = tuple(signals)
    if not signals or len(set(signals)) != len(signals) or any(s not in traces for s in signals):
        raise ValueError("Choose distinct state signals from the captured trace.")
    values = {}
    states = {}
    edges = Counter()
    first = {}
    previous = None

    def stream(signal):
        return ((time, signal, str(value).lower()) for time, value in traces[signal])

    for time, changes in groupby(merge(*(stream(signal) for signal in signals),
                                       key=lambda event: event[0]), key=lambda event: event[0]):
        values.update((signal, value) for _, signal, value in changes)
        state = tuple(values.get(signal, "x") for signal in signals)
        if any(not value or set(value) - {"0", "1"} for value in state):
            previous = None
            continue
        if state not in states:
            if len(states) >= limit:
                raise ValueError(f"More than {limit} observed states. Choose fewer state signals.")
            states[state] = time
        if previous is not None and previous != state:
            edge = (previous, state)
            edges[edge] += 1
            first.setdefault(edge, time)
        previous = state
    return states, edges, first
