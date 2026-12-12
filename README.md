# Strictor

**Let your coding agents move fast, without breaking your rules.**

Strictor turns plain-English engineering rules into tested, deterministic checks, then enforces them on AI coding agents (Claude Code first) at edit time, at commit time, and in CI.

```bash
strictor add "Never query the database without a tenant_id filter" --scope "src/billing/**"
strictor check
```

---

## The problem

> "I told the agent the rule. It broke it anyway, and I found out in code review, or in production."

Rules in `CLAUDE.md`, `.claude/rules/` and `AGENTS.md` are **context, not enforcement**. In long sessions, agents drift from architectural rules, data-isolation rules and security constraints, especially when fixing compile or test errors 20+ steps after the rule was given. Human reviewers are the last line of defense, and they are overloaded.

Coding agents are also now a **supply-chain target**: poisoned agent settings files, fake skills and malicious MCP configs in repositories.

## Who it's for (first)

Tech leads at Series A–C B2B SaaS companies (10–80 engineers) that use Claude Code heavily, with rules that are expensive to break: multi-tenant isolation, auth checks, payments, PII. They already maintain a long `CLAUDE.md` and still catch violations in review.

## How it works

```mermaid
flowchart LR
  A[Developer corrects agent<br/>or writes a rule] --> B[Strictor drafts invariant<br/>scope + plain-English rule]
  B --> C[Compiles to ast-grep check<br/>with pass / fail fixtures]
  C --> D{Developer approves}
  D --> E[Advisory check after each edit<br/>agent self-corrects]
  E --> F[Hard gate at commit + CI<br/>no bypass]
  F --> G[Stale-rule detection<br/>after refactors]
```

| Stage | What happens |
|---|---|
| **Install** | One command wires Claude Code hooks and a git pre-commit gate, and locks rule and agent-config files against agent edits. |
| **Capture** | A rule comes from a mid-session correction (`/invariant`), a CLI command, or an existing security fix (`--from-commit <sha>`). |
| **Compile** | An LLM turns the English rule into an ast-grep / Semgrep rule plus passing and failing test fixtures. A human approves it. |
| **Guide** | After each `Edit`/`Write`, the touched file is checked (<150 ms). Violations are fed back to the agent as advice, so it fixes them itself. |
| **Gate** | At commit and in CI, violations block. `--no-verify` and edits to Strictor's own files are denied. |
| **Maintain** | Rules whose globs or symbols no longer exist are flagged `NEEDS_REVIEW`. |

## Security pack

| Check | What it catches |
|---|---|
| Agent config inventory | Every `.claude/settings*`, hook, skill and MCP config in the repo, and what it can run |
| Risky config diff | PRs adding downloads, new executables, network calls or startup hooks to agent configs |
| Self-edit lock | The agent weakening its own guardrails |
| Regression invariants | A patched bug class being reintroduced by AI-written code |
| Evidence log | Every block, override and rule change, exportable for audits |

## Rule format

```yaml
id: inv-billing-tenant-isolation
scope: "src/billing/**"
type: negative_constraint
rule: "Never execute database queries without an explicit tenant_id filter."
check:
  engine: ast-grep
  file: checks/inv-billing-tenant-isolation.yml
fixtures:
  pass: fixtures/inv-billing-tenant-isolation/pass/
  fail: fixtures/inv-billing-tenant-isolation/fail/
owner: "@tech-lead"
status: ACTIVE
```

## Status

Pre-alpha. See [`docs/MVP_PLAN.md`](docs/MVP_PLAN.md) for the 3-week build plan and [`docs/STRATEGY.md`](docs/STRATEGY.md) for positioning, go-to-market and kill criteria.
