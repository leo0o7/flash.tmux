#!/usr/bin/env python3
import argparse
import os
import select
import shlex
import subprocess
import sys
import tempfile
import termios
import tty


class AnsiLine:
    def __init__(self, raw):
        self.raw = raw
        self._visible_text = None
        self._mapping = None

    @property
    def visible_text(self):
        if self._visible_text is None:
            self._compute()
        return self._visible_text

    def visible_to_raw(self, visible_col):
        if self._mapping is None:
            self._compute()
        if not self._mapping:
            return len(self.raw)
        if visible_col < 0:
            return self._mapping[0]
        if visible_col >= len(self._mapping):
            return len(self.raw)
        return self._mapping[visible_col]

    def render(self):
        return self.raw

    def _compute(self):
        visible = []
        mapping = []
        i = 0
        length = len(self.raw)
        while i < length:
            c = self.raw[i]
            if c == "\x1b":
                j = i + 1
                if j < length and self.raw[j] == "[":
                    j += 1
                    while j < length and self.raw[j] in "0123456789;:<=>?!":
                        j += 1
                    if j < length:
                        j += 1
                i = j
            else:
                visible.append(c)
                mapping.append(i)
                i += 1
        self._visible_text = "".join(visible)
        self._mapping = mapping


def _visible_text(line):
    if isinstance(line, AnsiLine):
        return line.visible_text
    return line


def normalize_visible_lines(captured_text):
    return [AnsiLine(line) for line in captured_text.splitlines()]


def search_visible_lines(lines, query):
    if query == "":
        return []

    matches = []
    case_sensitive = any(character.isupper() for character in query)
    needle = query if case_sensitive else query.lower()
    for row, line in enumerate(lines):
        haystack = _visible_text(line)
        if not case_sensitive:
            haystack = haystack.lower()
        column = haystack.find(needle)
        while column != -1:
            matches.append({"row": row, "column": column})
            column = haystack.find(needle, column + 1)
    return matches


def assign_labels(lines, query, matches, alphabet):
    labeled_matches = []
    ordered_matches = sorted(matches, key=lambda item: (item["row"], item["column"]))
    available_labels = [
        label
        for label in alphabet
        if not label_extends_any_match(lines, query, ordered_matches, label)
    ]
    for match in ordered_matches:
        label = next(iter(available_labels), None)
        if label is None:
            break
        available_labels.remove(label)
        labeled_matches.append(
            {"row": match["row"], "column": match["column"], "label": label}
        )
    return labeled_matches


def label_extends_any_match(lines, query, matches, label):
    return any(label_extends_match(lines, query, match, label) for match in matches)


def label_extends_match(lines, query, match, label):
    row = match["row"]
    column = match["column"] + len(query)
    text = _visible_text(lines[row])
    if row >= len(lines) or column >= len(text):
        return False

    next_character = text[column]
    if any(character.isupper() for character in query):
        return next_character == label
    return next_character.lower() == label.lower()


def render_overlay(lines, query, labeled_matches, all_matches=None):
    if all_matches is None:
        all_matches = labeled_matches

    rendered_lines = []
    for row, line in enumerate(lines):
        is_ansi_line = isinstance(line, AnsiLine)
        raw = line.render() if is_ansi_line else line
        has_ansi = is_ansi_line and "\x1b" in raw
        visible_text = line.visible_text if is_ansi_line else line

        match_starts = set()
        match_ends = set()
        for m in all_matches:
            if m["row"] == row:
                match_starts.add(m["column"])
                match_ends.add(m["column"] + len(query))

        labeled_positions = {}
        for m in labeled_matches:
            if m["row"] == row:
                labeled_positions[m["column"]] = m["label"]

        if not query:
            rendered_lines.append(raw)
            continue

        parts = ["\x1b[2m"]

        if has_ansi:
            ri = 0
            vi = 0
            while ri < len(raw):
                c = raw[ri]
                if c == "\x1b":
                    j = ri + 1
                    if j < len(raw) and raw[j] == "[":
                        j += 1
                        while j < len(raw) and raw[j] in "0123456789;:<=>?!":
                            j += 1
                        if j < len(raw):
                            j += 1
                    parts.append(raw[ri:j])
                    ri = j
                else:
                    if vi in match_starts:
                        parts.append("\x1b[1;33m")
                    if vi in labeled_positions:
                        label = labeled_positions[vi]
                        parts.append("\x1b[7m" + label + "\x1b[27m")
                    else:
                        parts.append(c)
                    if vi + 1 in match_ends:
                        parts.append("\x1b[0m\x1b[2m")
                    ri += 1
                    vi += 1
        else:
            for vi in range(len(visible_text)):
                if vi in match_starts:
                    parts.append("\x1b[1;33m")
                if vi in labeled_positions:
                    parts.append(labeled_positions[vi])
                else:
                    parts.append(visible_text[vi])
                if vi + 1 in match_ends:
                    parts.append("\x1b[0m\x1b[2m")

        parts.append("\x1b[0m")
        rendered_lines.append("".join(parts))

    return "\n".join(rendered_lines)


