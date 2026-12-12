<p align="center">
  <img src="docs/assets/hero.svg" alt="Strictor checks code from AI coding agents against your team's rules" width="100%">
</p>

# Strictor

[![CI](https://github.com/kuma0177/strictor/actions/workflows/ci.yml/badge.svg)](https://github.com/kuma0177/strictor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

Coding agents take shortcuts when they're trying to finish a task: they skip the failing test, add `@ts-ignore`, swallow the error, or edit a migration that already ran. Strictor catches these as the agent works. It checks each file after Claude Code edits it and tells the agent what to fix, blocks edits to files you've locked, and runs the same checks at commit time and in CI.

It only reports problems a change introduces, so you can add it to an existing codebase without a wall of old warnings. Rules are small TOML files in your repo; Strictor ships with ready-made packs and can start from the rules already in your `CLAUDE.md`. Checks are regexes, so they run in milliseconds without a network connection.

Pre-alpha (v0.2). Python 3.11+, no dependencies.

## Try it in 10 seconds

```bash
uvx --from git+https://github.com/kuma0177/strictor strictor demo
```

This builds a throwaway repo, replays an agent session that takes shortcuts, and shows what Strictor tells the agent. Nothing is installed and your own files aren't touched.

<p align="center"><img src="docs/assets/term-demo.svg" alt="strictor demo: the agent's shortcuts are reported after each edit, a migration edit and --no-verify are denied, and the commit is blocked" width="100%"></p>

## Install

**As a Claude Code plugin.** In Claude Code:

```
/plugin install strictor --marketplace kuma0177/strictor
/strictor:setup
```

`/strictor:setup` creates the rules folder, reads your `CLAUDE.md`, and asks which packs to add. The plugin's hooks only run in repos that have a `.strictor/` folder, so installing it for all your projects is safe. Claude Code 2.1.275 or later installs it in one step; on older versions, run `/plugin marketplace add kuma0177/strictor` first, then `/plugin install strictor@strictor`.

**As a command-line tool**, which also gives you the git pre-commit check:

```bash
pipx install git+https://github.com/kuma0177/strictor.git     # or: uv tool install git+https://...
cd your-repo
strictor install                       # rules folder, Claude Code hooks, git pre-commit hook
strictor import                        # which of your CLAUDE.md rules Strictor can check
strictor add --pack agent-shortcuts    # ready-made rules (see `strictor packs`)
strictor doctor                        # confirm everything is wired up
```

Commit `.strictor/` (and `.claude/settings.json` if you used `strictor install`) so the rules apply to everyone who clones the repo.

## What it's for

### 1. Agents cheating to make tests pass

When a test fails late in a long task, agents often make the failure go away instead of fixing it. The `agent-shortcuts` pack catches the common versions:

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

### 2. Agents editing files they shouldn't

The `boundaries` pack locks committed migrations, CI workflows and generated code. The agent can read them and add new files next to them, but edits are denied:

<p align="center"><img src="docs/assets/term-lock.svg" alt="The agent's edit of a committed migration is denied with the reason" width="100%"></p>

Lock your own paths by copying one of those rules and changing `scope`, for example `scope = ['src/payments/legacy/**']`. With `severity = 'error'`, commits that change a locked file are blocked for everyone. With `warn`, only agents are stopped.

### 3. Your team's rules, which the agent forgot 40 steps ago

`CLAUDE.md` is loaded as context, and agents lose track of it in long sessions. `strictor import` reads it, matches each instruction to a ready-made rule where one exists, and lists the ones that could become custom checks:

```
$ strictor import
  pack    Never skip or disable a failing test. Fix the code instead.
          CLAUDE.md:4  → no-skipped-tests (in pack agent-shortcuts)
  pack    Never edit a migration after it has been merged. Add a new one.
          CLAUDE.md:6  → lock-migrations (in pack boundaries)
  custom  Route handlers must call `requireAuth`.
          CLAUDE.md:8  → could be a custom check
  review  Keep functions small and readable.
          CLAUDE.md:9  → needs human judgment
```

For custom ones, `strictor add "<rule>" --scope "src/**"` drafts a regex with a model (with `ANTHROPIC_API_KEY` set) and tests it against examples before saving, or you can pass `--pattern` yourself. This is what the agent reads after an edit that breaks one:

<p align="center"><img src="docs/assets/term-agent.svg" alt="Hook output telling the agent which rule it broke, on which line, and how to fix it" width="100%"></p>

### 4. Agents switching the checks off

Built in. The hooks deny agent edits to `.strictor/`, `.claude/settings.json` and `.git/hooks/`, and deny `git commit --no-verify`, `git commit -n` and `core.hooksPath` overrides.

### 5. Pull requests from any agent

Codex, Cursor, background agents and teammates' agents don't run your Claude Code hooks, but their pull requests go through CI:

```yaml
# .github/workflows/strictor.yml
on: pull_request
jobs:
  strictor:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: kuma0177/strictor@v0.2.0
```

The action checks only what the pull request changed (plus any locked files it touched), annotates the diff, and scans the repo's agent configuration.

### 6. Knowing it's working

Strictor records what it catches in `.git/strictor-events.jsonl` (never committed). `strictor report` summarizes it:

```
$ strictor report
Strictor caught 7 problem(s) in the last 7 days

count  what happened
7      commit blocked

rule                     count
no-swallowed-errors      2
no-placeholder-code      2
no-skipped-tests         1
...
```

## How it works

<p align="center"><img src="docs/assets/layers.svg" alt="Where the checks run: after each edit, before the agent finishes, on protected files, on commit, and in CI" width="100%"></p>

After each edit, the edited file is checked and anything new is reported back to the agent. Before the agent ends its turn, every changed file is checked again, and the agent keeps going if a blocking rule fails. Edits to locked and protected files are denied. The git hook checks the staged version of each file, and CI checks the pull request.

"New" means not in the previous version of the file (the last commit, or the pull request's base). Matching is by rule and line content, so moving existing code around doesn't count. `strictor check` with no options shows every problem in the repo; add `--changed` to see only what you've changed.

## Commands

| Command | What it does |
|---|---|
| `strictor demo` | Walk through an agent session in a throwaway repo |
| `strictor install` | Set up `.strictor/`, Claude Code hooks and the git pre-commit hook |
| `strictor import [--add]` | Match `CLAUDE.md` / `AGENTS.md` / Cursor rules to Strictor rules |
| `strictor packs`, `strictor add --pack NAME` | List and add ready-made rule packs |
| `strictor add "<rule>"` | Add one rule, drafted by a model or with `--pattern` |
| `strictor check` | Check the repo; `--changed`, `--staged` and `--base REF` report only new problems |
| `strictor explain RULE` | What a rule checks, where, and its examples |
| `strictor report` | What Strictor caught recently |
| `strictor doctor` | Check the setup |
| `strictor test`, `list`, `stale`, `scan-agents` | Rule maintenance and agent-config scanning |

Full details: [docs/REFERENCE.md](docs/REFERENCE.md).

## Related tools

- [AgentLint](https://github.com/mauhpr/agentlint) has a larger built-in rule set and hooks for more agents (Codex, Cursor, Gemini CLI and others).
- [claude-code-hooks](https://github.com/karanb192/claude-code-hooks) is a marketplace of single-purpose Claude Code hooks, including `protect-tests`.
- [Snyk Agent Scan](https://github.com/snyk/agent-scan) scans MCP servers and skills in depth; `strictor scan-agents` is a quick, repo-only pattern check.
- [Semgrep Guardian](https://docs.semgrep.dev/guardian) scans agent edits for security issues with Semgrep's rules.

Strictor's focus is your team's own rules: starting from `CLAUDE.md`, enforcing the same rule file at edit time, commit time and in CI, and reporting only what a change introduces.

## Development

```bash
git clone https://github.com/kuma0177/strictor.git && cd strictor
pip install -e . pytest
pytest -q
python scripts/render_terminal.py   # regenerate the terminal images in docs/assets/
claude --plugin-dir .               # try the plugin from this checkout
```

## Contributing

The most useful help right now: [report a rule that flagged correct code or missed a shortcut](https://github.com/kuma0177/strictor/issues/new?template=false-positive.yml), [suggest a rule](https://github.com/kuma0177/strictor/issues/new?template=rule-idea.yml), or contribute a pack for your stack. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](ROADMAP.md).

MIT licensed.
