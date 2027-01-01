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
#   unzooms. Treat the zoomed pane as a single-pane window.
import argparse
from bisect import bisect_right
from functools import cached_property
import json
import os
import re
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import termios
import tty
import unicodedata


VERSION = "1.0.0"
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


class CellMap:
    """Map Python string indices, terminal cells and tmux cursor steps."""

    def __init__(self, text):
        if text.isascii():
            self.indices = self.cells = range(len(text) + 1)
            return
        self.indices = []
        self.cells = []
        cell = 0
        joined = regional = False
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
            self.indices.append(index)
            self.cells.append(cell)
            wide = flag or unicodedata.east_asian_width(char) in ("W", "F")
            cell += 2 if wide or text.startswith("\ufe0f", index + 1) else 1
        self.indices.append(len(text))
        self.cells.append(cell)

    @property
    def width(self):
        return self.cells[-1]

    def index_at(self, cell):
        return self.indices[max(0, bisect_right(self.cells, cell) - 1)]

    def cell_at(self, index):
        return self.cells[max(0, bisect_right(self.indices, index) - 1)]

    def steps(self, index, cursor_x):
        target = bisect_right(self.indices, index) - 1
        current = bisect_right(self.cells, cursor_x) - 1
        # Captures can omit trailing spaces under the cursor.
        return target - current - max(0, cursor_x - self.width)


class AnsiLine:
    @cached_property
    def grid(self):
        return CellMap(self.visible_text)

    def __init__(self, raw):
        # A captured tab uses pane-local stops. Replaying it at the popup's
        # global column can wrap even a correctly padded row.
        self.tabs = []
        if "\t" in raw:
            cell = 0
            parts = raw.split("\t")
            for i, part in enumerate(parts[:-1]):
                width = CellMap(CSI.sub("", part)).width
                cell += width
                stop = cell + 8 - cell % 8
                self.tabs.append((cell, stop))
                parts[i] += " " * (stop - cell)
                cell = stop
            raw = "".join(parts)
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


def capture_rows(text):
    # Unicode line and paragraph separators are pane content, not tmux rows.
    return text.removesuffix("\n").split("\n") if text else []


def normalize_visible_lines(captured_text):
    return [AnsiLine(line) for line in capture_rows(captured_text)]


def search_visible_lines(lines, query):
    if query == "":
        return []

    matches = []
    case_sensitive = any(character.isupper() for character in query)
    needle = query if case_sensitive else query.lower()
    for row, line in enumerate(lines):
        haystack = _visible_text(line)
        if not case_sensitive:
            lowered = haystack.lower()
            if len(lowered) != len(haystack):
                # Lowercasing e.g. İ adds a combining mark. Match on the
                # original line so offsets still refer to the captured text.
                pattern = re.compile("(?=" + re.escape(query) + ")", re.IGNORECASE)
                matches.extend({"row": row, "column": m.start()} for m in pattern.finditer(haystack))
                continue
            haystack = lowered
        column = haystack.find(needle)
        while column != -1:
            matches.append({"row": row, "column": column})
            column = haystack.find(needle, column + 1)
    return matches


def pane_dividers(panes):
    """Mark one-cell gaps shared by adjacent pane edges."""
    dividers = {}
    corners = {}
    edges = set()
    for pane in panes:
        left, top = pane["left"] - 1, pane["top"] - 1
        right = left + pane["width"] + 1
        bottom = top + pane["height"] + 1
        for x, horizontal in ((left, "R"), (right, "L")):
            for y, vertical in ((top, "D"), (bottom, "U")):
                corners.setdefault((x, y), set()).update((horizontal, vertical))
            for y in range(top + 1, bottom):
                if (x, y) in edges:
                    dividers[x, y] = "│"
                edges.add((x, y))
        for y in (top, bottom):
            for x in range(left + 1, right):
                if (x, y) in edges:
                    dividers[x, y] = "─"
                edges.add((x, y))
    # Adjacent junctions can have no straight segment between them.
    junctions = {"DLR": "┬", "LRU": "┴", "DLU": "┤", "DRU": "├", "DLRU": "┼"}
    for point, directions in corners.items():
        glyph = junctions.get("".join(sorted(directions)))
        if glyph and (point in edges or len(directions) == 4):
            dividers[point] = glyph
    return dividers


