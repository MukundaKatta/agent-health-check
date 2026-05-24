"""Tests for agent_health_check.HealthRegistry and related types."""

from __future__ import annotations

import time
import urllib.error
from unittest.mock import MagicMock

import pytest

from agent_health_check import (
    CheckNotFoundError,
    CheckResult,
    HealthRegistry,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def healthy_fn() -> None:
    """A check that always passes."""


def unhealthy_fn() -> None:
    """A check that always fails."""
    raise ValueError("dependency is down")


def slow_fn() -> None:
    """A check that never finishes in time."""
    time.sleep(10)


# ---------------------------------------------------------------------------
# register() + check(): healthy
# ---------------------------------------------------------------------------


def test_healthy_status() -> None:
    reg = HealthRegistry()
    reg.register("ok", healthy_fn)
    result = reg.check("ok")
    assert result.status == "healthy"


def test_healthy_error_is_none() -> None:
    reg = HealthRegistry()
    reg.register("ok", healthy_fn)
    result = reg.check("ok")
    assert result.error is None


def test_healthy_duration_nonnegative() -> None:
    reg = HealthRegistry()
    reg.register("ok", healthy_fn)
    result = reg.check("ok")
    assert result.duration_ms >= 0.0


def test_healthy_name_preserved() -> None:
    reg = HealthRegistry()
    reg.register("my-svc", healthy_fn)
    result = reg.check("my-svc")
    assert result.name == "my-svc"


# ---------------------------------------------------------------------------
# check(): unhealthy
# ---------------------------------------------------------------------------


def test_unhealthy_status() -> None:
    reg = HealthRegistry()
    reg.register("bad", unhealthy_fn)
    result = reg.check("bad")
    assert result.status == "unhealthy"


def test_unhealthy_error_message() -> None:
    reg = HealthRegistry()
    reg.register("bad", unhealthy_fn)
    result = reg.check("bad")
    assert result.error is not None
    assert "dependency is down" in result.error


def test_unhealthy_duration_nonnegative() -> None:
    reg = HealthRegistry()
    reg.register("bad", unhealthy_fn)
    result = reg.check("bad")
    assert result.duration_ms >= 0.0


# ---------------------------------------------------------------------------
# check(): timeout
# ---------------------------------------------------------------------------


def test_timeout_status() -> None:
    reg = HealthRegistry()
    reg.register("slow", slow_fn, timeout=0.05)
    result = reg.check("slow")
    assert result.status == "timeout"


def test_timeout_error_is_none() -> None:
    reg = HealthRegistry()
    reg.register("slow", slow_fn, timeout=0.05)
    result = reg.check("slow")
    assert result.error is None


def test_timeout_duration_reasonable() -> None:
    reg = HealthRegistry()
    reg.register("slow", slow_fn, timeout=0.05)
    result = reg.check("slow")
    # Should be at least as long as the timeout (50ms)
    assert result.duration_ms >= 40.0


# ---------------------------------------------------------------------------
# check(): CheckNotFoundError
# ---------------------------------------------------------------------------


def test_check_not_found_raises() -> None:
    reg = HealthRegistry()
    with pytest.raises(CheckNotFoundError):
        reg.check("nonexistent")


def test_check_not_found_message() -> None:
    reg = HealthRegistry()
    with pytest.raises(CheckNotFoundError, match="nonexistent"):
        reg.check("nonexistent")


# ---------------------------------------------------------------------------
# check_all()
# ---------------------------------------------------------------------------


def test_check_all_all_healthy() -> None:
    reg = HealthRegistry()
    reg.register("a", healthy_fn)
    reg.register("b", healthy_fn)
    report = reg.check_all()
    assert report.healthy is True


def test_check_all_one_unhealthy() -> None:
    reg = HealthRegistry()
    reg.register("a", healthy_fn)
    reg.register("b", unhealthy_fn)
    report = reg.check_all()
    assert report.healthy is False


def test_check_all_timestamp_is_iso8601() -> None:
    reg = HealthRegistry()
    reg.register("x", healthy_fn)
    report = reg.check_all()
    # ISO 8601 with UTC offset ends with +00:00
    assert "T" in report.timestamp
    assert "+00:00" in report.timestamp or "Z" in report.timestamp


def test_check_all_results_contain_all_checks() -> None:
    reg = HealthRegistry()
    reg.register("alpha", healthy_fn)
    reg.register("beta", healthy_fn)
    reg.register("gamma", unhealthy_fn)
    report = reg.check_all()
    names_in_report = {r.name for r in report.results}
    assert names_in_report == {"alpha", "beta", "gamma"}


def test_check_all_empty_registry_is_healthy() -> None:
    reg = HealthRegistry()
    report = reg.check_all()
    assert report.healthy is True
    assert report.results == []


def test_check_all_healthy_only_when_all_healthy() -> None:
    reg = HealthRegistry()
    reg.register("a", healthy_fn)
    reg.register("b", unhealthy_fn)
    reg.register("c", healthy_fn)
    report = reg.check_all()
    assert report.healthy is False


# ---------------------------------------------------------------------------
# register_url()
# ---------------------------------------------------------------------------


def test_register_url_healthy(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)

    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout: mock_resp)

    reg = HealthRegistry()
    reg.register_url("api", "http://example.com/health")
    result = reg.check("api")
    assert result.status == "healthy"


