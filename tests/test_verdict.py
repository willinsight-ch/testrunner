from __future__ import annotations

import pytest

from testrunner.verdict import combine, exit_code


@pytest.mark.parametrize(
    "steps, expected",
    [
        (["PASSED", "PASSED"], "PASSED"),
        (["PASSED", "FAILED"], "FAILED"),
        (["FAILED", "TIMEOUT"], "TIMEOUT"),
        (["TIMEOUT", "ERROR", "PASSED"], "ERROR"),
        (["ERROR", "ABORTED"], "ABORTED"),
        (["FAILED", "SKIPPED"], "FAILED"),
        (["PASSED", "SKIPPED"], "ERROR"),  # a skipped step never lets a run look green
        ([], "ERROR"),
    ],
)
def test_run_verdict_is_the_worst_step(steps: list[str], expected: str) -> None:
    assert combine(steps) == expected


def test_unknown_step_verdict_is_a_bug() -> None:
    with pytest.raises(ValueError):
        combine(["GREEN"])


def test_exit_codes() -> None:
    assert [exit_code(v) for v in ("PASSED", "FAILED", "ERROR", "TIMEOUT")] == [0, 1, 2, 2]
