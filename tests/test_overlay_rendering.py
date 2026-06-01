import unittest

from scripts.flash import AnsiLine, render_overlay, render_terminal_frame


class OverlayRenderingTests(unittest.TestCase):
    def test_renders_visible_viewport_without_extra_prompt_row(self):
        self.assertEqual(
            render_overlay(["alpha", "beta"], "be", []),
            "\x1b[2malpha\x1b[0m\n\x1b[2mbeta\x1b[0m",
        )

    def test_overlays_labels_on_first_character_of_labeled_matches(self):
        self.assertEqual(
            render_overlay(
                ["target target", "target"],
                "target",
                [
                    {"row": 0, "column": 0, "label": "a"},
                    {"row": 0, "column": 7, "label": "b"},
                    {"row": 1, "column": 0, "label": "c"},
                ],
            ),
            "\x1b[2m\x1b[1;33maarget\x1b[0m\x1b[2m \x1b[1;33mbarget\x1b[0m\x1b[2m\x1b[0m\n"
            "\x1b[2m\x1b[1;33mcarget\x1b[0m\x1b[2m\x1b[0m",
        )

    def test_preserves_line_grid_when_overlaying_labels(self):
        rendered_lines = render_overlay(
            ["  target  ", "xx target"],
            "target",
            [
                {"row": 0, "column": 2, "label": "s"},
                {"row": 1, "column": 3, "label": "d"},
            ],
        ).splitlines()

        self.assertEqual(
            rendered_lines[:2],
            [
                "\x1b[2m  \x1b[1;33msarget\x1b[0m\x1b[2m  \x1b[0m",
                "\x1b[2mxx \x1b[1;33mdarget\x1b[0m\x1b[2m\x1b[0m",
            ],
        )

    def test_no_match_and_no_label_states_render_without_control_sequences(self):
        rendered = render_overlay(["alpha", "beta"], "zz", [])

        self.assertEqual(
            rendered, "\x1b[2malpha\x1b[0m\n\x1b[2mbeta\x1b[0m"
        )
        self.assertIn("\x1b[2m", rendered)

    def test_terminal_frame_redraws_from_origin_with_carriage_returns(self):
        self.assertEqual(
            render_terminal_frame("alpha\nbeta"),
            "\x1b[?25l\x1b[Halpha\r\nbeta\x1b[2;1H\x1b[7m flash:  \x1b[0m\x1b[K\x1b[0J\x1b[?25h",
        )