def compose_canvas(panes, window_width, window_height):
    rows = []
    panes = sorted(panes, key=lambda pane: pane["left"])
    dividers = pane_dividers(panes)
    for y in range(window_height):
        def gap(start, end):
            return "".join(dividers.get((x, y), " ") for x in range(start, end))

        pieces = []
        column = 0
        for pane in panes:
            if not (pane["top"] <= y < pane["top"] + pane["height"]):
                continue
            if pane["left"] > column:
                pieces.append(gap(column, pane["left"]))
                column = pane["left"]
            local_row = y - pane["top"]
            raw = pane["lines"][local_row] if local_row < len(pane["lines"]) else ""
            line = raw if isinstance(raw, AnsiLine) else AnsiLine(raw)
            segment_length = line.grid.index_at(pane["width"])
            if segment_length > 0:
                segment = (
                    line.render()[: line.visible_to_raw(segment_length - 1) + 1]
                    + "\x1b[0m"
                )
                pieces.append(segment)
                column += line.grid.cell_at(segment_length)
            else:
                pieces.append(" " * pane["width"])
                column += pane["width"]
        if column < window_width:
            pieces.append(gap(column, window_width))
        rows.append(AnsiLine("".join(pieces)))
    return rows


def render_canvas_text(panes, window_width, window_height):
    return "\n".join(row.render() for row in compose_canvas(panes, window_width, window_height))


def search_composite(panes, query):
    matches = []
    for pane in panes:
        grids = {}
        for match in search_visible_lines(pane["lines"], query):
            row = match["row"]
            line = pane["lines"][row]
            x = match["column"]
            if not _visible_text(line).isascii():
                if row not in grids:
                    grids[row] = line.grid if isinstance(line, AnsiLine) else CellMap(line)
                x = grids[row].cell_at(x)
            matches.append(
                {
                    "pane_id": pane["pane_id"],
                    "row": match["row"],
                    "column": match["column"],
                    "global_row": pane["top"] + match["row"],
                    "global_column": pane["left"] + x,
                }
            )
    matches.sort(key=lambda item: (item["global_row"], item["global_column"]))
    return matches


def _pane_by_id(panes, pane_id):
    for pane in panes:
        if pane["pane_id"] == pane_id:
            return pane
    return None


def two_key_pairs(alphabet):
    for primary in alphabet:
        for secondary in alphabet:
            if secondary != primary:
                yield (primary, secondary)


def continuation_keys(panes, query, matches):
    # Reserve continuation keys once for the whole viewport, including
    # matches beyond the label capacity.
    by_id = {pane["pane_id"]: pane for pane in panes}
    reserved = set()
    for match in matches:
        line = by_id[match["pane_id"]]["lines"][match["row"]]
        text = _visible_text(line)
        end = match["column"] + len(query)
        if end < len(text):
            reserved.add(text[end])
    return reserved


