"""
clerks_report.py: the Clerk Hub's "Clerk's report" (Agenda tab). No Claude, no API credits.

Luke, Jan 2, 2027: the Clerk Hub "should have a button to generate the Clerk's report ... it should a) pull
information from between the last regular meeting date and the current meeting the notes are being prepped for,
not just a random month; b) provide a licensing/permitting report based on what's been received or approved in
the hub; c) include website updates ...; d) include any other projects we've worked on", and "It should also
factor in what the last clerk report said so it doesn't duplicate any info". He picked (Jan 2): a review list in
the Hub before the Word draft; website and project lines from GitHub plus a box in the Hub; his calendar's
meetings and trainings as a checklist with a Skip all button; and a "Smooth the wording" button that never runs
by itself.

TWO JOBS, every run:

1. THE REVIEW LIST ("Clerks report view.json" in System Status > Agenda Distribution)
   - The meeting being prepped is the next Regular Town Board Meeting in the portal's data.json (today or later).
     The report covers the day after the regular meeting before it, through the prepped meeting's date.
   - Lines, each with a stable id, in the report's sections:
       Meetings & Agendas     meetings held and notices posted in that window (data.json)
       Licenses & Permits     License Register.xlsx and Dog License Register.xlsx (received and issued, by license),
                              the Right-of-Way, Driveway and Road Construction workbooks (received and approved),
                              records requests (records-view.json), fire number and street signs (signs-view.json)
                              and Short Term Rental quarterly returns (returns-view.json). Counts only for records
                              requests and returns: no names, no amounts (returns are confidential, Ord. 2026-08 VI.L).
       Website Updates        pull requests merged on GitHub in the window that touched winchesterwi.com or the
       Projects & Operations  records portal, and the rest (Clerk Hub, window sign, licenses, records requests ...).
                              A pull request's "Clerk's report: ..." line is used when it has one ("Clerk's report:
                              skip" leaves it out); otherwise its title. Several pull requests on the same thing
                              (the same words before the colon) become one line.
       Coming Up              meetings on the portal after the prepped one, Short Term Rental return due dates,
                              agenda items scheduled for later meetings in the Hub's lists.
   - What the last report already said: the Clerk's report Word file of the regular meeting before (in Previous
     Regular Meetings > RTBM_<date>, or still in Next Meeting). Any line whose wording matches one of its bullets
     is marked "repeat" and starts unticked in the Hub. Count lines (like "Dog licenses: 4 received") are only
     ever about this window, so they aren't compared.
   The Hub adds the Clerk's own lines and the calendar checklist (it reads the calendar itself) and lets him untick
   and edit lines.

2. THE WORD DRAFT (a note "clerks-report-<time>.json" that the Hub saves in Agenda Distribution)
   { kind: "make", meeting_date: "2027-01-11", sections: [{ title, lines: [text] }], ids: [...] }
   The newest Template_Clerks-Report_*.docx in the Clerk's TEMPLATES folder is filled in (date, meeting, the
   sections as Electrolize headings with EB Garamond bullets) and saved as Report_Clerk_20270111_DRAFT.docx in
   Next Meeting > Internal Only. An existing draft is never overwritten: a second one gets a number added.
   The note is filed in Processed with the result, and "Clerks report made.json" remembers what went in.
   Town document rules (Luke): the template's header logo has no box; 18 pt above the title, below the header
   line; one footer line (no double line); no one-sided borders are added.

HOW IT STARTS (clerks_report.yml): after every "Dog license emails and certificates" run (the Hub starts that
through Make, the same way as the agenda item lists), hourly on weekdays as a backup, and from the Actions tab.

PRIVACY: this repo is PUBLIC, so its Actions logs are public. Logs show counts and file names only, never a
line's wording. Nothing is committed.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets), GITHUB_TOKEN (for the pull
request list), GITHUB_REPOSITORY. DRY_RUN=1 reads and builds everything but saves and moves nothing.
"""

import io
import json
import os
import re
import unicodedata
import urllib.parse
import zipfile
from datetime import date, datetime, timedelta, timezone
from html import escape, unescape

import requests

try:
    from zoneinfo import ZoneInfo
    CENTRAL = ZoneInfo("America/Chicago")
except Exception:          # pragma: no cover
    CENTRAL = timezone(timedelta(hours=-6))

# ── Settings (successor-editable) ─────────────────────────────────────
HOST          = "townofwinchester54557.sharepoint.com"
STATUS_SITE   = "/sites/SystemStatus"
WORK_FOLDER   = "Agenda Distribution"
PROCESSED     = "Processed"
VIEW_FILE     = "Clerks report view.json"
MADE_FILE     = "Clerks report made.json"
LISTS_FILE    = "Agenda items.json"                 # the Hub's agenda item lists (read only here)
BOARD_DRIVE   = "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV"   # Town Board site
NEXT_INTERNAL = "All Town Board Files/Next Meeting/Internal Only"
NEXT_MEETING  = "All Town Board Files/Next Meeting"
PREV_REGULAR  = "All Town Board Files/Previous Regular Meetings"
PERMITS_DRIVE = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67"   # Records Archive > Permits
LICENSE_REGISTER = "2026 and Newer/License Register.xlsx"
DOG_REGISTER_ID  = "01UVO6XCVWJUVXVDDT6RDLT4IJZSLYJXH5"                               # Dog License Register.xlsx
PERMIT_BOOKS  = [("Right-of-way permits", "01UVO6XCSTSHOVIGOYBJE3ZIQJYCZ3YSTV", True),
                 ("Driveway permits", "01UVO6XCXZ4OT5KA376BBJUTCPENRSMERP", False),    # False: no titles (privacy)
                 ("Road construction permits", "01UVO6XCWGHFSBESJDKVGZZBHO2XHQBZDR", True)]
