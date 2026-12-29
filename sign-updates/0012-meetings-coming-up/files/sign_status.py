#!/usr/bin/env python3
"""
Town of Winchester window sign - office status and severe weather for the sign.

Runs every 5 minutes on its own systemd timer (winchester-sign-status.timer),
separate from the display and the postings updater, so a problem here can never
affect what's on the window. It writes one small file, www/status.json, that the
sign page reads. The sign page decides what to show from it:

  - Federal holidays (all of them, with the "observed" rule: Saturday -> Friday,
    Sunday -> Monday). Worked out here; no feed needed. Gold banner.
  - An office closure set in the Clerk Hub ("Close office"). The hub saves a note,
    sign-closure.json, in the ClerkHubStatus folder of the System Status SharePoint
    site; this reads it with the sign's own "Winchester Sign" app (the login in
    checkin.json). Red banner. Checked every 5 minutes from 7:00 to 9:00 AM every
    day, and once an hour the rest of the time (settings in config.json).
  - 1.15: the week's hours set in the Clerk Hub ("This week's hours" on the Communication
    tab). The hub saves sign-hours.json next to the closure note: the usual hours, and any
    day that differs from them (closed, different hours, or open on a holiday). It's read on
    the same schedule as the closure note. A day closed there shows like a Clerk Hub closure
    (dark red banner); a day with different hours gets a teal "Town Hall hours change"
    banner; both 2 days ahead and on the day. The sign also gets one "This week's hours"
    page in its rotation (Monday to Sunday; next week's on Saturday and Sunday).
  - 1.18: on a change of hours, the phone number comes right under the hours and the Clerk's
    note (such as "Merry Christmas Eve!") is the last line (Luke, Dec 24 2026).
  - 1.19: the hours page is redrawn (Luke, Dec 25-26 2026): "This Week's Hours" in title case,
    each changed day says whether the office or the phone changed (so its gold "changed this
    week" chip sits under that part), and the page shows 15 seconds instead of 20.
  - 1.21: the hours page shows 20 seconds again (Luke, Dec 26 2026).
  - 1.24: a "Meetings coming up" page (Luke's pick A, Dec 28 2026): meetings on the Clerk's
    Outlook calendar that have no agenda posted yet, up to six on one list page. The records
    portal's sync writes them to public/calendar-meetings.json; this reads that small file on
    the same schedule as the Clerk Hub notes. An empty list (the portal reads no Outlook
    calendar yet) shows no page. If the file can't be reached, the last list known is kept and
    meetings whose day has passed drop off. The file may also say "until" (a date and time):
    after then the page goes away, for a short preview.
  - 1.17: when two or more notices apply on a day (a closure coming up and a change of hours,
    say), status.json keeps them all and the banner takes turns, 10 seconds each.
  - Severe National Weather Service alerts for Vilas County (county code WIC125, which
    includes county-based alerts such as Tornado Warnings as well as zone alerts): only
    the severities listed in config.json (Extreme and Severe). Red banner plus a
    full-screen weather page in the rotation. If the NWS can't be reached, no
    weather is shown (never an old alert) and it is logged.

Settings: the "office_status" block in config.json.

Usage:  python3 sign_status.py            check now (NWS and the Clerk Hub note) and say what it found
        python3 sign_status.py --timer    what the 5-minute timer runs (quiet unless something changes)
        python3 sign_status.py --print    show what status.json would say, without saving it
"""

import datetime as dt
import json
import re
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
OUT = os.path.join(HERE, "www", "status.json")
CLOSURE_CACHE = os.path.join(HERE, "cache", "closure.json")
HOURS_CACHE = os.path.join(HERE, "cache", "hours.json")
COMING_CACHE = os.path.join(HERE, "cache", "coming_up.json")   # 1.24
COMING_MAX = 6
STATE_FILE = os.path.join(HERE, "cache", "status_state.json")
LOG = os.path.join(HERE, "logs", "status.log")

VERSION = 1
NOTE_NAME = "sign-closure.json"
HOURS_NOTE = "sign-hours.json"     # 1.15: the week's hours from the Clerk Hub
NWS_URL = os.environ.get("SIGN_NWS_URL", "https://api.weather.gov/alerts/active?zone={zone}")
TIMEOUT = 25
CLOSURE_MAX_AGE_S = 65 * 60      # if the last closure check is older than this, check now (after a restart, etc.)
MAX_ALERTS = 3                   # alerts kept for the one weather page (most severe first)

DEFAULTS = {
    "holidays": True,
    "closures_from_clerk_hub": True,
    "weather_alerts": True,
    "office_days": ["Monday"],
    "office_hours": "10 AM \u2013 1 PM",
    "phone": "(715) 686-2123",
    "phone_days": "Mon, Wed, Thu, Fri",
    "phone_hours": "9 AM \u2013 3 PM",
    "weather_zone": "WIC125",
    "weather_area": "Vilas County",
    "weather_severities": ["Extreme", "Severe"],
    "weather_skip_events": [],
    "weather_page_seconds": 20,
    "weather_contact": "winchesterwi.com",
    "closure_check_fast_from": "07:00",
    "closure_check_fast_until": "09:00",
    "notice_days_before": 2,
    "hours_from_clerk_hub": True,
    "hours_page": True,
    "hours_page_seconds": 20,   # 1.21: back to 20 (Luke, Dec 26 2026); 1.19 had 15
    # 1.24: meetings on the Clerk's calendar with no agenda posted yet
    "coming_up_page": True,
    "coming_up_page_seconds": 20,
    "coming_up_urls": [
        "https://records.winchesterwi.com/public/calendar-meetings.json",
        "https://winclerk.github.io/public/calendar-meetings.json",
        "https://raw.githubusercontent.com/winclerk/winclerk.github.io/main/public/calendar-meetings.json",
    ],
}

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SEVERITY_ORDER = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3, "Unknown": 4}

