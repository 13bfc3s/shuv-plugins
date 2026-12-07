# Shuv for Codex

Why push when you can Shuv? Ask Codex to notify your phone when a task finishes or needs a decision, and bring your reply back into the task.

This is a **desktop/CLI skill plugin**, not an automatic task-completion hook or a hosted MCP service. It requires Codex with plugin support, Python 3.10+, network access to Shuv, an active Shuv account, and a phone connected in the Shuv Android app. Beta invitation rules still apply. No additional cloud infrastructure is needed.

## Install

Clone this repository, then register the included local marketplace:

```bash
git clone https://github.com/13bfc3s/shuv-plugins.git
cd shuv-plugins
codex plugin marketplace add ./integrations/codex
codex plugin add shuv@shuv
```

These commands are for the Codex CLI version that supports `plugin marketplace add` and `plugin add`. Reopen your Codex task after installation so the Shuv skill is available. For desktop clients, plugin availability and installation UI depend on your client version and workspace policy. This bundle is not published in OpenAI's curated directory.

To update, pull the repository and reinstall the plugin from this local marketplace. Keep the checkout at its registered path. The marketplace lives under this integration directory so it can be distributed separately from the server and mobile applications.

## Connect your Shuv account

1. Sign into Shuv on your phone and connect it. Allow notifications.
2. Create a dedicated Shuv Key with **`shuvs:write`** and **`responses:read`**. Use an expiry and revoke the key when no longer needed.
3. In your own terminal, from this repository, run:

```bash
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py configure
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py doctor
```

The first command reads the key without echo and stores it at `~/.config/shuv/codex-key` (mode 600 on POSIX). If that file doesn't exist, a key saved for the `shuv` command at `~/.config/shuv/key` is used. The directory is created with mode 700. This is a plaintext credential file protected by filesystem permissions, **not** an encrypted OS keychain. Never paste a key into Codex chat, pass it on a command line or commit it. On Windows, protect the file with your user account's ACLs.

For an existing protected key file, set `SHUV_API_KEY_FILE` to its path. A preconfigured `SHUV_API_KEY` environment variable is also supported, but environment values can be inherited by child processes. `--key-file <path>` before the subcommand overrides both. The client never loads `.env` files or reads a project checkout for credentials. `doctor` sends no request and does not verify server access or scopes.

## Use it

Tell Codex:

> Use Shuv to tell me when this task finishes.

> Use Shuv to ask whether I want option A or B and wait for my reply.

> Use Shuv to check the reply to Shuv ID `<uuid>`.

Installation does not authorize notifications by itself. A notification uses one credit when newly accepted; waiting for a reply uses request quota but no additional notification credits. Send acceptance is not proof the phone displayed the message.

Shuvs are **end-to-end encrypted by default**: sealed on your machine to each phone's key (HPKE, X25519 + AES-256-GCM), with replies sealed back, so Shuv and its push provider relay only ciphertext. Keys and phone pins live in `~/.config/shuv/e2ee`. `--plaintext` sends a standard Shuv. If no phone has published a key, the Shuv is sent unencrypted and the output says so. The protocol hasn't been independently reviewed (see docs/E2EE.md), so still send brief task summaries rather than secrets. Replies become part of the Codex conversation; they never bypass Codex's permission system.

## Client commands and recovery

The bundled `shuv.py` can also be used directly:

```bash
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py send --title "Task complete" --body "Ready for review."
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py ask --title "Decision needed" --body "Use option A or B?"
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py reply --shuv-id <uuid>
python3 integrations/codex/plugins/shuv/skills/shuv/scripts/shuv.py wait --shuv-id <uuid> --timeout 45 --max-polls 3
```

- Output is JSON lines. Exit 0 means success, 1 means a reply is still pending, and 2 means an error/interruption.
- `send` and `ask` print `request_id` **before** the network call. If a send times out, preserve that ID. Retry only with the same `--request-id`, exact content/priority and key; no sends are automatically retried. An accepted retry returns `idempotent_replay: true` rather than spending another credit.
- After acceptance, preserve `shuv_id`. Resume with `wait` rather than sending again. Only the originating API key can read its replies.
- Waiting defaults to at most 12 reads over 180 seconds, separated by at least 15 seconds. `--timeout` (1–180), `--max-polls` (1–12) and `--interval` (15–180) can reduce the budget. Longer or invalid Retry-After values end the wait when they cannot be honored within its budget. No permanent polling job is created.
- Error output contains fixed labels, not raw provider messages or credentials. `network_error` after sending is ambiguous: the server may already have accepted it. Quota, credits, account restrictions and emergency shutdown remain enforced by the API.
- Title length is at most 120 UTF-16 units, body at most 4000, and combined title/body JSON must fit 3500 UTF-8 bytes. The smaller byte limit usually applies first.

Plugin packaging follows the [OpenAI plugin examples](https://github.com/openai/plugins) and [manifest specification](https://github.com/openai/skills/blob/main/skills/.system/plugin-creator/references/plugin-json-spec.md). Runtime requirements and available installation commands can change between Codex versions.
