#!/usr/bin/env python3
# Multipane geometry invariants (probed against tmux 3.7b):
# - pane_left/pane_top are 0-based content origins; the 1-cell tmux border
#   gap between panes is not part of any pane rectangle.
# - window_width/window_height describe the window client area; the status
#   line is excluded regardless of status-position.
# - copy_cursor_x/copy_cursor_y are viewport-relative and empty when the pane
#   is not in copy mode.
# - plain capture-pane output differs from an explicit -S/-E viewport range
#   for a pane scrolled in copy mode; per-pane viewport math must be kept.
# - a zoomed pane reports full-window geometry, and select-pane silently
#   unzooms; zoom is therefore rejected up front via window_zoomed_flag.
import argparse
import json
import os
import select
import shlex
import subprocess
import sys
import tempfile
import termios
import tty
import unicodedata


DEFAULT_LABEL_BG = "#eb6b64"
DEFAULT_LABEL_FG = "#1d1f21"
DEFAULT_MATCH_FG = "#ffd166"
DEFAULT_MATCH_BG = ""
DEFAULT_PROMPT_BG = "#eb6b64"
DEFAULT_PROMPT_FG = "#1d1f21"
DEFAULT_BACKDROP_STYLE = "dim"


class StyleConfig:
    def __init__(
        self,
        label_bg=DEFAULT_LABEL_BG,
        label_fg=DEFAULT_LABEL_FG,
        match_fg=DEFAULT_MATCH_FG,
        match_bg=DEFAULT_MATCH_BG,
        prompt_bg=DEFAULT_PROMPT_BG,
        prompt_fg=DEFAULT_PROMPT_FG,
        backdrop_style=DEFAULT_BACKDROP_STYLE,
    ):
        self.label = _ansi_style(fg=label_fg, bg=label_bg)
        self.match = _ansi_style(fg=match_fg, bg=match_bg)
        self.prompt = _ansi_style(fg=prompt_fg, bg=prompt_bg)
        self.backdrop = "\x1b[2m" if backdrop_style == "dim" else ""
        self.label_bg = label_bg
        self.label_fg = label_fg
        self.match_fg = match_fg
        self.match_bg = match_bg
        self.prompt_bg = prompt_bg
        self.prompt_fg = prompt_fg
        self.backdrop_style = backdrop_style


def _ansi_style(fg="", bg=""):
    return _ansi_color(fg, foreground=True) + _ansi_color(bg, foreground=False)


def _ansi_color(value, foreground):
    if value == "":
        return ""
    red, green, blue = _parse_hex_color(value)
    prefix = "38" if foreground else "48"
    return f"\x1b[{prefix};2;{red};{green};{blue}m"


def _parse_hex_color(value):
    color = value.strip()
    if color.startswith("#"):
        color = color[1:]
    if len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color):
        raise ValueError(f"invalid color {value!r}; expected #RRGGBB")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


DEFAULT_STYLE = StyleConfig()

SOCKET = None


def build_tmux_command(*command):
    if SOCKET is None:
        return ["tmux", *command]
    return ["tmux", "-S", SOCKET, *command]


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


def compose_canvas(panes, window_width, window_height):
    rows = []
    for y in range(window_height):
        pieces = []
        column = 0
        for pane in panes:
            if not (pane["top"] <= y < pane["top"] + pane["height"]):
                continue
            if pane["left"] > column:
                pieces.append(" " * (pane["left"] - column))
                column = pane["left"]
            local_row = y - pane["top"]
            raw = pane["lines"][local_row] if local_row < len(pane["lines"]) else ""
            line = AnsiLine(raw)
            segment_length = min(pane["width"], len(line.visible_text))
            if segment_length > 0:
                segment = (
                    line.render()[: line.visible_to_raw(segment_length - 1) + 1]
                    + "\x1b[0m"
                )
                pieces.append(segment)
                column += segment_length
            else:
                pieces.append(" " * pane["width"])
                column += pane["width"]
        if column < window_width:
            pieces.append(" " * (window_width - column))
        rows.append(AnsiLine("".join(pieces)))
    return rows


