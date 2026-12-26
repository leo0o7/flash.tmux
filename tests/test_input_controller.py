import unittest
from unittest.mock import patch

import scripts.flash as flash

from scripts.flash import normalize_visible_lines, run_input_controller


DIM = "\x1b[2m"
RESET = "\x1b[0m"
MATCH = "\x1b[38;2;255;209;102m"
LABEL = "\x1b[38;2;29;31;33m\x1b[48;2;235;107;100m"


def label_text(label):
    return LABEL + label + RESET + DIM + MATCH


MATCHED_BETA = DIM + MATCH + label_text("s") + "e" + RESET + DIM + "ta" + RESET


class FakeTerminal:
    def __init__(self, keys):
        self.keys = list(keys)
        self.raw_entries = 0
        self.restored = False
        self.outputs = []
        self.extendeds = []

    def enter_raw_mode(self):
        self.raw_entries += 1

    def restore(self):
        self.restored = True

    def read_key(self):
        return self.keys.pop(0)

    def write(self, text, query="", extended=None):
        self.outputs.append(text)
        self.extendeds.append(extended)


def one_key_match(row, column, key):
    return {
        "pane_id": None,
        "row": row,
        "column": column,
        "global_row": row,
        "global_column": column,
        "primary": key,
        "secondary": None,
    }


