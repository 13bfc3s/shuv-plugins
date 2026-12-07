---
description: Send a Shuv to your phone now
argument-hint: <message>
---

Send this to the user's phone with the Shuv skill: `$ARGUMENTS`

Use a short title (up to 60 characters) summarizing it and the full text as the body. Run
`python3 "${CLAUDE_PLUGIN_ROOT}/skills/shuv/scripts/shuv.py" send --title "<title>" --body "<body>"`, quoting both safely for the shell.
Report in one line whether it was accepted and whether it was end-to-end encrypted. If the message is empty, ask what to send.
