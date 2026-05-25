# agent-health-check

Register and run named health checks for LLM agent components.

## Install

```bash
pip install agent-health-check
```

## Usage

```python
from agent_health_check import AgentHealthCheck, HealthResult

checks = AgentHealthCheck()

@checks.register("api_key")
def check_api_key() -> HealthResult:
    import os
    if not os.getenv("OPENAI_API_KEY"):
        return HealthResult.fail("OPENAI_API_KEY not set")
    return HealthResult.ok()

@checks.register("model_endpoint")
def check_endpoint() -> HealthResult:
    # ... ping the endpoint
    return HealthResult.warn("high latency", latency_ms=1200)

results = checks.run_all()
print(checks.overall_status())  # HealthStatus.WARN
print(checks.is_healthy())      # False
```

## API

### `AgentHealthCheck(*, catch_exceptions=True)`

| Parameter | Description |
|-----------|-------------|
| `catch_exceptions` | When `True` (default), exceptions from check functions become FAIL results. |

### Registration

```python
# Plain call
checks.register("name", fn)

# Decorator
@checks.register("name")
def my_check() -> HealthResult:
    ...
```

### Running checks

| Method | Returns | Description |
|--------|---------|-------------|
| `run(name)` | `HealthResult` | Run a single check. |
| `run_all()` | `dict[str, HealthResult]` | Run all checks (sorted). |
| `run_many(*names)` | `dict[str, HealthResult]` | Run a subset of checks. |

### Aggregate status

| Method | Returns | Description |
|--------|---------|-------------|
| `overall_status()` | `HealthStatus` | Worst status across all checks. |
| `is_healthy()` | `bool` | `True` if all checks return OK. |

### `HealthResult`

| Factory | When to use |
|---------|-------------|
| `HealthResult.ok(msg, **data)` | Check passed. |
| `HealthResult.warn(msg, **data)` | Check passed with caveats. |
| `HealthResult.fail(msg, **data)` | Check failed. |

Properties: `is_ok`, `is_warn`, `is_fail`, `latency_ms`.

### `HealthStatus` enum

Values: `OK`, `WARN`, `FAIL`.

## License

MIT
