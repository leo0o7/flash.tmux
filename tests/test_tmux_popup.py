import os
import tempfile
import unittest
from types import SimpleNamespace

from scripts.flash import (
    build_capture_visible_viewport_command,
    build_copy_cursor_position_command,
    build_copy_mode_viewport_command,
    build_move_copy_mode_cursor_column_command,
    build_move_copy_mode_cursor_row_command,
    build_pane_geometry_command,
    build_popup_command,
    get_copy_mode_viewport,
    popup_bottom_edge,
    run_popup,
    StyleConfig,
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

    def write(self, text, query="", extended=None):
        self.outputs.append(text)


class TmuxPopupTests(unittest.TestCase):
    def test_capture_visible_viewport_command_does_not_join_wrapped_lines(self):
        command = build_capture_visible_viewport_command("%1")

        self.assertEqual(command, ["tmux", "capture-pane", "-p", "-e", "-t", "%1"])
        self.assertNotIn("-J", command)

    def test_capture_visible_viewport_command_uses_copy_mode_scroll_range(self):
        command = build_capture_visible_viewport_command(
            "%1", {"height": 10, "scroll_position": 10}
        )

        self.assertEqual(
            command,
            ["tmux", "capture-pane", "-p", "-e", "-S", "-10", "-E", "-1", "-t", "%1"],
        )
        self.assertNotIn("-J", command)

    def test_capture_visible_viewport_command_omits_scroll_range_at_bottom(self):
        command = build_capture_visible_viewport_command(
            "%1", {"height": 10, "scroll_position": 0}
        )

        self.assertEqual(command, ["tmux", "capture-pane", "-p", "-e", "-t", "%1"])

    def test_copy_mode_viewport_command_reads_height_and_scroll_position(self):
        command = build_copy_mode_viewport_command("%1")

        self.assertEqual(
            command,
            [
                "tmux",
                "display-message",
                "-p",
                "-t",
                "%1",
                "#{pane_height} #{scroll_position}",
            ],
        )

    def test_copy_mode_viewport_defaults_empty_scroll_position_to_bottom(self):
        def fake_run(command, **kwargs):
            return SimpleNamespace(stdout="50 \n")

        viewport = get_copy_mode_viewport("%1", fake_run)

        self.assertEqual(viewport, {"height": 50, "scroll_position": 0})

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
        self.assertIn("26", command)
        self.assertIn("80", command)
        self.assertIn("24", command)
        self.assertIn("printf %s", command[-1])
        self.assertIn("python3 /plugin/scripts/flash.py --popup", command[-1])
        self.assertIn("--capture-file '/tmp/flash capture'", command[-1])
        self.assertIn("--initial-frame-rendered", command[-1])

    def test_popup_y_position_uses_bottom_edge_not_top(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/capture",
            {"left": "1", "top": "13", "width": "80", "height": "11"},
        )

        y_index = command.index("-y")
        self.assertEqual(command[y_index + 1], "24")
        self.assertNotIn("13", command[y_index : y_index + 2])

    def test_popup_y_position_top_pane_still_covers_pane(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/capture",
            {"left": "0", "top": "0", "width": "80", "height": "11"},
        )

        y_index = command.index("-y")
        self.assertEqual(command[y_index + 1], "11")

    def test_popup_bottom_edge_adds_height_to_top(self):
        self.assertEqual(popup_bottom_edge({"top": "13", "height": "11"}), "24")
        self.assertEqual(popup_bottom_edge({"top": "0", "height": "24"}), "24")

    def test_popup_command_passes_style_options_to_subprocess(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/capture",
            {"left": "1", "top": "2", "width": "80", "height": "24"},
            style=StyleConfig(
                label_bg="#112233",
                label_fg="#aabbcc",
                match_fg="#445566",
                match_bg="#778899",
                prompt_bg="#abcdef",
                prompt_fg="#123456",
                backdrop_style="none",
            ),
        )

        self.assertIn("--label-bg '#112233'", command[-1])
        self.assertIn("--label-fg '#aabbcc'", command[-1])
        self.assertIn("--match-fg '#445566'", command[-1])
        self.assertIn("--match-bg '#778899'", command[-1])
        self.assertIn("--prompt-bg '#abcdef'", command[-1])
        self.assertIn("--prompt-fg '#123456'", command[-1])
        self.assertIn("--backdrop-style none", command[-1])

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

    def test_copy_cursor_position_command_reads_live_copy_mode_cursor(self):
        command = build_copy_cursor_position_command("%1")

        self.assertEqual(
            command,
            [
                "tmux",
                "display-message",
                "-p",
                "-t",
                "%1",
                "#{copy_cursor_y} #{copy_cursor_x}",
            ],
        )

    def test_move_cursor_row_command_moves_relative_without_copying(self):
        command = build_move_copy_mode_cursor_row_command(
            "%1", {"row": 2, "column": 3}, {"row": 4, "column": 1}
        )

        self.assertEqual(
            command,
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "2", "cursor-up"],
        )
        self.assertNotIn("copy-selection", command)
        self.assertNotIn("begin-selection", command)
        self.assertNotIn("top-line", command)
        self.assertNotIn("start-of-line", command)

    def test_move_cursor_column_command_moves_relative_without_copying(self):
        command = build_move_copy_mode_cursor_column_command(
            "%1", {"row": 2, "column": 3}, {"row": 2, "column": 1}
        )

        self.assertEqual(
            command,
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "2", "cursor-right"],
        )

    def test_move_cursor_axis_commands_omit_zero_motion(self):
        self.assertEqual(
            build_move_copy_mode_cursor_row_command(
                "%1", {"row": 0, "column": 0}, {"row": 0, "column": 0}
            ),
            ["tmux"],
        )
        self.assertEqual(
            build_move_copy_mode_cursor_column_command(
                "%1", {"row": 0, "column": 0}, {"row": 0, "column": 0}
            ),
            ["tmux"],
        )

    def test_popup_selection_moves_real_copy_mode_cursor(self):
        calls = []
        capture_file = self.write_capture_file("alpha\nbeta")
        terminal = FakeTerminal(["b", "e", "s"])

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command == build_copy_cursor_position_command("%1"):
                if len(calls) == 1:
                    return SimpleNamespace(stdout="0 2\n")
                return SimpleNamespace(stdout="1 2\n")
            return SimpleNamespace(stdout="")

        try:
            run_popup(
                capture_file,
                "%1",
                "sdf",
                terminal,
                fake_run,
            )
        finally:
            os.unlink(capture_file)

        self.assertEqual(
            calls,
            [
                (
                    build_copy_cursor_position_command("%1"),
                    {"check": True, "capture_output": True, "text": True},
                ),
                (
                    build_move_copy_mode_cursor_row_command(
                        "%1",
                        {"row": 1, "column": 0, "label": "s"},
                        {"row": 0, "column": 2},
                    ),
                    {"check": True},
                ),
                (
                    build_copy_cursor_position_command("%1"),
                    {"check": True, "capture_output": True, "text": True},
                ),
                (
                    build_move_copy_mode_cursor_column_command(
                        "%1",
                        {"row": 1, "column": 0, "label": "s"},
                        {"row": 1, "column": 2},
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
