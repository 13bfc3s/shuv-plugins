---
description: Turn Shuv notifications for finished turns and approval prompts on or off
argument-hint: on [--min-seconds N] | off | status
---

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/notify-hook.py" $ARGUMENTS` (use `status` if no argument was given) and report its output in one sentence.

When on, the plugin sends a Shuv when a turn took at least the minimum time (60 seconds unless set) and when Claude is waiting for a permission decision (at most one a minute). Each one uses a Shuv credit. If the user already has their own Shuv hooks in `~/.claude/settings.json`, mention that they'll now get two notifications and can remove one.