class InputControllerTests(unittest.TestCase):
    def test_printable_characters_append_query_and_rerender(self):
        terminal = FakeTerminal(["b", "e", "\x1b"])

        lines = normalize_visible_lines("alpha\nbeta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertIsNone(result)
        self.assertEqual(
            terminal.outputs[-1],
            DIM + "alpha" + RESET + "\n" + MATCHED_BETA,
        )
        self.assertTrue(terminal.restored)

    def test_backspace_edits_query_and_rerenders(self):
        terminal = FakeTerminal(["b", "x", "\x7f", "e", "\x1b"])

        lines = normalize_visible_lines("beta")
        run_input_controller(lines, "sdf", terminal)

        self.assertEqual(
            terminal.outputs[-1],
            MATCHED_BETA,
        )

    def test_escape_and_ctrl_c_cancel_without_selection(self):
        for cancel_key in ["\x1b", "\x03"]:
            with self.subTest(cancel_key=repr(cancel_key)):
                terminal = FakeTerminal(["b", cancel_key])

                lines = normalize_visible_lines("beta")
                self.assertIsNone(run_input_controller(lines, "asdf", terminal))

                self.assertTrue(terminal.restored)

    def test_eof_cancels_without_selection(self):
        terminal = FakeTerminal(["b", ""])

        lines = normalize_visible_lines("beta")
        self.assertIsNone(run_input_controller(lines, "asdf", terminal))

        self.assertTrue(terminal.restored)

    def test_arrow_escape_sequences_are_ignored_without_corrupting_query(self):
        terminal = FakeTerminal(["b", "\x1b[A", "e", "\x1b"])

        lines = normalize_visible_lines("beta")
        run_input_controller(lines, "sdf", terminal)

        self.assertEqual(
            terminal.outputs[-1],
            MATCHED_BETA,
        )

    def test_visible_label_selects_match_and_restores_terminal(self):
        terminal = FakeTerminal(["b", "e", "s"])

        lines = normalize_visible_lines("alpha\nbeta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertEqual(result, one_key_match(1, 0, "s"))
        self.assertTrue(terminal.restored)

    def test_search_continuation_key_takes_precedence_over_visible_label(self):
        terminal = FakeTerminal(["b", "e", "s"])

        lines = normalize_visible_lines("beta\nbravo")
        result = run_input_controller(lines, "se", terminal)

        self.assertEqual(result, one_key_match(0, 0, "s"))
        self.assertEqual(
            terminal.outputs[-1],
            MATCHED_BETA + "\n" + DIM + "bravo" + RESET,
        )

    def test_enter_does_not_select_first_match(self):
        terminal = FakeTerminal(["b", "e", "\r", "s"])

        lines = normalize_visible_lines("beta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertEqual(result, one_key_match(0, 0, "s"))
        self.assertEqual(
            terminal.outputs[-1],
            MATCHED_BETA,
        )

    def test_can_skip_initial_draw_when_popup_already_rendered_it(self):
        terminal = FakeTerminal(["b", "e", "\x1b"])

        lines = normalize_visible_lines("beta")
        run_input_controller(lines, "sdf", terminal, draw_initial=False)

        self.assertEqual(len(terminal.outputs), 2)
        self.assertEqual(
            terminal.outputs[0],
            DIM + MATCH + label_text("s") + RESET + DIM + "eta" + RESET,
        )


class ExtendedInputControllerTests(unittest.TestCase):
    QUERY_KEYS = ["t", "a", "r", "g", "e", "t"]

    def test_switching_prefix_does_not_repeat_the_search(self):
        terminal = FakeTerminal(["x", "a", "\x7f", "a", "b"])
        with patch.object(flash, "search_composite", wraps=flash.search_composite) as search:
            result = run_input_controller(normalize_visible_lines("x x x"), "ab", terminal)
        self.assertEqual(result["column"], 4)
        self.assertEqual(search.call_count, 1)

    def test_two_key_token_selects_its_target(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "b", "\x1b"])

        lines = normalize_visible_lines("target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertEqual(
            result,
            {
                "pane_id": None,
                "row": 0,
                "column": 14,
                "global_row": 0,
                "global_column": 14,
                "primary": "a",
                "secondary": "b",
            },
        )

    def test_shared_prefix_enter_confirms_one_key_target(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "\r", "\x1b"])

        lines = normalize_visible_lines("target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertEqual(result, one_key_match(0, 0, "a"))

    def test_repeated_primary_key_confirms_shared_one_key_target(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "a", "\x1b"])

        lines = normalize_visible_lines("target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertEqual(result, one_key_match(0, 0, "a"))

    def test_extended_backspace_returns_to_primary_without_query_change(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "\x7f", "x", "\x1b"])

        lines = normalize_visible_lines("target target target")
        run_input_controller(lines, "ab", terminal)

        self.assertEqual(
            terminal.outputs[-1],
            DIM + "target target target" + RESET,
        )
        self.assertIsNone(terminal.extendeds[-1])

    def test_extended_unrelated_printable_returns_to_primary_as_query(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "x", "t", "\x1b"])

        lines = normalize_visible_lines("target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertIsNone(result)
        self.assertIsNone(terminal.extendeds[-1])

    def test_extended_escape_and_ctrl_c_cancel(self):
        for cancel_key in ["\x1b", "\x03"]:
            with self.subTest(cancel_key=repr(cancel_key)):
                terminal = FakeTerminal(self.QUERY_KEYS + ["a", cancel_key])

                lines = normalize_visible_lines("target target target")
                self.assertIsNone(run_input_controller(lines, "ab", terminal))
                self.assertTrue(terminal.restored)

    def test_extended_eof_cancels(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", ""])

        lines = normalize_visible_lines("target target target")
        self.assertIsNone(run_input_controller(lines, "ab", terminal))

    def test_extended_arrow_sequences_stay_in_extended_state(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "\x1b[A", "b", "\x1b"])

        lines = normalize_visible_lines("target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertEqual(result["primary"], "a")
        self.assertEqual(result["secondary"], "b")

    def test_extended_state_is_reported_to_the_prompt(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["a", "\x1b"])

        lines = normalize_visible_lines("target target target")
        run_input_controller(lines, "ab", terminal)

        self.assertEqual(terminal.extendeds[-1], "a")

    def test_dense_single_pane_gets_two_key_selection(self):
        terminal = FakeTerminal(self.QUERY_KEYS + ["b", "a", "\x1b"])

        lines = normalize_visible_lines("target target target target")
        result = run_input_controller(lines, "ab", terminal)

        self.assertEqual(result["primary"], "b")
        self.assertEqual(result["secondary"], "a")
        self.assertEqual(result["column"], 21)


if __name__ == "__main__":
    unittest.main()