def assign_composite_labels(panes, query, matches, alphabet):
    labeled_matches = []
    reserved = continuation_keys(panes, query, matches)
    sensitive = any(char.isupper() for char in query)
    if not sensitive:
        reserved = {key.lower() for key in reserved}
    usable = [
        key for key in dict.fromkeys(alphabet)
        if key.isprintable() and CellMap(key).width == 1
        and (key if sensitive else key.lower()) not in reserved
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

    starts = {}
    labels = {}
    for match in all_matches:
        row = match.get("global_row", match["row"])
        starts.setdefault(row, set()).add(match.get("global_column", match["column"]))
    for match in labeled_matches:
        row = match.get("global_row", match["row"])
        x = match.get("global_column", match["column"])
        label = match["primary"]
        if active_prefix is not None:
            if active_prefix != label:
                continue
            label = match["secondary"] or label
        labels.setdefault(row, {})[x] = label

    rendered_lines = []
    for row, source in enumerate(lines):
        line = source if isinstance(source, AnsiLine) else AnsiLine(source)
        raw = line.render()
        if not query:
            rendered_lines.append(raw)
            continue
        if row not in starts and row not in labels:
            rendered_lines.append(style.backdrop + raw + "\x1b[0m")
            continue

        grid = line.grid
        match_starts = {grid.index_at(x) for x in starts.get(row, ())}
        match_ends = {index + len(query) for index in match_starts}
        row_labels = labels.get(row, {})
        parts = [style.backdrop]
        raw_index = 0
        for step, index in enumerate(grid.indices[:-1]):
            end = grid.indices[step + 1]
            start_raw = line.visible_to_raw(index)
            end_raw = line.visible_to_raw(end - 1) + 1
            if start_raw > raw_index:
                parts.append(raw[raw_index:start_raw])
            if index in match_starts:
                parts.append(style.match)
            cell = grid.cells[step]
            label = row_labels.get(cell)
            if label is not None:
                # A narrow label replacing a wide glyph must occupy both cells.
                parts.append(style.label + label.ljust(grid.cells[step + 1] - cell)
                             + "\x1b[0m" + style.backdrop + style.match)
            else:
                parts.append(raw[start_raw:end_raw])
            if end in match_ends or (end > index + 1 and any(
                i in match_ends for i in range(index + 1, end)
            )):
                parts.append("\x1b[0m" + style.backdrop)
            raw_index = end_raw
        parts.append(raw[raw_index:])
        parts.append("\x1b[0m")
        rendered_lines.append("".join(parts))

    return "\n".join(rendered_lines)


CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def render_terminal_frame(text, query="", style=DEFAULT_STYLE, extended=None, width=80):
    lines = text.split("\n")
    # A width disagreement on one row must never scroll the entire popup.
    body = "".join(f"\x1b[{row};1H\x1b[2K{line}" for row, line in enumerate(lines, 1))
    frame = "\x1b[?25l\x1b[?7l" + body + "\x1b[?7h"
    suffix = "" if extended is None else f" [{extended}] Enter=confirm"
    prompt = f" flash: {query}{suffix} "
    needed = CellMap(prompt).width
    # Never erase a target to make space. Use the lowest available gap,
    # including blank cells beyond the end of a short captured line.
    if needed <= width:
        gap = " " * needed
        for row in range(len(lines) - 1, -1, -1):
            visible = CSI.sub("", lines[row])
            grid = CellMap(visible)
            start = (visible + " " * (width - grid.width)).find(gap)
            if start != -1:
                x = grid.cell_at(start) if start < len(visible) else grid.width
                return (frame + f"\x1b[{row + 1};{x + 1}H" + style.prompt
                        + prompt + "\x1b[0m\x1b[?25h")
    return frame


def single_pane_model(lines):
    return [
        {
            "pane_id": None,
            "in_mode": True,
            "left": 0,
            "top": 0,
            "width": max((CellMap(_visible_text(line)).width for line in lines), default=0),
            "height": len(lines),
            "lines": lines,
        }
    ]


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
        matches = []
        labeled_matches = []
        rendered = render_overlay(lines, query, labeled_matches, matches, style)
        if draw_initial:
            terminal.write(rendered, query)

        while selected_match is None:
            previous_query = query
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

            if query != previous_query:
                matches = search_composite(panes, query)
                labeled_matches = assign_composite_labels(panes, query, matches, alphabet)
            rendered = render_overlay(lines, query, labeled_matches, matches, style, active_prefix)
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
    lines = capture_rows(text)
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
    if isinstance(text, AnsiLine):
        if text.tabs:
            # Copy mode crosses each captured tab in one cursor step.
            target = text.grid.cell_at(column)
            def padding_before(x):
                return sum(end - start - 1 for start, end in text.tabs if end <= x)
            return (text.grid.steps(column, cursor_x)
                    - padding_before(target) + padding_before(cursor_x))
        text = text.visible_text
    if text.isascii():
        return column - cursor_x
    return CellMap(text).steps(column, cursor_x)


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
            pane, match, current_position, line
        ),
        run_command,
    )


def popup_command(pane, script_path, labels, geometry, files, style):
    # Only paths and configuration belong in argv. Pane text can contain secrets.
    args = ["python3", script_path]
    if SOCKET is not None:
        args.extend(["--socket", SOCKET])
    args.extend(["--popup", "--pane", pane, "--labels=" + labels, *files])
    for name in ("label_bg", "label_fg", "match_fg", "match_bg",
                 "prompt_bg", "prompt_fg", "backdrop_style"):
        args.extend(["--" + name.replace("_", "-"), getattr(style, name)])
    return build_tmux_command(
        "display-popup", "-t", pane, "-B", "-E",
        "-x", geometry["left"], "-y", geometry["top"],
        "-w", geometry["width"], "-h", geometry["height"],
        shlex.join(args),
    )


def build_popup_command(pane, script_path, labels, capture_file, geometry, style=DEFAULT_STYLE):
    return popup_command(pane, script_path, labels, geometry, ["--capture-file", capture_file], style)


def snapshot_file():
    # display-popup waits for its child, so the parent owns the entire file lifetime.
    return tempfile.NamedTemporaryFile("w", encoding="utf-8", prefix="flash-tmux-")


