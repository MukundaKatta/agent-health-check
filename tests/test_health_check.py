import pytest
from agent_health_check import (
    Status, CheckResult, HealthReport, HealthChecker,
    ok, warn, fail,
)


# ---------------------------------------------------------------------------
# CheckResult
# ---------------------------------------------------------------------------

def test_check_result_ok():
    r = CheckResult(name="test", status=Status.OK)
    assert r.ok
    assert not r.failed
    assert not r.warned

def test_check_result_fail():
    r = CheckResult(name="test", status=Status.FAIL, message="broken")
    assert r.failed
    assert not r.ok

def test_check_result_warn():
    r = CheckResult(name="test", status=Status.WARN)
    assert r.warned

def test_check_result_repr():
    r = CheckResult(name="api", status=Status.OK)
    assert "api" in repr(r)

def test_ok_builder():
    r = ok("check1", "all good")
    assert r.status == Status.OK
    assert r.message == "all good"

def test_warn_builder():
    r = warn("check2", "borderline")
    assert r.status == Status.WARN

def test_fail_builder():
    r = fail("check3", "broken")
    assert r.status == Status.FAIL

def test_ok_builder_details():
    r = ok("c", remaining=5)
    assert r.details["remaining"] == 5


# ---------------------------------------------------------------------------
# HealthReport
# ---------------------------------------------------------------------------

def test_health_report_ok_all_pass():
    results = [ok("a"), ok("b")]
    report = HealthReport(results=results)
    assert report.ok
    assert report.all_ok

def test_health_report_ok_with_warn():
    results = [ok("a"), warn("b")]
    report = HealthReport(results=results)
    assert report.ok      # no FAIL
    assert not report.all_ok

def test_health_report_not_ok_with_fail():
    results = [ok("a"), fail("b")]
    report = HealthReport(results=results)
    assert not report.ok

def test_health_report_failed_list():
    results = [ok("a"), fail("b"), fail("c")]
    report = HealthReport(results=results)
    assert len(report.failed) == 2

def test_health_report_warned_list():
    results = [ok("a"), warn("b")]
    report = HealthReport(results=results)
    assert len(report.warned) == 1

def test_health_report_passed_list():
    results = [ok("a"), fail("b")]
    report = HealthReport(results=results)
    assert len(report.passed) == 1

def test_health_report_len():
    results = [ok("a"), ok("b"), fail("c")]
    report = HealthReport(results=results)
    assert len(report) == 3

def test_health_report_iter():
    results = [ok("a"), ok("b")]
    report = HealthReport(results=results)
    names = [r.name for r in report]
    assert names == ["a", "b"]

def test_health_report_summary():
    results = [ok("a"), warn("b"), fail("c")]
    report = HealthReport(results=results)
    s = report.summary()
    assert s["total"] == 3
    assert s["passed"] == 1
    assert s["warned"] == 1
    assert s["failed"] == 1
    assert not s["ok"]


# ---------------------------------------------------------------------------
# HealthChecker — registration
# ---------------------------------------------------------------------------

def test_register_decorator():
    checker = HealthChecker()

    @checker.register("always_ok")
    def check():
        return True

    assert "always_ok" in checker

def test_register_direct():
    checker = HealthChecker()
    checker.register("mycheck", lambda: True)
    assert "mycheck" in checker

def test_add():
    checker = HealthChecker()
    checker.add("mycheck", lambda: True)
    assert "mycheck" in checker

def test_remove():
    checker = HealthChecker()
    checker.add("x", lambda: True)
    checker.remove("x")
    assert "x" not in checker

def test_names():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.add("b", lambda: True)
    assert set(checker.names()) == {"a", "b"}

def test_len():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.add("b", lambda: True)
    assert len(checker) == 2


# ---------------------------------------------------------------------------
# HealthChecker — running checks
# ---------------------------------------------------------------------------

def test_run_all_pass():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.add("b", lambda: None)
    report = checker.run()
    assert report.ok

def test_run_bool_false_is_fail():
    checker = HealthChecker()
    checker.add("bad", lambda: False)
    report = checker.run()
    assert not report.ok
    assert report.failed[0].name == "bad"

def test_run_exception_is_fail():
    checker = HealthChecker()
    checker.add("crash", lambda: 1 / 0)
    report = checker.run()
    assert not report.ok
    assert "division by zero" in report.failed[0].message

def test_run_returns_check_result_directly():
    checker = HealthChecker()
    checker.add("custom", lambda: ok("custom", "all good"))
    report = checker.run()
    assert report.ok
    assert report.passed[0].message == "all good"

def test_run_returns_string_is_ok():
    checker = HealthChecker()
    checker.add("msg", lambda: "connected")
    report = checker.run()
    assert report.ok
    assert report.passed[0].message == "connected"

def test_run_duration_recorded():
    checker = HealthChecker()
    checker.add("timed", lambda: True)
    report = checker.run()
    assert report.results[0].duration_ms >= 0

def test_run_one():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    result = checker.run_one("a")
    assert result.ok

def test_run_one_unknown_raises():
    checker = HealthChecker()
    with pytest.raises(KeyError):
        checker.run_one("nonexistent")

def test_run_empty_checker():
    checker = HealthChecker()
    report = checker.run()
    assert report.ok
    assert len(report) == 0


# ---------------------------------------------------------------------------
# Enable / disable
# ---------------------------------------------------------------------------

def test_disable_shows_as_skip():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.disable("a")
    report = checker.run()
    assert report.skipped[0].name == "a"

def test_enable_after_disable():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.disable("a")
    checker.enable("a")
    report = checker.run()
    assert report.passed[0].name == "a"

def test_run_one_disabled_is_skip():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.disable("a")
    result = checker.run_one("a")
    assert result.status == Status.SKIP

def test_register_disabled():
    checker = HealthChecker()
    checker.add("a", lambda: True, enabled=False)
    report = checker.run()
    assert report.skipped[0].name == "a"


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

def test_tag_filter():
    checker = HealthChecker()
    checker.add("api", lambda: True, tags={"network"})
    checker.add("budget", lambda: True, tags={"budget"})
    report = checker.run(tags={"network"})
    assert len(report) == 1
    assert report.results[0].name == "api"

def test_names_filter():
    checker = HealthChecker()
    checker.add("a", lambda: True)
    checker.add("b", lambda: True)
    report = checker.run(names=["a"])
    assert len(report) == 1

def test_tag_filter_no_match_returns_empty():
    checker = HealthChecker()
    checker.add("a", lambda: True, tags={"x"})
    report = checker.run(tags={"y"})
    assert len(report) == 0
