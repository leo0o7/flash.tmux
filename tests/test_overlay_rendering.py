import unittest

from scripts.flash import AnsiLine, render_overlay, render_terminal_frame


class OverlayRenderingTests(unittest.TestCase):
    def test_renders_visible_viewport_without_extra_prompt_row(self):
        self.assertEqual(
            render_overlay(["alpha", "beta"], "be", []),
            "alpha\nbeta",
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
            "aarget barget\ncarget",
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

        self.assertEqual(rendered_lines[:2], ["  sarget  ", "xx darget"])
        self.assertEqual([len(line) for line in rendered_lines[:2]], [10, 9])

    def test_no_match_and_no_label_states_render_without_control_sequences(self):
        rendered = render_overlay(["alpha", "beta"], "zz", [])

        self.assertEqual(rendered, "alpha\nbeta")
        self.assertNotIn("\x1b", rendered)

    def test_terminal_frame_redraws_from_origin_with_carriage_returns(self):
        self.assertEqual(
            render_terminal_frame("alpha\nbeta"),
            "\x1b[H\x1b[2Jalpha\r\nbeta",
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
            "\x1b[31m\x1b[7ma\x1b[27mello\x1b[0m world",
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
            "\x1b[32m\x1b[7ms\x1b[27mreen\x1b[0m",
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
            "\x1b[44m\x1b[7md\x1b[27mlue bg\x1b[0m",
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
            "\x1b[33mabc\x1b[7ms\x1b[27margetxyz\x1b[0m",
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

        self.assertEqual(rendered, "aarget barget\ncarget")
        self.assertNotIn("\x1b", rendered)

    def test_no_match_state_renders_styled_content_cleanly(self):
        lines = [AnsiLine("\x1b[31mhello\x1b[0m")]
        rendered = render_overlay(lines, "zz", [])

        self.assertEqual(rendered, "\x1b[31mhello\x1b[0m")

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
            "\x1b[31m\x1b[7ma\x1b[27mello \x1b[7mb\x1b[27mello\x1b[0m",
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
        self.assertEqual(first, "\x1b[32m\x1b[7ms\x1b[27mello\x1b[0m")
        self.assertEqual(second, "world")

    def test_label_restores_original_colors_after_styling(self):
        lines = [AnsiLine("\x1b[31mred\x1b[32mgreen\x1b[0m")]
        rendered = render_overlay(
            lines,
            "red",
            [{"row": 0, "column": 0, "label": "a"}],
        )

        self.assertEqual(
            rendered,
            "\x1b[31m\x1b[7ma\x1b[27med\x1b[32mgreen\x1b[0m",
        )


if __name__ == "__main__":
    unittest.main()
