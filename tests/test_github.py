from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from testrunner import github
from testrunner.cli import main
from tests.test_merge import repos  # noqa: F401  (fixture)


class FakeGitHub:
    def __init__(self, pr: dict[str, Any], comments: list[dict[str, Any]] | None = None) -> None:
        self.pr = pr
        self.comments = comments or []
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, url: str, body: dict[str, Any] | None) -> Any:
        path = url.removeprefix(github.API + "/repos/o/r/")
        self.calls.append((method, path, body))
        if method == "GET" and path.startswith("pulls/"):
            return self.pr
        if method == "GET" and "/comments" in path:
            return self.comments
        return {}

    def statuses(self) -> list[dict[str, Any]]:
        return [b for m, p, b in self.calls if m == "POST" and p.startswith("statuses/")]


def pr_json(head_ref: str, sha: str, *, state: str = "open", fork: bool = False) -> dict[str, Any]:
    return {
        "number": 7,
        "state": state,
        "head": {"ref": head_ref, "sha": sha, "repo": {"full_name": "x/fork" if fork else "o/r"}},
        "base": {"ref": "main"},
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/willinsight-ch/multichannel-lab.git",
        "git@github.com:willinsight-ch/multichannel-lab.git",
        "https://github.com/willinsight-ch/multichannel-lab",
    ],
)
def test_repo_from_remote(url: str) -> None:
    assert github.repo_from_remote(url) == ("willinsight-ch", "multichannel-lab")


def test_repo_from_remote_refuses_other_hosts() -> None:
    with pytest.raises(github.GitHubError):
        github.repo_from_remote("https://gitlab.com/a/b.git")


def test_status_texts() -> None:
    state, desc = github.status_for(
        {"verdict": "PASSED", "counts": {"passed": 912, "skipped": 2}, "duration_s": 201, "worker": "pc"}
    )
    assert state == "success" and desc == "PASSED · 912 passed, 2 skipped · 3.4 min · on pc"
    assert github.status_for({"verdict": "FAILED", "worker": "pc"})[0] == "failure"
    assert github.status_for({"verdict": "TIMEOUT", "worker": "pc"})[0] == "error"


def test_comment_is_updated_not_duplicated() -> None:
    fake = FakeGitHub(pr_json("f", "a" * 40), comments=[{"id": 5, "body": f"{github.COMMENT_MARKER}\nold"}])
    github.GitHub("o", "r", fake).upsert_comment(7, "new")
    assert ("PATCH", "issues/comments/5", {"body": f"{github.COMMENT_MARKER}\nnew"}) in fake.calls
    assert not [c for c in fake.calls if c[0] == "POST"]


def test_token_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "t1")
    assert github.token() == "t1"


def run_pr(monkeypatch: pytest.MonkeyPatch, fake: FakeGitHub, project: Path, tmp_path: Path) -> tuple[int, Any]:
    monkeypatch.setattr(github, "token", lambda: "t")
    monkeypatch.setattr(github, "http_transport", lambda tok: fake)
    code = main(
        ["pr", "7", "--repo", "o/r", "--project", str(project), "--workdir", str(tmp_path / "w"), "--quiet",
         "--worker", "pc"]
    )  # fmt: skip
    runs = project / ".testrunner" / "runs"
    data = json.loads(next(runs.iterdir()).joinpath("result.json").read_text()) if runs.exists() else None
    return code, data


def test_pr_is_tested_and_reported(repos, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    seed, project = repos
    sha = github_sha(seed)
    fake = FakeGitHub(pr_json("feature", sha))
    code, data = run_pr(monkeypatch, fake, project, tmp_path)
    assert code == 0 and data["verdict"] == "PASSED"
    assert data["pull_request"] == {"repo": "o/r", "number": 7, "head_sha": sha}
    statuses = fake.statuses()
    assert [s["state"] for s in statuses] == ["pending", "success"]
    assert statuses[0]["description"] == "running on pc"
    assert all(s["context"] == "testrunner" for s in statuses)
    assert any(m == "POST" and p == "issues/7/comments" for m, p, _ in fake.calls)
    assert all(p.startswith(f"statuses/{sha}") for m, p, _ in fake.calls if p.startswith("statuses/"))


def test_moved_pr_head_reports_error(repos, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _, project = repos
    fake = FakeGitHub(pr_json("feature", "b" * 40))
    code, data = run_pr(monkeypatch, fake, project, tmp_path)
    assert code == 2 and data["verdict"] == "ERROR"
    assert [s["state"] for s in fake.statuses()] == ["pending", "error"]


@pytest.mark.parametrize("kw", [{"state": "closed"}, {"fork": True}])
def test_closed_or_fork_pr_is_not_tested(repos, monkeypatch, tmp_path: Path, kw) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _, project = repos
    fake = FakeGitHub(pr_json("feature", "a" * 40, **kw))
    code, data = run_pr(monkeypatch, fake, project, tmp_path)
    assert code == 2 and data is None and fake.statuses() == []


def github_sha(seed: Path) -> str:
    from tests.test_merge import git

    return git(seed, "rev-parse", "feature").strip()


def test_comment_shows_failure_excerpt() -> None:
    data = {
        "verdict": "FAILED",
        "steps": [
            {"name": "a", "verdict": "FAILED", "duration_s": 1, "counts": {}, "excerpt": ["E   boom " + "`" * 3 + "x"]}
        ],
        "worker": "pc",
    }
    body = github.comment_for(data)
    assert "<details><summary>a: what failed</summary>" in body
    assert "E   boom ` ` `x" in body
