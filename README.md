# agent-health-check

[![CI](https://github.com/MukundaKatta/agent-health-check/actions/workflows/ci.yml/badge.svg)](https://github.com/MukundaKatta/agent-health-check/actions/workflows/ci.yml)

Register and run named **health checks** for agent loops — _Is the API reachable?
Is a tool callable? Is there budget remaining?_ — and get back a single,
structured report you can act on. Pure standard library, **zero runtime
dependencies**.

It is the same idea as a Kubernetes readiness probe, but for the preconditions a
long-running LLM agent needs before (and during) a run.

## Install

```bash
pip install agent-health-check
```

Requires Python 3.10+.

## Quick start

```python
import os

from agent_health_check import HealthChecker

checker = HealthChecker()


@checker.register("api_key")
def check_api_key():
    # Return True/False, a message string, or a CheckResult — your choice.
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


@checker.register("budget", tags={"cost"})
def check_budget():
    from agent_health_check import ok, warn
    remaining = 4  # imagine this comes from your accounting layer
    if remaining <= 0:
        return warn("budget", "out of budget", remaining=remaining)
    return ok("budget", f"{remaining} calls left", remaining=remaining)


report = checker.run()

print(report.ok)         # True if nothing FAILed (WARN/SKIP are tolerated)
print(report.summary())  # {'ok': ..., 'total': 2, 'passed': ..., 'warned': ..., ...}

for r in report.failed:
    print("FAILED:", r.name, "-", r.message)
```

## What a check can return

A check function takes no arguments and may return any of:

| Return value         | Resulting status                                  |
| -------------------- | ------------------------------------------------- |
| `True` or `None`     | `OK`                                              |
| `False`              | `FAIL`                                            |
| a `str`              | `OK` with that string as the message              |
| a `CheckResult`      | used as-is (build one with `ok` / `warn` / `fail`)|
| raises an exception  | `FAIL` with the exception message                 |

Every result records how long the check took in `duration_ms`.

## API reference

### `HealthChecker`

A registry of named checks.

| Method | Description |
| ------ | ----------- |
| `register(name, fn=None, *, tags=..., enabled=True)` | Register a check. Usable as a decorator (omit `fn`) or called directly. |
| `add(name, fn, *, tags=..., enabled=True)` | Non-decorator alias for `register`. |
| `remove(name)` | Remove a check (no-op if absent). |
| `enable(name)` / `disable(name)` | Toggle a check. Disabled checks report as `SKIP`. |
| `run(*, tags=None, names=None)` | Run matching checks and return a `HealthReport`. Filter by `tags` (any match) and/or `names`. |
| `run_one(name)` | Run a single check, returning its `CheckResult`. Raises `KeyError` if unknown. |
| `names()` | List registered check names. |
| `len(checker)`, `name in checker` | Count / membership. |

### `HealthReport`

Aggregated results of a run.

| Member | Description |
| ------ | ----------- |
| `.ok` | `True` if no check has status `FAIL` (`WARN`/`SKIP` are allowed). |
| `.all_ok` | `True` only if every check is `OK`. |
| `.passed` / `.warned` / `.failed` / `.skipped` | Lists of `CheckResult` by status. |
| `.summary()` | A JSON-serializable dict of counts plus a per-check status map. |
| `len(report)`, `for r in report` | Count / iterate the results. |
| `.ran_at` | Unix timestamp of the run. |

### `CheckResult`

| Field / property | Description |
| ---------------- | ----------- |
| `name`, `status`, `message`, `duration_ms`, `details` | The result data. |
| `.ok` / `.warned` / `.failed` | Convenience booleans. |

### Result builders

`ok(name, message="", **details)`, `warn(...)`, `fail(...)` build a
`CheckResult` with the corresponding status. Extra keyword arguments are stored
in `details`.

### Module-level default checker

For quick scripts, the package exposes a shared default checker via the
module-level `register`, `run`, and `run_one` functions:

```python
import agent_health_check as ahc

@ahc.register("ping")
def ping():
    return True

report = ahc.run()
```

## Exit-code pattern

Wire the report into a startup gate or a CLI exit code:

```python
import sys

report = checker.run()
if not report.ok:
    for r in report.failed:
        print(f"::error:: {r.name}: {r.message}", file=sys.stderr)
    sys.exit(1)
```

## Development

The test suite uses only the standard library, so no install is needed:

```bash
python -m unittest discover -s tests
```

Optional dev tooling (linting and pytest) lives in the `dev` extra:

```bash
pip install -e ".[dev]"
ruff check src tests
pytest tests/ -v
```

## License

MIT — see [LICENSE](LICENSE).
