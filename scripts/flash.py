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


def render_terminal_frame(text):
    return "\x1b[H\x1b[2J" + text.replace("\n", "\r\n")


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


def build_capture_visible_viewport_command(pane):
    return ["tmux", "capture-pane", "-p", "-t", pane]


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
    result = run_command(
        build_capture_visible_viewport_command(pane),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def build_move_copy_mode_cursor_command(pane, match):
    command = [
        "tmux",
        "send-keys",
        "-t",
        pane,
        "-X",
        "top-line",
        ";",
        "send-keys",
        "-t",
        pane,
        "-X",
        "start-of-line",
    ]
    if match["row"] > 0:
        command.extend(
            [";", "send-keys", "-t", pane, "-X", "-N", str(match["row"]), "cursor-down"]
        )
    if match["column"] > 0:
        command.extend(
            [
                ";",
                "send-keys",
                "-t",
                pane,
                "-X",
                "-N",
                str(match["column"]),
                "cursor-right",
            ]
        )
    return command


def move_copy_mode_cursor(pane, match, run_command=subprocess.run):
    run_command(build_move_copy_mode_cursor_command(pane, match), check=True)


def build_popup_command(pane, script_path, labels, capture_file, geometry):
    popup_script = " ".join(
        [
            "python3",
            shlex.quote(script_path),
            "--popup",
            "--pane",
            shlex.quote(pane),
            "--labels",
            shlex.quote(labels),
            "--capture-file",
            shlex.quote(capture_file),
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
        run_command(
            build_popup_command(pane, script_path, labels, capture_file, geometry),
            check=True,
        )
    except Exception:
        if capture_file is not None:
            try:
                os.unlink(capture_file)
            except FileNotFoundError:
                pass
        raise


def run_popup(capture_file_path, pane, labels, terminal, run_command=subprocess.run):
    with open(capture_file_path, encoding="utf-8") as capture_file:
        lines = normalize_visible_lines(capture_file.read())
    selected_match = run_input_controller(lines, labels, terminal)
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

    def write(self, text):
        self.output_stream.write(render_terminal_frame(text))
        self.output_stream.flush()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--popup", action="store_true")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode")
    parser.add_argument("--capture-file")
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
