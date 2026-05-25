"""
agent_health_check — register and run named health checks for agent loops.

Define checks (API reachable? Tool callable? Budget remaining?),
run them all at once, and get a structured report. Zero dependencies.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


# ---------------------------------------------------------------------------
# Status types
# ---------------------------------------------------------------------------

class Status(str, Enum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


@dataclass
class CheckResult:
    """Result of a single health check."""

    name: str
    status: Status
    message: str = ""
    duration_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == Status.OK

    @property
    def failed(self) -> bool:
        return self.status == Status.FAIL

    @property
    def warned(self) -> bool:
        return self.status == Status.WARN

    def __repr__(self) -> str:
        return f"CheckResult({self.name!r}, status={self.status.value!r}, msg={self.message!r})"


@dataclass
class HealthReport:
    """Aggregated results from running all health checks."""

    results: list[CheckResult]
    ran_at: float = field(default_factory=time.time)

    @property
    def ok(self) -> bool:
        """True if all checks passed (no FAIL)."""
        return all(r.status != Status.FAIL for r in self.results)

    @property
    def all_ok(self) -> bool:
        """True if every check is Status.OK (no WARN, FAIL, SKIP)."""
        return all(r.status == Status.OK for r in self.results)

    @property
    def failed(self) -> list[CheckResult]:
        return [r for r in self.results if r.failed]

    @property
    def warned(self) -> list[CheckResult]:
        return [r for r in self.results if r.warned]

    @property
    def passed(self) -> list[CheckResult]:
        return [r for r in self.results if r.ok]

    @property
    def skipped(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == Status.SKIP]

    def summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "total": len(self.results),
            "passed": len(self.passed),
            "warned": len(self.warned),
            "failed": len(self.failed),
            "skipped": len(self.skipped),
            "checks": {r.name: r.status.value for r in self.results},
        }

    def __len__(self) -> int:
        return len(self.results)

    def __iter__(self):
        return iter(self.results)


# ---------------------------------------------------------------------------
# Check function protocol
# ---------------------------------------------------------------------------

CheckFn = Callable[[], CheckResult | bool | str | None]


def _wrap_fn(name: str, fn: CheckFn) -> Callable[[], CheckResult]:
    """
    Wrap a user-supplied check function.

    The function may return:
    - :class:`CheckResult` directly
    - ``True`` → OK
    - ``False`` → FAIL
    - ``None`` → OK
    - ``str`` → OK with that message
    - raise an exception → FAIL with the exception message
    """
    def wrapped() -> CheckResult:
        t0 = time.monotonic()
        try:
            result = fn()
        except Exception as exc:
            elapsed = (time.monotonic() - t0) * 1000
            return CheckResult(
                name=name,
                status=Status.FAIL,
                message=str(exc),
                duration_ms=elapsed,
            )
        elapsed = (time.monotonic() - t0) * 1000
        if isinstance(result, CheckResult):
            result.duration_ms = elapsed
            return result
        if result is True or result is None:
            return CheckResult(name=name, status=Status.OK, duration_ms=elapsed)
        if result is False:
            return CheckResult(name=name, status=Status.FAIL, duration_ms=elapsed)
        if isinstance(result, str):
            return CheckResult(name=name, status=Status.OK, message=result, duration_ms=elapsed)
        # Unknown — treat as OK
        return CheckResult(name=name, status=Status.OK, duration_ms=elapsed)
    return wrapped


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

@dataclass
class _CheckEntry:
    name: str
    fn: Callable[[], CheckResult]
    tags: frozenset[str]
    enabled: bool = True


class HealthChecker:
    """
    Registry of named health checks.

    Usage::

        checker = HealthChecker()

        @checker.register("api_key")
        def check_api_key():
            return bool(os.environ.get("ANTHROPIC_API_KEY"))

        report = checker.run()
        if not report.ok:
            for r in report.failed:
                print(r.name, r.message)
    """

    def __init__(self) -> None:
        self._checks: dict[str, _CheckEntry] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(
        self,
        name: str,
        fn: CheckFn | None = None,
        *,
        tags: frozenset[str] | set[str] | list[str] = frozenset(),
        enabled: bool = True,
    ) -> Any:
        """
        Register a health check.

        Can be used as a decorator or called directly.

        Args:
            name: Unique name for this check.
            fn: Check callable. If ``None``, returns a decorator.
            tags: Optional tags for filtering.
            enabled: Whether the check is enabled by default.
        """
        def _register(func: CheckFn) -> CheckFn:
            self._checks[name] = _CheckEntry(
                name=name,
                fn=_wrap_fn(name, func),
                tags=frozenset(tags),
                enabled=enabled,
            )
            return func

        if fn is not None:
            _register(fn)
            return fn
        # Decorator mode
        return _register

    def add(
        self,
        name: str,
        fn: CheckFn,
        *,
        tags: frozenset[str] | set[str] | list[str] = frozenset(),
        enabled: bool = True,
    ) -> None:
        """Add a health check (non-decorator API)."""
        self.register(name, fn, tags=tags, enabled=enabled)

    def remove(self, name: str) -> None:
        """Remove a check by name."""
        self._checks.pop(name, None)

    def enable(self, name: str) -> None:
        """Enable a check."""
        if name in self._checks:
            self._checks[name].enabled = True

    def disable(self, name: str) -> None:
        """Disable a check (will show as SKIP in reports)."""
        if name in self._checks:
            self._checks[name].enabled = False

    # ------------------------------------------------------------------
    # Running checks
    # ------------------------------------------------------------------

    def run(
        self,
        *,
        tags: frozenset[str] | set[str] | list[str] | None = None,
        names: list[str] | None = None,
    ) -> HealthReport:
        """
        Run all registered (and enabled) checks.

        Args:
            tags: If given, only run checks with at least one matching tag.
            names: If given, only run checks with these names.

        Returns:
            :class:`HealthReport`
        """
        tag_filter = frozenset(tags) if tags is not None else None
        results: list[CheckResult] = []
        for entry in self._checks.values():
            if names is not None and entry.name not in names:
                continue
            if tag_filter is not None and not (entry.tags & tag_filter):
                continue
            if not entry.enabled:
                results.append(CheckResult(name=entry.name, status=Status.SKIP))
                continue
            results.append(entry.fn())
        return HealthReport(results=results)

    def run_one(self, name: str) -> CheckResult:
        """
        Run a single check by name.

        Args:
            name: Check name.

        Returns:
            :class:`CheckResult`

        Raises:
            KeyError: If the check is not registered.
        """
        if name not in self._checks:
            raise KeyError(f"No check named {name!r}")
        entry = self._checks[name]
        if not entry.enabled:
            return CheckResult(name=name, status=Status.SKIP)
        return entry.fn()

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def names(self) -> list[str]:
        """Return list of registered check names."""
        return list(self._checks.keys())

    def __len__(self) -> int:
        return len(self._checks)

    def __contains__(self, name: str) -> bool:
        return name in self._checks


# ---------------------------------------------------------------------------
# Module-level default checker
# ---------------------------------------------------------------------------

_default_checker = HealthChecker()


def register(
    name: str,
    fn: CheckFn | None = None,
    *,
    tags: frozenset[str] | set[str] | list[str] = frozenset(),
    enabled: bool = True,
) -> Any:
    """Register a check on the default :class:`HealthChecker`."""
    return _default_checker.register(name, fn, tags=tags, enabled=enabled)


def run(
    *,
    tags: frozenset[str] | set[str] | list[str] | None = None,
    names: list[str] | None = None,
) -> HealthReport:
    """Run all checks on the default :class:`HealthChecker`."""
    return _default_checker.run(tags=tags, names=names)


def run_one(name: str) -> CheckResult:
    """Run a single check on the default :class:`HealthChecker`."""
    return _default_checker.run_one(name)


# ---------------------------------------------------------------------------
# Convenience result builders
# ---------------------------------------------------------------------------

def ok(name: str, message: str = "", **details: Any) -> CheckResult:
    """Build an OK CheckResult."""
    return CheckResult(name=name, status=Status.OK, message=message, details=details)


def warn(name: str, message: str = "", **details: Any) -> CheckResult:
    """Build a WARN CheckResult."""
    return CheckResult(name=name, status=Status.WARN, message=message, details=details)


def fail(name: str, message: str = "", **details: Any) -> CheckResult:
    """Build a FAIL CheckResult."""
    return CheckResult(name=name, status=Status.FAIL, message=message, details=details)
