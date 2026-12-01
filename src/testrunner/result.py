"""The result file ``result.json`` (schema ``willinsight-testrunner-result/1``).

Same idea as the JOB_HUB runner: one file per run, the verdict plus enough evidence to judge it,
and no host paths, user names or environment values in it. Every worker (Windows PC, a machine
at home, Google Cloud) writes the same schema; the fields never name the machine's folders.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .execute import StepResult

SCHEMA = "willinsight-testrunner-result/1"


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def git_state(root: Path) -> dict[str, Any]:
    """Commit and cleanliness of the checkout under test; nulls when it is no git checkout."""

    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip()

    commit = git("rev-parse", "HEAD")
    if commit is None:
        return {"commit": None, "branch": None, "dirty": None}
    status = git("status", "--porcelain", "--", ".", ":(exclude).testrunner")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    return {"commit": commit, "branch": branch, "dirty": bool(status) if status is not None else None}


def build(
    *,
    project: str,
    run_id: str,
    verdict: str,
    steps: list[StepResult],
    started_at: str,
    finished_at: str,
    duration_s: float,
    git: dict[str, Any],
    worker: str,
    selected: list[str] | None,
) -> dict[str, Any]:
    totals: dict[str, int] = {}
    for s in steps:
        for key, n in s.counts.items():
            totals[key] = totals.get(key, 0) + n
    reasons = [f"{s.name}: {s.verdict} ({s.reason})" for s in steps if s.verdict != "PASSED"]
    return {
        "schema": SCHEMA,
        "project": project,
        "run_id": run_id,
        "verdict": verdict,
        "reasons": reasons,
        "commit": git.get("commit"),
        "branch": git.get("branch"),
        "dirty": git.get("dirty"),
        "scope": "selected" if selected else "full",
        "selected_steps": selected or None,
        "steps": [{**asdict(s), "log": f"steps/{s.name}.log"} for s in steps],
        "counts": totals,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_s": duration_s,
        "worker": worker,
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "tooling_version": __version__,
    }


def write(path: Path, data: dict[str, Any]) -> None:
    """Write atomically: a reader never sees a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def refused(*, run_id: str, reason: str, started_at: str, worker: str, merge: dict[str, Any]) -> dict[str, Any]:
    """Result of a run that could not start (merge conflict, branch moved, bad configuration)."""
    return {
        "schema": SCHEMA,
        "project": None,
        "run_id": run_id,
        "verdict": "ERROR",
        "reasons": [reason],
        "commit": None,
        "branch": None,
        "dirty": None,
        "scope": "full",
        "selected_steps": None,
        "steps": [],
        "counts": {},
        "started_at": started_at,
        "finished_at": now_iso(),
        "duration_s": 0.0,
        "worker": worker,
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "tooling_version": __version__,
        "merge": merge,
    }


def scrub(text: str, paths: dict[Path, str]) -> str:
    """Replace known host paths (longest first) and the home folder with placeholders."""
    pairs = {str(p): name for p, name in paths.items()}
    pairs.setdefault(str(Path.home()), "<home>")
    for raw in sorted(pairs, key=len, reverse=True):
        for variant in {raw, raw.replace("\\", "/")}:
            text = text.replace(variant, pairs[raw])
    return text
