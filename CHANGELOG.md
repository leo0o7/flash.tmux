# Changelog

## 1.0.0

First tagged release. The default copy-mode binding remains `s`.

### Navigation

- Search every visible pane in the current window and jump across splits.
- Search a zoomed pane without leaving zoom. Keep copy-mode scroll positions
  when moving within a viewport.
- Use two-key labels on dense screens. Only the active group shows labels
  after the first key.
- Keep the bottom row visible by placing the prompt in free space.

### Reliability

- Align wide and combining characters across pane boundaries, labels and
  cursor movements.
- Keep source copy-mode intact if the destination disappears.
- Keep captured text out of process arguments and clean up temporary files
  after cancellation, forced closure and ordinary exit.
- Reduce work on dense searches and reuse matches when choosing a label group.

### Installation and testing

- Manual installations should use `run-shell /path/to/flash.tmux/flash.tmux`.
  Reload the entrypoint after upgrading to pick up the window and socket bindings.
- Run `make test` for unit tests and isolated real-tmux checks.
