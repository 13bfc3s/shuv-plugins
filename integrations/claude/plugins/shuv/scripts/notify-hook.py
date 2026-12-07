#!/usr/bin/env python3
"""Optional Claude Code hooks for the Shuv plugin. Off until the user turns them on.

  notify-hook.py on [--min-seconds N]   turn on: Shuv when a turn took at least N seconds (default 60)
                                         and when Claude is waiting for a permission decision
  notify-hook.py off                     turn off
  notify-hook.py status                  show the setting
  notify-hook.py stop | permission       called by hooks/hooks.json (reads the hook event on stdin)

Settings live in ~/.config/shuv/claude-hooks.json. Hooks never block Claude: every failure is swallowed
and the hook always exits 0. Shuvs go through the plugin client, so they're end-to-end encrypted.
"""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "skills/shuv/scripts/shuv.py"
SETTINGS = Path(os.environ.get("SHUV_CLAUDE_HOOKS_FILE") or "~/.config/shuv/claude-hooks.json").expanduser()
THROTTLE = Path("~/.cache/shuv/claude-permission-last").expanduser()


def settings():
    try:
        value = json.loads(SETTINGS.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save(value):
    SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(SETTINGS)


def last_prompt_time(transcript):
    """When the user last typed a prompt (not a tool result), from the transcript."""
    latest = None
    try:
        with open(transcript, encoding="utf-8") as stream:
            for line in stream:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "user" or entry.get("isMeta"):
                    continue
                content = (entry.get("message") or {}).get("content")
                if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
                    continue
                latest = entry.get("timestamp") or latest
    except (OSError, TypeError):
        return None
    try:
        return datetime.fromisoformat(latest.replace("Z", "+00:00")).timestamp() if latest else None
    except ValueError:
        return None


def tidy(text, limit):
    """Plain text for the phone: no markdown emphasis, tidy spacing, paragraph breaks kept.
    `limit` is in UTF-8 bytes, so the Shuv stays under the end-to-end encryption size limit."""
    text = str(text).replace("**", "").replace("`", "")
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text)]
    text = "\n\n".join(p for p in paragraphs if p)
    if len(text.encode()) <= limit:
        return text
    return text.encode()[: limit - 3].decode(errors="ignore").rstrip() + "…"


def send(title, body):
    args = [sys.executable, str(CLIENT), "send", "--title", tidy(title, 120), "--body", tidy(body, 1500) or "(no details)"]
    subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=35)


def hook(mode):
    config = settings()
    if not config.get("enabled") or os.environ.get("SHUV_NOTIFY") == "off":
        return
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    project = os.path.basename(payload.get("cwd") or os.getcwd()) or "Claude Code"
    if mode == "stop":
        if payload.get("stop_hook_active"):
            return
        started = last_prompt_time(payload.get("transcript_path", ""))
        minimum = int(config.get("min_seconds", 60))
        if started is not None and time.time() - started < minimum:
            return
        minutes = f" after {round((time.time() - started) / 60)} min" if started else ""
        summary = payload.get("last_assistant_message") or ""
        send(f"Claude finished · {project}", f"Done{minutes}. {summary}")
    elif mode == "permission":
        # At most one buzz a minute when several prompts queue up.
        try:
            if time.time() - THROTTLE.stat().st_mtime < 60:
                return
        except OSError:
            pass
        THROTTLE.parent.mkdir(parents=True, exist_ok=True)
        THROTTLE.touch()
        send(f"Claude needs approval · {project}", payload.get("message") or "Claude is waiting for a permission decision.")


def main(argv):
    command = argv[0] if argv else "status"
    if command in ("stop", "permission"):
        try:
            hook(command)
        except Exception:
            pass
        return 0
    config = settings()
    if command == "on":
        minimum = 60
        if "--min-seconds" in argv:
            minimum = max(0, min(3600, int(argv[argv.index("--min-seconds") + 1])))
        save({**config, "enabled": True, "min_seconds": minimum})
        print(f"Shuv hooks are on: a Shuv when a turn takes at least {minimum} s, and when Claude needs approval.")
    elif command == "off":
        save({**config, "enabled": False})
        print("Shuv hooks are off.")
    elif command == "status":
        state = "on" if config.get("enabled") else "off"
        print(f"Shuv hooks are {state}" + (f" (turns of at least {config.get('min_seconds', 60)} s)." if config.get("enabled") else "."))
    else:
        print(__doc__.strip())
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
