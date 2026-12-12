"""Claude Code hooks and the git pre-commit gate.

  post-edit   Claude Code PostToolUse: check the edited file; exit 2 so the agent sees the violations.
  pre-tool    Claude Code PreToolUse: deny edits to rule and hook files, and commands that skip git hooks.
  stop        Claude Code Stop: check files changed since the last commit, once per turn.
  pre-commit  git: `strictor check --staged`.
"""

from __future__ import annotations

import json
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path

from strictor import engine, events
from strictor.paths import (STRICTOR_DIR, changed_files, content_at, find_root, has_head, modified_existing,
                            skipped, to_rel)
from strictor.rules import load_rules

HOOK_COMMAND_PREFIX = "strictor hook"
GIT_HOOK_MARKER = "# managed-by: strictor"

PROTECTED_GLOBS = (
    re.compile(r"(^|/)\.strictor/"),
    re.compile(r"(^|/)\.claude/settings(\.local)?\.json$"),
    re.compile(r"(^|/)\.git/hooks/"),
)

BYPASS_PATTERNS = (
    (re.compile(r"--no-verify\b"), "skips git hooks (--no-verify)"),
    (re.compile(r"core\.hooksPath"), "redirects git hooks (core.hooksPath)"),
)
# Short commit options that take a value: everything after them in a cluster is that value.
_COMMIT_VALUE_FLAGS = set("mFcCt")


def _commit_skips_hooks(command: str) -> bool:
    """True for `git commit -n`, including clusters like `-anm "msg"`, but not `-n` inside a message."""
    for segment in re.split(r"&&|\|\||;|\|", command):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        if "git" not in tokens or "commit" not in tokens[tokens.index("git"):]:
            continue
        args = tokens[tokens.index("commit", tokens.index("git")) + 1:]
        skip_next = False
        for tok in args:
            if skip_next:
                skip_next = False
                continue
            if tok == "--":
                break
            if tok.startswith("-") and not tok.startswith("--"):
                for i, ch in enumerate(tok[1:]):
                    if ch == "n":
                        return True
                    if ch in _COMMIT_VALUE_FLAGS:
                        skip_next = i == len(tok) - 2  # value is the next token
                        break
    return False
PROTECTED_IN_SHELL = re.compile(r"\.strictor/|\.claude/settings(\.local)?\.json|\.git/hooks")
SHELL_WRITE = re.compile(r"((?<![\d&])>(?!&)|\btee\b|\bsed\s+-i|\brm\b|\bmv\b|\bcp\b|\bchmod\b|\btruncate\b|\bunlink\b|\bln\b)")


def _read_event() -> dict:
    try:
        return json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return {}


def _root_for(event: dict) -> Path:
    cwd = event.get("cwd")
    return find_root(Path(cwd) if cwd else None)


def _format_for_agent(violations: list[engine.Violation], heading: str) -> str:
    lines = [heading]
    for v in violations:
        lines.append(f"- {v.path}:{v.line}  [{v.rule.id}] {v.rule.message or v.rule.rule}")
        lines.append(f"    code: {v.snippet}")
        lines.append(f"    rule: {v.rule.rule}")
    lines.append("Fix these before continuing. Do not edit .strictor/ or disable hooks to get around them; "
                 "if a rule is wrong, tell the human.")
    return "\n".join(lines)


def _enabled(root: Path) -> bool:
    """Hooks only act in projects that use Strictor, so a user-wide plugin install is harmless elsewhere."""
    return (root / STRICTOR_DIR).is_dir()


def _old_reader(root: Path):
    """Previous version of a file (at HEAD), or None if it's new. Without commits, everything is new."""
    if not has_head(root):
        return lambda rel: None
    return lambda rel: content_at(root, "HEAD", rel)


def _items(violations) -> list[dict]:
    return [{"rule": v.rule.id, "path": v.path, "line": v.line} for v in violations]


def _deny(reason: str) -> int:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


def hook_pre_tool() -> int:
    event = _read_event()
    tool = event.get("tool_name", "")
    tin = event.get("tool_input", {}) or {}
    root = _root_for(event)
    if not _enabled(root):
        return 0
    reason = _pre_tool_reason(root, tool, tin)
    if reason:
        events.log(root, "edit-denied", [{"rule": reason[0], "path": reason[1]}])
        return _deny(reason[2])
    return 0


def _pre_tool_reason(root: Path, tool: str, tin: dict) -> tuple[str, str, str] | None:
    """(rule or reason id, path or command, message) for a denied tool call, else None."""
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        target = tin.get("file_path") or tin.get("notebook_path") or ""
        rel = to_rel(root, target) if target else ""
        if any(p.search(rel) for p in PROTECTED_GLOBS):
            return ("protected-file", rel, f"Strictor protects {rel}: agents may not change rules, hook settings "
                    "or git hooks. Ask the human to make this change.")
        if rel and (root / rel).is_file():
            lock = engine.locked_by(load_rules(root)[0], rel)
            if lock:
                return (lock.id, rel, f"{rel} is locked by rule '{lock.id}'. {lock.message or lock.rule}")
    elif tool == "Bash":
        cmd = tin.get("command", "")
        for pat, why in BYPASS_PATTERNS:
            if pat.search(cmd):
                return ("skip-hooks", cmd[:80], f"Strictor blocked a command that {why}. Fix the violations instead.")
        if _commit_skips_hooks(cmd):
            return ("skip-hooks", cmd[:80],
                    "Strictor blocked a command that skips git hooks (commit -n). Fix the violations instead.")
        if PROTECTED_IN_SHELL.search(cmd) and SHELL_WRITE.search(cmd):
            return ("protected-file", cmd[:80], "Strictor blocked a shell command that changes its rules, hook "
                    "settings or git hooks. Ask the human to make this change.")
        if SHELL_WRITE.search(cmd):
            lock_rules = [r for r in load_rules(root)[0] if r.is_lock]
            if lock_rules:
                try:
                    tokens = shlex.split(cmd)
                except ValueError:
                    tokens = cmd.split()
                for tok in tokens:
                    rel = to_rel(root, tok)
                    if (root / rel).is_file():
                        lock = engine.locked_by(lock_rules, rel)
                        if lock:
                            return (lock.id, rel, f"{rel} is locked by rule '{lock.id}'. {lock.message or lock.rule}")
    return None


