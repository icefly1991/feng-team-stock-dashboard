"""One completed trading session for every price asset in an update run."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
TARGET_ENV = "DASHBOARD_TRADE_DATE"


def session_cutoff(now, *, morning=False):
    now = now.replace(tzinfo=TZ) if now.tzinfo is None else now.astimezone(TZ)
    return now.date() if not morning and now.hour >= 16 else now.date() - timedelta(days=1)


def expected_trade_date(calendar, now, *, morning=False):
    cutoff = session_cutoff(now, morning=morning).strftime("%Y%m%d")
    days = calendar["days"]
    if cutoff not in days:
        raise ValueError("Calendar does not cover check date")
    eligible = [day for day, opened in days.items() if str(opened) == "1" and day <= cutoff]
    if not eligible:
        raise ValueError("No completed trading session in calendar")
    return max(eligible)


def pinned_trade_date(now=None):
    value = os.environ.get(TARGET_ENV)
    if value is None:
        return None
    if len(value) != 8 or not value.isascii() or not value.isdigit():
        raise ValueError("Invalid DASHBOARD_TRADE_DATE; expected YYYYMMDD")
    day = datetime.strptime(value, "%Y%m%d").date()
    if day > session_cutoff(now or datetime.now(TZ)):
        raise ValueError("DASHBOARD_TRADE_DATE is not a completed session")
    return value


def resolve_trade_date(pro, now):
    """Use preflight's fixed target; standalone runs use the same cutoff rule."""
    pinned = pinned_trade_date(now)
    if pinned:
        return pinned
    cutoff = session_cutoff(now)
    frame = pro.trade_cal(exchange="SSE", start_date=(cutoff - timedelta(days=45)).strftime("%Y%m%d"),
                          end_date=cutoff.strftime("%Y%m%d"), fields="cal_date,is_open")
    if frame is None or frame.empty:
        raise ValueError("No trading calendar returned")
    days = {str(row.cal_date): str(row.is_open) for row in frame.itertuples()}
    start = cutoff - timedelta(days=45)
    while start <= cutoff:
        if days.get(start.strftime("%Y%m%d")) not in {"0", "1"}:
            raise ValueError("Trading calendar is incomplete")
        start += timedelta(days=1)
    return expected_trade_date({"days": days}, now)
