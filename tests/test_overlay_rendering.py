import unittest

from scripts.flash import AnsiLine, StyleConfig, render_overlay, render_terminal_frame


DIM = "\x1b[2m"
RESET = "\x1b[0m"
MATCH = "\x1b[38;2;255;209;102m"
LABEL = "\x1b[38;2;29;31;33m\x1b[48;2;235;107;100m"
PROMPT = "\x1b[38;2;29;31;33m\x1b[48;2;235;107;100m"


def label_text(label):
    return LABEL + label + RESET + DIM + MATCH


class OverlayRenderingTests(unittest.TestCase):
    def test_custom_label_colors_accept_leading_hash(self):
        style = StyleConfig(label_bg="#112233", label_fg="#aabbcc")

        rendered = render_overlay(
            ["target"],
            "target",
            [{"row": 0, "column": 0, "primary": "s"}],
            style=style,
        )

        self.assertIn("\x1b[38;2;170;187;204m", rendered)
        self.assertIn("\x1b[48;2;17;34;51m", rendered)

    def test_backdrop_style_can_disable_dim(self):
        style = StyleConfig(backdrop_style="none")

        rendered = render_overlay(["target"], "zz", [], style=style)

        self.assertEqual(rendered, "target" + RESET)

    def test_renders_visible_viewport_without_extra_prompt_row(self):
        self.assertEqual(
            render_overlay(["alpha", "beta"], "be", []),
            DIM + "alpha" + RESET + "\n" + DIM + "beta" + RESET,
        )

    def test_overlays_labels_on_first_character_of_labeled_matches(self):
        self.assertEqual(
            render_overlay(
                ["target target", "target"],
                "target",
                [
                    {"row": 0, "column": 0, "primary": "a"},
                    {"row": 0, "column": 7, "primary": "b"},
                    {"row": 1, "column": 0, "primary": "c"},
                ],
            ),
            DIM
            + MATCH
            + label_text("a")
            + "arget"
            + RESET
            + DIM
            + " "
            + MATCH
            + label_text("b")
            + "arget"
            + RESET
            + DIM
            + RESET
            + "\n"
            + DIM
            + MATCH
            + label_text("c")
            + "arget"
            + RESET
            + DIM
            + RESET,
        )

    def test_overlays_label_at_global_column_of_offset_pane(self):
        line = " " * 62 + "target"
        self.assertEqual(
            render_overlay(
                ["", line],
                "target",
                [
                    {
                        "row": 1,
                        "column": 2,
                        "global_row": 1,
                        "global_column": 62,
                        "primary": "a",
                    }
                ],
            ),
            DIM
            + RESET
            + "\n"
            + DIM
            + " " * 62
            + MATCH
            + label_text("a")
            + "arget"
            + RESET
            + DIM
            + RESET,
        )

    def test_highlights_match_at_global_column_without_label(self):
        line = " " * 62 + "target"
        self.assertEqual(
            render_overlay(
                ["", line],
                "target",
                [],
                all_matches=[
                    {
                        "row": 1,
                        "column": 2,
                        "global_row": 1,
                        "global_column": 62,
                    }
                ],
            ),
            DIM
            + RESET
            + "\n"
            + DIM
            + " " * 62
            + MATCH
            + "target"
            + RESET
            + DIM
            + RESET,
        )

    def test_preserves_line_grid_when_overlaying_labels(self):
        rendered_lines = render_overlay(
            ["  target  ", "xx target"],
            "target",
            [
                {"row": 0, "column": 2, "primary": "s"},
                {"row": 1, "column": 3, "primary": "d"},
            ],
        ).splitlines()

        self.assertEqual(
            rendered_lines[:2],
            [
                DIM + "  " + MATCH + label_text("s") + "arget" + RESET + DIM + "  " + RESET,
                DIM + "xx " + MATCH + label_text("d") + "arget" + RESET + DIM + RESET,
            ],
        )

    def test_no_match_and_no_label_states_render_without_control_sequences(self):
        rendered = render_overlay(["alpha", "beta"], "zz", [])

        self.assertEqual(
            rendered, DIM + "alpha" + RESET + "\n" + DIM + "beta" + RESET
        )
        self.assertIn("\x1b[2m", rendered)

    def test_terminal_frame_anchors_rows_and_restores_wrapping(self):
        frame = render_terminal_frame("alpha\nbeta")
        self.assertIn("\x1b[?7l\x1b[1;1H\x1b[2Kalpha\x1b[2;1H\x1b[2Kbeta\x1b[?7h", frame)
        self.assertIn("\x1b[2;5H" + PROMPT + " flash:  ", frame)
        self.assertNotIn("\x1b[0J", frame)

    def test_prompt_uses_free_space_above_full_bottom_row(self):
        frame = render_terminal_frame("東京\nbottomtarget", "x", width=14)
        self.assertIn("\x1b[1;5H" + PROMPT, frame)
        self.assertIn("bottomtarget", frame)

    def test_prompt_never_covers_matches_or_wraps_on_a_full_screen(self):
        frame = render_terminal_frame("target\ntarget", "target", width=6)
        self.assertNotIn(PROMPT, frame)
        self.assertEqual(frame.count("target"), 2)


