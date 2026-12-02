from __future__ import annotations

import io
import sys
import time
from pathlib import Path

import pytest

from testrunner.config import Step
from testrunner.execute import run_step, summary_counts

PY = sys.executable


def step(code: str, **kw) -> Step:  # type: ignore[no-untyped-def]
    return Step(name="s", run=(PY, "-c", code), **kw)


def test_passing_step_logs_and_echoes(tmp_path: Path) -> None:
    echo = io.StringIO()
    log = tmp_path / "out" / "s.log"
    res = run_step(step("print('hello ü'); print('== 3 passed, 1 skipped in 0.1s ==')"), tmp_path, log, echo=echo)
    assert (res.verdict, res.exit_code, res.reason) == ("PASSED", 0, None)
    assert res.counts == {"passed": 3, "skipped": 1}
    assert "hello ü" in log.read_text(encoding="utf-8")
    assert "hello ü" in echo.getvalue()


def test_nonzero_exit_is_failed(tmp_path: Path) -> None:
    res = run_step(step("import sys; print('1 failed, 2 passed'); sys.exit(4)"), tmp_path, tmp_path / "l")
    assert (res.verdict, res.exit_code, res.reason) == ("FAILED", 4, "exit code 4")
    assert res.counts == {"failed": 1, "passed": 2}


def test_missing_command_is_error(tmp_path: Path) -> None:
    res = run_step(Step(name="s", run=("no-such-tool-xyz",)), tmp_path, tmp_path / "l")
    assert res.verdict == "ERROR" and "not found" in (res.reason or "")


def test_missing_folder_is_error(tmp_path: Path) -> None:
    res = run_step(step("pass", cwd="nope"), tmp_path, tmp_path / "l")
    assert res.verdict == "ERROR" and "does not exist" in (res.reason or "")


def test_cwd_and_env_are_applied(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    code = "import os, sys;sys.exit(0 if os.path.basename(os.getcwd()) == 'sub' and os.environ['X'] == '1' else 1)"
    assert run_step(step(code, cwd="sub", env={"X": "1"}), tmp_path, tmp_path / "l").verdict == "PASSED"


def test_timeout_stops_the_whole_tree(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # a child that would outlive its parent: the tree kill must stop both
    marker = tmp_path / "child-alive"
    child = f"import time, pathlib; time.sleep(3); pathlib.Path(r'{marker}').touch()"
    spawn = f"subprocess.Popen([sys.executable, '-c', {child!r}])"
    code = f"import subprocess, sys, time; {spawn}; time.sleep(60)"
    monkeypatch.setattr("testrunner.execute.time.monotonic", _fast_clock())
    res = run_step(step(code, timeout_min=1), tmp_path, tmp_path / "l")
    assert res.verdict == "TIMEOUT"
    time.sleep(4)
    assert not marker.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX; Windows cleans up by job")
def test_leftover_children_are_stopped_when_the_step_ends(tmp_path: Path) -> None:
    # e.g. a dev server started by a test tool that outlives it: it must not block the next step
    marker = tmp_path / "child-alive"
    child = f"import time, pathlib; time.sleep(3); pathlib.Path(r'{marker}').touch()"
    code = (
        "import subprocess, sys; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )
    res = run_step(step(code), tmp_path, tmp_path / "l")
    assert res.verdict == "PASSED"
    time.sleep(4)
    assert not marker.exists()


def _fast_clock():  # type: ignore[no-untyped-def]
    real = time.monotonic
    start = real()
    # 1 real second counts as 60 seconds, so a 1-minute deadline passes after ~1 s
    return lambda: start + (real() - start) * 60


def test_summary_counts_reads_the_last_summary_line() -> None:
    vitest = [
        " Test Files  5 passed (5)\n",
        "      Tests  \x1b[32m42 passed\x1b[39m (42)\n",
        "   Duration  3s\n",
    ]
    assert summary_counts(vitest) == {"passed": 42}
    assert summary_counts(["== 2 failed, 910 passed, 3 errors in 30s ==\n"]) == {
        "failed": 2,
        "passed": 910,
        "errors": 3,
    }
    assert summary_counts(["nothing here\n"]) == {}


def test_python_children_write_utf8(tmp_path: Path) -> None:
    log = tmp_path / "l"
    code = "import sys; sys.stdout.write('gültig\\n')"
    assert run_step(step(code), tmp_path, log).verdict == "PASSED"
    assert "gültig" in log.read_text(encoding="utf-8")
