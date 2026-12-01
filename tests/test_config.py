from __future__ import annotations

from typing import Any

import pytest

from testrunner.config import ConfigError, parse


def base(**step: Any) -> dict[str, Any]:
    s = {"name": "unit", "run": ["pytest"]} | step
    return {"project": {"name": "demo"}, "steps": [s]}


def test_minimal_config_gets_defaults() -> None:
    cfg = parse(base())
    assert cfg.project == "demo"
    (s,) = cfg.steps
    assert (s.cwd, s.timeout_min, s.env, s.run) == (".", 30, {}, ("pytest",))


@pytest.mark.parametrize(
    "data, fragment",
    [
        ({"steps": [{"name": "a", "run": ["x"]}]}, "[project] is missing"),
        ({"project": {"name": "demo"}}, "at least one"),
        ({"project": {"name": "demo", "owner": "x"}, "steps": [{"name": "a", "run": ["x"]}]}, "unknown key"),
        (base(shell=True), "unknown key"),
        (base(run="pytest -q"), "list of words"),
        (base(run=[]), "list of words"),
        (base(cwd="../other"), "inside the project"),
        (base(cwd="/etc"), "inside the project"),
        (base(cwd="C:\\x"), "inside the project"),
        (base(timeout_min=0), "timeout_min"),
        (base(timeout_min=True), "timeout_min"),
        (base(env={"A": 1}), "env"),
        (base(name="has space"), "name must be"),
    ],
)
def test_invalid_configs_are_refused(data: dict[str, Any], fragment: str) -> None:
    with pytest.raises(ConfigError, match=None) as exc:
        parse(data)
    assert fragment in str(exc.value)


def test_duplicate_step_names_are_refused() -> None:
    data = base()
    data["steps"].append({"name": "unit", "run": ["x"]})
    with pytest.raises(ConfigError, match="used twice"):
        parse(data)


def test_select_keeps_config_order_and_refuses_unknown() -> None:
    data = {"project": {"name": "d"}, "steps": [{"name": n, "run": ["x"]} for n in ("a", "b", "c")]}
    cfg = parse(data)
    assert [s.name for s in cfg.select(["c", "a"])] == ["a", "c"]
    assert len(cfg.select(None)) == 3
    with pytest.raises(ConfigError, match="unknown step"):
        cfg.select(["zz"])
