"""Plan one serialized recovery per session from main's Actions history."""
import os
import time
from datetime import datetime

try:
    from scripts import update_health as health
except ModuleNotFoundError:
    import update_health as health

SITE = "https://icefly1991.github.io/feng-team-stock-dashboard"
PRIMARY = "13 8 * * 1-5"


def github(path):
    return health.request_json(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
                               headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]})


def check_head():
    if github("branches/main")["commit"]["sha"] != os.environ["GITHUB_SHA"]:
        raise RuntimeError("Superseded main revision; refusing deployment")
    if os.getenv("BUILD_TARGET"):
        now = datetime.now(health.TZ)
        if health.expected_trade_date(health.trading_calendar(now), now) != os.environ["BUILD_TARGET"]:
            raise RuntimeError("Build superseded by a new trading session")


def history(target):
    runs = github("actions/workflows/deploy.yml/runs?branch=main&per_page=100")["workflow_runs"]
    for run in runs:
        if run["conclusion"] not in ("failure", "cancelled") or str(run["id"]) == os.environ["GITHUB_RUN_ID"]:
            continue
        if run["created_at"][:10].replace("-", "") < target:
            break
        jobs = github(f"actions/runs/{run['id']}/jobs")["jobs"]
        build = next((j for j in jobs if j["name"] in ("collect " + target, "recover " + target)), None)
        if not build:
            continue
        steps = {s["name"] for s in build.get("steps") or [] if s["conclusion"] == "success"}
        yield {
            "retry": build["name"].startswith("recover "),
            "transient": "Transient failure eligible for recovery" in steps,
            "deploy_only": build["conclusion"] == "success" and "Retain generated data for diagnosis and safe retries" in steps,
            "same_code": run["head_sha"] == os.environ["GITHUB_SHA"],
            "id": str(run["id"]),
        }


def retry_pages(target, release):
    """A timed-out Pages request can have succeeded. Never republish it blindly."""
    time.sleep(30)
    manifest = health.request_json(f"{SITE}/data/update-health.json?retry={time.time_ns()}")
    current = health.valid_date(manifest.get("trade_date"))
    if not current or not manifest.get("run_id") or current > target:
        raise RuntimeError("Cannot safely retry deployment")
    if manifest["run_id"] == release:
        health.check_online(SITE, target, release)
        return False
    check_head()
    return True


def decide(current, target, primary, previous):
    if current == target:
        return "skip", ""
    if current > target:
        raise RuntimeError("Published date ahead of target; refusing rollback")
    previous = list(previous)
    if any(p["retry"] for p in previous):
        raise RuntimeError("Automatic recovery already attempted; inspect failed run")
    last = next((p for p in previous if p["same_code"]), None)
    if last:
        if last["deploy_only"]:
            return "recover", last["id"]
        if not last["transient"]:
            raise RuntimeError("Unclassified or permanent failure; inspect failed run")
        return "recover", ""
    return ("collect" if primary else "recover"), ""


def plan():
    check_head()
    now = datetime.now(health.TZ)
    target = health.expected_trade_date(health.trading_calendar(now), now)
    mode, reuse = "collect", os.getenv("REUSE_RUN", "")
    if os.getenv("GITHUB_EVENT_NAME") == "schedule":
        manifest = health.request_json(f"{SITE}/data/update-health.json?plan={time.time_ns()}")
        current = manifest["trade_date"]
        if not health.valid_date(current) or not manifest.get("run_id"):
            raise ValueError("Cannot identify live release")
        mode, reuse = decide(current, target, os.environ["CRON"] == PRIMARY, history(target))
        if mode == "skip":
            health.check_online(SITE, target, manifest["run_id"])
    if reuse and not reuse.isdigit():
        raise ValueError("Invalid artifact run ID")
    print(f"Target {target}, mode {mode}, reuse {reuse or 'none'}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"target={target}\nmode={mode}\nreuse={reuse}\n")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["check-head"]:
        check_head()
    elif sys.argv[1:] == ["probe-pages"]:
        retry = retry_pages(os.environ["BUILD_TARGET"], os.environ["EXPECTED_RELEASE"])
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"retry={str(retry).lower()}\n")
    else:
        plan()
