#!/usr/bin/env python3
"""Ubuntu Linux inotify + `codex queue` bridge for Antigravity <-> Codex communication."""

import argparse
import ctypes
import glob
import json
import os
import select
import shutil
import subprocess
import sys
import time

IN_MODIFY = 0x00000002
IN_ATTRIB = 0x00000004
IN_CLOSE_WRITE = 0x00000008
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
WATCH_MASK = IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB | IN_MOVE_SELF | IN_DELETE_SELF


def find_rollout_file(codex_home, thread_id):
    """Locate the latest rollout JSONL file matching thread_id under <codex_home>/sessions."""
    pattern = os.path.join(codex_home, "sessions", "**", "*{}*.jsonl".format(thread_id))
    matches = glob.glob(pattern, recursive=True)
    if not matches:
        return None
    return max(matches, key=os.path.getmtime)


def init_inotify(rollout_path):
    """Initialize Linux native inotify and attach a watch to rollout_path."""
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.inotify_init1.argtypes = [ctypes.c_int]
    libc.inotify_init1.restype = ctypes.c_int
    libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
    libc.inotify_add_watch.restype = ctypes.c_int

    fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0:
        err = ctypes.get_errno()
        raise OSError(err, "inotify_init1 failed: {}".format(os.strerror(err)))

    wd = libc.inotify_add_watch(fd, os.fsencode(rollout_path), WATCH_MASK)
    if wd < 0:
        err = ctypes.get_errno()
        os.close(fd)
        raise OSError(err, "inotify_add_watch failed: {}".format(os.strerror(err)))
    return fd


def extract_message_text(payload):
    """Extract concatenated text blocks from a message payload."""
    content = payload.get("content")
    if not isinstance(content, list):
        return ""
    parts = []
    for item in content:
        if isinstance(item, dict):
            text = item.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
    return "\n".join(parts)


def load_message(args):
    """Load message text from --message or --message-file (or None in watch-only mode)."""
    if args.message is not None:
        return args.message
    if args.message_file is not None:
        if args.message_file == "-":
            return sys.stdin.read()
        with open(args.message_file, "r", encoding="utf-8") as fh:
            return fh.read()
    return None


def emit_json(data):
    """Print compact UTF-8 JSON to stdout."""
    print(json.dumps(data, ensure_ascii=False))