DOCS_DRIVE    = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq"   # Records Archive > Documents
VIEWS = {"records": "Internal Only/Records Requests/records-view.json",
         "signs":   "Internal Only/Fire and Street Signs/signs-view.json",
         "returns": "Internal Only/Short Term Rental Tax Returns/returns-view.json"}
TEMPLATE_OWNER = "luke@winchester.wi.gov"           # whose OneDrive holds TEMPLATES
TEMPLATE_DIR   = "WINCHESTER-TOWN-RECORDS/10_INTERNAL-ADMIN/TEMPLATES"
TEMPLATE_START = "Template_Clerks-Report"
DATA_JSON      = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
COMING_DAYS    = 45          # "Coming Up" looks this far past the prepped meeting
MAX_SECTIONS, MAX_LINES, MAX_TEXT, MAX_TITLE = 12, 80, 600, 80
KEEP_MADE      = 24

GRAPH   = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
NOTE_RE = re.compile(r"^clerks-report-\d{10,15}\.json$")
DATE_RE = re.compile(r"^20\d\d-\d\d-\d\d$")
ID_RE   = re.compile(r"^[A-Za-z0-9_.:-]{1,60}$")

SECTION_ORDER = ["Meetings & Agendas", "Licenses & Permits", "Website Updates", "Projects & Operations", "Coming Up"]

STOP = set("a an and are as at be by for from has have in into is it its of on or our the this to was were will with "
           "new now also all any each more than that these those their there up out off per via".split())


# ── Pure helpers (tested in tools/test_clerks_report.py) ──────────────
def s(v):
    return "" if v is None else str(v).strip()


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_ct():
    return datetime.now(CENTRAL).date()


def as_date(v):
    """A date from an Excel cell, an ISO stamp, '12/28/2026' or an Excel serial number; None otherwise."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        if v.tzinfo:
            v = v.astimezone(CENTRAL)
        return v.date()
    if isinstance(v, date):
        return v
    t = s(v)
    if re.fullmatch(r"\d{5}(\.\d+)?", t):
        n = float(t)
        if 40000 < n < 60000:
            return date(1899, 12, 30) + timedelta(days=int(n))
        return None
    m = re.match(r"^(20\d\d)-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d))?(?:\.\d+)?(Z|[+-]\d\d:?\d\d)?)?", t)
    if m:
        try:
            if m.group(4) and m.group(7):
                z = m.group(7)
                tz = timezone.utc if z == "Z" else timezone(timedelta(hours=int(z[:3]), minutes=int(z[-2:]) * (1 if z[0] == "+" else -1)))
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)),
                                tzinfo=tz).astimezone(CENTRAL).date()
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", t)
    if m:
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            return date(y, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def long_date(d):
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def short_date(d):
    return f"{d.strftime('%b')}. {d.day}" if d.month != 5 else f"May {d.day}"


def norm(text):
    t = unicodedata.normalize("NFKD", str(text or "")).lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def words(text):
    """Meaningful words: no stop words, no numbers, no 1-2 letter words."""
    return {w for w in norm(text).split() if len(w) > 2 and w not in STOP and not w.isdigit()}


MONTHS = "january february march april may june july august september october november december".split()
MONTH_RE = re.compile(r"\b(" + "|".join(m[:3] for m in MONTHS) + r")[a-z]*\.?\s+(\d{1,2})\b", re.I)


def dates_in(text):
    """{'dec 23', ...}: the month-and-day dates a line names."""
    return {f"{m.group(1).lower()} {int(m.group(2))}" for m in MONTH_RE.finditer(text or "")}


def similar(a, b):
    """True when two lines say about the same thing: most of the shorter line's words are in the other, and they
    don't name different dates (a December 23 meeting is not the November 13 one)."""
    da, db = dates_in(a), dates_in(b)
    if da and db and not (da & db):
        return False
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return False
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    inter = len(small & big)
    if len(small) <= 2:
        return inter == len(small) and len(big) <= 4
    return inter / len(small) >= 0.7 or inter / len(wa | wb) >= 0.5


def item(iid, text, section, kind="line", default=True, source=""):
    return {"id": iid, "text": re.sub(r"\s+", " ", text).strip()[:MAX_TEXT], "section": section, "kind": kind,
            "default": bool(default), "repeat": "", "source": source}


def in_window(d, start, end):
    return bool(d) and start <= d <= end


def pick_window(meetings, today):
    """(prepped meeting, the regular meeting before it, start date, end date) from data.json's meetings;
    (None, None, None, None) when no regular meeting is coming up."""
    regs = []
    for m in meetings or []:
        if not isinstance(m, dict) or m.get("type") != "regular":
            continue
        d = as_date(m.get("date"))
        if d:
            regs.append((d, m))
    regs.sort(key=lambda x: x[0])
    nxt = next(((d, m) for d, m in regs if d >= today), None)
    if not nxt:
        return None, None, None, None
    prev = [x for x in regs if x[0] < nxt[0]]
    last = prev[-1] if prev else None
    start = last[0] + timedelta(days=1) if last else nxt[0] - timedelta(days=31)
    return nxt, last, start, nxt[0]


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def join_words(parts):
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


