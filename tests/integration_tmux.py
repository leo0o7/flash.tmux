"""Real key presses through a PTY attached only to a private tmux socket."""

import fcntl
import os
from pathlib import Path
import pty
import select
import shlex
import struct
import subprocess
import tempfile
import termios
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
CURSOR = "#{pane_id} #{pane_in_mode} #{copy_cursor_y} #{copy_cursor_x}"


class TmuxIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="flash-test-", dir="/tmp")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.env = dict(os.environ, TERM="xterm-256color", TMPDIR=directory.name)
        for key in ("TMUX", "TMUX_PANE"):
            self.env.pop(key, None)
        self.base = ["tmux", "-S", str(self.directory / "socket"), "-f", "/dev/null"]

    def tmux(self, *args):
        return subprocess.check_output(
            [*self.base, *args], env=self.env, text=True, timeout=5
        ).strip()

    def fixture(self, text):
        return "printf '%s' " + shlex.quote(text) + "; exec sleep 120"

    def start(self, left, right=None, labels="asdf", mode="vi"):
        self.tmux("new-session", "-d", "-x", "90", "-y", "24", "-s", "test",
                  self.fixture(left))
        self.addCleanup(self.stop)
        self.tmux("set", "-g", "status", "off")
        self.tmux("setw", "-g", "mode-keys", mode)
        self.tmux("set", "-g", "@flash-labels", labels)
        if right is not None:
            self.tmux("split-window", "-hd", self.fixture(right))
        self.tmux("run-shell", shlex.quote(str(ROOT / "flash.tmux")))
        self.assertIn("flash.py", self.tmux("list-keys", "-T", "copy-mode-vi"))
        master, slave = pty.openpty()
        self.master = master
        self.addCleanup(os.close, master)
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 90, 0, 0))
            self.client = subprocess.Popen(
                [*self.base, "attach-session", "-t", "test"],
                stdin=slave, stdout=slave, stderr=slave, env=self.env,
            )
        finally:
            os.close(slave)
        self.wait_for(lambda: self.tmux("list-clients"))
        self.tmux("copy-mode", "-t", "%0")
        self.wait_for(lambda: self.tmux("display", "-p", "#{pane_in_mode}") == "1")

    def stop(self):
        subprocess.run([*self.base, "kill-server"], env=self.env, timeout=5,
                       stderr=subprocess.DEVNULL)
        if hasattr(self, "client"):
            try:
                self.client.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.client.kill()
                self.client.wait(timeout=2)

    def wait_for(self, condition):
        deadline = time.monotonic() + 6
        output = bytearray()
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.02)[0]:
                output.extend(os.read(self.master, 65536))
            if condition():
                return
        self.fail(f"timed out waiting for tmux, last output {output[-250:]!r}")

    def snapshots(self):
        return list(self.directory.glob("flash-tmux-*"))

    def open_flash(self):
        os.write(self.master, b"s")
        # The prompt is drawn only once raw input is ready.
        deadline = time.monotonic() + 5
        output = bytearray()
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.1)[0]:
                output.extend(os.read(self.master, 65536))
                if b"flash:" in output and self.snapshots():
                    return
        self.fail(f"missing prompt: {output[-250:]!r}")

    def finish(self, keys):
        os.write(self.master, keys)
        self.wait_for(lambda: not self.snapshots())

    def cursor(self):
        return self.tmux("display", "-p", CURSOR)

    def test_single_pane_styled_wide_text_and_multiple_tabs(self):
        self.start("\033[32m東京\033[0m\titem\tneedle")
        for direction in ("start-of-line", "end-of-line"):
            self.tmux("send-keys", "-X", direction)
            self.open_flash()
            self.finish(b"needlea")
            self.assertEqual(self.cursor(), "%0 1 0 16")

    def test_cross_pane_tab_stop(self):
        self.start("source", "origin\tneedle")
        self.open_flash()
        self.finish(b"needlea")
        self.assertEqual(self.cursor(), "%1 1 0 8")
        self.tmux("send-keys", "-X", "start-of-line")
        self.open_flash()
        self.finish(b"needlea")
        self.assertEqual(self.cursor(), "%1 1 0 8")

    def test_cross_pane_unicode_and_reverse(self):
        self.start("anchor\n東京", "other\n\033[32m東京 sushi\033[0m")
        self.open_flash()
        self.finish(b"sushia")
        self.assertEqual(self.cursor(), "%1 1 1 5")
        self.open_flash()
        self.finish(b"anchora")
        self.assertEqual(self.cursor(), "%0 1 0 0")

    def test_unicode_from_both_directions(self):
        self.start("東京 sushi\n🚀 orbit\ne\u0301 latte")
        for direction in ("start-of-line", "end-of-line"):
            for row, (word, x) in enumerate([(b"sushi", 5), (b"orbit", 3), (b"latte", 2)]):
                with self.subTest(word=word, direction=direction):
                    self.tmux("send-keys", "-X", "history-top")
                    if row:
                        self.tmux("send-keys", "-X", "-N", str(row), "cursor-down")
                    self.tmux("send-keys", "-X", direction)
                    self.open_flash()
                    self.finish(word + b"a")
                    self.assertEqual(self.cursor(), f"%0 1 {row} {x}")

    def test_disappearing_pane_preserves_source(self):
        self.start("source", "needle")
        # Pane resize itself clamps a cursor just beyond the line end.
        self.tmux("send-keys", "-X", "-N", "2", "cursor-left")
        before = self.cursor()
        self.open_flash()
        self.tmux("kill-pane", "-t", "%1")
        self.finish(b"needlea")
        self.assertEqual(self.cursor(), before)

    def test_zoom_stays_zoomed_and_searches_only_source(self):
        self.start("first\n  needle", "needle")
        self.tmux("resize-pane", "-Z", "-t", "%0")
        self.open_flash()
        self.finish(b"needlea")
        self.assertEqual(self.cursor(), "%0 1 1 2")
        self.assertEqual(self.tmux("display", "-p", "#{window_zoomed_flag}"), "1")

    def test_forced_popup_close_cleans_up_and_allows_reopening(self):
        self.start("anchor", "needle")
        self.open_flash()
        self.assertEqual(len(self.snapshots()), 2)
        self.tmux("display-popup", "-C")
        self.wait_for(lambda: not self.snapshots())
        self.open_flash()
        self.finish(b"needlea")
        self.assertEqual(self.cursor(), "%1 1 0 0")

    def test_quoted_label_alphabet(self):
        self.start("anchor", labels="-'a;")
        self.open_flash()
        self.finish(b"anchor-")
        self.assertEqual(self.cursor(), "%0 1 0 0")

    def test_scroll_and_last_row(self):
        self.start("\n".join(f"line{i:02d}" for i in range(60)))
        self.tmux("send-keys", "-X", "history-top")
        before = self.tmux("display", "-p", "#{scroll_position}")
        self.assertGreater(int(before), 0)
        self.open_flash()
        self.finish(b"line23a")
        self.assertEqual(self.cursor(), "%0 1 23 0")
        self.assertEqual(self.tmux("display", "-p", "#{scroll_position}"), before)

    def test_two_key_label_and_cancel_in_emacs_mode(self):
        self.start("x x x x", labels="ab", mode="emacs")
        before = self.cursor()
        for cancel in (b"\x1b", b"\x03"):
            self.open_flash()
            self.finish(b"xa" + cancel)
            self.assertEqual(self.cursor(), before)
        self.open_flash()
        self.finish(b"xab")
        self.assertEqual(self.cursor(), "%0 1 0 4")
