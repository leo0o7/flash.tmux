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

# tmux expands these formats at keypress time. Quote values for run-shell
# and keep empty options attached to their argument names.
tmux set-option -gq @flash-dir "$CURRENT_DIR"
flash_command='python3 #{q:@flash-dir}/scripts/flash.py --pane=#{q:pane_id} --window=#{q:window_id} --socket=#{q:socket_path} --labels=#{q:@flash-labels} --pane-in-mode=#{q:pane_in_mode} --label-bg=#{q:@flash-label-bg} --label-fg=#{q:@flash-label-fg} --match-fg=#{q:@flash-match-fg} --match-bg=#{q:@flash-match-bg} --prompt-bg=#{q:@flash-prompt-bg} --prompt-fg=#{q:@flash-prompt-fg} --backdrop-style=#{q:@flash-backdrop-style}'

tmux bind-key -T copy-mode-vi "$flash_key" run-shell -b "$flash_command"
tmux bind-key -T copy-mode "$flash_key" run-shell -b "$flash_command"
