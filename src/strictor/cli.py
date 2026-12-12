"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from strictor import __version__, engine, events, hooks, scan
from strictor.packs import PACKS, pack_rules, pack_text
from strictor.paths import (STRICTOR_DIR, all_files, changed_files, content_at, files_changed_since, find_root,
                            has_head, in_scope, is_git_repo, merge_base, modified_existing, rules_dir,
                            staged_content, staged_files, to_rel)
from strictor.rules import Rule, RuleError, from_dict, load_rules, save_rule, slugify, to_toml
from strictor.ui import color, err, fail, ok, out, table, warn



# ---------- helpers ----------


def _root() -> Path:
    return find_root()


def _load(root: Path, quiet: bool = False) -> list[Rule]:
    rules, problems = load_rules(root)
    for p in problems:
        err(f"{color('!', 'yellow', stream=sys.stderr)} skipped rule file {p}")
    if not rules and not quiet and not rules_dir(root).is_dir():
        err("No .strictor/ folder here. Run `strictor init` first.")
    return rules


def _print_violations(violations: list[engine.Violation], rules: list[Rule], nfiles: int, elapsed: float) -> None:
    by_file: dict[str, list[engine.Violation]] = {}
    for v in violations:
        by_file.setdefault(v.path, []).append(v)
    for path, items in by_file.items():
        out()
        out(color(path, "bold", "cyan"))
        for v in items:
            sev = color("error", "red") if v.rule.blocks else color("warn ", "yellow")
            loc = f"{v.line}:{v.col}".ljust(7)
            out(f"  {color(loc, 'gray')} {sev}  {color(v.rule.id, 'magenta')}  {v.rule.message or v.rule.rule}")
            out(f"  {' ' * 7} {color('│', 'gray')} {color(v.snippet[:110], 'dim')}")
    out()
    blocking = sum(1 for v in violations if v.rule.blocks)
    timing = color(f"({len(rules)} rules · {nfiles} files · {elapsed * 1000:.0f} ms)", "gray")
    if not violations:
        ok(f"No violations {timing}")
    elif blocking:
        fail(f"{len(violations)} violation(s), {blocking} blocking, in {len(by_file)} file(s) {timing}")
    else:
        warn(f"{len(violations)} warning(s) in {len(by_file)} file(s), nothing blocking {timing}")


# ---------- commands ----------


def cmd_init(args) -> int:
    root = Path.cwd()
    folder = rules_dir(root)
    created = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    starter = folder / "no-hardcoded-secrets.toml"
    if not starter.exists() and not args.empty:
        starter.write_text(pack_text("secrets", "no-hardcoded-secrets"), encoding="utf-8")
    out(f"{color('strictor', 'bold')} {'initialized' if created else 'already set up'} in {root}")
    out(f"  {STRICTOR_DIR}/rules/ holds one TOML file per rule. Commit it.")
    out()
    out("Next:")
    out(f"  {color('strictor add --pack agent-shortcuts', 'cyan')}   ready-made rules (see `strictor packs`)")
    out(f"  {color('strictor add', 'cyan')} \"Never query the db without tenant_id\" --scope 'src/**'")
    out(f"  {color('strictor check', 'cyan')}")
    return 0


def cmd_packs(args) -> int:
    for name, desc in PACKS.items():
        out(f"{color(name, 'bold', 'cyan')}  {desc}")
        for r in pack_rules(name):
            kind = "lock " if r.is_lock else r.severity.ljust(5)
            out(f"    {color(kind, 'gray')}  {r.id.ljust(26)} {color(r.rule, 'gray')}")
        out()
    out(f"Add one with {color('strictor add --pack NAME', 'cyan')}. The rules are copied into .strictor/rules/; edit them freely.")
    return 0


def _add_pack(root: Path, name: str, force: bool) -> int:
    if name not in PACKS:
        fail(f"no pack named '{name}'. Available: {', '.join(PACKS)}")
        return 2
    folder = rules_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    files = all_files(root)
    added = 0
    for rule in pack_rules(name):
        dest = folder / f"{rule.id}.toml"
        if dest.exists() and not force:
            out(f"  {color('skip', 'gray')}   {rule.id} (already in .strictor/rules/)")
            continue
        dest.write_text(pack_text(name, rule.id), encoding="utf-8")
        n = sum(1 for f in files if in_scope(f, rule.scope, rule.exclude))
        kind = "lock" if rule.is_lock else rule.severity
        out(f"  {color('added', 'green')}  {rule.id.ljust(26)} {color(f'{kind}, {n} file(s) in scope', 'gray')}")
        added += 1
    ok(f"Added {added} rule(s) from '{name}'. Run `strictor check` to see what they find.")
    return 0


