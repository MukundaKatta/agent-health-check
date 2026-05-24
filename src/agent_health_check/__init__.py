"""
agent_health_check — register named health checks for agent dependencies and run them on demand.

Zero runtime deps (stdlib only: threading, urllib, time, datetime).
"""

from __future__ import annotations

import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

__all__ = [
    "CheckResult",
    "HealthReport",
    "CheckNotFoundError",
    "HealthRegistry",
]


@dataclass
class CheckResult:
    """Outcome of a single health check."""

    name: str
    status: Literal["healthy", "unhealthy", "timeout"]
    error: str | None = None  # None when healthy
    duration_ms: float = 0.0


@dataclass
class HealthReport:
    """Aggregated result of running all registered checks."""

    results: list[CheckResult]
    healthy: bool  # True only if ALL results are "healthy"
    timestamp: str  # ISO 8601 UTC, e.g. "2026-05-24T10:00:00+00:00"


class CheckNotFoundError(Exception):
    """Raised when check() is called with an unregistered name."""


class HealthRegistry:
    """Registry of named health-check callables."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # Maps name -> (fn, timeout_seconds)
        self._checks: dict[str, tuple[Callable[[], None], float]] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, name: str, fn: Callable[[], None], timeout: float = 5.0) -> None:
        """Register a health-check callable under *name*.

        *fn* must return None when healthy and raise any exception when unhealthy.
        Overwrites any previously registered check with the same name.
        """
        with self._lock:
            self._checks[name] = (fn, timeout)

    def register_url(self, name: str, url: str, timeout: float = 5.0) -> None:
        """Convenience: register a check that GETs *url* via urllib.

        Raises on non-2xx status or any connection error.
        """

        def _url_check() -> None:
            # urllib.request.urlopen raises urllib.error.URLError on connection
            # failure, and returns a response object otherwise.
            resp = urllib.request.urlopen(url, timeout=timeout)
            # Status outside 2xx is treated as unhealthy.
            if not (200 <= resp.status < 300):
                raise RuntimeError(f"HTTP {resp.status} from {url}")

        self.register(name, _url_check, timeout)

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def check(self, name: str) -> CheckResult:
        """Run the named check and return a CheckResult.

        Raises CheckNotFoundError if *name* is not registered.
        """
        with self._lock:
            entry = self._checks.get(name)
        if entry is None:
            raise CheckNotFoundError(f"No check registered with name {name!r}")

        fn, timeout = entry

        # Container for cross-thread result / exception.
        outcome: dict[str, object] = {}

        def _run() -> None:
            try:
                fn()
                outcome["ok"] = True
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = str(exc)

        thread = threading.Thread(target=_run, daemon=True)
        start = time.monotonic()
        thread.start()
        thread.join(timeout)
        elapsed_ms = (time.monotonic() - start) * 1000.0

        if thread.is_alive():
            # Thread did not complete within the timeout window.
            return CheckResult(
                name=name,
                status="timeout",
                error=None,
                duration_ms=elapsed_ms,
            )

        if "ok" in outcome:
            return CheckResult(
                name=name,
                status="healthy",
                error=None,
                duration_ms=elapsed_ms,
            )

        return CheckResult(
            name=name,
            status="unhealthy",
            error=str(outcome.get("error", "")),
            duration_ms=elapsed_ms,
        )

    def check_all(self) -> HealthReport:
        """Run ALL registered checks sequentially and return a HealthReport."""
        with self._lock:
            names = sorted(self._checks.keys())

        results: list[CheckResult] = []
        for name in names:
            results.append(self.check(name))

        all_healthy = all(r.status == "healthy" for r in results)
        timestamp = datetime.now(tz=timezone.utc).isoformat()

        return HealthReport(results=results, healthy=all_healthy, timestamp=timestamp)

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def names(self) -> list[str]:
        """Return a sorted list of registered check names."""
        with self._lock:
            return sorted(self._checks.keys())

    def remove(self, name: str) -> bool:
        """Remove the named check. Returns True if it existed, False otherwise."""
        with self._lock:
            existed = name in self._checks
            self._checks.pop(name, None)
        return existed

    def count(self) -> int:
        """Return the number of registered checks."""
        with self._lock:
            return len(self._checks)
