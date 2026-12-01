"""Reporting to GitHub without GitHub Actions: a commit status ("check mark") and one PR comment.

Uses only the REST API (free on every plan). The token comes from ``GH_TOKEN`` / ``GITHUB_TOKEN`` or,
when neither is set, from ``gh auth token`` - so a machine that ran ``gh auth login`` once needs no
key copied by hand. Needed rights: commit statuses (write), pull requests (write), contents (read).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

API = "https://api.github.com"
STATUS_CONTEXT = "testrunner"
COMMENT_MARKER = "<!-- willinsight-testrunner -->"
_REMOTE_RE = re.compile(r"github\.com[:/]+(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$")

_STATE = {"PASSED": "success", "FAILED": "failure"}  # everything else: "error"


class GitHubError(RuntimeError):
    pass


class Transport(Protocol):
    def __call__(self, method: str, url: str, body: dict[str, Any] | None) -> Any: ...


@dataclass(frozen=True)
class PullRequest:
    number: int
    head_ref: str
    head_sha: str
    base_ref: str
    state: str
    from_fork: bool


def repo_from_remote(url: str) -> tuple[str, str]:
    m = _REMOTE_RE.search(url.strip())
    if not m:
        raise GitHubError(f"not a GitHub remote: {url!r}")
    return m["owner"], m["repo"]


def token() -> str:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    try:
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        out = None
    if out is not None and out.returncode == 0 and out.stdout.strip():
        return out.stdout.strip()
    raise GitHubError("no GitHub token: run 'gh auth login' once on this machine (or set GH_TOKEN)")


def http_transport(tok: str) -> Transport:
    def call(method: str, url: str, body: dict[str, Any] | None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {tok}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "willinsight-testrunner")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise GitHubError(f"GitHub {method} {url.removeprefix(API)} -> {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise GitHubError(f"GitHub not reachable: {exc.reason}") from exc
        return json.loads(raw) if raw else None

    return call


class GitHub:
    def __init__(self, owner: str, repo: str, transport: Transport) -> None:
        self.owner, self.repo, self._call = owner, repo, transport

    def _url(self, path: str) -> str:
        return f"{API}/repos/{self.owner}/{self.repo}/{path}"

    def pull(self, number: int) -> PullRequest:
        d = self._call("GET", self._url(f"pulls/{number}"), None)
        head_repo = (d.get("head") or {}).get("repo") or {}
        return PullRequest(
            number=int(d["number"]),
            head_ref=d["head"]["ref"],
            head_sha=d["head"]["sha"],
            base_ref=d["base"]["ref"],
            state=d["state"],
            from_fork=head_repo.get("full_name") != f"{self.owner}/{self.repo}",
        )

    def set_status(self, sha: str, state: str, description: str, context: str = STATUS_CONTEXT) -> None:
        if state not in ("pending", "success", "failure", "error"):
            raise ValueError(state)
        body = {"state": state, "description": description[:140], "context": context}
        self._call("POST", self._url(f"statuses/{sha}"), body)

    def upsert_comment(self, number: int, body: str) -> None:
        """Keep one comment per PR: edit the earlier one of this tool, or create it."""
        body = f"{COMMENT_MARKER}\n{body}"
        for page in range(1, 11):
            comments = self._call("GET", self._url(f"issues/{number}/comments?per_page=100&page={page}"), None)
            for c in comments or []:
                if COMMENT_MARKER in (c.get("body") or ""):
                    self._call("PATCH", self._url(f"issues/comments/{c['id']}"), {"body": body})
                    return
            if not comments or len(comments) < 100:
                break
        self._call("POST", self._url(f"issues/{number}/comments"), {"body": body})


def status_for(data: dict[str, Any]) -> tuple[str, str]:
    """Commit status state and its one-line description for a result."""
    v = data.get("verdict", "ERROR")
    parts = [v]
    counts = data.get("counts") or {}
    if counts:
        parts.append(", ".join(f"{n} {k}" for k, n in counts.items()))
    if data.get("duration_s"):
        parts.append(f"{round(float(data['duration_s']) / 60, 1)} min")
    parts.append(f"on {data.get('worker', '?')}")
    return _STATE.get(v, "error"), " · ".join(parts)


def comment_for(data: dict[str, Any]) -> str:
    v = data.get("verdict", "ERROR")
    icon = "✅" if v == "PASSED" else "❌"
    m = data.get("merge") or {}
    lines = [f"### {icon} testrunner: {v}", ""]
    if m.get("base_commit"):
        lines.append(
            f"Tested **{m.get('base')} + {m.get('branch')}** "
            f"(`{m['base_commit'][:7]}` + `{m['head_commit'][:7]}`), never pushed."
        )
    elif m:
        lines.append(f"Tested **{m.get('base')} + {m.get('branch')}**.")
    lines.append(f"Worker `{data.get('worker')}` · {data.get('platform')} · run `{data.get('run_id')}`")
    lines.append("")
    steps = data.get("steps") or []
    if steps:
        lines += ["| Step | Verdict | Time | Tests |", "|---|---|---|---|"]
        for s in steps:
            counts = ", ".join(f"{n} {k}" for k, n in (s.get("counts") or {}).items()) or "-"
            lines.append(f"| {s['name']} | {s['verdict']} | {round(float(s['duration_s']))} s | {counts} |")
        lines.append("")
    for r in data.get("reasons") or []:
        lines.append(f"- {r}")
    fence = "`" * 3
    for s in steps:
        if s.get("excerpt"):
            text = "\n".join(s["excerpt"]).replace(fence, "` ` `")
            lines += ["", f"<details><summary>{s['name']}: what failed</summary>", "", fence, text, fence, "</details>"]
    lines += ["", f"_willinsight testrunner {data.get('tooling_version')} · no GitHub Actions used_"]
    return "\n".join(lines)