def launch_popup(
    pane, script_path, labels, captured_text, style=DEFAULT_STYLE, run_command=subprocess.run
):
    geometry = get_pane_geometry(pane, run_command)
    with snapshot_file() as capture:
        capture.write(captured_text)
        capture.flush()
        run_command(
            build_popup_command(pane, script_path, labels, capture.name, geometry, style),
            check=True,
        )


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
                # The composite has already expanded tabs into spaces.
                "tabs": {
                    str(row): AnsiLine(raw).tabs
                    for row, raw in enumerate(pane["lines"])
                    if isinstance(raw, str) and "\t" in raw
                },
            }
            for pane in panes
        ],
    }


def slice_visible(line, start, end):
    line = line if isinstance(line, AnsiLine) else AnsiLine(line)
    first = line.grid.index_at(start)
    last = line.grid.index_at(end)
    return line.visible_text[first:last]


def build_multipane_popup_command(
    source_pane, script_path, labels, composite_file, metadata_file,
    window_width, window_height, style=DEFAULT_STYLE,
):
    geometry = {
        "left": "0", "top": "0", "width": str(window_width), "height": str(window_height),
    }
    files = ["--composite-file", composite_file, "--metadata-file", metadata_file]
    return popup_command(source_pane, script_path, labels, geometry, files, style)


def launch_multipane_popup(
    source_pane, script_path, labels, panes, window_width, window_height,
    style=DEFAULT_STYLE, run_command=subprocess.run,
):
    with snapshot_file() as canvas, snapshot_file() as metadata:
        canvas.write(render_canvas_text(panes, window_width, window_height))
        json.dump(compose_metadata(panes, source_pane, window_width, window_height), metadata)
        canvas.flush()
        metadata.flush()
        run_command(
            build_multipane_popup_command(
                source_pane, script_path, labels, canvas.name, metadata.name,
                window_width, window_height, style,
            ),
            check=True,
        )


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
        for row, tabs in record.get("tabs", {}).items():
            pane_lines[int(row)].tabs = tabs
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
    # Refresh the destination within the source window. A pane may have
    # closed, moved, or changed modes while the user was reading the overlay.
    result = run_command(
        build_tmux_command("list-panes", "-t", source_pane, "-F", "#{pane_id} #{pane_mode}"),
        check=True, capture_output=True, text=True,
    )
    modes = {}
    for record in result.stdout.splitlines():
        ident, _, mode = record.partition(" ")
        modes[ident] = mode
    if modes.get(pane_id) not in ("", "copy-mode"):
        return
    if not modes[pane_id]:
        run_command(build_tmux_command("copy-mode", "-t", pane_id), check=True)
    # Keep the original cursor and scrollback until the jump succeeds.
    move_copy_mode_cursor(pane_id, local_match, line, run_command)
    run_command(build_tmux_command("select-pane", "-t", pane_id), check=True)
    run_command(build_tmux_command("send-keys", "-t", source_pane, "-X", "cancel"), check=True)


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
        tty.setraw(self.input_stream.fileno(), termios.TCSANOW)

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
        width = os.get_terminal_size(self.output_stream.fileno()).columns
        self.output_stream.write(render_terminal_frame(text, query, self.style, extended, width))
        self.output_stream.flush()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="flash.tmux copy-mode motion")
    parser.add_argument("--version", action="version", version=f"flash.tmux {VERSION}")
    parser.add_argument("--popup", action="store_true")
    parser.add_argument("--pane", required=True)
    parser.add_argument("--window")
    parser.add_argument("--socket")
    parser.add_argument("--labels", required=True)
    parser.add_argument("--pane-in-mode")
    parser.add_argument("--capture-file")
    parser.add_argument("--composite-file")
    parser.add_argument("--metadata-file")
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
                style=style,
            )
        else:
            run_popup(
                args.capture_file,
                args.pane,
                args.labels,
                Terminal(sys.stdin, sys.stdout, style),
                run_command,
                style=style,
            )
        return 0

    if args.pane_in_mode != "1":
        print("flash.tmux: not in copy-mode; no-op", file=sys.stderr)
        return 0

    # Hidden panes can report stale or missing coordinates while zoomed.
    zoomed = get_zoom_flag(args.window, run_command)
    records = [] if zoomed else get_pane_records(args.window, run_command)
    if zoomed or len(records) == 1:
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
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        # display-popup -C closes the child with SIGHUP. Reporting this as
        # an error makes run-shell replace the user's copy mode with view mode.
        if "display-popup" in error.cmd and error.returncode == 128 + signal.SIGHUP:
            raise SystemExit(0) from None
        print(f"flash.tmux: tmux command failed (exit {error.returncode})", file=sys.stderr)
        raise SystemExit(1) from None