QUIET = False


def log(msg, always=False):
    line = "{:%Y-%m-%d %H:%M:%S}  {}".format(dt.datetime.now(), msg)
    if not QUIET or always:
        print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 300_000:
            os.replace(LOG, LOG + ".old")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json_atomic(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# ---------------------------------------------------------------- settings

def hhmm(v):
    try:
        h, m = str(v).strip().split(":")
        return dt.time(int(h), int(m))
    except (ValueError, AttributeError):
        return None


def load_settings():
    s = dict(DEFAULTS)
    cfg = read_json(CONFIG, {})
    block = cfg.get("office_status") if isinstance(cfg, dict) else None
    if isinstance(block, dict):
        for k, v in block.items():
            if not str(k).startswith("_") and k in DEFAULTS:
                s[k] = v
    # tidy anything typed oddly, falling back to the defaults
    for k in ("holidays", "closures_from_clerk_hub", "weather_alerts", "hours_from_clerk_hub", "hours_page", "coming_up_page"):
        s[k] = s[k] if isinstance(s[k], bool) else str(s[k]).strip().lower() in ("true", "yes", "on", "1")
    for k in ("office_hours", "phone", "phone_days", "phone_hours", "weather_zone", "weather_area", "weather_contact"):
        s[k] = str(s[k] if s[k] is not None else DEFAULTS[k]).strip()
    if not s["weather_zone"]:
        s["weather_zone"] = DEFAULTS["weather_zone"]
    days = s["office_days"] if isinstance(s["office_days"], list) else DEFAULTS["office_days"]
    s["office_days"] = [d for d in (str(x).strip().title() for x in days) if d in DAY_NAMES] or DEFAULTS["office_days"]
    sev = s["weather_severities"] if isinstance(s["weather_severities"], list) else DEFAULTS["weather_severities"]
    s["weather_severities"] = [str(x).strip().title() for x in sev if str(x).strip()]
    skip = s["weather_skip_events"] if isinstance(s["weather_skip_events"], list) else []
    s["weather_skip_events"] = [" ".join(str(x).split()).lower() for x in skip if str(x).strip()]
    try:
        s["weather_page_seconds"] = max(5, min(120, int(s["weather_page_seconds"])))
    except (TypeError, ValueError):
        s["weather_page_seconds"] = DEFAULTS["weather_page_seconds"]
    try:
        s["hours_page_seconds"] = max(5, min(120, int(s["hours_page_seconds"])))
    except (TypeError, ValueError):
        s["hours_page_seconds"] = DEFAULTS["hours_page_seconds"]
    try:
        s["coming_up_page_seconds"] = max(5, min(120, int(s["coming_up_page_seconds"])))
    except (TypeError, ValueError):
        s["coming_up_page_seconds"] = DEFAULTS["coming_up_page_seconds"]
    urls = s["coming_up_urls"] if isinstance(s["coming_up_urls"], list) else DEFAULTS["coming_up_urls"]
    s["coming_up_urls"] = [str(u).strip() for u in urls if str(u).strip().startswith("https://")] or DEFAULTS["coming_up_urls"]
    try:
        s["notice_days_before"] = max(0, min(7, int(s["notice_days_before"])))
    except (TypeError, ValueError):
        s["notice_days_before"] = DEFAULTS["notice_days_before"]
    for k in ("closure_check_fast_from", "closure_check_fast_until"):
        if hhmm(s[k]) is None:
            s[k] = DEFAULTS[k]
    return s


# ---------------------------------------------------------------- federal holidays

def nth_weekday(year, month, weekday, n):
    """n-th weekday (0 = Monday) of a month; n = -1 for the last one."""
    if n > 0:
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(weekday - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def observed(d):
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)    # Saturday -> Friday
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)    # Sunday -> Monday
    return d


def federal_holidays(year):
    """{date: name} for the federal holidays observed in this calendar year."""
    out = {}
    for y in (year, year + 1):      # New Year's Day on a Saturday is observed on Dec 31 the year before
        fixed = [(dt.date(y, 1, 1), "New Year's Day"),
                 (dt.date(y, 6, 19), "Juneteenth"),
                 (dt.date(y, 7, 4), "Independence Day"),
                 (dt.date(y, 11, 11), "Veterans Day"),
                 (dt.date(y, 12, 25), "Christmas Day")]
        for d, name in fixed:
            o = observed(d)
            if o.year == year:
                out[o] = name
    out[nth_weekday(year, 1, 0, 3)] = "Martin Luther King Jr. Day"
    out[nth_weekday(year, 2, 0, 3)] = "Presidents' Day"
    out[nth_weekday(year, 5, 0, -1)] = "Memorial Day"
    out[nth_weekday(year, 9, 0, 1)] = "Labor Day"
    out[nth_weekday(year, 10, 0, 2)] = "Columbus Day"
    out[nth_weekday(year, 11, 3, 4)] = "Thanksgiving Day"
    return out


def long_date(d):
    return "{}, {} {}".format(DAY_NAMES[d.weekday()], d.strftime("%B"), d.day)


# 1.16: line limits so every banner line fits beside the holiday icon (Luke, Dec 23 2026).
# Measured on the portrait sign with Noto Sans: the words get the left three quarters of the banner.
LINE_MAX = {"head": 30, "big": 34, "detail": 45}
_LONG_DATE = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), "
                        r"(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b")


