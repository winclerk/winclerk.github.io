"""
public_hours.py - the Town Hall hours for winchesterwi.com.

The Clerk Hub's "This week's hours" (Communication tab) saves sign-hours.json in the
ClerkHubStatus folder of the System Status SharePoint site, and Close office saves
sign-closure.json next to it. The window sign reads both. This script reads the same two
notes and publishes what the website needs to public/hours.json:

  https://records.winchesterwi.com/public/hours.json

  usual     the usual office and phone hours (from the hub; the sign's defaults until it's saved)
  changes   days that differ from the usual: {date: {office, phone, note}} (office/phone null = closed)
  closed    days closed with Close office: {date: reason}
  holidays  federal holidays (observed) for this year and next: {date: name}
  phone     the office phone number
  banners   the window sign's own banner for each of the next 14 days: {date: {kind, of, lines, big}},
            worked out with the newest sign_status.py in sign-updates/, so the website shows exactly
            the banner the sign shows (Luke, Dec 23 2026: "only ever the banner that's showing on
            the sign"). A day with no banner isn't listed.

The website's hours box (public/hours-block.html) shows today's banner from "banners" and nothing
else; the file only needs committing when something in it changes. Only what the window sign already shows
goes in. Runs after every portal sync and on an hourly backup timer (public_hours.yml).
No Claude and no credits.

It also publishes public/website-notices.json, the website's on/off notices that the Clerk Hub's
"Website notices" box saves in website-notices.json (same folder). For now that's one switch:
bulk_dumpster_closed, which shows the Bulk Dumpster notice beside the electronics banner on the
Transfer Station page (Luke, Dec 25 2026; public/transfer-module.html + public/transfer-box.js).

And public/homepage-buttons.json, the quick-link buttons at the top of the winchesterwi.com homepage,
from the Clerk Hub's "Homepage buttons" screen (homepage-buttons.json, same folder). Only buttons on the
homepage row go out, in order, up to 4; buttons on the Hub's shelf stay in the Hub. Dates are checked by
public/homepage-buttons.js in the visitor's browser, so a dated button appears and goes away on the day
without another run. Until the Hub saves its first list, the three buttons from Dec 26 2026 go out
(Luke, Dec 26 2026; public/homepage-buttons-module.html + public/homepage-buttons.js).

  python public/public_hours.py            read SharePoint, commit public/hours.json (and
                                           public/website-notices.json, public/homepage-buttons.json)
                                           if any changed
  python public/public_hours.py --print    show what it would publish, commit nothing
"""

import datetime as dt
import glob
import importlib.util
import json
import os
import sys
import urllib.parse

GRAPH = "https://graph.microsoft.com/v1.0"
HOST = "townofwinchester54557.sharepoint.com"
STATUS_SITE = "/sites/SystemStatus"
STATUS_FOLDER = "ClerkHubStatus"
HOURS_NOTE = "sign-hours.json"
CLOSURE_NOTE = "sign-closure.json"
NOTICES_NOTE = "website-notices.json"
OUT_PATH = "public/hours.json"
NOTICES_PATH = "public/website-notices.json"
BUTTONS_NOTE = "homepage-buttons.json"
BUTTONS_PATH = "public/homepage-buttons.json"
BUTTON_ICONS = ("chat", "house", "dollar", "road", "spark", "cal", "mega", "file", "vote", "snow", "hall", "info")
MAX_BUTTONS = 4
TITLE_MAX, LINE_MAX = 40, 48
# the homepage buttons as they were on Dec 26 2026, used until the hub saves its first list
DEFAULT_BUTTONS = [
    {"title": "Text the Town of Winchester", "line": "Text 'Winchester' to 91896", "link": "/textmygov/", "icon": "chat", "when": "always"},
    {"title": "Tax Season Hub", "line": "2026 taxes, payable in 2027", "link": "https://winchesterwi.com/tax", "icon": "house", "when": "always"},
    {"title": "View 2027 Budget", "line": "See the full budget details", "link": "/27bh", "icon": "dollar", "when": "always"},
]
PHONE = "(715) 686-2123"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# the window sign's own defaults (config.json office_status), used until the hub saves its usual hours
DEFAULT_USUAL = {"office": {"days": ["Monday"], "from": "10:00", "to": "13:00"},
                 "phone": {"days": ["Monday", "Wednesday", "Thursday", "Friday"], "from": "09:00", "to": "15:00"}}
