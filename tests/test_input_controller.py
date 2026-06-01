import unittest

from scripts.flash import run_input_controller


class FakeTerminal:
    def __init__(self, keys):
        self.keys = list(keys)
        self.raw_entries = 0
        self.restored = False
        self.outputs = []

    def enter_raw_mode(self):
        self.raw_entries += 1

    def restore(self):
        self.restored = True

    def read_key(self):
        return self.keys.pop(0)

    def write(self, text):
        self.outputs.append(text)


class InputControllerTests(unittest.TestCase):
    def test_printable_characters_append_query_and_rerender(self):
        terminal = FakeTerminal(["b", "e", "\x1b"])

        result = run_input_controller(["alpha", "beta"], "sdf", terminal)

        self.assertIsNone(result)
        self.assertEqual(terminal.outputs[-1], "alpha\nseta")
        self.assertTrue(terminal.restored)

    def test_backspace_edits_query_and_rerenders(self):
        terminal = FakeTerminal(["b", "x", "\x7f", "e", "\x1b"])

        run_input_controller(["beta"], "sdf", terminal)

        self.assertEqual(terminal.outputs[-1], "seta")

    def test_escape_and_ctrl_c_cancel_without_selection(self):
        for cancel_key in ["\x1b", "\x03"]:
            with self.subTest(cancel_key=repr(cancel_key)):
                terminal = FakeTerminal(["b", cancel_key])

                self.assertIsNone(run_input_controller(["beta"], "asdf", terminal))

                self.assertTrue(terminal.restored)

    def test_eof_cancels_without_selection(self):
        terminal = FakeTerminal(["b", ""])

        self.assertIsNone(run_input_controller(["beta"], "asdf", terminal))

        self.assertTrue(terminal.restored)

    def test_arrow_escape_sequences_are_ignored_without_corrupting_query(self):
        terminal = FakeTerminal(["b", "\x1b[A", "e", "\x1b"])

        run_input_controller(["beta"], "sdf", terminal)

        self.assertEqual(terminal.outputs[-1], "seta")

    def test_visible_label_selects_match_and_restores_terminal(self):
        terminal = FakeTerminal(["b", "e", "s"])

        result = run_input_controller(["alpha", "beta"], "sdf", terminal)

        self.assertEqual(result, {"row": 1, "column": 0, "label": "s"})
        self.assertTrue(terminal.restored)

    def test_search_continuation_key_takes_precedence_over_visible_label(self):
        terminal = FakeTerminal(["b", "e", "s"])

        result = run_input_controller(["beta", "bravo"], "se", terminal)

        self.assertEqual(result, {"row": 0, "column": 0, "label": "s"})
        self.assertEqual(terminal.outputs[-1], "seta\nbravo")

    def test_enter_does_not_select_first_match(self):
        terminal = FakeTerminal(["b", "e", "\r", "s"])

        result = run_input_controller(["beta"], "sdf", terminal)

        self.assertEqual(result, {"row": 0, "column": 0, "label": "s"})
        self.assertEqual(terminal.outputs[-1], "seta")


if __name__ == "__main__":
    unittest.main()
