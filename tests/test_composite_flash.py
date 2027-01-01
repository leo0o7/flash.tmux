import unittest

from scripts.flash import (
    AnsiLine,
    CellMap,
    normalize_visible_lines,
    render_overlay,
    single_pane_model,
    slice_visible,
    assign_composite_labels,
    compose_canvas,
    continuation_keys,
    render_canvas_text,
    search_composite,
)


def pane(lines, pane_id="%1", left=0, top=0, width=None, height=None):
    return {
        "pane_id": pane_id,
        "in_mode": True,
        "left": left,
        "top": top,
        "width": width if width is not None else max(len(line) for line in lines),
        "height": height if height is not None else len(lines),
        "lines": list(lines),
    }


def visible_rows(canvas):
    return [row.visible_text for row in canvas]


class CompositeCanvasTests(unittest.TestCase):
    def test_unicode_canvas_round_trip_and_right_pane_label(self):
        for prefix in ["東京", "cafe\u0301", "👩‍💻", "🚀", "🇮🇹"]:
            with self.subTest(prefix=prefix):
                left = pane(["\x1b[31m" + prefix + "\x1b[0m"], "%1", 0, 0, 8)
                right = pane(["needle"], "%2", 9, 0, 8)
                lines = compose_canvas([right, left], 17, 1)
                self.assertEqual(lines[0].grid.width, 17)
                self.assertEqual(slice_visible(lines[0], 9, 17), "needle  ")
                matches = search_composite([left, right], "nee")
                labels = assign_composite_labels([left, right], "nee", matches, "as")
                rendered = render_overlay(lines, "nee", labels)
                self.assertEqual(labels[0]["global_column"], 9)
                self.assertEqual(slice_visible(AnsiLine(rendered), 9, 17), "aeedle  ")

    def test_labels_replace_whole_glyphs_without_shifting_following_text(self):
        for glyph in ["東", "e\u0301", "👩‍💻", "🚀", "🇮🇹"]:
            with self.subTest(glyph=glyph):
                line = AnsiLine("東京 " + glyph + " next")
                panes = single_pane_model([line])
                query = glyph + " next"
                matches = search_composite(panes, query)
                labels = assign_composite_labels(panes, query, matches, "as")
                rendered = render_overlay([line], query, labels)
                self.assertEqual(labels[0]["global_column"], 5)
                self.assertEqual(AnsiLine(rendered).grid.width, line.grid.width)
                self.assertEqual(AnsiLine(rendered).visible_text,
                                 "東京 " + "a".ljust(CellMap(glyph).width) + " next")

    def test_clipping_does_not_split_a_wide_glyph(self):
        line = compose_canvas([pane(["a東"], width=2)], 2, 1)[0]
        self.assertEqual(line.visible_text, "a ")

    def test_tabs_use_pane_local_cells_before_padding(self):
        left = pane([""], "%1", 0, 0, 82)
        right = pane(["origin\turl", "\tremote", "\x1b[31m東京\x1b[0m\titem\tend"],
                     "%2", 83, 0, 81)
        rows = compose_canvas([left, right], 164, 3)
        for row, expected in zip(rows, ["url", "remote", "item    end"]):
            self.assertEqual(row.grid.width, 164)
            self.assertNotIn("\t", row.raw)
            self.assertEqual(slice_visible(row, 91, 164).rstrip(), expected)

    def test_unicode_separators_do_not_create_rows(self):
        rows = normalize_visible_lines("a\u2028b\u2029c\n\n")
        self.assertEqual(visible_rows(rows), ["a\u2028b\u2029c", ""])

    def test_nested_split_junctions(self):
        right = [pane(["bb"], left=3), pane(["cc"], left=3, top=2)]
        left = pane(["aa"], height=3)
        self.assertEqual(visible_rows(compose_canvas([left, *right], 5, 3)),
                         ["aa│bb", "  ├──", "  │cc"])
        grid = [pane(["aa"]), pane(["dd"], top=2), *right]
        self.assertEqual(visible_rows(compose_canvas(grid, 5, 3)),
                         ["aa│bb", "──┼──", "dd│cc"])

    def test_adjacent_junctions_on_staggered_splits(self):
        panes = [pane(["aa"]), pane(["bbb"], left=3),
                 pane(["ccc"], top=2), pane(["dd"], left=4, top=2)]
        self.assertEqual(visible_rows(compose_canvas(panes, 6, 3)),
                         ["aa│bbb", "──┴┬──", "ccc│dd"])

    def test_horizontal_layout_places_panes_and_draws_divider(self):
        left = pane(["alpha ", "beta "], "%1", 0, 0, 5, 2)
        right = pane(["xyz ", "uvw "], "%2", 6, 0, 4, 2)

        canvas = compose_canvas([left, right], 11, 2)

        self.assertEqual(
            visible_rows(canvas),
            ["alpha│xyz  ", "beta │uvw  "],
        )
        self.assertEqual(canvas[0].visible_text[5], "│")

    def test_vertical_layout_places_panes_by_top_offset(self):
        top = pane(["alpha"], "%1", 0, 0, 5, 1)
        bottom = pane(["beta"], "%2", 0, 2, 4, 1)

        canvas = compose_canvas([top, bottom], 5, 3)

        self.assertEqual(
            visible_rows(canvas),
            ["alpha", "──── ", "beta "],
        )

    def test_asymmetric_layout_mixes_gaps_and_offsets(self):
        top_left = pane(["aa"], "%1", 0, 0, 2, 2)
        top_right = pane(["bb"], "%2", 4, 0, 2, 1)
        bottom_right = pane(["cc"], "%3", 4, 2, 2, 1)

        canvas = compose_canvas([top_left, top_right, bottom_right], 6, 3)

        self.assertEqual(
            visible_rows(canvas),
            ["aa  bb", "    ──", "    cc"],
        )

    def test_ansi_content_stays_at_its_global_coordinate(self):
        colored = pane(["\x1b[31mred\x1b[0m"], "%1", 2, 1, 3, 1)

        canvas = compose_canvas([colored], 8, 3)

        row = canvas[1]
        self.assertEqual(row.visible_text, "  red   ")
        self.assertIn("\x1b[31m", row.render())

    def test_missing_captured_rows_are_blank_padded(self):
        short = pane(["only"], "%1", 0, 0, 4, 3)

        canvas = compose_canvas([short], 4, 3)

        self.assertEqual(
            visible_rows(canvas),
            ["only", "    ", "    "],
        )

    def test_canvas_text_round_trips_through_splitlines(self):
        left = pane(["alpha ", "beta "], "%1", 0, 0, 5, 2)
        right = pane(["xyz ", "uvw "], "%2", 6, 0, 4, 2)

        text = render_canvas_text([left, right], 11, 2)

        self.assertEqual(
            [AnsiLine(line).visible_text for line in text.splitlines()],
            ["alpha│xyz  ", "beta │uvw  "],
        )

    def test_short_pane_line_does_not_shift_following_pane(self):
        left = pane(["se"], "%1", 0, 0, 3, 1)
        right = pane(["arch"], "%2", 2, 0, 4, 1)

        canvas = compose_canvas([left, right], 6, 1)

        self.assertEqual(visible_rows(canvas), ["search"])


