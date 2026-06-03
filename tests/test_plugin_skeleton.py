import subprocess
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

from scripts.flash import main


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
        self.assertIn('bind-key -T copy-mode-vi "$flash_key"', entrypoint)
        self.assertIn('bind-key -T copy-mode "$flash_key"', entrypoint)
        self.assertIn("python3", entrypoint)
        self.assertIn("scripts/flash.py", entrypoint)
        self.assertIn("--pane '#{pane_id}'", entrypoint)
        self.assertIn("--labels '#{@flash-labels}'", entrypoint)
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

    def test_python_entrypoint_accepts_copy_mode_invocation_without_mutation(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:2] == ["tmux", "capture-pane"]:
                return SimpleNamespace(stdout="visible pane\n")
            if command[:2] == ["tmux", "display-message"]:
                if command[-1] == "#{pane_height} #{scroll_position}":
                    return SimpleNamespace(stdout="24 0\n")
                return SimpleNamespace(stdout="0 1 80 24\n")
            return SimpleNamespace(stdout="")

        returncode = main(
            [
                "--pane",
                "%1",
                "--labels",
                "asdf",
                "--pane-in-mode",
                "1",
            ],
            run_command=fake_run,
        )

        self.assertEqual(returncode, 0)
        self.assertEqual(calls[0][0][:5], ["tmux", "display-message", "-p", "-t", "%1"])
        self.assertEqual(calls[1][0], ["tmux", "capture-pane", "-p", "-e", "-t", "%1"])
        self.assertEqual(calls[2][0][:5], ["tmux", "display-message", "-p", "-t", "%1"])
        self.assertEqual(calls[3][0][:5], ["tmux", "display-popup", "-t", "%1", "-B"])


if __name__ == "__main__":
    unittest.main()
