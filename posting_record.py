"""
posting_record.py - fills in the Window Sign Posting Record (the Town's open-meetings
compliance record) automatically. Nobody types in it.

Where the record lives (internal, never published):
  Records Archive > Documents > Internal Only > Window Sign Posting Record
    Window Sign Posting Record.xlsx   the workbook (Posting Log, Monthly Summary,
                                      Affidavit of Posting, Settings, hidden Sign Outages)
    Posted Copies/                    the exact file as it was posted (and any revision)
    posting-record-state.json         this script's memory between runs

What it records, and where each time comes from:
  * Posted: Website       the portal sync commit that first put the agenda/notice in
                          data.json (git history of data.json in this repo). The public
                          site updates about a minute after that commit.
  * Posted: Window Sign   the first minute a window sign actually showed it while working
                          (each sign's posting log, in its ClerkHubStatus check-in report).
  * Taken Down            the minute the last sign took it off the window (12:01 AM the
                          day after, or sooner if it was pulled from SharePoint).
  * Last Revised          SharePoint's "modified" time, if the file changed after posting.
  * Meeting time/place    Town Board: the portal data. Other boards: read from the agenda.
  * Sign Outages          Healthchecks.io down/up history for the sign check(s), hidden.

Runs right after every portal sync, plus an hourly backup timer
(.github/workflows/posting_record.yml). Safe to run any number of times: every run
rebuilds the same rows from posting-record-state.json, and the workbook is only
saved when a value actually changed. If the workbook is open and locked, or someone
saved it at the same moment, it tries again next run.

Emails luke@winchester.wi.gov (once per agenda) when:
  * an agenda went up in both places less than 24 hours before the meeting, or
  * a meeting is less than 26 hours away and its agenda is up in only one place.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (Winchester Sync app),
     HC_API_KEY (Healthchecks.io read-write key; optional - no outage log without it),
     HC_SIGN_CHECKS (optional: comma-separated check names or UUIDs of the window sign
     checks; default = every check whose name or tags contain "sign"),
     DRY_RUN=1 (read everything and print what would change, write nothing),
     NO_EMAIL=1 (never send alert emails).
"""

import base64
import datetime as dt
import html as htmllib
import io
import json
import os
import re
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
HOST = "townofwinchester54557.sharepoint.com"
RECORD_SITE = "/sites/RecordsArchive"
RECORD_FOLDER = "Internal Only/Window Sign Posting Record"
BOOK = "Window Sign Posting Record.xlsx"
COPIES = "Posted Copies"
STATE_FILE = "posting-record-state.json"
STATUS_SITE = "/sites/SystemStatus"
STATUS_FOLDER = "ClerkHubStatus"
HC_API = "https://healthchecks.io/api/v3"
ALERT_TO = "luke@winchester.wi.gov"
SEND_FROM = "luke@winchester.wi.gov"
CENTRAL = ZoneInfo("America/Chicago")
TIMEOUT = 45
DATA_JSON = "data.json"

TAKE_DOWN_DELAY = dt.timedelta(minutes=1)     # postings come down at 12:01 AM the day after
REVISION_GRACE = dt.timedelta(minutes=10)     # edits this soon after posting are not "revisions"
SHORT_NOTICE_H = 24
MISSING_PLACE_WINDOW_H = 26
FINAL_AFTER_DAYS = 3                          # stop checking a record this long after its date
FORGET_AFTER_DAYS = 400                       # drop finished records from the state file

# Same usual meeting places the window sign uses (sign_update.py "organizations")
USUAL_PLACE = {
    "Town Board": "Winchester Town Hall",
    "Planning Commission": "Winchester Town Hall",
    "Fire & Rescue": "Winchester Town Hall",
    "Winchester Town Lakes Committee (WTLC)": "Winchester Public Library Community Room",
}

# Posting Log columns (must match the workbook; formulas live in K, L, M, P, T, U, V)
LOG_COLS = {"id": "A", "body": "B", "title": "C", "type": "D", "date": "E", "time": "F",
            "location": "G", "filename": "H", "sign": "I", "web": "J", "down": "N",
            "revised": "O", "pages": "Q", "copy": "R", "notes": "S"}
LOG_FORMULA_COLS = ("K", "L", "M", "P", "T", "U", "V")
OUT_COLS = {"sign": "A", "down": "B", "up": "C", "reason": "F", "postings": "G", "alert": "H"}
OUT_FORMULA_COLS = ("D", "E")

DRY = os.environ.get("DRY_RUN", "").strip() not in ("", "0", "false")
NO_EMAIL = os.environ.get("NO_EMAIL", "").strip() not in ("", "0", "false")


def log(msg):
    print(msg, flush=True)


def now_local():
    return dt.datetime.now(CENTRAL)


