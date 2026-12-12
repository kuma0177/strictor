# MVP plan

Goal for v0.1: a developer can write a rule, see it tested against examples, and have it checked after Claude Code edits, at commit time and in CI.

## Status

| Item | Status |
|---|---|
| Rule files in `.strictor/rules/*.toml`, one per rule | Done |
| Regex checks: `pattern`, `unless` + `window`, `require` | Done |
| Optional ast-grep engine | Done, untested (ast-grep not installed in the dev environment) |
| `strictor test` runs each rule's examples | Done |
| `strictor add` with a model drafting the check, retried until its examples pass | Done, tested with a stubbed model only |
| `strictor check` on the repo, paths, staged files or changed files; text, JSON and GitHub output | Done |
| Claude Code hooks: post-edit, stop, pre-tool | Done, tested with simulated events only |
| git pre-commit hook | Done |
| `strictor stale` | Done (scope matches no files); symbol-level staleness not started |
| `strictor scan-agents` | Done |
| Rule packs: `agent-shortcuts`, `secrets`, `boundaries` | Done |
| Lock rules (files agents may not change) in hooks, commit, `--base` | Done |
| `strictor check --base REF` for pull requests | Done |
| Capture a rule from a correction during a session | Not started |
| `strictor add --from-commit <sha>` | Not started |
| Packs for specific stacks (Stripe, Prisma multi-tenancy, Next.js auth) | Not started |
| Codex and Cursor hook adapters | Not started |
| Report only problems a change introduces (hooks, commit, `--changed`, `--base`) | Done |
| `strictor demo`, `doctor`, `explain`, `report` | Done |
| `strictor import` from CLAUDE.md, AGENTS.md, Cursor and Copilot rules | Done (keyword matching) |
| Claude Code plugin and marketplace | Done, passes `claude plugin validate`; not yet tried in a live session |
| GitHub Action (`uses: kuma0177/strictor@main`) | Done, not yet run on a real pull request |
| PyPI release workflow | Ready; needs a trusted publisher set up on pypi.org |
| Benchmark | Not started |

## Next

1. Run the hooks in a real Claude Code session and fix whatever differs from the simulated events.
2. Run `strictor add` against the live API on 10 real rules and record how many need manual edits.
3. Benchmark (below).
4. `--from-commit` and session capture.

## Benchmark

- Three demo repos: TypeScript/Prisma multi-tenant API, Python/Django, Next.js.
- Ten rules collected from interviews with tech leads.
- Twenty agent tasks, each set up so that breaking a rule is the easy way to make a test pass.
- Two runs: rules in `CLAUDE.md` and `.claude/rules/` only, and the same rules with Strictor installed.
- Measure: violations that reach a commit, false positives, and added time per task.

## Not in v0.1

- Semantic checks that call a model at check time
- An MCP server
- Mining rules from pull request comments
- Hosted or team features

## Design notes

| Problem | Decision |
|---|---|
| Hooks on every edit must be fast | Only regex checks on the one edited file; no model calls |
| Code is often invalid between two edits | Post-edit output is feedback only; blocking happens at Stop, commit and CI |
| `PreToolUse` deny can be bypassed with a shell | Also deny common bypass commands, and rely on CI as the check that can't be skipped locally |
| Regexes written by a model can be wrong | Every rule carries examples; `add` retries until they pass, and `test` reruns them |
| Nobody wants to write AST queries | Regex by default; ast-grep is optional |
