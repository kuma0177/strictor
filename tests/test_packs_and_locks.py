import io
import json
import subprocess
from pathlib import Path

import pytest

from strictor import engine, hooks
from strictor.cli import main
from strictor.packs import PACKS, pack_rules

AGENT_SESSION = Path(__file__).resolve().parent.parent / "examples" / "agent-session"


@pytest.mark.parametrize("name", list(PACKS))
def test_every_pack_rule_passes_its_examples(name):
    rules = pack_rules(name)
    assert rules
    for rule in rules:
        assert all(r.ok for r in engine.run_examples(rule)), rule.id


def test_add_pack_copies_rules_and_skips_existing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".strictor/rules").mkdir(parents=True)
    assert main(["add", "--pack", "agent-shortcuts"]) == 0
    assert (tmp_path / ".strictor/rules/no-skipped-tests.toml").exists()
    assert main(["add", "--pack", "agent-shortcuts"]) == 0
    assert "skip" in capsys.readouterr().out
    assert main(["add", "--pack", "nope"]) == 2


def test_agent_session_demo_findings(tmp_path, monkeypatch, capsys):
    import shutil
    dest = tmp_path / "s"
    shutil.copytree(AGENT_SESSION, dest)
    monkeypatch.chdir(dest)
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["check", "--format", "json"]) == 1
    rules = {v["rule"] for v in json.loads(capsys.readouterr().out)["violations"]}
    assert {"no-skipped-tests", "no-trivial-assertions", "no-placeholder-code", "no-silenced-type-errors",
            "no-any", "no-swallowed-errors"} <= rules


@pytest.fixture
def locked_repo(tmp_path, monkeypatch, git):
    root = tmp_path / "r"
    (root / "db/migrations").mkdir(parents=True)
    (root / "db/migrations/0001_init.sql").write_text("CREATE TABLE t (id int);\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("NO_COLOR", "1")
    git(root, "init", "-q", "-b", "main")
    main(["init", "--empty"])
    main(["add", "--pack", "boundaries"])
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init", "--no-verify")
    return root


def _pre_tool(monkeypatch, capsys, event):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    hooks.hook_pre_tool()
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out.strip() else None


def test_lock_denies_agent_edits_but_allows_new_files(locked_repo, monkeypatch, capsys):
    mig = str(locked_repo / "db/migrations/0001_init.sql")
    assert "lock-migrations" in _pre_tool(monkeypatch, capsys, {
        "cwd": str(locked_repo), "tool_name": "Edit", "tool_input": {"file_path": mig}})
    assert _pre_tool(monkeypatch, capsys, {
        "cwd": str(locked_repo), "tool_name": "Write",
        "tool_input": {"file_path": str(locked_repo / "db/migrations/0002_next.sql")}}) is None
    assert "lock-migrations" in _pre_tool(monkeypatch, capsys, {
        "cwd": str(locked_repo), "tool_name": "Bash", "tool_input": {"command": "rm db/migrations/0001_init.sql"}})
    assert _pre_tool(monkeypatch, capsys, {
        "cwd": str(locked_repo), "tool_name": "Bash", "tool_input": {"command": "cat db/migrations/0001_init.sql"}}) is None


def test_lock_blocks_staged_change_and_base_diff(locked_repo, git):
    (locked_repo / "db/migrations/0001_init.sql").write_text("CREATE TABLE t (id bigint);\n")
    (locked_repo / "db/migrations/0002_next.sql").write_text("ALTER TABLE t ADD x int;\n")
    git(locked_repo, "add", "-A")
    assert main(["check", "--staged"]) == 1
    git(locked_repo, "checkout", "-q", "-b", "feature")
    git(locked_repo, "commit", "-qm", "change", "--no-verify")
    assert main(["check", "--base", "main"]) == 1


def test_new_migration_alone_is_fine(locked_repo, git):
    (locked_repo / "db/migrations/0002_next.sql").write_text("ALTER TABLE t ADD x int;\n")
    git(locked_repo, "add", "-A")
    assert main(["check", "--staged"]) == 0


def test_warn_lock_does_not_block_commits(locked_repo, git):
    (locked_repo / ".github/workflows").mkdir(parents=True)
    (locked_repo / ".github/workflows/ci.yml").write_text("on: push\n")
    git(locked_repo, "add", "-A")
    git(locked_repo, "commit", "-qm", "ci", "--no-verify")
    (locked_repo / ".github/workflows/ci.yml").write_text("on: [push, pull_request]\n")
    git(locked_repo, "add", "-A")
    assert main(["check", "--staged"]) == 0  # lock-ci-workflows is severity warn
