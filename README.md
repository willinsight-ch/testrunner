# testrunner

A small, generic test runner for repositories that do **not** use GitHub Actions.

It runs a project's full test suite as described in a `testrunner.toml`, tests a pull request as it would look
after the merge (`base + branch`), writes a machine-readable `result.json`, and reports the verdict back to the
pull request as a commit status and a single, updated comment. It runs the same way on Windows, Linux and in
Google Cloud Build.

- **No GitHub Actions.** Results go through the GitHub status and comments API.
- **No shell in the config.** Each step is a list of words, so it behaves the same on Windows and Linux.
- **Strict config.** Unknown keys are errors, so a typo never silently drops a setting.
- **No secrets in results.** `result.json` contains no host paths, user names or environment values.
- **No dependencies.** Python standard library only (Python 3.11+).

## Install

```bash
uv tool install git+https://github.com/willinsight-ch/testrunner
```

## Configure a project

Add a `testrunner.toml` to the root of the repository under test:

```toml
[project]
name = "my-project"

[[steps]]
name = "backend-pytest"   # letters, digits, . _ -
cwd = "backend"           # folder relative to the project root (default ".")
run = ["uv", "run", "pytest", "-q"]
timeout_min = 30          # the step is stopped after this (default 30, max 600)
env = { CI = "1" }        # optional, string values only
```

A fuller example is in [`examples/testrunner.toml`](examples/testrunner.toml).

## Use

Run from the root of the project under test.

| Command | What it does |
|---|---|
| `testrunner list` | shows the configured steps |
| `testrunner run` | runs all steps on the current checkout |
| `testrunner run --only a,b` | runs only the named steps (e.g. after a fix) |
| `testrunner merge --branch <name>` | tests `base + branch` in a temporary folder; nothing is pushed, your checkout is untouched |
| `testrunner pr <number>` | tests a pull request as `base + branch` and reports to the PR |

`merge` fetches the base and the branch, merges them in a temporary folder, runs the `testrunner.toml` of the
merged state there and removes the folder afterwards. A merge conflict gives `ERROR` with the reason and no test
run. `--expect-head <sha>` refuses to run if the branch has moved on. The checkout needs full history
(no `--depth` clone).

`pr` reads the pull request from GitHub (branch, base, exact head commit), immediately sets a pending status
`testrunner: running on <worker>`, tests `base + branch` and then sets success or failure. It writes **one**
comment with a table of the steps and updates that comment on every later run. Closed pull requests and pull
requests from forks are not tested. `--no-report` tests without reporting.

Other options: `--fail-fast`, `--quiet`, `--results <dir>`, `--worker <name>`, `--config <file>`.

### GitHub authentication

No token copying: run `gh auth login` once per machine and the runner uses the token from `gh`. Alternatively
set `GH_TOKEN` (permissions: commit statuses write, pull requests write, contents read).

## Results

Every run writes to `.testrunner/runs/<run_id>/` (add `.testrunner/` to `.gitignore`):

- `result.json`: schema `willinsight-testrunner-result/1`, with verdict, reasons, commit, steps with duration and
  test counts, worker and platform.
- `steps/<name>.log`: the full output of each step.

| Verdict | Meaning |
|---|---|
| `PASSED` | command exited with code 0 |
| `FAILED` | any other exit code (failing tests, lint findings) |
| `TIMEOUT` | `timeout_min` exceeded; the step and its child processes were stopped |
| `ERROR` | the step could not start (missing command or folder) |
| `SKIPPED` | not run because of `--fail-fast` |
| `ABORTED` | interrupted with Ctrl+C |

The overall verdict is the worst step verdict. Only `PASSED` is green, and a skipped step never makes a run
green. Exit code: 0 green, 1 red, 2 other, 3 configuration error.

Test counts (`912 passed`) are read from the last summary line of pytest, vitest or Playwright. They are
information only; the verdict always comes from the exit code.

## Workers

The runner does not know where it runs. The same command works on a developer machine, on a machine at home
or in the cloud:

| Worker | How |
|---|---|
| local machine | `testrunner pr <number>` |
| Google Cloud Build | Terraform module in [`infra/gcp/`](infra/gcp/README.md); runs on request on a pushed (merge) commit, the check mark comes from the Google Cloud Build GitHub App |

Planned: remote workers over SSH, a worker list (`workers.toml`) and a dispatcher that picks the first free
worker for pull requests without a result.

## Development

```bash
uv run pytest -q
uv run ruff check .
uv run mypy
```

## License

MIT, see [LICENSE](LICENSE).