class StyledOverlayRenderingTests(unittest.TestCase):
    def test_label_on_ansi_colored_line_replaces_visible_char(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m world")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "primary": "a"}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[31m" + MATCH + label_text("a") + "ello" + RESET + DIM + RESET + " world" + RESET,
        )

    def test_label_on_fg_colored_text(self):
        lines = [AnsiLine("\x1b[32mgreen\x1b[0m")]
        rendered = render_overlay(
            lines,
            "green",
            [{"row": 0, "column": 0, "primary": "s"}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[32m" + MATCH + label_text("s") + "reen" + RESET + DIM + RESET + RESET,
        )

    def test_label_on_bg_colored_text(self):
        lines = [AnsiLine("\x1b[44mblue bg\x1b[0m")]
        rendered = render_overlay(
            lines,
            "blue",
            [{"row": 0, "column": 0, "primary": "d"}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[44m" + MATCH + label_text("d") + "lue" + RESET + DIM + " bg" + RESET + RESET,
        )

    def test_label_at_middle_visible_position_in_styled_line(self):
        lines = [AnsiLine("\x1b[33mabctargetxyz\x1b[0m")]
        rendered = render_overlay(
            lines,
            "target",
            [{"row": 0, "column": 3, "primary": "s"}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[33mabc" + MATCH + label_text("s") + "arget" + RESET + DIM + "xyz" + RESET + RESET,
        )

    def test_labels_on_plain_lines_through_ansiline_produce_v1_output(self):
        lines = [AnsiLine("target target"), AnsiLine("target")]
        rendered = render_overlay(
            lines,
            "target",
            [
                {"row": 0, "column": 0, "primary": "a"},
                {"row": 0, "column": 7, "primary": "b"},
                {"row": 1, "column": 0, "primary": "c"},
            ],
        )

        self.assertEqual(
            rendered,
            DIM
            + MATCH
            + label_text("a")
            + "arget"
            + RESET
            + DIM
            + " "
            + MATCH
            + label_text("b")
            + "arget"
            + RESET
            + DIM
            + RESET
            + "\n"
            + DIM
            + MATCH
            + label_text("c")
            + "arget"
            + RESET
            + DIM
            + RESET,
        )

    def test_no_match_state_renders_styled_content_cleanly(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(lines, "zz", [])

        self.assertEqual(rendered, DIM + "\x1b[31mhello" + RESET + RESET)

    def test_empty_query_state_renders_styled_content_cleanly(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(lines, "", [])

        self.assertEqual(rendered, "\x1b[31mhello\x1b[0m")

    def test_two_labels_on_same_styled_line(self):
        lines = [AnsiLine("\x1b[31mhello hello\x1b[0m")]
        rendered = render_overlay(
            lines,
            "hello",
            [
                {"row": 0, "column": 0, "primary": "a"},
                {"row": 0, "column": 6, "primary": "b"},
            ],
        )

        self.assertEqual(
            rendered,
            DIM
            + "\x1b[31m"
            + MATCH
            + label_text("a")
            + "ello"
            + RESET
            + DIM
            + " "
            + MATCH
            + label_text("b")
            + "ello"
            + RESET
            + DIM
            + RESET
            + RESET,
        )

    def test_label_styling_resets_at_line_boundaries(self):
        lines = [
            AnsiLine("\x1b[32mhello\x1b[0m"),
            AnsiLine("world"),
        ]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "primary": "s"}],
        )

        first, second = rendered.split("\n", 1)
        self.assertNotIn("\x1b[7m", second)
        self.assertEqual(
            first,
            DIM + "\x1b[32m" + MATCH + label_text("s") + "ello" + RESET + DIM + RESET + RESET,
        )
        self.assertEqual(second, "\x1b[2mworld\x1b[0m")

    def test_label_restores_original_colors_after_styling(self):
        lines = [AnsiLine("\x1b[31mred\x1b[32mgreen\x1b[0m")]
        rendered = render_overlay(
            lines,
            "red",
            [{"row": 0, "column": 0, "primary": "a"}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[31m" + MATCH + label_text("a") + "ed" + RESET + DIM + "\x1b[32mgreen" + RESET + RESET,
        )


class DimmingAndMatchStylingTests(unittest.TestCase):
    def test_active_query_dims_plain_text_backdrop(self):
        lines = ["hello world"]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "primary": "a"}],
            [{"row": 0, "column": 0}],
        )

        self.assertEqual(
            rendered,
            DIM + MATCH + label_text("a") + "ello" + RESET + DIM + " world" + RESET,
        )

    def test_active_query_dims_styled_backdrop(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "primary": "a"}],
            [{"row": 0, "column": 0}],
        )

        self.assertEqual(
            rendered,
            DIM + "\x1b[31m" + MATCH + label_text("a") + "ello" + RESET + DIM + RESET + RESET,
        )

    def test_match_highlight_applies_to_remaining_chars_after_label(self):
        lines = [AnsiLine("\x1b[32mhello\x1b[0m")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "primary": "s"}],
            [{"row": 0, "column": 0}],
        )

        self.assertIn(MATCH + "ello" + RESET + DIM, rendered)

    def test_two_labeled_matches_on_plain_line(self):
        lines = ["target target"]
        rendered = render_overlay(
            lines,
            "target",
            [
                {"row": 0, "column": 0, "primary": "a"},
                {"row": 0, "column": 7, "primary": "b"},
            ],
            [
                {"row": 0, "column": 0},
                {"row": 0, "column": 7},
            ],
        )

        self.assertEqual(
            rendered,
            DIM
            + MATCH
            + label_text("a")
            + "arget"
            + RESET
            + DIM
            + " "
            + MATCH
            + label_text("b")
            + "arget"
            + RESET
            + DIM
            + RESET,
        )

    def test_unlabeled_match_gets_highlight_without_label(self):
        lines = [AnsiLine("hello world")]
        rendered = render_overlay(
            lines,
            "hello",
            [],
            [{"row": 0, "column": 0}],
        )

        self.assertEqual(
            rendered,
            DIM + MATCH + "hello" + RESET + DIM + " world" + RESET,
        )

    def test_no_match_with_active_query_shows_dim_only(self):
        lines = [AnsiLine("\x1b[33mno match\x1b[0m")]
        rendered = render_overlay(lines, "zz", [], [])

        self.assertEqual(
            rendered,
            DIM + "\x1b[33mno match" + RESET + RESET,
        )
        self.assertNotIn(MATCH, rendered)
        self.assertNotIn("\x1b[7m", rendered)

    def test_empty_query_shows_undimmed_clean_content(self):
        lines = [AnsiLine("\x1b[31mclean\x1b[0m")]
        rendered = render_overlay(lines, "", [], [])

        self.assertEqual(rendered, "\x1b[31mclean\x1b[0m")
        self.assertNotIn("\x1b[2m", rendered)
        self.assertNotIn(MATCH, rendered)

    def test_dimming_resets_at_line_boundaries(self):
        lines = [
            AnsiLine("\x1b[31mfirst\x1b[0m"),
            AnsiLine("\x1b[32msecond\x1b[0m"),
        ]
        rendered = render_overlay(
            lines,
            "first",
            [{"row": 0, "column": 0, "primary": "a"}],
            [{"row": 0, "column": 0}],
        )

        first, second = rendered.split("\n", 1)
        self.assertTrue(first.startswith("\x1b[2m"))
        self.assertTrue(first.endswith("\x1b[0m"))
        self.assertTrue(second.startswith("\x1b[2m"))
        self.assertTrue(second.endswith("\x1b[0m"))

    def test_mixed_plain_and_styled_lines_both_dimmed(self):
        lines = [
            AnsiLine("\x1b[31mhello\x1b[0m"),
            AnsiLine("world"),
        ]
        rendered = render_overlay(
            lines,
            "hello",
            [],
            [{"row": 0, "column": 0}],
        )

        first, second = rendered.split("\n", 1)
        self.assertIn("\x1b[2m", first)
        self.assertIn("\x1b[2m", second)
        self.assertTrue(second.endswith("\x1b[0m"))


class PhasedLabelRenderingTests(unittest.TestCase):
    def two_key_labels(self):
        return [
            {"row": 0, "column": 0, "primary": "a", "secondary": None},
            {"row": 0, "column": 7, "primary": "a", "secondary": "b"},
        ]

    def test_primary_state_renders_first_keys(self):
        rendered = render_overlay(
            ["target target"],
            "target",
            self.two_key_labels(),
        )

        self.assertIn(label_text("a"), rendered)

    def test_extended_state_renders_second_keys_for_candidates_only(self):
        rendered = render_overlay(
            ["target target"],
            "target",
            self.two_key_labels(),
            active_prefix="a",
        )

        self.assertIn(label_text("b"), rendered)
        self.assertIn(label_text("a"), rendered)

    def test_extended_state_keeps_one_key_target_visible_for_confirmation(self):
        rendered = render_overlay(
            ["target target"],
            "target",
            self.two_key_labels(),
            active_prefix="a",
        )

        self.assertEqual(rendered.count(label_text("a")), 1)

    def test_extended_state_hides_unrelated_primaries(self):
        labels = [
            {"row": 0, "column": 0, "primary": "a", "secondary": None},
            {"row": 0, "column": 7, "primary": "a", "secondary": "b"},
            {"row": 1, "column": 0, "primary": "c", "secondary": None},
        ]
        rendered = render_overlay(
            ["target target", "target"],
            "target",
            labels,
            active_prefix="a",
        )

        self.assertIn(label_text("b"), rendered)
        self.assertNotIn(label_text("c"), rendered)

    def test_extended_render_does_not_shift_adjacent_content(self):
        primary = render_overlay(
            ["target target"],
            "target",
            self.two_key_labels(),
        )
        extended = render_overlay(
            ["target target"],
            "target",
            self.two_key_labels(),
            active_prefix="a",
        )

        self.assertEqual(
            len(primary.splitlines()[0]),
            len(extended.splitlines()[0]),
        )

    def test_terminal_frame_prompt_shows_extended_prefix_and_confirmation(self):
        frame = render_terminal_frame("alpha", extended="a")

        self.assertIn(" flash:  [a] Enter=confirm ", frame)
        self.assertIn(PROMPT, frame)


if __name__ == "__main__":
    unittest.main()
