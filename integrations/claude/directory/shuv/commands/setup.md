---
description: Check that the shuv command is ready to reach your phone
---

Check whether the `shuv` command is on the PATH (for example with `command -v shuv`). Don't run anything that reads, prints or tests the key.

If it's there, say Shuv is ready and suggest trying `/shuv:notify Hello from Claude`.

If it's missing, explain these steps without asking for the key in chat:
1. Install Shuv on an Android phone, sign in and allow notifications.
2. Create a key at https://shuv.cloud/app?tab=keys with "send Shuvs" and "read replies".
3. Install the `shuv` command and save the key in your own terminal, following https://shuv.cloud/docs#cli.
4. Run `/shuv:setup` again.
