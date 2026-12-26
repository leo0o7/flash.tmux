import unittest

from scripts.flash import assign_composite_labels, search_composite


def pane(lines, pane_id="%1"):
    return {
        "pane_id": pane_id,
        "in_mode": True,
        "left": 0,
        "top": 0,
        "width": max(len(line) for line in lines),
        "height": len(lines),
        "lines": list(lines),
    }


def label_keys(lines, query, alphabet):
    single = pane(lines)
    matches = search_composite([single], query)
    return assign_composite_labels([single], query, matches, alphabet)


class TokenAssignmentTests(unittest.TestCase):
    def test_skips_duplicates_and_labels_that_cannot_fit_one_cell(self):
        labels = label_keys(["x x x"], "x", "aa東\u0301b")
        self.assertEqual([m["primary"] for m in labels], ["a", "b", "a"])

    def test_assigns_one_key_tokens_in_match_order(self):
        labeled = label_keys(["target target", "target"], "target", "abc")

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("a", None), ("b", None), ("c", None)],
        )

    def test_first_matches_get_one_key_and_rest_get_two_key_tokens(self):
        labeled = label_keys(
            ["target target", "target target"], "target", "ab"
        )

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("a", None), ("b", None), ("a", "b"), ("b", "a")],
        )

    def test_two_key_ordering_is_deterministic(self):
        labeled = label_keys(
            ["target target target target target target"], "target", "ab"
        )

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("a", None), ("b", None), ("a", "b"), ("b", "a")],
        )

    def test_repeated_key_pairs_are_absent(self):
        labeled = label_keys(
            ["target target target target target"], "target", "ab"
        )

        for match in labeled:
            self.assertNotEqual(match["primary"], match["secondary"])

    def test_skips_labels_that_extend_query_into_any_visible_match(self):
        labeled = label_keys(["sea", "set", "seam"], "se", "atx")

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("x", None)],
        )

    def test_smartcase_controls_whether_label_extensions_are_unsafe(self):
        labeled = label_keys(["Sea", "seA", "sez"], "Se", "az")

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("z", None)],
        )

    def test_word_continuation_labels_are_reserved_globally(self):
        labeled = label_keys(["word words wordy"], "word", "syx")

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("x", None)],
        )

    def test_excess_matches_are_unlabeled_when_labels_run_out(self):
        labeled = label_keys(
            ["target target target target target target"], "target", "ab"
        )

        self.assertEqual(
            [(m["primary"], m["secondary"]) for m in labeled],
            [("a", None), ("b", None), ("a", "b"), ("b", "a")],
        )

    def test_labels_are_skipped_for_all_matches_when_they_extend_search(self):
        labeled = label_keys(["tea", "ted"], "te", "ad")

        self.assertEqual(labeled, [])

    def test_capacity_exhaustion_is_graceful(self):
        labeled = label_keys(
            ["target target target target target target target target"], "target", "ab"
        )

        self.assertEqual(len(labeled), 4)

    def test_reserved_keys_never_become_primary_prefixes(self):
        labeled = label_keys(["sea ses sea ses sea ses"], "se", "asx")

        for match in labeled:
            self.assertEqual(match["primary"], "x")


if __name__ == "__main__":
    unittest.main()
