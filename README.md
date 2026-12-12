<p align="center">
  <img src="docs/assets/hero.svg" alt="Strictor: let your coding agents move fast, without breaking your rules" width="100%">
</p>

<p align="center">
  <a href="#-try-it-in-60-seconds">Quickstart</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-writing-rules">Writing rules</a> ·
  <a href="#-security-pack">Security pack</a> ·
  <a href="#-ci">CI</a> ·
  <a href="#-commands">Commands</a> ·
  <a href="#-faq">FAQ</a>
</p>

---

You told the agent the rule. It's in `CLAUDE.md`. Twenty-five steps later, while fixing a failing test, it writes this anyway:

```ts
const rows = await db.query("SELECT * FROM invoices WHERE id = $1", [id]);   // no tenant_id: cross-customer data leak
```

That's because rules in `CLAUDE.md`, `.claude/rules/` and `AGENTS.md` are **context the model may forget, not enforcement**.

**Strictor turns your rules into checks the agent can't skip.** You write the rule in plain English; Strictor compiles it into a small, tested check that runs in milliseconds, then enforces it after every edit, before every commit and on every PR.

- 🧭 **The agent fixes its own mistakes.** It's told the rule, the line and the fix seconds after the edit.
- 🧱 **Nothing gets around it.** Commits with violations are blocked, and the agent can't edit the rules or use `--no-verify`.
- 🧪 **Every rule proves itself.** Each one ships with examples it must flag and must allow; `strictor test` checks them.
- 🛡️ **It checks the agent's own config.** The security pack flags poisoned settings, hooks, skills and MCP servers.
- 🪶 **Zero dependencies.** Pure Python 3.11+, runs offline. The model is only used once, when you write a rule.

---

## ⚡ Try it in 60 seconds

```bash
pipx install git+https://github.com/kuma0177/strictor.git     # or: pip install git+https://...

git clone https://github.com/kuma0177/strictor.git && cd strictor/examples/saas-api
strictor check
```

The demo is a small API with five rules and a few planted mistakes:

<p align="center"><img src="docs/assets/term-check.svg" alt="strictor check output listing five violations in the demo repo" width="100%"></p>

`error` rules block commits; `warn` rules only advise. Exit code is `1` when anything blocking is found.

### Use it in your own repo

```bash
cd your-repo
strictor init                    # creates .strictor/rules/ with a starter rule (no hardcoded secrets)
strictor add "Never query the database without a tenant_id filter" --scope "src/billing/**"
strictor install                 # wires up Claude Code hooks + the git pre-commit gate
git add .strictor .claude && git commit -m "Add Strictor rules"
```

Commit `.strictor/` and `.claude/settings.json`, and everyone who clones the repo (and their agents) gets the same rules.

---

## 🔁 How it works

<p align="center"><img src="docs/assets/layers.svg" alt="Five enforcement layers: after each edit, before the agent finishes, always guarding the rules, on commit, and on every PR" width="100%"></p>

Here's what Claude Code reads right after it edits `src/billing/invoices.ts` in the demo. It's the hook's real output, which goes straight back into the agent's context:

<p align="center"><img src="docs/assets/term-agent.svg" alt="Hook output telling the agent which rules it broke, on which lines, and how to fix them" width="100%"></p>

The agent fixes the code itself, usually before you ever see it. If it doesn't, the Stop hook sends it back before it finishes, the git hook blocks the commit, and CI fails the PR.

```mermaid
sequenceDiagram
    participant A as Coding agent
    participant S as Strictor
    participant G as git / CI
    A->>A: Edit src/billing/invoices.ts
    A->>S: PostToolUse hook (one file, ~ms)
    S-->>A: "line 13 breaks billing-tenant-filter: add a tenant_id filter"
    A->>A: Fixes the query
    A->>S: Stop hook (all changed files)
    S-->>A: ✓ clean
    A->>G: git commit
    G->>S: pre-commit: strictor check --staged
    S-->>G: ✓ clean, commit allowed
```

---

## ✍️ Writing rules

### Option A: plain English (uses a model once)

```bash
export ANTHROPIC_API_KEY=sk-ant-...
strictor add "Never query the database in billing code without a tenant_id filter" --scope "src/billing/**"
```

