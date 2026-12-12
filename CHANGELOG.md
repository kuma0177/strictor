# Changelog

## 0.2.0 (2026-12-12)

- Hooks, the commit check, `check --changed`, `--staged` and `--base` report only problems a change introduces. `--all` reports existing ones too.
- `strictor demo` replays an agent session in a throwaway repo.
- `strictor import` matches CLAUDE.md, AGENTS.md, Cursor and Copilot rules to Strictor rules.
- `strictor doctor`, `explain` and `report`; caught problems are logged in `.git/strictor-events.jsonl`.
- Claude Code plugin and marketplace: `/plugin install strictor --marketplace kuma0177/strictor`.
- GitHub Action: `uses: kuma0177/strictor@v0.2.0`.
- Rule packs (`agent-shortcuts`, `secrets`, `boundaries`) and lock rules.
- `strictor check --base REF` for pull requests.

## 0.1.0 (2026-12-11)

- First version: TOML rules with regex checks and examples, `check`, `test`, `list`, `stale`, `add`, Claude Code hooks, git pre-commit hook, `scan-agents`.
