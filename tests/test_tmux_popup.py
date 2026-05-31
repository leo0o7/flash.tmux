import unittest

from scripts.flash import (
    build_capture_visible_viewport_command,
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
        )

        self.assertEqual(command[:5], ["tmux", "display-popup", "-t", "%1", "-B"])
        self.assertIn("-E", command)
        self.assertIn("#{pane_left}", command)
        self.assertIn("#{pane_top}", command)
        self.assertIn("#{pane_width}", command)
        self.assertIn("#{pane_height}", command)
        self.assertIn("python3 /plugin/scripts/flash.py --popup", command[-1])
        self.assertIn("--capture-file '/tmp/flash capture'", command[-1])


if __name__ == "__main__":
    unittest.main()
