"""Compile a plain-English rule into a deterministic check, then prove it against examples.

The model is only used here, once, when a rule is written. The check it produces is a plain regex that runs
offline, in milliseconds, with the same result every time. A human approves it before it is saved.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from strictor import engine
from strictor.paths import all_files, in_scope
from strictor.rules import Rule, RuleError, from_dict, slugify

API_URL = os.environ.get("STRICTOR_API_URL", "https://api.anthropic.com/v1/messages")
DEFAULT_MODEL = "claude-sonnet-5-5"

SYSTEM = """You turn a team's plain-English coding rule into a deterministic check for a linter called Strictor.

The check runs Python `re` regexes over source files, one line at a time:
- `pattern`: matches code that VIOLATES the rule. Each match on a line is a violation...
- ...unless `unless` (optional regex) matches anywhere within `window` lines above or below that line.
- `require` (optional regex, multiline): code that MUST appear somewhere in every file in scope. Use it
  instead of `pattern` for rules like "every route file must call requireAuth".
Prefer precise patterns over clever ones. Avoid matching comments when you can. Never use lookbehind
with variable width.

Reply with ONLY a JSON object, no prose:
{
  "id": "short-kebab-case-id",
  "scope": ["glob", ...],            // keep the user's scope if given
  "exclude": ["glob", ...],          // e.g. test files, if the rule should not apply there
  "message": "one sentence telling a developer or agent how to fix a violation",
  "pattern": "regex or empty",
  "unless": "regex or empty",
  "window": 0,
  "require": "regex or empty",
  "fail": ["3-5 realistic one-to-three-line code snippets that violate the rule"],
  "pass": ["3-5 realistic snippets that follow the rule, including near-misses"]
}"""


class CompileError(RuntimeError):
    pass


def _context(root: Path, scope: list[str]) -> str:
    files = [f for f in all_files(root) if in_scope(f, scope, [])][:30]
    if not files:
        return "No files currently match the scope."
    parts = ["Files in scope (sample):", *files[:30]]
    for rel in files[:2]:
        try:
            head = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()[:40]
        except OSError:
            continue
        parts += ["", f"--- first lines of {rel} ---", *head]
    return "\n".join(parts)


def _call(messages: list[dict], api_key: str, model: str) -> str:
    body = json.dumps({"model": model, "max_tokens": 2000, "system": SYSTEM, "messages": messages}).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    })
    try:
        with urllib.request.urlopen(req, timeout=90) as res:
            data = json.loads(res.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise CompileError(f"model API returned {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise CompileError(f"could not reach the model API: {exc.reason}") from exc
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def parse_reply(text: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CompileError(f"model reply was not valid JSON: {exc}") from exc


def to_rule(plain: str, data: dict, scope: list[str] | None, severity: str) -> Rule:
    return from_dict({
        "id": data.get("id") or slugify(plain),
        "rule": plain,
        "scope": scope or data.get("scope") or ["**"],
        "exclude": data.get("exclude") or [],
        "message": data.get("message", ""),
        "severity": severity,
        "check": {
            "engine": "regex",
            "pattern": data.get("pattern") or "",
            "unless": data.get("unless") or "",
            "window": int(data.get("window") or 0),
            "require": data.get("require") or "",
        },
        "examples": {"fail": data.get("fail") or [], "pass": data.get("pass") or []},
    })


def _failures(rule: Rule) -> list[str]:
    problems = []
    for r in engine.run_examples(rule):
        if not r.ok:
            expectation = "should be flagged but was not" if r.kind == "fail" else "should pass but was flagged"
            problems.append(f"{expectation}: {r.example!r}")
    if len(rule.fail_examples) < 2 or len(rule.pass_examples) < 2:
        problems.append("give at least 2 fail and 2 pass examples")
    return problems


def compile_rule(plain: str, root: Path, scope: list[str] | None = None, severity: str = "error",
                 api_key: str | None = None, model: str | None = None, attempts: int = 3,
                 send_context: bool = True, call=_call) -> tuple[Rule, list[str]]:
    """Returns the compiled rule and any example problems left after the repair attempts."""
    api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise CompileError("set ANTHROPIC_API_KEY to write rules in plain English, "
                           "or pass the check yourself with --pattern / --require")
    model = model or os.environ.get("STRICTOR_MODEL", DEFAULT_MODEL)
    ask = f"Rule: {plain}\nScope: {', '.join(scope) if scope else '(choose sensible globs)'}"
    if send_context:
        ask += "\n\n" + _context(root, scope or ["**"])
    messages = [{"role": "user", "content": ask}]
    rule, problems = None, ["no attempt made"]
    for _ in range(attempts):
        reply = call(messages, api_key, model)
        try:
            rule = to_rule(plain, parse_reply(reply), scope, severity)
            problems = _failures(rule)
        except (CompileError, RuleError, ValueError) as exc:
            problems = [str(exc)]
        if not problems:
            return rule, []
        messages += [
            {"role": "assistant", "content": reply},
            {"role": "user", "content": "Your check failed its own examples:\n- " + "\n- ".join(problems)
             + "\nFix the regexes (or the examples, if they were wrong) and reply with the full JSON again."},
        ]
    if rule is None:
        raise CompileError("could not compile the rule: " + "; ".join(problems))
    return rule, problems
