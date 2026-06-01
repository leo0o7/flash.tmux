import unittest

from scripts.flash import AnsiLine


class AnsiLinePlainTextTests(unittest.TestCase):
    def test_plain_text_visible_text_equals_input(self):
        line = AnsiLine("hello world")
        self.assertEqual(line.visible_text, "hello world")

    def test_plain_text_visible_to_raw_is_identity(self):
        line = AnsiLine("hello world")
        self.assertEqual(line.visible_to_raw(0), 0)
        self.assertEqual(line.visible_to_raw(6), 6)

    def test_plain_text_render_returns_raw_unchanged(self):
        line = AnsiLine("hello world")
        self.assertEqual(line.render(), "hello world")


class AnsiLineAnsiParsingTests(unittest.TestCase):
    def test_strips_sgr_fg_color(self):
        line = AnsiLine("\x1b[31mred\x1b[0m")
        self.assertEqual(line.visible_text, "red")

    def test_strips_sgr_bg_color(self):
        line = AnsiLine("\x1b[42mgreen bg\x1b[0m")
        self.assertEqual(line.visible_text, "green bg")

    def test_strips_sgr_bold_dim_underline(self):
        line = AnsiLine("\x1b[1mbold\x1b[0m \x1b[2mdim\x1b[0m \x1b[4munderline\x1b[0m")
        self.assertEqual(line.visible_text, "bold dim underline")

    def test_strips_sgr_reset(self):
        line = AnsiLine("plain \x1b[0mreset")
        self.assertEqual(line.visible_text, "plain reset")

    def test_strips_multiple_sgr_in_one_sequence(self):
        line = AnsiLine("\x1b[1;33myellow bold\x1b[0m")
        self.assertEqual(line.visible_text, "yellow bold")

    def test_strips_sequential_sgr_sequences(self):
        line = AnsiLine("\x1b[31mred\x1b[32mgreen\x1b[0m")
        self.assertEqual(line.visible_text, "redgreen")

    def test_strips_non_sgr_csi_sequences(self):
        line = AnsiLine("\x1b[2Jcleared\x1b[Hhome")
        self.assertEqual(line.visible_text, "clearedhome")


class AnsiLinePositionMappingTests(unittest.TestCase):
    def test_visible_column_before_ansi(self):
        line = AnsiLine("ab\x1b[31mc")
        self.assertEqual(line.visible_to_raw(0), 0)
        self.assertEqual(line.visible_to_raw(1), 1)

    def test_visible_column_between_ansi(self):
        line = AnsiLine("\x1b[31ma\x1b[0mb")
        self.assertEqual(line.visible_to_raw(0), 5)
        self.assertEqual(line.visible_to_raw(1), 10)

    def test_visible_column_after_ansi(self):
        line = AnsiLine("\x1b[1;32mabc")
        self.assertEqual(line.visible_to_raw(0), 7)

    def test_plain_lines_have_one_to_one_mapping(self):
        line = AnsiLine("abcdef")
        for i in range(6):
            self.assertEqual(line.visible_to_raw(i), i)

    def test_adjacent_sgr_sequences(self):
        line = AnsiLine("\x1b[31m\x1b[1ma")
        self.assertEqual(line.visible_to_raw(0), 9)

    def test_trailing_escape_sequence(self):
        line = AnsiLine("abc\x1b[0m")
        self.assertEqual(line.visible_text, "abc")
        self.assertEqual(line.visible_to_raw(2), 2)

    def test_only_ansi_no_visible(self):
        line = AnsiLine("\x1b[31m\x1b[0m")
        self.assertEqual(line.visible_text, "")

    def test_visible_to_raw_on_empty_visible(self):
        line = AnsiLine("\x1b[31m")
        self.assertEqual(line.visible_to_raw(0), 5)


class AnsiLineMalformedSequenceTests(unittest.TestCase):
    def test_truncated_escape_no_crash(self):
        line = AnsiLine("abc\x1b")
        self.assertEqual(line.visible_text, "abc")

    def test_truncated_csi_no_crash(self):
        line = AnsiLine("abc\x1b[3")
        self.assertEqual(line.visible_text, "abc")

    def test_truncated_csi_with_params_no_crash(self):
        line = AnsiLine("abc\x1b[31")
        self.assertEqual(line.visible_text, "abc")


if __name__ == "__main__":
    unittest.main()
