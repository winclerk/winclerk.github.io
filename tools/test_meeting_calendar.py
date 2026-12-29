"""Tests for sync.py's meeting calendar source (MEETING_CALENDAR). No network.
Run: python3 tools/test_meeting_calendar.py"""
import importlib.util
import io
import os
import sys
from contextlib import redirect_stdout
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET", "GH_PAT"):
    os.environ.setdefault(k, "test")
sys.path.insert(0, HERE)


def load(mailbox=""):
    os.environ["MEETING_CALENDAR"] = mailbox
    spec = importlib.util.spec_from_file_location("sync_under_test", os.path.join(HERE, "sync.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self._b = code, body or {}

    def json(self):
        return self._b


def ev(subject, start, **kw):
    e = {"subject": subject, "start": {"dateTime": start, "timeZone": "America/Chicago"},
         "isAllDay": False, "isCancelled": False, "sensitivity": "normal",
         "location": {"displayName": "Winchester Town Hall"}}
    e.update(kw)
    return e


NOW = datetime(2027, 1, 2, 9, 0, tzinfo=ZoneInfo("America/Chicago"))
fails = 0


def check(name, cond):
    global fails
    print(("ok   " if cond else "FAIL ") + name)
    fails += 0 if cond else 1


s = load("clerk@winchester.wi.gov")
calls = []


def fake_get(url, headers=None, timeout=None):
    calls.append((url, headers))
    if "page2" in url:
        return Resp(200, {"value": [ev("Planning Commission Meeting", "2027-01-20T18:30:00.0000000")]})
    return Resp(200, {"value": [
        ev("Regular Town Board Meeting", "2027-01-11T18:00:00.0000000"),
        ev("Dentist", "2027-01-12T09:00:00.0000000"),
        ev("Special Town Board Meeting", "2027-01-13T10:00:00.0000000", sensitivity="private"),
        ev("Special Town Board Meeting", "2027-01-14T10:00:00.0000000", isCancelled=True),
        ev("[TEST] Regular Town Board Meeting", "2027-01-15T10:00:00.0000000"),
        ev("Board of Review", "2027-05-20T00:00:00.0000000", isAllDay=True),
        ev("Special Town Board Meeting", "2027-01-21T17:00:00.0000000",
           location={"displayName": "Microsoft Teams Meeting"}),
    ], "@odata.nextLink": "https://graph.microsoft.com/v1.0/page2"})


out = io.StringIO()
with redirect_stdout(out):
    got = s._fetch_mailbox_events("tok", "clerk@winchester.wi.gov", now=NOW, get=fake_get)
check("asks the mailbox's calendarView", "/users/clerk%40winchester.wi.gov/calendarView" in calls[0][0])
check("asks for Central times", 'outlook.timezone="America/Chicago"' in calls[0][1]["Prefer"])
check("follows the next page", len(calls) == 2)
check("keeps only meeting events", [e["summary"] for e in got] == [
    "Regular Town Board Meeting", "Board of Review", "Special Town Board Meeting",
    "Planning Commission Meeting"])
check("time in the website feed's form", got[0]["dtstart_raw"] == "20270111T180000")
check("all-day as a date", got[1]["dtstart_raw"] == "20270520")
check("Teams-only has no place", got[2]["location"] == "")
check("no titles in the log", "Dentist" not in out.getvalue() and "Town Board" not in out.getvalue())
r = s._event_to_result(s._parse_event_dt(got[0]["dtstart_raw"]), got[0])
check("6:00 PM at Town Hall", (r["date"], r["time"], r["location"]) == ("2027-01-11", "6:00 PM", "Winchester Town Hall"))

for code in (401, 403, 404, 500):
    with redirect_stdout(io.StringIO()):
        res = s._fetch_mailbox_events("tok", "clerk@winchester.wi.gov", now=NOW,
                                      get=lambda *a, **k: Resp(code))
    check(f"error {code} gives None", res is None)

# Fallback: a refused mailbox uses the website feed.
s._fetch_mailbox_events = lambda token, mailbox: None
s._fetch_ical_events = lambda: [{"summary": "website", "dtstart_raw": "20270111T180000"}]
with redirect_stdout(io.StringIO()):
    fb = s.fetch_meeting_events("tok")
check("refused mailbox falls back to the website", fb[0]["summary"] == "website")

# Not set: the website feed, mailbox never asked.
w = load("")
w._fetch_mailbox_events = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked mailbox"))
w._fetch_ical_events = lambda: ["website"]
with redirect_stdout(io.StringIO()):
    ws = w.fetch_meeting_events("tok")
check("not set uses the website feed", ws == ["website"])

# Calendar meetings with no posted agenda (for the window sign).
c = load("clerk@winchester.wi.gov")
evs = [
    {"summary": "Regular Town Board Meeting", "dtstart_raw": "20270111T180000", "location": ""},
    {"summary": "Special Town Board Meeting", "dtstart_raw": "20270106T100000", "location": "Winchester Town Hall"},
    {"summary": "Planning Commission Meeting", "dtstart_raw": "20270120T183000", "location": ""},
    {"summary": "Lakes Committee Meeting", "dtstart_raw": "20270125T090000", "location": ""},
    {"summary": "Regular Town Board Meeting", "dtstart_raw": "20270308T180000", "location": ""},
    {"summary": "Regular Town Board Meeting", "dtstart_raw": "20261214T180000", "location": ""},
]
data = {
    "meetings": [
        {"date": "2027-01-11", "documents": [{"filename": "Agenda_RTBM_20270111.pdf"}]},
        {"date": "2027-01-06", "documents": [{"filename": "Agenda_STBM_20270106_DRAFT.docx", "draft": True}]},
    ],
    "sites": {"boardsCommissions": {"libraries": [
        {"name": "Planning Commission", "documents": [{"filename": "Agenda_PC_20270120.pdf", "date": "2027-01-20"}]},
    ]}},
}
got = c.calendar_only_meetings(evs, data, today="2027-01-02")
check("only meetings with no posted agenda, next 30 days",
      [(m["title"], m["date"]) for m in got] == [
          ("Special Town Board Meeting", "2027-01-06"), ("Lakes Committee Meeting", "2027-01-25")])
check("time and place filled in", (got[0]["time"], got[0]["location"]) == ("10:00 AM", "Winchester Town Hall"))
check("only title, date, time, place", set(got[0]) == {"title", "date", "time", "location"})

print("FAILED" if fails else "All passed")
sys.exit(1 if fails else 0)
