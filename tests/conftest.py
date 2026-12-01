from __future__ import annotations

import sys
from pathlib import Path

import pytest

PY = sys.executable


def toml_list(words: list[str]) -> str:
    return "[" + ", ".join('"' + w.replace("\\", "\\\\").replace('"', '\\"') + '"' for w in words) + "]"


@pytest.fixture
def project(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Returns a function that writes testrunner.toml with python one-liner steps."""

    def make(steps: list[tuple[str, str]], extra: str = "") -> Path:
        body = '[project]\nname = "demo"\n'
        for name, code in steps:
            body += f'\n[[steps]]\nname = "{name}"\nrun = {toml_list([PY, "-c", code])}\n{extra}'
        (tmp_path / "testrunner.toml").write_text(body, encoding="utf-8")
        return tmp_path

    return make
