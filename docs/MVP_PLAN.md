# Strictor v0.1 — MVP plan (3 weeks, solo)

## Positioning for v0.1

`strictor add "never query without tenant_id" --scope src/billing/**` gives you a tested ast-grep rule that blocks your agent at commit time.

## Build plan

| Week | Ship | Done when |
|---|---|---|
| 1 | `.strictor/rules/*.toml` in repo (one file per rule) ✅ shipped. `strictor add` generates an ast-grep rule plus pass/fail fixtures; human approves. `strictor check` runs on the staged diff. | 10 realistic invariants compile and pass their own fixtures |
| 2 ✅ | One-command Claude Code install: advisory `PostToolUse` checks on edited files; hard gate at Stop / pre-commit; `PreToolUse` deny rules protecting `.strictor/**`, `.claude/settings*` and `--no-verify`. | The agent fixes its own violations without a human stepping in |
| 3 | `/invariant` command to capture a rule from a mid-session correction. Basic `strictor stale` (dead globs / symbols). Public benchmark: 20 agent tasks, native rules only vs. with Strictor. | A publishable chart: native rules miss X%, Strictor catches them |
| 4–5 (v0.2) | Security pack: agent-config inventory, risky-config diff check in CI, `strictor add --from-commit <sha>`, evidence log. | Real catches on design-partner repos |

## Explicitly cut from v0.1

- SQLite store (TOML in git is enough)
- MCP server (hooks push context; MCP is optional later)
- Tier 2 LLM semantic verifier (advisory only, later)
- Cursor / Codex / Copilot adapters
- PR-comment rule mining
- Episodic "what failed" ledger
- Anything cloud-hosted

## Technical guardrails

| Risk | Design response |
|---|---|
| Latency on every `Edit`/`Write` | Tier 1 deterministic checks only, on the touched file, target <150 ms; long-lived process, no cold start per call |
| Half-finished edits look like violations | Advisory after edits; block only at commit / end of turn |
| `PreToolUse` blocking can be unreliable for some tools | Never rely on edit hooks alone; git hook + CI are the real gate |
| Agent bypasses the gate | Deny `--no-verify`, deny edits to Strictor and agent-config files, re-run in CI |
| False-positive fatigue | Every rule ships with fixtures; rules overridden repeatedly get auto-flagged |
| Who writes AST queries | Nobody by hand: the compiler generates them, humans approve examples |

## Benchmark design

- 3 demo repos (TypeScript/Prisma multi-tenant API, Python/Django, Next.js app)
- 10 real rules collected from tech-lead interviews
- 20 agent tasks designed to tempt violations late in a session
- Arms: (A) rules in `CLAUDE.md` / `.claude/rules/` only, (B) Strictor
- Metrics: violations reaching commit, false blocks, added wall-clock time