def short_dates(text):
    """"Wednesday, September 22" -> "Wed, Sep 22" everywhere in the text."""
    return _LONG_DATE.sub(lambda m: "{}, {} {}".format(m.group(1)[:3], m.group(2)[:3], m.group(3)), text)


def fit_detail(line):
    """A detail line over 45 characters: short dates, then split at " \u00b7 " if still too long."""
    if len(line) <= LINE_MAX["detail"]:
        return [line]
    line = short_dates(line)
    if len(line) <= LINE_MAX["detail"] or " \u00b7 " not in line:
        return [line]
    return [short_dates(x) for x in line.split(" \u00b7 ")]


def fit_lines(lines, hours=False):
    """1.16: (lines, big) for the banner. lines[0] is the top line; the next `big` lines use the
    large date-and-reason size; the rest are detail lines. If the date and the reason together run
    past 34 characters, the reason gets its own line (for a change of hours, the hours become a
    detail line); a span of days uses short dates; detail lines over 45 use short dates and split
    at " \u00b7 ". Anything still too long is shrunk on the sign by status.js."""
    if not lines:
        return lines, 0
    out, big = [lines[0]], 1
    rest = list(lines[1:])
    if rest:
        first = rest.pop(0)
        extra = []
        if len(first) > LINE_MAX["big"]:
            if first.endswith(" due to weather"):
                first, extra = first[:-len(" due to weather")], ["Due to weather"]
            elif ": " in first:
                first, why = first.split(": ", 1)
                why = why.strip()
                if why:
                    extra = [why[0].upper() + why[1:]]
            if len(first) > LINE_MAX["big"]:
                first = short_dates(first)
        out.append(first)
        if extra and hours:
            rest = extra + rest
        elif extra:
            out += extra
            big = 2
    for x in rest:
        out += fit_detail(x)
    return out, big


def phone_weekdays(s):
    """Weekday numbers from phone_days ("Mon, Wed, Thu, Fri"); empty when not set."""
    out = set()
    for part in str(s.get("phone_days") or "").replace("/", ",").split(","):
        p = part.strip().lower()[:3]
        for i, n in enumerate(DAY_NAMES):
            if p and n.lower().startswith(p):
                out.add(i)
    return out


def reopen_lines(s, after, office_open, closed, cal=None):
    """1.14: lines saying when the office reopens and when phones are answered again.
    1.15: with the hub's week (cal), the next phone day and each day's hours come from it."""
    phone = None
    pw = phone_weekdays(s)
    if cal is not None:
        if s["phone"]:
            x = after + dt.timedelta(days=1)
            for _ in range(60):
                if cal.phone(x):
                    phone = x
                    break
                x += dt.timedelta(days=1)
    elif pw and s["phone"]:
        x = after + dt.timedelta(days=1)
        for _ in range(60):
            if x.weekday() in pw and x not in closed:
                phone = x
                break
            x += dt.timedelta(days=1)
    oh, ph = s["office_hours"], s["phone_hours"]
    if cal is not None:
        oh = (cal.office(office_open) if office_open else None) or oh
        ph = (cal.phone(phone) if phone else None) or ph
    out = []
    if office_open and phone == office_open:
        out.append("Reopens " + long_date(office_open) + ":")
        out.append(" \u00b7 ".join(x for x in (("Office " + oh) if oh else "", ("Phone " + ph) if ph else "") if x))
    else:
        if phone:
            ph1 = cal.phone(phone) if cal is not None else ph
            out.append("Phone answered " + long_date(phone) + ((": " + ph1) if ph1 else ""))
        if office_open:
            out.append("Office reopens " + long_date(office_open) + ((": " + oh) if oh else ""))
    if phone:
        out.append(s["phone"])
    return [x for x in out if x]


# ---------------------------------------------------------------- Clerk Hub closure note

def closure_due(s, now, last_check):
    """Every run (5 minutes) during the fast window (7-9 AM), otherwise the first run of
    each hour, or whenever the last check is over an hour old (after a restart, etc.)."""
    t = now.time()
    a, b = hhmm(s["closure_check_fast_from"]), hhmm(s["closure_check_fast_until"])
    if a <= t < b:
        return True
    if now.minute < 5:
        return True
    try:
        age = now.timestamp() - float(last_check)
    except (TypeError, ValueError):
        return True
    return not (0 <= age < CLOSURE_MAX_AGE_S)


def read_closure_note():
    return read_note(NOTE_NAME)


def read_note(name):
    """(found, note) from SharePoint. Raises on errors (network, login, permissions)."""
    sys.path.insert(0, HERE)
    import sign_checkin as ck   # same folder: login, settings and Graph helpers
    c, problem = ck.load_checkin_cfg()
    if problem:
        raise RuntimeError(problem)
    site = str(c.get("site") or ck.DEFAULT_SITE).strip()
    folder = str(c.get("folder") or ck.DEFAULT_FOLDER).strip().strip("/")
    token = ck.get_token(c)
    for attempt in range(2):
        drive = ck.get_drive(token, site)
        url = "{}/drives/{}/root:/{}/{}".format(ck.GRAPH, drive, urllib.parse.quote(folder), urllib.parse.quote(name))
        try:
            item = ck.http("GET", url, token)
        except urllib.error.HTTPError as e:
            if e.code == 404 and attempt == 0:
                try:
                    os.remove(ck.DRIVE_CACHE)      # the library may have been recreated: look it up again once
                except OSError:
                    pass
                continue
            if e.code == 404:
                return False, None                 # no note yet: no closure
            raise
        link = item.get("@microsoft.graph.downloadUrl")
        raw = ck.http("GET", link) if link else ck.http("GET", url + ":/content", token)
        return True, raw if isinstance(raw, dict) else {}
    return False, None


