import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PluginSkeletonTests(unittest.TestCase):
    def test_tmux_entrypoint_binds_configured_copy_mode_vi_key_to_python(self):
        entrypoint = (ROOT / "flash.tmux").read_text()

        self.assertIn("set-option -gqo @flash-key s", entrypoint)
        self.assertIn("set-option -gqo @flash-labels", entrypoint)
        self.assertIn("bind-key -T copy-mode-vi '#{@flash-key}'", entrypoint)
        self.assertIn("python3", entrypoint)
        self.assertIn("scripts/flash.py", entrypoint)
        self.assertIn("--pane '##{pane_id}'", entrypoint)
        self.assertIn("--labels '##{@flash-labels}'", entrypoint)
        self.assertIn("--pane-in-mode '##{pane_in_mode}'", entrypoint)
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
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "flash.py"),
                "--pane",
                "%1",
                "--labels",
                "asdf",
                "--pane-in-mode",
                "1",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
