#!/usr/bin/env python3
import argparse
import select
import sys
import termios
import tty


def normalize_visible_lines(captured_text):
    return captured_text.splitlines()


def search_visible_lines(lines, query):
    if query == "":
        return []

    matches = []
    case_sensitive = any(character.isupper() for character in query)
    needle = query if case_sensitive else query.lower()
    for row, line in enumerate(lines):
        haystack = line if case_sensitive else line.lower()
        column = haystack.find(needle)
        while column != -1:
            matches.append({"row": row, "column": column})
            column = haystack.find(needle, column + 1)
    return matches


def assign_labels(lines, query, matches, alphabet):
    safe_labels = [
        label for label in alphabet if not search_visible_lines(lines, query + label)
    ]
    labeled_matches = []
    ordered_matches = sorted(matches, key=lambda item: (item["row"], item["column"]))
    for match, label in zip(ordered_matches, safe_labels):
        labeled_matches.append(
            {"row": match["row"], "column": match["column"], "label": label}
        )
    return labeled_matches


def render_overlay(lines, query, labeled_matches):
    rendered_lines = [list(line) for line in lines]
    for labeled_match in labeled_matches:
        row = labeled_match["row"]
        column = labeled_match["column"]
        if row < len(rendered_lines) and column < len(rendered_lines[row]):
            rendered_lines[row][column] = labeled_match["label"]
    return "\n".join(
        [*("".join(line) for line in rendered_lines), f"flash: {query}"]
    )


def render_input_state(lines, query, alphabet):
    matches = search_visible_lines(lines, query)
    labeled_matches = assign_labels(lines, query, matches, alphabet)
    return render_overlay(lines, query, labeled_matches), labeled_matches


def run_input_controller(lines, alphabet, terminal):
    query = ""
    selected_match = None

    terminal.enter_raw_mode()
    try:
        rendered, labeled_matches = render_input_state(lines, query, alphabet)
        terminal.write(rendered)

        while selected_match is None:
            key = terminal.read_key()

            if key in ("", "\x1b", "\x03"):
                break
            if key.startswith("\x1b"):
                continue
            if key in ("\r", "\n"):
                continue
            if key in ("\x7f", "\b"):
                query = query[:-1]
            else:
                for labeled_match in labeled_matches:
                    if key == labeled_match["label"]:
                        selected_match = labeled_match
                        break
                if selected_match is not None:
                    break
                if len(key) == 1 and key.isprintable():
                    query += key
                else:
                    continue

            rendered, labeled_matches = render_input_state(lines, query, alphabet)
            terminal.write(rendered)
    finally:
        terminal.restore()

    return selected_match


class Terminal:
    def __init__(self, input_stream, output_stream):
        self.input_stream = input_stream
        self.output_stream = output_stream
        self.original_attributes = None

    def enter_raw_mode(self):
        self.original_attributes = termios.tcgetattr(self.input_stream.fileno())
        tty.setraw(self.input_stream.fileno())

    def restore(self):
        if self.original_attributes is not None:
            termios.tcsetattr(
                self.input_stream.fileno(), termios.TCSADRAIN, self.original_attributes
            )
            self.original_attributes = None

    def read_key(self):
        key = self.input_stream.read(1)
        if key == "\x1b":
            ready, _, _ = select.select([self.input_stream], [], [], 0.01)
            if ready:
                key += self.input_stream.read(2)
        return key

    def write(self, text):
        self.output_stream.write(text)
        self.output_stream.flush()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.pane_in_mode != "1":
        print("flash.tmux: not in copy-mode; no-op", file=sys.stderr)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
