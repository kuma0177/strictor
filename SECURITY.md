# Security

Strictor runs as a hook inside coding agents and in CI, so bugs can matter for security. Two kinds are especially important:

- **Bypasses**: a way for an agent to edit a locked or protected file, skip the git hook, or otherwise get past a check that should have blocked it.
- **Unsafe behavior in Strictor itself**: for example, running code from a repository it's checking, or leaking file contents.

## Reporting

Please report these privately through [GitHub's private vulnerability reporting](https://github.com/kuma0177/strictor/security/advisories/new), not in a public issue. Include the Strictor version (`strictor --version`), what you ran, and what happened. You'll get a reply within a week.

Ordinary false positives and misses aren't security issues; open a regular issue for those.

## What Strictor doesn't protect against

The Claude Code hooks stop common ways of editing rules or skipping checks, but an agent with shell access can still find others. Strictor's local checks are guardrails, not a security boundary. Run `strictor check` in CI, where the agent can't reach it, and keep code review in place.
