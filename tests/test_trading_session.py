import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from scripts import trading_session as session
from scripts import update_health as health
from scripts import generate_growth_market_dashboard as growth
from scripts.data_pipeline import tushare_client as pipeline
from scripts.data_pipeline.config import WatchlistItem


class TradingSessionTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        os.environ.pop(session.TARGET_ENV, None)

    def calendar(self, now, closed=()):
        cutoff = session.session_cutoff(now)
        days = {}
        for offset in range(46):
            day = cutoff - timedelta(days=offset)
            key = day.strftime("%Y%m%d")
            days[key] = str(int(day.weekday() < 5 and key not in closed))
        return {"days": days}

    def provider(self, now, closed=()):
        pro = Mock()
        pro.trade_cal.return_value = pd.DataFrame([
            {"cal_date": day, "is_open": opened}
            for day, opened in self.calendar(now, closed)["days"].items()
        ])
        return pro

    def test_three_production_midnight_failures_use_completed_session(self):
        for day in (29, 30, 31):
            now = datetime(2026, 12, day, 0, 2, tzinfo=session.TZ)
            expected = f"202612{day - 1}"
            with self.subTest(day=day):
                pro = self.provider(now)
                # Even an unexpected future row cannot become the target.
                pro.trade_cal.return_value.loc[len(pro.trade_cal.return_value)] = [f"202612{day}", "1"]
                self.assertEqual(session.resolve_trade_date(pro, now), expected)
                self.assertEqual(pro.trade_cal.call_args.kwargs["end_date"], expected)

    def test_weekend_holiday_and_new_year(self):
        for now, closed, expected in (
            (datetime(2026, 12, 28, 0, tzinfo=session.TZ), (), "20261225"),
            (datetime(2027, 1, 1, 0, tzinfo=session.TZ), (), "20261231"),
            (datetime(2027, 1, 4, 0, tzinfo=session.TZ), ("20270101",), "20261231"),
        ):
            with self.subTest(now=now):
                self.assertEqual(session.resolve_trade_date(self.provider(now, closed), now), expected)

    def test_same_cutoff_in_utc_and_before_after_close(self):
        for hour, expected in ((15, "20261229"), (16, "20261230")):
            now = datetime(2026, 12, 30, hour, tzinfo=session.TZ)
            self.assertEqual(session.resolve_trade_date(self.provider(now), now), expected)
            self.assertEqual(session.session_cutoff(now), session.session_cutoff(now.astimezone(timezone.utc)))

    def test_pin_survives_midnight_and_next_session_close_without_requery(self):
        with patch.dict(os.environ, {session.TARGET_ENV: "20261230"}):
            pro = Mock()
            for now in (datetime(2026, 12, 30, 23, tzinfo=session.TZ),
                        datetime(2026, 12, 31, 17, tzinfo=session.TZ)):
                self.assertEqual(session.resolve_trade_date(pro, now), "20261230")
            pro.trade_cal.assert_not_called()

    def test_invalid_or_uncompleted_pin_is_rejected(self):
        for value in ("", "2026123", "20260230", "20261231\n", "20261231"):
            with self.subTest(value=value), patch.dict(os.environ, {session.TARGET_ENV: value}):
                with self.assertRaises(ValueError):
                    session.resolve_trade_date(Mock(), datetime(2026, 12, 31, 0, tzinfo=session.TZ))

    def test_missing_calendar_day_or_transport_error_never_falls_back(self):
        now = datetime(2026, 12, 31, 0, tzinfo=session.TZ)
        pro = self.provider(now)
        pro.trade_cal.return_value = pro.trade_cal.return_value.iloc[1:]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            session.resolve_trade_date(pro, now)
        pro.trade_cal.side_effect = RuntimeError("unavailable")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            session.resolve_trade_date(pro, now)
        pro.daily_basic.assert_not_called()

    def test_preflight_exports_exact_context_target_for_following_steps(self):
        now = datetime(2026, 12, 31, 0, 2, tzinfo=session.TZ)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env_file = root / "github-env"
            with patch.object(health, "datetime") as clock, \
                    patch.object(health, "trading_calendar", return_value=self.calendar(now)), \
                    patch.dict(os.environ, {"GITHUB_ENV": str(env_file)}):
                clock.now.return_value = now
                health.preflight(root)
            context = json.loads((root / "update-context.json").read_text())
            self.assertEqual(context["expected_trade_date"], "20261230")
            self.assertEqual(env_file.read_text(), "DASHBOARD_TRADE_DATE=20261230\n")

    def test_watchlist_growth_and_small_cap_share_pin(self):
        # Small-cap imports this same growth resolver.
        from scripts.generate_small_cap_dashboard import get_latest_trade_date
        now = datetime(2026, 12, 31, 0, 2, tzinfo=session.TZ)
        pro = Mock()
        client = object.__new__(pipeline.TusharePipelineClient)
        client.config = Mock(updated_at="2026-12-31 00:02")
        client.pro = pro
        with patch.dict(os.environ, {session.TARGET_ENV: "20261230"}), patch.object(growth, "datetime") as clock:
            clock.now.return_value = now
            clock.combine.side_effect = datetime.combine
            self.assertEqual(client.get_latest_market_trade_date(), "20261230")
            self.assertEqual(growth.get_latest_trade_date(pro, now.date()), "20261230")
            self.assertEqual(get_latest_trade_date(pro, now.date()), "20261230")
        pro.trade_cal.assert_not_called()

    def test_watchlist_both_adjustments_and_expanded_query_use_target_year(self):
        client = object.__new__(pipeline.TusharePipelineClient)
        client.config = Mock(end_date="20270101", start_date="20250801", year_start="20270101")
        client.pro = Mock()
        client._market_trade_date = "20261231"
        frame = pd.DataFrame({"trade_date": ["20261231"]})
        for adjustment in ("qfq", "none"):
            with self.subTest(adjustment=adjustment), \
                    patch.object(pipeline.ts, "pro_bar", side_effect=[None, frame]) as fetch, \
                    patch.object(pipeline, "build_metrics", return_value={"close": 10}) as metrics:
                client.fetch_row(WatchlistItem("000001", "test"), adjustment)
                self.assertTrue(all(call.kwargs["end_date"] == "20261231" for call in fetch.call_args_list))
                self.assertEqual(metrics.call_args.args[1], "20260101")

    def test_early_watchlist_check_rejects_next_day_label(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            health.write_json(root / "update-context.json", {"expected_trade_date": "20261230"})
            health.write_json(root / "dashboard.json", {"trade_date": "20261231"})
            with self.assertRaisesRegex(ValueError, "expected trade_date 20261230, got 20261231"):
                health.check_watchlist(root)
