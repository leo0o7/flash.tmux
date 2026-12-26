<p align="center">
  <img src="assets/logo.svg" alt="flash.tmux" width="220">
</p>

<p align="center">
  see that <code>3000</code> in the other pane?<br>
  in copy-mode, press <kbd>s</kbd>, type <code>3000</code>, then hit <kbd>a</kbd>.
</p>

<p align="center">
  <img src="assets/jump.svg" width="720" alt="the copy cursor jumps from a git prompt in the left pane to port 3000 in the right pane">
</p>

`a` is the little red label. press whichever one lands on the text you want.

works across all visible panes in the current tmux window. if you're zoomed in,
you stay zoomed in. once you land, you're still in copy-mode.

### install

with [tpack](https://github.com/tmuxpack/tpack) or [TPM](https://github.com/tmux-plugins/tpm), add this to your `tmux.conf`:

```tmux
set -g @plugin 'leo0o7/flash.tmux'
```

reload your config, then run `tpack install` or press <kbd>prefix</kbd> <kbd>I</kbd> with TPM.

<details>
<summary>no plugin manager?</summary>

clone the repo and add this to your `tmux.conf`:

```tmux
run-shell /path/to/flash.tmux/flash.tmux
```

</details>

you'll need tmux with borderless popups, a UTF-8 terminal and python 3.10+.
nothing to pip install.

### a few tricks

- <kbd>prefix</kbd> <kbd>[</kbd> gets you into copy-mode. both vi and emacs bindings work.
- type `foo` to find `foo` and `Foo`. type `Foo` to find just `Foo`.
- keep typing to narrow it down. if `se` matches `sea`, flash saves `a` for the search.
- <kbd>Backspace</kbd> edits the query. <kbd>Esc</kbd> or <kbd>Ctrl</kbd> + <kbd>C</kbd> cancels.

**seeing the same label everywhere?** press it once. the second keys appear over the remaining
choices. repeat the first key or hit <kbd>Enter</kbd> for the first match in that
group. <kbd>Backspace</kbd> takes you back a step.

### config

the defaults work out of the box. if `s` is taken, put this before the plugin line:

```tmux
set -g @flash-key f
```

<details>
<summary>labels and colors</summary>

earlier keys get picked first. stick to single-cell characters.

```tmux
set -g @flash-labels 'asdfghjklASDFHJKLqwertyuiopzxcvbnmQWERTYUIOPZXCVBNM'
set -g @flash-label-bg "#eb6b64"
set -g @flash-label-fg "#1d1f21"
set -g @flash-match-fg "#ffd166"
set -g @flash-match-bg ""
set -g @flash-prompt-bg "#eb6b64"
set -g @flash-prompt-fg "#1d1f21"
set -g @flash-backdrop-style dim # or none
```

</details>

<details>
<summary>under the hood</summary>

flash takes a snapshot of what's on screen, including scrolled panes.
matches stay on one row in one pane. if output moves underneath you, cancel
and search again.

the prompt borrows blank space and hides when the screen is full.
unusual unicode sequences can line up differently across terminals.

snapshots live in private temporary files while the popup is open.
the parent process cleans them up when it closes.

`make test` runs the unit tests and spins up disposable tmux servers for the
integration tests. your sessions stay put.

</details>

---

inspired by [flash.nvim](https://github.com/folke/flash.nvim) and [leap.nvim](https://github.com/ggandor/leap.nvim) · [changelog](CHANGELOG.md)
