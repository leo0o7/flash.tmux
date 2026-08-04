#!/usr/bin/env sh

CURRENT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

tmux set-option -gqo @flash-key s
tmux set-option -gqo @flash-labels asdfghjklASDFHJKLqwertyuiopzxcvbnmQWERTYUIOPZXCVBNM
tmux set-option -gqo @flash-label-bg "#eb6b64"
tmux set-option -gqo @flash-label-fg "#1d1f21"
tmux set-option -gqo @flash-match-fg "#ffd166"
tmux set-option -gqo @flash-match-bg ""
tmux set-option -gqo @flash-prompt-bg "#eb6b64"
tmux set-option -gqo @flash-prompt-fg "#1d1f21"
tmux set-option -gqo @flash-backdrop-style dim

flash_key="$(tmux show-options -gqv @flash-key)"

tmux bind-key -T copy-mode-vi "$flash_key" run-shell -b "python3 '$CURRENT_DIR/scripts/flash.py' --pane '#{pane_id}' --window '#{window_id}' --socket '#{socket_path}' --labels '#{@flash-labels}' --pane-in-mode '#{pane_in_mode}' --label-bg '#{@flash-label-bg}' --label-fg '#{@flash-label-fg}' --match-fg '#{@flash-match-fg}' --match-bg '#{@flash-match-bg}' --prompt-bg '#{@flash-prompt-bg}' --prompt-fg '#{@flash-prompt-fg}' --backdrop-style '#{@flash-backdrop-style}'"
tmux bind-key -T copy-mode "$flash_key" run-shell -b "python3 '$CURRENT_DIR/scripts/flash.py' --pane '#{pane_id}' --window '#{window_id}' --socket '#{socket_path}' --labels '#{@flash-labels}' --pane-in-mode '#{pane_in_mode}' --label-bg '#{@flash-label-bg}' --label-fg '#{@flash-label-fg}' --match-fg '#{@flash-match-fg}' --match-bg '#{@flash-match-bg}' --prompt-bg '#{@flash-prompt-bg}' --prompt-fg '#{@flash-prompt-fg}' --backdrop-style '#{@flash-backdrop-style}'"
