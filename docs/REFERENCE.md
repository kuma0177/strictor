# Reference

- [Rule files](#rule-files)
- [Packs](#packs)
- [Adding rules](#adding-rules)
- [Ignoring a line](#ignoring-a-line)
- [Commands](#commands)
- [Hooks](#hooks)
- [CI](#ci)
- [Scanning agent configuration](#scanning-agent-configuration)
- [Limitations](#limitations)
- [Development](#development)

## Rule files

Each rule is a TOML file in `.strictor/rules/`. Strictor looks for `.strictor/` in the current folder and its parents; if there isn't one, it uses the git repository root.

```toml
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
| `scope`, `exclude` | Globs relative to the folder containing `.strictor/`. `**` matches any number of folders; `{a,b}` is supported. |
| `severity` | `error` makes `strictor check` exit 1 and blocks commits. `warn` is reported only. |
| `engine` | `regex` (default), `ast-grep`, or `lock`. |
| `pattern` | Python regex matched one line at a time. Each match is a violation. |
| `unless`, `window` | A `pattern` match is skipped if `unless` matches within `window` lines above or below it. |
| `require` | Regex that must match somewhere in each file in scope. A file with no match is a violation on line 1. |
| `language` | Required for `engine = 'ast-grep'`. `pattern` is then an [ast-grep](https://ast-grep.github.io) pattern; needs `ast-grep` on `PATH`. |
| `examples.fail`, `examples.pass` | Snippets the check must flag and must not flag. Run by `strictor test`. |

A `regex` or `ast-grep` rule needs `pattern` or `require`.

### Lock rules

```toml
id = 'lock-migrations'
rule = 'Do not edit or delete a database migration that is already committed.'
scope = ['**/migrations/**']
message = 'Write a new migration instead of changing this one.'
severity = 'error'

[check]
engine = 'lock'
```

A lock rule covers files that already exist. New files in scope are allowed.

| Where | What happens |
|---|---|
| `PreToolUse` hook | Agent edits, writes and shell writes (`sed -i`, `rm`, `mv`, `>` …) to existing files in scope are denied, whatever the severity |
| `Stop` hook | Locked files changed since the last commit are reported to the agent |
| `check --staged`, `--changed`, `--base` | Modified, deleted or renamed files in scope are violations. With `severity = 'warn'` they're reported but don't block. |
| `check` with no options | Lock rules are skipped; there's nothing to compare against |

## Packs

`strictor packs` lists them; `strictor add --pack NAME` copies the rules into `.strictor/rules/`, skipping ids that already exist (`--force` to overwrite). After that they're ordinary rule files you can edit.

| Pack | Rules |
|---|---|
| `agent-shortcuts` | `no-skipped-tests`, `no-trivial-assertions`, `no-placeholder-code`, `no-swallowed-errors`, `no-silenced-type-errors` (error); `no-any`, `no-disabled-checks`, `no-debug-leftovers` (warn) |
| `secrets` | `no-hardcoded-secrets`: AWS access keys, private key headers, Stripe live keys, GitHub and Slack tokens. Added by `strictor init`. |
| `boundaries` | `lock-migrations` (error), `lock-ci-workflows` (warn), `lock-generated-code` (warn) |

## Adding rules

With your own regex:

```bash
strictor add "Route handlers must not import the db directly" \
  --scope "src/routes/**" \
  --pattern "from ['\"](\.\./)+db['\"]" \
  --fail 'import { db } from "../db";' \
  --pass 'import { invoiceService } from "../services/invoiceService";'
```

From an English description, with `ANTHROPIC_API_KEY` set:

```bash
strictor add "Never query the database in billing code without a tenant_id filter" --scope "src/billing/**"
```

The model returns a regex and examples. Strictor runs the regex on the examples; if any give the wrong result, the failures are sent back, up to three attempts. The rule and example results are printed before you're asked to save it.

Along with the rule text, Strictor sends the names of up to 30 files in scope and the first 40 lines of up to 2 of them. `--no-context` sends only the rule text. `STRICTOR_MODEL` sets the model (default `claude-sonnet-5-5`). This path has been tested against a stubbed model, not the live API.

## Ignoring a line

`strictor-ignore: <rule-id>` on the line or the line above. Without a rule id it ignores every rule on that line. For `require` rules, put it on the first line of the file. Lock rules can't be ignored this way.

```ts
// strictor-ignore: routes-require-auth  (public health check for the load balancer)
```

## Commands

| Command | Description |
|---|---|
| `strictor install` | Create `.strictor/` if needed, add the Claude Code hooks and the git pre-commit hook. `--no-claude`, `--no-git`, `--remove`, `--command` |
| `strictor init [--empty]` | Create `.strictor/rules/` with the secrets rule, unless `--empty` |
| `strictor packs` | List the ready-made packs |
| `strictor add --pack NAME` | Copy a pack's rules into `.strictor/rules/` |
| `strictor add RULE [options]` | Add one rule. `--scope`, `--exclude`, `--pattern`, `--unless`, `--window`, `--require`, `--message`, `--fail`, `--pass`, `--severity`, `--id`, `--dry-run`, `--yes`, `--no-context` |
| `strictor check [PATHS]` | Check the repo or the given paths. `--staged`, `--changed`, `--base REF`, `--rule ID`, `--format text\|json\|github` |
| `strictor test` | Run every rule's examples |
| `strictor list` | Rules, severity, status and number of files in scope |
| `strictor stale [--mark]` | Rules whose scope matches no files; `--mark` sets `status = 'needs_review'` |
| `strictor scan-agents` | Report risky agent configuration. `--fail-on high\|medium\|low\|never`, `--format text\|json\|github` |

Exit codes: `0` no blocking violations, `1` blocking violations or failed examples, `2` usage or configuration error.

## Hooks

`strictor install` merges these into `.claude/settings.json`, keeping existing hooks, and writes `.git/hooks/pre-commit` unless a pre-commit hook it didn't write already exists.

| Event | Matcher | Command | Effect |
|---|---|---|---|
| `PostToolUse` | `Edit\|Write\|MultiEdit` | `strictor hook post-edit` | Checks the edited file; exits 2 with the violations so Claude Code shows them to the model |
| `Stop` | | `strictor hook stop` | Checks files changed since the last commit with blocking rules, plus locked files; exits 2 once per turn if any fail |
| `PreToolUse` | `Edit\|Write\|MultiEdit\|NotebookEdit` | `strictor hook pre-tool` | Denies edits to locked files, `.strictor/`, `.claude/settings*.json` and `.git/hooks/` |
| `PreToolUse` | `Bash` | `strictor hook pre-tool` | Denies `--no-verify`, `git commit -n`, `core.hooksPath`, and shell writes to those files |

The git hook runs `strictor check --staged`. If `strictor` isn't installed, it prints a notice and lets the commit through.

## CI

```yaml
name: strictor
on: [pull_request]
jobs:
  strictor:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install git+https://github.com/kuma0177/strictor.git
      - run: strictor test
      - run: strictor check --base origin/${{ github.base_ref }} --format github
      - run: strictor scan-agents --format github
```

`--base` needs the base branch in the clone, hence `fetch-depth: 0`. Use `strictor check` without `--base` to check the whole repo instead (lock rules are then skipped).

## Scanning agent configuration

`strictor scan-agents` lists Claude Code settings, hooks, skills, commands and agents; MCP configs; and `CLAUDE.md`, `AGENTS.md`, Cursor and Copilot instruction files. It reports lines that match these patterns:

| Finding | Severity | Where it looks |
|---|---|---|
| Piping a download into a shell, decoding base64, `/dev/tcp`, `nc -e` | high | hook commands, scripts, MCP commands, instruction files |
| References to credential files such as `~/.ssh`, `~/.aws`, `id_rsa`, `.git-credentials` | high | hook commands, scripts, instruction files |
| "ignore previous instructions", "do not tell the user" | high | skills, agents, commands, instruction files |
| Zero-width and bidirectional Unicode characters | high | skills, agents, commands, instruction files |
| `permissions.defaultMode = "bypassPermissions"` | high | `.claude/settings*.json` |
| `npx`, `uvx`, `bunx` MCP servers without a pinned version | medium | `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json` |
| Allowing all `Bash` commands, auto-approving project MCP servers | medium | `.claude/settings*.json` |
| Network requests, `chmod +x`, package installs | medium | hook commands, scripts |
| Remote (URL) MCP servers | low | MCP configs |

Exits 1 when there's a finding at or above `--fail-on` (default `high`). These are pattern matches for known tricks; they won't catch obfuscated or new ones.

## Limitations

- Checks are regexes over single lines (or ast-grep patterns). A multi-line `except:` / `pass` isn't caught by `no-swallowed-errors`, and nothing follows data flow or types.
- The hooks have been tested with simulated Claude Code events, not in a live session yet.
- Other agents (Codex, Cursor) are covered only by the git hook and CI.
- The `PreToolUse` checks stop the common ways of editing rules, locked files or skipping hooks. An agent with shell access can find others, so run Strictor in CI.
- `strictor-ignore` comments aren't reported anywhere yet; review them in pull requests.

## Development

```bash
git clone https://github.com/kuma0177/strictor.git && cd strictor
pip install -e . pytest
pytest -q
python scripts/render_terminal.py   # regenerate the terminal images in docs/assets/
```
