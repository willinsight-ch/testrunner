"""Command line: ``testrunner run`` and ``testrunner list``.

Run it in the root of the project under test (the folder with ``testrunner.toml``)::

    uv run --project <testrunner checkout> testrunner run
    testrunner run --only backend-pytest,backend-ruff     # re-run only what failed
"""

from __future__ import annotations

import argparse
import secrets
import signal
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from . import __version__, result, verdict
from .config import CONFIG_NAME, Config, ConfigError, load
from .execute import StepResult, console, run_step

EXIT_CONFIG = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="testrunner", description="Generic test runner for willinsight projects"
    )
    parser.add_argument("--version", action="version", version=f"testrunner {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run the project's test steps and write result.json")
    p_run.add_argument(
        "--project", type=Path, default=Path.cwd(), help="project root (default: current folder)"
    )
    p_run.add_argument("--only", default="", help="comma-separated step names (default: all steps)")
    p_run.add_argument("--fail-fast", action="store_true", help="stop after the first step that is not green")
    p_run.add_argument("--results", type=Path, help="results folder (default: <project>/.testrunner/runs)")
    p_run.add_argument("--worker", default="local", help="name of this worker, written into the result")
    p_run.add_argument("--quiet", action="store_true", help="do not echo the step output, only the summary")

    p_list = sub.add_parser("list", help="show the configured steps")
    p_list.add_argument("--project", type=Path, default=Path.cwd())

    args = parser.parse_args(argv)
    out = console()
    try:
        config = load(args.project / CONFIG_NAME)
    except ConfigError as exc:
        print(f"[testrunner] configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    if args.command == "list":
        for s in config.steps:
            print(f"{s.name:24} {s.cwd:16} {s.timeout_min:4} min  {' '.join(s.run)}", file=out)
        return 0
    return _run(args, config, out)


def _run(args: argparse.Namespace, config: Config, out: object) -> int:
    only = [n.strip() for n in args.only.split(",") if n.strip()]
    try:
        steps = config.select(only)
    except ConfigError as exc:
        print(f"[testrunner] {exc}", file=sys.stderr)
        return EXIT_CONFIG

    root: Path = args.project.resolve()
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    run_dir = (args.results or root / ".testrunner" / "runs") / run_id
    stop = threading.Event()
    previous = signal.signal(signal.SIGINT, _on_interrupt(stop))

    started_at = result.now_iso()
    t0 = time.monotonic()
    git = result.git_state(root)
    echo = None if args.quiet else out
    _say(out, f"project {config.project} · commit {(git['commit'] or '-')[:12]} · run {run_id}")
    results: list[StepResult] = []
    try:
        for step in steps:
            if stop.is_set() or (args.fail_fast and results and results[-1].verdict != "PASSED"):
                results.append(StepResult(step.name, "SKIPPED", None, 0.0, "not run"))
                continue
            _say(out, f"▶ {step.name}  ({' '.join(step.run)})")
            res = run_step(step, root, run_dir / "steps" / f"{step.name}.log", echo=echo, stop=stop)  # type: ignore[arg-type]
            results.append(res)
            _say(
                out,
                f"{_mark(res.verdict)} {step.name}: {res.verdict} in {res.duration_s:.0f}s"
                + (f" · {res.reason}" if res.reason else "")
                + _counts(res.counts),
            )
    finally:
        signal.signal(signal.SIGINT, previous)

    run_verdict = verdict.combine(r.verdict for r in results)
    data = result.build(
        project=config.project,
        run_id=run_id,
        verdict=run_verdict,
        steps=results,
        started_at=started_at,
        finished_at=result.now_iso(),
        duration_s=round(time.monotonic() - t0, 1),
        git=git,
        worker=args.worker,
        selected=only or None,
    )
    result.write(run_dir / "result.json", data)

    _say(out, "")
    for r in results:
        _say(out, f"  {_mark(r.verdict)} {r.name:24} {r.verdict:8} {r.duration_s:7.0f}s{_counts(r.counts)}")
    _say(out, f"{_mark(run_verdict)} {run_verdict} · {len(results)} steps · {data['duration_s']:.0f}s")
    if git.get("dirty"):
        _say(out, "  note: the checkout has uncommitted changes; this result is not for one exact commit")
    _say(out, f"  result: {run_dir / 'result.json'}")
    return verdict.exit_code(run_verdict)


def _on_interrupt(stop: threading.Event):  # type: ignore[no-untyped-def]
    def handler(signum: int, frame: FrameType | None) -> None:
        stop.set()

    return handler


def _mark(v: str) -> str:
    return {"PASSED": "✔", "SKIPPED": "·"}.get(v, "✘")


def _counts(counts: dict[str, int]) -> str:
    return (" · " + ", ".join(f"{n} {k}" for k, n in counts.items())) if counts else ""


def _say(out: object, text: str) -> None:
    print(f"[testrunner] {text}" if text else "", file=out, flush=True)  # type: ignore[call-overload]


if __name__ == "__main__":
    raise SystemExit(main())
