import subprocess
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

from scripts.flash import (
    build_pane_capture_model,
    build_pane_list_command,
    capture_pane_content,
    main,
    parse_pane_list_output,
)

ROOT = Path(__file__).resolve().parents[1]


class PluginSkeletonTests(unittest.TestCase):
    def test_tmux_entrypoint_binds_configured_copy_mode_keys_to_python(self):
        entrypoint = (ROOT / "flash.tmux").read_text()

        self.assertIn("#!/usr/bin/env sh", entrypoint)
        self.assertIn("tmux set-option -gqo @flash-key s", entrypoint)
        self.assertIn(
            "tmux set-option -gqo @flash-labels "
            "asdfghjklASDFHJKLqwertyuiopzxcvbnmQWERTYUIOPZXCVBNM",
            entrypoint,
        )
        self.assertIn('tmux set-option -gqo @flash-label-bg "#eb6b64"', entrypoint)
        self.assertIn('tmux set-option -gqo @flash-label-fg "#1d1f21"', entrypoint)
        self.assertIn('tmux set-option -gqo @flash-match-fg "#ffd166"', entrypoint)
        self.assertIn('tmux set-option -gqo @flash-match-bg ""', entrypoint)
        self.assertIn('tmux set-option -gqo @flash-prompt-bg "#eb6b64"', entrypoint)
        self.assertIn('tmux set-option -gqo @flash-prompt-fg "#1d1f21"', entrypoint)
        self.assertIn("tmux set-option -gqo @flash-backdrop-style dim", entrypoint)
        self.assertIn('bind-key -T copy-mode-vi "$flash_key"', entrypoint)
        self.assertIn('bind-key -T copy-mode "$flash_key"', entrypoint)
        self.assertIn("python3", entrypoint)
        self.assertIn("scripts/flash.py", entrypoint)
        self.assertIn("--pane '#{pane_id}'", entrypoint)
        self.assertIn("--window '#{window_id}'", entrypoint)
        self.assertEqual(entrypoint.count("--window '#{window_id}'"), 2)
        self.assertIn("--labels '#{@flash-labels}'", entrypoint)
        self.assertIn("--label-bg '#{@flash-label-bg}'", entrypoint)
        self.assertIn("--label-fg '#{@flash-label-fg}'", entrypoint)
        self.assertIn("--match-fg '#{@flash-match-fg}'", entrypoint)
        self.assertIn("--match-bg '#{@flash-match-bg}'", entrypoint)
        self.assertIn("--prompt-bg '#{@flash-prompt-bg}'", entrypoint)
        self.assertIn("--prompt-fg '#{@flash-prompt-fg}'", entrypoint)
        self.assertIn("--backdrop-style '#{@flash-backdrop-style}'", entrypoint)
        self.assertIn("--pane-in-mode '#{pane_in_mode}'", entrypoint)
        self.assertNotIn("uv", entrypoint)

    def test_python_entrypoint_noops_outside_copy_mode(self):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "flash.py"),
                "--pane",
                "%1",
                "--labels",
                "asdf",
                "--pane-in-mode",
                "0",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("not in copy-mode", result.stderr)

    def test_python_entrypoint_rejects_invalid_color(self):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "flash.py"),
                "--pane",
                "%1",
                "--labels",
                "asdf",
                "--pane-in-mode",
                "0",
                "--label-bg",
                "red",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("expected #RRGGBB", result.stderr)

    def test_python_entrypoint_accepts_copy_mode_invocation_without_mutation(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:2] == ["tmux", "list-panes"]:
                return SimpleNamespace(stdout="%0 1 0 0 80 24 80 24\n")
            if command[:2] == ["tmux", "capture-pane"]:
                return SimpleNamespace(stdout="visible pane\n")
            if command[:2] == ["tmux", "display-message"]:
                if command[-1] == "#{pane_height} #{scroll_position}":
                    return SimpleNamespace(stdout="24 0\n")
                if command[-1] == "#{window_zoomed_flag}":
                    return SimpleNamespace(stdout="0\n")
                return SimpleNamespace(stdout="0 1 80 24\n")
            return SimpleNamespace(stdout="")

        returncode = main(
            [
                "--pane",
                "%1",
                "--window",
                "@0",
                "--labels",
                "asdf",
                "--pane-in-mode",
                "1",
            ],
            run_command=fake_run,
        )

        self.assertEqual(returncode, 0)
        self.assertEqual(calls[1][0][:4], ["tmux", "list-panes", "-t", "@0"])
        self.assertEqual(
            calls[0][0], ["tmux", "display-message", "-p", "-t", "@0", "#{window_zoomed_flag}"]
        )
        self.assertEqual(calls[2][0][:5], ["tmux", "display-message", "-p", "-t", "%1"])
        self.assertEqual(calls[3][0], ["tmux", "capture-pane", "-p", "-e", "-t", "%1"])
        self.assertEqual(calls[4][0][:5], ["tmux", "display-message", "-p", "-t", "%1"])
        self.assertNotIn("visible pane", calls[5][0][-1])
        self.assertEqual(calls[5][0][:5], ["tmux", "display-popup", "-t", "%1", "-B"])

    def test_zoomed_window_captures_only_the_visible_pane(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:2] == ["tmux", "list-panes"]:
                return SimpleNamespace(
                    stdout="%0 1 0 0 50 40 100 40\n%1 0 51 0 40 49 100 40\n"
                )
            if command[-1] == "#{window_zoomed_flag}":
                return SimpleNamespace(stdout="1\n")
            if command[-1] == "#{pane_height} #{scroll_position}":
                return SimpleNamespace(stdout="40 0\n")
            if command[-1].startswith("#{pane_left}"):
                return SimpleNamespace(stdout="0 0 100 40\n")
            return SimpleNamespace(stdout="")

        returncode = main(
            ["--pane", "%0", "--window", "@0", "--labels", "asdf", "--pane-in-mode", "1"],
            run_command=fake_run,
        )

        self.assertEqual(returncode, 0)
        self.assertFalse(any("list-panes" in command for command, _ in calls))
        self.assertIn("--capture-file", calls[-1][0][-1])
        self.assertEqual(calls[-1][0][1:4], ["display-popup", "-t", "%0"])

    def test_python_entrypoint_launches_full_window_popup_for_multiple_panes(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:2] == ["tmux", "list-panes"]:
                return SimpleNamespace(
                    stdout="%0 1 0 0 50 40 100 40\n%1 0 51 0 49 40 100 40\n"
                )
            if command[-1] == "#{window_zoomed_flag}":
                return SimpleNamespace(stdout="0\n")
            if command[-1] == "#{pane_height} #{scroll_position}":
                return SimpleNamespace(stdout="40 0\n")
            if command[:2] == ["tmux", "capture-pane"]:
                return SimpleNamespace(stdout="content\n")
            return SimpleNamespace(stdout="")

        returncode = main(
            ["--pane", "%0", "--window", "@0", "--labels", "asdf", "--pane-in-mode", "1"],
            run_command=fake_run,
        )

        self.assertEqual(returncode, 0)
        popup = next(command for command, _ in calls if command[0:2] == ["tmux", "display-popup"])
        self.assertEqual(popup[2:14], ["-t", "%0", "-B", "-E", "-x", "0", "-y", "0", "-w", "100", "-h", "40"])
        self.assertIn("--composite-file", popup[-1])
        self.assertIn("--metadata-file", popup[-1])