def cmd_add(args) -> int:
    root = _root()
    if args.pack:
        return _add_pack(root, args.pack, args.force)
    if not args.rule:
        fail("give a rule in quotes, or --pack NAME (see `strictor packs`)")
        return 2
    scope = args.scope or None
    if args.pattern or args.require:
        try:
            rule = from_dict({
                "id": args.id or slugify(args.rule),
                "rule": args.rule,
                "scope": scope or ["**"],
                "exclude": args.exclude or [],
                "message": args.message or "",
                "severity": args.severity,
                "check": {"engine": args.engine, "language": args.lang or "", "pattern": args.pattern or "",
                          "unless": args.unless or "", "window": args.window, "require": args.require or ""},
                "examples": {"fail": args.fail or [], "pass": args.passes or []},
            })
        except RuleError as exc:
            fail(str(exc))
            return 2
        problems = [f"{r.kind} example {r.example!r}" for r in engine.run_examples(rule) if not r.ok]
    else:
        from strictor.compiler import CompileError, compile_rule
        out("Asking the model to draft a check. It is only used now; the saved rule runs without it.")
        try:
            rule, problems = compile_rule(args.rule, root, scope, args.severity, send_context=not args.no_context)
        except CompileError as exc:
            fail(str(exc))
            return 2
        if args.id:
            rule.id = args.id

    if (rules_dir(root) / f"{rule.id}.toml").exists() and not args.force:
        fail(f"rule '{rule.id}' already exists. Use --id to pick another name or --force to overwrite.")
        return 2

    out()
    out(color(f"# .strictor/rules/{rule.id}.toml", "gray"))
    out(to_toml(rule))
    _print_example_results(rule)
    matched = [f for f in all_files(root) if in_scope(f, rule.scope, rule.exclude)]
    out(f"Scope matches {len(matched)} file(s) right now.")
    if problems:
        warn("Some examples did not behave as expected; review the check before relying on it.")
    if args.dry_run:
        out(color("Dry run: nothing saved.", "gray"))
        return 1 if problems else 0
    if not args.yes and sys.stdin.isatty():
        answer = input("Save this rule? [Y/n] ").strip().lower()
        if answer not in ("", "y", "yes"):
            out("Not saved.")
            return 1
    path = save_rule(root, rule)
    ok(f"Saved {to_rel(root, str(path))}")
    if matched:
        found = engine.check_files([rule], root, matched)
        if found:
            warn(f"It already flags {len(found)} place(s) in your code. Run `strictor check` to see them.")
    return 0


def _print_example_results(rule: Rule) -> bool:
    results = engine.run_examples(rule)
    if not results:
        warn(f"{rule.id}: no examples. Add [examples] fail/pass so `strictor test` can prove the check.")
        return True
    all_ok = True
    for r in results:
        label = "flags  " if r.kind == "fail" else "allows "
        mark = color("✓", "green") if r.ok else color("✗", "red")
        all_ok &= r.ok
        out(f"  {mark} {label} {color(r.example[:90], 'dim')}")
    return all_ok


