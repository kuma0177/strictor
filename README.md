<p align="center">
  <img src="docs/assets/hero.svg" alt="Strictor checks code written by AI coding agents against your team's rules" width="100%">
</p>

# Strictor

Strictor checks code against rules your team writes down, and runs those checks where coding agents work: after each file edit in Claude Code, before the agent ends its turn, in a git pre-commit hook, and in CI.

A rule is a small TOML file with a regex check and examples of code it should and shouldn't flag. You can write the check yourself or describe the rule in English and have a model draft it. Checks run locally with no network access and no model calls.

Strictor is pre-alpha (v0.1). It needs Python 3.11 or newer and has no dependencies.

## Contents

- [Install](#install)
- [Try the demo](#try-the-demo)
- [Set up a repo](#set-up-a-repo)
- [How the checks run](#how-the-checks-run)
- [Writing rules](#writing-rules)
- [Scanning agent configuration](#scanning-agent-configuration)
- [CI](#ci)
- [Command reference](#command-reference)
- [Limitations](#limitations)
- [Development](#development)

## Install

```bash
pipx install git+https://github.com/kuma0177/strictor.git
```

`pip install git+https://github.com/kuma0177/strictor.git` also works.

## Try the demo

`examples/saas-api` is a small TypeScript API with five rules and a few files that break them.

```bash
git clone https://github.com/kuma0177/strictor.git
cd strictor/examples/saas-api
strictor check
```

<p align="center"><img src="docs/assets/term-check.svg" alt="strictor check output listing five violations in the demo repo" width="100%"></p>

Rules with `severity = 'error'` make the command exit with status 1. Rules with `severity = 'warn'` are reported but don't change the exit status.

## Set up a repo

```bash
cd your-repo
strictor init
strictor add "Never query the database without a tenant_id filter" --scope "src/billing/**"
strictor install
```

- `init` creates `.strictor/rules/` and adds one starter rule that looks for hardcoded AWS keys, private keys and common API tokens.
- `add` creates a rule. See [Writing rules](#writing-rules).
- `install` adds hooks to `.claude/settings.json` and writes `.git/hooks/pre-commit`. Existing hooks in `settings.json` are kept. An existing `pre-commit` file that Strictor didn't write is left alone, and the command prints the line to add to it.

Commit `.strictor/` and `.claude/settings.json` so the rules and hooks apply for everyone who clones the repo. Each person still needs `strictor` installed; the git hook prints a notice and skips the check if it isn't.

## How the checks run

<p align="center"><img src="docs/assets/layers.svg" alt="Where checks run: after each edit, before the agent finishes, on protected files, on commit, and in CI" width="100%"></p>

1. **After each edit.** A `PostToolUse` hook checks the file Claude Code just edited. If it breaks a rule, the hook exits with status 2, and Claude Code passes its output back to the model.
2. **Before the agent stops.** A `Stop` hook checks every file changed since the last commit. If an `error` rule fails, Claude Code continues the turn so the agent can fix it. This happens at most once per turn.
3. **On protected files and commands.** A `PreToolUse` hook denies agent edits to `.strictor/`, `.claude/settings.json`, `.claude/settings.local.json` and `.git/hooks/`, and denies shell commands that use `--no-verify`, `git commit -n` or `core.hooksPath`.
4. **On commit.** The git hook runs `strictor check --staged`, which checks the staged version of each file rather than the working copy.
5. **In CI.** `strictor check` in your pipeline. This is the only layer that runs outside the developer's machine.

This is the hook output the agent receives after editing `src/billing/invoices.ts` in the demo:

<p align="center"><img src="docs/assets/term-agent.svg" alt="Hook output listing the rules broken in the edited file, with line numbers and fixes" width="100%"></p>

```mermaid
sequenceDiagram
    participant A as Claude Code
    participant S as strictor
    participant G as git
    A->>A: edits src/billing/invoices.ts
    A->>S: PostToolUse hook
    S-->>A: line 13 breaks billing-tenant-filter
    A->>A: adds the tenant_id filter
    A->>S: Stop hook
    S-->>A: no violations
    A->>G: git commit
    G->>S: strictor check --staged
    S-->>G: exit 0, commit proceeds
```

## Writing rules

### With your own regex

```bash
strictor add "Route handlers must not import the db directly" \
  --scope "src/routes/**" \
  --pattern "from ['\"](\.\./)+db['\"]" \
  --fail 'import { db } from "../db";' \
  --pass 'import { invoiceService } from "../services/invoiceService";'
```

### From an English description

```bash
export ANTHROPIC_API_KEY=...
strictor add "Never query the database in billing code without a tenant_id filter" --scope "src/billing/**"
```

```mermaid
flowchart LR
    A["Rule text"] --> B["Model drafts regex<br/>and examples"]
    B --> C{"Examples pass?"}
    C -- no --> B
    C -- yes --> D["You review"]
    D --> E[".strictor/rules/*.toml"]
```

The model returns a regex plus examples of code that should and shouldn't match. Strictor runs the regex on those examples. If any example gives the wrong result, the failures go back to the model, up to three attempts in total. The rule and the example results are printed before you're asked to save it. If examples still fail after three attempts, you get a warning.

Along with the rule text, Strictor sends the model the names of up to 30 files in scope and the first 40 lines of up to 2 of them. Pass `--no-context` to send only the rule text. `STRICTOR_MODEL` sets the model (default `claude-sonnet-5-5`).

This path has been tested against a stubbed model, not the live API. Check the generated regex before relying on it.

### Rule file format

```toml
# .strictor/rules/billing-tenant-filter.toml
id = 'billing-tenant-filter'
rule = 'Never query the database in billing code without a tenant_id filter.'
scope = ['src/billing/**']
exclude = ['**/*.test.ts']
message = "Add a tenant_id filter so one customer can never read another customer's invoices."
severity = 'error'          # 'error' or 'warn'
status = 'active'           # 'active', 'needs_review' or 'off'
owner = '@billing-lead'

[check]
engine = 'regex'
pattern = '\bdb\.query\('
unless = 'tenant_?[iI]d'
window = 2

[examples]
fail = ['const rows = await db.query("SELECT * FROM invoices WHERE id = $1", [id]);']
pass = ['await db.query("SELECT * FROM invoices WHERE tenant_id = $1 AND id = $2", [tenantId, id]);']
```

| Field | Meaning |
|---|---|
| `scope`, `exclude` | Globs relative to the folder containing `.strictor/`. `**` matches any number of folders. `{a,b}` is supported. |
| `pattern` | Python regex, matched one line at a time. Each match is a violation. |
| `unless`, `window` | A `pattern` match is skipped if `unless` matches within `window` lines above or below it. |
| `require` | Regex that must match somewhere in each file in scope. A file with no match is a violation on line 1. |
| `engine = 'ast-grep'`, `language` | Treat `pattern` as an [ast-grep](https://ast-grep.github.io) pattern. Requires the `ast-grep` binary on `PATH`. |
| `examples.fail`, `examples.pass` | Snippets the check must flag and must not flag. `strictor test` runs them. |

A rule needs at least one of `pattern` or `require`.

### Ignoring a line

Put `strictor-ignore: <rule-id>` on the line or the line above. Without a rule id, it ignores every rule on that line. For `require` rules, put it on the first line of the file.

```ts
// strictor-ignore: routes-require-auth  (public health check for the load balancer)
```

### Maintaining rules

```bash
strictor test          # run every rule's examples
strictor list          # rules, severity, status and number of files in scope
strictor stale --mark  # set status = 'needs_review' on rules whose scope matches no files
```

## Scanning agent configuration

`strictor scan-agents` lists the agent configuration files in the repo (Claude Code settings, hooks, skills, commands and agents; MCP configs; `CLAUDE.md`, `AGENTS.md`, Cursor and Copilot instruction files) and reports lines matching known risky patterns.

<p align="center"><img src="docs/assets/term-scan.svg" alt="strictor scan-agents output flagging a remote script, a skill that reads credentials, and an unpinned MCP server" width="100%"></p>

| Finding | Severity | Where it looks |
|---|---|---|
| Piping a download into a shell, decoding base64, `/dev/tcp`, `nc -e` | high | hook commands, scripts, MCP commands |
| References to credential files such as `~/.ssh`, `~/.aws`, `id_rsa`, `.git-credentials` | high | hook commands, scripts, instruction files |
| "ignore previous instructions", "do not tell the user" | high | skills, agents, commands, instruction files |
| Zero-width and bidirectional Unicode characters | high | skills, agents, commands, instruction files |
| `permissions.defaultMode = "bypassPermissions"` | high | `.claude/settings*.json` |
| `npx`, `uvx`, `bunx` MCP servers with no pinned version | medium | `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json` |
| Allowing all `Bash` commands, auto-approving project MCP servers | medium | `.claude/settings*.json` |
| Network requests, `chmod +x`, package installs | medium | hook commands, scripts |
| Remote (URL) MCP servers | low | MCP configs |

The command exits with status 1 if there is a finding at or above `--fail-on` (default `high`). These are regex checks for known patterns. They won't catch an obfuscated or novel payload.

## CI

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
      - run: strictor test
      - run: strictor check --format github
      - run: strictor scan-agents --format github
```

`--format github` prints workflow commands, so violations appear as annotations on the pull request diff.

## Command reference

| Command | Description |
|---|---|
| `strictor init [--empty]` | Create `.strictor/rules/`, with the starter rule unless `--empty` |
| `strictor add RULE [options]` | Add a rule. Without `--pattern` or `--require`, the model drafts the check. `--dry-run` prints it without saving; `--yes` saves without asking. |
| `strictor check [PATHS]` | Check the repo, or the given files and folders. `--staged`, `--changed`, `--rule ID`, `--format text\|json\|github` |
| `strictor test` | Run every rule's examples |
| `strictor list` | List rules and the number of files each covers |
| `strictor stale [--mark]` | Report rules whose scope matches no files |
| `strictor install` | Add the Claude Code hooks and git pre-commit hook. `--no-claude`, `--no-git`, `--remove`, `--command` |
| `strictor scan-agents` | Report risky agent configuration. `--fail-on high\|medium\|low\|never`, `--format text\|json\|github` |

Hooks added by `strictor install`:

| Event | Matcher | Command |
|---|---|---|
| `PreToolUse` | `Edit\|Write\|MultiEdit\|NotebookEdit` | `strictor hook pre-tool` |
| `PreToolUse` | `Bash` | `strictor hook pre-tool` |
| `PostToolUse` | `Edit\|Write\|MultiEdit` | `strictor hook post-edit` |
| `Stop` | | `strictor hook stop` |

## Limitations

- Checks are regexes over single lines, or ast-grep patterns if you have ast-grep installed. They don't follow data flow or types.
- The hooks have been tested with simulated Claude Code events, not yet in a live session. Other agents (Codex, Cursor) are only covered by the git hook and CI.
- The `PreToolUse` checks stop common ways of editing the rules or skipping hooks. An agent with shell access can still get around them, so run `strictor check` in CI.
- `strictor-ignore` comments are not reported anywhere yet. Review them in pull requests.

## Development

```bash
git clone https://github.com/kuma0177/strictor.git && cd strictor
pip install -e . pytest
pytest -q
python scripts/render_terminal.py   # regenerate the terminal images in docs/assets/
```

Plans and status: [docs/MVP_PLAN.md](docs/MVP_PLAN.md), [docs/STRATEGY.md](docs/STRATEGY.md).

MIT licensed.
