"""Shared, dependency-free representation of retained terminal watchlist rows."""
from datetime import datetime

TERMINAL = {"termination_decided", "delisting", "delisted"}
QUOTE_FIELDS = ("close", "today_return_pct", "distance_ma250_pct", "ytd_return_pct",
                "distance_52w_high_pct", "distance_52w_low_pct", "position_52w_pct",
                "since_nov26_return_pct", "since_nov26_low")


def valid_date(value):
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        return None
    try:
        datetime.strptime(value, "%Y%m%d")
        return value
    except ValueError:
        return None


def terminal_row(code, name, decision, security):
    return {"code": code, "name": name, **{key: None for key in QUOTE_FIELDS},
            "since_nov26_date": None, "listing_status": decision["status"],
            "listing_status_date": valid_date(decision.get("published_at")),
            "delist_date": valid_date(security.get("delist_date")),
            "listing_status_reason": decision["title"]}


def is_terminal(row):
    return row.get("listing_status") in TERMINAL