# ---- Meetings & Agendas (data.json) ----
def meeting_items(meetings, start, end, prepped_date):
    out = []
    for m in sorted((x for x in meetings or [] if isinstance(x, dict)), key=lambda x: s(x.get("date"))):
        d = as_date(m.get("date"))
        title = s(m.get("title"))
        if in_window(d, start, end) and d < prepped_date and s(m.get("status")) != "cancelled":
            kind = "Special" if m.get("type") == "special" else "Regular"
            posted = [as_date(doc.get("posted")) for doc in m.get("documents") or []
                      if isinstance(doc, dict) and re.search(r"agenda", s(doc.get("label")), re.I)]
            posted = [p for p in posted if p]
            txt = f"{long_date(d).rsplit(',', 1)[0]} {kind} Town Board Meeting held"
            if posted:
                txt += f"; agenda posted {short_date(min(posted))}"
            out.append(item("meet-" + s(m.get("id") or d.isoformat()), txt + ".", "Meetings & Agendas", source="Records portal"))
        for doc in m.get("documents") or []:
            if not isinstance(doc, dict):
                continue
            label, pd = s(doc.get("label")), as_date(doc.get("posted"))
            if not re.match(r"(?i)notice", label) or not in_window(pd, start, end):
                continue
            nice = re.sub(r"\s+\d{8}(\s+\d+)?\s*", " ", label).strip()
            out.append(item("notice-" + re.sub(r"[^A-Za-z0-9_.-]", "", s(doc.get("filename")))[:50],
                            f"Posted {nice} ({short_date(pd)}).", "Meetings & Agendas", source="Records portal"))
    seen, uniq = set(), []
    for it in out:
        if it["id"] not in seen:
            seen.add(it["id"])
            uniq.append(it)
    return uniq


# ---- Licenses & Permits ----
def register_counts(rows, start, end, received_col="submitted", issued_col="issued_date", skip=None):
    rec = iss = waiting = 0
    for r in rows:
        if skip and skip(r):
            continue
        st = s(r.get("status")).lower()
        if st in ("void", "withdrawn", "rejected", "test", "duplicate"):
            continue
        if in_window(as_date(r.get(received_col)), start, end):
            rec += 1
            if st not in ("issued",):
                waiting += 1
        if in_window(as_date(r.get(issued_col)), start, end) or (st == "issued" and not r.get(issued_col)
                                                                  and in_window(as_date(r.get("issued_at")), start, end)):
            iss += 1
    return rec, iss, waiting


def license_line(label, rec, iss, waiting):
    if not rec and not iss:
        return ""
    parts = []
    if rec:
        parts.append(f"{rec} received")
    if iss:
        parts.append(f"{iss} issued")
    line = f"{label}: {join_words(parts)}"
    if waiting:
        line += f" ({waiting} of those still in process)"
    return line + "."


def permit_line(label, rows, start, end, with_titles):
    rec, appr, names = 0, 0, []
    for r in rows:
        st = s(r.get("map_status") or r.get("status")).lower()
        pn = s(r.get("permit_number"))
        if any(t in pn.upper() for t in ("EXAMPLE", "TEMPLATE", "SAMPLE")):
            continue
        got = as_date(r.get("submitted"))
        if in_window(got, start, end):
            rec += 1
        when = as_date(r.get("board_date")) or got
        if st.startswith("approved") and in_window(when, start, end):
            appr += 1
            if with_titles and s(r.get("title")) and len(names) < 6:
                names.append(f"{pn} {s(r.get('title'))}".strip())
    if not rec and not appr:
        return ""
    parts = ([f"{rec} received"] if rec else []) + ([f"{appr} approved"] if appr else [])
    line = f"{label}: {join_words(parts)}"
    if names:
        line += " (" + "; ".join(names) + ")"
    return line + "."


def records_line(view, start, end):
    rows = [r for r in (view or {}).get("requests") or [] if isinstance(r, dict)]
    rec = sum(1 for r in rows if in_window(as_date(r.get("received")), start, end))
    done = sum(1 for r in rows if s(r.get("status")) == "Completed" and in_window(as_date(r.get("completed")), start, end))
    open_ = sum(1 for r in rows if s(r.get("status")) in ("Received", "In progress", "Open", "Extended", "Waiting"))
    if not rec and not done:
        return ""
    parts = ([f"{rec} received"] if rec else []) + ([f"{done} completed"] if done else [])
    line = f"Public records requests: {join_words(parts)}"
    if open_:
        line += f"; {open_} open"
    return line + "."


def signs_line(view, start, end):
    """Signs requested, ordered, installed and reported to the county in the window. A sign the Hub found already in
    the workbook has the day the Hub first saw it as its "requested" date, so only requests from the Hub or the
    county's emails count as requested."""
    signs = [x for x in (view or {}).get("signs") or [] if isinstance(x, dict)]
    counts = {"requested": 0, "ordered": 0, "installed": 0, "county": 0}
    for x in signs:
        st = x.get("steps") or {}
        for k in counts:
            if k == "requested" and (s(x.get("source")).lower() == "workbook" or x.get("before_hub")):
                continue
            if in_window(as_date(st.get(k)), start, end):
                counts[k] += 1
    if not any(counts.values()):
        return ""
    label = {"county": "reported to the county"}
    parts = [f"{n} {label.get(k, k)}" for k, n in counts.items() if n]
    return f"Fire number and street signs: {join_words(parts)}."


