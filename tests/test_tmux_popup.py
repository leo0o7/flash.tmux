import unittest

from scripts.flash import (
    build_capture_visible_viewport_command,
    build_pane_geometry_command,
    build_popup_command,
)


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


if __name__ == "__main__":
    unittest.main()
