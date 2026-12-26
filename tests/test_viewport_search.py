import unittest

from scripts.flash import normalize_visible_lines, search_visible_lines


class ViewportSearchTests(unittest.TestCase):
    def test_normalizes_capture_to_visible_lines_without_stripping_spaces(self):
        lines = normalize_visible_lines("  alpha  \n beta \n")
        self.assertEqual(
            [line.visible_text for line in lines],
            ["  alpha  ", " beta "],
        )

    def test_lowercase_expansion_does_not_shift_following_match(self):
        self.assertEqual(search_visible_lines(["İ target"], "target"), [{"row": 0, "column": 2}])

    def test_empty_query_returns_no_matches(self):
        self.assertEqual(search_visible_lines(["alpha"], ""), [])

    def test_lowercase_query_matches_case_insensitively(self):
        self.assertEqual(
            search_visible_lines(["Alpha beta ALPHA"], "alpha"),
            [{"row": 0, "column": 0}, {"row": 0, "column": 11}],
        )

    def test_query_with_uppercase_matches_case_sensitively(self):
        self.assertEqual(
            search_visible_lines(["Alpha alpha ALPHA"], "Alpha"),
            [{"row": 0, "column": 0}],
        )

    def test_matches_across_lines_are_top_to_bottom_left_to_right(self):
        self.assertEqual(
            search_visible_lines(["xx target target", "target xx", "none"], "target"),
            [
                {"row": 0, "column": 3},
                {"row": 0, "column": 10},
                {"row": 1, "column": 0},
            ],
        )


if __name__ == "__main__":
    unittest.main()
