from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from typing import Any

import tushare as ts

from .config import RuntimeConfig, WatchlistItem
from .indicators import build_metrics, merge_name_and_metrics
from .listing_risk import listing_risk
from .reliability import retry, classify, active_quotes, NotReady
try:
    from scripts.trading_session import resolve_trade_date
except ModuleNotFoundError:
    from trading_session import resolve_trade_date
try:
    from scripts.watchlist_status import terminal_row
except ModuleNotFoundError:
    from watchlist_status import terminal_row


@dataclass(frozen=True)
class PipelineRunResult:
    rows_by_adjustment: dict[str, list[dict[str, Any]]]
    errors: list[dict[str, str]]
    latest_trade_date: str | None
    successful_stocks: int
    failed_stocks: int
    terminal_stocks: list[dict[str, str]]


class TusharePipelineClient:
    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config
        self.pro = ts.pro_api(config.tushare_token)
        self.active_quotes = active_quotes()

    def build_adjustment_rows(self, market_trade_date: str | None = None) -> PipelineRunResult:
        market_trade_date = market_trade_date or self.get_latest_market_trade_date()
        if not market_trade_date:
            raise RuntimeError("Cannot determine the latest market trading date")
        self._market_trade_date = market_trade_date
        snapshot = json.loads((self.config.root_dir / "public/data/listing-status.json").read_text(encoding="utf-8"))
        if snapshot.get("as_of") != self.config.end_date or not snapshot.get("stocks"):
            raise RuntimeError("Refresh listing status before generating the watchlist")
        rows_by_adjustment = {adjustment: [] for adjustment in self.config.adjustments}
        errors: list[dict[str, str]] = []
        latest_trade_date: str | None = market_trade_date
        successful_stocks = 0
        failed_stocks = 0
        terminal_stocks: list[dict[str, str]] = []

        for item in self.config.watchlist:
            security = snapshot["stocks"].get(normalize_ts_code(item.code))
            if not security or security.get("list_status") not in {"L", "P", "D"}:
                raise RuntimeError(f"Listing status unavailable for {item.code}")
            decision = listing_risk(security, self.config.end_date)
            if decision:
                terminal_stocks.append({"code": item.code, "name": item.name,
                                        "status": decision["status"], "reason": decision["title"],
                                        "effective_date": decision["published_at"]})
                for adjustment in self.config.adjustments:
                    rows_by_adjustment[adjustment].append(terminal_row(item.code, item.name, decision, security))
                print(f"Retained {item.code} without quotes: {decision['status']}")
                continue
            stock_failed = False
            for adjustment in self.config.adjustments:
                try:
                    def read_quote():
                        quote, day = self.fetch_row(item, adjustment)
                        if day < market_trade_date and normalize_ts_code(item.code) in self.active_quotes:
                            raise NotReady("Quote behind market daily data")
                        return quote, day

                    row, trade_date = retry(read_quote, f"{item.code}/{adjustment}")
                    row["last_trade_date"] = trade_date
                    if trade_date < market_trade_date:
                        row["today_return_pct"] = None
                    elif trade_date > market_trade_date:
                        raise ValueError("History is newer than the market trading date")
                    rows_by_adjustment[adjustment].append(row)
                    latest_trade_date = max_known_trade_date(latest_trade_date, trade_date)
                except Exception as exc:  # noqa: BLE001
                    stock_failed = True
                    message = f"{adjustment}: {classify(exc)}"
                    errors.append(
                        {
                            "code": item.code,
                            "name": item.name,
                            "error": message,
                        }
                    )

            if stock_failed:
                failed_stocks += 1
            else:
                successful_stocks += 1

        return PipelineRunResult(
            rows_by_adjustment=rows_by_adjustment,
            errors=errors,
            latest_trade_date=latest_trade_date,
            successful_stocks=successful_stocks,
            failed_stocks=failed_stocks,
            terminal_stocks=terminal_stocks,
        )

    def fetch_row(self, item: WatchlistItem, adjustment: str) -> tuple[dict[str, Any], str]:
        end_date = getattr(self, "_market_trade_date", self.config.end_date)
        frame = ts.pro_bar(
            api=self.pro,
            ts_code=normalize_ts_code(item.code),
            adj=None if adjustment == "none" else adjustment,
            start_date=self.config.start_date,
            end_date=end_date,
            fields="ts_code,trade_date,close,high,low,pct_chg",
        )
        # Long suspensions can leave fewer than 252 sessions in 500 calendar days.
        # Retry a longer window before declaring individual indicators unavailable.
        if frame is None or frame.empty or len(frame) < 252:
            expanded_start = (datetime.strptime(end_date, "%Y%m%d") - timedelta(days=5 * 366)).strftime("%Y%m%d")
            frame = ts.pro_bar(api=self.pro, ts_code=normalize_ts_code(item.code),
                               adj=None if adjustment == "none" else adjustment,
                               start_date=expanded_start, end_date=end_date,
                               fields="ts_code,trade_date,close,high,low,pct_chg")
            if frame is None or frame.empty:
                raise ValueError("Expanded historical query returned no bars")
        metrics = build_metrics(frame, f"{end_date[:4]}0101", allow_short_history=True)
        trade_date = str(frame["trade_date"].astype(str).max())
        row = merge_name_and_metrics(item.code, item.name, metrics)
        row["history_sessions"] = len(frame)
        return row, trade_date

    def get_latest_market_trade_date(self) -> str | None:
        return resolve_trade_date(self.pro, datetime.fromisoformat(self.config.updated_at))


def normalize_ts_code(code: str) -> str:
    if "." in code:
        return code.upper()
    prefix = code[:1]
    exchange = "SH" if prefix in {"5", "6", "9"} else "SZ"
    return f"{code}.{exchange}"


def max_known_trade_date(current: str | None, candidate: str | None) -> str | None:
    if not candidate:
        return current
    if not current:
        return candidate
    return max(current, candidate)
