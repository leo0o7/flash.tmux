# flash.tmux

Jump to visible text in any pane of the current tmux window. Inspired by
[flash.nvim](https://github.com/folke/flash.nvim) and [leap.nvim](https://github.com/ggandor/leap.nvim).

## Jump to a match

1. Enter copy-mode with your tmux prefix followed by `[`.
2. Press `s` and type a few characters, for example `foo`.
3. Press the label over the match you want.

Flash focuses the destination pane and leaves its copy cursor on the first
character of the match. A zoomed pane stays zoomed. Press `Esc` or `Ctrl-C`
to cancel, or `Backspace` to edit the search.

Lowercase searches ignore case. An uppercase letter makes the search case-sensitive.
If typing a key could extend the search, Flash reserves that key. For example,
when `se` matches `sea`, typing `a` continues the query.

On busy screens multiple matches can share a label. Press it once to reveal
the second keys for that group. Press the second key to jump, or press
`Enter` or repeat the first key to choose the original one-key target.
`Backspace` returns to the full set of labels. Type a longer query if you
run out of labels.

## Setup

Use a UTF-8 terminal, tmux with borderless popup support, and Python 3.10+
on the tmux server's `PATH`. No Python packages are required. The real-tmux
suite has been run locally on macOS with tmux 3.7c and 3.8a.

### Using [TPM](https://github.com/tmux-plugins/tpm) (recommended)

Add this to your `tmux.conf`:

```tmux
set -g @plugin 'leo0o7/flash.tmux'
```

Then reload and install with TPM's prefix + `I` binding.

### Manual Installation

Clone the repository and run the plugin from your tmux config:

```tmux
run-shell /path/to/flash.tmux/flash.tmux
```

Reload tmux config after changing it.

## Configuration

The plugin already sets defaults, so configuration is optional.

Set options before running the plugin, or before the TPM plugin line.

`@flash-key` controls the key used inside copy-mode. The default is `s`:

```tmux
set -g @flash-key f
```

`@flash-labels` controls the label alphabet. Earlier characters are assigned first.
The default is `asdfghjklASDFHJKLqwertyuiopzxcvbnmQWERTYUIOPZXCVBNM`:

```tmux
set -g @flash-labels 'asdfjkl;'
```

Colors can be configured like this:

```tmux
set -g @flash-label-bg "#eb6b64"
set -g @flash-label-fg "#1d1f21"
set -g @flash-match-fg "#ffd166"
set -g @flash-match-bg ""
set -g @flash-prompt-bg "#eb6b64"
set -g @flash-prompt-fg "#1d1f21"
set -g @flash-backdrop-style dim # or none
```

Example with TPM:

```tmux
set -g @flash-key f
set -g @flash-labels 'asdfjkl;'
set -g @flash-label-bg "#eb6b64"

set -g @plugin 'leo0o7/flash.tmux'
```

## How it works

The shell entrypoint binds both the vi and Emacs copy-mode tables. On each
invocation, Flash captures the visible text and ANSI styling in each pane.
It respects the scroll position of panes in copy-mode. The popup uses a
snapshot of the current window and assigns labels from top to bottom and
left to right. Matches stay within one pane and one displayed row.

Flash writes snapshots to private temporary files while the popup is open.
The parent process removes them when the popup closes. Captured text stays
out of popup command arguments.

## Limitations

- Output that scrolls or reflows while Flash is open can make a target stale.
  Cancel and search again if the layout or content changes.
- The prompt uses available blank space. It hides when there is no room,
  so the bottom row remains searchable.
- Terminals and tmux versions can disagree on the width of unusual Unicode
  sequences. Use single-cell printable characters for labels. Flash skips
  duplicate and wide label keys.
- Flash moves the copy cursor. Use your normal tmux bindings to select or copy.

## Development

Run `make test` to check the shell and Python files and run both test suites.
The integration tests launch disposable tmux servers on private sockets with
no user config. They work from inside an existing tmux session.

| Command | Purpose |
| --- | --- |
| `make check` | Check shell syntax and compile Python sources |
| `make unit` | Run the standard-library unit suite |
| `make integration` | Exercise real tmux clients through a pseudo-terminal |
| `python3 scripts/flash.py --version` | Show the plugin version |

The implementation lives in `flash.tmux` and `scripts/flash.py`. Tests live
in `tests/`. See the [changelog](CHANGELOG.md) for release notes.

## References

Neovim plugins:

- [flash.nvim](https://github.com/folke/flash.nvim)
- [leap.nvim](https://github.com/ggandor/leap.nvim)

Similar tmux plugins:

- [flash-copy.tmux](https://github.com/Kristijan/flash-copy.tmux)
- [easyjump.tmux](https://github.com/roy2220/easyjump.tmux)
- [tmux-easy-motion](https://github.com/IngoMeyer441/tmux-easy-motion)
- [tmux-fastcopy](https://github.com/abhinav/tmux-fastcopy)
- [tmux-jump](https://github.com/schasse/tmux-jump)
