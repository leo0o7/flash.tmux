import json
import os
import shlex
import tempfile
import unittest
from types import SimpleNamespace

import scripts.flash as flash_module
from scripts.flash import (
    build_capture_visible_viewport_command,
    build_copy_cursor_position_command,
    build_copy_mode_viewport_command,
    build_move_copy_mode_cursor_column_command,
    build_move_copy_mode_cursor_row_command,
    build_multipane_popup_command,
    build_pane_geometry_command,
    build_pane_list_command,
    build_popup_command,
    build_zoom_flag_command,
    compose_canvas,
    compose_metadata,
    cursor_steps,
    get_copy_mode_viewport,
    land_selection,
    launch_multipane_popup,
    render_canvas_text,
    run_multipane_popup,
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
        x_index = command.index("-x")
        self.assertEqual(command[x_index + 1], "1")
        y_index = command.index("-y")
        self.assertEqual(command[y_index + 1], "2")
        self.assertIn("80", command)
        self.assertIn("24", command)
        self.assertNotIn("printf %s", command[-1])
        self.assertIn("python3 /plugin/scripts/flash.py --popup", command[-1])
        self.assertIn("--capture-file '/tmp/flash capture'", command[-1])
        self.assertNotIn("--initial-frame-rendered", command[-1])

    def test_popup_y_position_uses_pane_top_not_bottom_edge(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/capture",
            {"left": "1", "top": "13", "width": "80", "height": "11"},
        )

        y_index = command.index("-y")
        self.assertEqual(command[y_index + 1], "13")
        self.assertNotIn("24", command[y_index : y_index + 2])

    def test_popup_y_position_top_pane_starts_at_screen_top(self):
        command = build_popup_command(
            "%1",
            "/plugin/scripts/flash.py",
            "asdf",
            "/tmp/capture",
            {"left": "0", "top": "0", "width": "80", "height": "11"},
        )

        y_index = command.index("-y")
        self.assertEqual(command[y_index + 1], "0")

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
            [],
        )
        self.assertEqual(
            build_move_copy_mode_cursor_column_command(
                "%1", {"row": 0, "column": 0}, {"row": 0, "column": 0}
            ),
            [],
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

    def test_cursor_steps_compare_character_positions_in_both_directions(self):
        for prefix, cells, moves in [
            ("東京", 4, 2), ("🚀", 2, 1), ("e\u0301", 1, 1),
            ("👩‍💻", 2, 1), ("❤️", 2, 1), ("🇮🇹", 2, 1), ("👍🏽", 2, 1),
            ("❯", 1, 1), ("\ue0a0", 1, 1),
        ]:
            with self.subTest(prefix=prefix):
                text = prefix + " sushi"
                target = len(prefix) + 1
                self.assertEqual(cursor_steps(text, target, 0), moves + 1)
                self.assertEqual(cursor_steps(text, target, cells + 1), 0)
                self.assertEqual(cursor_steps(text, target, cells + 5), -4)
                self.assertEqual(cursor_steps(text, 0, cells + 1), -moves - 1)

    def test_popup_moves_left_from_end_of_styled_wide_line(self):
        calls = []
        capture = self.write_capture_file("\x1b[32m東京\x1b[0m sushi")

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(stdout="0 9\n")

        try:
            run_popup(capture, "%1", "ad", FakeTerminal(list("sushia")), fake_run)
        finally:
            os.unlink(capture)
        self.assertEqual(calls[-1][-2:], ["4", "cursor-left"])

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


class MultipanePopupCommandTests(unittest.TestCase):
    def test_multipane_popup_command_passes_only_paths(self):
        command = build_multipane_popup_command(
            "%0", "/plugin/scripts/flash.py", "asdf",
            "/tmp/composite", "/tmp/meta", 100, 40,
        )

        self.assertEqual(command[:5], ["tmux", "display-popup", "-t", "%0", "-B"])
        self.assertIn("--composite-file /tmp/composite", command[-1])
        self.assertIn("--metadata-file /tmp/meta", command[-1])
        self.assertNotIn("rm -f", command[-1])
        self.assertIn("python3 /plugin/scripts/flash.py --popup", command[-1])

    def test_multipane_popup_uses_full_window_coordinates(self):
        command = build_multipane_popup_command(
            "%0", "/plugin/scripts/flash.py", "asdf",
            "/tmp/composite", "/tmp/meta", 100, 40,
        )

        self.assertEqual(command[6:14], ["-x", "0", "-y", "0", "-w", "100", "-h", "40"])

    def test_multipane_popup_passes_style_options(self):
        command = build_multipane_popup_command(
            "%0", "/plugin/scripts/flash.py", "asdf",
            "/tmp/composite", "/tmp/meta", 100, 40,
            style=StyleConfig(label_bg="#112233"),
        )

        self.assertIn("--label-bg '#112233'", command[-1])

    def test_launch_multipane_popup_cleans_files_on_launch_failure(self):
        paths = []

        def failing_run(command, **kwargs):
            args = shlex.split(command[-1])
            for option in ("--composite-file", "--metadata-file"):
                paths.append(args[args.index(option) + 1])
                self.assertTrue(os.path.isfile(paths[-1]))
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            launch_multipane_popup(
                "%0", "/plugin/scripts/flash.py", "asdf",
                [self.sample_panes()[0]], 100, 40,
                run_command=failing_run,
            )
        self.assertFalse(any(os.path.exists(path) for path in paths))

    def sample_panes(self):
        return [
            {
                "pane_id": "%0",
                "in_mode": True,
                "left": 0,
                "top": 0,
                "width": 50,
                "height": 40,
                "lines": [f"source row {i}".ljust(50) for i in range(40)],
            },
            {
                "pane_id": "%1",
                "in_mode": False,
                "left": 51,
                "top": 0,
                "width": 49,
                "height": 40,
                "lines": [f"other row {i}".ljust(49) for i in range(40)],
            },
        ]

    def write_composite_and_metadata(self, panes, source_pane="%0", window_width=100, window_height=40):
        with tempfile.NamedTemporaryFile("w", delete=False) as composite_file:
            composite_file.write(render_canvas_text(panes, window_width, window_height))
            composite_path = composite_file.name
        with tempfile.NamedTemporaryFile("w", delete=False) as metadata_file:
            metadata_file.write(
                json.dumps(compose_metadata(panes, source_pane, window_width, window_height))
            )
            metadata_path = metadata_file.name
        return composite_path, metadata_path

    def test_launch_multipane_popup_writes_both_files(self):
        seen = {}

        def recording_run(command, **kwargs):
            seen["command"] = command
            args = shlex.split(command[-1])
            self.assertNotIn("source row", command[-1])
            seen["paths"] = [args[args.index(k) + 1] for k in ("--composite-file", "--metadata-file")]
            with open(seen["paths"][0]) as capture:
                self.assertIn("source row", capture.read())
            return SimpleNamespace(stdout="")

        launch_multipane_popup(
            "%0", "/plugin/scripts/flash.py", "asdf",
            self.sample_panes(), 100, 40,
            run_command=recording_run,
        )

        self.assertFalse(any(os.path.exists(path) for path in seen["paths"]))
        self.assertIn("--composite-file", seen["command"][-1])
        self.assertIn("--metadata-file", seen["command"][-1])

    def test_zoom_flag_command_reads_window_zoom_state(self):
        command = build_zoom_flag_command("@0")

        self.assertEqual(
            command,
            ["tmux", "display-message", "-p", "-t", "@0", "#{window_zoomed_flag}"],
        )


class MultipaneLandingTests(unittest.TestCase):
    def setUp(self):
        self.panes = [
            {
                "pane_id": "%0",
                "in_mode": True,
                "left": 0,
                "top": 0,
                "width": 50,
                "height": 40,
                "lines": ["sample"] * 40,
            },
            {
                "pane_id": "%1",
                "in_mode": False,
                "left": 51,
                "top": 0,
                "width": 49,
                "height": 40,
                "lines": ["sample"] * 40,
            },
        ]

    def test_cancellation_issues_no_tmux_commands(self):
        calls = []
        terminal = FakeTerminal(["\x1b"])
        composite_path, metadata_path = self.write_files()

        try:
            run_multipane_popup(
                composite_path, metadata_path, "%0", "sdf", terminal,
                lambda command, **kwargs: calls.append((command, kwargs)),
            )
        finally:
            os.unlink(composite_path)
            os.unlink(metadata_path)

        self.assertEqual(calls, [])

    def write_files(self):
        panes = self.sample_panes()
        with tempfile.NamedTemporaryFile("w", delete=False) as composite_file:
            composite_file.write(render_canvas_text(panes, 100, 40))
            composite_path = composite_file.name
        with tempfile.NamedTemporaryFile("w", delete=False) as metadata_file:
            metadata_file.write(json.dumps(compose_metadata(panes, "%0", 100, 40)))
            metadata_path = metadata_file.name
        return composite_path, metadata_path

    def sample_panes(self):
        return [
            {
                "pane_id": "%0",
                "in_mode": True,
                "left": 0,
                "top": 0,
                "width": 50,
                "height": 40,
                "lines": [f"source row {i}".ljust(50) for i in range(40)],
            },
            {
                "pane_id": "%1",
                "in_mode": False,
                "left": 51,
                "top": 0,
                "width": 49,
                "height": 40,
                "lines": [f"other row {i}".ljust(49) for i in range(40)],
            },
        ]

    def test_same_pane_selection_only_moves_cursor(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command == build_copy_cursor_position_command("%0"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        land_selection(
            {"pane_id": "%0", "row": 2, "column": 3},
            self.panes,
            "%0",
            fake_run,
        )

        commands = [" ".join(command) for command in calls]
        self.assertFalse(any("cancel" in command for command in commands))
        self.assertFalse(any("select-pane" in command for command in commands))
        self.assertFalse(any("copy-mode" in command for command in commands))
        self.assertTrue(any("cursor-down" in command for command in commands))

    def test_cross_pane_selection_cancels_source_only_after_landing(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        land_selection(
            {"pane_id": "%1", "row": 2, "column": 3},
            self.panes,
            "%0",
            fake_run,
        )

        self.assertEqual(
            [calls[1], *calls[-2:]],
            [
                ["tmux", "copy-mode", "-t", "%1"],
                ["tmux", "select-pane", "-t", "%1"],
                ["tmux", "send-keys", "-t", "%0", "-X", "cancel"],
            ],
        )

    def test_cross_pane_selection_moves_destination_cursor_with_local_coordinates(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        land_selection(
            {"pane_id": "%1", "row": 2, "column": 3, "global_row": 2, "global_column": 54},
            self.panes,
            "%0",
            fake_run,
        )

        self.assertEqual(
            calls[3],
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "2", "cursor-down"],
        )
        self.assertEqual(
            calls[5],
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "3", "cursor-right"],
        )

    def test_cross_pane_landing_uses_destination_text_after_vertical_move(self):
        calls = []
        self.panes[1]["lines"][2] = flash_module.AnsiLine("cafe\u0301 latte")
        positions = iter(["0 9", "2 0"])

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout=next(positions))
            return SimpleNamespace(stdout="")

        land_selection({"pane_id": "%1", "row": 2, "column": 6}, self.panes, "%0", fake_run)
        self.assertEqual(calls[-3][-2:], ["5", "cursor-right"])

    def test_closed_or_moved_pane_keeps_source_copy_mode(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(stdout="%0 copy-mode\n")

        land_selection({"pane_id": "%1", "row": 0, "column": 0}, self.panes, "%0", fake_run)
        self.assertEqual(len(calls), 1)
        self.assertIn("list-panes", calls[0])

    def test_already_copy_mode_target_skips_redundant_copy_mode_call(self):
        calls = []
        panes = [
            {**self.panes[0]},
            {**self.panes[1], "in_mode": True},
        ]

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 copy-mode\n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        land_selection(
            {"pane_id": "%1", "row": 0, "column": 0},
            panes,
            "%0",
            fake_run,
        )

        self.assertNotIn(["tmux", "copy-mode", "-t", "%1"], calls)

    def test_disappeared_target_fails_visibly(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(stdout="")

        with self.assertRaises(RuntimeError):
            land_selection(
                {"pane_id": "%9", "row": 0, "column": 0},
                self.panes,
                "%0",
                fake_run,
            )

        self.assertEqual(calls, [])

    def test_multipane_popup_lands_cross_pane_selection(self):
        calls = []
        panes = self.sample_panes()
        composite_path, metadata_path = self.write_files()
        terminal = FakeTerminal(
            ["o", "t", "h", "e", "r", " ", "r", "o", "w", " ", "1", "s", "\r", "\x1b"]
        )

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        try:
            run_multipane_popup(
                composite_path, metadata_path, "%0", "sdf", terminal,
                fake_run, draw_initial=False,
            )
        finally:
            os.unlink(composite_path)
            os.unlink(metadata_path)

        self.assertEqual(
            [calls[1], *calls[-2:]],
            [
                ["tmux", "copy-mode", "-t", "%1"],
                ["tmux", "select-pane", "-t", "%1"],
                ["tmux", "send-keys", "-t", "%0", "-X", "cancel"],
            ],
        )
        self.assertIn(
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "1", "cursor-down"],
            calls,
        )


    def test_multipane_popup_lands_styled_target_at_visible_column(self):
        calls = []
        panes = [
            {
                "pane_id": "%0",
                "in_mode": True,
                "left": 0,
                "top": 0,
                "width": 50,
                "height": 40,
                "lines": [f"source row {i}".ljust(50) for i in range(40)],
            },
            {
                "pane_id": "%1",
                "in_mode": False,
                "left": 51,
                "top": 0,
                "width": 49,
                "height": 40,
                "lines": [
                    f"\x1b[1m\x1b[31mprefix-{i} \x1b[32mother row {i}s\x1b[0m".ljust(49)
                    for i in range(40)
                ],
            },
        ]
        composite_path, metadata_path = self.write_custom_files(panes)
        terminal = FakeTerminal(
            list("other row 1s") + ["s"]
        )

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command == build_copy_cursor_position_command("%1"):
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        try:
            run_multipane_popup(
                composite_path, metadata_path, "%0", "sdf", terminal,
                fake_run, draw_initial=False,
            )
        finally:
            os.unlink(composite_path)
            os.unlink(metadata_path)

        self.assertEqual(
            [calls[1], *calls[-2:]],
            [
                ["tmux", "copy-mode", "-t", "%1"],
                ["tmux", "select-pane", "-t", "%1"],
                ["tmux", "send-keys", "-t", "%0", "-X", "cancel"],
            ],
        )
        self.assertIn(
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "1", "cursor-down"],
            calls,
        )
        self.assertIn(
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "9", "cursor-right"],
            calls,
        )
        self.assertNotIn(
            ["tmux", "send-keys", "-t", "%1", "-X", "-N", "17", "cursor-right"],
            calls,
        )

    def write_custom_files(self, panes):
        with tempfile.NamedTemporaryFile("w", delete=False) as composite_file:
            composite_file.write(render_canvas_text(panes, 100, 40))
            composite_path = composite_file.name
        with tempfile.NamedTemporaryFile("w", delete=False) as metadata_file:
            metadata_file.write(json.dumps(compose_metadata(panes, "%0", 100, 40)))
            metadata_path = metadata_file.name
        return composite_path, metadata_path


class SocketTargetingTests(unittest.TestCase):
    def setUp(self):
        self.previous_socket = flash_module.SOCKET
        flash_module.SOCKET = "/private/tmp/tmux-501/probe"

    def tearDown(self):
        flash_module.SOCKET = self.previous_socket

    def test_pane_list_command_targets_socket(self):
        self.assertEqual(
            build_pane_list_command("@0"),
            [
                "tmux",
                "-S",
                "/private/tmp/tmux-501/probe",
                "list-panes",
                "-t",
                "@0",
                "-F",
                flash_module.PANE_LIST_FORMAT,
            ],
        )

    def test_capture_command_targets_socket(self):
        self.assertEqual(
            build_capture_visible_viewport_command("%0", {"height": 20, "scroll_position": 3}),
            [
                "tmux",
                "-S",
                "/private/tmp/tmux-501/probe",
                "capture-pane",
                "-p",
                "-e",
                "-S",
                "-3",
                "-E",
                "16",
                "-t",
                "%0",
            ],
        )

    def test_move_cursor_command_targets_socket(self):
        self.assertEqual(
            build_move_copy_mode_cursor_row_command(
                "%1", {"row": 2, "column": 3}, {"row": 4, "column": 1}
            ),
            [
                "tmux",
                "-S",
                "/private/tmp/tmux-501/probe",
                "send-keys",
                "-t",
                "%1",
                "-X",
                "-N",
                "2",
                "cursor-up",
            ],
        )

    def test_zoom_flag_command_targets_socket(self):
        self.assertEqual(
            build_zoom_flag_command("@0"),
            [
                "tmux",
                "-S",
                "/private/tmp/tmux-501/probe",
                "display-message",
                "-p",
                "-t",
                "@0",
                "#{window_zoomed_flag}",
            ],
        )

    def test_multipane_popup_command_targets_socket(self):
        command = build_multipane_popup_command(
            "%0", "/path/flash.py", "asdf", "/tmp/comp", "/tmp/meta", 80, 23
        )
        self.assertEqual(command[:4], ["tmux", "-S", "/private/tmp/tmux-501/probe", "display-popup"])
        self.assertIn("--socket", command[-1])
        self.assertIn("/private/tmp/tmux-501/probe", command[-1])

    def test_land_selection_targets_socket(self):
        panes = [
            {
                "pane_id": "%0",
                "in_mode": True,
                "left": 0,
                "top": 0,
                "width": 40,
                "height": 23,
            },
            {
                "pane_id": "%1",
                "in_mode": False,
                "left": 41,
                "top": 0,
                "width": 39,
                "lines": ["sample"] * 23,
                "height": 23,
            },
        ]
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if "list-panes" in command:
                return SimpleNamespace(stdout="%0 copy-mode\n%1 \n")
            if command[-1] == "#{copy_cursor_y} #{copy_cursor_x}":
                return SimpleNamespace(stdout="0 0\n")
            return SimpleNamespace(stdout="")

        land_selection(
            {"pane_id": "%1", "row": 2, "column": 3}, panes, "%0", fake_run
        )
        self.assertEqual(
            [calls[1], *calls[-2:]],
            [
                ["tmux", "-S", "/private/tmp/tmux-501/probe", "copy-mode", "-t", "%1"],
                ["tmux", "-S", "/private/tmp/tmux-501/probe", "select-pane", "-t", "%1"],
                ["tmux", "-S", "/private/tmp/tmux-501/probe", "send-keys", "-t", "%0", "-X", "cancel"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