def returns_line(view, start, end):
    n = 0
    for lic in (view or {}).get("licenses") or []:
        for q in (lic or {}).get("quarters") or []:
            if in_window(as_date((q or {}).get("filed")), start, end):
                n += 1
    return f"Short Term Rental quarterly returns filed online: {n}." if n else ""


def license_items(reg_sheets, dog_rows, permit_books, views, start, end, names=None):
    """reg_sheets: {sheet name: rows}; dog_rows: rows; permit_books: [(label, rows, with_titles)]."""
    names = names or {}
    out = []
    if dog_rows is not None:
        rec, iss, wait = register_counts(dog_rows, start, end,
                                         skip=lambda r: bool(s(r.get("imported_from"))) or "ascent" in s(r.get("source")).lower())
        line = license_line("Dog licenses", rec, iss, wait)
        if line:
            out.append(item("lic-dog", line, "Licenses & Permits", kind="count", source="Dog License Register"))
    for sheet, rows in sorted((reg_sheets or {}).items()):
        label = names.get(sheet, sheet)
        rec, iss, wait = register_counts(rows, start, end)
        line = license_line(label + "s" if not label.endswith("s") else label, rec, iss, wait)
        if line:
            out.append(item("lic-" + norm(sheet).replace(" ", "-")[:30], line, "Licenses & Permits", kind="count",
                            source="License Register"))
    for label, rows, with_titles in permit_books or []:
        line = permit_line(label.capitalize(), rows or [], start, end, with_titles)
        if line:
            out.append(item("permit-" + norm(label).split()[0], line, "Licenses & Permits", kind="count",
                            source="Permit workbooks"))
    for key, fn, src in (("records", records_line, "Records Request Log"), ("signs", signs_line, "Fire Numbers"),
                         ("returns", returns_line, "Quarterly Return Log")):
        line = fn((views or {}).get(key), start, end)
        if line:
            out.append(item("count-" + key, line, "Licenses & Permits", kind="count", source=src))
    return out


# ---- Website Updates and Projects & Operations (merged pull requests) ----
# Each merged pull request goes under one area (the first that matches its title or report line); each area is one
# line in the report, so a run of small fixes doesn't fill the page. Website and Records portal go under Website
# Updates, the rest under Projects & Operations.
AREAS = [
    ("Incident reports", r"incident"),
    ("Fire number and street signs", r"fire (number|and street)|street sign"),
    ("Records requests", r"records? requests?|records email"),
    ("Licenses", r"licen[cs]e|\bdog\b|certificate|quick issue|accommodations|short.term rental|\bstr\b|quarterly return|"
                 r"paper forms?|applications?\b|driveway permit"),
    ("Website", r"website|homepage|wordpress|\bnews\b|transfer station|\bmenu\b|bulletin"),
    ("Window sign", r"window sign|\bsign\b|current postings|banner|kiosk"),
    ("Records portal", r"portal|all agendas|flyers|handout|presentation|traffic|folder pages|sort menu|copy the"),
    ("Agendas and meetings", r"agenda|quorum|teams meeting|calendar|minutes"),
    ("Clerk Hub", r"\bhub\b|envelope|labels?\b|attachments|microsoft 365"),
    ("Document filing", r"scans?\b|inbound"),
    ("Other changes", r"."),
]
WEB_AREAS = {"Website", "Records portal"}
REPORT_RE = re.compile(r"(?im)^\s*\**\s*clerk'?s report\s*\**\s*:\s*(.+?)\s*$")
MAX_PARTS = 4


def pr_area(text):
    low = text.lower()
    for name, pat in AREAS:
        if re.search(pat, low):
            return name
    return "Other changes"


def pr_part(title, area):
    """A pull request title as one part of its area's line: 'Window sign 1.19: hours page ...' -> 'hours page ...'."""
    t = title.strip()
    if ":" in t:
        head, rest = t.split(":", 1)
        if words(head) & words(area) or re.search(r"\d+\.\d+", head):
            t = rest.strip()
    return t


def pr_items(prs, start, end):
    """prs: [{number, title, body, merged_at}] from the GitHub API -> one line per area, in the AREAS order."""
    groups = {}
    for p in sorted(prs or [], key=lambda x: int(x.get("number") or 0)):
        d = as_date(p.get("merged_at"))
        if not in_window(d, start, end):
            continue
        title, body = s(p.get("title")), s(p.get("body"))
        if re.match(r"(?i)revert\b", title):
            continue
        m = REPORT_RE.search(body)
        line = m.group(1).strip().rstrip(".") if m else ""
        if line.lower() in ("skip", "none", "leave out", "leave it out"):
            continue
        area = pr_area(title + " " + line)
        g = groups.setdefault(area, {"lines": [], "titles": [], "nums": []})
        g["nums"].append(int(p.get("number") or 0))
        (g["lines"] if line else g["titles"]).append(line if line else pr_part(title, area))
    out = []
    for area, _ in AREAS:
        g = groups.get(area)
        if not g:
            continue
        parts = g["lines"] + g["titles"]
        text = f"{area}: " + "; ".join(parts[:MAX_PARTS])
        if len(parts) > MAX_PARTS:
            text += f"; and {plural(len(parts) - MAX_PARTS, 'more change')}"
        if not text.endswith((".", "!", "?")):
            text += "."
        nums = sorted(g["nums"])
        src = ("Pull request #" if len(nums) == 1 else "Pull requests #") + ", #".join(str(n) for n in nums)
        out.append(item("pr-" + norm(area).replace(" ", "-"), text,
                        "Website Updates" if area in WEB_AREAS else "Projects & Operations", source=src))
    return out