def test_register_url_non_200_is_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_resp = MagicMock()
    mock_resp.status = 503
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)

    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout: mock_resp)

    reg = HealthRegistry()
    reg.register_url("api", "http://example.com/health")
    result = reg.check("api")
    assert result.status == "unhealthy"
    assert "503" in (result.error or "")


def test_register_url_connection_error_is_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(url: str, timeout: float) -> None:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", _raise)

    reg = HealthRegistry()
    reg.register_url("api", "http://localhost:9999/health")
    result = reg.check("api")
    assert result.status == "unhealthy"


# ---------------------------------------------------------------------------
# register() overwrites
# ---------------------------------------------------------------------------


def test_register_overwrites_existing() -> None:
    reg = HealthRegistry()
    reg.register("svc", unhealthy_fn)
    reg.register("svc", healthy_fn)  # overwrite
    result = reg.check("svc")
    assert result.status == "healthy"


# ---------------------------------------------------------------------------
# names()
# ---------------------------------------------------------------------------


def test_names_sorted() -> None:
    reg = HealthRegistry()
    reg.register("zebra", healthy_fn)
    reg.register("apple", healthy_fn)
    reg.register("mango", healthy_fn)
    assert reg.names() == ["apple", "mango", "zebra"]


def test_names_empty() -> None:
    reg = HealthRegistry()
    assert reg.names() == []


# ---------------------------------------------------------------------------
# remove()
# ---------------------------------------------------------------------------


def test_remove_existing_returns_true() -> None:
    reg = HealthRegistry()
    reg.register("svc", healthy_fn)
    assert reg.remove("svc") is True


def test_remove_nonexistent_returns_false() -> None:
    reg = HealthRegistry()
    assert reg.remove("ghost") is False


def test_remove_actually_removes() -> None:
    reg = HealthRegistry()
    reg.register("svc", healthy_fn)
    reg.remove("svc")
    with pytest.raises(CheckNotFoundError):
        reg.check("svc")


# ---------------------------------------------------------------------------
# count()
# ---------------------------------------------------------------------------


def test_count_zero_initially() -> None:
    reg = HealthRegistry()
    assert reg.count() == 0


def test_count_increments_on_register() -> None:
    reg = HealthRegistry()
    reg.register("a", healthy_fn)
    reg.register("b", healthy_fn)
    assert reg.count() == 2


def test_count_decrements_on_remove() -> None:
    reg = HealthRegistry()
    reg.register("a", healthy_fn)
    reg.register("b", healthy_fn)
    reg.remove("a")
    assert reg.count() == 1


# ---------------------------------------------------------------------------
# Multiple checks are independent
# ---------------------------------------------------------------------------


def test_multiple_checks_independent() -> None:
    reg = HealthRegistry()
    reg.register("good", healthy_fn)
    reg.register("bad", unhealthy_fn)

    good = reg.check("good")
    bad = reg.check("bad")

    assert good.status == "healthy"
    assert bad.status == "unhealthy"


# ---------------------------------------------------------------------------
# CheckResult fields are fully populated
# ---------------------------------------------------------------------------


def test_check_result_all_fields_healthy() -> None:
    reg = HealthRegistry()
    reg.register("svc", healthy_fn)
    r = reg.check("svc")
    assert isinstance(r, CheckResult)
    assert r.name == "svc"
    assert r.status == "healthy"
    assert r.error is None
    assert isinstance(r.duration_ms, float)


def test_check_result_all_fields_unhealthy() -> None:
    reg = HealthRegistry()
    reg.register("svc", unhealthy_fn)
    r = reg.check("svc")
    assert isinstance(r, CheckResult)
    assert r.name == "svc"
    assert r.status == "unhealthy"
    assert isinstance(r.error, str)
    assert len(r.error) > 0
    assert isinstance(r.duration_ms, float)
