import unittest

from scripts.flash import normalize_visible_lines, run_input_controller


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

    def write(self, text, query=""):
        self.outputs.append(text)


class InputControllerTests(unittest.TestCase):
    def test_printable_characters_append_query_and_rerender(self):
        terminal = FakeTerminal(["b", "e", "\x1b"])

        lines = normalize_visible_lines("alpha\nbeta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertIsNone(result)
        self.assertEqual(
            terminal.outputs[-1],
            "\x1b[2malpha\x1b[0m\n\x1b[2m\x1b[1;33mse\x1b[0m\x1b[2mta\x1b[0m",
        )
        self.assertTrue(terminal.restored)

    def test_backspace_edits_query_and_rerenders(self):
        terminal = FakeTerminal(["b", "x", "\x7f", "e", "\x1b"])

        lines = normalize_visible_lines("beta")
        run_input_controller(lines, "sdf", terminal)

        self.assertEqual(
            terminal.outputs[-1],
            "\x1b[2m\x1b[1;33mse\x1b[0m\x1b[2mta\x1b[0m",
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
            "\x1b[2m\x1b[1;33mse\x1b[0m\x1b[2mta\x1b[0m",
        )

    def test_visible_label_selects_match_and_restores_terminal(self):
        terminal = FakeTerminal(["b", "e", "s"])

        lines = normalize_visible_lines("alpha\nbeta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertEqual(result, {"row": 1, "column": 0, "label": "s"})
        self.assertTrue(terminal.restored)

    def test_search_continuation_key_takes_precedence_over_visible_label(self):
        terminal = FakeTerminal(["b", "e", "s"])

        lines = normalize_visible_lines("beta\nbravo")
        result = run_input_controller(lines, "se", terminal)

        self.assertEqual(result, {"row": 0, "column": 0, "label": "s"})
        self.assertEqual(
            terminal.outputs[-1],
            "\x1b[2m\x1b[1;33mse\x1b[0m\x1b[2mta\x1b[0m\n\x1b[2mbravo\x1b[0m",
        )

    def test_enter_does_not_select_first_match(self):
        terminal = FakeTerminal(["b", "e", "\r", "s"])

        lines = normalize_visible_lines("beta")
        result = run_input_controller(lines, "sdf", terminal)

        self.assertEqual(result, {"row": 0, "column": 0, "label": "s"})
        self.assertEqual(
            terminal.outputs[-1],
            "\x1b[2m\x1b[1;33mse\x1b[0m\x1b[2mta\x1b[0m",
        )

    def test_can_skip_initial_draw_when_popup_already_rendered_it(self):
        terminal = FakeTerminal(["b", "e", "\x1b"])

        lines = normalize_visible_lines("beta")
        run_input_controller(lines, "sdf", terminal, draw_initial=False)

        self.assertEqual(len(terminal.outputs), 2)
        self.assertEqual(
            terminal.outputs[0],
            "\x1b[2m\x1b[1;33ms\x1b[0m\x1b[2meta\x1b[0m",
        )


if __name__ == "__main__":
    unittest.main()
