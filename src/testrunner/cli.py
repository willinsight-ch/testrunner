"""Command line.

    testrunner list                        # show the configured steps
    testrunner run                         # run the steps in the current checkout as it is
    testrunner run --only a,b              # re-run only some steps
    testrunner merge --branch feature/x    # test «main + feature/x» in a separate folder, never pushed

Run it in the root of the project (the folder with ``testrunner.toml``).
"""

from __future__ import annotations

import argparse
import secrets
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import IO, Any

from . import __version__, github, merge, result, verdict
from .config import CONFIG_NAME, Config, ConfigError, load
from .execute import StepResult, console, run_step

EXIT_CONFIG = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testrunner", description="Generic test runner for willinsight projects")
    parser.add_argument("--version", action="version", version=f"testrunner {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="show the configured steps")
    p_list.add_argument("--project", type=Path, default=Path.cwd())
    p_list.add_argument("--config", type=Path, help="use this testrunner.toml instead of the project's own")

    p_run = sub.add_parser("run", help="run the steps in the checkout as it is")
    _run_options(p_run)

    p_merge = sub.add_parser("merge", help="test «base + branch» in a separate worktree, never pushed")
    _run_options(p_merge)
    _merge_options(p_merge)
    p_merge.add_argument("--branch", required=True, help="the branch to test (as on the remote)")
    p_merge.add_argument("--base", default="main", help="the branch to merge into (default: main)")
    p_merge.add_argument("--expect-head", help="refuse if the branch is not at this commit (full id)")

    p_pr = sub.add_parser("pr", help="test a pull request («base + branch») and report on GitHub")
    _run_options(p_pr)
    _merge_options(p_pr)
    p_pr.add_argument("number", type=int, help="pull request number")
    p_pr.add_argument("--repo", help="owner/name (default: from the git remote)")
    p_pr.add_argument("--no-report", action="store_true", help="do not set the check mark or comment")

    args = parser.parse_args(argv)
    out = console()
    if args.command == "merge":
        return _merge(args, out)[0]
    if args.command == "pr":
        return _pr(args, out)

    try:
        config = load(args.config or args.project / CONFIG_NAME)
    except ConfigError as exc:
        print(f"[testrunner] configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if args.command == "list":
        for s in config.steps:
            print(f"{s.name:24} {s.cwd:16} {s.timeout_min:4} min  {' '.join(s.run)}", file=out)
        return 0
    root: Path = args.project.resolve()
    code, _ = run_suite(config, root, _results_dir(args, root), args, out, git=result.git_state(root))
    return code


def _run_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", type=Path, help="use this testrunner.toml instead of the project's own")
    p.add_argument("--project", type=Path, default=Path.cwd(), help="project root (default: current folder)")
    p.add_argument("--only", default="", help="comma-separated step names (default: all steps)")
    p.add_argument("--fail-fast", action="store_true", help="stop after the first step that is not green")
    p.add_argument("--results", type=Path, help="results folder (default: <project>/.testrunner/runs)")
    p.add_argument("--worker", default="local", help="name of this worker, written into the result")
    p.add_argument("--quiet", action="store_true", help="do not echo the step output, only the summary")


def _merge_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--remote", default="origin")
    p.add_argument("--workdir", type=Path, help="where the worktree goes (default: system temp folder)")
    p.add_argument("--no-fetch", action="store_true", help="use the remote refs as they are locally")
    p.add_argument("--keep", action="store_true", help="keep the worktree after the run (for debugging)")


def _results_dir(args: argparse.Namespace, root: Path) -> Path:
    return (args.results or root / ".testrunner" / "runs").resolve()


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def _merge(args: argparse.Namespace, out: IO[str]) -> tuple[int, dict[str, Any]]:
    root: Path = args.project.resolve()
    results_root = _results_dir(args, root)
    run_id = new_run_id()
    _say(out, f"merging {args.branch} into {args.base} (never pushed)")
    started_at = result.now_iso()
    try:
        merged = merge.prepare(
            root,
            args.branch,
            base=args.base,
            remote=args.remote,
            workdir=args.workdir,
            name=run_id,
            fetch=not args.no_fetch,
            expect_head=args.expect_head,
        )
    except merge.MergeError as exc:
        reason = result.scrub(str(exc), {root: "<project>", (args.workdir or merge.default_workdir()): "<work>"})
        data = result.refused(
            run_id=run_id,
            reason=reason,
            started_at=started_at,
            worker=args.worker,
            merge={"base": args.base, "branch": args.branch, "conflict": exc.conflict},
        )
        result.write(results_root / run_id / "result.json", data)
        _say(out, f"✘ ERROR · {reason}")
        _say(out, f"  result: {results_root / run_id / 'result.json'}")
        return verdict.exit_code("ERROR"), data

    try:
        _say(
            out,
            f"base {merged.base_commit[:12]} + head {merged.head_commit[:12]} = {merged.merged_commit[:12]}",
        )
        try:
            config = load(args.config or merged.path / CONFIG_NAME)  # default: the branch's own, as merged
        except ConfigError as exc:
            data = result.refused(
                run_id=run_id,
                reason=f"configuration error: {exc}",
                started_at=started_at,
                worker=args.worker,
                merge=merged.as_dict(),
            )
            result.write(results_root / run_id / "result.json", data)
            _say(out, f"✘ ERROR · configuration error: {exc}")
            return EXIT_CONFIG, data
        git = {"commit": merged.merged_commit, "branch": f"{args.base}+{args.branch}", "dirty": False}
        return run_suite(
            config,
            merged.path,
            results_root,
            args,
            out,
            git=git,
            run_id=run_id,
            extra={"merge": merged.as_dict()},
        )
    finally:
        if args.keep:
            _say(out, f"  worktree kept: {merged.path}")
        else:
            merge.cleanup(root, merged.path)


def _pr(args: argparse.Namespace, out: IO[str]) -> int:
    root: Path = args.project.resolve()
    try:
        if args.repo:
            owner, _, name = args.repo.partition("/")
        else:
            url = subprocess.run(
                ["git", "remote", "get-url", args.remote], cwd=root, capture_output=True, text=True, check=False
            ).stdout
            owner, name = github.repo_from_remote(url)
        gh = github.GitHub(owner, name, github.http_transport(github.token()))
        pr = gh.pull(args.number)
    except (github.GitHubError, OSError) as exc:
        print(f"[testrunner] {exc}", file=sys.stderr)
        return 2
    if pr.state != "open":
        print(f"[testrunner] pull request #{pr.number} is {pr.state}, not tested", file=sys.stderr)
        return 2
    if pr.from_fork:
        print(f"[testrunner] pull request #{pr.number} comes from a fork: not tested (untrusted code)", file=sys.stderr)
        return 2

    _say(out, f"pull request #{pr.number} {owner}/{name}: {pr.head_ref} -> {pr.base_ref} @ {pr.head_sha[:12]}")
    report = not args.no_report
    if report:
        _try(out, lambda: gh.set_status(pr.head_sha, "pending", f"running on {args.worker}"))
    args.branch, args.base, args.expect_head = pr.head_ref, pr.base_ref, pr.head_sha
    code, data = _merge(args, out)
    if data:
        data["pull_request"] = {"repo": f"{owner}/{name}", "number": pr.number, "head_sha": pr.head_sha}
        result.write(_results_dir(args, root) / data["run_id"] / "result.json", data)
    if report:
        state, description = github.status_for(data or {"verdict": "ERROR", "worker": args.worker})
        ok = _try(out, lambda: gh.set_status(pr.head_sha, state, description))
        ok = _try(out, lambda: gh.upsert_comment(pr.number, github.comment_for(data))) and ok if data else ok
        if ok:
            _say(out, f"reported on GitHub: {state} · {description}")
    return code


def _try(out: IO[str], action: Callable[[], object]) -> bool:
    try:
        action()
    except github.GitHubError as exc:
        _say(out, f"warning: could not report to GitHub: {exc}")
        return False
    return True


def run_suite(
    config: Config,
    root: Path,
    results_root: Path,
    args: argparse.Namespace,
    out: IO[str],
    *,
    git: dict[str, Any],
    run_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run the selected steps of ``config`` in ``root``; write ``results_root/<run_id>/result.json``."""
    only = [n.strip() for n in args.only.split(",") if n.strip()]
    try:
        steps = config.select(only)
    except ConfigError as exc:
        print(f"[testrunner] {exc}", file=sys.stderr)
        return EXIT_CONFIG, {}

    run_id = run_id or new_run_id()
    run_dir = results_root / run_id
    stop = threading.Event()
    previous = signal.signal(signal.SIGINT, _on_interrupt(stop))

    started_at = result.now_iso()
    t0 = time.monotonic()
    echo = None if args.quiet else out
    _say(out, f"project {config.project} · commit {(git.get('commit') or '-')[:12]} · run {run_id}")
    results: list[StepResult] = []
    try:
        for step in steps:
            if stop.is_set() or (args.fail_fast and results and results[-1].verdict != "PASSED"):
                results.append(StepResult(step.name, "SKIPPED", None, 0.0, "not run"))
                continue
            _say(out, f"▶ {step.name}  ({' '.join(step.run)})")
            log = run_dir / "steps" / f"{step.name}.log"
            res = run_step(step, root, log, echo=echo, stop=stop)
            if res.verdict not in ("PASSED", "SKIPPED"):
                res.excerpt = result.excerpt(log, {root: "<checkout>", results_root: "<results>"})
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
    data.update(extra or {})
    result.write(run_dir / "result.json", data)

    _say(out, "")
    for r in results:
        _say(out, f"  {_mark(r.verdict)} {r.name:24} {r.verdict:8} {r.duration_s:7.0f}s{_counts(r.counts)}")
    _say(out, f"{_mark(run_verdict)} {run_verdict} · {len(results)} steps · {data['duration_s']:.0f}s")
    if git.get("dirty"):
        _say(out, "  note: the checkout has uncommitted changes; this result is not for one exact commit")
    _say(out, f"  result: {run_dir / 'result.json'}")
    return verdict.exit_code(run_verdict), data


def _on_interrupt(stop: threading.Event):  # type: ignore[no-untyped-def]
    def handler(signum: int, frame: FrameType | None) -> None:
        stop.set()

    return handler


def _mark(v: str) -> str:
    return {"PASSED": "✔", "SKIPPED": "·"}.get(v, "✘")


def _counts(counts: dict[str, int]) -> str:
    return (" · " + ", ".join(f"{n} {k}" for k, n in counts.items())) if counts else ""


def _say(out: IO[str], text: str) -> None:
    print(f"[testrunner] {text}" if text else "", file=out, flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
