"""Register and run named health checks for LLM agent components.

Checks are plain callables that return a :class:`HealthResult` or raise an
exception (which is caught and turned into a failing result).

Example::

    from agent_health_check import AgentHealthCheck

    checks = AgentHealthCheck()

    @checks.register("api_key")
    def check_api_key() -> HealthResult:
        import os
        key = os.getenv("OPENAI_API_KEY", "")
        if not key:
            return HealthResult.fail("OPENAI_API_KEY is not set")
        return HealthResult.ok("key present")

    checks.register("always_ok", lambda: HealthResult.ok())

    results = checks.run_all()
    for name, result in results.items():
        print(f"{name}: {result.status.value} — {result.message}")
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class HealthStatus(Enum):
    """Outcome of a single health check."""

    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class HealthResult:
    """Result of running one health check.

    Attributes:
        status:      :class:`HealthStatus` value.
        message:     Human-readable explanation.
        data:        Optional extra context.
        latency_ms:  How long the check took in milliseconds.
    """

    status: HealthStatus
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0

    @classmethod
    def ok(cls, message: str = "OK", **data: Any) -> HealthResult:
        """Convenience constructor for a passing result."""
        return cls(status=HealthStatus.OK, message=message, data=dict(data))

    @classmethod
    def warn(cls, message: str = "Warning", **data: Any) -> HealthResult:
        """Convenience constructor for a warning result."""
        return cls(status=HealthStatus.WARN, message=message, data=dict(data))

    @classmethod
    def fail(cls, message: str = "Failed", **data: Any) -> HealthResult:
        """Convenience constructor for a failing result."""
        return cls(status=HealthStatus.FAIL, message=message, data=dict(data))

    @property
    def is_ok(self) -> bool:
        """``True`` when status is :attr:`HealthStatus.OK`."""
        return self.status is HealthStatus.OK

    @property
    def is_warn(self) -> bool:
        """``True`` when status is :attr:`HealthStatus.WARN`."""
        return self.status is HealthStatus.WARN

    @property
    def is_fail(self) -> bool:
        """``True`` when status is :attr:`HealthStatus.FAIL`."""
        return self.status is HealthStatus.FAIL

    def __str__(self) -> str:
        return f"[{self.status.value.upper()}] {self.message}"


class CheckNotFoundError(KeyError):
    """Raised when a check name is not registered."""


class AgentHealthCheck:
    """Registry for named health checks.

    Args:
        catch_exceptions: When ``True`` (default), exceptions raised by a
                          check function are caught and turned into a
                          ``FAIL`` result.  When ``False``, exceptions
                          propagate to the caller.
    """

    def __init__(self, *, catch_exceptions: bool = True) -> None:
        self._catch = catch_exceptions
        self._checks: dict[str, Callable[[], HealthResult]] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(
        self,
        name: str,
        fn: Callable[[], HealthResult] | None = None,
    ) -> Any:
        """Register a health check function.

        Can be used as a plain call or as a decorator::

            # Plain call
            checks.register("ping", lambda: HealthResult.ok())

            # Decorator
            @checks.register("db")
            def check_db() -> HealthResult:
                ...

        Args:
            name: Unique check name.
            fn:   Callable returning :class:`HealthResult`.  When ``None``,
                  returns a decorator.

        Returns:
            ``self`` when called with *fn*, or a decorator when *fn* is
            ``None``.

        Raises:
            ValueError: If *name* is already registered.
        """
        if name in self._checks:
            raise ValueError(f"Check '{name}' is already registered")

        if fn is None:
            # Decorator form
            def decorator(f: Callable[[], HealthResult]) -> Callable[[], HealthResult]:
                self._checks[name] = f
                return f

            return decorator

        self._checks[name] = fn
        return self

    def unregister(self, name: str) -> AgentHealthCheck:
        """Remove a registered check.

        Args:
            name: Check to remove.

        Returns:
            ``self`` for chaining.

        Raises:
            CheckNotFoundError: If *name* is not registered.
        """
        if name not in self._checks:
            raise CheckNotFoundError(name)
        del self._checks[name]
        return self

    # ------------------------------------------------------------------
    # Running checks
    # ------------------------------------------------------------------

    def run(self, name: str) -> HealthResult:
        """Run a single check by name.

        Args:
            name: Check to run.

        Returns:
            :class:`HealthResult`.

        Raises:
            CheckNotFoundError: If *name* is not registered.
        """
        if name not in self._checks:
            raise CheckNotFoundError(name)
        return self._invoke(self._checks[name])

    def run_all(self) -> dict[str, HealthResult]:
        """Run all registered checks and return a sorted dict of results."""
        return {name: self._invoke(fn) for name, fn in sorted(self._checks.items())}

    def run_many(self, *names: str) -> dict[str, HealthResult]:
        """Run a subset of checks and return a dict of results.

        Args:
            *names: Check names to run.

        Returns:
            Dict mapping check name to :class:`HealthResult`.

        Raises:
            CheckNotFoundError: If any name is not registered.
        """
        for name in names:
            if name not in self._checks:
                raise CheckNotFoundError(name)
        return {name: self._invoke(self._checks[name]) for name in names}

    # ------------------------------------------------------------------
    # Aggregated status
    # ------------------------------------------------------------------

    def overall_status(self) -> HealthStatus:
        """Return the worst status across all registered checks.

        Returns:
            :attr:`HealthStatus.FAIL` if any check fails,
            :attr:`HealthStatus.WARN` if any check warns,
            :attr:`HealthStatus.OK` otherwise.
            Returns :attr:`HealthStatus.OK` if no checks are registered.
        """
        if not self._checks:
            return HealthStatus.OK
        results = self.run_all()
        statuses = {r.status for r in results.values()}
        if HealthStatus.FAIL in statuses:
            return HealthStatus.FAIL
        if HealthStatus.WARN in statuses:
            return HealthStatus.WARN
        return HealthStatus.OK

    def is_healthy(self) -> bool:
        """Return ``True`` if all checks pass (no FAIL, no WARN)."""
        return self.overall_status() is HealthStatus.OK

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def has(self, name: str) -> bool:
        """Return ``True`` if *name* is registered."""
        return name in self._checks

    def check_names(self) -> list[str]:
        """Return a sorted list of all registered check names."""
        return sorted(self._checks.keys())

    @property
    def count(self) -> int:
        """Number of registered checks."""
        return len(self._checks)

    @property
    def is_empty(self) -> bool:
        """``True`` if no checks are registered."""
        return len(self._checks) == 0

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _invoke(self, fn: Callable[[], HealthResult]) -> HealthResult:
        start = time.monotonic()
        try:
            result = fn()
            elapsed = (time.monotonic() - start) * 1000
            # Attach timing even if the function already set latency_ms
            return HealthResult(
                status=result.status,
                message=result.message,
                data=result.data,
                latency_ms=elapsed,
            )
        except Exception as exc:
            elapsed = (time.monotonic() - start) * 1000
            if not self._catch:
                raise
            return HealthResult(
                status=HealthStatus.FAIL,
                message=f"Exception: {exc}",
                data={"exception": str(exc), "type": type(exc).__name__},
                latency_ms=elapsed,
            )

    def __repr__(self) -> str:
        return f"AgentHealthCheck(checks={self.count})"
