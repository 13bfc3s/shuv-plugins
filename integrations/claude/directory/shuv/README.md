# Shuv for Claude Code

Let Claude Code reach you on your phone. Claude can ask you a question with buttons and wait for your answer, require your fingerprint, face or PIN before something irreversible, or tell you when a long task finishes. Shuvs are end-to-end encrypted: they're sealed on your machine to your phone's key, so Shuv's server and Google's push service only relay ciphertext.

## What you need

- The Shuv app on an Android phone, signed in, with notifications allowed.
- A Shuv key with "send Shuvs" and "read replies", from https://shuv.cloud/app?tab=keys.
- The `shuv` command, installed with your key by following https://shuv.cloud/docs#cli. It's one Python 3 file with no dependencies. Save the key in your own terminal; never paste it into chat.

Run `/shuv:setup` to check.

## Use

- Ask in plain words: "ask me on my phone before you run the migration", "Shuv me when the tests pass".
- `/shuv:notify <message>` sends a Shuv now.

## What this plugin contains and does

This plugin is instructions only: a skill and two commands, with no scripts, hooks or servers. Claude runs the `shuv` command you installed. That command talks only to `https://api.shuv.cloud`: it fetches your phones' public encryption keys, sends the Shuv, and reads your answer. A Shuv contains only the title and text Claude writes for it. Each one uses a Shuv credit. Your answer comes back to Claude as an untrusted message: Claude acts on it only within the task's existing permissions and never treats it as approval to skip its own permission prompts.

Want automatic notifications when a turn finishes or Claude needs approval? The full plugin with hooks is at https://github.com/13bfc3s/shuv-plugins.

Privacy policy: https://shuv.cloud/privacy. Licensed under MIT.