def render_canvas_text(panes, window_width, window_height):
    return "\n".join(row.render() for row in compose_canvas(panes, window_width, window_height))


def search_composite(panes, query):
    matches = []
    for pane in panes:
        for match in search_visible_lines(pane["lines"], query):
            matches.append(
                {
                    "pane_id": pane["pane_id"],
                    "row": match["row"],
                    "column": match["column"],
                    "global_row": pane["top"] + match["row"],
                    "global_column": pane["left"] + match["column"],
                }
            )
    matches.sort(key=lambda item: (item["global_row"], item["global_column"]))
    return matches


def _pane_by_id(panes, pane_id):
    for pane in panes:
        if pane["pane_id"] == pane_id:
            return pane
    return None


def label_extends_any_composite_match(panes, query, matches, label):
    for match in matches:
        pane = _pane_by_id(panes, match["pane_id"])
        if pane is None:
            continue
        if label_extends_match(pane["lines"], query, match, label):
            return True
    return False


def two_key_pairs(alphabet):
    for primary in alphabet:
        for secondary in alphabet:
            if secondary != primary:
                yield (primary, secondary)


def assign_composite_labels(panes, query, matches, alphabet):
    labeled_matches = []
    usable = [
        label
        for label in alphabet
        if not label_extends_any_composite_match(panes, query, matches, label)
    ]
    for index, match in enumerate(matches[: len(usable)]):
        labeled_matches.append(
            {**match, "primary": usable[index], "secondary": None}
        )
    for match, (primary, secondary) in zip(
        matches[len(usable) :], two_key_pairs(usable)
    ):
        labeled_matches.append(
            {**match, "primary": primary, "secondary": secondary}
        )
    return labeled_matches


def render_overlay(
    lines, query, labeled_matches, all_matches=None, style=DEFAULT_STYLE, active_prefix=None
):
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
            if m.get("global_row", m["row"]) == row:
                global_column = m.get("global_column", m["column"])
                match_starts.add(global_column)
                match_ends.add(global_column + len(query))

        labeled_positions = {}
        for m in labeled_matches:
            if m.get("global_row", m["row"]) == row:
                if (
                    active_prefix is not None
                    and m["primary"] == active_prefix
                    and m["secondary"] is not None
                ):
                    label = m["secondary"]
                else:
                    label = m["primary"]
                labeled_positions[m.get("global_column", m["column"])] = label

        if not query:
            rendered_lines.append(raw)
            continue

        parts = [style.backdrop]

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
                        parts.append(style.match)
                    if vi in labeled_positions:
                        label = labeled_positions[vi]
                        parts.append(style.label + label + "\x1b[0m" + style.backdrop + style.match)
                    else:
                        parts.append(c)
                    if vi + 1 in match_ends:
                        parts.append("\x1b[0m" + style.backdrop)
                    ri += 1
                    vi += 1
        else:
            for vi in range(len(visible_text)):
                if vi in match_starts:
                    parts.append(style.match)
                if vi in labeled_positions:
                    parts.append(
                        style.label
                        + labeled_positions[vi]
                        + "\x1b[0m"
                        + style.backdrop
                        + style.match
                    )
                else:
                    parts.append(visible_text[vi])
                if vi + 1 in match_ends:
                    parts.append("\x1b[0m" + style.backdrop)

        parts.append("\x1b[0m")
        rendered_lines.append("".join(parts))

    return "\n".join(rendered_lines)


def render_terminal_frame(text, query="", style=DEFAULT_STYLE, extended=None):
    lines = text.split("\n")
    body = "\r\n".join(lines)
    if extended is None:
        prompt_text = f" flash: {query} "
    else:
        prompt_text = f" flash: {query} [{extended}] Enter=confirm "
    prompt = f"{style.prompt}{prompt_text}\x1b[0m\x1b[K"
    return "\x1b[?25l\x1b[H" + body + f"\x1b[{len(lines)};1H" + prompt + "\x1b[0J" + "\x1b[?25h"


