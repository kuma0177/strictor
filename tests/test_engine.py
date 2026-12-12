import pytest

from strictor import engine
from strictor.paths import glob_match
from strictor.rules import RuleError, from_dict, to_toml
import tomllib


def make(**check):
    return from_dict({"id": "r", "rule": "test rule", "scope": ["src/**"], "check": check})


@pytest.mark.parametrize("path,pattern,expected", [
    ("src/billing/a.ts", "src/billing/**", True),
    ("src/billing/deep/a.ts", "src/billing/**", True),
    ("src/other/a.ts", "src/billing/**", False),
    ("a.py", "**/*.py", True),
    ("x/y/a.py", "**/*.py", True),
    ("x/y/a.pyc", "**/*.py", False),
    ("src/a.ts", "src/*.{ts,tsx}", True),
    ("src/a.tsx", "src/*.{ts,tsx}", True),
    ("src/sub/a.ts", "src/*.ts", False),
    ("src/routes/x.ts", "src/routes/", True),
])
def test_glob(path, pattern, expected):
    assert glob_match(path, pattern) is expected


def test_pattern_and_unless_window():
    rule = make(pattern=r"db\.query\(", unless="tenant_id", window=1)
    text = "db.query(\n  'SELECT ... WHERE tenant_id = $1')\n\n\ndb.query('SELECT 1')\n"
    found = engine.check_text(rule, text)
    assert [v.line for v in found] == [5]


def test_require():
    rule = make(require=r"requireAuth")
    assert engine.check_text(rule, "router.get('/', h)")
    assert not engine.check_text(rule, "router.get('/', requireAuth, h)")


def test_ignore_comments():
    rule = make(pattern="console\\.log")
    assert not engine.check_text(rule, "console.log(1) // strictor-ignore")
    assert not engine.check_text(rule, "// strictor-ignore: r\nconsole.log(1)")
    assert engine.check_text(rule, "// strictor-ignore: other-rule\nconsole.log(1)")


def test_validation_errors():
    with pytest.raises(RuleError):
        make()  # no pattern or require
    with pytest.raises(RuleError):
        make(pattern="(unclosed")
    with pytest.raises(RuleError):
        from_dict({"id": "Bad Id", "rule": "x", "scope": ["**"], "check": {"pattern": "x"}})


def test_toml_round_trip_with_awkward_strings():
    rule = from_dict({
        "id": "quotes", "rule": "Don't do it", "scope": ["src/**"], "message": 'say "no"',
        "check": {"pattern": r"it's\s+\"bad\"", "unless": r"\bok\b", "window": 2},
        "examples": {"fail": ["it's \"bad\""], "pass": ["it's fine"]},
    })
    again = from_dict(tomllib.loads(to_toml(rule)))
    for field in ("rule", "message", "pattern", "unless", "window", "fail_examples", "pass_examples"):
        assert getattr(again, field) == getattr(rule, field)
    assert all(r.ok for r in engine.run_examples(again))
