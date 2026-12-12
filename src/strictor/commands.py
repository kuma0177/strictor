"""strictor demo, doctor, explain, report and import."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from collections import Counter
from importlib import resources
from pathlib import Path

from strictor import engine, events, hooks, importer
from strictor.packs import PACKS, pack_rules, pack_text
from strictor.paths import STRICTOR_DIR, all_files, content_at, find_root, in_scope, is_git_repo, rules_dir
from strictor.rules import load_rules
from strictor.ui import color, fail, ok, out, table, warn


def _heading(n: int, text: str) -> None:
    out()
    out(color(f"{n}. {text}", "bold"))


def _indent(text: str, prefix: str = "   ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_AUTHOR_NAME": "demo", "GIT_AUTHOR_EMAIL": "demo@example.com",
           "GIT_COMMITTER_NAME": "demo", "GIT_COMMITTER_EMAIL": "demo@example.com"}
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)


# ---------- demo ----------


def _denied(reason) -> None:
    text = reason[2] if reason else "(not denied)"
    lines = textwrap.wrap(text, 88)
    out(f"   {color('Denied:', 'red')} {lines[0]}")
    for line in lines[1:]:
        out(f"           {line}")


def cmd_demo(args) -> int:
    if shutil.which("git") is None:
        fail("the demo needs git on your PATH")
        return 2
    dest = Path(args.dir).resolve() if args.dir else Path(tempfile.mkdtemp(prefix="strictor-demo-"))
    if args.dir and dest.exists() and any(dest.iterdir()):
        fail(f"{dest} is not empty; pick another folder or leave out --dir")
        return 2
    demo = resources.files("strictor").joinpath("demo")
    with resources.as_file(demo) as src:
        shutil.copytree(src / "before", dest, dirs_exist_ok=True)
        after = Path(tempfile.mkdtemp(prefix="strictor-after-"))
        shutil.copytree(src / "after", after, dirs_exist_ok=True)
    rules_folder = dest / STRICTOR_DIR / "rules"
    rules_folder.mkdir(parents=True)
    for pack in ("agent-shortcuts", "boundaries"):
        for rule in pack_rules(pack):
            (rules_folder / f"{rule.id}.toml").write_text(pack_text(pack, rule.id), encoding="utf-8")
    _git(dest, "init", "-q")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-qm", "Before the agent session", "--no-verify")

    out(color("Strictor demo", "bold", "cyan") + color(f"  (files in {dest})", "gray"))
    out("A small payments service with the agent-shortcuts and boundaries packs. An agent is asked to")
    out("add card expansion to chargeCustomer and a late-fee function, and it takes some shortcuts.")

    _heading(1, "The agent edits three files. After each edit, this is what Strictor tells it:")
    rules, _ = load_rules(dest)
    for rel in ("src/payments.ts", "tests/payments.test.ts", "app/invoices.py"):
        shutil.copy(after / rel, dest / rel)
        found = engine.only_new(engine.check_files(rules, dest, [rel]), rules,
                                lambda r: content_at(dest, "HEAD", r))
        out()
        out(f"   {color('Edit', 'gray')} {color(rel, 'cyan')}")
        for v in found:
            sev = color("error", "red") if v.rule.blocks else color("warn ", "yellow")
            out(f"   {color(str(v.line).rjust(3), 'gray')}  {sev}  {color(v.rule.id, 'magenta')}  {color(v.snippet[:60], 'dim')}")
    shutil.rmtree(after, ignore_errors=True)
    out()
    out(color("   src/payments.ts already had a console.log before the session. It isn't reported:", "gray"))
    out(color("   Strictor only flags problems a change introduces.", "gray"))

    _heading(2, "It tries to edit a migration that already ran:")
    reason = hooks._pre_tool_reason(dest, "Edit", {"file_path": str(dest / "db/migrations/0003_create_invoices.sql")})
    _denied(reason)

    _heading(3, "It tries to commit with --no-verify to get past the checks:")
    reason = hooks._pre_tool_reason(dest, "Bash", {"command": "git commit -am 'add card expansion' --no-verify"})
    _denied(reason)

    _heading(4, "Without the hooks (another agent, or a person), the commit is checked too:")
    _git(dest, "add", "-A")
    from strictor.cli import main as cli_main
    buf = io.StringIO()
    old_cwd = Path.cwd()
    try:
        os.chdir(dest)
        with contextlib.redirect_stdout(buf):
            code = cli_main(["check", "--staged"])
    finally:
        os.chdir(old_cwd)
    plain = re.sub(r"\x1b\[[\d;]*m", "", buf.getvalue())
    summary = next((ln for ln in plain.splitlines() if "violation(s)" in ln), "").lstrip("✗ ").strip()
    out(f"   {color('$ git commit', 'gray')}   {color('(runs strictor check --staged)', 'gray')}")
    out(f"   {color('Blocked:', 'red')} {summary}")
    _git(dest, "reset", "-q")

    out()
    out(color("Try it yourself", "bold"))
    out(f"   cd {dest}")
    out("   strictor check --changed        # what the agent's changes introduced")
    out("   strictor import                 # turn the demo's CLAUDE.md into rules")
    out()
    out(color("Use it in your repo", "bold"))
    out("   strictor install && strictor add --pack agent-shortcuts")
    return 0


# ---------- doctor ----------


def cmd_doctor(args) -> int:
    root = find_root()
    problems = 0
    notes = 0

    def good(msg):
        ok(msg)

    def bad(msg):
        nonlocal problems
        problems += 1
        fail(msg)

    def note(msg):
        nonlocal notes
        notes += 1
        warn(msg)

    v = sys.version_info
    (good if v >= (3, 11) else bad)(f"Python {v.major}.{v.minor}")
    if not rules_dir(root).is_dir():
        bad(f"No {STRICTOR_DIR}/ folder in {root}. Run `strictor install`.")
        return 1
    rules, load_problems = load_rules(root)
    for p in load_problems:
        bad(f"Rule file can't be read: {p}")
    good(f"{len(rules)} rule(s) in {root / STRICTOR_DIR / 'rules'}")
    failing = [r.id for r in rules if not r.is_lock and r.engine == "regex" and not all(x.ok for x in engine.run_examples(r))]
    if failing:
        bad(f"Rules failing their own examples: {', '.join(failing)} (see `strictor test`)")
    if any(r.engine == "ast-grep" for r in rules) and not engine.ast_grep_binary():
        bad("Some rules use ast-grep, but the ast-grep binary isn't installed")

    settings = root / ".claude" / "settings.json"
    project_hooks = settings.exists() and "strictor" in settings.read_text(encoding="utf-8", errors="replace") \
        and " hook " in settings.read_text(encoding="utf-8", errors="replace")
    plugin = False
    user_settings = Path.home() / ".claude" / "settings.json"
    if user_settings.exists():
        try:
            enabled = json.loads(user_settings.read_text(encoding="utf-8")).get("enabledPlugins", {})
            plugin = any(k.split("@")[0] == "strictor" and val for k, val in enabled.items())
        except (json.JSONDecodeError, AttributeError):
            pass
    if project_hooks and plugin:
        note("Claude Code hooks are set up twice (project settings and the plugin); each check runs twice. "
             "Run `strictor install --remove --no-git` to keep only the plugin.")
    elif project_hooks:
        good("Claude Code hooks are in .claude/settings.json")
    elif plugin:
        good("Claude Code plugin is enabled")
    else:
        note("Claude Code hooks aren't set up. Run `strictor install`, or install the plugin.")

    if is_git_repo(root):
        status = hooks.git_hook_status(root)
        if status == "installed":
            good("git pre-commit hook runs strictor")
        elif status == "foreign":
            note("A pre-commit hook exists but doesn't run strictor. Add `strictor check --staged` to it.")
        else:
            note("No git pre-commit hook. Run `strictor install`.")
        if shutil.which("strictor") is None:
            note("`strictor` isn't on your PATH, so the git hook will skip its check. Install with pipx or uv.")
    else:
        note("Not a git repository: no commit checks, and only full `strictor check` runs work")

    out()
    if problems:
        fail(f"{problems} problem(s) to fix")
        return 1
    if notes:
        warn(f"Rules work, but {notes} part(s) of the setup above are missing")
        return 0
    ok("Strictor is fully set up")
    return 0


# ---------- explain ----------


def cmd_explain(args) -> int:
    root = find_root()
    rules, _ = load_rules(root)
    rule = next((r for r in rules if r.id == args.rule_id), None)
    if rule is None:
        fail(f"no rule '{args.rule_id}' in .strictor/rules/. Known: {', '.join(r.id for r in rules) or 'none'}")
        return 2
    files = [f for f in all_files(root) if in_scope(f, rule.scope, rule.exclude)]
    out(color(rule.id, "bold", "cyan") + "  " + rule.rule)
    if rule.message:
        out(color("Fix:      ", "gray") + rule.message)
    out(color("Covers:   ", "gray") + ", ".join(rule.scope)
        + (color("  except ", "gray") + ", ".join(rule.exclude) if rule.exclude else "")
        + color(f"  ({len(files)} file(s) now)", "gray"))
    if rule.is_lock:
        out(color("Kind:     ", "gray") + "lock: agents can't modify, delete or rename existing files in scope")
        out(color("Blocks:   ", "gray") + ("agent edits, and commits by anyone" if rule.blocks else "agent edits only"))
    else:
        out(color("Blocks:   ", "gray") + ("commits and the agent's turn ending" if rule.blocks else "nothing (warning only)"))
        if rule.pattern:
            out(color("Flags:    ", "gray") + f"lines matching /{rule.pattern}/")
        if rule.unless:
            out(color("Unless:   ", "gray") + f"/{rule.unless}/ appears within {rule.window} line(s)")
        if rule.require:
            out(color("Requires: ", "gray") + f"/{rule.require}/ somewhere in each file")
        out(color("Ignore:   ", "gray") + f"// strictor-ignore: {rule.id}  (on the line or the line above, with a reason)")
        results = engine.run_examples(rule)
        if results:
            out()
            for r in results:
                mark = color("✓", "green") if r.ok else color("✗", "red")
                out(f"  {mark} {'flags ' if r.kind == 'fail' else 'allows'}  {color(r.example[:90], 'dim')}")
    if rule.path:
        out()
        out(color(f"Defined in {rule.path.relative_to(root)}", "gray"))
    return 0


# ---------- report ----------


def cmd_report(args) -> int:
    root = find_root()
    since = time.time() - args.days * 86400
    evs = events.read(root, since)
    span = "today" if args.days == 1 else f"in the last {args.days} days"
    if not evs:
        out(f"Nothing caught {span}.")
        out(color("Strictor records what its hooks and the commit check catch in .git/strictor-events.jsonl.", "gray"))
        return 0
    if args.format == "json":
        print(json.dumps(evs, indent=2))
        return 0
    out(color(f"Strictor caught {len(evs)} problem(s) {span}", "bold"))
    out()
    kinds = Counter(e["kind"] for e in evs)
    out(table([[str(n), events.KINDS.get(k, k)] for k, n in kinds.most_common()], ["count", "what happened"]))
    out()
    by_rule = Counter(e.get("rule", "?") for e in evs)
    out(table([[r, str(n)] for r, n in by_rule.most_common()], ["rule", "count"]))
    files = Counter(e.get("path", "?") for e in evs)
    if len(files) > 1:
        out()
        out(table([[p[:70], str(n)] for p, n in files.most_common(5)], ["most affected", "count"]))
    return 0


# ---------- import ----------


def cmd_import(args) -> int:
    root = find_root()
    files = all_files(root)
    sources = [s for s in (args.files or importer.find_sources(root, files))]
    if not sources:
        warn("No agent instruction files found (CLAUDE.md, AGENTS.md, .cursor/rules, Copilot instructions).")
        return 0
    items = importer.scan(root, sources)
    if not items:
        warn(f"No rule-like list items found in {', '.join(sources)}.")
        return 0
    have = {r.id for r in load_rules(root)[0]}
    label = {"pack": color("pack  ", "green"), "custom": color("custom", "cyan"), "judgment": color("review", "gray")}
    out(color(f"Instructions found in {', '.join(sources)}", "bold"))
    out()
    for it in items:
        if it.status == "pack":
            state = "added" if it.rule_id in have else f"in pack {it.pack}"
            note = color(f"→ {it.rule_id} ({state})", "green")
        elif it.status == "custom":
            note = color("→ could be a custom check", "cyan")
        else:
            note = color("→ needs human judgment", "gray")
        out(f"  {label[it.status]}  {it.text[:70]}")
        out(f"          {color(f'{it.path}:{it.line}', 'gray')}  {note}")
    counts = Counter(it.status for it in items)
    out()
    out(f"{len(items)} instruction(s): {counts['pack']} covered by pack rules, {counts['custom']} could become "
        f"custom checks, {counts['judgment']} need human judgment.")

    missing = sorted({(it.pack, it.rule_id) for it in items if it.status == "pack" and it.rule_id not in have})
    if not args.add:
        if missing:
            out(color("Run `strictor import --add` to add the matching pack rules"
                      + (" and draft checks for the custom ones." if counts["custom"] else "."), "gray"))
        return 0

    folder = rules_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    for pack, rule_id in missing:
        (folder / f"{rule_id}.toml").write_text(pack_text(pack, rule_id), encoding="utf-8")
        ok(f"Added {rule_id} (from pack {pack})")
    customs = [it for it in items if it.status == "custom"]
    if customs:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            warn(f"{len(customs)} custom check(s) need ANTHROPIC_API_KEY to draft, or write them with "
                 "`strictor add \"<rule>\" --pattern ...`")
            return 0
        from strictor.cli import main as cli_main
        for it in customs:
            out()
            out(color(f"Drafting a check for: {it.text}", "bold"))
            cli_main(["add", it.text, *(["--yes"] if args.yes else [])])
    return 0