def cmd_check(args) -> int:
    root = _root()
    rules = _load(root)
    if args.rule:
        rules = [r for r in rules if r.id in args.rule]
    start = time.perf_counter()
    reader = None
    old_ref: str | None = None  # compare with this version and report only new violations
    modified: list[tuple[str, str]] = []
    if args.staged:
        files = staged_files(root)
        def reader(rel: str) -> str:
            return staged_content(root, rel) or ""
        modified = modified_existing(root, "staged")
        old_ref = "HEAD" if has_head(root) else None
    elif args.changed:
        files = changed_files(root)
        modified = modified_existing(root, "changed")
        old_ref = "HEAD" if has_head(root) else None
    elif args.base:
        files = files_changed_since(root, args.base)
        if files is None:
            fail(f"git could not compare with '{args.base}'. In CI, fetch full history (actions/checkout: fetch-depth: 0).")
            return 2
        modified = modified_existing(root, "base", args.base)
        old_ref = merge_base(root, args.base)
    elif args.paths:
        files = []
        for p in args.paths:
            rel = to_rel(root, p)
            target = root / rel
            if target.is_dir():
                prefix = "" if rel in (".", "") else rel.rstrip("/") + "/"
                files += [f for f in all_files(root) if f.startswith(prefix)]
            elif target.is_file():
                files.append(rel)
    else:
        files = all_files(root)
    try:
        violations = engine.check_files(rules, root, files, reader)
        incremental = bool(args.staged or args.changed or args.base)
        if incremental and not args.all:
            ref = old_ref
            violations = engine.only_new(violations, rules,
                                         (lambda rel: content_at(root, ref, rel)) if ref else (lambda rel: None))
    except engine.EngineUnavailable as exc:
        fail(str(exc))
        return 2
    violations += engine.check_locked(rules, modified)
    elapsed = time.perf_counter() - start
    blocking = any(v.rule.blocks for v in violations)

    if args.format == "json":
        print(json.dumps({"violations": [v.to_dict() for v in violations], "files": len(files),
                          "rules": len(rules), "blocking": blocking}, indent=2))
    elif args.format == "github":
        for v in violations:
            level = "error" if v.rule.blocks else "warning"
            msg = (v.rule.message or v.rule.rule).replace("\n", " ")
            print(f"::{level} file={v.path},line={v.line},col={v.col},title=strictor {v.rule.id}::{msg}")
        _print_violations(violations, rules, len(files), elapsed)
    else:
        if args.staged and blocking:
            out(color("strictor: commit blocked by new rule violations in staged changes", "bold"))
            events.log(root, "commit-blocked", [{"rule": v.rule.id, "path": v.path, "line": v.line}
                                                for v in violations if v.rule.blocks])
        _print_violations(violations, rules, len(files), elapsed)
        if not incremental and violations:
            out(color("This shows every problem in the repo. Hooks, commits and `--changed`/`--base` only report "
                      "problems a change introduces.", "gray"))
        if args.staged and blocking:
            if any(v.rule.is_lock and v.rule.blocks for v in violations):
                out(color("Locked files: undo with `git restore --staged --worktree <file>`. If the change is "
                          "intended, ask the rule's owner; the rule is in .strictor/rules/.", "gray"))
            if any(not v.rule.is_lock and v.rule.blocks for v in violations):
                out(color("Fix them and commit again. A rule is wrong? Edit it in .strictor/rules/ "
                          "or add `strictor-ignore: <rule-id>` on the line, with a reason.", "gray"))
    return 1 if blocking else 0


def cmd_test(args) -> int:
    root = _root()
    rules = _load(root)
    if not rules:
        return 0 if rules_dir(root).is_dir() else 2
    failed = 0
    for rule in rules:
        out(f"{color(rule.id, 'bold')}  {color(rule.rule, 'gray')}")
        if rule.is_lock:
            out(f"  {color('lock rule: nothing to test', 'gray')}")
            out()
            continue
        try:
            if not _print_example_results(rule):
                failed += 1
        except engine.EngineUnavailable as exc:
            warn(str(exc))
        out()
    if failed:
        fail(f"{failed} of {len(rules)} rule(s) failed their own examples")
        return 1
    ok(f"All {len(rules)} rule(s) pass their examples")
    return 0


def cmd_list(args) -> int:
    root = _root()
    rules = _load(root)
    if not rules:
        return 0
    files = all_files(root)
    rows = []
    for r in rules:
        n = sum(1 for f in files if in_scope(f, r.scope, r.exclude))
        status = r.status if n else f"{r.status} (no files)"
        rows.append([r.id, r.severity, status, ", ".join(r.scope), str(n)])
    out(table(rows, ["rule", "severity", "status", "scope", "files"]))
    return 0


def cmd_stale(args) -> int:
    root = _root()
    rules = _load(root)
    files = all_files(root)
    stale = [r for r in rules if r.status != "off" and not any(in_scope(f, r.scope, r.exclude) for f in files)]
    if not stale:
        ok(f"All {len(rules)} rule(s) still match files in the repo")
        return 0
    for r in stale:
        warn(f"{r.id}: scope {', '.join(r.scope)} matches no files (code moved or was deleted?)")
        if args.mark and r.path:
            r.status = "needs_review"
            r.path.write_text(to_toml(r), encoding="utf-8")
    if args.mark:
        out(f"Marked {len(stale)} rule(s) as needs_review.")
    else:
        out(color("Run `strictor stale --mark` to flag them as needs_review.", "gray"))
    return 1


