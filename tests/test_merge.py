from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testrunner import merge
from testrunner.cli import main

PY = sys.executable
ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@x",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@x",
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout


def write_config(root: Path, code: str) -> None:
    run = json.dumps([PY, "-c", code])
    (root / "testrunner.toml").write_text(
        f'[project]\nname = "demo"\n\n[[steps]]\nname = "check"\nrun = {run}\n', encoding="utf-8"
    )


@pytest.fixture
def repos(tmp_path: Path) -> tuple[Path, Path]:
    """A bare 'remote' with main and a feature branch, and a clone of it as the project."""
    remote = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", "-q", str(remote), str(seed))
    (seed / ".gitignore").write_text(".testrunner/\n")
    # the check passes only when both files exist: i.e. only in «main + feature»
    write_config(seed, "import os, sys; sys.exit(0 if os.path.exists('a.txt') and os.path.exists('b.txt') else 1)")
    (seed / "a.txt").write_text("v1\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "init")
    git(seed, "push", "-q", "origin", "main")
    git(seed, "checkout", "-q", "-b", "feature")
    (seed / "b.txt").write_text("feature\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "feature")
    git(seed, "push", "-q", "origin", "feature")
    project = tmp_path / "project"
    git(tmp_path, "clone", "-q", str(remote), str(project))
    return seed, project


def run_merge(project: Path, tmp_path: Path, *extra: str) -> tuple[int, dict]:  # type: ignore[type-arg]
    work = tmp_path / "work"
    code = main(["merge", "--project", str(project), "--branch", "feature", "--workdir", str(work), "--quiet", *extra])
    (run_dir,) = (project / ".testrunner" / "runs").iterdir()
    return code, json.loads((run_dir / "result.json").read_text(encoding="utf-8"))


def test_merge_tests_main_plus_branch_and_cleans_up(repos, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    seed, project = repos
    head_before = git(project, "rev-parse", "HEAD")
    code, data = run_merge(project, tmp_path)
    assert code == 0, data
    assert data["verdict"] == "PASSED"
    m = data["merge"]
    assert m["base"] == "main" and m["branch"] == "feature"
    assert m["head_commit"] == git(seed, "rev-parse", "feature").strip()
    assert data["commit"] == m["merged_commit"] != m["head_commit"]
    # nothing changed in the project checkout, nothing left behind, nothing pushed
    assert git(project, "rev-parse", "HEAD") == head_before
    assert git(project, "status", "--porcelain") == ""
    assert list((tmp_path / "work").iterdir()) == []
    assert "testrunner" not in git(seed, "log", "--oneline", "origin/main")


def test_branch_is_tested_against_the_newest_main(repos, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    seed, project = repos
    git(seed, "checkout", "-q", "main")
    write_config(seed, "import sys; sys.exit(1)")  # main got red in the meantime
    git(seed, "commit", "-q", "-am", "break main")
    git(seed, "push", "-q", "origin", "main")
    code, data = run_merge(project, tmp_path)
    assert (code, data["verdict"]) == (1, "FAILED")


def test_conflict_is_an_error_without_run(repos, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    seed, project = repos
    git(seed, "checkout", "-q", "main")
    (seed / "b.txt").write_text("main\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "conflicting b.txt")
    git(seed, "push", "-q", "origin", "main")
    code, data = run_merge(project, tmp_path)
    assert code == 2
    assert data["verdict"] == "ERROR" and data["merge"]["conflict"] is True
    assert "merge conflict" in data["reasons"][0]
    assert data["steps"] == []
    assert list((tmp_path / "work").iterdir()) == []


def test_moved_branch_is_refused(repos, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, project = repos
    code, data = run_merge(project, tmp_path, "--expect-head", "0" * 40)
    assert code == 2 and "expected 000000000000" in data["reasons"][0]
    assert str(tmp_path) not in json.dumps(data)


def test_bad_branch_names_are_refused(tmp_path: Path) -> None:
    with pytest.raises(merge.MergeError, match="invalid branch"):
        merge.prepare(tmp_path, "--upload-pack=x", name="r")


def test_external_config_overrides_the_branch_config(repos, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, project = repos
    other = tmp_path / "other.toml"
    write_config(other.parent, "import sys; sys.exit(3)")
    (other.parent / "testrunner.toml").rename(other)
    code, data = run_merge(project, tmp_path, "--config", str(other))
    assert (code, data["verdict"]) == (1, "FAILED")