def render_terminal_frame(text, query=""):
    lines = text.split("\n")
    body = "\r\n".join(lines)
    prompt = f"\x1b[7m flash: {query} \x1b[0m\x1b[K"
    return "\x1b[?25l\x1b[H" + body + f"\x1b[{len(lines)};1H" + prompt + "\x1b[0J" + "\x1b[?25h"


def render_input_state(lines, query, alphabet):
    matches = search_visible_lines(lines, query)
    labeled_matches = assign_labels(lines, query, matches, alphabet)
    return render_overlay(lines, query, labeled_matches, matches), labeled_matches


def run_input_controller(lines, alphabet, terminal, draw_initial=True):
    query = ""
    selected_match = None

    terminal.enter_raw_mode()
    try:
        rendered, labeled_matches = render_input_state(lines, query, alphabet)
        if draw_initial:
            terminal.write(rendered, query)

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
            terminal.write(rendered, query)
    finally:
        terminal.restore()

    return selected_match


def build_capture_visible_viewport_command(pane, viewport=None, styled=True):
    command = ["tmux", "capture-pane", "-p"]
    if styled:
        command.append("-e")
    if viewport is not None and viewport["scroll_position"] > 0:
        start = -viewport["scroll_position"]
        end = start + viewport["height"] - 1
        command.extend(["-S", str(start), "-E", str(end)])
    command.extend(["-t", pane])
    return command


def build_copy_mode_viewport_command(pane):
    return [
        "tmux",
        "display-message",
        "-p",
        "-t",
        pane,
        "#{pane_height} #{scroll_position}",
    ]


def get_copy_mode_viewport(pane, run_command=subprocess.run):
    result = run_command(
        build_copy_mode_viewport_command(pane),
        check=True,
        capture_output=True,
        text=True,
    )
    height, scroll_position = result.stdout.split()
    return {"height": int(height), "scroll_position": int(scroll_position or 0)}


def build_pane_geometry_command(pane):
    return [
        "tmux",
        "display-message",
        "-p",
        "-t",
        pane,
        "#{pane_left} #{pane_top} #{pane_width} #{pane_height}",
    ]


def get_pane_geometry(pane, run_command=subprocess.run):
    result = run_command(
        build_pane_geometry_command(pane),
        check=True,
        capture_output=True,
        text=True,
    )
    left, top, width, height = result.stdout.split()
    return {"left": left, "top": top, "width": width, "height": height}


