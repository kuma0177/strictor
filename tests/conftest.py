import shutil
import subprocess
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent / "examples" / "saas-api"


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True,
                   capture_output=True)


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """A fresh git repo copy of the demo project, with the cwd inside it."""
    dest = tmp_path / "demo"
    shutil.copytree(DEMO, dest)
    _git(dest, "init", "-q")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-qm", "init", "--no-verify")
    monkeypatch.chdir(dest)
    monkeypatch.setenv("NO_COLOR", "1")
    return dest


@pytest.fixture
def git():
    return _git
