import unittest

from scripts.flash import render_overlay, render_terminal_frame


class OverlayRenderingTests(unittest.TestCase):
    def test_renders_visible_viewport_and_query_prompt(self):
        self.assertEqual(
            render_overlay(["alpha", "beta"], "be", []),
            "alpha\nbeta\nflash: be",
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
            "aarget barget\ncarget\nflash: target",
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

        self.assertEqual(rendered, "alpha\nbeta\nflash: zz")
        self.assertNotIn("\x1b", rendered)

    def test_terminal_frame_redraws_from_origin_with_carriage_returns(self):
        self.assertEqual(
            render_terminal_frame("alpha\nbeta\nflash: be"),
            "\x1b[H\x1b[2Jalpha\r\nbeta\r\nflash: be",
        )


if __name__ == "__main__":
    unittest.main()
