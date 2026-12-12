<p align="center">
  <img src="docs/assets/hero.svg" alt="Strictor checks code from AI coding agents against your team's rules" width="100%">
</p>

# Strictor

Coding agents take shortcuts when they're trying to finish a task: they skip the failing test, add `@ts-ignore`, swallow the error, or edit a migration that already ran. Strictor catches these as the agent works. It checks each file after Claude Code edits it and tells the agent what to fix, blocks edits to files you've locked, and runs the same checks at commit time and in CI.

Rules are small TOML files in your repo. Strictor ships with ready-made packs, and you can add your own. Checks are regexes, so they run in milliseconds without a network connection.

Pre-alpha (v0.1). Python 3.11+, no dependencies.

## Quick start

```bash
pipx install git+https://github.com/kuma0177/strictor.git

cd your-repo
strictor install                        # rules folder, Claude Code hooks, git pre-commit hook
strictor add --pack agent-shortcuts     # ready-made rules (see `strictor packs`)
strictor check                          # see what they find in your code today
```

Commit `.strictor/` and `.claude/settings.json` so the rules apply to everyone who clones the repo.

## What it's for

### 1. Agents cheating to make tests pass

When a test fails late in a long task, agents often make the failure go away instead of fixing it. The `agent-shortcuts` pack catches the common versions. This is `strictor check` on code from an agent session ([`examples/agent-session`](examples/agent-session)):

<p align="center"><img src="docs/assets/term-shortcuts.svg" alt="strictor check flagging a skipped test, an always-true assertion, @ts-ignore, as any, empty catch blocks and placeholder comments" width="100%"></p>

| Rule | Catches |
|---|---|
| `no-skipped-tests` | `it.skip`, `test.only`, `xit`, `@pytest.mark.skip`, `t.Skip` |
| `no-trivial-assertions` | `expect(true).toBe(true)`, `assert True` |
| `no-placeholder-code` | `// ... rest of the code stays the same`, `TODO: implement`, `throw new Error("Not implemented")` |
| `no-swallowed-errors` | `catch (e) {}`, `except Exception: pass`, `.catch(() => {})` |
| `no-silenced-type-errors` | `@ts-ignore`, `@ts-nocheck` |
| `no-any` (warn) | `as any`, `: any` |
| `no-disabled-checks` (warn) | `eslint-disable`, `# type: ignore`, `# noqa` |
| `no-debug-leftovers` (warn) | `console.log`, `debugger;`, `breakpoint()` |

With the hooks installed, the agent sees these right after the edit that introduced them, and usually fixes them before you look.

### 2. Agents editing files they shouldn't

Some files should never be changed by an agent: migrations that already ran in production, CI workflows, generated code. The `boundaries` pack locks them. The agent can read them and create new files next to them, but edits are denied:

<p align="center"><img src="docs/assets/term-lock.svg" alt="The agent's edit of a committed migration is denied with the reason" width="100%"></p>

Lock your own paths by copying one of the rules and changing `scope`, for example `scope = ['src/payments/legacy/**', 'package-lock.json']`. With `severity = 'error'`, commits that change a locked file are blocked for everyone. With `warn`, only agents are stopped.

### 3. Your team's rules, which the agent forgot 40 steps ago

Rules in `CLAUDE.md` are loaded as context, and agents lose track of them in long sessions. Put the ones that matter in Strictor too:

```bash
strictor add "Never query the database in billing code without a tenant_id filter" --scope "src/billing/**"
```

With `ANTHROPIC_API_KEY` set, a model drafts the regex and examples, and Strictor tests the regex on the examples before you save it. Without a key, pass the regex yourself with `--pattern`. This is what the agent reads after an edit that breaks the rule ([`examples/saas-api`](examples/saas-api)):

<p align="center"><img src="docs/assets/term-agent.svg" alt="Hook output telling the agent which rule it broke, on which line, and how to fix it" width="100%"></p>

Rules that suit this: tenant or auth checks, "routes must go through the service layer", "no direct `fetch` outside `src/api/`", "every handler file must call `requireAuth`".

### 4. Agents switching the checks off

Built in, nothing to configure. The hooks deny agent edits to `.strictor/`, `.claude/settings.json` and `.git/hooks/`, and deny `git commit --no-verify`, `git commit -n` and `core.hooksPath` overrides.

### 5. Reviewing pull requests from agents

Background agents, Codex, Cursor and teammates' agents don't run your Claude Code hooks, but their pull requests still go through CI:

```yaml
- uses: actions/checkout@v4
  with: { fetch-depth: 0 }
- run: pip install git+https://github.com/kuma0177/strictor.git
- run: strictor check --base origin/main --format github
```

`--base` checks only the files the PR changed, plus any locked files it touched. Violations appear as annotations on the diff.

### 6. Poisoned agent config in a repo

Hooks, MCP servers and skills in a repo run or instruct your agent when you open it. `strictor scan-agents` lists them and flags things like `curl … | sh` in a hook, a skill telling the agent to read `~/.aws/credentials` or hide something from you, and unpinned MCP packages. See [docs/REFERENCE.md](docs/REFERENCE.md#scanning-agent-configuration).

## How it works

<p align="center"><img src="docs/assets/layers.svg" alt="Where the checks run: after each edit, before the agent finishes, on protected files, on commit, and in CI" width="100%"></p>

`strictor install` adds four Claude Code hooks and a git pre-commit hook. After an edit, the edited file is checked and violations are returned to the agent. Before the agent ends its turn, all changed files are checked and the agent continues if a blocking rule fails. Edits to locked and protected files are denied. The git hook checks the staged version of each file. CI is the one layer that doesn't run on the developer's machine.

## Try the demos

```bash
git clone https://github.com/kuma0177/strictor.git
cd strictor/examples/agent-session && strictor check   # agent shortcuts
cd ../saas-api && strictor check                       # team-specific rules
```

## More

- [docs/REFERENCE.md](docs/REFERENCE.md): rule format, all commands, hooks, CI, the security scan, limitations
- [docs/MVP_PLAN.md](docs/MVP_PLAN.md): what's done and what's next

MIT licensed.
