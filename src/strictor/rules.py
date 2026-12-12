"""Rule files: one TOML file per rule in .strictor/rules/."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from strictor.paths import rules_dir

ENGINES = ("regex", "ast-grep", "lock")
SEVERITIES = ("error", "warn")
STATUSES = ("active", "needs_review", "off")


class RuleError(ValueError):
    pass


@dataclass
class Rule:
    id: str
    rule: str
    scope: list[str]
    message: str = ""
    exclude: list[str] = field(default_factory=list)
    severity: str = "error"
    status: str = "active"
    owner: str = ""
    engine: str = "regex"
    pattern: str = ""
    unless: str = ""
    window: int = 0
    require: str = ""
    language: str = ""
    fail_examples: list[str] = field(default_factory=list)
    pass_examples: list[str] = field(default_factory=list)
    path: Path | None = None

    @property
    def is_lock(self) -> bool:
        return self.engine == "lock"

    @property
    def blocks(self) -> bool:
        return self.severity == "error" and self.status == "active"

    def validate(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", self.id):
            raise RuleError(f"id '{self.id}' must be lowercase letters, digits and dashes")
        if not self.rule.strip():
            raise RuleError(f"{self.id}: 'rule' (the plain-English rule) is required")
        if not self.scope:
            raise RuleError(f"{self.id}: 'scope' needs at least one glob, e.g. [\"src/**\"]")
        if self.engine not in ENGINES:
            raise RuleError(f"{self.id}: engine must be one of {', '.join(ENGINES)}")
        if self.severity not in SEVERITIES:
            raise RuleError(f"{self.id}: severity must be one of {', '.join(SEVERITIES)}")
        if self.status not in STATUSES:
            raise RuleError(f"{self.id}: status must be one of {', '.join(STATUSES)}")
        if self.engine != "lock" and not self.pattern and not self.require:
            raise RuleError(f"{self.id}: [check] needs a 'pattern' (forbidden code) or 'require' (code that must exist)")
        if self.engine == "ast-grep" and not self.language:
            raise RuleError(f"{self.id}: ast-grep rules need [check] language, e.g. \"typescript\"")
        for name in ("unless", "require") + (("pattern",) if self.engine == "regex" else ()):
            value = getattr(self, name)
            if value:
                try:
                    re.compile(value)
                except re.error as exc:
                    raise RuleError(f"{self.id}: [check] {name} is not a valid regex: {exc}") from exc


def from_dict(data: dict, path: Path | None = None) -> Rule:
    check = data.get("check", {}) or {}
    examples = data.get("examples", {}) or {}
    scope = data.get("scope", [])
    if isinstance(scope, str):
        scope = [scope]
    exclude = data.get("exclude", [])
    if isinstance(exclude, str):
        exclude = [exclude]
    rule = Rule(
        id=str(data.get("id") or (path.stem if path else "")),
        rule=str(data.get("rule", "")),
        scope=list(scope),
        exclude=list(exclude),
        message=str(data.get("message", "")),
        severity=str(data.get("severity", "error")),
        status=str(data.get("status", "active")),
        owner=str(data.get("owner", "")),
        engine=str(check.get("engine", "regex")),
        pattern=str(check.get("pattern", "")),
        unless=str(check.get("unless", "")),
        window=int(check.get("window", 0)),
        require=str(check.get("require", "")),
        language=str(check.get("language", "")),
        fail_examples=[str(x) for x in examples.get("fail", [])],
        pass_examples=[str(x) for x in examples.get("pass", [])],
        path=path,
    )
    rule.validate()
    return rule


def load_rules(root: Path) -> tuple[list[Rule], list[str]]:
    """All rules under .strictor/rules, plus a list of problems with files that failed to load."""
    folder = rules_dir(root)
    rules, problems = [], []
    if not folder.is_dir():
        return rules, problems
    for path in sorted(folder.glob("*.toml")):
        try:
            with path.open("rb") as fh:
                rules.append(from_dict(tomllib.load(fh), path))
        except (tomllib.TOMLDecodeError, RuleError, ValueError) as exc:
            problems.append(f"{path.relative_to(root)}: {exc}")
    return rules, problems


# ---------- writing ----------


def _s(value: str) -> str:
    """A TOML string. Literal strings keep regexes readable; fall back to escaped basic strings."""
    if "'" not in value and "\n" not in value:
        return f"'{value}'"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{escaped}"'


def _list(values: list[str]) -> str:
    if not values:
        return "[]"
    if sum(len(v) for v in values) < 60:
        return "[" + ", ".join(_s(v) for v in values) + "]"
    return "[\n" + "".join(f"  {_s(v)},\n" for v in values) + "]"


def to_toml(rule: Rule) -> str:
    lines = [
        f"id = {_s(rule.id)}",
        f"rule = {_s(rule.rule)}",
        f"scope = {_list(rule.scope)}",
    ]
    if rule.exclude:
        lines.append(f"exclude = {_list(rule.exclude)}")
    if rule.message:
        lines.append(f"message = {_s(rule.message)}")
    note = "error also blocks commits; warn only stops agents" if rule.is_lock else "error blocks commits, warn only advises"
    lines.append(f"severity = {_s(rule.severity)}   # {note}")
    lines.append(f"status = {_s(rule.status)}")
    if rule.owner:
        lines.append(f"owner = {_s(rule.owner)}")
    lines += ["", "[check]", f"engine = {_s(rule.engine)}"]
    if rule.language:
        lines.append(f"language = {_s(rule.language)}")
    if rule.pattern:
        lines.append(f"pattern = {_s(rule.pattern)}")
    if rule.unless:
        lines.append(f"unless = {_s(rule.unless)}")
        lines.append(f"window = {rule.window}   # lines around a match searched for 'unless'")
    if rule.require:
        lines.append(f"require = {_s(rule.require)}")
    if not rule.is_lock:
        lines += ["", "[examples]   # strictor test checks these"]
        lines.append(f"fail = {_list(rule.fail_examples)}")
        lines.append(f"pass = {_list(rule.pass_examples)}")
    return "\n".join(lines) + "\n"


def save_rule(root: Path, rule: Rule) -> Path:
    folder = rules_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{rule.id}.toml"
    path.write_text(to_toml(rule), encoding="utf-8")
    rule.path = path
    return path


def slugify(text: str, max_words: int = 6) -> str:
    stop = {"the", "a", "an", "to", "of", "in", "on", "for", "and", "or", "with", "without", "must", "should", "always", "any", "all", "be", "is"}
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in stop]
    return "-".join(words[:max_words]) or "rule"