KEEP_PAST_DAYS = 14
BANNER_DAYS = 14
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- federal holidays (same rules as the sign)

def nth_weekday(year, month, weekday, n):
    if n > 0:
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(weekday - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def observed(d):
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


def federal_holidays(year):
    out = {}
    for y in (year, year + 1):
        for d, name in [(dt.date(y, 1, 1), "New Year's Day"), (dt.date(y, 6, 19), "Juneteenth"),
                        (dt.date(y, 7, 4), "Independence Day"), (dt.date(y, 11, 11), "Veterans Day"),
                        (dt.date(y, 12, 25), "Christmas Day")]:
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


# ---------------------------------------------------------------- cleaning the hub's notes

def hhmm(v):
    try:
        h, m = str(v).strip().split(":")
        h, m = int(h), int(m)
    except (ValueError, AttributeError):
        return None
    return "{:02d}:{:02d}".format(h, m) if 0 <= h < 24 and 0 <= m < 60 else None


def span(v):
    if not isinstance(v, dict):
        return None
    a, b = hhmm(v.get("from")), hhmm(v.get("to"))
    return {"from": a, "to": b} if a and b and a < b else None


def clean_note_text(s):
    return " ".join(str(s or "").split())[:60]


def clean_usual(u):
    if not isinstance(u, dict):
        return json.loads(json.dumps(DEFAULT_USUAL))
    out = {}
    for k in ("office", "phone"):
        x = u.get(k) if isinstance(u.get(k), dict) else {}
        days = x.get("days") if isinstance(x.get("days"), list) else []
        days = [d for d in DAYS if d in {str(y).strip().title() for y in days}]
        s = span(x) or {"from": DEFAULT_USUAL[k]["from"], "to": DEFAULT_USUAL[k]["to"]}
        out[k] = {"days": days, "from": s["from"], "to": s["to"]}
    return out


def build(hours_note, closure_note, today):
    """The public file's content (without the time it was made)."""
    hn = hours_note if isinstance(hours_note, dict) and hours_note.get("kind") in (None, "office-hours") else {}
    usual = clean_usual(hn.get("usual") if hn else None)
    cut = today - dt.timedelta(days=KEEP_PAST_DAYS)
    changes = {}
    raw = hn.get("days") if isinstance(hn.get("days"), dict) else {}
    for k in sorted(raw)[:400]:
        try:
            d = dt.date.fromisoformat(str(k)[:10])
        except ValueError:
            continue
        v = raw[k]
        if d < cut or not isinstance(v, dict):
            continue
        changes[d.isoformat()] = {"office": span(v.get("office")), "phone": span(v.get("phone")),
                                  "note": clean_note_text(v.get("note"))}
    closed = {}
    c = closure_note if isinstance(closure_note, dict) else {}
    if c.get("active") is True and isinstance(c.get("dates"), list):
        other = str(c.get("type") or "").strip().lower() == "other"
        reason = clean_note_text(c.get("reason")) if other else "weather"
        for x in c["dates"][:31]:
            try:
                d = dt.date.fromisoformat(str(x)[:10])
            except ValueError:
                continue
            if d >= cut:
                closed[d.isoformat()] = reason
    hol = {}
    for y in (today.year, today.year + 1):
        hol.update({d.isoformat(): n for d, n in federal_holidays(y).items() if d >= cut})
    return {"usual": usual, "changes": changes, "closed": dict(sorted(closed.items())),
            "holidays": dict(sorted(hol.items())), "phone": PHONE,
            "banners": sign_banners(hours_note, closure_note, today)}


def sign_module():
    """The newest sign_status.py in sign-updates/ (the one the sign runs once its updates are in)."""
    found = sorted(glob.glob(os.path.join(REPO, "sign-updates", "[0-9][0-9][0-9][0-9]-*", "files", "sign_status.py")))
    if not found:
        raise RuntimeError("no sign_status.py in sign-updates/")
    sys.dont_write_bytecode = True      # leave no __pycache__ in sign-updates/
    spec = importlib.util.spec_from_file_location("sign_status_for_web", found[-1])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sign_banners(hours_note, closure_note, today, days=BANNER_DAYS):
    """The window sign's banner for each day from today on: the sign's own build_days(), with its
    default settings (the same as config.json's office_status) and the hub's two notes."""
    m = sign_module()
    s = m.load_settings()
    hours = m.clean_hours(hours_note) if isinstance(hours_note, dict) else None
    closure = m.clean_closure(closure_note)
    s = m.apply_usual(s, hours)
    out = {}
    for k, v in m.build_days(s, closure, today, hours).items():
        d = dt.date.fromisoformat(k)
        if today <= d <= today + dt.timedelta(days=days) and v.get("lines"):
            out[k] = {"kind": v.get("kind"), "of": v.get("of"), "lines": v["lines"], "big": v.get("big", 1)}
            more = [{"kind": m.get("kind"), "of": m.get("of"), "lines": m["lines"], "big": m.get("big", 1)}
                    for m in v.get("more", []) if m.get("lines")]
            if more:   # sign 1.17: the day's other notices, which take turns with the first (Luke, Dec 23)
                out[k]["more"] = more
    return out


def needs_commit(new, old):
    if not isinstance(old, dict):
        return True
    strip = lambda j: {k: v for k, v in j.items() if k not in ("generated", "_about")}
    return strip(new) != strip(old)


def build_notices(note):
    """The website's on/off notices from the hub's website-notices.json. Anything missing or not
    exactly true reads as off, so a broken note can never put a notice up by mistake."""
    note = note if isinstance(note, dict) and note.get("kind") == "website-notices" else {}
    return {"bulk_dumpster_closed": note.get("bulk_dumpster_closed") is True}


def _text(v, most):
    s = " ".join(str(v if isinstance(v, (str, int, float)) else "").split())
    s = "".join(ch for ch in s if ch.isprintable())
    return s[:most].strip()


def _link(v):
    """A homepage button's link: a page on this site (/...) or a full https:// address. Anything else
    (javascript:, mailto:, spaces, quotes) is refused, and the button is left out."""
    s = str(v or "").strip() if isinstance(v, str) else ""
    if not s or len(s) > 500 or any(ch.isspace() or ch in "\"'<>`\\" or not ch.isprintable() for ch in s):
        return None
    if s.startswith("/") and not s.startswith("//"):
        return s
    p = urllib.parse.urlsplit(s)
    return s if p.scheme == "https" and p.netloc and "@" not in p.netloc else None


def _date(v):
    try:
        return dt.date.fromisoformat(v).isoformat() if isinstance(v, str) and len(v) == 10 else None
    except ValueError:
        return None


def build_buttons(note):
    """The homepage buttons from the hub's homepage-buttons.json: the ones on the homepage row, in
    order, up to 4. A button without a title or a usable link is left out. Dated buttons keep their
    dates and "every year" flag; the website checks them on the day. No note yet: the Dec 26 buttons."""
    if not (isinstance(note, dict) and note.get("kind") == "homepage-buttons" and isinstance(note.get("buttons"), list)):
        return {"buttons": [dict(b) for b in DEFAULT_BUTTONS]}
    out = []
    for b in note["buttons"]:
        if not isinstance(b, dict) or b.get("show") is not True:
            continue
        title, link = _text(b.get("title"), TITLE_MAX), _link(b.get("link"))
        if not title or not link:
            continue
        one = {"title": title, "line": _text(b.get("line"), LINE_MAX), "link": link,
               "icon": b.get("icon") if b.get("icon") in BUTTON_ICONS else "info", "when": "always"}
        frm, until = _date(b.get("from")), _date(b.get("until"))
        if b.get("when") == "dates" and frm and until:
            one.update(when="dates", **{"from": frm, "until": until, "yearly": b.get("yearly") is True})
        out.append(one)
        if len(out) == MAX_BUTTONS:
            break
    return {"buttons": out}


# ---------------------------------------------------------------- SharePoint and GitHub

def graph_token():
    import requests
    r = requests.post(
        "https://login.microsoftonline.com/{}/oauth2/v2.0/token".format(os.environ["AZURE_TENANT_ID"]),
        data={"client_id": os.environ["AZURE_CLIENT_ID"], "client_secret": os.environ["AZURE_CLIENT_SECRET"],
              "grant_type": "client_credentials", "scope": "https://graph.microsoft.com/.default"},
        timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]


def read_notes(token):
    """(hours note, closure note, website notices note, homepage buttons note); None for a note that isn't there."""
    import requests
    h = {"Authorization": "Bearer " + token}
    r = requests.get("{}/sites/{}:{}:/drive".format(GRAPH, HOST, STATUS_SITE), headers=h, params={"$select": "id"}, timeout=60)
    r.raise_for_status()
    drive = r.json()["id"]
    out = []
    for name in (HOURS_NOTE, CLOSURE_NOTE, NOTICES_NOTE, BUTTONS_NOTE):
        url = "{}/drives/{}/root:/{}/{}:/content".format(GRAPH, drive, STATUS_FOLDER, urllib.parse.quote(name))
        r = requests.get(url, headers=h, timeout=60)
        if r.status_code == 404:
            out.append(None)
            continue
        r.raise_for_status()
        try:
            out.append(json.loads(r.content.decode("utf-8-sig")))
        except ValueError:
            print("{} isn't valid JSON; leaving it out".format(name), file=sys.stderr)
            out.append(None)
    return out


def main(argv):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, here)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-6))).date()   # Central (standard time is close enough for a date)
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo("America/Chicago")).date()
    except Exception:  # noqa: BLE001
        pass
    hours_note, closure_note, notices_note, buttons_note = read_notes(graph_token())
    body = build(hours_note, closure_note, today)
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    new = dict({"_about": "Town Hall hours for winchesterwi.com, from the Clerk Hub (public_hours.py). "
                          "Don't edit: change the hours in the Clerk Hub.",
                "generated": stamp}, **body)
    notices = dict({"_about": "On/off notices for winchesterwi.com, from the Clerk Hub's Website notices box "
                              "(public_hours.py). Don't edit: change them in the Clerk Hub.",
                    "generated": stamp}, **build_notices(notices_note))
    buttons = dict({"_about": "The quick-link buttons at the top of the winchesterwi.com homepage, from the Clerk Hub's "
                              "Homepage buttons screen (public_hours.py). Don't edit: change them in the Clerk Hub.",
                    "generated": stamp}, **build_buttons(buttons_note))
    if "--print" in argv:
        print(json.dumps(new, indent=1, ensure_ascii=False))
        print(json.dumps(notices, indent=1, ensure_ascii=False))
        print(json.dumps(buttons, indent=1, ensure_ascii=False))
        return 0
    batch = None
    for path, data, label in ((OUT_PATH, new, "hours"), (NOTICES_PATH, notices, "website notices"),
                              (BUTTONS_PATH, buttons, "homepage buttons")):
        try:
            with open(os.path.join(here, path), encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        if not needs_commit(data, old):
            print("Public {}: unchanged, not committed".format(label))
            continue
        if batch is None:
            from github_batch import GitHubBatch
            batch = GitHubBatch(os.environ.get("GITHUB_REPOSITORY", "winclerk/winclerk.github.io"), os.environ["GH_PAT"])
        batch.add(path, json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        print("Public {}: changed".format(label))
    if batch is None:
        return 0
    batch.flush("Public hours update [{}]".format(stamp))
    print("Public hours: {} changed day(s), {} Close office day(s); Bulk Dumpster closed: {}; {} homepage button(s)".format(
        len(body["changes"]), len(body["closed"]), notices["bulk_dumpster_closed"], len(buttons["buttons"])))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
