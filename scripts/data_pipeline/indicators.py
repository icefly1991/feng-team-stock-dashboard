from __future__ import annotations

import math
from typing import Any

import pandas as pd


def build_metrics(frame: pd.DataFrame, year_start: str, *, allow_short_history: bool = False) -> dict[str, Any]:
    ordered = normalize_history(frame, minimum_rows=1 if allow_short_history else 252)
    current_year = ordered[ordered["trade_date"] >= year_start]
    if current_year.empty and not allow_short_history:
        first_rows_of_year(ordered, year_start)
    latest = ordered.iloc[-1]
    previous = ordered.iloc[-2] if len(ordered) > 1 else None

    close = float(latest["close"])
    today_return_pct = compute_today_return_pct(latest, close, previous)
    # See docs/metric-definitions.md: MA250 uses the latest 250 trading rows for the
    # current adjustment series, and qfq/none are calculated independently upstream.
    ma250 = ordered["close"].tail(250).mean() if len(ordered) >= 250 else None
    year_start_close = float(current_year.iloc[0]["close"]) if not current_year.empty else None
    # See docs/metric-definitions.md: the 52-week range uses intraday high/low over
    # the latest 252 trading rows for the same adjustment series.
    range_52w = ordered.tail(252)
    high_52w = float(range_52w["high"].max())
    low_52w = float(range_52w["low"].min())

    return {
        "close": round(close, 2),
        "today_return_pct": round(today_return_pct, 2),
        "distance_ma250_pct": round(percent_change(close, ma250), 2) if ma250 is not None else None,
        "ytd_return_pct": round(percent_change(close, year_start_close), 2) if year_start_close is not None else None,
        "distance_52w_high_pct": round(percent_change(close, high_52w), 2) if len(ordered) >= 252 else None,
        "distance_52w_low_pct": round(percent_change(close, low_52w), 2) if len(ordered) >= 252 else None,
        "position_52w_pct": (round(range_position(close, low_52w, high_52w), 2)
                             if len(ordered) >= 252 and high_52w != low_52w else None),
        **build_since_november_metrics(ordered, year_start),
    }


def build_since_november_metrics(ordered: pd.DataFrame, year_start: str) -> dict[str, Any]:
    """Compare the latest close with the exact November 26 session's low."""
    result = {"since_nov26_return_pct": None, "since_nov26_low": None, "since_nov26_date": None}
    year = year_start[:4]
    sessions = ordered[ordered["trade_date"] == f"{year}1126"]
    if sessions.empty:
        return result
    baseline = sessions.iloc[0]
    result["since_nov26_date"] = str(baseline["trade_date"])
    base_low = float(baseline["low"])
    close = float(ordered.iloc[-1]["close"])
    if math.isfinite(base_low) and base_low > 0:
        result["since_nov26_low"] = round(base_low, 2)
    if math.isfinite(base_low) and base_low > 0 and math.isfinite(close) and close > 0:
        result["since_nov26_return_pct"] = round(percent_change(close, base_low), 2)
    return result


def normalize_history(frame: pd.DataFrame, *, minimum_rows: int = 252) -> pd.DataFrame:
    if frame.empty:
        raise ValueError("No history returned from Tushare.")

    ordered = frame.copy()
    ordered["trade_date"] = ordered["trade_date"].astype(str)
    ordered["close"] = ordered["close"].astype(float)
    ordered["high"] = ordered["high"].astype(float)
    ordered["low"] = ordered["low"].astype(float)
    ordered = ordered.sort_values("trade_date").reset_index(drop=True)
    if ordered["trade_date"].duplicated().any() or any(
        not ordered[field].map(lambda value: math.isfinite(value) and value > 0).all()
        for field in ("close", "high", "low")
    ):
        raise ValueError("Invalid or duplicate historical bars")

    if len(ordered) < minimum_rows:
        raise ValueError("Not enough history to calculate MA250 and 52-week range metrics.")

    return ordered


def compute_today_return_pct(latest: pd.Series, close: float, previous: pd.Series | None) -> float:
    pct_chg = latest.get("pct_chg")
    if pd.notna(pct_chg):
        return float(pct_chg)
    if previous is None:
        raise ValueError("Missing previous close and pct_chg for latest row.")
    # See docs/metric-definitions.md: fall back to previous trading day's close when
    # pct_chg is unavailable for the current adjustment series.
    previous_close = float(previous["close"])
    return percent_change(close, previous_close)


def percent_change(current: float, base: float) -> float:
    if base == 0:
        raise ValueError("Cannot compute percent change with zero base.")
    return (current / base - 1) * 100


def range_position(current: float, low: float, high: float) -> float:
    if high == low:
        raise ValueError("Cannot compute 52-week position with a zero-width range.")
    return (current - low) / (high - low) * 100


def first_rows_of_year(frame: pd.DataFrame, year_start: str) -> pd.DataFrame:
    filtered = frame[frame["trade_date"] >= year_start]
    if filtered.empty:
        raise ValueError("No trading rows found in the current year.")
    return filtered


def merge_name_and_metrics(code: str, name: str, metrics: dict[str, Any]) -> dict[str, Any]:
    return {"code": code, "name": name, **metrics}
