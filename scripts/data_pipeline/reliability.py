"""Bounded retries and coverage checks for the market data pipeline."""
import os
import time
from pathlib import Path

import requests


class NotReady(RuntimeError):
    pass


def classify(exc):
    if isinstance(exc, NotReady):
        return "not_ready"
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in (401, 403) or any(word in str(exc) for word in ("没有访问", "权限", "token不对", "token错误")):
        return "permission"
    if status == 429 or "每分钟" in str(exc):
        return "rate_limit"
    if (status and 500 <= status < 600 or isinstance(exc, (requests.Timeout, requests.ConnectionError,
                                                            ConnectionError, TimeoutError))):
        return "transport"
    # Tushare pro_bar discards the original exception after internal retries.
    if type(exc) is OSError and str(exc) == "ERROR.":
        return "sdk_exhausted"
    return "invalid" if isinstance(exc, ValueError) else "unknown"


def retry(call, label, *, delays=(3,), flag=True):
    for index in range(len(delays) + 1):
        try:
            return call()
        except Exception as exc:
            kind = classify(exc)
            print(f"{label} / {kind} / attempt {index + 1}", flush=True)
            if kind in {"invalid", "permission", "unknown"}:
                raise
            if index == len(delays):
                if flag and kind != "sdk_exhausted" and os.getenv("RECOVERY_MARKER"):
                    Path(os.environ["RECOVERY_MARKER"]).touch()
                raise
            time.sleep(max(delays[index], 60 if kind == "rate_limit" else 0))


def codes(frame, day):
    if frame is None or frame.empty:
        raise NotReady("Market snapshot empty")
    if not frame.trade_date.astype(str).eq(day).all() or frame.ts_code.isna().any() or frame.ts_code.duplicated().any():
        raise ValueError("Wrong date or invalid market identifiers")
    return set(frame.ts_code)


def check_snapshot(frame, day):
    path = os.getenv("MARKET_CODES")
    if path and codes(frame, day) != set(Path(path).read_text().splitlines()):
        raise NotReady("daily_basic coverage changed after readiness check")


def readiness(pro, target, previous):
    fields = "ts_code,trade_date"
    prior = retry(lambda: codes(pro.daily(trade_date=previous, fields=fields), previous), "previous session")
    def probe():
        daily = codes(pro.daily(trade_date=target, fields=fields), target)
        basic = codes(pro.daily_basic(trade_date=target, fields=fields), target)
        print(f"Session {target}: daily {len(daily)}, basic {len(basic)}, previous {len(prior)}")
        if (len(daily) < max(4000, len(prior) * .95)
                or len(daily & basic) < max(len(daily), len(basic)) * .99):
            raise NotReady("Insufficient market coverage")
        if os.getenv("MARKET_CODES"):
            Path(os.environ["MARKET_CODES"] + ".daily").write_text("\n".join(sorted(daily)), encoding="utf-8")
        return basic
    return retry(probe, "market readiness", delays=(30, 90))


def active_quotes():
    path = os.getenv("MARKET_CODES")
    return set(Path(path + ".daily").read_text().splitlines()) if path else set()


def main():
    import json
    import tushare as ts
    context = json.loads(Path("public/data/update-context.json").read_text(encoding="utf-8"))
    target = context["expected_trade_date"]
    previous = max(d for d, opened in context["calendar"]["days"].items() if d < target and opened == "1")
    try:
        result = readiness(ts.pro_api(os.environ["TUSHARE_TOKEN"]), target, previous)
    except Exception as exc:
        raise RuntimeError(f"Market readiness failed for {target}: {classify(exc)}") from None
    Path(os.environ["MARKET_CODES"]).write_text("\n".join(sorted(result)), encoding="utf-8")


if __name__ == "__main__":
    main()
