import unittest

from circuitbench.state_diagram import observed_transitions


class ObservedStatesTests(unittest.TestCase):
    def test_merge_simultaneous_updates_and_break_chain_on_unknown_state(self):
        traces = {
            "a": [(0, "0"), (1, "1"), (2, "x"), (3, "0"), (4, "1"), (5, "0"), (6, "1")],
            "b": [(0, "0"), (1, "1"), (3, "0"), (4, "1"), (5, "0"), (6, "1")],
        }
        low, high = ("0", "0"), ("1", "1")
        states, edges, first = observed_transitions(traces, ("a", "b"))
        self.assertEqual(states, {low: 0, high: 1})
        self.assertEqual(edges, {(low, high): 3, (high, low): 1})
        self.assertEqual(first, {(low, high): 1, (high, low): 5})

    def test_unknown_signal_and_state_limit_are_reported(self):
        traces = {"q": [(0, "0"), (1, "1")]}
        with self.assertRaisesRegex(ValueError, "distinct state signals"):
            observed_transitions(traces, ["missing"])
        with self.assertRaisesRegex(ValueError, "More than 1"):
            observed_transitions(traces, ["q"], limit=1)
