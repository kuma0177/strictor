import json
import os
import stat
import subprocess
from pathlib import Path

from strictor import events, importer
from strictor.cli import main

REPO = Path(__file__).resolve().parent.parent


def test_demo_walkthrough(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["demo", "--dir", str(tmp_path / "d")]) == 0
    out = capsys.readouterr().out
    assert out.count("Denied:") == 2
    assert "Blocked:" in out and "violation(s)" in out
    for rule in ("no-silenced-type-errors", "no-skipped-tests", "no-trivial-assertions", "no-swallowed-errors",
                 "no-placeholder-code"):
        assert rule in out
    assert "no-debug-leftovers" not in out  # the console.log was already there before the session
    assert (tmp_path / "d/.strictor/rules/lock-migrations.toml").exists()


def test_demo_refuses_non_empty_dir(tmp_path, capsys):
    (tmp_path / "x.txt").write_text("x")
    assert main(["demo", "--dir", str(tmp_path)]) == 2


def test_import_classifies_lines(tmp_path):
    (tmp_path / "CLAUDE.md").write_text(
        "# Rules\n\n- Never skip a failing test.\n- Don't use `any`.\n- Route handlers must call `requireAuth`.\n"
        "- Keep functions small and readable.\n- Never edit a merged migration.\n\n```\n- never in code blocks\n```\n"
        "Plain paragraph that says never do this.\n")
    items = importer.scan(tmp_path, ["CLAUDE.md"])
    got = {(it.text[:20], it.status, it.rule_id) for it in items}
    assert got == {
        ("Never skip a failing", "pack", "no-skipped-tests"),
        ("Don't use `any`.", "pack", "no-any"),
        ("Route handlers must ", "custom", ""),
        ("Keep functions small", "judgment", ""),
        ("Never edit a merged ", "pack", "lock-migrations"),
    }


def test_import_add(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    (tmp_path / "AGENTS.md").write_text("- Never skip tests.\n- Never commit API keys.\n")
    main(["init", "--empty"])
    assert main(["import", "--add"]) == 0
    assert (tmp_path / ".strictor/rules/no-skipped-tests.toml").exists()
    assert (tmp_path / ".strictor/rules/no-hardcoded-secrets.toml").exists()


def test_explain(demo, capsys):
    assert main(["explain", "billing-tenant-filter"]) == 0
    out = capsys.readouterr().out
    assert "src/billing/**" in out and "✓ flags" in out
    assert main(["explain", "nope"]) == 2


def test_report_counts_blocked_commits(demo, git, capsys):
    assert main(["report"]) == 0
    assert "Nothing caught" in capsys.readouterr().out
    (demo / "src/routes/new.ts").write_text('import { db } from "../db";\nrequireAuth;\n')
    git(demo, "add", "-A")
    assert main(["check", "--staged"]) == 1
    capsys.readouterr()
    assert main(["report"]) == 0
    out = capsys.readouterr().out
    assert "commit blocked" in out and "routes-use-services" in out


def test_events_never_raise(tmp_path):
    events.log(tmp_path / "missing", "commit-blocked", [{"rule": "x"}])  # not a git repo: silently skipped


def test_doctor(demo, capsys):
    assert main(["doctor"]) == 0
    assert "missing" in capsys.readouterr().out  # hooks not installed yet
    main(["install"])
    capsys.readouterr()
    assert main(["doctor"]) == 0
    assert "fully set up" in capsys.readouterr().out


def test_doctor_without_strictor(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["doctor"]) == 1


def test_plugin_files():
    plugin = json.loads((REPO / ".claude-plugin/plugin.json").read_text())
    market = json.loads((REPO / ".claude-plugin/marketplace.json").read_text())
    assert plugin["name"] == "strictor" and market["plugins"][0]["source"] == "./"
    hooks = json.loads((REPO / "hooks/hooks.json").read_text())["hooks"]
    assert set(hooks) == {"PreToolUse", "PostToolUse", "Stop"}
    launcher = REPO / "scripts/strictor"
    assert launcher.stat().st_mode & stat.S_IXUSR
    pyproject = (REPO / "pyproject.toml").read_text()
    assert f'version = "{plugin["version"]}"' in pyproject


def test_launcher_runs_without_install(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    res = subprocess.run([str(REPO / "scripts/strictor"), "--version"], capture_output=True, text=True, env=env,
                         cwd=tmp_path)
    assert res.returncode == 0 and res.stdout.startswith("strictor ")
    res = subprocess.run([str(REPO / "scripts/strictor"), "hook", "pre-tool"], input='{"cwd": "%s"}' % tmp_path,
                         capture_output=True, text=True, env=env, cwd=tmp_path)
    assert res.returncode == 0 and res.stdout == ""