def clean_closure(note):
    """The parts of the hub's note the sign uses, checked; None when there's no closure."""
    if not isinstance(note, dict) or note.get("active") is not True:
        return None
    kind = "other" if str(note.get("type") or "").strip().lower() == "other" else "weather"
    reason = " ".join(str(note.get("reason") or "").split())[:80]
    dates = set()
    raw = note.get("dates") if isinstance(note.get("dates"), list) else []
    for x in raw:
        try:
            dates.add(dt.date.fromisoformat(str(x)[:10]))
        except ValueError:
            pass
    if not dates:
        return None
    return {"type": kind, "reason": reason if kind == "other" else "", "dates": sorted(dates)[:31],
            "phones_answered": note.get("phones_answered") is True}


def closure_lines(c, s):
    if c["type"] == "other":
        main = "Town Hall office closed today" + (": " + c["reason"] if c["reason"] else "")
    else:
        main = "Town Hall office closed today due to weather"
    sub = "Notice from the Town Clerk"
    if c["phones_answered"] and s["phone"]:
        sub += " \u00b7 Phone answered: " + s["phone"]
    return main, sub


# ---------------------------------------------------------------- 1.15: the week's hours from the Clerk Hub

def fmt_clock(v):
    """"09:30" -> "9:30 AM", "13:00" -> "1 PM"."""
    t = hhmm(v)
    if t is None:
        return ""
    if t.hour == 12 and t.minute == 0:
        return "noon"
    h12 = t.hour % 12 or 12
    return "{}{} {}".format(h12, ":{:02d}".format(t.minute) if t.minute else "", "AM" if t.hour < 12 else "PM")


def fmt_span(span):
    return fmt_clock(span[0]) + " \u2013 " + fmt_clock(span[1])


def clean_span(v):
    """{"from": "09:00", "to": "15:00"} -> ("09:00", "15:00"); None for closed or anything odd."""
    if not isinstance(v, dict):
        return None
    a, b = hhmm(v.get("from")), hhmm(v.get("to"))
    if a is None or b is None or not a < b:
        return None
    return ("{:02d}:{:02d}".format(a.hour, a.minute), "{:02d}:{:02d}".format(b.hour, b.minute))


def clean_hours(note):
    """The parts of the hub's hours note the sign uses, checked. None when there's nothing usable.
    {"usual": {"office": (days, span), "phone": (days, span)} or None,
     "days": {date: {"office": span|None, "phone": span|None, "note": str}}}"""
    if not isinstance(note, dict) or note.get("kind") not in (None, "office-hours"):
        return None
    usual = None
    u = note.get("usual")
    if isinstance(u, dict):
        parts = {}
        for k in ("office", "phone"):
            x = u.get(k) if isinstance(u.get(k), dict) else {}
            days = [d for d in (str(y).strip().title() for y in (x.get("days") or []) if isinstance(x.get("days"), list)) if d in DAY_NAMES]
            span = clean_span(x)
            parts[k] = (sorted(set(days), key=DAY_NAMES.index), span) if days and span else ([], None)
        if parts["office"][1] or parts["phone"][1]:
            usual = parts
    days = {}
    raw = note.get("days") if isinstance(note.get("days"), dict) else {}
    for k, v in list(raw.items())[:400]:
        try:
            d = dt.date.fromisoformat(str(k)[:10])
        except ValueError:
            continue
        if not isinstance(v, dict):
            continue
        days[d] = {"office": clean_span(v.get("office")), "phone": clean_span(v.get("phone")),
                   "note": " ".join(str(v.get("note") or "").split())[:60]}
    if usual is None and not days:
        return None
    return {"usual": usual, "days": days}


def apply_usual(s, hours):
    """The hub's usual hours replace the office_days / hours / phone_days settings."""
    u = hours and hours.get("usual")
    if not u:
        return s
    s = dict(s)
    od, ospan = u["office"]
    pd, pspan = u["phone"]
    s["office_days"] = od if ospan else []
    s["office_hours"] = fmt_span(ospan) if ospan else ""
    s["phone_days"] = ", ".join(d[:3] for d in pd) if pspan else ""
    s["phone_hours"] = fmt_span(pspan) if pspan else ""
    return s


class Week:
    """Which days the office is open and the phone answered, and the hours, one day at a time:
    the Clerk Hub closure note first, then a day the hub's week changed, then holidays, then
    the usual hours."""

    def __init__(self, s, hol, closure_dates, hours):
        self.s = s
        self.hol = hol
        self.closed = set(closure_dates)
        self.over = (hours or {}).get("days") or {}
        self.office_wd = {DAY_NAMES.index(d) for d in s["office_days"]}
        self.phone_wd = phone_weekdays(s) if s["phone_hours"] or s["phone"] else set()

    def usual(self, d):
        o = self.s["office_hours"] if d.weekday() in self.office_wd and self.s["office_hours"] else None
        p = self.s["phone_hours"] if d.weekday() in self.phone_wd and self.s["phone_hours"] else None
        return o, p

    def changed(self, d):
        """A day the hub changed, with hours that differ from what it would be anyway."""
        if d not in self.over or d in self.closed:
            return False
        v = self.over[d]
        now = (fmt_span(v["office"]) if v["office"] else None, fmt_span(v["phone"]) if v["phone"] else None)
        base = (None, None) if d in self.hol else self.usual(d)
        return now != base

    def hours(self, d):
        """(office hours text or None, phone hours text or None)"""
        if d in self.closed:
            return None, None
        if self.changed(d):
            v = self.over[d]
            return (fmt_span(v["office"]) if v["office"] else None, fmt_span(v["phone"]) if v["phone"] else None)
        if d in self.hol:
            return None, None
        return self.usual(d)

    def office(self, d):
        return self.hours(d)[0]

    def phone(self, d):
        return self.hours(d)[1]

    def is_holiday(self, d):
        """Still a holiday closure (not opened in the hub)."""
        return d in self.hol and d not in self.closed and not (self.changed(d) and any(self.hours(d)))

    def hub_closed(self, d):
        """Closed all day by the hub's week (not a holiday, not the closure note)."""
        return self.changed(d) and not any(self.hours(d)) and d not in self.hol

    def hub_hours(self, d):
        """Open with hours that differ from the usual."""
        return self.changed(d) and any(self.hours(d))

    def note(self, d):
        return self.over[d]["note"] if d in self.over else ""

    def next_open(self, d):
        x = d + dt.timedelta(days=1)
        for _ in range(60):
            if self.office(x):
                return x
            x += dt.timedelta(days=1)
        return None