class PaneCaptureModelTests(unittest.TestCase):
    def test_pane_list_command_scopes_to_window_with_fixed_format(self):
        command = build_pane_list_command("@3")

        self.assertEqual(command[:4], ["tmux", "list-panes", "-t", "@3"])
        self.assertEqual(command[4], "-F")
        self.assertEqual(
            command[5].split(),
            [
                "#{pane_id}",
                "#{pane_in_mode}",
                "#{pane_left}",
                "#{pane_top}",
                "#{pane_width}",
                "#{pane_height}",
                "#{window_width}",
                "#{window_height}",
            ],
        )

    def test_parse_pane_list_records_geometry_and_mode_flags(self):
        records = parse_pane_list_output(
            "%0 1 0 0 50 40 100 40\n%1 0 51 0 49 20 100 40\n%2 0 51 21 49 19 100 40"
        )

        self.assertEqual(
            records,
            [
                {
                    "pane_id": "%0",
                    "in_mode": True,
                    "left": 0,
                    "top": 0,
                    "width": 50,
                    "height": 40,
                    "window_width": 100,
                    "window_height": 40,
                },
                {
                    "pane_id": "%1",
                    "in_mode": False,
                    "left": 51,
                    "top": 0,
                    "width": 49,
                    "height": 20,
                    "window_width": 100,
                    "window_height": 40,
                },
                {
                    "pane_id": "%2",
                    "in_mode": False,
                    "left": 51,
                    "top": 21,
                    "width": 49,
                    "height": 19,
                    "window_width": 100,
                    "window_height": 40,
                },
            ],
        )

    def test_parse_pane_list_rejects_malformed_output(self):
        for output in ["", "%0 1 0\n", "%0 1 x 0 50 40 100 40", "%0 1 0 0 50 40"]:
            with self.subTest(output=repr(output)):
                with self.assertRaises(ValueError):
                    parse_pane_list_output(output)

    def test_parse_pane_list_rejects_inconsistent_window_dimensions(self):
        with self.assertRaisesRegex(ValueError, "inconsistent window dimensions"):
            parse_pane_list_output("%0 1 0 0 50 40 100 40\n%1 0 51 0 49 40 80 40")

    def test_capture_copy_mode_pane_uses_viewport_aware_capture(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[-1] == "#{pane_height} #{scroll_position}":
                return SimpleNamespace(stdout="24 10\n")
            return SimpleNamespace(stdout="\n".join(f"row{index}" for index in range(24)))

        lines = capture_pane_content(
            {"pane_id": "%0", "in_mode": True, "height": 24}, fake_run
        )

        self.assertEqual(lines[0], "row0")
        self.assertEqual(calls[0][0][:3], ["tmux", "display-message", "-p"])
        self.assertEqual(calls[1][0], ["tmux", "capture-pane", "-p", "-e", "-S", "-10", "-E", "13", "-t", "%0"])

    def test_capture_normal_pane_uses_plain_styled_capture(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(stdout="plain line\n")

        lines = capture_pane_content(
            {"pane_id": "%1", "in_mode": False, "height": 24}, fake_run
        )

        self.assertEqual(lines[0], "plain line")
        self.assertEqual(calls, [(['tmux', 'capture-pane', '-p', '-e', '-t', '%1'], {"check": True, "capture_output": True, "text": True})])

    def test_capture_pads_missing_rows_to_declared_height(self):
        def fake_run(command, **kwargs):
            return SimpleNamespace(stdout="a\nb\n")

        lines = capture_pane_content(
            {"pane_id": "%1", "in_mode": False, "height": 5}, fake_run
        )

        self.assertEqual(len(lines), 5)
        self.assertEqual(lines, ["a", "b", "", "", ""])

    def test_pane_capture_model_combines_records_and_captured_lines(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[0:4] == ["tmux", "list-panes", "-t", "@3"]:
                return SimpleNamespace(stdout="%0 1 0 0 50 40 100 40\n%1 0 51 0 49 40 100 40\n")
            if command[0:2] == ["tmux", "capture-pane"]:
                return SimpleNamespace(stdout="content\n")
            return SimpleNamespace(stdout="40 0\n")

        model = build_pane_capture_model("@3", fake_run)

        self.assertEqual(len(model), 2)
        self.assertEqual(model[0]["pane_id"], "%0")
        self.assertEqual(model[0]["in_mode"], True)
        self.assertEqual(model[0]["left"], 0)
        self.assertEqual(model[0]["lines"], ["content"] + [""] * 39)
        self.assertEqual(model[1]["pane_id"], "%1")
        self.assertEqual(model[1]["in_mode"], False)
        self.assertEqual(model[1]["lines"], ["content"] + [""] * 39)


if __name__ == "__main__":
    unittest.main()
