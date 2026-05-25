"""Tests for agent_health_check."""

from __future__ import annotations

import pytest

from agent_health_check import (
    AgentHealthCheck,
    CheckNotFoundError,
    HealthResult,
    HealthStatus,
)

# ---------------------------------------------------------------------------
# HealthResult
# ---------------------------------------------------------------------------


def test_result_ok():
    r = HealthResult.ok()
    assert r.status is HealthStatus.OK
    assert r.is_ok is True
    assert r.is_warn is False
    assert r.is_fail is False


def test_result_warn():
    r = HealthResult.warn("slow")
    assert r.status is HealthStatus.WARN
    assert r.is_warn is True


def test_result_fail():
    r = HealthResult.fail("broken", detail="oops")
    assert r.status is HealthStatus.FAIL
    assert r.is_fail is True
    assert r.data == {"detail": "oops"}


def test_result_str_ok():
    r = HealthResult.ok("all good")
    assert "[OK]" in str(r)
    assert "all good" in str(r)


def test_result_str_fail():
    r = HealthResult.fail("bad")
    assert "[FAIL]" in str(r)


def test_result_frozen():
    r = HealthResult.ok()
    with pytest.raises((AttributeError, TypeError)):
        r.message = "changed"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# AgentHealthCheck — constructor / repr
# ---------------------------------------------------------------------------


def test_repr():
    checks = AgentHealthCheck()
    assert "checks=0" in repr(checks)


def test_initial_empty():
    checks = AgentHealthCheck()
    assert checks.count == 0
    assert checks.is_empty is True


# ---------------------------------------------------------------------------
# register — plain call
# ---------------------------------------------------------------------------


def test_register_plain_returns_self():
    checks = AgentHealthCheck()
    assert checks.register("ping", lambda: HealthResult.ok()) is checks


def test_register_plain_adds():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    assert checks.has("x") is True


def test_register_duplicate_raises():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    with pytest.raises(ValueError, match="already registered"):
        checks.register("x", lambda: HealthResult.ok())


# ---------------------------------------------------------------------------
# register — decorator
# ---------------------------------------------------------------------------


def test_register_decorator():
    checks = AgentHealthCheck()

    @checks.register("db")
    def check_db() -> HealthResult:
        return HealthResult.ok("connected")

    assert checks.has("db") is True
    assert check_db() == HealthResult.ok("connected")


def test_register_decorator_returns_fn():
    checks = AgentHealthCheck()

    @checks.register("x")
    def fn() -> HealthResult:
        return HealthResult.ok()

    # decorator should return the original function
    assert callable(fn)
    assert fn() == HealthResult.ok()


# ---------------------------------------------------------------------------
# unregister
# ---------------------------------------------------------------------------


def test_unregister():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    checks.unregister("x")
    assert checks.has("x") is False


def test_unregister_unknown_raises():
    with pytest.raises(CheckNotFoundError):
        AgentHealthCheck().unregister("nope")


def test_unregister_returns_self():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    assert checks.unregister("x") is checks


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


def test_run_ok():
    checks = AgentHealthCheck()
    checks.register("ping", lambda: HealthResult.ok("pong"))
    result = checks.run("ping")
    assert result.is_ok is True
    assert result.message == "pong"


def test_run_unknown_raises():
    with pytest.raises(CheckNotFoundError):
        AgentHealthCheck().run("missing")


def test_run_records_latency():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    result = checks.run("x")
    assert result.latency_ms >= 0.0


def test_run_catches_exception_by_default():
    checks = AgentHealthCheck()
    checks.register("bad", lambda: 1 / 0)  # type: ignore[return-value, arg-type]
    result = checks.run("bad")
    assert result.is_fail is True
    assert "ZeroDivision" in result.data["type"]


def test_run_propagates_exception_when_disabled():
    checks = AgentHealthCheck(catch_exceptions=False)
    checks.register("bad", lambda: 1 / 0)  # type: ignore[return-value, arg-type]
    with pytest.raises(ZeroDivisionError):
        checks.run("bad")


# ---------------------------------------------------------------------------
# run_all / run_many
# ---------------------------------------------------------------------------


def test_run_all_returns_all():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.ok())
    checks.register("b", lambda: HealthResult.warn())
    results = checks.run_all()
    assert set(results.keys()) == {"a", "b"}


def test_run_all_sorted():
    checks = AgentHealthCheck()
    checks.register("z", lambda: HealthResult.ok())
    checks.register("a", lambda: HealthResult.ok())
    assert list(checks.run_all().keys()) == ["a", "z"]


def test_run_all_empty():
    assert AgentHealthCheck().run_all() == {}


def test_run_many_subset():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.ok())
    checks.register("b", lambda: HealthResult.ok())
    checks.register("c", lambda: HealthResult.ok())
    results = checks.run_many("a", "c")
    assert set(results.keys()) == {"a", "c"}


def test_run_many_unknown_raises():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.ok())
    with pytest.raises(CheckNotFoundError):
        checks.run_many("a", "missing")


# ---------------------------------------------------------------------------
# overall_status / is_healthy
# ---------------------------------------------------------------------------


def test_overall_ok_when_all_pass():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.ok())
    checks.register("b", lambda: HealthResult.ok())
    assert checks.overall_status() is HealthStatus.OK
    assert checks.is_healthy() is True


def test_overall_warn_when_one_warns():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.ok())
    checks.register("b", lambda: HealthResult.warn())
    assert checks.overall_status() is HealthStatus.WARN
    assert checks.is_healthy() is False


def test_overall_fail_beats_warn():
    checks = AgentHealthCheck()
    checks.register("a", lambda: HealthResult.warn())
    checks.register("b", lambda: HealthResult.fail())
    assert checks.overall_status() is HealthStatus.FAIL


def test_overall_ok_when_empty():
    assert AgentHealthCheck().overall_status() is HealthStatus.OK


# ---------------------------------------------------------------------------
# check_names / count / is_empty / has
# ---------------------------------------------------------------------------


def test_check_names_sorted():
    checks = AgentHealthCheck()
    checks.register("z", lambda: HealthResult.ok())
    checks.register("a", lambda: HealthResult.ok())
    assert checks.check_names() == ["a", "z"]


def test_count_updates():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    assert checks.count == 1
    checks.unregister("x")
    assert checks.count == 0


def test_has_true():
    checks = AgentHealthCheck()
    checks.register("x", lambda: HealthResult.ok())
    assert checks.has("x") is True


def test_has_false():
    assert AgentHealthCheck().has("missing") is False
