import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from data_pipeline.config import RuntimeConfig, WatchlistItem
from data_pipeline.indicators import build_metrics
from data_pipeline.summary import build_dashboard_payload
from data_pipeline import tushare_client as pipeline
import reconcile_watchlist as reuse
import update_health as health
from watchlist_status import terminal_row, QUOTE_FIELDS
from scripts import generate_growth_history as charts


class WatchlistLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.data = self.root / "public/data"
        self.data.mkdir(parents=True)
        self.watchlist = [WatchlistItem("688121", "delisted"), WatchlistItem("000001", "active")]
        self.snapshot = {"as_of": "20261225", "stocks": {
            "688121.SH": {"ts_code": "688121.SH", "name": "delisted", "list_status": "D", "delist_date": "20261204"},
            "000001.SZ": {"ts_code": "000001.SZ", "name": "active", "list_status": "L"},
        }}
        self.write_snapshot()
        self.config = RuntimeConfig("unused", self.root, self.root / "stock_list.csv", self.data / "dashboard.json",
                                    self.watchlist, ("qfq", "none"), "2026-12-25 23:00", "20250812", "20261225", "20260101")
        with patch.object(pipeline.ts, "pro_api", return_value=Mock()):
            self.client = pipeline.TusharePipelineClient(self.config)

    def write_snapshot(self):
        (self.data / "listing-status.json").write_text(json.dumps(self.snapshot), encoding="utf-8")

    def row(self):
        return {"code": "000001", "name": "active", "close": 10, "today_return_pct": 2}

    def payload(self, result):
        return build_dashboard_payload(result.rows_by_adjustment, result.errors,
                                       len(self.watchlist),
                                       updated_at=self.config.updated_at, trade_date=result.latest_trade_date)

    def test_delisted_stock_is_retained_without_any_price_request(self):
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261225")) as fetch:
            result = self.client.build_adjustment_rows("20261225")
        self.assertEqual([c.args[0].code for c in fetch.call_args_list], ["000001", "000001"])
        self.assertEqual(result.errors, [])
        self.assertEqual(result.successful_stocks, 1)
        self.assertEqual(result.failed_stocks, 0)
        payload = self.payload(result)
        self.assertEqual(payload["adjustments"]["qfq"]["rows"][0]["code"], "688121")
        self.assertEqual(payload["configured_watchlist_total"], 2)
        self.assertEqual(health.validate_core("dashboard.json", payload, "20261225"), 4)
        retired = payload["adjustments"]["qfq"]["rows"][0]
        self.assertEqual(retired["delist_date"], "20261204")
        self.assertTrue(all(retired[key] is None for key in QUOTE_FIELDS))

    def test_stale_or_missing_lifecycle_is_not_silently_skipped(self):
        self.snapshot["as_of"] = "20261224"
        self.write_snapshot()
        with self.assertRaisesRegex(RuntimeError, "Refresh listing"):
            self.client.build_adjustment_rows("20261225")
        self.snapshot["as_of"] = "20261225"
        del self.snapshot["stocks"]["000001.SZ"]
        self.write_snapshot()
        with self.assertRaisesRegex(RuntimeError, "Listing status unavailable"):
            self.client.build_adjustment_rows("20261225")
        self.snapshot["stocks"]["000001.SZ"] = {"ts_code": "000001.SZ", "list_status": "unknown"}
        self.write_snapshot()
        with self.assertRaisesRegex(RuntimeError, "Listing status unavailable"):
            self.client.build_adjustment_rows("20261225")

    def test_future_delisting_and_st_name_are_not_excluded(self):
        self.snapshot["stocks"]["688121.SH"]["delist_date"] = "20270101"
        self.snapshot["stocks"]["000001.SZ"]["name"] = "*ST active"
        self.write_snapshot()
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: ({**self.row(), "code": item.code}, "20261225")):
            result = self.client.build_adjustment_rows("20261225")
        self.assertEqual(result.terminal_stocks, [])
        self.assertEqual(result.successful_stocks, 2)

    def test_stale_quote_keeps_actual_date_and_is_not_counted_as_today(self):
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261218")):
            result = self.client.build_adjustment_rows("20261225")
        payload = self.payload(result)
        row = next(row for row in payload["adjustments"]["qfq"]["rows"] if row["code"] == "000001")
        self.assertEqual(row["last_trade_date"], "20261218")
        self.assertIsNone(row["today_return_pct"])
        self.assertEqual(payload["adjustments"]["qfq"]["summary"]["today_up"], 0)
        self.assertEqual(payload["trade_date"], "20261225")
        health.validate_core("dashboard.json", payload, "20261225")
        row["today_return_pct"] = 2
        with self.assertRaisesRegex(ValueError, "stale quote"):
            health.validate_core("dashboard.json", payload, "20261225")

    def test_only_lagging_adjustment_refetched_when_market_confirms_trading(self):
        self.client.active_quotes = {"000001.SZ"}
        with patch.object(self.client, "fetch_row", side_effect=[
                (self.row(), "20261224"), (self.row(), "20261225"), (self.row(), "20261225")]) as fetch, \
                patch("time.sleep"):
            result = self.client.build_adjustment_rows("20261225")
        self.assertEqual([call.args[1] for call in fetch.call_args_list], ["qfq", "qfq", "none"])
        self.assertEqual(result.errors, [])
        self.assertEqual(result.rows_by_adjustment["qfq"][1]["today_return_pct"], 2)

    def test_provider_error_remains_a_failure(self):
        with patch.object(self.client, "fetch_row", side_effect=RuntimeError("provider unavailable")):
            result = self.client.build_adjustment_rows("20261225")
        self.assertEqual(result.failed_stocks, 1)
        self.assertEqual(len(result.errors), 2)
        with self.assertRaisesRegex(ValueError, "generation errors"):
            health.validate_core("dashboard.json", self.payload(result), "20261225")

    def test_entire_watchlist_delisted_keeps_all_placeholder_rows(self):
        self.snapshot["stocks"]["000001.SZ"].update(list_status="D", delist_date="20261204")
        self.write_snapshot()
        with patch.object(self.client, "fetch_row") as fetch:
            result = self.client.build_adjustment_rows("20261225")
        fetch.assert_not_called()
        self.assertEqual(health.validate_core("dashboard.json", self.payload(result), "20261225"), 4)

    def test_termination_decision_does_not_invent_delisting_date(self):
        row = terminal_row("000001", "retained", {
            "status": "termination_decided", "published_at": "20261220", "title": "termination decided"
        }, {"list_status": "L"})
        self.assertIsNone(row["delist_date"])
        self.assertEqual(row["listing_status_date"], "20261220")
        self.assertTrue(all(row[key] is None for key in QUOTE_FIELDS))

    def test_terminal_quotes_and_inconsistent_adjustments_are_rejected(self):
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261225")):
            payload = self.payload(self.client.build_adjustment_rows("20261225"))
        retired = payload["adjustments"]["qfq"]["rows"][0]
        retired["close"] = 0.4
        with self.assertRaisesRegex(ValueError, "missing indicators"):
            health.validate_core("dashboard.json", payload, "20261225")
        retired["close"] = None
        retired["delist_date"] = "20261203"
        with self.assertRaisesRegex(ValueError, "lifecycle statuses differ"):
            health.validate_core("dashboard.json", payload, "20261225")

    def test_terminal_rows_do_not_request_chart_data(self):
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261225")):
            payload = self.payload(self.client.build_adjustment_rows("20261225"))
        (self.data / "dashboard.json").write_text(json.dumps(payload))
        frame = pd.DataFrame({"trade_date": ["20261224", "20261225"], "open": [10, 10],
                              "close": [10, 10], "high": [11, 11], "low": [9, 9], "vol": [100, 100]})
        with patch.object(charts, "ROOT", self.root), patch.dict(charts.os.environ, {"TUSHARE_TOKEN": "unused"}), \
                patch.object(charts.ts, "pro_api"), patch.object(charts.ts, "pro_bar", return_value=frame) as fetch, \
                patch.object(charts.time, "sleep"):
            charts.generate("watchlist")
        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(all(call.kwargs["ts_code"] == "000001.SZ" for call in fetch.call_args_list))

    def frame(self, count):
        return pd.DataFrame({"trade_date": pd.bdate_range(end="2026-12-25", periods=count).strftime("%Y%m%d"),
                             "close": 10., "high": 12., "low": 8., "pct_chg": 1.})

    def test_long_suspension_expands_query_without_changing_metric_periods(self):
        with patch.object(pipeline.ts, "pro_bar", side_effect=[self.frame(249), self.frame(400)]) as fetch:
            row, date = self.client.fetch_row(self.watchlist[1], "qfq")
        self.assertLess(fetch.call_args_list[1].kwargs["start_date"], self.config.start_date)
        self.assertEqual(row["distance_ma250_pct"], 0)
        self.assertEqual(date, "20261225")

    def test_empty_recent_window_after_long_suspension_still_loads_older_history(self):
        for recent in (None, pd.DataFrame()):
            with self.subTest(recent=type(recent).__name__), patch.object(
                pipeline.ts, "pro_bar", side_effect=[recent, self.frame(400)]
            ) as fetch:
                row, date = self.client.fetch_row(self.watchlist[1], "none")
                self.assertEqual(fetch.call_count, 2)
                self.assertEqual(row["close"], 10)
                self.assertEqual(date, "20261225")
        with patch.object(pipeline.ts, "pro_bar", side_effect=[None, None]):
            with self.assertRaisesRegex(ValueError, "no bars"):
                self.client.fetch_row(self.watchlist[1], "none")

    def test_resumption_restores_daily_change_without_persisting_suspended_state(self):
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261218")):
            suspended = self.client.build_adjustment_rows("20261225")
        self.assertIsNone(next(row for row in suspended.rows_by_adjustment["qfq"] if row["code"] == "000001")["today_return_pct"])
        with patch.object(self.client, "fetch_row", side_effect=lambda item, adj: (self.row(), "20261225")):
            resumed = self.client.build_adjustment_rows("20261225")
        payload = self.payload(resumed)
        self.assertEqual(next(row for row in payload["adjustments"]["qfq"]["rows"] if row["code"] == "000001")["today_return_pct"], 2)
        self.assertEqual(payload["adjustments"]["qfq"]["summary"]["today_up"], 1)

    def write_charts(self, last="2026-12-25", close=10):
        for mode in ("qfq", "none"):
            folder = self.data / "watchlist-history" / mode
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "000001.json").write_text(json.dumps({
                "actual_end": last, "trade_date": "20261225", "metrics": {"close": close}
            }))

    def test_true_short_history_uses_null_instead_of_invented_indicators(self):
        metrics = build_metrics(self.frame(100), "20260101", allow_short_history=True)
        for key in ("distance_ma250_pct", "distance_52w_high_pct", "distance_52w_low_pct", "position_52w_pct"):
            self.assertIsNone(metrics[key])
        self.assertEqual(metrics["close"], 10)
        self.assertEqual(metrics["ytd_return_pct"], 0)
        with self.assertRaises(ValueError):
            build_metrics(self.frame(100), "20260101")
        bad = self.frame(100)
        bad.loc[0, "close"] = float("nan")
        with self.assertRaisesRegex(ValueError, "Invalid"):
            build_metrics(bad, "20260101", allow_short_history=True)

    def test_reuse_recovers_only_confirmed_delisted_errors(self):
        data = build_dashboard_payload({mode: [self.row()] for mode in ("qfq", "none")},
                                      [{"code": "688121", "error": "insufficient history"}], 2,
                                      updated_at="2026-12-25 23:00", trade_date="20261225")
        path = self.data / "dashboard.json"
        path.write_text(json.dumps(data))
        self.write_charts()
        with patch.object(reuse, "load_watchlist", return_value=self.watchlist):
            reuse.reconcile(self.data, "20261225")
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["updated_at"], data["updated_at"])
        self.assertNotIn("errors", result)
        self.assertEqual(health.validate_core("dashboard.json", result, "20261225"), 4)
        data["errors"].append({"code": "000001", "error": "network"})
        path.write_text(json.dumps(data))
        with patch.object(reuse, "load_watchlist", return_value=self.watchlist), self.assertRaisesRegex(ValueError, "active-stock errors"):
            reuse.reconcile(self.data, "20261225")
        self.assertEqual(json.loads(path.read_text())["errors"], data["errors"])

    def test_reused_suspended_quote_gets_actual_date_and_resumption_reuses_current_quote(self):
        data = build_dashboard_payload({mode: [self.row()] for mode in ("qfq", "none")}, [], 2,
                                      updated_at="2026-12-25 23:00", trade_date="20261225")
        path = self.data / "dashboard.json"
        for date, expected_up in (("2026-12-18", 0), ("2026-12-25", 1)):
            with self.subTest(date=date):
                path.write_text(json.dumps(data))
                self.write_charts(last=date)
                with patch.object(reuse, "load_watchlist", return_value=self.watchlist):
                    reuse.reconcile(self.data, "20261225")
                result = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(result["adjustments"]["qfq"]["rows"][0]["last_trade_date"], date.replace("-", ""))
                self.assertEqual(result["adjustments"]["qfq"]["summary"]["today_up"], expected_up)
                health.validate_core("dashboard.json", result, "20261225")
        path.write_text(json.dumps(data))
        self.write_charts(close=999)
        with patch.object(reuse, "load_watchlist", return_value=self.watchlist), self.assertRaisesRegex(ValueError, "differs"):
            reuse.reconcile(self.data, "20261225")
        self.assertEqual(json.loads(path.read_text()), data)


if __name__ == "__main__":
    unittest.main()
