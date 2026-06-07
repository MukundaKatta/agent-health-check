"""Unit tests for agent_health_check.

These tests use only the Python standard library (``unittest``) so they can run
without installing any third-party packages::

    python3 -m unittest discover -s tests

The ``src`` layout means the package must be importable; ``conftest_path`` (see
the ``sys.path`` shim below) makes that work whether or not the package has been
installed into the environment.
"""

import os
import sys
import unittest

# Make the ``src`` layout importable without an editable install. This keeps the
# suite runnable with a bare ``python3 -m unittest discover -s tests``.
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from agent_health_check import (  # noqa: E402
    CheckResult,
    HealthChecker,
    HealthReport,
    Status,
    fail,
    ok,
    warn,
)
import agent_health_check as ahc  # noqa: E402


# ---------------------------------------------------------------------------
# CheckResult
# ---------------------------------------------------------------------------

class TestCheckResult(unittest.TestCase):
    def test_check_result_ok(self):
        r = CheckResult(name="test", status=Status.OK)
        self.assertTrue(r.ok)
        self.assertFalse(r.failed)
        self.assertFalse(r.warned)

    def test_check_result_fail(self):
        r = CheckResult(name="test", status=Status.FAIL, message="broken")
        self.assertTrue(r.failed)
        self.assertFalse(r.ok)

    def test_check_result_warn(self):
        r = CheckResult(name="test", status=Status.WARN)
        self.assertTrue(r.warned)

    def test_check_result_repr(self):
        r = CheckResult(name="api", status=Status.OK)
        self.assertIn("api", repr(r))

    def test_default_details_is_isolated(self):
        # The mutable default must not be shared across instances.
        a = CheckResult(name="a", status=Status.OK)
        b = CheckResult(name="b", status=Status.OK)
        a.details["x"] = 1
        self.assertEqual(b.details, {})


class TestResultBuilders(unittest.TestCase):
    def test_ok_builder(self):
        r = ok("check1", "all good")
        self.assertEqual(r.status, Status.OK)
        self.assertEqual(r.message, "all good")

    def test_warn_builder(self):
        r = warn("check2", "borderline")
        self.assertEqual(r.status, Status.WARN)

    def test_fail_builder(self):
        r = fail("check3", "broken")
        self.assertEqual(r.status, Status.FAIL)

    def test_ok_builder_details(self):
        r = ok("c", remaining=5)
        self.assertEqual(r.details["remaining"], 5)


# ---------------------------------------------------------------------------
# HealthReport
# ---------------------------------------------------------------------------

class TestHealthReport(unittest.TestCase):
    def test_ok_all_pass(self):
        report = HealthReport(results=[ok("a"), ok("b")])
        self.assertTrue(report.ok)
        self.assertTrue(report.all_ok)

    def test_ok_with_warn(self):
        report = HealthReport(results=[ok("a"), warn("b")])
        self.assertTrue(report.ok)  # no FAIL
        self.assertFalse(report.all_ok)

    def test_not_ok_with_fail(self):
        report = HealthReport(results=[ok("a"), fail("b")])
        self.assertFalse(report.ok)

    def test_failed_list(self):
        report = HealthReport(results=[ok("a"), fail("b"), fail("c")])
        self.assertEqual(len(report.failed), 2)

    def test_warned_list(self):
        report = HealthReport(results=[ok("a"), warn("b")])
        self.assertEqual(len(report.warned), 1)

    def test_passed_list(self):
        report = HealthReport(results=[ok("a"), fail("b")])
        self.assertEqual(len(report.passed), 1)

    def test_skipped_list(self):
        report = HealthReport(results=[ok("a"), CheckResult(name="b", status=Status.SKIP)])
        self.assertEqual([r.name for r in report.skipped], ["b"])

    def test_len(self):
        report = HealthReport(results=[ok("a"), ok("b"), fail("c")])
        self.assertEqual(len(report), 3)

    def test_iter(self):
        report = HealthReport(results=[ok("a"), ok("b")])
        self.assertEqual([r.name for r in report], ["a", "b"])

    def test_empty_report_is_ok(self):
        report = HealthReport(results=[])
        self.assertTrue(report.ok)
        self.assertTrue(report.all_ok)

    def test_summary(self):
        report = HealthReport(results=[ok("a"), warn("b"), fail("c")])
        s = report.summary()
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["passed"], 1)
        self.assertEqual(s["warned"], 1)
        self.assertEqual(s["failed"], 1)
        self.assertFalse(s["ok"])
        self.assertEqual(s["checks"], {"a": "ok", "b": "warn", "c": "fail"})

    def test_ran_at_is_populated(self):
        report = HealthReport(results=[ok("a")])
        self.assertGreater(report.ran_at, 0)


