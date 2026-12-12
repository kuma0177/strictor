# Strictor — strategy notes

## Thesis

Agent memory and scoped context are now native to coding tools. **Enforcement** is not: native rules are loaded as context the model may ignore. Strictor's wedge is a compiler from plain-English rules to tested deterministic checks, plus a gate the agent cannot skip.

## Differentiation

| Capability | Native today | Strictor | Defensible? |
|---|---|---|---|
| File-scoped context | `.claude/rules/` with `paths:` | — | No |
| Cross-session memory | Claude Code auto memory | — | No |
| Enforcement | Hooks exist; you write scripts yourself | Ready-made gate, local + CI | Medium |
| English rule → tested check | — | Compiler with fixtures | **Highest** |
| Staleness tracking | — | Dead glob / symbol detection | Medium |
| Agent-config security | — | Security pack | Medium–high |

## Competitive landscape (Dec 2026)

| Player | Overlap | Note |
|---|---|---|
| Qodo | Rule mining from PRs, rules served to agents, PR review | Owns the team / PR-review layer. Do not compete there. |
| Rulebound (OSS) | AST checks, pre-commit hook, MCP, gateway proxy | Closest direct overlap. Evaluate hands-on before building. |
| ContextCov (research) | Instructions → executable guardrails | Validates the idea; not a product |
| Snyk, Socket, Zenity, AIR Security | Agent supply-chain security | Strictor's security pack rides along; not a threat-intel play |
| Anthropic | Hooks, rules, possible native enforcement | Biggest platform risk |

## Go-to-market

| Phase | Action | Signal |
|---|---|---|
| 0 | Interview 15 tech leads: "top 3 rules your agent breaks?" | Specific answers → benchmark corpus |
| 1 | Build MVP + benchmark | Share of violations native rules miss |
| 2 | 5 design partners, white-glove install | True catches vs. false blocks per week |
| 3 | Launch: benchmark post, Show HN, Claude Code plugin, open-source rule packs | Weekly active repos (not stars) |

Growth loops: rules live in the repo (one install → whole team), and shareable rule packs (Stripe, Prisma multi-tenancy, Next.js auth, agent supply chain).

## Scaling path

1. **Team:** hosted CI check, shared packs, rule-health dashboard (per seat / per repo)
2. **Every agent:** Codex, Cursor, Copilot adapters from one rule file
3. **Compliance:** audit trail that every AI-written commit passed policy; SOC 2 / HIPAA / PCI mapping
4. **Beyond code:** same compile-and-gate pattern for infra, data and ops agents

## Kill criteria (~6 weeks after launch)

| Signal | Continue | Kill |
|---|---|---|
| Violations native rules miss that Strictor catches | ≥30% | <10% |
| Weekly active installs | 200+ and growing | Flat after launch spike |
| False blocks per dev per day | <1 | Users disabling the hook |
| Unprompted inbound for CI / audit | Several | None |
| Anthropic ships native enforcement | — | Kill, or pivot to cross-agent |
