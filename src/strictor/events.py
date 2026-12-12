"""A local record of what Strictor caught, kept inside .git so it is never committed. Read by `strictor report`."""

from __future__ import annotations

import json
import time
from pathlib import Path

from strictor.paths import git_dir

FILE = "strictor-events.jsonl"
KINDS = {
    "edit-feedback": "reported to the agent after an edit",
    "edit-denied": "agent edit or command denied",
    "stop-sent-back": "agent sent back before finishing",
    "commit-blocked": "commit blocked",
}


def _path(root: Path) -> Path | None:
    gd = git_dir(root)
    return gd / FILE if gd else None


def log(root: Path, kind: str, items: list[dict]) -> None:
    """Append one line per item. Never raises: logging must not break a hook or a commit."""
    try:
        path = _path(root)
        if path is None or not items:
            return
        now = int(time.time())
        with path.open("a", encoding="utf-8") as fh:
            for item in items:
                fh.write(json.dumps({"ts": now, "kind": kind, **item}) + "\n")
    except OSError:
        pass


def read(root: Path, since: float) -> list[dict]:
    path = _path(root)
    if path is None or not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("ts", 0) >= since:
            events.append(ev)
    return events
