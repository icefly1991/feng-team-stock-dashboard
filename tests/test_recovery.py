import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from scripts import recovery, update_health as health
from scripts.data_pipeline import reliability as rel
from scripts.data_pipeline.active_source import CachedSource


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = patch.dict(os.environ, {"GITHUB_SHA": "HEAD", "GITHUB_RUN_ID": "200",
                                         "GITHUB_OUTPUT": str(self.root / "output"),
                                         "RECOVERY_MARKER": str(self.root / "marker")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.target = "20261230"
        self.old = "20261229"
        self.failed = dict(retry=False, deploy_only=False, transient=False, same_code=True, id="123")

    def test_scheduled_checks_skip_fresh_and_never_roll_back(self):
        for primary in (False, True):
            self.assertEqual(recovery.decide(self.target, self.target, primary, []), ("skip", ""))
            with self.assertRaisesRegex(RuntimeError, "rollback"):
                recovery.decide(self.target, self.old, primary, [])

    def test_missed_schedule_transient_error_and_retry_limit(self):
        for primary, mode in ((True, "collect"), (False, "recover")):
            self.assertEqual(recovery.decide(self.old, self.target, primary, []), (mode, ""))
            self.assertEqual(recovery.decide(self.old, self.target, primary, [dict(self.failed, transient=True)]),
                             ("recover", ""))
            with self.assertRaisesRegex(RuntimeError, "already attempted"):
                recovery.decide(self.old, self.target, primary, [dict(self.failed, retry=True)])
            with self.assertRaisesRegex(RuntimeError, "permanent"):
                recovery.decide(self.old, self.target, primary, [self.failed])

    def test_pages_failure_reuses_only_successful_build_from_current_revision(self):
        run = dict(id=123, created_at="2026-12-30T18:01:00Z", conclusion="failure", head_sha="HEAD")
        job = dict(name="collect 20261230", conclusion="success", steps=[
            dict(name="Retain generated data for diagnosis and safe retries", conclusion="success")])
        for sha, reuse in (("HEAD", "123"), ("new", "")):
            with patch.object(recovery, "github", side_effect=[{"workflow_runs": [dict(run, head_sha=sha)]},
                                                               {"jobs": [job]}]):
                self.assertEqual(recovery.decide(self.old, self.target, False, recovery.history(self.target)),
                                 ("recover", reuse))
        with patch.object(recovery, "github", side_effect=[{"workflow_runs": [run]}, {"jobs": [dict(job, conclusion="failure")]}]):
            with self.assertRaisesRegex(RuntimeError, "permanent"):
                recovery.decide(self.old, self.target, False, recovery.history(self.target))

    def test_recovery_checks_live_release_before_skipping_even_with_warnings(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "CRON": "7 0 * * *"}), \
                patch.object(recovery, "github", return_value={"commit": {"sha": "HEAD"}}), \
                patch.object(health, "trading_calendar", return_value={}), \
                patch.object(health, "expected_trade_date", return_value=self.target), \
                patch.object(health, "request_json", return_value={"trade_date": self.target, "run_id": "123.1"}), \
                patch.object(health, "check_online", return_value={"warnings": ["history"]}) as verify:
            recovery.plan()
            verify.assert_called_once_with(recovery.SITE, self.target, "123.1")
            self.assertIn("mode=skip", (self.root / "output").read_text())

    def test_older_revision_or_new_session_blocks_deploy(self):
        with patch.object(recovery, "github", return_value={"commit": {"sha": "new"}}):
            with self.assertRaisesRegex(RuntimeError, "Superseded"):
                recovery.check_head()
        with patch.dict(os.environ, {"BUILD_TARGET": self.old}), \
                patch.object(recovery, "github", return_value={"commit": {"sha": "HEAD"}}), \
                patch.object(health, "trading_calendar", return_value={}), \
                patch.object(health, "expected_trade_date", return_value=self.target):
            with self.assertRaisesRegex(RuntimeError, "trading session"):
                recovery.check_head()

    @patch.object(recovery.time, "sleep")
    def test_pages_timeout_probes_before_republishing(self, sleep):
        with patch.object(health, "request_json", side_effect=[
            dict(trade_date=self.target, run_id="200.1"), dict(trade_date=self.old, run_id="190.1"),
            dict(trade_date="20261231", run_id="201.1")]), \
                patch.object(health, "check_online") as verify, patch.object(recovery, "check_head") as head:
            self.assertFalse(recovery.retry_pages(self.target, "200.1"))
            verify.assert_called_once_with(recovery.SITE, self.target, "200.1")
            self.assertTrue(recovery.retry_pages(self.target, "200.1"))
            head.assert_called_once()
            with self.assertRaisesRegex(RuntimeError, "safely retry"):
                recovery.retry_pages(self.target, "200.1")

    def frame(self, day, n=5000):
        return pd.DataFrame({"trade_date": day, "ts_code": [str(i) for i in range(n)]})

    @patch.object(rel.time, "sleep")
    def test_market_delayed_then_ready_and_later_partial_snapshot(self, sleep):
        pro = Mock()
        full = self.frame(self.target)
        pro.daily.side_effect = [self.frame(self.old), full, full]
        pro.daily_basic.side_effect = [full.iloc[:2000], full]
        result = rel.readiness(pro, self.target, self.old)
        self.assertEqual(len(result), 5000)
        sleep.assert_called_once_with(30)
        path = self.root / "symbols"
        path.write_text("\n".join(result))
        with patch.dict(os.environ, {"MARKET_CODES": str(path)}):
            rel.check_snapshot(full, self.target)
            with self.assertRaises(rel.NotReady):
                rel.check_snapshot(full.iloc[:-1], self.target)

    @patch.object(rel.time, "sleep")
    def test_market_wide_drop_and_bad_dates_fail_closed(self, sleep):
        pro = Mock()
        pro.daily.side_effect = [self.frame(self.old)] + [self.frame(self.target, 4200)] * 3
        pro.daily_basic.return_value = self.frame(self.target, 4200)
        with self.assertRaises(rel.NotReady):
            rel.readiness(pro, self.target, self.old)
        self.assertTrue((self.root / "marker").exists())
        self.assertEqual(sleep.call_count, 2)
        with self.assertRaises(ValueError):
            rel.codes(self.frame(self.old), self.target)

    @patch.object(rel.time, "sleep")
    def test_stock_timeout_retried_permission_and_invalid_not_retried(self, sleep):
        fetch = Mock(side_effect=[TimeoutError(), 42])
        self.assertEqual(rel.retry(fetch, "stock"), 42)
        self.assertEqual(fetch.call_count, 2)
        for exc in (RuntimeError("接口权限不足"), ValueError("bad price")):
            fetch = Mock(side_effect=exc)
            with self.assertRaises(type(exc)):
                rel.retry(fetch, "stock")
            fetch.assert_called_once()
        self.assertFalse((self.root / "marker").exists())

    @patch.object(rel.time, "sleep")
    def test_corrupt_cache_refetches(self, sleep):
        pro = Mock()
        pro.daily.return_value = self.frame(self.target, 3)
        source = CachedSource(pro, self.root, self.target)
        source.query("daily")
        next((self.root / "daily").glob("*.json")).write_text("{")
        self.assertEqual(len(source.query("daily")), 3)
        self.assertEqual(pro.daily.call_count, 2)

    def test_monitor_healthy_and_critical(self):
        report = self.root / "report"
        clock = datetime(2026, 12, 31, 8, tzinfo=health.TZ)
        with patch.object(health, "datetime") as dt, patch.object(health, "trading_calendar", return_value={"days": {self.target: "1"}}), \
                patch.object(health, "check_online", side_effect=[dict(run_id="123.1", trade_date=self.target),
                                                                dict(run_id="124.1", trade_date="20261231"),
                                                                ValueError("Published trade date stale")]), \
                patch("sys.argv", ["health", "monitor", "--report", str(report)]):
            dt.now.return_value = clock
            health.main()
            self.assertEqual(json.loads(report.read_text())["level"], "healthy")
            with self.assertRaises(SystemExit):
                health.main()
            self.assertIn("completed trading session", json.loads(report.read_text())["detail"])
            with self.assertRaises(SystemExit):
                health.main()
            self.assertEqual(json.loads(report.read_text())["level"], "critical")