def run_bridge(args):
    codex_home = os.path.abspath(os.path.expanduser(args.codex_home))
    try:
        sent_message = load_message(args)
    except OSError as exc:
        emit_json(
            {
                "status": "message_file_error",
                "thread_id": args.thread,
                "message_file": args.message_file,
                "error": str(exc),
            }
        )
        return 1

    rollout_path = find_rollout_file(codex_home, args.thread)
    if not rollout_path:
        emit_json(
            {
                "status": "rollout_not_found",
                "thread_id": args.thread,
                "codex_home": codex_home,
            }
        )
        return 1

    fh = None
    inotify_fd = None
    try:
        fh = open(rollout_path, "rb")
        fh.seek(0, os.SEEK_END)
        inotify_fd = init_inotify(rollout_path)

        queue_stdout = ""
        queue_stderr = ""
        if sent_message is not None:
            codex_bin = shutil.which("codex") or "/home/xi/.local/bin/codex"
            cmd = [codex_bin, "queue", "--thread", args.thread, "--message", sent_message]
            if args.resume:
                cmd.append("--resume")
            if args.cd:
                cmd.extend(["-C", args.cd])
            env = os.environ.copy()
            env["CODEX_HOME"] = codex_home
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
            except OSError as exc:
                emit_json(
                    {
                        "status": "queue_failed",
                        "thread_id": args.thread,
                        "returncode": 1,
                        "stdout": "",
                        "stderr": str(exc),
                        "rollout_path": rollout_path,
                    }
                )
                return 1
            queue_stdout = proc.stdout
            queue_stderr = proc.stderr
            if proc.returncode != 0:
                emit_json(
                    {
                        "status": "queue_failed",
                        "thread_id": args.thread,
                        "returncode": proc.returncode,
                        "stdout": queue_stdout,
                        "stderr": queue_stderr,
                        "rollout_path": rollout_path,
                    }
                )
                return proc.returncode

        sent_needle = (
            sent_message.replace("\r\n", "\n").strip()
            if sent_message is not None
            else None
        )
        pending_bytes = b""
        seen_task_started = False
        current_turn_id = None
        matched_user_message = sent_message is None
        matched_turn_id = None
        last_final_answer = None
        last_assistant_text = None
        events_seen = []

        def turn_matches(event_turn_id):
            if sent_message is None:
                return True
            if not matched_user_message:
                return False
            if matched_turn_id and event_turn_id and matched_turn_id != event_turn_id:
                return False
            return True

        def drain_new_lines():
            nonlocal pending_bytes, seen_task_started, current_turn_id
            nonlocal matched_user_message, matched_turn_id
            nonlocal last_final_answer, last_assistant_text

            chunk = fh.read()
            if not chunk:
                return None

            pending_bytes += chunk
            lines = pending_bytes.split(b"\n")
            pending_bytes = lines.pop()

            for raw_line in lines:
                line = raw_line.strip()
                if not line:
                    continue
                obj = json.loads(line.decode("utf-8"))
                top_type = obj.get("type")
                payload = obj.get("payload")
                if not isinstance(payload, dict):
                    payload = {}
                sub_type = payload.get("type")
                events_seen.append([top_type, sub_type])

                if top_type == "event_msg" and sub_type == "task_started":
                    seen_task_started = True
                    current_turn_id = payload.get("turn_id")
                    last_final_answer = None
                    last_assistant_text = None
                elif top_type == "response_item" and sub_type == "message":
                    role = payload.get("role")
                    text = extract_message_text(payload)
                    if role == "user" and sent_message is not None:
                        normalized_user = text.replace("\r\n", "\n")
                        if not sent_needle or sent_needle in normalized_user:
                            matched_user_message = True
                            matched_turn_id = current_turn_id
                    elif role == "assistant" and text:
                        if payload.get("phase") == "final_answer":
                            last_final_answer = text
                        else:
                            last_assistant_text = text
                elif top_type == "event_msg" and sub_type == "task_complete":
                    event_turn_id = payload.get("turn_id") or current_turn_id
                    if not turn_matches(event_turn_id):
                        continue
                    msg = payload.get("last_agent_message")
                    if not msg:
                        msg = last_final_answer or last_assistant_text or ""
                    return (
                        0,
                        {
                            "status": "task_complete",
                            "thread_id": args.thread,
                            "turn_id": event_turn_id,
                            "duration_ms": payload.get("duration_ms"),
                            "rollout_path": rollout_path,
                            "queue_stdout": queue_stdout,
                            "queue_stderr": queue_stderr,
                            "message": msg,
                        },
                    )
                elif top_type == "event_msg" and sub_type == "turn_aborted":
                    event_turn_id = payload.get("turn_id") or current_turn_id
                    if not turn_matches(event_turn_id):
                        continue
                    return (
                        2,
                        {
                            "status": "turn_aborted",
                            "thread_id": args.thread,
                            "turn_id": event_turn_id,
                            "payload": payload,
                            "rollout_path": rollout_path,
                            "queue_stdout": queue_stdout,
                            "queue_stderr": queue_stderr,
                        },
                    )
            return None

        def handle_result(result):
            code, payload_out = result
            if code == 0 and args.raw_message:
                print(payload_out.get("message", ""))
            else:
                emit_json(payload_out)
            return code

        result = drain_new_lines()
        if result is not None:
            return handle_result(result)

        deadline = time.monotonic() + args.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                emit_json(
                    {
                        "status": "timeout",
                        "thread_id": args.thread,
                        "seen_task_started": seen_task_started,
                        "matched_user_message": matched_user_message,
                        "events_seen": events_seen,
                        "queue_stdout": queue_stdout,
                        "queue_stderr": queue_stderr,
                        "rollout_path": rollout_path,
                    }
                )
                return 124

            ready, _, _ = select.select([inotify_fd], [], [], remaining)
            if not ready:
                emit_json(
                    {
                        "status": "timeout",
                        "thread_id": args.thread,
                        "seen_task_started": seen_task_started,
                        "matched_user_message": matched_user_message,
                        "events_seen": events_seen,
                        "queue_stdout": queue_stdout,
                        "queue_stderr": queue_stderr,
                        "rollout_path": rollout_path,
                    }
                )
                return 124

            while True:
                try:
                    os.read(inotify_fd, 65536)
                except BlockingIOError:
                    break

            result = drain_new_lines()
            if result is not None:
                return handle_result(result)
    finally:
        if inotify_fd is not None:
            try:
                os.close(inotify_fd)
            except OSError:
                pass
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass


def main():
    parser = argparse.ArgumentParser(
        description="Send a message via `codex queue` and wait via Linux inotify on the rollout JSONL."
    )
    parser.add_argument("--thread", required=True, help="Target Codex thread/session UUID.")
    msg_group = parser.add_mutually_exclusive_group()
    msg_group.add_argument("--message", default=None, help="Message text to queue.")
    msg_group.add_argument(
        "--message-file",
        default=None,
        help="Path to file containing the message text (or '-' for stdin).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Pass --resume to `codex queue` after queueing.",
    )
    parser.add_argument(
        "--cd",
        default=None,
        help="Pass -C <DIR> to `codex queue`.",
    )
    parser.add_argument(
        "--codex-home",
        default=os.environ.get("CODEX_HOME", os.path.expanduser("~/.codex")),
        help="Codex home directory (default: $CODEX_HOME or ~/.codex).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=600.0,
        help="Maximum seconds to wait for task_complete (default: 600).",
    )
    parser.add_argument(
        "--raw-message",
        action="store_true",
        help="On task_complete, print only Codex's reply text instead of JSON.",
    )
    args = parser.parse_args()
    sys.exit(run_bridge(args))


if __name__ == "__main__":
    main()
