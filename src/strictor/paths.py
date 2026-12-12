"""Project discovery, file listing and glob matching."""

from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

STRICTOR_DIR = ".strictor"
RULES_DIR = "rules"

# Paths Strictor never scans for rule violations.
ALWAYS_SKIP = (".git/", ".strictor/", "node_modules/", ".venv/", "venv/", "__pycache__/", "dist/", "build/")


def find_root(start: Path | None = None) -> Path:
    """The nearest folder (upwards) holding .strictor/, else the git root, else the current folder."""
    start = (start or Path.cwd()).resolve()
    for folder in [start, *start.parents]:
        if (folder / STRICTOR_DIR).is_dir():
            return folder
    top = _git(["rev-parse", "--show-toplevel"], cwd=start)
    if top:
        return Path(top.strip())
    return start


def rules_dir(root: Path) -> Path:
    return root / STRICTOR_DIR / RULES_DIR


def _git(args: list[str], cwd: Path) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def is_git_repo(root: Path) -> bool:
    return _git(["rev-parse", "--git-dir"], cwd=root) is not None


def all_files(root: Path) -> list[str]:
    """Tracked and untracked (not ignored) files, relative to root, with forward slashes."""
    listed = _git(["ls-files", "-co", "--exclude-standard"], cwd=root)
    if listed is not None:
        files = [f for f in listed.splitlines() if f]
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "venv")]
            for name in filenames:
                rel = os.path.relpath(os.path.join(dirpath, name), root)
                files.append(rel.replace(os.sep, "/"))
    return [f for f in files if not skipped(f) and (root / f).is_file()]


def staged_files(root: Path) -> list[str]:
    listed = _git(["diff", "--cached", "--name-only", "--relative", "--diff-filter=ACMR"], cwd=root) or ""
    return [f for f in listed.splitlines() if f and not skipped(f)]


def staged_content(root: Path, rel: str) -> str | None:
    return _git(["show", f":./{rel}"], cwd=root)


def changed_files(root: Path) -> list[str]:
    """Files changed against HEAD plus untracked files. Falls back to all files with no commits yet."""
    if _git(["rev-parse", "--verify", "HEAD"], cwd=root) is None:
        return all_files(root)
    diff = _git(["diff", "--name-only", "--relative", "--diff-filter=ACMR", "HEAD"], cwd=root) or ""
    untracked = _git(["ls-files", "-o", "--exclude-standard"], cwd=root) or ""
    files = {f for f in (diff + untracked).splitlines() if f}
    return sorted(f for f in files if not skipped(f) and (root / f).is_file())


def _parse_name_status(output: str) -> list[tuple[str, str]]:
    """`git diff --name-status` lines as (status letter, path of the file that existed before)."""
    out = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            out.append((parts[0][0], parts[1]))
    return out


def modified_existing(root: Path, mode: str, base: str | None = None) -> list[tuple[str, str]]:
    """Files that existed before and were modified (M), deleted (D) or renamed (R).

    mode: "staged" (index vs HEAD), "changed" (working tree vs HEAD) or "base" (HEAD vs merge base with `base`).
    """
    if mode == "staged":
        args = ["diff", "--cached", "--name-status", "--relative", "--diff-filter=MDR"]
    elif mode == "changed":
        if _git(["rev-parse", "--verify", "HEAD"], cwd=root) is None:
            return []
        args = ["diff", "--name-status", "--relative", "--diff-filter=MDR", "HEAD"]
    else:
        args = ["diff", "--name-status", "--relative", "--diff-filter=MDR", f"{base}...HEAD"]
    return _parse_name_status(_git(args, cwd=root) or "")


def content_at(root: Path, ref: str, rel: str) -> str | None:
    """A file's content at a git ref (e.g. HEAD), or None if it didn't exist there."""
    return _git(["show", f"{ref}:./{rel}"], cwd=root)


def merge_base(root: Path, base: str) -> str | None:
    out = _git(["merge-base", base, "HEAD"], cwd=root)
    return out.strip() if out else None


def has_head(root: Path) -> bool:
    return _git(["rev-parse", "--verify", "HEAD"], cwd=root) is not None


def git_dir(root: Path) -> Path | None:
    out = _git(["rev-parse", "--git-dir"], cwd=root)
    if not out:
        return None
    path = Path(out.strip())
    return path if path.is_absolute() else root / path


def files_changed_since(root: Path, base: str) -> list[str] | None:
    """Added, copied, modified or renamed files between the merge base with `base` and HEAD. None if git fails."""
    listed = _git(["diff", "--name-only", "--relative", "--diff-filter=ACMR", f"{base}...HEAD"], cwd=root)
    if listed is None:
        return None
    return [f for f in listed.splitlines() if f and not skipped(f) and (root / f).is_file()]


def skipped(rel: str) -> bool:
    rel = rel.replace("\\", "/")
    return any(rel.startswith(p) or f"/{p}" in rel for p in ALWAYS_SKIP)


def to_rel(root: Path, path: str) -> str:
    """A path relative to root with forward slashes. Relative inputs are read against the current folder."""
    p = Path(path)
    if not p.is_absolute():
        p = Path.cwd() / p
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


@lru_cache(maxsize=512)
def _glob_regex(pattern: str) -> re.Pattern[str]:
    """Translate a glob with ** support into a regex. `**/` matches zero or more folders."""
    i, out = 0, []
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "{":
            end = pattern.find("}", i)
            if end == -1:
                out.append(re.escape(c))
                i += 1
            else:
                options = pattern[i + 1 : end].split(",")
                out.append("(?:" + "|".join(re.escape(o) for o in options) + ")")
                i = end + 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def glob_match(rel: str, pattern: str) -> bool:
    rel = rel.replace("\\", "/")
    if pattern.endswith("/"):
        pattern += "**"
    return bool(_glob_regex(pattern).match(rel))


def in_scope(rel: str, include: list[str], exclude: list[str]) -> bool:
    if not any(glob_match(rel, g) for g in include):
        return False
    return not any(glob_match(rel, g) for g in exclude)