# ---- Coming Up ----
def due_label(d):
    return f"{d.strftime('%A')}, {long_date(d)}"


def coming_items(meetings, returns_view, lists, prepped_date, days=COMING_DAYS):
    until = prepped_date + timedelta(days=days)
    out = []
    for m in sorted((x for x in meetings or [] if isinstance(x, dict)), key=lambda x: s(x.get("date"))):
        d = as_date(m.get("date"))
        if d and prepped_date < d <= until and s(m.get("status")) != "cancelled":
            out.append(item("next-" + s(m.get("id") or d.isoformat()),
                            f"{s(m.get('title')).split(' - ')[0] or 'Town Board Meeting'}: {due_label(d)}"
                            + (f" at {s(m.get('time'))}" if s(m.get("time")) else "") + ".", "Coming Up", source="Records portal"))
    dues = set()
    for lic in (returns_view or {}).get("licenses") or []:
        for q in (lic or {}).get("quarters") or []:
            d = as_date((q or {}).get("due"))
            if d and prepped_date <= d <= until:
                dues.add((d, lic.get("year"), q.get("quarter")))
    for d, y, qn in sorted(dues):
        out.append(item(f"due-str-{y}Q{qn}", f"Short Term Rental quarterly returns for Q{qn} {y} are due {due_label(d)}.",
                        "Coming Up", source="Quarterly returns"))
    for key in ("priority", "future"):
        for r in (lists or {}).get(key) or [] if isinstance(lists, dict) else []:
            m = r.get("meeting") if isinstance(r, dict) else None
            d = as_date((m or {}).get("date")) if isinstance(m, dict) else None
            if d and prepped_date < d <= until and s(r.get("text")):
                out.append(item("sched-" + s(r.get("id"))[:40], f"Scheduled for the {long_date(d)} agenda: {s(r.get('text'))}",
                                "Coming Up", source="Agenda item lists"))
    return out


# ---- What the last report said ----
PARA_RE = re.compile(r"<w:p(?:\s[^>]*)?>.*?</w:p>|<w:p(?:\s[^>]*)?/>", re.S)