def hook_post_edit() -> int:
    event = _read_event()
    tin = event.get("tool_input", {}) or {}
    target = tin.get("file_path") or tin.get("notebook_path")
    if not target:
        return 0
    root = _root_for(event)
    if not _enabled(root):
        return 0
    rel = to_rel(root, target)
    if skipped(rel) or not (root / rel).is_file():
        return 0
    rules, _ = load_rules(root)
    try:
        found = engine.only_new(engine.check_files(rules, root, [rel]), rules, _old_reader(root))
    except engine.EngineUnavailable as exc:
        print(f"strictor: {exc}", file=sys.stderr)
        return 0
    if not found:
        return 0
    events.log(root, "edit-feedback", _items(found))
    print(_format_for_agent(found, f"Strictor found {len(found)} new rule violation(s) in the file you just edited:"),
          file=sys.stderr)
    return 2


def hook_stop() -> int:
    event = _read_event()
    if event.get("stop_hook_active"):
        return 0  # already asked once this turn; don't loop
    root = _root_for(event)
    if not _enabled(root):
        return 0
    rules, _ = load_rules(root)
    blocking = [r for r in rules if r.blocks]
    try:
        found = engine.check_files(blocking, root, changed_files(root)) if blocking else []
        found = engine.only_new(found, blocking, _old_reader(root))
    except engine.EngineUnavailable as exc:
        print(f"strictor: {exc}", file=sys.stderr)
        found = []
    # Lock rules stop agents whatever their severity.
    found += engine.check_locked(rules, modified_existing(root, "changed"))
    if not found:
        return 0
    events.log(root, "stop-sent-back", _items(found))
    print(_format_for_agent(found, f"Before you finish: {len(found)} blocking rule violation(s) remain in changed files:"),
          file=sys.stderr)
    return 2


# ---------- install ----------


def _strictor_hooks(command: str) -> dict:
    def entry(sub: str, timeout: int = 30) -> dict:
        return {"type": "command", "command": f"{command} {sub}", "timeout": timeout}

    return {
        "PreToolUse": [
            {"matcher": "Edit|Write|MultiEdit|NotebookEdit", "hooks": [entry("pre-tool", 10)]},
            {"matcher": "Bash", "hooks": [entry("pre-tool", 10)]},
        ],
        "PostToolUse": [{"matcher": "Edit|Write|MultiEdit", "hooks": [entry("post-edit")]}],
        "Stop": [{"hooks": [entry("stop", 60)]}],
    }


def _is_ours(group: dict) -> bool:
    return any(" hook " in f" {h.get('command', '')} " and "strictor" in h.get("command", "")
               for h in group.get("hooks", []))


def install_claude(root: Path, command: str = "strictor", remove: bool = False) -> Path:
    settings_path = root / ".claude" / "settings.json"
    settings = {}
    if settings_path.exists():
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{settings_path} is not valid JSON ({exc}); fix it and run again.")
    hooks = settings.setdefault("hooks", {})
    for event in list(hooks):
        hooks[event] = [g for g in hooks[event] if not _is_ours(g)]
        if not hooks[event]:
            del hooks[event]
    if not remove:
        for event, groups in _strictor_hooks(command + " hook").items():
            hooks.setdefault(event, []).extend(groups)
    if not hooks:
        settings.pop("hooks", None)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return settings_path


def _git_hooks_dir(root: Path) -> Path | None:
    res = subprocess.run(["git", "rev-parse", "--git-path", "hooks"], cwd=root, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    path = Path(res.stdout.strip())
    return path if path.is_absolute() else root / path


def git_hook_status(root: Path) -> str:
    """installed (ours or calls strictor), foreign, or absent."""
    hooks_dir = _git_hooks_dir(root)
    hook = hooks_dir / "pre-commit" if hooks_dir else None
    if hook is None or not hook.exists():
        return "absent"
    text = hook.read_text(encoding="utf-8", errors="replace")
    return "installed" if GIT_HOOK_MARKER in text or "strictor check" in text else "foreign"


def install_git(root: Path, command: str = "strictor", remove: bool = False) -> tuple[Path | None, str]:
    """Returns (path, status) where status is installed, removed, exists-foreign or no-git."""
    hooks_dir = _git_hooks_dir(root)
    if hooks_dir is None:
        return None, "no-git"
    hook = hooks_dir / "pre-commit"
    ours = hook.exists() and GIT_HOOK_MARKER in hook.read_text(encoding="utf-8", errors="replace")
    if remove:
        if ours:
            hook.unlink()
            return hook, "removed"
        return hook, "absent"
    if hook.exists() and not ours:
        return hook, "exists-foreign"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    first = command.split()[0]
    hook.write_text(
        "#!/bin/sh\n"
        f"{GIT_HOOK_MARKER}\n"
        f"if command -v {first} >/dev/null 2>&1; then\n"
        f"  exec {command} check --staged\n"
        "fi\n"
        'echo "strictor: not installed on this machine, skipping rule check (CI will still run it)" >&2\n',
        encoding="utf-8",
    )
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return hook, "installed"