# ---------------------------------------------------------------------------
# HealthChecker — registration
# ---------------------------------------------------------------------------

class TestRegistration(unittest.TestCase):
    def test_register_decorator(self):
        checker = HealthChecker()

        @checker.register("always_ok")
        def check():
            return True

        self.assertIn("always_ok", checker)

    def test_register_decorator_returns_original_function(self):
        checker = HealthChecker()

        @checker.register("c")
        def check():
            return True

        self.assertEqual(check(), True)

    def test_register_direct(self):
        checker = HealthChecker()
        checker.register("mycheck", lambda: True)
        self.assertIn("mycheck", checker)

    def test_add(self):
        checker = HealthChecker()
        checker.add("mycheck", lambda: True)
        self.assertIn("mycheck", checker)

    def test_remove(self):
        checker = HealthChecker()
        checker.add("x", lambda: True)
        checker.remove("x")
        self.assertNotIn("x", checker)

    def test_remove_unknown_is_noop(self):
        checker = HealthChecker()
        checker.remove("does-not-exist")  # must not raise

    def test_names(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.add("b", lambda: True)
        self.assertEqual(set(checker.names()), {"a", "b"})

    def test_len(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.add("b", lambda: True)
        self.assertEqual(len(checker), 2)

    def test_re_register_overwrites(self):
        checker = HealthChecker()
        checker.add("a", lambda: False)
        checker.add("a", lambda: True)
        self.assertEqual(len(checker), 1)
        self.assertTrue(checker.run_one("a").ok)


# ---------------------------------------------------------------------------
# HealthChecker — running checks
# ---------------------------------------------------------------------------

class TestRunning(unittest.TestCase):
    def test_run_all_pass(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.add("b", lambda: None)
        self.assertTrue(checker.run().ok)

    def test_run_bool_false_is_fail(self):
        checker = HealthChecker()
        checker.add("bad", lambda: False)
        report = checker.run()
        self.assertFalse(report.ok)
        self.assertEqual(report.failed[0].name, "bad")

    def test_run_exception_is_fail(self):
        checker = HealthChecker()
        checker.add("crash", lambda: 1 / 0)
        report = checker.run()
        self.assertFalse(report.ok)
        self.assertIn("division by zero", report.failed[0].message)

    def test_run_returns_check_result_directly(self):
        checker = HealthChecker()
        checker.add("custom", lambda: ok("custom", "all good"))
        report = checker.run()
        self.assertTrue(report.ok)
        self.assertEqual(report.passed[0].message, "all good")

    def test_run_returns_warn_result(self):
        checker = HealthChecker()
        checker.add("budget", lambda: warn("budget", "low"))
        report = checker.run()
        self.assertTrue(report.ok)  # WARN is not a failure
        self.assertEqual(report.warned[0].name, "budget")

    def test_run_returns_string_is_ok(self):
        checker = HealthChecker()
        checker.add("msg", lambda: "connected")
        report = checker.run()
        self.assertTrue(report.ok)
        self.assertEqual(report.passed[0].message, "connected")

    def test_run_duration_recorded(self):
        checker = HealthChecker()
        checker.add("timed", lambda: True)
        report = checker.run()
        self.assertGreaterEqual(report.results[0].duration_ms, 0)

    def test_run_duration_recorded_for_check_result(self):
        # A check that returns a CheckResult should still get a measured time.
        checker = HealthChecker()
        checker.add("custom", lambda: ok("custom"))
        report = checker.run()
        self.assertGreaterEqual(report.results[0].duration_ms, 0)

    def test_run_one(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        self.assertTrue(checker.run_one("a").ok)

    def test_run_one_unknown_raises(self):
        checker = HealthChecker()
        with self.assertRaises(KeyError):
            checker.run_one("nonexistent")

    def test_run_empty_checker(self):
        checker = HealthChecker()
        report = checker.run()
        self.assertTrue(report.ok)
        self.assertEqual(len(report), 0)

    def test_run_preserves_registration_order(self):
        checker = HealthChecker()
        checker.add("first", lambda: True)
        checker.add("second", lambda: True)
        checker.add("third", lambda: True)
        report = checker.run()
        self.assertEqual([r.name for r in report], ["first", "second", "third"])


# ---------------------------------------------------------------------------
# Enable / disable
# ---------------------------------------------------------------------------

class TestEnableDisable(unittest.TestCase):
    def test_disable_shows_as_skip(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.disable("a")
        report = checker.run()
        self.assertEqual(report.skipped[0].name, "a")

    def test_disabled_check_is_not_executed(self):
        calls = []
        checker = HealthChecker()
        checker.add("a", lambda: calls.append(1) or True)
        checker.disable("a")
        checker.run()
        self.assertEqual(calls, [])  # never invoked

    def test_enable_after_disable(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.disable("a")
        checker.enable("a")
        report = checker.run()
        self.assertEqual(report.passed[0].name, "a")

    def test_run_one_disabled_is_skip(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.disable("a")
        self.assertEqual(checker.run_one("a").status, Status.SKIP)

    def test_register_disabled(self):
        checker = HealthChecker()
        checker.add("a", lambda: True, enabled=False)
        report = checker.run()
        self.assertEqual(report.skipped[0].name, "a")

    def test_enable_unknown_is_noop(self):
        checker = HealthChecker()
        checker.enable("missing")  # must not raise

    def test_disable_unknown_is_noop(self):
        checker = HealthChecker()
        checker.disable("missing")  # must not raise


# ---------------------------------------------------------------------------
# Filtering: tags and names
# ---------------------------------------------------------------------------

class TestFiltering(unittest.TestCase):
    def test_tag_filter(self):
        checker = HealthChecker()
        checker.add("api", lambda: True, tags={"network"})
        checker.add("budget", lambda: True, tags={"budget"})
        report = checker.run(tags={"network"})
        self.assertEqual(len(report), 1)
        self.assertEqual(report.results[0].name, "api")

    def test_tag_filter_matches_any(self):
        checker = HealthChecker()
        checker.add("api", lambda: True, tags={"network", "critical"})
        report = checker.run(tags={"critical"})
        self.assertEqual(len(report), 1)

    def test_tag_filter_accepts_list(self):
        checker = HealthChecker()
        checker.add("api", lambda: True, tags=["network"])
        report = checker.run(tags=["network"])
        self.assertEqual(len(report), 1)

    def test_names_filter(self):
        checker = HealthChecker()
        checker.add("a", lambda: True)
        checker.add("b", lambda: True)
        report = checker.run(names=["a"])
        self.assertEqual(len(report), 1)

    def test_tag_filter_no_match_returns_empty(self):
        checker = HealthChecker()
        checker.add("a", lambda: True, tags={"x"})
        report = checker.run(tags={"y"})
        self.assertEqual(len(report), 0)

    def test_names_and_tags_combined(self):
        checker = HealthChecker()
        checker.add("a", lambda: True, tags={"net"})
        checker.add("b", lambda: True, tags={"net"})
        report = checker.run(names=["a"], tags={"net"})
        self.assertEqual([r.name for r in report], ["a"])


# ---------------------------------------------------------------------------
# Module-level default checker
# ---------------------------------------------------------------------------

class TestModuleLevelApi(unittest.TestCase):
    def setUp(self):
        # Isolate the shared default checker for each test.
        self._default = ahc.core._default_checker
        ahc.core._default_checker = HealthChecker()

    def tearDown(self):
        ahc.core._default_checker = self._default

    def test_module_register_and_run(self):
        ahc.register("ping", lambda: True)
        report = ahc.run()
        self.assertTrue(report.ok)
        self.assertEqual(report.passed[0].name, "ping")

    def test_module_register_decorator(self):
        @ahc.register("ping")
        def check():
            return True

        self.assertTrue(ahc.run().ok)

    def test_module_run_one(self):
        ahc.register("ping", lambda: True)
        self.assertTrue(ahc.run_one("ping").ok)


if __name__ == "__main__":
    unittest.main()
