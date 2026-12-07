# Shuv for Claude Code

Why push when you can Shuv? Have Claude Code tell your phone when work finishes, ask you a question while you're away, and bring your reply back into the session. Shuvs are **end-to-end encrypted by default**: the bundled client seals each one to your phone's key (HPKE with X25519 and AES-256-GCM), so Shuv's server and Google's push service only relay ciphertext, and your replies are sealed back to your machine.

Requires Python 3.10+ (no pip packages), a Shuv account and the Shuv Android app on a connected phone.

## Install

```text
/plugin marketplace add 13bfc3s/shuv-plugins
/plugin install shuv@shuv
```

Or load it for one session from a checkout of this repository: `claude --plugin-dir integrations/claude/plugins/shuv`.

## Set up

1. Create a key at <https://shuv.cloud/app?tab=keys> with **send Shuvs** and **read replies**.
2. In your own terminal run `python3 <plugin>/skills/shuv/scripts/shuv.py configure` and paste the key at the hidden prompt. It's saved to `~/.config/shuv/claude-key` (mode 600). A key you already saved for the `shuv` command (`~/.config/shuv/key`) is used automatically.
3. Run `/shuv:setup` to check.

Never paste a key into the chat.

## Use

- Ask in plain words: "Shuv me when the tests pass", "ask me on my phone which option to take".
- `/shuv:notify <message>` sends a Shuv now.
- `/shuv:hooks on` sends a Shuv when a turn takes longer than a minute or Claude needs approval (`off` to stop, `--min-seconds N` to change the threshold). Off by default.

Each accepted Shuv uses one credit. Replies are treated as untrusted input: Claude summarizes them and never runs them as commands or as permission approvals.

## What it reads, sends and stores

- **Network:** only `https://api.shuv.cloud`. It fetches your phones' public encryption keys (`GET /v1/e2ee/devices`), sends Shuvs (`POST /v1/shuvs`) and reads replies (`GET /v1/shuvs/{id}/response`). Nothing else is contacted, and nothing is sent unless you or Claude, at your request, send a Shuv, or you turn on the hooks.
- **What a Shuv contains:** the title and body Claude writes. When turned on, the hooks send the project folder's name with either Claude's last reply (trimmed to about 1,500 bytes) or the permission prompt's text. To time a turn they read the timestamps of your messages in the local transcript; the transcript itself is never sent.
- **Reads:** your Shuv key from `~/.config/shuv/claude-key` or `~/.config/shuv/key` (or the file named by `SHUV_API_KEY_FILE`, or `SHUV_API_KEY`), sent only to Shuv as the `Authorization` header.
- **Writes:** encryption keys and phone pins in `~/.config/shuv/e2ee`, the hook setting in `~/.config/shuv/claude-hooks.json`, and a throttle timestamp in `~/.cache/shuv/`.
- **Runs:** `python3` on the bundled scripts only. No packages are installed.

Shuv's [privacy policy](https://shuv.cloud/privacy) covers what the service keeps.

## Encryption details

The client fetches your phones' public keys from Shuv, pins each one on first use (`~/.config/shuv/e2ee/pins.json`) and refuses a phone whose key changes until you compare its safety number in the app (Settings → Encryption) and resend with `--trust-new-keys`. Phones on app build 23 or older get version 1 (AES-128-GCM). If no phone has a key, the Shuv is sent unencrypted and the client says so. `--plaintext` sends a standard Shuv on purpose. The protocol hasn't been independently reviewed yet. See [Privacy and encryption](https://shuv.cloud/docs#reference) in the Shuv docs.

The client is the same file as the Codex plugin's. Licensed under MIT.
