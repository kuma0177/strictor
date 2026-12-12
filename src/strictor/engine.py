"""Runs rule checks on file contents. No network access or model calls."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from strictor.paths import in_scope
from strictor.rules import Rule

IGNORE_RE = re.compile(r"strictor-ignore(?:\s*:\s*([\w,\s-]+))?")

LANG_EXT = {
    "typescript": ".ts", "tsx": ".tsx", "javascript": ".js", "jsx": ".jsx", "python": ".py",
    "go": ".go", "rust": ".rs", "java": ".java", "kotlin": ".kt", "ruby": ".rb", "c": ".c",
    "cpp": ".cpp", "csharp": ".cs", "php": ".php", "swift": ".swift",
}


@dataclass
class Violation:
    rule: Rule
    path: str
    line: int
    col: int
    snippet: str

    def to_dict(self) -> dict:
        return {
            "rule": self.rule.id,
            "severity": self.rule.severity,
            "path": self.path,
            "line": self.line,
            "col": self.col,
            "snippet": self.snippet,
            "message": self.rule.message or self.rule.rule,
        }


class EngineUnavailable(RuntimeError):
    pass


def _ignored(lines: list[str], idx: int, rule_id: str) -> bool:
    """`strictor-ignore` or `strictor-ignore: rule-id` on the same line or the line above."""
    for j in (idx, idx - 1):
        if 0 <= j < len(lines):
            m = IGNORE_RE.search(lines[j])
            if m and (not m.group(1) or rule_id in [x.strip() for x in m.group(1).split(",")]):
                return True
    return False


def _unless_hit(rule: Rule, lines: list[str], idx: int) -> bool:
    if not rule.unless:
        return False
    lo, hi = max(0, idx - rule.window), min(len(lines), idx + rule.window + 1)
    return re.search(rule.unless, "\n".join(lines[lo:hi])) is not None


def _regex_matches(rule: Rule, text: str) -> list[tuple[int, int]]:
    pat = re.compile(rule.pattern)
    hits = []
    for i, line in enumerate(text.splitlines()):
        for m in pat.finditer(line):
            hits.append((i, m.start()))
    return hits


def ast_grep_binary() -> str | None:
    # Not `sg`: on many Linux systems that name belongs to the shadow-utils group command.
    return shutil.which("ast-grep")


def _astgrep_matches(rule: Rule, text: str) -> list[tuple[int, int]]:
    binary = ast_grep_binary()
    if not binary:
        raise EngineUnavailable(
            f"rule '{rule.id}' uses ast-grep, which is not installed. Install it (npm i -g @ast-grep/cli "
            "or brew install ast-grep) or switch the rule to engine = \"regex\"."
        )
    suffix = LANG_EXT.get(rule.language, ".txt")
    with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8") as fh:
        fh.write(text)
        tmp = fh.name
    try:
        res = subprocess.run(
            [binary, "run", "--pattern", rule.pattern, "--lang", rule.language, "--json=compact", tmp],
            capture_output=True, text=True, check=False,
        )
        if res.returncode not in (0, 1):
            raise EngineUnavailable(f"ast-grep failed on rule '{rule.id}': {res.stderr.strip()}")
        data = json.loads(res.stdout or "[]")
        return [(m["range"]["start"]["line"], m["range"]["start"]["column"]) for m in data]
    finally:
        Path(tmp).unlink(missing_ok=True)


def check_text(rule: Rule, text: str, path: str = "<example>") -> list[Violation]:
    lines = text.splitlines()
    found: list[Violation] = []
    if rule.pattern:
        hits = _regex_matches(rule, text) if rule.engine == "regex" else _astgrep_matches(rule, text)
        for idx, col in hits:
            if _ignored(lines, idx, rule.id) or _unless_hit(rule, lines, idx):
                continue
            found.append(Violation(rule, path, idx + 1, col + 1, lines[idx].strip() if idx < len(lines) else ""))
    if rule.require and not re.search(rule.require, text, re.MULTILINE):
        if not (lines and _ignored(lines, 0, rule.id)):
            found.append(Violation(rule, path, 1, 1, f"missing required code matching /{rule.require}/"))
    return found


def check_files(rules: list[Rule], root: Path, files: list[str], reader=None) -> list[Violation]:
    """Run every active rule on the files in its scope. `reader(rel)` returns content (defaults to disk)."""
    reader = reader or (lambda rel: (root / rel).read_text(encoding="utf-8", errors="replace"))
    violations: list[Violation] = []
    cache: dict[str, str | None] = {}
    for rule in rules:
        if rule.status == "off" or rule.is_lock:
            continue
        for rel in files:
            if not in_scope(rel, rule.scope, rule.exclude):
                continue
            if rel not in cache:
                try:
                    cache[rel] = reader(rel)
                except (OSError, UnicodeDecodeError):
                    cache[rel] = None
            text = cache[rel]
            if text is None or "\x00" in text[:1024]:
                continue
            violations.extend(check_text(rule, text, rel))
    violations.sort(key=lambda v: (v.path, v.line, v.col, v.rule.id))
    return violations


@dataclass
class ExampleResult:
    rule: Rule
    kind: str  # "fail" or "pass"
    example: str
    ok: bool


def only_new(violations: list[Violation], rules: list[Rule], old_reader) -> list[Violation]:
    """Drop violations that were already in the previous version of the file.

    `old_reader(rel)` returns the previous content, or None for a new file (everything in it is new).
    Matching is by rule and line text, not line number, so code moving around doesn't count as new.
    """
    from collections import Counter

    by_path: dict[str, list[Violation]] = {}
    for v in violations:
        by_path.setdefault(v.path, []).append(v)
    kept: list[Violation] = []
    for path, items in by_path.items():
        old = old_reader(path)
        if old is None:
            kept.extend(items)
            continue
        seen: Counter = Counter()
        for rule in {v.rule.id: v.rule for v in items}.values():
            for old_v in check_text(rule, old, path):
                seen[(rule.id, old_v.snippet)] += 1
        for v in items:
            key = (v.rule.id, v.snippet)
            if seen[key] > 0:
                seen[key] -= 1
            else:
                kept.append(v)
    kept.sort(key=lambda v: (v.path, v.line, v.col, v.rule.id))
    return kept


def check_locked(rules: list[Rule], modified: list[tuple[str, str]]) -> list[Violation]:
    """Violations for files covered by lock rules that were modified, deleted or renamed."""
    what = {"M": "modified a locked file", "D": "deleted a locked file", "R": "renamed a locked file"}
    found = []
    for rule in rules:
        if rule.status == "off" or not rule.is_lock:
            continue
        for status, rel in modified:
            if in_scope(rel, rule.scope, rule.exclude):
                found.append(Violation(rule, rel, 1, 1, what.get(status, "changed a locked file")))
    found.sort(key=lambda v: (v.path, v.rule.id))
    return found


def locked_by(rules: list[Rule], rel: str) -> Rule | None:
    for rule in rules:
        if rule.is_lock and rule.status != "off" and in_scope(rel, rule.scope, rule.exclude):
            return rule
    return None


def run_examples(rule: Rule) -> list[ExampleResult]:
    if rule.is_lock:
        return []
    results = []
    for ex in rule.fail_examples:
        results.append(ExampleResult(rule, "fail", ex, bool(check_text(rule, ex))))
    for ex in rule.pass_examples:
        results.append(ExampleResult(rule, "pass", ex, not check_text(rule, ex)))
    return results
