## Parent PRD

`issues/prd.md`

## What to build

Create the first runnable source-file plugin skeleton for `flash.tmux`. This slice should establish the tmux entrypoint, configurable `copy-mode-vi` invocation key, Python 3 runtime entrypoint, minimal option plumbing, and graceful no-op/failure behavior outside the expected copy-mode context. Keep behavior motion-only and avoid adding extra V1 configuration beyond the PRD's key and label-character options.

## Acceptance criteria

- [x] A source-file tmux plugin entrypoint exists and can be loaded by tmux without requiring `uv`.
- [x] The plugin binds the configured key in `copy-mode-vi`, defaulting to `s`.
- [x] The binding invokes a Python 3 script with the target pane and configured label characters.
- [x] The Python script has a safe CLI skeleton that can run without mutating pane contents or copying text.
- [x] Invoking outside the expected copy-mode context fails gracefully or no-ops.
- [x] Automated tests, if added in this slice, do not require a running tmux server.

## Blocked by

None - can start immediately

## User stories addressed

- User story 2
- User story 5
- User story 6
- User story 8
- User story 9
- User story 10
- User story 11
- User story 32
- User story 33
- User story 41
- User story 46
- User story 49
- User story 53
- User story 54
