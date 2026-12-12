"""Read the instructions a team already gives its agents (CLAUDE.md, AGENTS.md, Cursor and Copilot rules)
and sort each rule line into: covered by a Strictor pack rule, could become a custom check, or needs judgment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from strictor.paths import glob_match

SOURCES = [
    "CLAUDE.md", ".claude/CLAUDE.md", ".claude/rules/**/*.md", "AGENTS.md", "**/AGENTS.md", "**/CLAUDE.md",
    ".cursorrules", ".cursor/rules/**", ".github/copilot-instructions.md", ".github/instructions/**",
    ".windsurfrules", "GEMINI.md",
]

DIRECTIVE = re.compile(r"\b(never|always|must|don't|do not|avoid|only|no|should|shouldn't|ensure|make sure|keep|use)\b",
                       re.IGNORECASE)
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)")

# Pack rule -> (pack, phrases that mean the same thing in an instruction file)
PACK_MATCHES = [
    ("no-skipped-tests", "agent-shortcuts", r"skip(ping|ped)?\b.*\btests?|disabl\w+\b.*\btests?|\.only\b|xfail|focus(ed)? tests?"),
    ("no-trivial-assertions", "agent-shortcuts", r"trivial assert|assert true|always pass|meaningful assert|fake (green|pass)"),
    ("no-placeholder-code", "agent-shortcuts", r"placeholder|rest of (the )?code|stub(bed)? out|todo|full (code|implementation)|unimplemented"),
    ("no-swallowed-errors", "agent-shortcuts", r"swallow|empty catch|ignore (the )?errors?|silently (fail|ignore)|handle (all )?errors"),
    ("no-silenced-type-errors", "agent-shortcuts", r"ts-ignore|ts-nocheck|silenc\w+ type"),
    ("no-any", "agent-shortcuts", r"`any`|\bany\b type|\bno any\b|explicit any|use real types"),
    ("no-disabled-checks", "agent-shortcuts", r"eslint-disable|noqa|type: ?ignore|disabl\w+ (the )?lint"),
    ("no-debug-leftovers", "agent-shortcuts", r"console\.log|print statements?|debugger|debug (code|statements?|logs?)"),
    ("no-hardcoded-secrets", "secrets", r"secrets?|api keys?|credentials?|access tokens?|hard-?coded (keys?|passwords?)"),
    ("lock-migrations", "boundaries", r"migrations?"),
    ("lock-ci-workflows", "boundaries", r"\bci\b|workflows?|github actions|pipeline"),
    ("lock-generated-code", "boundaries", r"generated (code|files?)|codegen"),
]

# Signs a line names something concrete in the code, so a regex could check it.
CONCRETE = re.compile(r"`[^`]+`|\b\w+\(\)|\b[\w-]+/[\w./-]+|\b(import|require)s?\b|\b(SQL|query|queries)\b",
                      re.IGNORECASE)


@dataclass
class Item:
    path: str
    line: int
    text: str
    status: str  # "pack", "custom", "judgment"
    rule_id: str = ""
    pack: str = ""


def find_sources(root: Path, files: list[str]) -> list[str]:
    return [f for f in files if any(glob_match(f, g) for g in SOURCES)]


def extract(text: str) -> list[tuple[int, str]]:
    """List items that read like instructions, with their line numbers."""
    out = []
    in_code = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = LIST_ITEM.match(line)
        if m and DIRECTIVE.search(m.group(1)):
            out.append((i, m.group(1).strip()))
    return out


def classify(text: str) -> tuple[str, str, str]:
    for rule_id, pack, pattern in PACK_MATCHES:
        if re.search(pattern, text, re.IGNORECASE):
            return "pack", rule_id, pack
    if CONCRETE.search(text):
        return "custom", "", ""
    return "judgment", "", ""


def scan(root: Path, sources: list[str]) -> list[Item]:
    items = []
    for rel in sources:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line, directive in extract(text):
            status, rule_id, pack = classify(directive)
            items.append(Item(rel, line, directive, status, rule_id, pack))
    return items