```mermaid
flowchart LR
    A["Your rule,<br/>in plain English"] --> B["Model drafts a regex<br/>+ examples to flag / allow"]
    B --> C{"Strictor runs the check<br/>on the examples"}
    C -- "an example fails" --> B
    C -- "all pass" --> D["You review<br/>and approve"]
    D --> E[".strictor/rules/<br/>billing-tenant-filter.toml"]
```

The model writes the check; Strictor tests it against its own examples and sends it back to repair anything that fails (up to 3 tries). You see the rule and every example result before anything is saved. After that, the check is a plain regex: **no model calls at check time**, the same result every time, in milliseconds.

> Sent to the model: your rule text, the names of up to 30 files in scope, and the first 40 lines of up to 2 of them, so the check fits your code. Use `--no-context` to send only the rule. Set `STRICTOR_MODEL` to choose the model.

### Option B: write the check yourself (no model, no key)

```bash
strictor add "Route handlers must not import the db directly" \
  --scope "src/routes/**" \
  --pattern "from ['\"](\.\./)+db['\"]" \
  --fail 'import { db } from "../db";' \
  --pass 'import { invoiceService } from "../services/invoiceService";'
```

### Anatomy of a rule

Every rule is one small TOML file you can read, review in a PR and edit by hand:

```toml
# .strictor/rules/billing-tenant-filter.toml
id = 'billing-tenant-filter'
rule = 'Never query the database in billing code without a tenant_id filter.'
scope = ['src/billing/**']            # which files it covers (globs, ** supported)
exclude = ['**/*.test.ts']
message = "Add a tenant_id filter so one customer can never read another customer's invoices."
severity = 'error'                    # error blocks commits · warn only advises
status = 'active'                     # active · needs_review · off
owner = '@billing-lead'

[check]
engine = 'regex'
pattern = '\bdb\.query\('             # code that breaks the rule...
unless = 'tenant_?[iI]d'              # ...unless this appears nearby
window = 2                            # how many lines around the match count as "nearby"

[examples]                            # `strictor test` proves the check against these
fail = ['const rows = await db.query("SELECT * FROM invoices WHERE id = $1", [id]);']
pass = ['await db.query("SELECT * FROM invoices WHERE tenant_id = $1 AND id = $2", [tenantId, id]);']
```