def hours_change_text(cal, d):
    o, p = cal.hours(d)
    uo, up = cal.usual(d)
    parts = []
    if o or uo:
        parts.append(("Office " + o) if o else "Office closed")
    if p or up:
        parts.append(("Phone " + p) if p else "Phone not answered")
    return " \u00b7 ".join(parts)


def week_rows(s, cal, today):
    """1.15: the "This week's hours" page: Monday to Sunday of this week (next week on Saturday
    and Sunday, when this one is nearly over)."""
    start = today - dt.timedelta(days=today.weekday())
    nxt = today.weekday() >= 5
    if nxt:
        start += dt.timedelta(days=7)
    rows = []
    for n in range(7):
        d = start + dt.timedelta(days=n)
        o, p = cal.hours(d)
        why = ""
        if d in cal.closed:
            why = "Closed"
        elif cal.is_holiday(d):
            why = cal.hol[d]
        elif cal.hub_closed(d):
            why = cal.note(d)
        # 1.19: which part of a changed day differs from what it would be anyway
        oc = pc = False
        if cal.changed(d):
            base = (None, None) if d in cal.hol else cal.usual(d)
            oc, pc = (o or None) != base[0], (p or None) != base[1]
        rows.append({"date": d.isoformat(), "day": DAY_NAMES[d.weekday()], "label": "{} {}".format(d.strftime("%B"), d.day),
                     "office": o or "", "phone": p or "", "why": why,
                     "holiday": bool(cal.is_holiday(d)), "changed": bool(cal.changed(d) or d in cal.closed),
                     "office_changed": oc, "phone_changed": pc})
    end = start + dt.timedelta(days=6)
    usual = []
    if s["office_hours"] and s["office_days"]:
        usual.append("Office " + ", ".join(s["office_days"]) + " " + s["office_hours"])
    if s["phone_hours"] and cal.phone_wd:
        usual.append("Phone " + ", ".join(DAY_NAMES[i] for i in sorted(cal.phone_wd)) + " " + s["phone_hours"])
    return {"title": "Next Week's Hours" if nxt else "This Week's Hours",
            "range": "{} to {}".format(long_date(start), long_date(end)),
            "days": rows, "usual": usual, "phone": s["phone"]}


# ---------------------------------------------------------------- what each day shows

def holidays_for(s, today):
    start, end = today - dt.timedelta(days=3), today + dt.timedelta(days=366)
    hol = {}
    if s["holidays"]:
        for y in range(start.year, end.year + 2):
            hol.update(federal_holidays(y))
    return hol


