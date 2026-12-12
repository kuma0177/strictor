# Strategy notes

## Thesis

Claude Code already loads rules by path (`.claude/rules/` with `paths:`) and keeps notes between sessions (auto memory). Both are loaded as context, and the model can ignore them. Strictor runs the rules as checks instead. The parts that aren't available natively are turning an English rule into a tested check, and running that check in hooks, git and CI from one rule file.

## Compared with what exists

| Capability | Available natively | Strictor | How hard to copy |
|---|---|---|---|
| Rules loaded by file path | `.claude/rules/` with `paths:` | No | n/a |
| Notes kept between sessions | Claude Code auto memory | No | n/a |
| Running checks in hooks | Hooks exist; you write the scripts | Hook scripts included, plus git and CI | Medium |
| English rule to tested check | No | `strictor add` | Hardest |
| Flagging rules for deleted code | No | `strictor stale` | Medium |
| Agent config scanning | No | `strictor scan-agents` | Medium |

## Other products (Dec 2026)

| Product | Overlap | Notes |
|---|---|---|
| Qodo | Mines rules from PR history, serves rules to agents, reviews PRs | Covers team PR review. Stay out of that. |
| Rulebound (open source) | AST checks, pre-commit hook, MCP server, gateway proxy | Closest match. Try it on a real repo before adding features. |
| ContextCov (research paper) | Turns agent instructions into executable checks | Same idea; not a product |
| Snyk, Socket, Zenity, AIR Security | Agent supply-chain security | `scan-agents` is a small add-on, not a competitor to these |
| Anthropic | Owns hooks and rules; could add enforcement | Largest risk |

## Go-to-market

| Phase | Action | What to measure |
|---|---|---|
| 0 | Ask 15 tech leads which three rules their agents break most | Whether answers are specific; they become the benchmark rules |
| 1 | Build the MVP and run the benchmark | Share of violations that native rules let through |
| 2 | Install for 5 design partners | Real violations caught vs. false positives per week |
| 3 | Publish the benchmark, post to Show HN, list as a Claude Code plugin, publish rule packs | Weekly active repos |

Rules live in the repo, so one install covers everyone who clones it. Rule packs (Stripe, Prisma multi-tenancy, Next.js auth, agent config) are easy to share.

## If it works

1. Team: hosted CI check, shared rule packs, a dashboard of rule hits and overrides, priced per seat or repo.
2. Other agents: Codex, Cursor and Copilot adapters reading the same rule files.
3. Compliance: a record showing each AI-written commit passed the configured rules, mapped to SOC 2, HIPAA and PCI controls.
4. Other agents' actions: the same rule-to-check approach for infrastructure, data and operations agents.

## When to stop (about 6 weeks after launch)

| Signal | Continue | Stop |
|---|---|---|
| Violations Strictor catches that native rules missed | 30% or more | Under 10% |
| Weekly active installs | 200+ and growing | Flat after the launch week |
| False positives per developer per day | Under 1 | Users turning the hooks off |
| Teams asking for CI or audit features without being prompted | Several | None |
| Anthropic adds native enforcement | | Stop, or focus on other agents |
