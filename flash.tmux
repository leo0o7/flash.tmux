#!/usr/bin/env sh

CURRENT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

tmux set-option -gqo @flash-key s
tmux set-option -gqo @flash-labels asdfghjklASDFHJKLqwertyuiopzxcvbnmQWERTYUIOPZXCVBNM

flash_key="$(tmux show-options -gqv @flash-key)"

tmux bind-key -T copy-mode-vi "$flash_key" run-shell -b "python3 '$CURRENT_DIR/scripts/flash.py' --pane '#{pane_id}' --labels '#{@flash-labels}' --pane-in-mode '#{pane_in_mode}'"
tmux bind-key -T copy-mode "$flash_key" run-shell -b "python3 '$CURRENT_DIR/scripts/flash.py' --pane '#{pane_id}' --labels '#{@flash-labels}' --pane-in-mode '#{pane_in_mode}'"
