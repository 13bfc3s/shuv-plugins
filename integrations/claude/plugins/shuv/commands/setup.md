---
description: Check or set up the Shuv key this plugin uses to reach your phone
---

Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/shuv/scripts/shuv.py" doctor` and report the result in one or two sentences.

If it reports `ready`, say Shuv is set up and that messages are end-to-end encrypted by default.

Otherwise, explain the steps without asking for the key in chat:
1. Install Shuv on an Android phone, sign in and allow notifications.
2. Create a key at https://shuv.cloud/app?tab=keys (or in the app under KEYS) with "send Shuvs" and "read replies".
3. In a separate terminal (not in this chat), run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/shuv/scripts/shuv.py" configure` and paste the key at the hidden prompt. Print the real path in place of `${CLAUDE_PLUGIN_ROOT}`.
4. Run `/shuv:setup` again.

Mention that a key already saved for the `shuv` command (`~/.config/shuv/key`) is picked up automatically.