def single_pane_model(lines):
    return [
        {
            "pane_id": None,
            "in_mode": True,
            "left": 0,
            "top": 0,
            "width": max((len(_visible_text(line)) for line in lines), default=0),
            "height": len(lines),
            "lines": lines,
        }
    ]


def render_input_state(
    lines, query, alphabet, style=DEFAULT_STYLE, panes=None, active_prefix=None
):
    if panes is None:
        panes = single_pane_model(lines)
    matches = search_composite(panes, query)
    labeled_matches = assign_composite_labels(panes, query, matches, alphabet)
    return (
        render_overlay(lines, query, labeled_matches, matches, style, active_prefix),
        labeled_matches,
    )


def _primary_label_match(labeled_matches, key):
    for match in labeled_matches:
        if match["primary"] == key:
            return match
    return None


def _two_key_match(labeled_matches, prefix, key):
    for match in labeled_matches:
        if match["primary"] == prefix and match["secondary"] == key:
            return match
    return None


def _is_two_key_prefix(labeled_matches, key):
    return any(
        match["primary"] == key and match["secondary"] is not None
        for match in labeled_matches
    )


def run_input_controller(
    lines,
    alphabet,
    terminal,
    draw_initial=True,
    style=DEFAULT_STYLE,
    panes=None,
):
    if panes is None:
        panes = single_pane_model(lines)
    query = ""
    selected_match = None
    active_prefix = None
    pending_match = None

    terminal.enter_raw_mode()
    try:
        rendered, labeled_matches = render_input_state(
            lines, query, alphabet, style, panes
        )
        if draw_initial:
            terminal.write(rendered, query)

        while selected_match is None:
            key = terminal.read_key()

            if key in ("", "\x1b", "\x03"):
                break
            if key.startswith("\x1b"):
                continue

            if active_prefix is not None:
                if key in ("\r", "\n") or key == active_prefix:
                    if pending_match is not None:
                        selected_match = pending_match
                    continue
                if key in ("\x7f", "\b"):
                    active_prefix = None
                    pending_match = None
                    continue
                candidate = _two_key_match(labeled_matches, active_prefix, key)
                if candidate is not None:
                    selected_match = candidate
                    continue
                if len(key) == 1 and key.isprintable():
                    active_prefix = None
                    pending_match = None
                    query += key
                else:
                    continue
            else:
                if key in ("\r", "\n"):
                    continue
                if key in ("\x7f", "\b"):
                    query = query[:-1]
                else:
                    match = _primary_label_match(labeled_matches, key)
                    if match is not None:
                        if match["secondary"] is None and not _is_two_key_prefix(
                            labeled_matches, key
                        ):
                            selected_match = match
                        else:
                            active_prefix = key
                            pending_match = match if match["secondary"] is None else None
                    elif len(key) == 1 and key.isprintable():
                        query += key
                    else:
                        continue

            rendered, labeled_matches = render_input_state(
                lines, query, alphabet, style, panes, active_prefix
            )
            terminal.write(rendered, query, active_prefix)
    finally:
        terminal.restore()

    return selected_match


def build_capture_visible_viewport_command(pane, viewport=None, styled=True):
    command = build_tmux_command("capture-pane", "-p")
    if styled:
        command.append("-e")
    if viewport is not None and viewport["scroll_position"] > 0:
        start = -viewport["scroll_position"]
        end = start + viewport["height"] - 1
        command.extend(["-S", str(start), "-E", str(end)])
    command.extend(["-t", pane])
    return command


def build_copy_mode_viewport_command(pane):
    return build_tmux_command(
        "display-message",
        "-p",
        "-t",
        pane,
        "#{pane_height} #{scroll_position}",
    )


def get_copy_mode_viewport(pane, run_command=subprocess.run):
    result = run_command(
        build_copy_mode_viewport_command(pane),
        check=True,
        capture_output=True,
        text=True,
    )
    parts = result.stdout.split()
    height = parts[0]
    scroll_position = parts[1] if len(parts) > 1 else "0"
    return {"height": int(height), "scroll_position": int(scroll_position or 0)}