class StyledOverlayRenderingTests(unittest.TestCase):
    def test_label_on_ansi_colored_line_replaces_visible_char(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m world")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "label": "a"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[31m\x1b[1;33m\x1b[7ma\x1b[27mello\x1b[0m\x1b[2m\x1b[0m world\x1b[0m",
        )

    def test_label_on_fg_colored_text(self):
        lines = [AnsiLine("\x1b[32mgreen\x1b[0m")]
        rendered = render_overlay(
            lines,
            "green",
            [{"row": 0, "column": 0, "label": "s"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[32m\x1b[1;33m\x1b[7ms\x1b[27mreen\x1b[0m\x1b[2m\x1b[0m\x1b[0m",
        )

    def test_label_on_bg_colored_text(self):
        lines = [AnsiLine("\x1b[44mblue bg\x1b[0m")]
        rendered = render_overlay(
            lines,
            "blue",
            [{"row": 0, "column": 0, "label": "d"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[44m\x1b[1;33m\x1b[7md\x1b[27mlue\x1b[0m\x1b[2m bg\x1b[0m\x1b[0m",
        )

    def test_label_at_middle_visible_position_in_styled_line(self):
        lines = [AnsiLine("\x1b[33mabctargetxyz\x1b[0m")]
        rendered = render_overlay(
            lines,
            "target",
            [{"row": 0, "column": 3, "label": "s"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[33mabc\x1b[1;33m\x1b[7ms\x1b[27marget\x1b[0m\x1b[2mxyz\x1b[0m\x1b[0m",
        )

    def test_labels_on_plain_lines_through_ansiline_produce_v1_output(self):
        lines = [AnsiLine("target target"), AnsiLine("target")]
        rendered = render_overlay(
            lines,
            "target",
            [
                {"row": 0, "column": 0, "label": "a"},
                {"row": 0, "column": 7, "label": "b"},
                {"row": 1, "column": 0, "label": "c"},
            ],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[1;33maarget\x1b[0m\x1b[2m \x1b[1;33mbarget\x1b[0m\x1b[2m\x1b[0m\n"
            "\x1b[2m\x1b[1;33mcarget\x1b[0m\x1b[2m\x1b[0m",
        )

    def test_no_match_state_renders_styled_content_cleanly(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(lines, "zz", [])

        self.assertEqual(rendered, "\x1b[2m\x1b[31mhello\x1b[0m\x1b[0m")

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
                {"row": 0, "column": 0, "label": "a"},
                {"row": 0, "column": 6, "label": "b"},
            ],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[31m\x1b[1;33m\x1b[7ma\x1b[27mello\x1b[0m\x1b[2m \x1b[1;33m\x1b[7mb\x1b[27mello\x1b[0m\x1b[2m\x1b[0m\x1b[0m",
        )

    def test_label_styling_resets_at_line_boundaries(self):
        lines = [
            AnsiLine("\x1b[32mhello\x1b[0m"),
            AnsiLine("world"),
        ]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "label": "s"}],
        )

        first, second = rendered.split("\n", 1)
        self.assertNotIn("\x1b[7m", second)
        self.assertEqual(
            first,
            "\x1b[2m\x1b[32m\x1b[1;33m\x1b[7ms\x1b[27mello\x1b[0m\x1b[2m\x1b[0m\x1b[0m",
        )
        self.assertEqual(second, "\x1b[2mworld\x1b[0m")

    def test_label_restores_original_colors_after_styling(self):
        lines = [AnsiLine("\x1b[31mred\x1b[32mgreen\x1b[0m")]
        rendered = render_overlay(
            lines,
            "red",
            [{"row": 0, "column": 0, "label": "a"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[31m\x1b[1;33m\x1b[7ma\x1b[27med\x1b[0m\x1b[2m\x1b[32mgreen\x1b[0m\x1b[0m",
        )


class DimmingAndMatchStylingTests(unittest.TestCase):
    def test_active_query_dims_plain_text_backdrop(self):
        lines = ["hello world"]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "label": "a"}],
            [{"row": 0, "column": 0}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[1;33maello\x1b[0m\x1b[2m world\x1b[0m",
        )

    def test_active_query_dims_styled_backdrop(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "label": "a"}],
            [{"row": 0, "column": 0}],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[31m\x1b[1;33m\x1b[7ma\x1b[27mello\x1b[0m\x1b[2m\x1b[0m\x1b[0m",
        )

    def test_match_highlight_applies_to_remaining_chars_after_label(self):
        lines = [AnsiLine("\x1b[32mhello\x1b[0m")]
        rendered = render_overlay(
            lines,
            "hello",
            [{"row": 0, "column": 0, "label": "s"}],
            [{"row": 0, "column": 0}],
        )

        self.assertIn("\x1b[27mello\x1b[0m\x1b[2m", rendered)

    def test_two_labeled_matches_on_plain_line(self):
        lines = ["target target"]
        rendered = render_overlay(
            lines,
            "target",
            [
                {"row": 0, "column": 0, "label": "a"},
                {"row": 0, "column": 7, "label": "b"},
            ],
            [
                {"row": 0, "column": 0},
                {"row": 0, "column": 7},
            ],
        )

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[1;33maarget\x1b[0m\x1b[2m \x1b[1;33mbarget\x1b[0m\x1b[2m\x1b[0m",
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
            "\x1b[2m\x1b[1;33mhello\x1b[0m\x1b[2m world\x1b[0m",
        )

    def test_no_match_with_active_query_shows_dim_only(self):
        lines = [AnsiLine("\x1b[33mno match\x1b[0m")]
        rendered = render_overlay(lines, "zz", [], [])

        self.assertEqual(
            rendered,
            "\x1b[2m\x1b[33mno match\x1b[0m\x1b[0m",
        )
        self.assertNotIn("\x1b[1;33m", rendered)
        self.assertNotIn("\x1b[7m", rendered)

    def test_empty_query_shows_undimmed_clean_content(self):
        lines = [AnsiLine("\x1b[31mclean\x1b[0m")]
        rendered = render_overlay(lines, "", [], [])

        self.assertEqual(rendered, "\x1b[31mclean\x1b[0m")
        self.assertNotIn("\x1b[2m", rendered)
        self.assertNotIn("\x1b[1;33m", rendered)

    def test_dimming_resets_at_line_boundaries(self):
        lines = [
            AnsiLine("\x1b[31mfirst\x1b[0m"),
            AnsiLine("\x1b[32msecond\x1b[0m"),
        ]
        rendered = render_overlay(
            lines,
            "first",
            [{"row": 0, "column": 0, "label": "a"}],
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


if __name__ == "__main__":
    unittest.main()