def iso(t):
    return t.isoformat(timespec="seconds") if t else None


def parse_ts(s):
    """ISO string (any offset, or Z) -> aware Central datetime, or None."""
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=CENTRAL)
    return t.astimezone(CENTRAL)


def short_error(e):
    if isinstance(e, requests.HTTPError) and e.response is not None:
        try:
            j = e.response.json()
            m = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else j.get("error")
        except ValueError:
            m = e.response.text[:150]
        return f"HTTP {e.response.status_code}: {str(m)[:150]}"
    return f"{type(e).__name__}: {str(e)[:200]}"


# ------------------------------------------------------------------ Microsoft Graph

class Graph:
    def __init__(self, token=None, session=None):
        self.s = session or requests.Session()
        self.token = token or self._token()

    def _token(self):
        t, c, s = (os.environ.get(k, "") for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"))
        if not all([t, c, s]):
            raise RuntimeError("missing AZURE_* secrets")
        r = self.s.post(f"https://login.microsoftonline.com/{t}/oauth2/v2.0/token",
                        data={"client_id": c, "client_secret": s, "grant_type": "client_credentials",
                              "scope": "https://graph.microsoft.com/.default"}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()["access_token"]

    def req(self, method, path, ok404=False, **kw):
        url = path if path.startswith("http") else GRAPH + path
        h = dict(kw.pop("headers", {}) or {})
        h["Authorization"] = f"Bearer {self.token}"
        for attempt in range(3):
            r = self.s.request(method, url, headers=h, timeout=kw.pop("timeout", TIMEOUT), **kw)
            if r.status_code in (429, 503, 504) and attempt < 2:
                time.sleep(min(30, int(r.headers.get("Retry-After", "5") or 5)))
                continue
            break
        if ok404 and r.status_code == 404:
            return None
        r.raise_for_status()
        return r

    def json(self, path, **kw):
        r = self.req("GET", path, **kw)
        return None if r is None else r.json()


def q(path):
    return requests.utils.quote(path)


def drive_of(g, site):
    return g.json(f"/sites/{HOST}:{site}:/drive", params={"$select": "id"})["id"]


def get_file(g, drive, path):
    """(bytes, eTag) or (None, None) if it doesn't exist."""
    meta = g.json(f"/drives/{drive}/root:/{q(path)}", ok404=True, params={"$select": "id,eTag"})
    if not meta:
        return None, None
    r = g.req("GET", f"/drives/{drive}/items/{meta['id']}/content")
    return r.content, meta.get("eTag")


def put_file(g, drive, path, content, ctype="application/octet-stream", etag=None):
    h = {"Content-Type": ctype}
    if etag:
        h["If-Match"] = etag
    return g.req("PUT", f"/drives/{drive}/root:/{q(path)}:/content", data=content, headers=h).json()


def resolve_share(g, url):
    """A data.json sharing link -> the SharePoint file's metadata."""
    enc = "u!" + base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")
    return g.json(f"/shares/{enc}/driveItem",
                  params={"$select": "id,name,lastModifiedDateTime,parentReference,file,webUrl"})


def download_pdf(g, item):
    """The file as PDF bytes (Word files converted by SharePoint)."""
    drive = item["parentReference"]["driveId"]
    name = str(item.get("name", "")).lower()
    params = None if name.endswith(".pdf") else {"format": "pdf"}
    return g.req("GET", f"/drives/{drive}/items/{item['id']}/content", params=params, timeout=120).content


def send_mail(g, subject, html):
    payload = {"message": {"subject": subject, "body": {"contentType": "HTML", "content": html},
                           "toRecipients": [{"emailAddress": {"address": ALERT_TO}}]},
               "saveToSentItems": True}
    g.req("POST", f"/users/{SEND_FROM}/sendMail", json=payload, headers={"Content-Type": "application/json"})


# ------------------------------------------------------------------ what should be posted (data.json)

DATE_SUFFIX = re.compile(r"\s+[-–—]\s+[A-Za-z]+\.? \d{1,2},? \d{4}\s*$")


def _clean_title(t):
    return DATE_SUFFIX.sub("", str(t or "")).strip()


def _no_agenda_word(label, fallback):
    t = re.sub(r"\bagenda\b", "", str(label or ""), flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" -–—")
    return t or fallback


def _iter_docs(lib):
    for d in lib.get("documents", []) or []:
        yield d
    for sub in lib.get("subfolders", []) or []:
        yield from _iter_docs(sub)


def _is_agenda(d):
    return str(d.get("filename", "")).lower().startswith("agenda") and not d.get("draft")


def _type_for(kind, filename):
    if kind == "notice":
        return "Notice"
    return "Amended Agenda" if re.search(r"amend", filename, re.I) else "Agenda"


def postings_from_data(data):
    """Every agenda and notice the portal lists that the window sign rules would post.
    Returns {filename: {...}}. Same choices as the sign (sign_update.py), without the date filter."""
    out = {}

    def add(fn, rec):
        if fn and fn not in out:
            out[fn] = rec

    for m in data.get("meetings", []) or []:
        agendas = [d for d in (m.get("documents") or []) if _is_agenda(d) and d.get("url")]
        base = _clean_title(m.get("title")) or "Town Board Meeting"
        for d in agendas:
            title = base
            if len(agendas) > 1:
                part = re.search(r"\(([^)]*)\)\s*$", str(d.get("label", "")))
                title = f"{base} ({part.group(1)})" if part else _no_agenda_word(d.get("label"), base)
            fn = d.get("filename", "")
            add(fn, {"kind": "agenda", "type": _type_for("agenda", fn), "body": "Town Board", "title": title,
                     "date": str(m.get("date") or d.get("date") or "")[:10], "time": m.get("time") or "",
                     "location": m.get("location") or USUAL_PLACE["Town Board"], "url": d["url"],
                     "time_from": "portal"})
    site = (data.get("sites") or {}).get("boardsCommissions") or {}
    for lib in site.get("libraries", []) or []:
        group = lib.get("name") or "Committee"
        for d in _iter_docs(lib):
            if not _is_agenda(d) or not d.get("url") or not d.get("date"):
                continue
            fn = d.get("filename", "")
            add(fn, {"kind": "agenda", "type": _type_for("agenda", fn), "body": group,
                     "title": _no_agenda_word(d.get("label"), group), "date": str(d["date"])[:10],
                     "time": "", "location": USUAL_PLACE.get(group, ""), "url": d["url"], "time_from": ""})
    for site_key, lib_name, body in (("governance", "Notices", "Public Notice"),
                                     ("elections", "Election Notices", "Election Notice")):
        s = (data.get("sites") or {}).get(site_key) or {}
        for lib in s.get("libraries", []) or []:
            if str(lib.get("name", "")).strip().lower() != lib_name.lower():
                continue
            for d in _iter_docs(lib):
                fn = str(d.get("filename", ""))
                if not d.get("url") or d.get("draft") or not d.get("date"):
                    continue
                if site_key == "elections" and not fn.lower().startswith("notice"):
                    continue   # election library also holds communications and sample ballots
                add(fn, {"kind": "notice", "type": "Notice", "body": body,
                         "title": str(d.get("label") or fn).strip(), "date": str(d["date"])[:10],
                         "time": "", "location": "", "url": d["url"], "time_from": ""})
    return out


def git_first_seen(filename, repo="."):
    """When the portal first published this file: the oldest data.json commit that
    added its name. None if it isn't in the history we have."""
    try:
        out = subprocess.run(["git", "log", "--format=%cI", "-S" + filename, "--", DATA_JSON],
                             cwd=repo, capture_output=True, text=True, timeout=120).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_ts(out[-1]) if out else None


def git_head_time(repo="."):
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", DATA_JSON],
                             cwd=repo, capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_ts(out)


# ------------------------------------------------------------------ reading agendas

WEEKDAY = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
         r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
PLACE_WORD = (r"(?:Town\s+Hall|Village\s+Hall|Community\s+(?:Room|Building|Center|Centre)|Library|"
              r"Fire\s+(?:Station|Hall|House)|Town\s+(?:Garage|Shop)|Pavilion|Civic\s+Center|"
              r"Courthouse|Conference\s+Room|Meeting\s+Room|Lodge|Church)")
TIME_RE = re.compile(r"(?i)\b(\d{1,2})(?::(\d{2}))?\s*(a\.?\s?m\.?|p\.?\s?m\.?)(?![a-z])")


def agenda_head(text):
    t = re.sub(r"[\t ]", " ", str(text or "").replace("\r", ""))
    return re.split(r"(?im)^\s*(?:1\s*\.\s|a quorum\b|call to order\b|roll call\b)", t, maxsplit=1)[0][:1500]


def find_time(text):
    """Start time from the top of an agenda: '6:00 PM', '9 a.m.', 'noon'. '' if none."""
    head = agenda_head(text)
    m = TIME_RE.search(head)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 12 and mi < 60:
            return f"{h}:{mi:02d} {'PM' if m.group(3).lower().startswith('p') else 'AM'}"
    if re.search(r"(?i)\bnoon\b", head):
        return "12:00 PM"
    return ""


def find_location(text):
    """Same reader the window sign uses (sign_update.py find_location)."""
    head = agenda_head(text)
    m = re.search(r"(?i)\blocation\s*:\s*([^\n]+)", head)
    if m:
        return _tidy(re.split(r"\s{2,}| \| ", m.group(1).strip())[0])
    h = re.sub(r"(?i)\bdate\s*&\s*time\s*:", "\n", head)
    h = re.sub(WEEKDAY + r",?", "\n", h)
    h = re.sub(r"(?i)\b" + MONTH + r"\s+\d{1,2}\s*(?:st|nd|rd|th)?\s*,?\s*\d{4},?", "\n", h)
    h = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", "\n", h)
    h = re.sub(r"(?i)\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)(?![a-z])", "\n", h)
    h = re.sub(r"\s[-–—]\s", "\n", h)
    pat = (r"((?:[A-Z][\w.'&-]*\x20){0,4}" + PLACE_WORD +
           r"(?:\x20[A-Z][\w'-]*){0,2}(?:\x20?\([^)\n]{1,40}\))?(?:\x20or\x20Zoom)?)")
    for line in h.split("\n"):
        for mm in re.finditer(pat, line):
            place = mm.group(1)
            if re.search(r"(?i)\b(?:board|committee|commission|education|district|meeting|agenda|minutes)\b", place):
                continue
            return _tidy(place)
    return ""


def _tidy(s):
    return re.sub(r"\s+", " ", str(s or "")).strip(" ,;:-|–—")[:80]


def pdf_info(pdf):
    """(pages, text of the first two pages)."""
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(pdf))
    text = ""
    for p in r.pages[:2]:
        try:
            text += (p.extract_text() or "") + "\n"
        except Exception:  # noqa: BLE001
            pass
    return len(r.pages), text


def parse_clock(s):
    m = TIME_RE.search(str(s or ""))
    if not m:
        return None
    h, mi = int(m.group(1)) % 12, int(m.group(2) or 0)
    if m.group(3).lower().startswith("p"):
        h += 12
    return dt.time(h, mi)


# ------------------------------------------------------------------ window signs

def sign_reports(g):
    """Every sign's latest check-in report (ClerkHubStatus folder)."""
    drive = drive_of(g, STATUS_SITE)
    kids = g.json(f"/drives/{drive}/root:/{q(STATUS_FOLDER)}:/children", params={"$select": "name,id", "$top": "200"})
    reports = {}
    for k in (kids or {}).get("value", []):
        name = k.get("name", "")
        if not name.startswith("winchester-status-sign-") or not name.endswith(".json"):
            continue
        try:
            data = g.req("GET", f"/drives/{drive}/items/{k['id']}/content").json()
        except (ValueError, requests.RequestException) as e:
            log(f"  Couldn't read {name}: {short_error(e)}")
            continue
        if isinstance(data, dict):
            reports[name[len("winchester-status-sign-"):-5]] = data
    return reports


def merge_sign_logs(reports):
    """{filename: {first, removed, active, already, location, time, signs}} across all signs.
    Posted = the earliest sign; taken down = when the last sign took it off."""
    out = {}
    for sign, rep in reports.items():
        pl = rep.get("postings_log") if isinstance(rep, dict) else None
        if not isinstance(pl, dict):
            continue
        for fn, e in (pl.get("items") or {}).items():
            if not isinstance(e, dict):
                continue
            first = parse_ts(e.get("first_shown"))
            if not first:
                continue
            o = out.setdefault(fn, {"first": None, "removed": [], "active": False, "already": False,
                                    "location": "", "time": "", "signs": []})
            if o["first"] is None or first < o["first"]:
                o["first"] = first
                o["already"] = bool(e.get("already_showing"))
            rem = parse_ts(e.get("removed"))
            if rem:
                o["removed"].append(rem)
            else:
                o["active"] = True
            o["location"] = o["location"] or str(e.get("location") or "")
            o["time"] = o["time"] or str(e.get("time") or "")
            o["signs"].append(sign)
    for o in out.values():
        o["down"] = None if o["active"] or not o["removed"] else max(o["removed"])
    return out


# ------------------------------------------------------------------ Healthchecks.io (sign outages)

def hc_outages(key, since, match=""):
    """[(check_name, down, up_or_None, reason)] for the window sign check(s)."""
    h = {"X-Api-Key": key}
    r = requests.get(f"{HC_API}/checks/", headers=h, timeout=TIMEOUT)
    r.raise_for_status()
    wanted = [w.strip().lower() for w in match.split(",") if w.strip()]
    checks = []
    for c in r.json().get("checks", []):
        name = str(c.get("name") or "")
        tags = str(c.get("tags") or "").lower()
        uuid = c.get("uuid") or ""
        if wanted:
            if not any(w == uuid.lower() or w in name.lower() for w in wanted):
                continue
        elif "kiosk" in tags or not ("sign" in name.lower() or "sign" in tags.split()):
            continue
        if uuid:
            checks.append((uuid, name or "Window sign"))
    out = []
    for uuid, name in checks:
        fr = requests.get(f"{HC_API}/checks/{uuid}/flips/", headers=h,
                          params={"start": int(since.timestamp())}, timeout=TIMEOUT)
        fr.raise_for_status()
        flips = fr.json()
        flips = flips.get("flips", []) if isinstance(flips, dict) else flips
        flips = sorted(((parse_ts(f.get("timestamp")), int(f.get("up", 1))) for f in flips if f.get("timestamp")),
                       key=lambda x: x[0])
        pings = None
        for i, (t, up) in enumerate(flips):
            if up:
                continue
            back = next((t2 for t2, up2 in flips[i + 1:] if up2), None)
            if pings is None:
                try:
                    pr = requests.get(f"{HC_API}/checks/{uuid}/pings/", headers=h, timeout=TIMEOUT)
                    pr.raise_for_status()
                    pings = pr.json().get("pings", [])
                except requests.RequestException:
                    pings = []
            out.append((name, t, back, _outage_reason(h, uuid, pings, t)))
    return out


def _outage_reason(h, uuid, pings, down):
    fails = [p for p in pings if p.get("type") == "fail" and parse_ts(p.get("date"))
             and down - dt.timedelta(minutes=10) <= parse_ts(p["date"]) <= down + dt.timedelta(minutes=2)]
    if not fails:
        return "Stopped checking in (power, Wi-Fi or the Pi was off)"
    p = fails[-1]
    try:
        url = p.get("body_url") or f"{HC_API}/checks/{uuid}/pings/{p.get('n')}/body"
        br = requests.get(url, headers=h, timeout=TIMEOUT)
        if br.ok and br.text.strip():
            return br.text.strip()[:300]
    except requests.RequestException:
        pass
    return "The sign reported a problem"


# ------------------------------------------------------------------ the run

def _today():
    override = os.environ.get("RECORD_TODAY")       # tests only
    return dt.date.fromisoformat(override) if override else (now_local() - TAKE_DOWN_DELAY).date()


def _record_id(fn, used):
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", fn)
    rid, n = stem, 2
    while rid in used and used[rid] != fn:
        rid, n = f"{stem}-{n}", n + 1
    return rid


def update_records(g, state, data, signs, now, repo="."):
    """Bring every record in state up to date. Returns list of change notes."""
    recs = state.setdefault("records", {})
    used = {r["id"]: fn for fn, r in recs.items()}
    today = _today()
    posted_now = postings_from_data(data)
    head = git_head_time(repo) or now
    changes = []

    # new records: anything current on the portal or on a window sign
    for fn, p in posted_now.items():
        if fn in recs or str(p["date"]) < today.isoformat():
            continue
        rid = _record_id(fn, used)
        used[rid] = fn
        recs[fn] = {"id": rid, "filename": fn, "kind": p["kind"], "type": p["type"], "body": p["body"],
                    "title": p["title"], "date": p["date"], "time": p["time"], "location": p["location"],
                    "url": p["url"], "time_from": p["time_from"], "notes": [], "created": iso(now)}
        changes.append(f"new: {rid}")
    for fn, s in signs.items():
        if fn in recs:
            continue
        rid = _record_id(fn, used)
        used[rid] = fn
        recs[fn] = {"id": rid, "filename": fn, "kind": "agenda" if fn.lower().startswith("agenda") else "notice",
                    "type": _type_for("notice" if not fn.lower().startswith("agenda") else "agenda", fn),
                    "body": "", "title": re.sub(r"\.[^.]+$", "", fn), "date": "", "time": s.get("time", ""),
                    "location": s.get("location", ""), "url": "", "time_from": "", "created": iso(now),
                    "notes": ["Shown on the window sign but not found on the records portal"]}
        changes.append(f"new (sign only): {rid}")

    for fn, r in recs.items():
        if r.get("final"):
            continue
        p = posted_now.get(fn)
        notes = r.setdefault("notes", [])
        if p:
            for k in ("body", "title", "date", "url", "type"):
                if p.get(k) and p[k] != r.get(k):
                    r[k] = p[k]
            if p.get("time_from") == "portal" and p.get("time"):
                r["time"], r["time_from"] = p["time"], "portal"
            if p.get("time_from") == "portal" and p.get("location"):
                r["location"] = p["location"]
            if r.get("web_removed"):
                r.pop("web_removed", None)
        # Posted: Website
        if p and not r.get("web"):
            first = git_first_seen(fn, repo)
            if first:
                r["web"] = iso(first)
            else:
                r["web"] = iso(head)
                _note(notes, "Website time is when record keeping started; it was already on the records portal")
            changes.append(f"website time: {r['id']}")
        if not p and r.get("web") and not r.get("web_removed"):
            r["web_removed"] = iso(head)
            _note(notes, f"Removed from the records portal {_fmt(head)}")
            changes.append(f"left website: {r['id']}")
        # Posted: Window Sign / Taken Down
        s = signs.get(fn)
        if s:
            first = s["first"]
            if first and (not r.get("sign") or first < parse_ts(r["sign"])):
                r["sign"] = iso(first)
                if s.get("already"):
                    _note(notes, "Window time is when the sign's posting log started; it was already on the window")
                changes.append(f"window time: {r['id']}")
            down = s["down"]
            if iso(down) != r.get("down"):
                r["down"] = iso(down)
                changes.append(f"taken down: {r['id']}" if down else f"back up: {r['id']}")
            if r.get("time_from") != "portal":
                if s.get("location") and not r.get("location_from_doc"):
                    r["location"] = s["location"]
        # SharePoint file: posted copy, revisions, pages, meeting time/place from the agenda
        if r.get("url") and (p or not r.get("copy")):
            try:
                _check_file(g, state, r, now, changes)
            except Exception as e:  # noqa: BLE001 - try again next run
                log(f"  {r['id']}: couldn't read the file in SharePoint ({short_error(e)}); will try again")
        # finished?
        d = _date(r.get("date"))
        if d and (today - d).days >= FINAL_AFTER_DAYS and (r.get("down") or not s or (today - d).days >= 10):
            r["final"] = True
            if r.get("sign") and not r.get("down"):
                _note(notes, "Taken-down time wasn't reported by the window sign")
    # forget very old finished records (they stay in the workbook)
    for fn in [fn for fn, r in recs.items() if r.get("final") and _date(r.get("date"))
               and (today - _date(r["date"])).days > FORGET_AFTER_DAYS]:
        recs.pop(fn, None)
    return changes


def _check_file(g, state, r, now, changes):
    item = resolve_share(g, r["url"])
    modified = parse_ts(item.get("lastModifiedDateTime"))
    web = parse_ts(r.get("web"))
    need_copy = not r.get("copy")
    revised = bool(r.get("copy") and modified and web and modified > web + REVISION_GRACE
                   and iso(modified) != r.get("revised") and iso(modified) != r.get("copy_of"))
    if not need_copy and not revised and r.get("pages"):
        return
    pdf = download_pdf(g, item)
    try:
        pages, text = pdf_info(pdf)
    except Exception:  # noqa: BLE001
        pages, text = None, ""
    r["pages"] = pages
    if r["kind"] == "agenda" and r.get("time_from") != "portal":
        t = find_time(text)
        if t:
            r["time"], r["time_from"] = t, "agenda"
        elif not r.get("time"):
            _note(r["notes"], "Meeting time not found on the agenda")
        loc = find_location(text)
        if loc:
            r["location"], r["location_from_doc"] = loc, True
    if need_copy or revised:
        stamp = (modified or now).astimezone(CENTRAL).strftime("%Y-%m-%d %H%M")
        label = "revised" if revised else "as posted"
        name = f"{r['id']} - {label} {stamp}.pdf"
        if not DRY:
            rd = state["_record_drive"]
            res = put_file(g, rd, f"{RECORD_FOLDER}/{COPIES}/{name}", pdf, "application/pdf")
            r["copy_url"] = res.get("webUrl", "")
        r["copy"] = name
        r["copy_of"] = iso(modified)
        changes.append(f"{label} copy: {r['id']}")
        if revised:
            r["revised"] = iso(modified)
            changes.append(f"revised: {r['id']}")


def _note(notes, text):
    if text not in notes:
        notes.append(text)


def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _fmt(t):
    return t.astimezone(CENTRAL).strftime("%-m/%-d/%Y %-I:%M %p") if t else ""


def meeting_start(r):
    d, t = _date(r.get("date")), parse_clock(r.get("time"))
    if not d:
        return None
    return dt.datetime.combine(d, t or dt.time(0, 0), CENTRAL), bool(t)


def update_outages(state, now):
    key = os.environ.get("HC_API_KEY", "").strip()
    if not key:
        return []
    outs = state.setdefault("outages", {})
    since = now - dt.timedelta(days=30)
    try:
        found = hc_outages(key, since, os.environ.get("HC_SIGN_CHECKS", ""))
    except Exception as e:  # noqa: BLE001
        log(f"  Healthchecks.io not read ({short_error(e)}); outage log will catch up next run")
        return []
    changes = []
    recs = state.get("records", {})
    for name, down, up, reason in found:
        k = f"{name}|{iso(down)}"
        o = outs.get(k)
        if o is None:
            showing = []
            for r in recs.values():
                s, e = parse_ts(r.get("sign")), parse_ts(r.get("down"))
                if s and s <= down and (e is None or e > down):
                    showing.append(r.get("title") or r["id"])
            outs[k] = o = {"sign": name, "down": iso(down), "up": iso(up), "reason": reason,
                           "postings": "; ".join(showing), "alert": iso(down)}
            changes.append(f"outage: {name} {_fmt(down)}")
        elif o.get("up") != iso(up):
            o["up"] = iso(up)
            changes.append(f"outage ended: {name} {_fmt(down)}")
    return changes


# ------------------------------------------------------------------ the workbook

def _naive(s):
    t = parse_ts(s)
    return t.replace(tzinfo=None) if t else None


def record_cells(r):
    start = meeting_start(r)
    return {
        "id": r["id"], "body": r.get("body") or None, "title": r.get("title") or None, "type": r.get("type"),
        "date": dt.datetime.combine(_date(r["date"]), dt.time(0)) if _date(r.get("date")) else None,
        "time": parse_clock(r.get("time")) if start and start[1] else None,
        "location": r.get("location") or None, "filename": r.get("filename"),
        "sign": _naive(r.get("sign")), "web": _naive(r.get("web")), "down": _naive(r.get("down")),
        "revised": _naive(r.get("revised")), "pages": r.get("pages"), "copy": r.get("copy") or None,
        "notes": "; ".join(r.get("notes") or []) or None,
    }


def _same(a, b):
    if isinstance(a, dt.time) and isinstance(b, dt.datetime):
        b = b.time()
    if isinstance(a, dt.datetime) and isinstance(b, dt.datetime):
        return abs((a - b).total_seconds()) < 1
    return (a if a not in ("",) else None) == (b if b not in ("",) else None)


def _ensure_formulas(ws, row, cols, template_row):
    from openpyxl.formula.translate import Translator
    for c in cols:
        if ws[f"{c}{row}"].value is None and isinstance(ws[f"{c}{template_row}"].value, str):
            ws[f"{c}{row}"] = Translator(ws[f"{c}{template_row}"].value, origin=f"{c}{template_row}").translate_formula(f"{c}{row}")
            ws[f"{c}{row}"].number_format = ws[f"{c}{template_row}"].number_format
            ws[f"{c}{row}"]._style = ws[f"{c}{template_row}"]._style


def _row_for(ws, key_col, key, start=2):
    first_empty = None
    for r in range(start, ws.max_row + 2):
        v = ws[f"{key_col}{r}"].value
        if v == key:
            return r
        if v in (None, "") and first_empty is None:
            first_empty = r
            break
    return first_empty or ws.max_row + 1


def write_workbook(book_bytes, state):
    """Apply state to the workbook. Returns (new_bytes or None if nothing changed, n_changed_cells)."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(book_bytes))
    lg, so = wb["Posting Log"], wb["Sign Outages"]
    changed = 0
    recs = sorted(state.get("records", {}).values(), key=lambda r: (r.get("created") or "", r["id"]))
    for r in recs:
        row = _row_for(lg, "A", r["id"])
        _ensure_formulas(lg, row, LOG_FORMULA_COLS, 2)
        for key, val in record_cells(r).items():
            cell = lg[f"{LOG_COLS[key]}{row}"]
            if not _same(val, cell.value):
                cell.value = val
                changed += 1
            if row > 2 and cell.number_format == "General" and lg[f"{LOG_COLS[key]}2"].number_format != "General":
                cell._style = lg[f"{LOG_COLS[key]}2"]._style
        link = lg[f"R{row}"]
        if r.get("copy_url") and (not link.hyperlink or link.hyperlink.target != r["copy_url"]):
            link.hyperlink = r["copy_url"]
            changed += 1
    for k, o in sorted(state.get("outages", {}).items(), key=lambda kv: kv[1]["down"]):
        row = None
        for rr in range(2, so.max_row + 2):
            a, b = so[f"A{rr}"].value, so[f"B{rr}"].value
            if a == o["sign"] and isinstance(b, dt.datetime) and _same(b, _naive(o["down"])):
                row = rr
                break
            if a in (None, "") and b in (None, ""):
                row = rr
                break
        row = row or so.max_row + 1
        _ensure_formulas(so, row, OUT_FORMULA_COLS, 2)
        vals = {"sign": o["sign"], "down": _naive(o["down"]), "up": _naive(o.get("up")),
                "reason": o.get("reason"), "postings": o.get("postings") or None, "alert": _naive(o.get("alert"))}
        for key, val in vals.items():
            cell = so[f"{OUT_COLS[key]}{row}"]
            if not _same(val, cell.value):
                cell.value = val
                changed += 1
    if not changed:
        return None, 0
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), changed


# ------------------------------------------------------------------ alerts

def alerts_due(state, now):
    """[(key, subject, html)] for alerts not sent yet."""
    out = []
    for r in state.get("records", {}).values():
        if r.get("kind") != "agenda" or r.get("final"):
            continue
        ms = meeting_start(r)
        if not ms:
            continue
        start, known = ms
        sent = r.setdefault("alerted", [])
        web, sign = parse_ts(r.get("web")), parse_ts(r.get("sign"))
        name = f"{r.get('body') or ''} - {r.get('title') or r['id']}".strip(" -")
        hname = htmllib.escape(name)
        when = start.strftime("%A, %B %-d, %Y") + (start.strftime(" at %-I:%M %p") if known else "")
        if web and sign and "short" not in sent and known:
            both = max(web, sign)
            hours = (start - both).total_seconds() / 3600
            if hours < SHORT_NOTICE_H and now - both < dt.timedelta(days=3):
                out.append((r, "short", f"Agenda posted with {hours:.1f} hours' notice: {name}",
                            f"<p>The agenda for <b>{hname}</b> ({when}) was up in both places at "
                            f"{_fmt(both)}, <b>{hours:.1f} hours</b> before the meeting.</p>"
                            f"<p>Wis. Stat. 19.84(3) requires 24 hours unless there is good cause, and never "
                            f"less than 2 hours. If there was good cause, note it in the minutes.</p>"))
        if "missing" not in sent and now < start <= now + dt.timedelta(hours=MISSING_PLACE_WINDOW_H) and bool(web) != bool(sign):
            where, missing = ("the records portal", "the Town Hall window sign") if web else ("the window sign", "the records portal")
            out.append((r, "missing", f"Agenda not on {missing}: {name}",
                        f"<p>The agenda for <b>{hname}</b> ({when}) is on {where} but not on <b>{missing}</b>.</p>"
                        f"<p>Open-meetings notice needs both. Check the {missing}.</p>"))
    return out


# ------------------------------------------------------------------ main

def main():
    now = now_local()
    log(f"Posting record run {now:%Y-%m-%d %I:%M %p}{' (dry run - nothing is saved)' if DRY else ''}")
    g = Graph()
    rdrive = drive_of(g, RECORD_SITE)
    raw, _ = get_file(g, rdrive, f"{RECORD_FOLDER}/{STATE_FILE}")
    try:
        state = json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        log("  State file unreadable; starting it again (the workbook rows are kept)")
        state = {}
    state.setdefault("records", {})
    state["_record_drive"] = rdrive
    with open(DATA_JSON, encoding="utf-8") as f:
        data = json.load(f)
    try:
        signs = merge_sign_logs(sign_reports(g))
    except Exception as e:  # noqa: BLE001
        log(f"  Window sign reports not read ({short_error(e)}); window times will catch up next run")
        signs = {}
    changes = update_records(g, state, data, signs, now)
    changes += update_outages(state, now)
    for c in changes:
        log("  " + c)

    book, etag = get_file(g, rdrive, f"{RECORD_FOLDER}/{BOOK}")
    if book is None:
        log(f"!! {BOOK} is missing from Records Archive > {RECORD_FOLDER}. Put it back (see the README there).")
        return 1
    new_book, n = write_workbook(book, state)
    saved_book = True
    if new_book and not DRY:
        try:
            put_file(g, rdrive, f"{RECORD_FOLDER}/{BOOK}", new_book,
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", etag=etag)
            log(f"  Workbook saved ({n} cell(s) changed).")
        except requests.HTTPError as e:
            saved_book = False
            code = e.response.status_code if e.response is not None else 0
            why = "open and locked" if code == 423 else "changed by someone at the same moment" if code == 412 else short_error(e)
            log(f"  Workbook not saved this time ({why}); it will be updated next run.")
    elif new_book:
        log(f"  Would change {n} cell(s) in the workbook.")
    else:
        log("  Workbook already up to date.")

    for r, kind, subject, html in alerts_due(state, now):
        if DRY or NO_EMAIL:
            log(f"  Would email: {subject}")
            continue
        try:
            send_mail(g, subject, html + f"<p style='color:#666'>Window Sign Posting Record, Records Archive &gt; "
                                         f"{RECORD_FOLDER}. Sent once per agenda.</p>")
            r.setdefault("alerted", []).append(kind)
            log(f"  Emailed: {subject}")
        except Exception as e:  # noqa: BLE001
            log(f"  Email not sent ({short_error(e)}); will try again next run")

    state.pop("_record_drive", None)
    state["updated"] = iso(now)
    state["workbook_saved"] = saved_book
    if not DRY:
        put_file(g, rdrive, f"{RECORD_FOLDER}/{STATE_FILE}",
                 json.dumps(state, indent=1, ensure_ascii=False).encode("utf-8"), "application/json")
    log("Done.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        log(f"!! Posting record run failed: {short_error(e)}")
        sys.exit(1)
