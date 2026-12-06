---
name: codex-queue-bridge
description: >-
  Send tasks or messages to a specific local Codex session by Thread ID using
  `codex queue` and asynchronously await the completion result via native OS
  file events (macOS `kqueue` or Linux `inotify`) on the session rollout JSONL
  without polling, `sleep`, or writing SQLite directly. Use when the user gives
  a Codex Thread ID / session UUID or asks Antigravity to delegate work to,
  communicate with, or coordinate a running Codex CLI session on macOS or Linux.
---

# Codex Queue Bridge (macOS `kqueue` / Linux `inotify`)

Drive a specific local Codex session by Thread ID while preserving its existing
conversation context. The helper script [codex_bridge.py](./scripts/codex_bridge.py)
attaches a native file watcher (`kqueue` `EVFILT_VNODE` on macOS/BSD, `inotify`
on Linux) to the target rollout JSONL at EOF before invoking `codex queue`,
then blocks until the queued turn emits `task_complete` (or `turn_aborted`),
ignoring any prior in-flight turn.

## Prerequisites

- macOS (`select.kqueue`) or Linux kernel with `inotify` (`libc.so.6`); uses
  Python 3.8+ standard library with no extra packages required.
- `codex` CLI installed with the `codex queue` subcommand (`codex-cli >= 0.171.0`).
- Target Codex session's **Thread ID** (UUID) and readable rollout file under
  `$CODEX_HOME/sessions/` (defaults to `~/.codex/sessions/`).
- User approval to run commands outside the workspace sandbox if the agent's
  sandbox blocks `~/.codex` or `~/.local/bin/codex`.

## Workflow

1. **Obtain the target Thread ID** (e.g., ask the user to have the target Codex
   session print its Thread ID, or locate it from `$CODEX_HOME/sessions/`).
2. **Launch [codex_bridge.py](./scripts/codex_bridge.py) as an Antigravity
   background async task**:
   - Call `run_command` with `WaitMsBeforeAsync: 500` and
     `NotificationTimeoutSeconds` set higher than `--timeout` (e.g., `--timeout 600`
     and `NotificationTimeoutSeconds: 660`).
   - **End your turn (call no more tools) after launching the background task.**
     Antigravity automatically wakes up and delivers the JSON result when the
     script exits. Never poll or use `sleep`.
3. **Inspect the returned JSON** (`status`, `turn_id`, `duration_ms`, `message`)
   and continue orchestration or report back to the user.

## Usage Examples

### Short one-line instruction

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --thread <THREAD_UUID> \
  --timeout 600 \
  --message "Inspect src/foo.py and report potential race conditions without editing files."
```

### Multi-line or long prompt (`--message-file`)

Write the prompt to a temporary/scratch file first (or pipe via stdin with
`--message-file -`) to avoid shell-quoting issues:

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --thread <THREAD_UUID> \
  --timeout 600 \
  --message-file /path/to/prompt.txt
```

### Waking an idle or closed session (`--resume`)

Only add `--resume` if the target session is closed/idle and does not pick up
queued messages automatically:

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --thread <THREAD_UUID> \
  --resume \
  --cd /path/to/workdir \
  --message "Continue with step 2."
```

### Watch-only mode (no new message queued)

Omit `--message` and `--message-file` to wait for the currently running turn on
`<THREAD_UUID>` to finish:

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --thread <THREAD_UUID> \
  --timeout 600
```

## Output & Exit Codes

Unless `--raw-message` is passed, the script prints a single JSON object to
stdout:

| Exit Code | `status` | Meaning |
| :--- | :--- | :--- |
| `0` | `task_complete` | Queued turn completed; `message` contains Codex's final reply (`last_agent_message` or fallback assistant text). |
| `2` | `turn_aborted` | Target turn emitted `turn_aborted`; inspect `payload`. |
| `124` | `timeout` | Exceeded `--timeout`; inspect `seen_task_started`, `matched_user_message`, and `events_seen` to see if the session never picked up the queue item (may need `--resume`). |
| `1` / other | `rollout_not_found`, `message_file_error`, or `queue_failed` | Rollout JSONL missing, unreadable prompt file, or `codex queue` returned non-zero (`stdout`/`stderr` included). |

## Safety & Collaboration Rules

- **Never write `~/.codex/queue_1.sqlite` directly**; always enqueue via
  `codex queue`.
- **Avoid `--resume` by default** when targeting an already-open interactive
  Codex session, to prevent interfering with its writer lock.
- **Separate file ownership**: If both Antigravity and Codex edit files in the
  same repository, assign read-only/review tasks to one side or partition files
  explicitly before dispatching.
