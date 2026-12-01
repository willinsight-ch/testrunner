"""«main + Branch»: build the state that a merge would produce, in a separate folder, never pushed.

The merge happens in a throw-away git worktree of the project's own clone, outside the project
folder (so the project's own tools never see it). Nothing is pushed, the project's checkout and
branches stay untouched, and the worktree is removed afterwards.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

_GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "testrunner",
    "GIT_AUTHOR_EMAIL": "testrunner@localhost",
    "GIT_COMMITTER_NAME": "testrunner",
    "GIT_COMMITTER_EMAIL": "testrunner@localhost",
}


class MergeError(RuntimeError):
    """The merged state could not be built; ``conflict`` tells a merge conflict from other failures."""

    def __init__(self, message: str, *, conflict: bool = False) -> None:
        super().__init__(message)
        self.conflict = conflict


@dataclass(frozen=True)
class Merged:
    path: Path
    base: str
    branch: str
    base_commit: str
    head_commit: str
    merged_commit: str

    def as_dict(self) -> dict[str, str]:
        return {
            "base": self.base,
            "branch": self.branch,
            "base_commit": self.base_commit,
            "head_commit": self.head_commit,
            "merged_commit": self.merged_commit,
        }


def default_workdir() -> Path:
    return Path(tempfile.gettempdir()) / "testrunner-work"


def prepare(
    repo: Path,
    branch: str,
    *,
    base: str = "main",
    remote: str = "origin",
    workdir: Path | None = None,
    name: str,
    fetch: bool = True,
    expect_head: str | None = None,
) -> Merged:
    """Fetch ``base`` and ``branch`` from ``remote`` and merge them in a new worktree ``workdir/name``.

    ``expect_head`` (optional) is the commit the branch must point to, e.g. the PR's head commit;
    if the branch moved in the meantime, the run is refused instead of testing another commit.
    """
    for ref in (base, branch):
        if ref.startswith("-") or not ref or " " in ref:
            raise MergeError(f"invalid branch name {ref!r}")
    target = (workdir or default_workdir()) / name
    if target.exists():
        raise MergeError(f"work folder {target.name} already exists")

    if fetch:
        _git(repo, "fetch", "--no-tags", remote, f"+refs/heads/{base}:refs/remotes/{remote}/{base}",
             f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}")  # fmt: skip
    base_commit = _rev(repo, f"refs/remotes/{remote}/{base}")
    head_commit = _rev(repo, f"refs/remotes/{remote}/{branch}")
    if expect_head and head_commit != expect_head:
        raise MergeError(f"branch {branch} is at {head_commit[:12]}, expected {expect_head[:12]}")

    target.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "--detach", str(target), base_commit)
    try:
        try:
            _git(
                target,
                "merge",
                "--no-ff",
                "--no-edit",
                "-m",
                f"testrunner: {branch} into {base}",
                head_commit,
            )
        except MergeError as exc:
            _git(target, "merge", "--abort", check=False)
            if "CONFLICT" in str(exc) or "Automatic merge failed" in str(exc):
                raise MergeError(f"merge conflict between {base} and {branch}", conflict=True) from exc
            raise
        merged_commit = _rev(target, "HEAD")
    except BaseException:
        cleanup(repo, target)
        raise
    return Merged(target, base, branch, base_commit, head_commit, merged_commit)


def cleanup(repo: Path, path: Path) -> None:
    """Remove the worktree; never fails the run."""
    _git(repo, "worktree", "remove", "--force", str(path), check=False)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    _git(repo, "worktree", "prune", check=False)


def _rev(cwd: Path, ref: str) -> str:
    return _git(cwd, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def _git(cwd: Path, *args: str, check: bool = True) -> str:
    env = os.environ.copy()
    env.update(_GIT_IDENTITY)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=600, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        if check:
            raise MergeError(f"git {args[0]} could not run: {exc}") from exc
        return ""
    if check and proc.returncode != 0:
        detail = (proc.stdout + proc.stderr).strip().splitlines()
        raise MergeError(f"git {args[0]} failed: {' '.join(detail[-3:])}")
    return proc.stdout