def build_days(s, closure, today, hours=None):
    """{ "YYYY-MM-DD": {kind, main, sub, lines, big, more} } from 3 days ago to a year ahead.
    1.17: "more" (only when there is more than one notice) lists the day's other notices, same shape.
    1.15: hours = the hub's week (clean_hours); None gives exactly what 1.14 gave."""
    start, end = today - dt.timedelta(days=3), today + dt.timedelta(days=366)
    hol = holidays_for(s, today)
    closed_dates = set(closure["dates"]) if closure else set()
    cal = Week(s, hol, closed_dates, hours) if hours else None
    office_wd = {DAY_NAMES.index(d) for d in s["office_days"]}

    def next_open(d):
        if cal is not None:
            return cal.next_open(d)
        x = d + dt.timedelta(days=1)
        for _ in range(60):
            if x.weekday() in office_wd and x not in hol and x not in closed_dates:
                return x
            x += dt.timedelta(days=1)
        return None

    if cal is not None:      # a holiday the hub opened isn't a closure any more
        hol = {d: n for d, n in hol.items() if cal.is_holiday(d) or d in closed_dates}
    hub_closed = {d for d in (cal.over if cal else {}) if cal.hub_closed(d) and start <= d <= end}
    hub_hours = {d for d in (cal.over if cal else {}) if cal.hub_hours(d) and start <= d <= end}

    days = {}
    for d, name in hol.items():
        if start <= d <= end:
            more = reopen_lines(s, d, next_open(d), set(hol) | closed_dates, cal)
            days[d.isoformat()] = {"kind": "holiday", "main": "Town Hall office closed today: " + name,
                                   "sub": " \u00b7 ".join(more),
                                   "lines": ["Town Hall office closed", long_date(d) + ": " + name] + more}
    # 1.15: a day closed in the hub's week reads like a Clerk Hub closure, with its note as the reason
    allclosed = set(hol) | closed_dates | hub_closed
    for d in sorted(hub_closed):
        if d in closed_dates:
            continue
        last = d
        while last + dt.timedelta(days=1) in allclosed:
            last += dt.timedelta(days=1)
        why = (": " + cal.note(d)) if cal.note(d) else ""
        more = reopen_lines(s, last, next_open(last), allclosed, cal)
        days[d.isoformat()] = {"kind": "closure", "main": "Town Hall office closed today" + why,
                               "sub": " \u00b7 ".join(more),
                               "lines": ["Town Hall office closed", long_date(d) + why] + more}
    # 1.15: different hours on a day: a teal "hours change" banner
    for d in sorted(hub_hours):
        what = hours_change_text(cal, d)
        lines = ["Town Hall hours change", long_date(d) + ": " + what]
        if s["phone"] and cal.phone(d):
            lines.append(s["phone"])        # 1.18: the number right under the hours, the note last (Luke, Dec 24)
        if cal.note(d):
            lines.append(cal.note(d))
        days[d.isoformat()] = {"kind": "hours", "main": "Town Hall hours today: " + what,
                               "sub": cal.note(d), "lines": lines}
    if closure:
        main, sub = closure_lines(closure, s)
        cset = set(closure["dates"])
        for d in closure["dates"]:
            if start <= d <= end:
                last = d
                while last + dt.timedelta(days=1) in cset:
                    last += dt.timedelta(days=1)
                why = (": " + closure["reason"]) if closure["type"] == "other" and closure["reason"] else (
                    " due to weather" if closure["type"] != "other" else "")
                lines = ["Town Hall office closed", long_date(d) + why]
                if closure["phones_answered"] and s["phone"]:
                    lines.append("Phone answered today: " + s["phone"])
                more = reopen_lines(s, last, next_open(last), cset | set(hol), cal)
                if closure["phones_answered"]:      # phones already covered above
                    more = [x for x in more if x != s["phone"] and not x.startswith("Phone answered ")]
                lines += more
                days[d.isoformat()] = {"kind": "closure", "main": main, "sub": sub, "lines": lines}   # the clerk's note wins
    # 1.17: a day with two or more notices keeps them all; the sign takes turns showing them
    # (Luke, Dec 23 2026: 10 seconds each, rolling up). The day's own banner stays first, and
    # each heads-up that used to be left out goes in "more", in date order.
    def put(d, v):
        k = d.isoformat()
        if k not in days:
            days[k] = v
        elif v["lines"] != days[k].get("lines") and all(v["lines"] != m["lines"] for m in days[k].get("more", [])):
            days[k].setdefault("more", []).append(v)

    # 1.14: a heads-up on the days just before each closure (notice_days_before, 2 by default)
    closed = {}
    for d, name in hol.items():
        closed[d] = ("holiday", name)
    for d in hub_closed:
        closed[d] = ("hub", cal.note(d))
    for d in (closure["dates"] if closure else []):
        closed[d] = ("closure", closure)      # the clerk's note wins
    for first in sorted(closed):
        if first - dt.timedelta(days=1) in closed:
            continue                          # not the first day of a run of closed days
        last = first
        while last + dt.timedelta(days=1) in closed:
            last += dt.timedelta(days=1)
        of, what = closed[first]
        if of == "holiday":
            why = ": " + what
        elif of == "hub":
            why = (": " + what) if what else ""
        elif what["type"] == "other":
            why = (": " + what["reason"]) if what["reason"] else ""
        else:
            why = " due to weather"
        span = long_date(first) + ("" if last == first else " through " + long_date(last))
        more = reopen_lines(s, last, next_open(last), set(closed), cal)
        sub = " \u00b7 ".join(more)
        for n in range(1, s["notice_days_before"] + 1):
            d = first - dt.timedelta(days=n)
            if not (start <= d <= end):
                continue
            when = "tomorrow, " + span if n == 1 else span
            put(d, {"kind": "upcoming", "of": "holiday" if of == "holiday" else "closure",
                    "main": "Town Hall office closed " + when + why, "sub": sub,
                    "lines": ["Town Hall office closed", span + why] + more})
    # 1.15: and before a day with different hours
    for first in sorted(hub_hours):
        what = hours_change_text(cal, first)
        for n in range(1, s["notice_days_before"] + 1):
            d = first - dt.timedelta(days=n)
            if not (start <= d <= end):
                continue
            lines = ["Town Hall hours change", long_date(first) + ": " + what]
            if s["phone"]:
                lines.append(s["phone"])    # 1.18: the number right under the hours, the note last
            if cal.note(first):
                lines.append(cal.note(first))
            put(d, {"kind": "upcoming", "of": "hours",
                    "main": "Town Hall hours " + ("tomorrow, " if n == 1 else "") + long_date(first) + ": " + what,
                    "sub": cal.note(first), "lines": lines})
    def fit(v):   # 1.16: every line fits beside the holiday icon
        if v.get("lines"):
            v["lines"], v["big"] = fit_lines(v["lines"], hours=v.get("kind") == "hours" or v.get("of") == "hours")
    for v in days.values():
        fit(v)
        for m in v.get("more", []):
            fit(m)
    return dict(sorted(days.items()))


# ---------------------------------------------------------------- National Weather Service

# ---------------------------------------------------------------- 1.24: meetings coming up