def para_text(p):
    p = re.sub(r"<w:delText[^>]*>.*?</w:delText>", "", p, flags=re.S)
    return unescape("".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", p)))


def report_lines(docx_bytes):
    """The bullet lines of a Clerk's report Word file (and its other body lines, minus headings and the title)."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    out = []
    for p in PARA_RE.findall(xml):
        t = re.sub(r"\s+", " ", para_text(p)).strip()
        if len(t) < 12 or re.match(r"(?i)^clerk.s report\b", t) or "Town Clerk" in t and "•" in t:
            continue
        out.append(t[:MAX_TEXT])
    return out[:300]


def mark_repeats(items, last_lines, last_label):
    n = 0
    for it in items:
        if it["kind"] == "count":
            continue
        if any(similar(it["text"], old) for old in last_lines or []):
            it["repeat"], it["default"] = f"Already in the {last_label} report", False
            n += 1
    return n


def report_key(name):
    """A Clerk's report Word file's name -> True (Report_Clerk_20261214.docx, Clerks_Report_..., Report_Clerks-Report_...)."""
    n = (name or "").lower()
    return n.endswith(".docx") and "clerk" in n and "report" in n and not n.startswith("~$") and "template" not in n


# ---- The Word draft ----
def check_note(name, note, allowed_dates):
    if not NOTE_RE.match(name or ""):
        return None, "not a Clerk's report note"
    if not isinstance(note, dict) or note.get("kind") != "make":
        return None, "the note couldn't be read"
    md = s(note.get("meeting_date"))
    if not DATE_RE.match(md) or md not in allowed_dates:
        return None, "the note's meeting isn't an upcoming Town Board meeting"
    secs, total = [], 0
    for sec in (note.get("sections") or [])[:MAX_SECTIONS]:
        if not isinstance(sec, dict):
            continue
        title = re.sub(r"\s+", " ", s(sec.get("title")))[:MAX_TITLE]
        lines = []
        for ln in (sec.get("lines") or [])[:MAX_LINES]:
            t = re.sub(r"\s+", " ", s(ln))[:MAX_TEXT].strip()
            t = re.sub(r"^[\u2022\u25cf\-\*]+\s*", "", t)
            if t:
                lines.append(t)
        if title and lines:
            secs.append({"title": title, "lines": lines})
            total += len(lines)
    if not secs:
        return None, "the note has no lines"
    if total > 200:
        return None, "the note has more than 200 lines"
    ids = [x for x in (note.get("ids") or []) if isinstance(x, str) and ID_RE.match(x)][:400]
    kind = "Special" if s(note.get("meeting_kind")).lower() == "special" else "Regular"
    return {"meeting_date": md, "meeting_kind": kind, "sections": secs, "ids": ids}, None


def _xml_text(t):
    return escape(t, quote=False)


def _set_text(p_xml, text):
    """The paragraph with its text replaced by one run, keeping the first run's formatting."""
    runs = re.findall(r"<w:r(?:\s[^>]*)?>.*?</w:r>", p_xml, re.S)
    rpr = ""
    if runs:
        m = re.search(r"<w:rPr>.*?</w:rPr>", runs[0], re.S)
        rpr = m.group(0) if m else ""
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", p_xml, re.S)
    start = re.match(r"<w:p(?:\s[^>]*)?>", p_xml).group(0)
    return f"{start}{ppr.group(0) if ppr else ''}<w:r>{rpr}<w:t xml:space=\"preserve\">{_xml_text(text)}</w:t></w:r></w:p>"


def build_docx(template, meeting_date, kind, sections):
    """The template filled in: date and meeting in the title, subtitle and footer; the sections in place of the
    template's example sections; the template note and the blank line under it removed; 18 pt above the title."""
    d = date.fromisoformat(meeting_date)
    zin = zipfile.ZipFile(io.BytesIO(template))
    xml = zin.read("word/document.xml").decode("utf-8")
    body_start = xml.find("<w:body>") + len("<w:body>")
    sect = xml.rfind("<w:sectPr")
    paras = [(m.start(), m.end(), m.group(0)) for m in PARA_RE.finditer(xml, body_start, sect)]
    heading = bullet = None
    title_i = None
    first_sec = None
    for i, (_, _, p) in enumerate(paras):
        t = para_text(p)
        if title_i is None and re.match(r"(?i)^clerk.s report", t):
            title_i = i
        if title_i is not None and i > title_i + 1 and heading is None and "<w:pBdr>" in p and "<w:numPr>" not in p:
            heading, first_sec = p, i
        if bullet is None and "<w:numPr>" in p:
            bullet = p
    if title_i is None or heading is None or bullet is None:
        raise ValueError("the template doesn't have the expected title, section heading and bullet lines")
    head = [p for _, _, p in paras[:first_sec]]
    keep = []
    for i, p in enumerate(head):
        t = para_text(p).strip()
        if i < title_i and (re.search(r"(?i)template note", t) or not t):
            continue                                   # the template note and the blank line under it
        if i == title_i:
            t2 = re.sub(r"\[Month Day, Year\]", long_date(d), t)
            p = _set_text(p, t2)
            if "<w:spacing " in p:
                p = re.sub(r'(<w:pPr>.*?<w:spacing )([^>]*?)(/>)',
                           lambda m: m.group(1) + re.sub(r'\s*w:before="\d+"', "", m.group(2)) + ' w:before="360"' + m.group(3),
                           p, count=1, flags=re.S)
            else:
                p = p.replace("<w:pPr>", '<w:pPr><w:spacing w:before="360"/>', 1)
        elif "[" in t:
            p = _set_text(p, t.replace("[Regular / Special]", kind).replace("[Month Day, Year]", long_date(d)))
        keep.append(p)
    out = []
    for sec in sections:
        out.append(_set_text(heading, sec["title"]))
        out.extend(_set_text(bullet, ln) for ln in sec["lines"])
    new_xml = xml[:body_start] + "".join(keep) + "".join(out) + xml[sect:]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/document.xml":
                data = new_xml.encode("utf-8")
            elif re.match(r"word/(footer|header)\d*\.xml$", info.filename):
                t = data.decode("utf-8").replace("[Month Day, Year]", _xml_text(long_date(d)))
                data = t.encode("utf-8")
            zout.writestr(info, data)
    return buf.getvalue()


def draft_name(meeting_date):
    return f"Report_Clerk_{meeting_date.replace('-', '')}_DRAFT.docx"


# ── Microsoft Graph and GitHub ────────────────────────────────────────
def q(path):
    return "/".join(urllib.parse.quote(x, safe="") for x in path.split("/"))


class Graph:
    def __init__(self):
        r = requests.post(
            f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
            data={"client_id": os.environ["AZURE_CLIENT_ID"], "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                  "grant_type": "client_credentials", "scope": "https://graph.microsoft.com/.default"}, timeout=60)
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.status_drive = self.json(f"/sites/{HOST}:{STATUS_SITE}:/drive", {"$select": "id"})["id"]

    def raw(self, method, path, **kw):
        h = dict(self.h, **kw.pop("headers", {}))
        url = path if path.startswith("http") else GRAPH + path
        return requests.request(method, url, headers=h, timeout=180, **kw)

    def json(self, path, params=None):
        r = self.raw("GET", path, params=params)
        r.raise_for_status()
        return r.json()

    def bytes_at(self, path):
        """The file's bytes at a drive path or item path, or None when it isn't there."""
        r = self.raw("GET", path + "/content")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content

    def work(self, name):
        return f"/drives/{self.status_drive}/root:/{q(WORK_FOLDER + '/' + name)}:"

    def read_work_json(self, name, default):
        b = self.bytes_at(self.work(name))
        if b is None:
            return default
        try:
            return json.loads(b.decode("utf-8-sig"))
        except ValueError:
            return default

    def save_work(self, name, obj):
        if DRY_RUN:
            print(f"   [dry run] would save {name}")
            return
        r = self.raw("PUT", self.work(name) + "/content", data=json.dumps(obj, indent=1).encode("utf-8"),
                     headers={"Content-Type": "application/json"})
        r.raise_for_status()

    def children(self, drive, path):
        r = self.raw("GET", f"/drives/{drive}/root:/{q(path)}:/children",
                     params={"$select": "id,name,file,folder,webUrl,lastModifiedDateTime", "$top": "200"})
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json().get("value", [])


def xlsx_rows(data, header_key):
    """{sheet: [row dicts]} for every sheet whose header row (within the first 5 rows) has header_key."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        hi = next((i for i, r in enumerate(rows[:5]) if any(s(c).lower() == header_key for c in r)), None)
        if hi is None:
            continue
        heads = [s(c) for c in rows[hi]]
        out[ws.title] = [{heads[j]: v for j, v in enumerate(r) if j < len(heads) and heads[j]}
                         for r in rows[hi + 1:] if any(v not in (None, "") for v in r)]
    return out


def github_prs(start):
    repo, token = os.environ.get("GITHUB_REPOSITORY", "winclerk/winclerk.github.io"), os.environ.get("GITHUB_TOKEN", "")
    h = {"Accept": "application/vnd.github+json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    out = []
    for page in range(1, 8):
        r = requests.get(f"https://api.github.com/repos/{repo}/pulls", headers=h, timeout=60,
                         params={"state": "closed", "sort": "updated", "direction": "desc", "per_page": 100, "page": page})
        r.raise_for_status()
        rows = r.json()
        out += [{"number": p["number"], "title": p.get("title") or "", "body": p.get("body") or "",
                 "merged_at": p.get("merged_at")} for p in rows if p.get("merged_at")]
        if len(rows) < 100 or (as_date(rows[-1].get("updated_at")) or start) < start:
            break
    return out


# ── The run ───────────────────────────────────────────────────────────
def find_last_report(g, last):
    """(file name, web link, bytes) of the last regular meeting's Clerk's report Word file, or (None, None, None)."""
    if not last:
        return None, None, None
    ymd = last[0].strftime("%Y%m%d")
    places = [f"{PREV_REGULAR}/RTBM_{ymd}", f"{PREV_REGULAR}/RTBM_{ymd}/Internal Only", NEXT_INTERNAL, NEXT_MEETING]
    hits = []
    for i, path in enumerate(places):
        try:
            kids = g.children(BOARD_DRIVE, path)
        except requests.RequestException:
            continue
        for k in kids:
            if "file" in k and report_key(k.get("name")):
                if i >= 2 and ymd[:6] not in k["name"]:
                    continue              # in Next Meeting, only a report dated for that meeting
                hits.append((("draft" not in k["name"].lower()), k.get("lastModifiedDateTime", ""), k))
        for k in kids:
            if i == 0 and "folder" in k and k.get("name") not in ("Internal Only",):
                try:
                    for k2 in g.children(BOARD_DRIVE, f"{path}/{k['name']}"):
                        if "file" in k2 and report_key(k2.get("name")):
                            hits.append((("draft" not in k2["name"].lower()), k2.get("lastModifiedDateTime", ""), k2))
                except requests.RequestException:
                    pass
    if not hits:
        return None, None, None
    hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
    k = hits[0][2]
    data = g.bytes_at(f"/drives/{BOARD_DRIVE}/items/{k['id']}")
    return k["name"], k.get("webUrl", ""), data


def gather(g, meetings, today):
    nxt, last, start, end = pick_window(meetings, today)
    if not nxt:
        return {"generated": utc_now(), "meeting": None, "items": [], "note": "No regular Town Board meeting is coming up on the portal."}
    problems = []

    def safe(label, fn, default):
        try:
            return fn()
        except Exception as e:           # one source failing never stops the rest
            problems.append(f"{label} couldn't be read ({type(e).__name__})")
            print(f" ! {label}: {type(e).__name__}")
            return default

    items = meeting_items(meetings, start, end, nxt[0])

    from license_types import LICENSE_TYPES
    names = {cfg.get("sheet", k): cfg.get("name", k) for k, cfg in LICENSE_TYPES.items() if cfg.get("enabled")}
    reg = safe("License Register", lambda: xlsx_rows(
        g.bytes_at(f"/drives/{PERMITS_DRIVE}/root:/{q(LICENSE_REGISTER)}:"), "application_id"), {})
    reg = {k: v for k, v in reg.items() if k in names}
    dog = safe("Dog License Register", lambda: next(iter(xlsx_rows(
        g.bytes_at(f"/drives/{PERMITS_DRIVE}/items/{DOG_REGISTER_ID}"), "application_id").values()), []), None)
    books = []
    for label, iid, titles in PERMIT_BOOKS:
        sheets = safe(label, lambda iid=iid: xlsx_rows(g.bytes_at(f"/drives/{PERMITS_DRIVE}/items/{iid}"), "permit_number"), {})
        rows = next(iter(sheets.values()), [])
        books.append((label, rows, titles))
    views = {}
    for key, path in VIEWS.items():
        views[key] = safe(key + " view", lambda path=path: json.loads(
            (g.bytes_at(f"/drives/{DOCS_DRIVE}/root:/{q(path)}:") or b"{}").decode("utf-8-sig")), {})
    items += license_items(reg, dog, books, views, start, end, names)

    prs = safe("GitHub pull requests", lambda: github_prs(start), [])
    items += pr_items(prs, start, end)

    lists = safe("Agenda item lists", lambda: g.read_work_json(LISTS_FILE, {}), {})
    items += coming_items(meetings, views.get("returns"), lists, nxt[0])

    made = g.read_work_json(MADE_FILE, {"meetings": {}})
    last_name, last_link, last_bytes = safe("the last Clerk's report", lambda: find_last_report(g, last), (None, None, None))
    last_lines, last_label = [], long_date(last[0]).rsplit(",", 1)[0] if last else "last"
    if last_bytes:
        last_lines = safe("the last Clerk's report", lambda: report_lines(last_bytes), [])
    elif last and last[0].isoformat() in (made.get("meetings") or {}):
        last_lines = made["meetings"][last[0].isoformat()].get("lines", [])
        last_name = draft_name(last[0].isoformat())
    repeats = mark_repeats(items, last_lines, last_label)

    existing = []
    try:
        for k in g.children(BOARD_DRIVE, NEXT_INTERNAL):
            if "file" in k and k["name"].startswith(draft_name(nxt[0].isoformat())[:-5]):
                existing.append({"name": k["name"], "link": k.get("webUrl", "")})
    except requests.RequestException:
        pass
    allowed = sorted({s(m.get("date")) for m in meetings if isinstance(m, dict) and as_date(m.get("date"))
                      and as_date(m.get("date")) >= today})
    print(f"   window {start} to {end}; {len(items)} lines ({repeats} repeat the last report); "
          f"last report {'found' if last_bytes else 'not found'}")
    return {"generated": utc_now(),
            "meeting": {"date": nxt[0].isoformat(), "title": s(nxt[1].get("title")), "time": s(nxt[1].get("time")), "kind": "regular"},
            "since": {"date": last[0].isoformat(), "title": s(last[1].get("title"))} if last else None,
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "last_report": {"name": last_name or "", "link": last_link or "", "lines": last_lines[:200]},
            "sections": SECTION_ORDER, "items": items, "drafts": existing, "meeting_dates": allowed,
            "problems": problems}


def newest_template(g):
    drive = g.json(f"/users/{TEMPLATE_OWNER}/drive", {"$select": "id"})["id"]
    kids = g.json(f"/drives/{drive}/root:/{q(TEMPLATE_DIR)}:/children",
                  {"$select": "id,name,lastModifiedDateTime", "$top": "200"})["value"]
    pick = [k for k in kids if k.get("name", "").startswith(TEMPLATE_START) and k["name"].lower().endswith(".docx")]
    if not pick:
        raise RuntimeError("the Clerk's Report template wasn't found in TEMPLATES")
    pick.sort(key=lambda k: (k["name"], k.get("lastModifiedDateTime", "")), reverse=True)
    return g.bytes_at(f"/drives/{drive}/items/{pick[0]['id']}")


def make_draft(g, note, view):
    tpl = newest_template(g)
    data = build_docx(tpl, note["meeting_date"], note["meeting_kind"], note["sections"])
    name = draft_name(note["meeting_date"])
    if DRY_RUN:
        print(f"   [dry run] would save {name} ({len(data)} bytes)")
        return {"result": "done (dry run)", "draft": name, "link": ""}
    url = f"/drives/{BOARD_DRIVE}/root:/{q(NEXT_INTERNAL + '/' + name)}:/content?@microsoft.graph.conflictBehavior=rename"
    r = g.raw("PUT", url, data=data, headers={"Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"})
    r.raise_for_status()
    it = r.json()
    return {"result": "done", "draft": it.get("name", name), "link": it.get("webUrl", "")}


def process_notes(g, view, allowed):
    r = g.raw("GET", f"/drives/{g.status_drive}/root:/{q(WORK_FOLDER)}:/children",
              params={"$select": "id,name,file", "$top": "200"})
    r.raise_for_status()
    notes = sorted((k for k in r.json().get("value", []) if "file" in k and NOTE_RE.match(k["name"])), key=lambda k: k["name"])
    results = []
    for k in notes:
        raw = g.bytes_at(f"/drives/{g.status_drive}/items/{k['id']}")
        try:
            note = json.loads((raw or b"").decode("utf-8-sig"))
        except ValueError:
            note = None
        clean, why = check_note(k["name"], note, allowed)
        if why:
            res = {"result": "refused: " + why}
        else:
            try:
                res = make_draft(g, clean, view)
                made = g.read_work_json(MADE_FILE, {"meetings": {}})
                mm = made.setdefault("meetings", {})
                mm[clean["meeting_date"]] = {"made": utc_now(), "draft": res.get("draft", ""), "ids": clean["ids"],
                                             "lines": [ln for sec in clean["sections"] for ln in sec["lines"]][:200]}
                for old in sorted(mm)[:-KEEP_MADE]:
                    del mm[old]
                g.save_work(MADE_FILE, made)
            except Exception as e:
                res = {"result": f"failed: the draft couldn't be made ({type(e).__name__})"}
        print(f"   note {k['name']}: {res['result'][:60]}")
        results.append(dict(res, note=k["name"], at=utc_now()))
        filed = dict(note if isinstance(note, dict) else {}, **res, processed=utc_now())
        if DRY_RUN:
            continue
        up = g.raw("PUT", f"/drives/{g.status_drive}/root:/{q(WORK_FOLDER + '/' + PROCESSED + '/' + k['name'])}:/content",
                   data=json.dumps(filed, indent=1).encode("utf-8"), headers={"Content-Type": "application/json"})
        if up.ok:
            g.raw("DELETE", f"/drives/{g.status_drive}/items/{k['id']}")
    return results


def main():
    print("Clerk's report run" + (" (dry run)" if DRY_RUN else ""))
    with open(DATA_JSON, encoding="utf-8") as f:
        meetings = json.load(f).get("meetings", [])
    g = Graph()
    today = today_ct()
    view = gather(g, meetings, today)
    allowed = view.get("meeting_dates") or []
    results = process_notes(g, view, allowed)
    if results:
        view = gather(g, meetings, today)       # the new draft shows in the view
    old = g.read_work_json(VIEW_FILE, {})
    view["results"] = (results + [x for x in (old.get("results") or []) if isinstance(x, dict)])[:30]
    g.save_work(VIEW_FILE, view)
    print("Done.")


if __name__ == "__main__":
    main()
