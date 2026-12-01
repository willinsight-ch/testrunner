from __future__ import annotations

import json
from pathlib import Path

from testrunner.cli import main


def only_run(root: Path) -> dict:  # type: ignore[type-arg]
    (run_dir,) = (root / ".testrunner" / "runs").iterdir()
    return json.loads((run_dir / "result.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_green_run_writes_result(project) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "print('5 passed')"), ("b", "pass")])
    assert main(["run", "--project", str(root), "--quiet"]) == 0
    data = only_run(root)
    assert data["schema"] == "willinsight-testrunner-result/1"
    assert data["verdict"] == "PASSED" and data["scope"] == "full"
    assert [s["name"] for s in data["steps"]] == ["a", "b"]
    assert data["counts"] == {"passed": 5}
    assert data["steps"][0]["log"] == "steps/a.log"
    assert str(root) not in json.dumps(data)  # no host paths in the result


def test_red_step_makes_the_run_red_but_all_steps_run(project) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "import sys; sys.exit(1)"), ("b", "pass")])
    assert main(["run", "--project", str(root), "--quiet"]) == 1
    data = only_run(root)
    assert data["verdict"] == "FAILED"
    assert [s["verdict"] for s in data["steps"]] == ["FAILED", "PASSED"]
    assert data["reasons"] == ["a: FAILED (exit code 1)"]


def test_fail_fast_skips_the_rest(project) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "import sys; sys.exit(1)"), ("b", "pass")])
    assert main(["run", "--project", str(root), "--quiet", "--fail-fast"]) == 1
    assert [s["verdict"] for s in only_run(root)["steps"]] == ["FAILED", "SKIPPED"]


def test_only_runs_the_named_steps(project) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "import sys; sys.exit(1)"), ("b", "pass")])
    assert main(["run", "--project", str(root), "--quiet", "--only", "b"]) == 0
    data = only_run(root)
    assert data["scope"] == "selected" and data["selected_steps"] == ["b"]


def test_config_errors_exit_3(tmp_path: Path, project) -> None:  # type: ignore[no-untyped-def]
    assert main(["run", "--project", str(tmp_path)]) == 3
    root = project([("a", "pass")])
    assert main(["run", "--project", str(root), "--only", "zz"]) == 3


def test_list(project, capsys) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "pass")])
    assert main(["list", "--project", str(root)]) == 0
    assert "a" in capsys.readouterr().out


def test_red_step_gets_a_failure_excerpt(project) -> None:  # type: ignore[no-untyped-def]
    code = (
        "print('collecting'); print('FAILED tests/test_x.py::test_a - assert 1 == 2');"
        "print('E   assert 1 == 2'); raise SystemExit(1)"
    )
    root = project([("a", code), ("b", "pass")])
    main(["run", "--project", str(root), "--quiet"])
    steps = only_run(root)["steps"]
    assert steps[0]["excerpt"] == ["FAILED tests/test_x.py::test_a - assert 1 == 2", "E   assert 1 == 2"]
    assert steps[1]["excerpt"] == []


def test_excerpt_falls_back_to_the_last_lines(project) -> None:  # type: ignore[no-untyped-def]
    root = project([("a", "print('just some output'); raise SystemExit(2)")])
    main(["run", "--project", str(root), "--quiet"])
    assert only_run(root)["steps"][0]["excerpt"] == ["just some output"]