def fetch_coming_up(s):
    """(found, note) from the first address that answers. A 404 everywhere means no list yet."""
    errors, missing = [], 0
    for url in s["coming_up_urls"]:
        sep = "&" if "?" in url else "?"
        req = urllib.request.Request(url + sep + "t=" + str(int(dt.datetime.now().timestamp())),
                                     headers={"User-Agent": "WinchesterWindowSign (+https://records.winchesterwi.com)",
                                              "Cache-Control": "no-cache"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                note = json.loads(r.read().decode("utf-8"))
            if not isinstance(note, dict):
                raise ValueError("not the expected list")
            return True, note
        except urllib.error.HTTPError as e:
            if e.code == 404:
                missing += 1
                continue
            errors.append(explain(e))
        except Exception as e:  # noqa: BLE001 - try the next address
            errors.append(explain(e))
    if missing == len(s["coming_up_urls"]):
        return False, None
    raise RuntimeError("; ".join(errors) or "no address answered")


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def coming_until(note):
    """The file's optional "until" time (aware datetime), or None."""
    v = note.get("until") if isinstance(note, dict) else None
    t = parse_time(v) if v else None
    return t


def clean_coming_up(note, today, now=None):
    """Meetings from today on, soonest first, at most COMING_MAX, each with plain-text fields.
    None of them once the file's "until" time has passed."""
    out = []
    until = coming_until(note)
    if until and now and now >= until:
        return out
    items = note.get("meetings") if isinstance(note, dict) else None
    for m in items if isinstance(items, list) else []:
        if not isinstance(m, dict):
            continue
        date = str(m.get("date") or "")
        title = " ".join(str(m.get("title") or "").split())[:90]
        if not DATE_RE.match(date) or not title:
            continue
        try:
            day = dt.date.fromisoformat(date)
        except ValueError:
            continue
        if day < today:
            continue
        out.append({"title": title, "date": date,
                    "time": " ".join(str(m.get("time") or "").split())[:20],
                    "location": " ".join(str(m.get("location") or "").split())[:80]})
    out.sort(key=lambda m: (m["date"], minutes_of(m["time"])))
    return out[:COMING_MAX]


def minutes_of(t):
    """"6:00 PM" -> 1080, for sorting meetings on the same day; unknown times go last."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*([AP])\.?M\.?\s*$", t or "", re.I)
    if not m:
        return 24 * 60
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "P" else 0)
    return h * 60 + int(m.group(2))


def parse_time(v):
    if not v:
        return None
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.astimezone()
    except (TypeError, ValueError):
        return None


def fetch_nws(s):
    url = NWS_URL.format(zone=urllib.parse.quote(s["weather_zone"]))
    ua = "(Town of Winchester WI window sign, {})".format(s["weather_contact"] or DEFAULTS["weather_contact"])
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        data = json.loads(r.read().decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise ValueError("the NWS answer wasn't the expected alert list")
    return data["features"]


def pick_alerts(features, s, now):
    """Severe alerts still in effect, most severe first, one per kind of event."""
    best = {}
    for f in features:
        p = f.get("properties") if isinstance(f, dict) else None
        if not isinstance(p, dict):
            continue
        event = " ".join(str(p.get("event") or "").split())
        if not event or str(p.get("status") or "Actual") != "Actual":
            continue
        if str(p.get("messageType") or "") == "Cancel":
            continue
        sev = str(p.get("severity") or "Unknown")
        if sev not in s["weather_severities"] or event.lower() in s["weather_skip_events"]:
            continue
        ends = parse_time(p.get("ends")) or parse_time(p.get("expires"))
        if ends is None or ends <= now:
            continue                                           # never show an alert past its end
        low = event.lower()
        a = {"event": event[:60], "severity": sev, "ends": ends.isoformat(timespec="seconds"),
             "chip": "WEATHER WARNING" if low.endswith("warning") else
                     ("WEATHER WATCH" if low.endswith("watch") else "WEATHER ALERT")}
        old = best.get(low)
        if old is None or parse_time(a["ends"]) > parse_time(old["ends"]):
            best[low] = a
    return sorted(best.values(), key=lambda a: (SEVERITY_ORDER.get(a["severity"], 9),
                                                0 if a["chip"] == "WEATHER WARNING" else 1, a["event"]))


# ---------------------------------------------------------------- main

def explain(e):
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP {}".format(e.code)
    if isinstance(e, urllib.error.URLError):
        return "no connection ({})".format(str(e.reason)[:120])
    return "{}: {}".format(type(e).__name__, str(e)[:200])


def main(argv):
    global QUIET
    QUIET = "--timer" in argv
    now = dt.datetime.now().astimezone()
    s = load_settings()
    st = read_json(STATE_FILE, {})
    st = st if isinstance(st, dict) else {}

    # --- Clerk Hub closure note (kept from the last check between checks)
    cache = read_json(CLOSURE_CACHE, {})
    cache = cache if isinstance(cache, dict) else {}
    closure = clean_closure(cache.get("note"))
    if not s["closures_from_clerk_hub"]:
        closure = None
    elif not QUIET or closure_due(s, now, cache.get("checked_ts")):
        try:
            found, note = read_closure_note()
            closure = clean_closure(note) if found else None
            cache = {"checked": now.isoformat(timespec="seconds"), "checked_ts": now.timestamp(),
                     "found": found, "note": note if found else None}
            if "--print" not in argv:
                write_json_atomic(CLOSURE_CACHE, cache)
            desc = "none" if not closure else "{} on {}{}".format(
                closure["type"], ", ".join(d.isoformat() for d in closure["dates"]),
                ", phones answered" if closure["phones_answered"] else "")
            if st.get("closure_desc") != desc or not QUIET:
                log("Clerk Hub closure: " + desc)
                st["closure_desc"] = desc
            if st.pop("closure_error", None):
                log("Reaching the Clerk Hub note again")
        except Exception as e:  # noqa: BLE001 - keep the last known closure; try again next time
            msg = explain(e)
            if st.get("closure_error") != msg or not QUIET:
                log("Couldn't check the Clerk Hub closure note (keeping the last one known): " + msg)
            st["closure_error"] = msg

    # --- 1.15: the week's hours from the Clerk Hub (same schedule as the closure note)
    hcache = read_json(HOURS_CACHE, {})
    hcache = hcache if isinstance(hcache, dict) else {}
    hours = clean_hours(hcache.get("note"))
    if not s["hours_from_clerk_hub"]:
        hours = None
    elif not QUIET or closure_due(s, now, hcache.get("checked_ts")):
        try:
            found, note = read_note(HOURS_NOTE)
            hours = clean_hours(note) if found else None
            hcache = {"checked": now.isoformat(timespec="seconds"), "checked_ts": now.timestamp(),
                      "found": found, "note": note if found else None}
            if "--print" not in argv:
                write_json_atomic(HOURS_CACHE, hcache)
            desc = "none" if not hours else "usual hours {}, changed days: {}".format(
                "from the hub" if hours["usual"] else "from config.json",
                ", ".join(d.isoformat() for d in sorted(hours["days"])) or "none")
            if st.get("hours_desc") != desc or not QUIET:
                log("Clerk Hub week's hours: " + desc)
                st["hours_desc"] = desc
            if st.pop("hours_error", None):
                log("Reaching the Clerk Hub hours note again")
        except Exception as e:  # noqa: BLE001 - keep the last known hours; try again next time
            msg = explain(e)
            if st.get("hours_error") != msg or not QUIET:
                log("Couldn't check the Clerk Hub hours note (keeping the last one known): " + msg)
            st["hours_error"] = msg
    # --- 1.24: meetings on the Clerk's calendar with no agenda posted yet (same schedule as the notes)
    ccache = read_json(COMING_CACHE, {})
    ccache = ccache if isinstance(ccache, dict) else {}
    coming = clean_coming_up(ccache.get("note"), now.date(), now)
    if not s["coming_up_page"]:
        coming = []
    elif not QUIET or closure_due(s, now, ccache.get("checked_ts")):
        try:
            found, note = fetch_coming_up(s)
            coming = clean_coming_up(note, now.date(), now) if found else []
            ccache = {"checked": now.isoformat(timespec="seconds"), "checked_ts": now.timestamp(),
                      "found": found, "note": note if found else None}
            if "--print" not in argv:
                write_json_atomic(COMING_CACHE, ccache)
            desc = "{} meeting(s)".format(len(coming)) if coming else "none"
            if st.get("coming_desc") != desc or not QUIET:
                log("Meetings coming up with no agenda posted yet: " + desc)
                st["coming_desc"] = desc
            if st.pop("coming_error", None):
                log("Reaching the meetings coming up list again")
        except Exception as e:  # noqa: BLE001 - keep the last list known; try again next time
            msg = explain(e)
            if st.get("coming_error") != msg or not QUIET:
                log("Couldn't check the meetings coming up list (keeping the last one known): " + msg)
            st["coming_error"] = msg

    s = apply_usual(s, hours)
    cal = Week(s, holidays_for(s, now.date()), closure["dates"] if closure else [], hours)

    # --- National Weather Service
    alerts, weather_ok = [], True
    if s["weather_alerts"]:
        try:
            alerts = pick_alerts(fetch_nws(s), s, now)
            desc = ", ".join(a["event"] for a in alerts) or "none"
            if st.get("weather_desc") != desc or not QUIET:
                log("Severe weather alerts for {}: {}".format(s["weather_area"], desc))
                st["weather_desc"] = desc
            if st.pop("weather_error", None):
                log("Reaching the National Weather Service again")
        except Exception as e:  # noqa: BLE001 - show no weather rather than an old alert
            weather_ok = False
            msg = explain(e)
            if st.get("weather_error") != msg or not QUIET:
                log("Couldn't reach the National Weather Service - showing no weather alerts: " + msg)
            st["weather_error"] = msg

    status = {
        "_about": "Written every 5 minutes by sign_status.py and read by the sign page. Don't edit it: "
                  "change the office_status settings in config.json instead.",
        "version": VERSION,
        "generated": now.isoformat(timespec="seconds"),
        "office": {"hours": s["office_hours"], "days": s["office_days"], "phone": s["phone"],
                   "phone_days": s["phone_days"]},
        "days": build_days(s, closure, now.date(), hours),
        "hours_week": week_rows(s, cal, now.date()) if s["hours_page"] else None,
        "hours_page_seconds": s["hours_page_seconds"],
        "coming_up": coming,                                   # 1.24
        "coming_up_until": (lambda u: u.isoformat(timespec="seconds") if u and coming else None)(coming_until(ccache.get("note"))),
        "coming_up_page_seconds": s["coming_up_page_seconds"],
        "weather": alerts[:MAX_ALERTS],
        "weather_more": max(0, len(alerts) - MAX_ALERTS),
        "weather_ok": weather_ok,
        "weather_area": s["weather_area"],
        "weather_page_seconds": s["weather_page_seconds"],
    }
    if "--print" in argv:
        print(json.dumps(status, indent=1, ensure_ascii=False))
        return 0
    write_json_atomic(OUT, status)
    write_json_atomic(STATE_FILE, st)
    if not QUIET:
        today = status["days"].get(now.date().isoformat())   # an upcoming closure shows here too
        log("Today on the sign: " + (today["main"] if today else "nothing extra (normal day)")
            + ("; weather page: " + ", ".join(a["event"] for a in alerts) if alerts else "")
            + " - status.json saved")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001 - never leave the timer failing; the display keeps going
        log("Unexpected problem: " + explain(e), always=True)
        sys.exit(0)
