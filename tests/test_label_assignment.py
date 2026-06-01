import unittest

from scripts.flash import assign_labels, search_visible_lines


class LabelAssignmentTests(unittest.TestCase):
    def test_assigns_labels_from_alphabet_in_match_order(self):
        lines = ["target target", "target"]
        matches = search_visible_lines(lines, "target")

        self.assertEqual(
            assign_labels(lines, "target", matches, "abc"),
            [
                {"row": 0, "column": 0, "label": "a"},
                {"row": 0, "column": 7, "label": "b"},
                {"row": 1, "column": 0, "label": "c"},
            ],
        )

    def test_skips_labels_that_extend_query_into_another_visible_match(self):
        lines = ["sea", "set", "seam"]
        matches = search_visible_lines(lines, "se")

        self.assertEqual(
            assign_labels(lines, "se", matches, "atx"),
            [
                {"row": 0, "column": 0, "label": "t"},
                {"row": 1, "column": 0, "label": "a"},
                {"row": 2, "column": 0, "label": "x"},
            ],
        )

    def test_smartcase_controls_whether_label_extensions_are_unsafe(self):
        lines = ["Sea", "seA", "sez"]
        matches = search_visible_lines(lines, "Se")

        self.assertEqual(
            assign_labels(lines, "Se", matches, "az"),
            [
                {"row": 0, "column": 0, "label": "z"},
            ],
        )

    def test_word_continuation_labels_do_not_exhaust_globally(self):
        lines = ["word words wordy"]
        matches = search_visible_lines(lines, "word")

        self.assertEqual(
            assign_labels(lines, "word", matches, "syx"),
            [
                {"row": 0, "column": 0, "label": "s"},
                {"row": 0, "column": 5, "label": "y"},
                {"row": 0, "column": 11, "label": "x"},
            ],
        )

    def test_excess_matches_are_unlabeled_when_labels_run_out(self):
        lines = ["target target", "target"]
        matches = search_visible_lines(lines, "target")

        self.assertEqual(
            assign_labels(lines, "target", matches, "ab"),
            [
                {"row": 0, "column": 0, "label": "a"},
                {"row": 0, "column": 7, "label": "b"},
            ],
        )

    def test_labels_are_skipped_only_for_matches_they_extend(self):
        lines = ["tea", "ted"]
        matches = search_visible_lines(lines, "te")

        self.assertEqual(
            assign_labels(lines, "te", matches, "ad"),
            [
                {"row": 0, "column": 0, "label": "d"},
                {"row": 1, "column": 0, "label": "a"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
