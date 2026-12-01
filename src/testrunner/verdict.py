"""Verdict rules (taken over from the JOB_HUB test runner): only PASSED is green.

Step verdicts:
* ``PASSED``  - the command ended with exit code 0
* ``FAILED``  - the command ended with another exit code (tests red, lint findings, ...)
* ``TIMEOUT`` - the step ran past its ``timeout_min`` and was stopped
* ``ERROR``   - the step could not run at all (command not found, folder missing, start failed)
* ``SKIPPED`` - not run, because ``--fail-fast`` stopped the run after an earlier non-green step
* ``ABORTED`` - the run was interrupted (Ctrl+C)

The run verdict is the worst step verdict. No rule ever turns a non-green step green.
"""

from __future__ import annotations

from collections.abc import Iterable

STEP_VERDICTS = ("PASSED", "FAILED", "TIMEOUT", "ERROR", "SKIPPED", "ABORTED")

# worst first
_ORDER = ("ABORTED", "ERROR", "TIMEOUT", "FAILED", "SKIPPED", "PASSED")


def combine(step_verdicts: Iterable[str]) -> str:
    """The run verdict. An empty run is ERROR, never PASSED."""
    verdicts = list(step_verdicts)
    for v in verdicts:
        if v not in STEP_VERDICTS:
            raise ValueError(f"unknown step verdict {v!r}")
    if not verdicts:
        return "ERROR"
    for candidate in _ORDER:
        if candidate in verdicts:
            # a run with only PASSED and SKIPPED steps would hide a skipped step: never green
            if candidate == "SKIPPED":
                return "ERROR"
            return candidate
    raise AssertionError("unreachable")


def exit_code(run_verdict: str) -> int:
    """Process exit code of the CLI: 0 green, 1 red tests, 2 anything else."""
    if run_verdict == "PASSED":
        return 0
    if run_verdict == "FAILED":
        return 1
    return 2
