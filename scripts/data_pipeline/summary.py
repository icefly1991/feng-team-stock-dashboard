from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo


BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def summarize_rows(rows: list[dict[str, Any]], watchlist_total: int) -> dict[str, int]:
    return {
        "watchlist_total": watchlist_total,
        "today_up": sum(1 for row in rows if row["today_return_pct"] is not None and row["today_return_pct"] > 0),
        "today_down": sum(1 for row in rows if row["today_return_pct"] is not None and row["today_return_pct"] < 0),
    }


def build_dashboard_payload(
    rows_by_adjustment: dict[str, list[dict[str, Any]]],
    errors: list[dict[str, str]],
    watchlist_total: int,
    updated_at: str | None = None,
    trade_date: str | None = None,
    excluded_stocks: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload = {
        # Keep the fallback aligned with the main pipeline timestamp format and timezone.
        "updated_at": updated_at or datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M"),
        "adjustments": {
            key: {"summary": summarize_rows(rows, watchlist_total), "rows": rows}
            for key, rows in rows_by_adjustment.items()
        },
    }
    if trade_date:
        payload["trade_date"] = trade_date
    if errors:
        payload["errors"] = errors
    if excluded_stocks:
        payload["excluded_stocks"] = excluded_stocks
        payload["configured_watchlist_total"] = watchlist_total + len(excluded_stocks)
    return payload
