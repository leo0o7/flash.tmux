import os
import tempfile
import unittest

from scripts.flash import (
    build_capture_visible_viewport_command,
    build_move_copy_mode_cursor_command,
    build_pane_geometry_command,
    build_popup_command,
    run_popup,
)


class FakeTerminal:
    def __init__(self, keys):
        self.keys = list(keys)
        self.restored = False
        self.outputs = []

    def enter_raw_mode(self):
        pass

    def restore(self):
        self.restored = True

    def read_key(self):
        return self.keys.pop(0)

    def write(self, text):
        self.outputs.append(text)


class TmuxPopupTests(unittest.TestCase):
    def test_capture_visible_viewport_command_does_not_join_wrapped_lines(self):
        command = build_capture_visible_viewport_command("%1")

        self.assertEqual(command, ["tmux", "capture-pane", "-p", "-t", "%1"])
        self.assertNotIn("-J", command)

    def test_popup_command_runs_borderless_over_target_pane(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/flash capture",
            {"left": "1", "top": "2", "width": "80", "height": "24"},
        )

        self.assertEqual(command[:5], ["tmux", "display-popup", "-t", "%1", "-B"])
        self.assertIn("-E", command)
        self.assertIn("1", command)
        self.assertIn("2", command)
        self.assertIn("80", command)
        self.assertIn("24", command)
        self.assertIn("python3 /plugin/scripts/flash.py --popup", command[-1])
        self.assertIn("--capture-file '/tmp/flash capture'", command[-1])

    def test_pane_geometry_command_queries_expanded_popup_coordinates(self):
        command = build_pane_geometry_command("%1")

        self.assertEqual(
            command,
            [
                "tmux",
                "display-message",
                "-p",
                "-t",
                "%1",
                "#{pane_left} #{pane_top} #{pane_width} #{pane_height}",
            ],
        )

    def test_move_cursor_command_moves_from_visible_top_left_without_copying(self):
        command = build_move_copy_mode_cursor_command("%1", {"row": 2, "column": 3})

        self.assertEqual(
            command,
            [
                "tmux",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "top-line",
                ";",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "start-of-line",
                ";",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "-N",
                "2",
                "cursor-down",
                ";",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "-N",
                "3",
                "cursor-right",
            ],
        )
        self.assertNotIn("copy-selection", command)
        self.assertNotIn("begin-selection", command)

    def test_move_cursor_command_omits_zero_row_and_column_motion(self):
        command = build_move_copy_mode_cursor_command("%1", {"row": 0, "column": 0})

        self.assertEqual(
            command,
            [
                "tmux",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "top-line",
                ";",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "start-of-line",
            ],
        )
        self.assertNotIn("cursor-down", command)
        self.assertNotIn("cursor-right", command)

    def test_popup_selection_moves_real_copy_mode_cursor(self):
        calls = []
        capture_file = self.write_capture_file("alpha\nbeta")
        terminal = FakeTerminal(["b", "e", "s"])

        try:
            run_popup(
                capture_file,
                "%1",
                "sdf",
                terminal,
                lambda command, **kwargs: calls.append((command, kwargs)),
            )
        finally:
            os.unlink(capture_file)

        self.assertEqual(
            calls,
            [
                (
                    build_move_copy_mode_cursor_command(
                        "%1", {"row": 1, "column": 0, "label": "s"}
                    ),
                    {"check": True},
                )
            ],
        )

    def test_popup_cancellation_does_not_move_cursor(self):
        calls = []
        capture_file = self.write_capture_file("alpha\nbeta")
        terminal = FakeTerminal(["b", "e", "\x1b"])

        try:
            run_popup(
                capture_file,
                "%1",
                "sdf",
                terminal,
                lambda command, **kwargs: calls.append((command, kwargs)),
            )
        finally:
            os.unlink(capture_file)

        self.assertEqual(calls, [])

    def write_capture_file(self, text):
        with tempfile.NamedTemporaryFile("w", delete=False) as capture_file:
            capture_file.write(text)
            return capture_file.name


if __name__ == "__main__":
    unittest.main()
