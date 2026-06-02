set-option -gqo @flash-key s
set-option -gqo @flash-labels asdfghjklqwertyuiopzxcvbnm

run-shell "tmux bind-key -T copy-mode-vi '#{@flash-key}' run-shell -b \"python3 '#{d:current_file}/scripts/flash.py' --pane '##{pane_id}' --labels '##{@flash-labels}' --pane-in-mode '##{pane_in_mode}'\""
run-shell "tmux bind-key -T copy-mode '#{@flash-key}' run-shell -b \"python3 '#{d:current_file}/scripts/flash.py' --pane '##{pane_id}' --labels '##{@flash-labels}' --pane-in-mode '##{pane_in_mode}'\""
