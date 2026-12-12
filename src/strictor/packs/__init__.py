"""Ready-made rules shipped with Strictor. `strictor add --pack NAME` copies them into .strictor/rules/."""

from __future__ import annotations

import tomllib
from importlib import resources

from strictor.rules import Rule, from_dict

PACKS = {
    "agent-shortcuts": "Shortcuts agents take to make a task look done: skipped tests, always-true "
                       "assertions, placeholder code, @ts-ignore, any, disabled lint, empty catch blocks, "
                       "debug statements.",
    "secrets": "Hardcoded AWS keys, private keys, Stripe, GitHub and Slack tokens.",
    "boundaries": "Files agents may read but not change: committed migrations, CI workflows, generated code.",
}


def pack_rules(name: str) -> list[Rule]:
    if name not in PACKS:
        raise KeyError(name)
    folder = resources.files("strictor.packs").joinpath(name)
    rules = []
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".toml"):
            rules.append(from_dict(tomllib.loads(entry.read_text(encoding="utf-8"))))
    return rules


def pack_text(name: str, rule_id: str) -> str:
    return resources.files("strictor.packs").joinpath(name, f"{rule_id}.toml").read_text(encoding="utf-8")
