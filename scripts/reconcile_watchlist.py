"""Retain terminal stocks without quotes when safely reusing an older artifact."""
import json
from pathlib import Path

from data_pipeline.config import load_watchlist, STOCK_LIST_FILE
from data_pipeline.listing_risk import listing_risk
from data_pipeline.summary import summarize_rows
from data_pipeline.tushare_client import normalize_ts_code
from watchlist_status import terminal_row


def reconcile(directory: Path, as_of: str):
    snapshot = json.loads((directory / "listing-status.json").read_text(encoding="utf-8"))
    if snapshot.get("as_of") != as_of or not snapshot.get("stocks"):
        raise ValueError("Fresh listing status required to reconcile the watchlist")
    path = directory / "dashboard.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    terminal_rows = {}
    configured = load_watchlist(STOCK_LIST_FILE)
    for item in configured:
        security = snapshot["stocks"].get(normalize_ts_code(item.code))
        if not security or security.get("list_status") not in {"L", "P", "D"}:
            raise ValueError(f"Listing status unavailable for {item.code}")
        decision = listing_risk(security, as_of)
        if decision:
            terminal_rows[item.code] = terminal_row(item.code, item.name, decision, security)
    terminal_codes = set(terminal_rows)
    active_codes = {item.code for item in configured} - terminal_codes
    for mode, group in data["adjustments"].items():
        group["rows"] = [row for row in group["rows"] if row["code"] not in terminal_codes]
        if {row["code"] for row in group["rows"]} != active_codes or len(group["rows"]) != len(active_codes):
            raise ValueError("Artifact is missing active watchlist stocks; regenerate data")
        # Old artifacts predate per-stock quote dates. Derive them from the actual
        # regenerated chart, never from the market-wide publication date.
        for row in group["rows"]:
            chart = json.loads((directory / "watchlist-history" / mode / f"{row['code']}.json").read_text(encoding="utf-8"))
            last = chart.get("actual_end", "").replace("-", "")
            if (len(last) != 8 or not last.isdigit() or last > data["trade_date"]
                    or chart.get("trade_date") != data["trade_date"]
                    or row.get("last_trade_date", last) != last
                    or abs(chart["metrics"]["close"] - row["close"]) > .011):
                raise ValueError("Artifact quote date or price differs from its chart; regenerate data")
            row["last_trade_date"] = last
            if last < data["trade_date"]:
                row["today_return_pct"] = None
        group["rows"].extend(dict(row) for row in terminal_rows.values())
        group["summary"] = summarize_rows(group["rows"], len(configured))
    errors = [error for error in data.get("errors", []) if error.get("code") not in terminal_codes]
    if errors:
        raise ValueError("Artifact still contains active-stock errors; regenerate data")
    data.pop("errors", None)
    data.pop("excluded_stocks", None)
    data["configured_watchlist_total"] = len(configured)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    print(f"Reconciled {len(active_codes)} active and {len(terminal_rows)} retained terminal stocks; original quote timestamps preserved")


if __name__ == "__main__":
    from datetime import datetime
    from zoneinfo import ZoneInfo
    reconcile(Path(__file__).resolve().parents[1] / "public/data", datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d"))
