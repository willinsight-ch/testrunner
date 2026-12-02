"""Runs one step: one command, its output live on the console and in a log file, with a deadline.

Works on Windows and Linux. The command is started without a shell; ``npx`` and other ``.cmd``
wrappers are found through PATH/PATHEXT. On timeout the whole process tree is stopped, so no
leftover browser or worker process keeps running.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from .config import Step

IS_WINDOWS = os.name == "nt"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_COUNT = re.compile(r"(\d+)\s+(passed|failed|skipped|errors?|xfailed|xpassed)\b", re.IGNORECASE)
_SUMMARY_TAIL_LINES = 40


@dataclass
class StepResult:
    name: str
    verdict: str
    exit_code: int | None
    duration_s: float
    reason: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    excerpt: list[str] = field(default_factory=list)


def run_step(
    step: Step,
    root: Path,
    log_path: Path,
    echo: IO[str] | None = None,
    stop: threading.Event | None = None,
) -> StepResult:
    """Run ``step`` in ``root/step.cwd``; write all output to ``log_path`` (and ``echo`` if given)."""
    started = time.monotonic()
    cwd = root / step.cwd
    if not cwd.is_dir():
        return StepResult(step.name, "ERROR", None, 0.0, f"folder '{step.cwd}' does not exist")

    env = os.environ.copy()
    env.update(step.env)
    env.setdefault("PYTHONUNBUFFERED", "1")
    # Python child processes write UTF-8 (Windows would use the console code page, e.g. cp1252)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    exe = shutil.which(step.run[0], path=env.get("PATH"))
    if exe is None:
        return StepResult(step.name, "ERROR", None, 0.0, f"command '{step.run[0]}' not found")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, object] = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True

    tail: list[str] = []
    with log_path.open("w", encoding="utf-8", newline="\n") as log:
        log.write(f"$ {' '.join(step.run)}   (cwd: {step.cwd})\n")
        log.flush()
        try:
            proc = subprocess.Popen(
                [exe, *step.run[1:]],
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **kwargs,  # type: ignore[call-overload]
            )
        except OSError as exc:
            return StepResult(step.name, "ERROR", None, 0.0, f"could not start: {exc.strerror or exc}")

        reader = threading.Thread(target=_pump, args=(proc.stdout, log, echo, tail), daemon=True)
        reader.start()
        deadline = started + step.timeout_min * 60
        verdict: str | None = None
        reason: str | None = None
        while proc.poll() is None:
            if stop is not None and stop.is_set():
                verdict, reason = "ABORTED", "interrupted"
                _kill_tree(proc)
                break
            if time.monotonic() > deadline:
                verdict, reason = "TIMEOUT", f"stopped after {step.timeout_min} min"
                _kill_tree(proc)
                break
            time.sleep(0.2)
        proc.wait()
        _stop_leftovers(proc)
        reader.join(timeout=10)

    duration = round(time.monotonic() - started, 1)
    code = proc.returncode
    if verdict is None:
        verdict = "PASSED" if code == 0 else "FAILED"
        reason = None if code == 0 else f"exit code {code}"
    return StepResult(step.name, verdict, code, duration, reason, summary_counts(tail))


def _pump(stream: IO[bytes] | None, log: IO[str], echo: IO[str] | None, tail: list[str]) -> None:
    if stream is None:
        return
    for raw in iter(stream.readline, b""):
        line = raw.decode("utf-8", errors="replace")
        log.write(line)
        log.flush()
        if echo is not None:
            echo.write(line)
            echo.flush()
        tail.append(line)
        if len(tail) > _SUMMARY_TAIL_LINES:
            del tail[0]


def summary_counts(lines: list[str]) -> dict[str, int]:
    """Best-effort test counts from the summary line of pytest, vitest or Playwright.

    Takes the last line that holds a count such as "912 passed". Never decides a verdict.
    """
    for line in reversed(lines):
        clean = _ANSI.sub("", line)
        found = _COUNT.findall(clean)
        if found:
            counts: dict[str, int] = {}
            for number, word in found:
                key = word.lower()
                key = "errors" if key.startswith("error") else key
                counts[key] = counts.get(key, 0) + int(number)
            return counts
    return {}


def _stop_leftovers(proc: subprocess.Popen[bytes]) -> None:
    """Stop processes the step left behind (e.g. a dev server), so they cannot block the next step.

    POSIX only: the step runs in its own process group, which outlives its leader. On Windows the children
    of a finished process cannot be found reliably; a timeout still stops the whole tree there.
    """
    if IS_WINDOWS:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            return
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.killpg(proc.pid, 0)
            except (ProcessLookupError, PermissionError, OSError):
                return
            time.sleep(0.1)


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()


def console() -> IO[str]:
    """stdout that never fails on characters the Windows console cannot show."""
    out = sys.stdout
    reconfigure = getattr(out, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="replace")
    return out