| Check field | Meaning | Good for |
|---|---|---|
| `pattern` | Regex for code that **breaks** the rule (matched line by line) | "never call X", "never import Y here" |
| `unless` + `window` | A match is fine if this regex appears within `window` lines | "never query **without** tenant_id" |
| `require` | Regex that **must** appear somewhere in every file in scope | "every route file must use requireAuth" |
| `engine = 'ast-grep'` + `language` | Use an [ast-grep](https://ast-grep.github.io) pattern instead of a regex (needs `ast-grep` installed) | structure-aware matching |

### When a rule is wrong for one line

Add an ignore comment **with a reason**, on the line or the line above. It shows up in code review:

```ts
// strictor-ignore: routes-require-auth  (public health check for the load balancer)
```

### Keeping rules honest

```bash
strictor test          # every rule flags its fail examples and allows its pass examples
strictor list          # what each rule covers, and how many files it matches
strictor stale --mark  # rules whose files were moved or deleted → status = needs_review
```

---

## 🛡️ Security pack

Agent settings, hooks, skills and MCP configs are code that runs, or instructions that steer code that runs, whenever a teammate opens the repo with an agent. Attackers have started planting them in repositories. `strictor scan-agents` lists every agent config file in the repo and flags the risky ones:

<p align="center"><img src="docs/assets/term-scan.svg" alt="strictor scan-agents output flagging a remote script, a poisoned skill and an unpinned MCP server" width="100%"></p>

| It flags | In |
|---|---|
| Downloading and running remote scripts (`curl … \| sh`), base64-decoded payloads, raw network shells | hooks, MCP commands, skill scripts |
| Reading credential files (`~/.ssh`, `~/.aws`, `.git-credentials`, …) | hooks, scripts, skills, `CLAUDE.md` / `AGENTS.md` |
| Instructions to hide actions from the user, or to ignore previous instructions | skills, agents, commands, rule files |
| Invisible or direction-changing Unicode that can hide text | skills, agents, rule files |
| Unpinned `npx` / `uvx` MCP servers that run the latest version on every start | `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json` |
| Permission settings that turn off prompts or allow every shell command | `.claude/settings*.json` |

Exits `1` on `high` findings by default (`--fail-on medium|low|never` to change). It's a fast pattern check that catches the common, known tricks. It isn't a malware scanner, so keep your usual supply-chain tools too.

---

## ✅ CI

Run the same checks on every PR, where nothing on a laptop can bypass them. Violations show up as inline annotations on the diff.

```yaml
# .github/workflows/strictor.yml
name: strictor
on: [pull_request]
jobs:
  strictor:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install git+https://github.com/kuma0177/strictor.git
      - run: strictor test                       # rules still prove themselves
      - run: strictor check --format github      # your rules, with inline annotations
      - run: strictor scan-agents --format github  # agent config security
```

---

## 📖 Commands

| Command | What it does |
|---|---|
| `strictor init` | Create `.strictor/rules/` with a starter rule |
| `strictor add "<rule>" [--scope GLOB]` | Add a rule in plain English (needs `ANTHROPIC_API_KEY`), or pass `--pattern` / `--require` to write the check yourself |
| `strictor check [PATHS]` | Check the repo or specific paths. `--staged` (pre-commit), `--changed`, `--rule ID`, `--format text\|json\|github` |
| `strictor test` | Prove every rule against its own examples |
| `strictor list` | Rules, severity, status and how many files each covers |
| `strictor stale [--mark]` | Find rules whose scope no longer matches any file |
| `strictor install` | Add Claude Code hooks and the git pre-commit gate. `--no-claude`, `--no-git`, `--remove` |
| `strictor scan-agents` | Security pack for agent settings, hooks, skills and MCP configs. `--fail-on`, `--format` |

What `strictor install` adds to `.claude/settings.json` (your existing hooks are kept):

| Hook | Runs | Effect |
|---|---|---|
| `PostToolUse` on `Edit\|Write\|MultiEdit` | `strictor hook post-edit` | Checks the edited file and tells the agent what to fix |
| `Stop` | `strictor hook stop` | Re-checks all changed files once before the agent finishes |
| `PreToolUse` on `Edit\|Write\|…` | `strictor hook pre-tool` | Denies edits to `.strictor/`, `.claude/settings*.json`, `.git/hooks/` |
| `PreToolUse` on `Bash` | `strictor hook pre-tool` | Denies `--no-verify`, `commit -n`, `core.hooksPath`, and shell writes to those files |

---

## ❓ FAQ

**Why not just put the rule in `CLAUDE.md` or `.claude/rules/`?**
Keep doing that; it helps the agent get it right the first time. But those files are context, and context gets forgotten in long sessions. Strictor is the check that runs anyway, and it also covers humans, other agents and CI.

**Does it slow the agent down?**
Checks are compiled regexes over one file (after an edit) or the changed files (before finishing). The demo checks 8 files against 5 rules in under 10 ms. No model is called at check time.

**Which agents does it work with?**
The hooks are built for Claude Code. The git gate and CI work with any agent, or with no agent at all. Adapters for Codex and Cursor are on the roadmap.

**Can the agent turn it off?**
The hooks deny edits to the rules, hook settings and git hooks, and block `--no-verify`. A determined agent with a shell can still find other ways, which is why the CI check is the real backstop: it runs where the agent can't reach.

**Isn't regex too weak for real rules?**
For many team rules ("never X here", "always Y in these files", "not without Z nearby") it's enough, and it's fast, predictable and easy to review. For structure-aware rules, use `engine = 'ast-grep'`. Every rule carries examples, so `strictor test` shows exactly what it does and doesn't catch.

---

## 🗺️ Status and roadmap

**v0.1 (pre-alpha).** Working: rules, `check`, `test`, `stale`, the plain-English compiler, Claude Code hooks, the git gate, CI output and the security pack.

Next: capture a rule from a mid-session correction (`/strictor` command), `add --from-commit <sha>` to turn a security fix into a rule, shareable rule packs (Stripe, Prisma multi-tenancy, Next.js auth), Codex and Cursor adapters, and a public benchmark comparing native rules with Strictor. See [docs/MVP_PLAN.md](docs/MVP_PLAN.md) and [docs/STRATEGY.md](docs/STRATEGY.md).

## 🛠️ Development

```bash
git clone https://github.com/kuma0177/strictor.git && cd strictor
pip install -e . pytest
pytest -q                              # 50 tests
python scripts/render_terminal.py      # regenerate the README terminal screenshots
```

MIT licensed.
