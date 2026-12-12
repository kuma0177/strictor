import json
import subprocess

from strictor.cli import main


def test_demo_rules_pass_their_examples(demo):
    assert main(["test"]) == 0


def test_check_finds_the_demo_violations(demo, capsys):
    assert main(["check", "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    found = {(v["rule"], v["path"], v["line"]) for v in data["violations"]}
    assert found == {
        ("billing-tenant-filter", "src/billing/invoices.ts", 13),
        ("use-logger", "src/billing/invoices.ts", 14),
        ("no-hardcoded-secrets", "src/config.ts", 4),
        ("routes-use-services", "src/routes/invoices.ts", 3),
        ("routes-require-auth", "src/routes/reports.ts", 1),
    }
    assert data["blocking"] is True


def test_check_warn_only_exits_zero(demo):
    assert main(["check", "--rule", "use-logger"]) == 0


def test_check_single_path(demo, capsys):
    assert main(["check", "src/routes/health.ts"]) == 0


def test_github_annotations(demo, capsys):
    main(["check", "--format", "github"])
    assert "::error file=src/config.ts,line=4" in capsys.readouterr().out


def test_add_manual_rule_and_list(demo, capsys):
    code = main(["add", "Never call eval", "--scope", "src/**", "--pattern", r"\beval\(",
                 "--fail", "eval(x)", "--pass", "evaluate(x)", "--yes"])
    assert code == 0
    assert (demo / ".strictor/rules/never-call-eval.toml").exists()
    main(["list"])
    assert "never-call-eval" in capsys.readouterr().out


def test_add_refuses_duplicate(demo):
    args = ["add", "Never call eval", "--pattern", "eval", "--yes"]
    assert main(args) == 0
    assert main(args) == 2


def test_stale(demo, capsys):
    assert main(["stale"]) == 0
    main(["add", "Old rule", "--scope", "legacy/**", "--pattern", "x", "--yes"])
    assert main(["stale", "--mark"]) == 1
    assert "status = 'needs_review'" in (demo / ".strictor/rules/old-rule.toml").read_text()


def test_staged_gate_blocks_and_allows(demo, git):
    assert main(["install", "--no-claude"]) == 0
    (demo / "src/routes/new.ts").write_text('import { db } from "../db";\nrequireAuth;\n')
    git(demo, "add", "src/routes/new.ts")
    blocked = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"],
                             cwd=demo, capture_output=True, text=True)
    assert blocked.returncode != 0
    assert "routes-use-services" in blocked.stdout + blocked.stderr
    (demo / "src/routes/new.ts").write_text("requireAuth;\n")
    git(demo, "add", "src/routes/new.ts")
    git(demo, "commit", "-qm", "fixed")


def test_staged_checks_index_not_working_tree(demo, git, capsys):
    (demo / "src/routes/new.ts").write_text('import { db } from "../db";\nrequireAuth;\n')
    git(demo, "add", "src/routes/new.ts")
    (demo / "src/routes/new.ts").write_text("requireAuth;\n")  # unstaged fix doesn't count
    assert main(["check", "--staged"]) == 1


def test_init_in_empty_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    assert (tmp_path / ".strictor/rules/no-hardcoded-secrets.toml").exists()
    assert main(["test"]) == 0


def test_changed_reports_only_new_and_all_shows_old(demo, capsys):
    path = demo / "src/billing/invoices.ts"
    path.write_text(path.read_text() + '\nexport const all = () => db.query("SELECT 1");\n')
    capsys.readouterr()
    assert main(["check", "--changed", "--format", "json"]) == 1
    lines = {v["line"] for v in json.loads(capsys.readouterr().out)["violations"] if v["rule"] == "billing-tenant-filter"}
    assert lines == {23}
    main(["check", "--changed", "--all", "--format", "json"])
    lines = {v["line"] for v in json.loads(capsys.readouterr().out)["violations"] if v["rule"] == "billing-tenant-filter"}
    assert lines == {13, 23}


def test_moving_old_code_is_not_new(demo):
    path = demo / "src/billing/invoices.ts"
    path.write_text("// moved things around\n\n" + path.read_text())
    assert main(["check", "--changed"]) == 0