def capture_visible_viewport(pane, run_command=subprocess.run):
    viewport = get_copy_mode_viewport(pane, run_command)
    result = run_command(
        build_capture_visible_viewport_command(pane, viewport),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def build_copy_cursor_position_command(pane):
    return [
        "tmux",
        "display-message",
        "-p",
        "-t",
        pane,
        "#{copy_cursor_y} #{copy_cursor_x}",
    ]


def get_copy_cursor_position(pane, run_command=subprocess.run):
    result = run_command(
        build_copy_cursor_position_command(pane),
        check=True,
        capture_output=True,
        text=True,
    )
    row, column = result.stdout.split()
    return {"row": int(row), "column": int(column)}


def build_move_copy_mode_cursor_axis_command(pane, delta, backward_command, forward_command):
    if delta == 0:
        return ["tmux"]
    return [
        "tmux",
        "send-keys",
        "-t",
        pane,
        "-X",
        "-N",
        str(abs(delta)),
        forward_command if delta > 0 else backward_command,
    ]


def build_move_copy_mode_cursor_row_command(pane, match, current_position):
    return build_move_copy_mode_cursor_axis_command(
        pane, match["row"] - current_position["row"], "cursor-up", "cursor-down"
    )


def build_move_copy_mode_cursor_column_command(pane, match, current_position):
    return build_move_copy_mode_cursor_axis_command(
        pane,
        match["column"] - current_position["column"],
        "cursor-left",
        "cursor-right",
    )


def run_tmux_command_if_needed(command, run_command=subprocess.run):
    if len(command) > 1:
        run_command(command, check=True)


def move_copy_mode_cursor(pane, match, run_command=subprocess.run):
    current_position = get_copy_cursor_position(pane, run_command)
    run_tmux_command_if_needed(
        build_move_copy_mode_cursor_row_command(pane, match, current_position),
        run_command,
    )
    current_position = get_copy_cursor_position(pane, run_command)
    run_tmux_command_if_needed(
        build_move_copy_mode_cursor_column_command(pane, match, current_position),
        run_command,
    )


def build_popup_command(pane, script_path, labels, capture_file, geometry, initial_frame=""):
    popup_script = " ".join(
        [
            "printf",
            "%s",
            shlex.quote(initial_frame),
            ";",
            "python3",
            shlex.quote(script_path),
            "--popup",
            "--pane",
            shlex.quote(pane),
            "--labels",
            shlex.quote(labels),
            "--capture-file",
            shlex.quote(capture_file),
            "--initial-frame-rendered",
            ";",
            "rm",
            "-f",
            shlex.quote(capture_file),
        ]
    )
    return [
        "tmux",
        "display-popup",
        "-t",
        pane,
        "-B",
        "-E",
        "-x",
        geometry["left"],
        "-y",
        geometry["top"],
        "-w",
        geometry["width"],
        "-h",
        geometry["height"],
        popup_script,
    ]


def launch_popup(pane, script_path, labels, captured_text, run_command=subprocess.run):
    capture_file = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", prefix="flash-tmux-", delete=False
        ) as temporary_file:
            capture_file = temporary_file.name
            temporary_file.write(captured_text)

        geometry = get_pane_geometry(pane, run_command)
        initial_text, _ = render_input_state(
            normalize_visible_lines(captured_text), "", labels
        )
        initial_frame = render_terminal_frame(initial_text)
        run_command(
            build_popup_command(
                pane, script_path, labels, capture_file, geometry, initial_frame
            ),
            check=True,
        )
    except Exception:
        if capture_file is not None:
            try:
                os.unlink(capture_file)
            except FileNotFoundError:
                pass
        raise


def run_popup(
    capture_file_path,
    pane,
    labels,
    terminal,
    run_command=subprocess.run,
    draw_initial=True,
):
    with open(capture_file_path, encoding="utf-8") as capture_file:
        lines = normalize_visible_lines(capture_file.read())
    selected_match = run_input_controller(lines, labels, terminal, draw_initial)
    if selected_match is not None:
        move_copy_mode_cursor(pane, selected_match, run_command)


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

    def write(self, text, query=""):
        self.output_stream.write(render_terminal_frame(text, query))
        self.output_stream.flush()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--popup", action="store_true")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode")
    parser.add_argument("--capture-file")
    parser.add_argument("--initial-frame-rendered", action="store_true")
    return parser.parse_args(argv)


def main(argv=None, run_command=subprocess.run):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.popup:
        run_popup(
            args.capture_file,
            args.pane,
            args.labels,
            Terminal(sys.stdin, sys.stdout),
            run_command,
            not args.initial_frame_rendered,
        )
        return 0

    if args.pane_in_mode != "1":
        print("flash.tmux: not in copy-mode; no-op", file=sys.stderr)
        return 0

    captured_text = capture_visible_viewport(args.pane, run_command)
    launch_popup(
        args.pane,
        os.path.abspath(__file__),
        args.labels,
        captured_text,
        run_command,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
