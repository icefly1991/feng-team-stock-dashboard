"""Apply confirmed lifecycle exclusions when safely reusing an older data artifact."""
import json
from pathlib import Path

from data_pipeline.config import load_watchlist, STOCK_LIST_FILE
from data_pipeline.listing_risk import listing_risk
from data_pipeline.summary import summarize_rows
from data_pipeline.tushare_client import normalize_ts_code


def reconcile(directory: Path, as_of: str):
    snapshot = json.loads((directory / "listing-status.json").read_text(encoding="utf-8"))
    if snapshot.get("as_of") != as_of or not snapshot.get("stocks"):
        raise ValueError("Fresh listing status required to reconcile the watchlist")
    path = directory / "dashboard.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    excluded = []
    configured = load_watchlist(STOCK_LIST_FILE)
    for item in configured:
        security = snapshot["stocks"].get(normalize_ts_code(item.code))
        if not security:
            raise ValueError(f"Listing status unavailable for {item.code}")
        decision = listing_risk(security, as_of)
        if decision:
            excluded.append({"code": item.code, "name": item.name, "status": decision["status"],
                             "reason": decision["title"], "effective_date": decision["published_at"]})
    excluded_codes = {item["code"] for item in excluded}
    active_codes = {item.code for item in configured} - excluded_codes
    for group in data["adjustments"].values():
        group["rows"] = [row for row in group["rows"] if row["code"] not in excluded_codes]
        if {row["code"] for row in group["rows"]} != active_codes or len(group["rows"]) != len(active_codes):
            raise ValueError("Artifact is missing active watchlist stocks; regenerate data")
        group["summary"] = summarize_rows(group["rows"], len(active_codes))
    errors = [error for error in data.get("errors", []) if error.get("code") not in excluded_codes]
    if errors:
        raise ValueError("Artifact still contains active-stock errors; regenerate data")
    data.pop("errors", None)
    data["excluded_stocks"] = excluded
    data["configured_watchlist_total"] = len(configured)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    print(f"Reconciled {len(active_codes)} active and {len(excluded)} excluded stocks; original quote timestamps preserved")


if __name__ == "__main__":
    from datetime import datetime
    from zoneinfo import ZoneInfo
    reconcile(Path(__file__).resolve().parents[1] / "public/data", datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d"))
