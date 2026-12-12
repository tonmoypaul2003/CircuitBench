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


    def test_observed_tables_share_state_ids_and_preserve_signal_order(self):
        from circuitbench.digital_tables import observed_tables

        traces = {"q": [(0, "0"), (10, "1"), (20, "0")],
                  "clk": [(0, "0"), (10, "1"), (20, "0")]}
        truth, transition = observed_tables(traces, ["q", "clk"])
        self.assertEqual(truth.headings, ("State", "q", "clk", "First seen (ps)"))
        self.assertEqual(truth.rows, (("S0", "0", "0", 0), ("S1", "1", "1", 10)))
        self.assertEqual(transition.rows[0], ("S0", "0 / 0", "S1", "1 / 1", 1, 10))

    def test_truth_table_can_hold_reference_input_fixed(self):
        from circuitbench.digital import Design

        design = Design()
        design.input("0")
        design.input("a")
        design.gate("OR", ("0", "a"), "out")
        self.assertEqual(list(design.truth_table(["out"], inputs=["a"])),
                         [({"a": 0}, {"out": "0"}), ({"a": 1}, {"out": "1"})])