def cmd_install(args) -> int:
    root = _root()
    if not rules_dir(root).is_dir() and not args.remove:
        cmd_init(argparse.Namespace(empty=False))
        out()
    verb = "Removed" if args.remove else "Installed"
    if not args.no_claude:
        path = hooks.install_claude(root, args.command, remove=args.remove)
        ok(f"{verb} Claude Code hooks in {to_rel(root, str(path))}")
        if not args.remove:
            out(color("    after each edit: checks the file and tells the agent what to fix", "gray"))
            out(color("    before finishing: re-checks every changed file", "gray"))
            out(color("    always: blocks edits to .strictor/ and hook settings, and --no-verify", "gray"))
    if not args.no_git:
        if not is_git_repo(root):
            warn("Not a git repository: skipped the pre-commit gate")
        else:
            path, status = hooks.install_git(root, args.command, remove=args.remove)
            if status == "installed":
                ok(f"Installed git pre-commit gate ({to_rel(root, str(path))})")
            elif status == "removed":
                ok("Removed git pre-commit gate")
            elif status == "exists-foreign":
                warn(f"{path} already exists and isn't Strictor's. Add this line to it:\n    {args.command} check --staged")
    if not args.remove:
        out()
        out(f"Also run {color('strictor check --format github', 'cyan')} in CI. Local hooks can be skipped; CI can't.")
    return 0


def cmd_scan_agents(args) -> int:
    root = _root()
    inventory, findings = scan.scan(root, all_files(root))
    threshold = scan.SEVERITY_ORDER[args.fail_on] if args.fail_on != "never" else 99
    failing = [f for f in findings if scan.SEVERITY_ORDER[f.severity] >= threshold]
    if args.format == "json":
        print(json.dumps({"agent_files": inventory, "findings": [f.to_dict() for f in findings]}, indent=2))
        return 1 if failing else 0
    if args.format == "github":
        for f in findings:
            level = "error" if f in failing else "warning"
            print(f"::{level} file={f.path},line={f.line},title=strictor agent config::{f.finding}")
    out(f"{color('Agent configuration', 'bold')}  {len(inventory)} file(s): settings, hooks, skills, MCP servers, rule files")
    for rel in inventory:
        out(color(f"  {rel}", "gray"))
    out()
    if not findings:
        ok("No risky agent configuration found")
        return 0
    sev_color = {"high": "red", "medium": "yellow", "low": "gray"}
    for f in findings:
        out(f"  {color(f.severity.ljust(6), sev_color[f.severity])}  {color(f'{f.path}:{f.line}', 'cyan')}  {f.finding}")
        if f.evidence:
            out(f"          {color('│ ' + f.evidence[:110], 'dim')}")
    out()
    counts = {s: sum(1 for f in findings if f.severity == s) for s in ("high", "medium", "low")}
    summary = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
    (fail if failing else warn)(f"{len(findings)} finding(s): {summary}")
    return 1 if failing else 0


def cmd_hook(args) -> int:
    handler = {"pre-tool": hooks.hook_pre_tool, "post-edit": hooks.hook_post_edit, "stop": hooks.hook_stop}[args.event]
    try:
        return handler()
    except Exception as exc:  # a broken hook must never wedge the agent
        print(f"strictor hook {args.event} failed: {exc}", file=sys.stderr)
        return 0


