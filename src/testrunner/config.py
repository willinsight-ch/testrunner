"""Project configuration: ``testrunner.toml`` in the root of the project under test.

The file says which steps make up the project's full test suite. Every step is one command,
given as a list of words (no shell), so it runs the same on Windows and Linux.

```toml
[project]
name = "multichannel-lab"

[[steps]]
name = "backend-pytest"
cwd = "backend"
run = ["uv", "run", "pytest", "-q"]
timeout_min = 30
```

The check is strict: an unknown key is an error, so a typo never silently drops a setting.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

CONFIG_NAME = "testrunner.toml"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
DEFAULT_TIMEOUT_MIN = 30
MAX_TIMEOUT_MIN = 600

_PROJECT_KEYS = {"name"}
_STEP_KEYS = {"name", "run", "cwd", "timeout_min", "env"}


class ConfigError(ValueError):
    """The configuration file is missing or invalid."""


@dataclass(frozen=True)
class Step:
    name: str
    run: tuple[str, ...]
    cwd: str = "."
    timeout_min: int = DEFAULT_TIMEOUT_MIN
    env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    project: str
    steps: tuple[Step, ...]

    def select(self, names: list[str] | None) -> tuple[Step, ...]:
        """The steps to run: all, or the named ones in configuration order."""
        if not names:
            return self.steps
        known = {s.name for s in self.steps}
        unknown = [n for n in names if n not in known]
        if unknown:
            raise ConfigError(f"unknown step(s): {', '.join(unknown)} (known: {', '.join(sorted(known))})")
        return tuple(s for s in self.steps if s.name in names)


def load(path: Path) -> Config:
    if not path.is_file():
        raise ConfigError(f"{path.name} not found in the project root")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name} is not valid TOML: {exc}") from exc
    return parse(data)


def parse(data: dict[str, Any]) -> Config:
    _no_unknown(data, {"project", "steps"}, "top level")
    project = data.get("project")
    if not isinstance(project, dict):
        raise ConfigError("[project] is missing")
    _no_unknown(project, _PROJECT_KEYS, "[project]")
    name = project.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ConfigError("[project] name must be 1-64 letters, digits, '.', '_' or '-'")

    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ConfigError("at least one [[steps]] entry is needed")
    steps = tuple(_step(i, raw) for i, raw in enumerate(raw_steps, start=1))
    seen: set[str] = set()
    for step in steps:
        if step.name in seen:
            raise ConfigError(f"step name '{step.name}' is used twice")
        seen.add(step.name)
    return Config(project=name, steps=steps)


def _step(index: int, raw: Any) -> Step:
    where = f"[[steps]] #{index}"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a table")
    _no_unknown(raw, _STEP_KEYS, where)
    name = raw.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ConfigError(f"{where}: name must be 1-64 letters, digits, '.', '_' or '-'")
    where = f"step '{name}'"

    run = raw.get("run")
    if not isinstance(run, list) or not run or not all(isinstance(w, str) and w for w in run):
        raise ConfigError(f'{where}: run must be a non-empty list of words, e.g. ["uv", "run", "pytest"]')

    cwd = raw.get("cwd", ".")
    if not isinstance(cwd, str) or not _is_inside(cwd):
        raise ConfigError(f"{where}: cwd must be a relative path inside the project (no '..', no drive)")

    timeout = raw.get("timeout_min", DEFAULT_TIMEOUT_MIN)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= MAX_TIMEOUT_MIN:
        raise ConfigError(f"{where}: timeout_min must be a whole number from 1 to {MAX_TIMEOUT_MIN}")

    env = raw.get("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    ):
        raise ConfigError(f"{where}: env must be a table of text values")

    return Step(name=name, run=tuple(run), cwd=cwd, timeout_min=timeout, env=dict(env))


def _is_inside(cwd: str) -> bool:
    p = PurePosixPath(cwd.replace("\\", "/"))
    return not p.is_absolute() and ".." not in p.parts and ":" not in cwd


def _no_unknown(table: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")
