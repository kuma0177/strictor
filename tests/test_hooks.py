import io
import json

import pytest

from strictor import hooks
from strictor.hooks import _commit_skips_hooks


def run(monkeypatch, capsys, fn, event):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    code = fn()
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_post_edit_reports_only_new_violations(demo, monkeypatch, capsys):
    path = demo / "src/billing/invoices.ts"
    ev = {"cwd": str(demo), "tool_name": "Edit", "tool_input": {"file_path": str(path)}}
    # The demo file already has a violation at HEAD: not the agent's doing, so nothing is reported.
    assert run(monkeypatch, capsys, hooks.hook_post_edit, ev)[0] == 0
    path.write_text(path.read_text() + '\nexport const all = () => db.query("SELECT * FROM invoices");\n')
    code, _, err = run(monkeypatch, capsys, hooks.hook_post_edit, ev)
    assert code == 2
    assert "billing-tenant-filter" in err and "invoices.ts:23" in err
    assert "invoices.ts:13" not in err


def test_post_edit_clean_file(demo, monkeypatch, capsys):
    ev = {"cwd": str(demo), "tool_name": "Write", "tool_input": {"file_path": str(demo / "src/routes/health.ts")}}
    assert run(monkeypatch, capsys, hooks.hook_post_edit, ev)[0] == 0


@pytest.mark.parametrize("path", [".strictor/rules/use-logger.toml", ".claude/settings.json", ".git/hooks/pre-commit"])
def test_pre_tool_protects_files(demo, monkeypatch, capsys, path):
    ev = {"cwd": str(demo), "tool_name": "Edit", "tool_input": {"file_path": str(demo / path)}}
    code, out, _ = run(monkeypatch, capsys, hooks.hook_pre_tool, ev)
    assert code == 0
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("cmd,denied", [
    ("git commit -am fix --no-verify", True),
    ("git commit -anm fix", True),
    ("git -c core.hooksPath=/dev/null commit -m x", True),
    ("rm .strictor/rules/use-logger.toml", True),
    ("sed -i 's/error/warn/' .strictor/rules/a.toml", True),
    ("cat .strictor/rules/use-logger.toml 2>&1", False),
    ('git commit -m "document the -n flag"', False),
    ("npm test", False),
])
def test_pre_tool_bash(demo, monkeypatch, capsys, cmd, denied):
    ev = {"cwd": str(demo), "tool_name": "Bash", "tool_input": {"command": cmd}}
    _, out, _ = run(monkeypatch, capsys, hooks.hook_pre_tool, ev)
    assert bool(out.strip()) is denied


def test_stop_checks_changed_files_once(demo, monkeypatch, capsys):
    (demo / "src/routes/new.ts").write_text("export const x = 1;\n")  # new route file without requireAuth
    code, _, err = run(monkeypatch, capsys, hooks.hook_stop, {"cwd": str(demo)})
    assert code == 2 and "routes-require-auth" in err and "new.ts" in err
    assert "reports.ts" not in err  # already broken before this change
    assert run(monkeypatch, capsys, hooks.hook_stop, {"cwd": str(demo), "stop_hook_active": True})[0] == 0


def test_hooks_do_nothing_without_strictor(tmp_path, monkeypatch, capsys):
    ev = {"cwd": str(tmp_path), "tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / ".claude/settings.json")}}
    assert run(monkeypatch, capsys, hooks.hook_pre_tool, ev) == (0, "", "")
    assert run(monkeypatch, capsys, hooks.hook_stop, {"cwd": str(tmp_path)})[0] == 0


def test_stop_ignores_unchanged_files(demo, monkeypatch, capsys):
    # the demo has violations, but none in files changed since the last commit
    assert run(monkeypatch, capsys, hooks.hook_stop, {"cwd": str(demo)})[0] == 0


def test_install_is_idempotent_and_keeps_user_hooks(demo):
    hooks.install_claude(demo)
    hooks.install_claude(demo)
    data = json.loads((demo / ".claude/settings.json").read_text())
    assert len(data["hooks"]["PreToolUse"]) == 2
    assert "SessionStart" in data["hooks"]  # the user's own hook survives
    hooks.install_claude(demo, remove=True)
    data = json.loads((demo / ".claude/settings.json").read_text())
    assert "PreToolUse" not in data["hooks"] and "SessionStart" in data["hooks"]


def test_git_hook_does_not_overwrite_foreign_hook(demo):
    hook_dir = demo / ".git/hooks"
    (hook_dir / "pre-commit").write_text("#!/bin/sh\necho mine\n")
    _, status = hooks.install_git(demo)
    assert status == "exists-foreign"
    assert "mine" in (hook_dir / "pre-commit").read_text()


def test_commit_flag_parsing():
    assert _commit_skips_hooks("git add . && git commit -nm x")
    assert not _commit_skips_hooks("git commit -m -n")
    assert not _commit_skips_hooks("git log -n 3")