# ---------- parser ----------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="strictor",
        description="Check code against your team's rules, in Claude Code hooks, git and CI.",
    )
    p.add_argument("--version", action="version", version=f"strictor {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")

    s = sub.add_parser("init", help="create .strictor/ with a starter rule")
    s.add_argument("--empty", action="store_true", help="don't add the starter rule")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("packs", help="list the ready-made rule packs")
    s.set_defaults(func=cmd_packs)

    s = sub.add_parser("add", help="add a rule pack, or a rule in plain English or with your own regex")
    s.add_argument("rule", nargs="?", help='the rule in plain English, e.g. "Never query the db without tenant_id"')
    s.add_argument("--pack", help="add every rule from a ready-made pack (see `strictor packs`)")
    s.add_argument("--scope", action="append", help="glob of files the rule covers (repeatable)")
    s.add_argument("--exclude", action="append", help="glob to leave out (repeatable)")
    s.add_argument("--pattern", help="regex for code that breaks the rule (skips the model)")
    s.add_argument("--unless", help="regex that makes a match OK if found within --window lines")
    s.add_argument("--window", type=int, default=0, help="lines around a match to search for --unless")
    s.add_argument("--require", help="regex for code that must exist in every file in scope")
    s.add_argument("--engine", choices=["regex", "ast-grep"], default="regex")
    s.add_argument("--lang", help="language for ast-grep rules, e.g. typescript")
    s.add_argument("--message", help="how to fix a violation, shown to developers and agents")
    s.add_argument("--fail", action="append", help="example code the rule must flag (repeatable)")
    s.add_argument("--pass", dest="passes", action="append", help="example code the rule must allow (repeatable)")
    s.add_argument("--severity", choices=["error", "warn"], default="error")
    s.add_argument("--id", help="rule id (default: made from the rule text)")
    s.add_argument("--yes", "-y", action="store_true", help="save without asking")
    s.add_argument("--dry-run", action="store_true", help="show the rule without saving it")
    s.add_argument("--force", action="store_true", help="overwrite a rule with the same id")
    s.add_argument("--no-context", action="store_true", help="don't send file names or code samples to the model")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("check", help="check files against the rules (exit 1 on blocking violations)")
    s.add_argument("paths", nargs="*", help="files or folders (default: whole repo)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true", help="check staged changes (used by the pre-commit gate)")
    g.add_argument("--changed", action="store_true", help="check files changed since the last commit")
    g.add_argument("--base", metavar="REF", help="check files changed since REF, e.g. origin/main (for pull requests)")
    s.add_argument("--all", action="store_true",
                   help="with --staged/--changed/--base, also report problems that were already there")
    s.add_argument("--rule", action="append", help="only this rule id (repeatable)")
    s.add_argument("--format", choices=["text", "json", "github"], default="text")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("test", help="prove every rule against its own pass/fail examples")
    s.set_defaults(func=cmd_test)

    s = sub.add_parser("list", help="list rules and how many files each covers")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("stale", help="find rules whose files no longer exist")
    s.add_argument("--mark", action="store_true", help="set their status to needs_review")
    s.set_defaults(func=cmd_stale)

    s = sub.add_parser("install", help="wire Strictor into Claude Code and the git pre-commit hook")
    s.add_argument("--no-claude", action="store_true", help="skip Claude Code hooks")
    s.add_argument("--no-git", action="store_true", help="skip the git pre-commit gate")
    s.add_argument("--remove", action="store_true", help="uninstall the hooks")
    s.add_argument("--command", default="strictor", help="how hooks call strictor (default: strictor)")
    s.set_defaults(func=cmd_install)

    s = sub.add_parser("scan-agents", help="security pack: flag risky agent settings, hooks, skills and MCP configs")
    s.add_argument("--fail-on", choices=["high", "medium", "low", "never"], default="high")
    s.add_argument("--format", choices=["text", "json", "github"], default="text")
    s.set_defaults(func=cmd_scan_agents)

    from strictor import commands

    s = sub.add_parser("demo", help="see Strictor catch an agent's shortcuts in a throwaway repo")
    s.add_argument("--dir", help="where to create the demo repo (default: a temp folder)")
    s.set_defaults(func=commands.cmd_demo)

    s = sub.add_parser("import", help="turn CLAUDE.md / AGENTS.md / Cursor rules into Strictor rules")
    s.add_argument("files", nargs="*", help="instruction files (default: find them)")
    s.add_argument("--add", action="store_true", help="add matching pack rules and draft custom checks")
    s.add_argument("--yes", "-y", action="store_true", help="with --add, save drafted checks without asking")
    s.set_defaults(func=commands.cmd_import)

    s = sub.add_parser("doctor", help="check that Strictor is set up correctly")
    s.set_defaults(func=commands.cmd_doctor)

    s = sub.add_parser("explain", help="show what a rule checks, where, and its examples")
    s.add_argument("rule_id")
    s.set_defaults(func=commands.cmd_explain)

    s = sub.add_parser("report", help="what Strictor caught recently")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--format", choices=["text", "json"], default="text")
    s.set_defaults(func=commands.cmd_report)

    s = sub.add_parser("hook", help="(internal) called by Claude Code hooks")
    s.add_argument("event", choices=["pre-tool", "post-edit", "stop"])
    s.set_defaults(func=cmd_hook)
    sub._choices_actions = [a for a in sub._choices_actions if a.dest != "hook"]  # keep it out of --help
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:  # output piped into `head` and the like
        import os
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except RuleError as exc:
        fail(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