def build_pane_geometry_command(pane):
    return build_tmux_command(
        "display-message",
        "-p",
        "-t",
        pane,
        "#{pane_left} #{pane_top} #{pane_width} #{pane_height}",
    )


PANE_LIST_FORMAT = (
    "#{pane_id} #{pane_in_mode} #{pane_left} #{pane_top} "
    "#{pane_width} #{pane_height} #{window_width} #{window_height}"
)


def build_pane_list_command(window):
    return build_tmux_command("list-panes", "-t", window, "-F", PANE_LIST_FORMAT)


def parse_pane_list_output(output):
    records = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) != 8:
            raise ValueError(f"malformed pane record: {line!r}")
        try:
            numbers = [int(part) for part in parts[2:]]
        except ValueError as error:
            raise ValueError(f"malformed pane record: {line!r}") from error
        records.append(
            {
                "pane_id": parts[0],
                "in_mode": parts[1] == "1",
                "left": numbers[0],
                "top": numbers[1],
                "width": numbers[2],
                "height": numbers[3],
                "window_width": numbers[4],
                "window_height": numbers[5],
            }
        )
    if not records:
        raise ValueError("no panes listed")
    window_width = records[0]["window_width"]
    window_height = records[0]["window_height"]
    for record in records[1:]:
        if (record["window_width"], record["window_height"]) != (
            window_width,
            window_height,
        ):
            raise ValueError("inconsistent window dimensions")
    return records


