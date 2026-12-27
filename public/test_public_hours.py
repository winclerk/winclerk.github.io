"""Tests for public_hours.py:  python public/test_public_hours.py"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import public_hours as P  # noqa: E402

TODAY = dt.date(2026, 12, 22)
fails = 0


def check(cond, msg):
    global fails
    print(("ok: " if cond else "FAIL: ") + msg)
    fails += 0 if cond else 1


# no notes yet: the sign's defaults and the holidays
b = P.build(None, None, TODAY)
check(b["usual"] == P.DEFAULT_USUAL, "defaults until the hub saves")
check(b["holidays"].get("2026-12-25") == "Christmas Day" and b["holidays"].get("2027-07-05") == "Independence Day", "holidays, observed")
check("2026-11-26" not in b["holidays"], "old holidays dropped")
check(P.federal_holidays(2021)[dt.date(2021, 12, 31)] == "New Year's Day", "New Year's on Saturday, Dec 31 the year before")
# the hub's notes
hours = {"kind": "office-hours", "usual": {"office": {"days": ["monday", "Funday"], "from": "10:00", "to": "13:00"},
                                         "phone": {"days": ["Monday", "Wednesday"], "from": "9:00", "to": "15:00"}},
         "days": {"2026-12-24": {"office": None, "phone": {"from": "09:00", "to": "12:00"}, "note": "  short   day "},
                  "2026-11-01": {"office": None, "phone": None, "note": "old"},
                  "bad": {}, "2026-12-29": {"office": {"from": "13:00", "to": "10:00"}, "phone": None, "note": ""}}}
closure = {"active": True, "type": "other", "reason": "staff training", "dates": ["2026-12-30", "nope"]}
b = P.build(hours, closure, TODAY)
check(b["usual"]["office"]["days"] == ["Monday"] and b["usual"]["phone"]["from"] == "09:00", "usual cleaned")
check(b["changes"]["2026-12-24"] == {"office": None, "phone": {"from": "09:00", "to": "12:00"}, "note": "short day"}, "change kept and tidied")
check("2026-11-01" not in b["changes"] and "bad" not in b["changes"], "old and bad days dropped")
check(b["changes"]["2026-12-29"]["office"] is None, "backwards times read as closed")
check(b["closed"] == {"2026-12-30": "staff training"}, "Close office days")
check(P.build(hours, {"active": True, "type": "weather", "dates": ["2026-12-30"]}, TODAY)["closed"] == {"2026-12-30": "weather"}, "weather closure")
check(P.build(hours, {"active": False, "dates": ["2026-12-30"]}, TODAY)["closed"] == {}, "reopened closure ignored")
check(P.build({"kind": "something-else", "days": {"2026-12-24": {}}}, None, TODAY)["changes"] == {}, "other notes ignored")
# the sign's own banners (Luke, Dec 23: the website shows only the banner that's on the sign)
bn = P.build(hours, closure, dt.date(2026, 12, 23))["banners"]
check(bn["2026-12-23"]["lines"][:2] == ["Town Hall office closed", "Friday, December 25: Christmas Day"], "Dec 23: Christmas heads-up comes before the Dec 24 hours change, as on the sign")
check(bn["2026-12-24"]["kind"] == "hours" and bn["2026-12-24"]["lines"][1] == "Thursday, December 24", "Dec 24: hours change, date on its own line")
check(bn["2026-12-30"]["kind"] == "closure" and bn["2026-12-30"]["lines"][1:3] == ["Wednesday, December 30", "Staff training"] and bn["2026-12-30"]["big"] == 2, "Close office day, reason on its own line")
check("2026-12-26" not in bn and all(isinstance(v.get("big"), int) for v in bn.values()), "no banner on a normal day; line sizes given")
check(max(bn) <= "2027-01-06", "only the next 14 days")
# sign 1.17: two or more notices take turns (Luke, Dec 23)
check([m["lines"][0] for m in bn["2026-12-23"].get("more", [])] == ["Town Hall hours change"], "Dec 23: the Christmas Eve hours take turns with the Christmas heads-up")
check([m["lines"][0] for m in bn["2026-12-24"].get("more", [])] == ["Town Hall office closed"], "Dec 24: the Christmas heads-up takes turns with the day's hours change")
check(bn["2026-12-24"]["lines"][-2:] == ["(715) 686-2123", "short day"] and bn["2026-12-24"]["lines"][2].startswith("Phone "), "sign 1.18: phone number right under the hours, the note last (Luke, Dec 24)")
check("more" not in bn["2026-12-25"] and all(isinstance(m.get("big"), int) for v in bn.values() for m in v.get("more", [])), "one notice has no turns; second notices have line sizes")
old = dict(b, generated="x")
check(not P.needs_commit(dict(b, generated="y"), old), "no commit when only the time differs")
check(P.needs_commit(dict(b, phone="x", generated="y"), old) and P.needs_commit(b, None), "commit on a change or no old file")
# website notices: the Bulk Dumpster switch (Luke, Dec 25 2026)
check(P.build_notices(None) == {"bulk_dumpster_closed": False}, "no note yet: Bulk Dumpster notice off")
check(P.build_notices({"kind": "website-notices", "bulk_dumpster_closed": True}) == {"bulk_dumpster_closed": True}, "ticked in the hub: on")
check(P.build_notices({"kind": "website-notices", "bulk_dumpster_closed": False})["bulk_dumpster_closed"] is False, "unticked: off")
check(P.build_notices({"kind": "website-notices", "bulk_dumpster_closed": "yes"})["bulk_dumpster_closed"] is False, "anything but true reads as off")
check(P.build_notices({"kind": "office-closure", "bulk_dumpster_closed": True})["bulk_dumpster_closed"] is False, "another kind of note is ignored")

# homepage buttons (Luke, Dec 26 2026): the Hub's homepage row, in order, up to 4
check(P.build_buttons(None)["buttons"] == P.DEFAULT_BUTTONS and len(P.DEFAULT_BUTTONS) == 3, "no note yet: the three Dec 26 buttons")
check(P.build_buttons({"kind": "office-hours", "buttons": []})["buttons"] == P.DEFAULT_BUTTONS, "another kind of note: the Dec 26 buttons")
row = [
    {"show": True, "title": "  Text the   Town ", "line": "Text 91896", "link": "/textmygov/", "icon": "chat", "when": "always"},
    {"show": False, "title": "Permits", "line": "", "link": "/permits/", "icon": "road", "when": "always"},
    {"show": True, "title": "Tax Season Hub", "line": "2026 taxes", "link": "https://winchesterwi.com/tax", "icon": "house",
     "when": "dates", "from": "2026-12-01", "until": "2027-07-31", "yearly": True},
    {"show": True, "title": "Bad link", "line": "", "link": "javascript:alert(1)", "icon": "info", "when": "always"},
    {"show": True, "title": "No dates", "line": "", "link": "https://example.org/x", "icon": "rocket", "when": "dates", "from": "nope", "until": ""},
    {"show": True, "title": "", "line": "no title", "link": "/x/", "icon": "info", "when": "always"},
    {"show": True, "title": "Four", "line": "", "link": "/four/", "icon": "cal", "when": "always"},
    {"show": True, "title": "Five", "line": "", "link": "/five/", "icon": "cal", "when": "always"},
]
bb = P.build_buttons({"kind": "homepage-buttons", "buttons": row})["buttons"]
check([b["title"] for b in bb] == ["Text the Town", "Tax Season Hub", "No dates", "Four"], "row order kept; shelf, bad link and no title left out; at most 4")
check(bb[1]["when"] == "dates" and bb[1]["from"] == "2026-12-01" and bb[1]["until"] == "2027-07-31" and bb[1]["yearly"] is True, "dates and every year kept")
check(bb[2]["when"] == "always" and "from" not in bb[2] and bb[2]["icon"] == "info", "bad dates read as always; unknown icon is the info icon")
check(P._link("//evil.example/x") is None and P._link("http://x.org") is None and P._link("https://a.org/b c") is None and P._link('/a"b') is None, "only /pages and https:// links")
check(P.build_buttons({"kind": "homepage-buttons", "buttons": [{"show": True, "title": "x" * 90, "line": "y" * 90, "link": "/a/"}]})["buttons"][0]["title"] == "x" * 40, "long words cut to the Hub's limits")
check(P.build_buttons({"kind": "homepage-buttons", "buttons": []})["buttons"] == [], "an empty row stays empty")
print("all passed" if not fails else "%d FAILED" % fails)
sys.exit(1 if fails else 0)
