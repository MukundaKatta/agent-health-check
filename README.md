# agent-health-check

Register and run named health checks for agent loops. Zero dependencies.

```python
from agent_health_check import HealthChecker

checker = HealthChecker()

@checker.register("api_key")
def check_api_key():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))

report = checker.run()
print(report.ok)          # True / False
print(report.summary())   # dict of counts
```

## Install

```bash
pip install agent-health-check
```
