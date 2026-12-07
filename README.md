# Shuv plugins for Claude Code and Codex

[Shuv](https://shuv.cloud) puts a message on your phone from a coding agent and brings your answer back: say when work finishes, ask a question with buttons, or require your fingerprint before something irreversible. Shuvs are end-to-end encrypted by default.

You need a Shuv account, the Shuv Android app on a connected phone, a Shuv key, and Python 3.10 or newer. No packages are installed.

## Claude Code

```text
/plugin marketplace add 13bfc3s/shuv-plugins
/plugin install shuv@shuv
/shuv:setup
```

Details, including exactly what the plugin reads, sends and stores: [integrations/claude/plugins/shuv](integrations/claude/plugins/shuv/README.md).

The version in the Claude plugin directory is [integrations/claude/directory/shuv](integrations/claude/directory/shuv/README.md): the same skill as instructions only, with no scripts or hooks, using the `shuv` command you install from the docs.

## Codex

See [integrations/codex](integrations/codex/README.md).

## Other agents

The `shuv` command, an MCP server (`shuv mcp`) and a standalone `SKILL.md` for any agent that reads Agent Skills are described in the [Shuv docs](https://shuv.cloud/docs#agents).

This repository is a published mirror; the files are maintained elsewhere, so open issues rather than pull requests. Licensed under MIT.
