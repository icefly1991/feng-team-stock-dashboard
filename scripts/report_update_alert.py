"""Disabled notification entry point; pure helpers retained for historical tests."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta


def incident_action(existing, healthy, now):
    if healthy:
        return "resolve" if existing and existing["state"] == "open" else "none"
    if not existing or existing["state"] != "open":
        return "create"
    last = datetime.fromisoformat(existing["updated_at"].replace("Z", "+00:00"))
    return "remind" if now - last >= timedelta(hours=23) else "none"


def incident_fingerprint(detail):
    # A new run/job URL is not a new failure cause.
    stable = re.sub(r'https://github\.com/[^\s)]+', '[run-log]', detail)
    return f"<!-- feng-update-detail:{hashlib.sha256(stable.encode()).hexdigest()} -->"


def main():
    # OPS-009: old callers must also remain silent, even with valid credentials.
    print("Project notifications are disabled (OPS-009). See Actions logs for diagnostics.")


if __name__ == "__main__":
    main()