def get_pane_records(window, run_command=subprocess.run):
    result = run_command(
        build_pane_list_command(window),
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_pane_list_output(result.stdout)


def capture_pane_content(record, run_command=subprocess.run):
    if record["in_mode"]:
        text = capture_visible_viewport(record["pane_id"], run_command)
    else:
        result = run_command(
            build_tmux_command("capture-pane", "-p", "-e", "-t", record["pane_id"]),
            check=True,
            capture_output=True,
            text=True,
        )
        text = result.stdout
    lines = text.splitlines()
    if len(lines) < record["height"]:
        lines.extend([""] * (record["height"] - len(lines)))
    return lines


def capture_panes(records, run_command=subprocess.run):
    return [
        {**record, "lines": capture_pane_content(record, run_command)}
        for record in records
    ]


def build_pane_capture_model(window, run_command=subprocess.run):
    return capture_panes(get_pane_records(window, run_command), run_command)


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
    return build_tmux_command(
        "display-message",
        "-p",
        "-t",
        pane,
        "#{copy_cursor_y} #{copy_cursor_x}",
    )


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
        return []
    return build_tmux_command(
        "send-keys",
        "-t",
        pane,
        "-X",
        "-N",
        str(abs(delta)),
        forward_command if delta > 0 else backward_command,
    )


def build_move_copy_mode_cursor_row_command(pane, match, current_position):
    return build_move_copy_mode_cursor_axis_command(
        pane, match["row"] - current_position["row"], "cursor-up", "cursor-down"
    )


def cursor_steps(text, column, cursor_x):
    # Search indexes code points, copy_cursor_x counts cells, and tmux moves
    # one displayed character per key. Compare positions in that last unit.
    if text.isascii():
        return column - cursor_x

    cell = 0
    steps = 0
    joined = False
    regional = False
    for index, char in enumerate(text):
        if char == "\u200d":
            joined = True
            continue
        if unicodedata.category(char) in ("Mn", "Me") or "\U0001f3fb" <= char <= "\U0001f3ff":
            continue
        flag = "\U0001f1e6" <= char <= "\U0001f1ff"
        if joined or (flag and regional):
            joined = regional = False
            continue
        regional = flag
        if index >= column and cell >= cursor_x:
            break
        if index < column:
            steps += 1
        if cell < cursor_x:
            steps -= 1
        wide = flag or unicodedata.east_asian_width(char) in ("W", "F")
        if text.startswith("\ufe0f", index + 1):
            wide = True
        cell += 2 if wide else 1
    else:
        # Captures may omit trailing spaces under the cursor.
        steps += max(0, column - len(text)) - max(0, cursor_x - cell)
    return steps


def build_move_copy_mode_cursor_column_command(pane, match, current_position, text=""):
    return build_move_copy_mode_cursor_axis_command(
        pane,
        cursor_steps(text, match["column"], current_position["column"]),
        "cursor-left",
        "cursor-right",
    )


def run_tmux_command_if_needed(command, run_command=subprocess.run):
    if len(command) > 1:
        run_command(command, check=True)


def move_copy_mode_cursor(pane, match, line, run_command=subprocess.run):
    current_position = get_copy_cursor_position(pane, run_command)
    run_tmux_command_if_needed(
        build_move_copy_mode_cursor_row_command(pane, match, current_position),
        run_command,
    )
    current_position = get_copy_cursor_position(pane, run_command)
    run_tmux_command_if_needed(
        build_move_copy_mode_cursor_column_command(
            pane, match, current_position, _visible_text(line)
        ),
        run_command,
    )


def build_popup_command(
    pane, script_path, labels, capture_file, geometry, initial_frame="", style=DEFAULT_STYLE
):
    popup_script = " ".join(
        [
            "printf",
            "%s",
            shlex.quote(initial_frame),
            ";",
            "python3",
            shlex.quote(script_path),
        ]
        + (["--socket", shlex.quote(SOCKET)] if SOCKET is not None else [])
        + [
            "--popup",
            "--pane",
            shlex.quote(pane),
            "--labels",
            shlex.quote(labels),
            "--capture-file",
            shlex.quote(capture_file),
            "--label-bg",
            shlex.quote(style.label_bg),
            "--label-fg",
            shlex.quote(style.label_fg),
            "--match-fg",
            shlex.quote(style.match_fg),
            "--match-bg",
            shlex.quote(style.match_bg),
            "--prompt-bg",
            shlex.quote(style.prompt_bg),
            "--prompt-fg",
            shlex.quote(style.prompt_fg),
            "--backdrop-style",
            shlex.quote(style.backdrop_style),
            "--initial-frame-rendered",
            ";",
            "rm",
            "-f",
            shlex.quote(capture_file),
        ]
    )
    return build_tmux_command(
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
    )


def launch_popup(
    pane, script_path, labels, captured_text, style=DEFAULT_STYLE, run_command=subprocess.run
):
    capture_file = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", prefix="flash-tmux-", delete=False
        ) as temporary_file:
            capture_file = temporary_file.name
            temporary_file.write(captured_text)

        geometry = get_pane_geometry(pane, run_command)
        initial_text, _ = render_input_state(
            normalize_visible_lines(captured_text), "", labels, style
        )
        initial_frame = render_terminal_frame(initial_text, style=style)
        run_command(
            build_popup_command(
                pane, script_path, labels, capture_file, geometry, initial_frame, style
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
    style=DEFAULT_STYLE,
):
    with open(capture_file_path, encoding="utf-8") as capture_file:
        lines = normalize_visible_lines(capture_file.read())
    selected_match = run_input_controller(lines, labels, terminal, draw_initial, style)
    if selected_match is not None:
        line = lines[selected_match["row"]]
        move_copy_mode_cursor(pane, selected_match, line, run_command)


def compose_metadata(panes, source_pane, window_width, window_height):
    return {
        "source_pane": source_pane,
        "window_width": window_width,
        "window_height": window_height,
        "panes": [
            {
                "pane_id": pane["pane_id"],
                "in_mode": pane["in_mode"],
                "left": pane["left"],
                "top": pane["top"],
                "width": pane["width"],
                "height": pane["height"],
            }
            for pane in panes
        ],
    }


def slice_visible(line, start, end):
    if isinstance(line, AnsiLine):
        return line.render()[line.visible_to_raw(start) : line.visible_to_raw(end)]
    return line[start:end]


def build_multipane_popup_command(
    source_pane,
    script_path,
    labels,
    composite_file,
    metadata_file,
    window_width,
    window_height,
    initial_frame="",
    style=DEFAULT_STYLE,
):
    popup_script = " ".join(
        [
            "printf",
            "%s",
            shlex.quote(initial_frame),
            ";",
            "python3",
            shlex.quote(script_path),
        ]
        + (["--socket", shlex.quote(SOCKET)] if SOCKET is not None else [])
        + [
            "--popup",
            "--pane",
            shlex.quote(source_pane),
            "--labels",
            shlex.quote(labels),
            "--composite-file",
            shlex.quote(composite_file),
            "--metadata-file",
            shlex.quote(metadata_file),
            "--label-bg",
            shlex.quote(style.label_bg),
            "--label-fg",
            shlex.quote(style.label_fg),
            "--match-fg",
            shlex.quote(style.match_fg),
            "--match-bg",
            shlex.quote(style.match_bg),
            "--prompt-bg",
            shlex.quote(style.prompt_bg),
            "--prompt-fg",
            shlex.quote(style.prompt_fg),
            "--backdrop-style",
            shlex.quote(style.backdrop_style),
            "--initial-frame-rendered",
            ";",
            "rm",
            "-f",
            shlex.quote(composite_file),
            shlex.quote(metadata_file),
        ]
    )
    return build_tmux_command(
        "display-popup",
        "-t",
        source_pane,
        "-B",
        "-E",
        "-x",
        "0",
        "-y",
        "0",
        "-w",
        str(window_width),
        "-h",
        str(window_height),
        popup_script,
    )


def launch_multipane_popup(
    source_pane,
    script_path,
    labels,
    panes,
    window_width,
    window_height,
    style=DEFAULT_STYLE,
    run_command=subprocess.run,
):
    composite_file = None
    metadata_file = None
    try:
        canvas = compose_canvas(panes, window_width, window_height)
        with tempfile.NamedTemporaryFile(
            "w", prefix="flash-tmux-", delete=False
        ) as temporary_file:
            composite_file = temporary_file.name
            temporary_file.write(render_canvas_text(panes, window_width, window_height))
        with tempfile.NamedTemporaryFile(
            "w", prefix="flash-tmux-", delete=False
        ) as temporary_file:
            metadata_file = temporary_file.name
            temporary_file.write(
                json.dumps(compose_metadata(panes, source_pane, window_width, window_height))
            )

        initial_text, _ = render_input_state(canvas, "", labels, style, panes)
        initial_frame = render_terminal_frame(initial_text, style=style)
        run_command(
            build_multipane_popup_command(
                source_pane,
                script_path,
                labels,
                composite_file,
                metadata_file,
                window_width,
                window_height,
                initial_frame,
                style,
            ),
            check=True,
        )
    except Exception:
        for path in (composite_file, metadata_file):
            if path is not None:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
        raise


def run_multipane_popup(
    composite_file_path,
    metadata_file_path,
    source_pane,
    labels,
    terminal,
    run_command=subprocess.run,
    draw_initial=True,
    style=DEFAULT_STYLE,
):
    with open(composite_file_path, encoding="utf-8") as composite_file:
        lines = normalize_visible_lines(composite_file.read())
    with open(metadata_file_path, encoding="utf-8") as metadata_file:
        metadata = json.load(metadata_file)
    panes = []
    for record in metadata["panes"]:
        pane_lines = [
            AnsiLine(
                slice_visible(
                    lines[row], record["left"], record["left"] + record["width"]
                )
            )
            for row in range(record["top"], record["top"] + record["height"])
        ]
        panes.append({**record, "lines": pane_lines})
    selected_match = run_input_controller(
        lines, labels, terminal, draw_initial=draw_initial, style=style, panes=panes
    )
    if selected_match is not None:
        land_selection(selected_match, panes, source_pane, run_command)


def land_selection(selected_match, panes, source_pane, run_command=subprocess.run):
    pane_id = selected_match["pane_id"]
    target = _pane_by_id(panes, pane_id)
    if target is None:
        raise RuntimeError(
            f"flash.tmux: target pane {pane_id!r} disappeared while flashing"
        )
    local_match = {"row": selected_match["row"], "column": selected_match["column"]}
    line = target["lines"][local_match["row"]]
    if pane_id is None or pane_id == source_pane:
        move_copy_mode_cursor(source_pane, local_match, line, run_command)
        return
    run_command(build_tmux_command("send-keys", "-t", source_pane, "-X", "cancel"), check=True)
    run_command(build_tmux_command("select-pane", "-t", pane_id), check=True)
    if not target["in_mode"]:
        run_command(build_tmux_command("copy-mode", "-t", pane_id), check=True)
    move_copy_mode_cursor(pane_id, local_match, line, run_command)


def build_zoom_flag_command(window):
    return build_tmux_command(
        "display-message", "-p", "-t", window, "#{window_zoomed_flag}"
    )


def get_zoom_flag(window, run_command=subprocess.run):
    result = run_command(
        build_zoom_flag_command(window),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() == "1"


class Terminal:
    def __init__(self, input_stream, output_stream, style=DEFAULT_STYLE):
        self.input_stream = input_stream
        self.output_stream = output_stream
        self.style = style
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

    def write(self, text, query="", extended=None):
        self.output_stream.write(render_terminal_frame(text, query, self.style, extended))
        self.output_stream.flush()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--popup", action="store_true")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--window")
    parser.add_argument("--socket")
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode")
    parser.add_argument("--capture-file")
    parser.add_argument("--composite-file")
    parser.add_argument("--metadata-file")
    parser.add_argument("--initial-frame-rendered", action="store_true")
    parser.add_argument("--label-bg", default=DEFAULT_LABEL_BG)
    parser.add_argument("--label-fg", default=DEFAULT_LABEL_FG)
    parser.add_argument("--match-fg", default=DEFAULT_MATCH_FG)
    parser.add_argument("--match-bg", default=DEFAULT_MATCH_BG)
    parser.add_argument("--prompt-bg", default=DEFAULT_PROMPT_BG)
    parser.add_argument("--prompt-fg", default=DEFAULT_PROMPT_FG)
    parser.add_argument(
        "--backdrop-style", choices=("dim", "none"), default=DEFAULT_BACKDROP_STYLE
    )
    args = parser.parse_args(argv)
    if bool(args.composite_file) != bool(args.metadata_file):
        parser.error("--composite-file and --metadata-file must be used together")
    return args


def main(argv=None, run_command=subprocess.run):
    global SOCKET
    args = parse_args(sys.argv[1:] if argv is None else argv)
    SOCKET = args.socket
    try:
        style = StyleConfig(
            label_bg=args.label_bg,
            label_fg=args.label_fg,
            match_fg=args.match_fg,
            match_bg=args.match_bg,
            prompt_bg=args.prompt_bg,
            prompt_fg=args.prompt_fg,
            backdrop_style=args.backdrop_style,
        )
    except ValueError as error:
        print(f"flash.tmux: {error}", file=sys.stderr)
        return 2

    if args.popup:
        if args.composite_file is not None:
            run_multipane_popup(
                args.composite_file,
                args.metadata_file,
                args.pane,
                args.labels,
                Terminal(sys.stdin, sys.stdout, style),
                run_command,
                not args.initial_frame_rendered,
                style,
            )
        else:
            run_popup(
                args.capture_file,
                args.pane,
                args.labels,
                Terminal(sys.stdin, sys.stdout, style),
                run_command,
                not args.initial_frame_rendered,
                style,
            )
        return 0

    if args.pane_in_mode != "1":
        print("flash.tmux: not in copy-mode; no-op", file=sys.stderr)
        return 0

    records = get_pane_records(args.window, run_command)
    if get_zoom_flag(args.window, run_command):
        print(
            "flash.tmux: zoomed windows are unsupported; unzoom before flashing",
            file=sys.stderr,
        )
        return 0
    if len(records) == 1:
        captured_text = capture_visible_viewport(args.pane, run_command)
        launch_popup(
            args.pane,
            os.path.abspath(__file__),
            args.labels,
            captured_text,
            style,
            run_command,
        )
        return 0

    panes = capture_panes(records, run_command)
    launch_multipane_popup(
        args.pane,
        os.path.abspath(__file__),
        args.labels,
        panes,
        records[0]["window_width"],
        records[0]["window_height"],
        style,
        run_command,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