class CompositeSearchTests(unittest.TestCase):
    def test_matches_are_translated_and_sorted_row_major_globally(self):
        top_left = pane(["target target"], "%1", 0, 0, 13, 2)
        bottom_right = pane(["target"], "%2", 10, 1, 6, 1)

        matches = search_composite([top_left, bottom_right], "target")

        self.assertEqual(
            matches,
            [
                {
                    "pane_id": "%1",
                    "row": 0,
                    "column": 0,
                    "global_row": 0,
                    "global_column": 0,
                },
                {
                    "pane_id": "%1",
                    "row": 0,
                    "column": 7,
                    "global_row": 0,
                    "global_column": 7,
                },
                {
                    "pane_id": "%2",
                    "row": 0,
                    "column": 0,
                    "global_row": 1,
                    "global_column": 10,
                },
            ],
        )

    def test_queries_cannot_cross_a_pane_edge(self):
        left = pane(["se"], "%1", 0, 0, 3, 1)
        right = pane(["arch"], "%2", 2, 0, 4, 1)

        self.assertEqual(search_composite([left, right], "se "), [])
        self.assertEqual(search_composite([left, right], "sea"), [])
        self.assertEqual(len(search_composite([left, right], "se")), 1)

    def test_queries_cannot_match_across_gap_and_other_pane(self):
        left = pane(["hel"], "%1", 0, 0, 3, 1)
        right = pane(["lo"], "%2", 4, 0, 2, 1)

        self.assertEqual(search_composite([left, right], "hello"), [])

    def test_boundary_continuation_uses_local_line_not_neighbor(self):
        left = pane(["se"], "%1", 0, 0, 3, 1)
        right = pane(["arch"], "%2", 2, 0, 4, 1)
        matches = search_composite([left, right], "se")

        self.assertFalse("a" in continuation_keys([left, right], "se", matches))

    def test_continuation_within_a_pane_still_reserves_keys(self):
        single = pane(["sea"], "%1", 0, 0, 3, 1)
        matches = search_composite([single], "se")

        self.assertTrue("a" in continuation_keys([single], "se", matches))
        self.assertFalse("z" in continuation_keys([single], "se", matches))


class CompositeLabelAssignmentTests(unittest.TestCase):
    def test_labels_follow_global_row_major_order(self):
        top_left = pane(["target"], "%1", 0, 0, 6, 1)
        bottom_right = pane(["target"], "%2", 10, 1, 6, 1)
        matches = search_composite([top_left, bottom_right], "target")

        labeled = assign_composite_labels([top_left, bottom_right], "target", matches, "ab")

        self.assertEqual(
            labeled,
            [
                {
                    "pane_id": "%1",
                    "row": 0,
                    "column": 0,
                    "global_row": 0,
                    "global_column": 0,
                    "primary": "a",
                    "secondary": None,
                },
                {
                    "pane_id": "%2",
                    "row": 0,
                    "column": 0,
                    "global_row": 1,
                    "global_column": 10,
                    "primary": "b",
                    "secondary": None,
                },
            ],
        )

    def test_reserved_continuation_keys_are_not_used_as_labels(self):
        single = pane(["sea", "set"], "%1", 0, 0, 3, 2)
        matches = search_composite([single], "se")

        labeled = assign_composite_labels([single], "se", matches, "atx")

        self.assertEqual(
            [match["primary"] for match in labeled],
            ["x"],
        )

    def test_excess_matches_stop_when_token_capacity_is_exhausted(self):
        single = pane(["target target target target target"], "%1", 0, 0, 40, 1)
        matches = search_composite([single], "target")

        labeled = assign_composite_labels([single], "target", matches, "ab")

        self.assertEqual(
            [match["primary"] for match in labeled],
            ["a", "b", "a", "b"],
        )
        self.assertEqual(len(labeled), 4)

    def test_ansi_lines_are_searched_by_visible_text(self):
        single = pane([AnsiLine("\x1b[31mred\x1b[0m")], "%1", 0, 0, 3, 1)

        self.assertEqual(len(search_composite([single], "red")), 1)


if __name__ == "__main__":
    unittest.main()
