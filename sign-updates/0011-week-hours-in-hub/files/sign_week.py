#!/usr/bin/env python3
"""
Town of Winchester window sign 1.23 - this week's hours, exactly as the sign shows them, for its check-in.

sign_checkin.py calls week() each time it checks in with the Clerk Hub and puts the answer in
its report (ClerkHubStatus/winchester-status-sign-<name>.json) as "hours_week". The Clerk Hub
shows it when you hover over the Window sign light (Luke, Dec 27 2026), so the Hub's preview
and the sign's "This Week's Hours" page come from the same file: www/status.json, which
sign_status.py writes every 5 minutes and the sign page reads.

It only reads that file and changes nothing. If the file is missing or odd, it sends nothing
and the check-in goes on as before.

    python3 sign_week.py      print what the check-in would send
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = os.path.join(HERE, "www", "status.json")
DAY_KEYS = ("date", "day", "label", "office", "phone", "why")
FLAG_KEYS = ("holiday", "changed", "office_changed", "phone_changed")


def _text(v, limit=60):
    return " ".join(str(v).split())[:limit] if isinstance(v, str) else ""


def week():
    try:
        with open(STATUS, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    w = st.get("hours_week") if isinstance(st, dict) else None
    if not isinstance(w, dict) or not isinstance(w.get("days"), list) or len(w["days"]) != 7:
        return None
    days = []
    for d in w["days"]:
        if not isinstance(d, dict) or not isinstance(d.get("date"), str) or not isinstance(d.get("day"), str):
            return None
        row = {k: _text(d.get(k)) for k in DAY_KEYS}
        row.update({k: bool(d.get(k)) for k in FLAG_KEYS})
        days.append(row)
    out = {"generated": _text(st.get("generated"), 40), "title": _text(w.get("title")),
           "range": _text(w.get("range"), 80), "days": days}
    if isinstance(w.get("usual"), list):
        out["usual"] = [_text(u, 120) for u in w["usual"][:4]]
    if w.get("phone"):
        out["phone"] = _text(w.get("phone"), 30)
    return out


if __name__ == "__main__":
    print(json.dumps(week(), indent=1, ensure_ascii=False))
