"""
quarterly_returns.py: Short Term Rental Tax Quarterly Returns filed online, the reminders for returns that
haven't come in, and the request for a letter from the town attorney. Plan picked by Luke on Dec 31, 2026
(Claude Doc "Online quarterly return plan"): returns live in an Internal Only folder, reminders go out by
themselves 1, 15 and 30 days after the due date to licenses with no return for the quarter, the attorney
request is drafted at 45 days for the Clerk to send, payment stays check or money order, and the Treasurer
gets an email for each return. Built in TEST MODE first (Luke, Dec 31): while it is on, every email this
script sends goes to the Clerk, and the attorney request is drafted to the Clerk too.

Contact: Luke renamed accommodations tax and room tax to Short Term Rental everywhere on Dec 31, 2026, and made the
Town Treasurer the contact for Short Term Rental licenses and returns (John, John@winchester.wi.gov, 608-772-2671).
Filers' emails reply to the Treasurer and name the Treasurer's phone and email. Switch them back to the Clerk once
the Clerk and Treasurer positions are combined (the "contact" entry in license_types.py, shared with the license). The emails still go out from the Clerk's
mailbox, the only one the Town's Microsoft app sends from.

Where everything is (Records Archive > Documents > Internal Only > Short Term Rental Tax Returns, private;
the portal sync never publishes anything in an "Internal Only" folder). Returns are confidential under
Ordinance 2026-08, Section VI.L.

  Quarterly Return Log.xlsx   one row per return
  Incoming/                   QTR-YYYYMMDD-NN.json files that Make saves from the website form
  Hub notes/                  notes the Clerk Hub saves (note-<key>-<ms>.json): paid, note, stop reminders,
                              attorney letter sent. Each is filed in Hub notes/Processed.
  Returns/<year>/Q<n>/<number>/   the answers as JSON and the marketplace statements
  reminders.json              which reminders went out, per license and quarter
  returns-view.json           what the Clerk Hub shows: filed or not, paid or not, reminder steps (no amounts)
  settings.json               {"test_mode": true}. No file = test mode on.

Licenses come from License Register.xlsx (Records Archive > Permits > 2026 and Newer), the Short Term Rental sheet
(license_types.py): rows with status Issued and a license number. A license holder is expected to file for each quarter
of the license year (Ordinance 2026-08, Section VI.B and VI.G). Luke, Dec 31 2026: "permit" and "authorization" are
called "license" from now on.

Each run:
  1. HUB NOTES.
  2. INTAKE: each new return in Incoming is checked, numbered, its lines worked out again, filed and logged.
     The filer gets a receipt (return number for the check's memo line, amount due, and that no paper copy is
     needed); the Treasurer gets the return.
  3. REMINDERS: for each license and quarter with no return, reminder 1, 2 and 3 go out 1, 15 and 30 days
     after the due date; at 45 days the request to the town attorney is drafted in the Clerk's Outlook (not
     sent) and the Clerk gets an email saying it's waiting.
  4. CLERK EMAIL with anything new.
  5. HUB VIEW.

Due dates (Ordinance 2026-08, Section VI.B): April 30 (1st quarter), July 31 (2nd), October 31 (3rd),
January 31 of the next year (4th). Late returns: $50.00 late fee plus interest of 1% a month on the unpaid
balance. This script counts each month or part of a month after the due date (an assumption to confirm with
the Treasurer: the ordinance doesn't say how a part month counts).

Reference numbers: QTR-YYYYMMDD-NN (two digits at the end, Luke's rule for every workflow, Dec 27 2026).

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public. This script never commits
anything and prints return numbers and counts only, never names, amounts or addresses.

Runs from .github/workflows/quarterly_returns.yml. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET
(existing secrets). DRY_RUN=1 builds everything but sends and writes nothing. No Claude and no API keys other
than the Town's own Microsoft app.
"""

import base64
import io
import json
import math
import os
import re
import secrets
import sys
import time
import urllib.parse
from datetime import date, timedelta
from html import escape

import records_requests as R
import paper_scan
from records_requests import s, clean, as_date, now_stamp, today, col_letter, cell

# ── Settings ──────────────────────────────────────────────────────────
DRIVE_ID = R.DRIVE_ID                                   # Records Archive > Documents
BASE     = ["Internal Only", "Short Term Rental Tax Returns"]
LOG_NAME = "Quarterly Return Log.xlsx"
SHEET    = "Returns"
TABLE    = "QuarterlyReturns"
INCOMING, PROCESSED, REJECTED = "Incoming", "Processed", "Rejected"
NOTES, NOTES_DONE = "Hub notes", "Processed"
RETURNS  = "Returns"
VIEW_FILE = "returns-view.json"
STATE_FILE = "reminders.json"
SETTINGS_FILE = "settings.json"

PERMITS_DRIVE = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67"   # Records Archive > Permits
PERMITS_PATH  = ["2026 and Newer", "License Register.xlsx"]
try:                                               # the license register's sheet and the filers' contact,
    from license_types import LICENSE_TYPES            # as license_types.py has them for Short Term Rental licenses
    _CFG = LICENSE_TYPES["accommodations"]
except Exception:
    _CFG = {}
PERMITS_SHEET = _CFG.get("sheet", "Accommodations")
# Who filers contact and reply to: the Town Treasurer (Luke, Dec 31 2026). With the "contact" entry in
# license_types.py removed (once the Clerk and Treasurer positions are combined), it's the Clerk again.
_CONTACT = _CFG.get("contact") or {}
CONTACT_TITLE = "Town Treasurer" if _CONTACT else "Town Clerk"
CONTACT_PHONE = _CONTACT.get("phone", "715-686-2123")
CONTACT_EMAIL = _CONTACT.get("email", R.CLERK_EMAIL)

TREASURER_TO = "John@winchester.wi.gov"            # gets each return (Luke, Dec 31 2026)
ATTORNEY_TO  = "gharrold@hsdlaw.net"               # Gregory Harrold, town attorney (Luke, Dec 31 2026)
ATTORNEY_CC  = "gjh.sec@hsdlaw.net"                # copied on every email to him (Luke, Dec 31 2026)
ATTORNEY_NAME = "Gregory Harrold"
TEST_TO  = R.TEST_TO
ALERT_TO = R.ALERT_TO
HUB_URL  = R.HUB_URL
PAPER_URL = "https://records.winchesterwi.com/forms/paper/Short-Term-Rental-Tax-Quarterly-Return.pdf"

TAX_RATE      = 0.045                              # Ordinance 2026-08, Section VI.A
LATE_FEE      = 50.00                              # Section VI.B
INTEREST_RATE = 0.01                               # a month, on the unpaid balance (Section VI.B)
REMINDER_DAYS = (1, 15, 30)                        # after the due date (Luke's pick, Dec 31 2026)
ATTORNEY_DAYS = 45
MIN_GAP_DAYS  = 7                                  # at least this long between two reminders (catching up)
REMINDERS_FROM = date(2027, 1, 31)                 # first due date that gets reminders: the 4th quarter of 2026,
                                                   # the first one under Ordinance 2026-08 (effective Dec 9, 2026).
                                                   # settings.json "reminders_from" can change it.
MAX_FILE_BYTES  = 3_500_000
MAX_TOTAL_BYTES = 3_500_000                        # one webhook call to Make
MAX_MONEY       = 10_000_000

STATUSES = ("Filed", "Paid", "Void")
COLUMNS = ["return_id", "received", "source", "status", "tax_year", "quarter", "license_number",
           "license_matched", "business_name", "business_address", "owner_name", "phone", "email",
           "line1_gross", "line2_exempt", "line3_marketplace", "line4_taxable", "line5_tax", "line6_late",
           "line7_total", "days_late", "form_total", "marketplace_files", "signed_name", "signed_how",
           "receipt_sent", "treasurer_sent", "paid", "payment_note", "notes", "folder_link", "intake_file"]

GRAPH = R.GRAPH
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
QTR_ID = r"QTR-\d{8}-\d{2,3}"
ID_RE = re.compile(r"^" + QTR_ID + r"$")
INCOMING_RE = re.compile(r"^(" + QTR_ID + r")\.json$")
NOTE_RE = re.compile(r"^note-([A-Za-z0-9._-]{3,60})-(\d{1,15})\.json$")
EMAIL_RE = R.EMAIL_RE
PHONE_RE = re.compile(r"^[0-9()+.\- ]{7,25}$")
LIMITS = {"license_number": 40, "business_name": 120, "business_address": 200, "owner_name": 120,
          "phone": 30, "email": 120, "signed_name": 120, "note": 1000, "payment_note": 200}
MAGIC = {"pdf": [b"%PDF"], "jpg": [b"\xff\xd8\xff"], "png": [b"\x89PNG"]}
FILE_TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}


# ── Graph, pointed at Internal Only/Short Term Rental Tax Returns ────────
def path_url(*parts):
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


class Graph(R.Graph):
    def path(self, *parts):
        return f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE, *parts)}:"

    def ensure_folder(self, *parts):
        if DRY_RUN or self.item(*parts):
            return
        if len(parts) > 1:
            self.ensure_folder(*parts[:-1])
        parent = self.path(*parts[:-1]) if len(parts) > 1 else f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE)}:"
        r = self.send("POST", parent + "/children",
                      json={"name": parts[-1], "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
        if not r.ok and r.status_code != 409:
            r.raise_for_status()

    def ensure_base(self):
        if DRY_RUN:
            return
        for i in range(1, len(BASE) + 1):
            if self.get(f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE[:i])}:").ok:
                continue
            parent = (f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE[:i - 1])}:" if i > 1
                      else f"{GRAPH}/drives/{DRIVE_ID}/root")
            r = self.send("POST", parent + "/children",
                          json={"name": BASE[i - 1], "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
            if not r.ok and r.status_code != 409:
                r.raise_for_status()

    def move(self, item_id, *folder_parts):
        if DRY_RUN:
            return True
        self.ensure_folder(*folder_parts)
        dest = self.item(*folder_parts)
        r = self.send("PATCH", f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}",
                      json={"parentReference": {"id": dest["id"]}, "@microsoft.graph.conflictBehavior": "rename"})
        return r.ok

    def permit_rows(self):
        """Rows of the Short Term Rental sheet in License Register.xlsx, as dicts."""
        from openpyxl import load_workbook
        r = self.get(f"{GRAPH}/drives/{PERMITS_DRIVE}/root:/{path_url(*PERMITS_PATH)}:/content")
        if r.status_code == 404:
            return []
        r.raise_for_status()
        wb = load_workbook(io.BytesIO(r.content), data_only=True)
        if PERMITS_SHEET not in wb.sheetnames:
            return []
        vals = list(wb[PERMITS_SHEET].iter_rows(values_only=True))
        heads = [s(h) for h in vals[0]] if vals else []
        return [{h: v for h, v in zip(heads, row)} for row in vals[1:] if any(x not in (None, "") for x in row)]

    def send_mail(self, to_addr, subject, html, attachments=(), cc=(), reply_to=None):
        """Replies go to the filers' contact (the Treasurer for now); R.Graph's go to the Clerk."""
        reply_to = reply_to or CONTACT_EMAIL
        if DRY_RUN:
            print(f"   [dry run] would email: {subject[:70]}")
            return True
        msg = {"subject": subject, "body": {"contentType": "HTML", "content": html},
               "toRecipients": [{"emailAddress": {"address": to_addr}}],
               "replyTo": [{"emailAddress": {"address": reply_to}}]}
        if cc:
            msg["ccRecipients"] = [{"emailAddress": {"address": a}} for a in cc]
        if attachments:
            msg["attachments"] = [{"@odata.type": "#microsoft.graph.fileAttachment", "name": n, "contentType": c,
                                   "contentBytes": base64.b64encode(d).decode("ascii")} for n, d, c in attachments]
        r = self.send("POST", f"{GRAPH}/users/{R.SEND_FROM}/sendMail", json={"message": msg, "saveToSentItems": True})
        if r.status_code == 202:
            return True
        print(f"   ! send failed ({r.status_code})")
        return False

    def draft_mail(self, to_addr, cc, subject, html):
        """A draft in the Clerk's Outlook (Drafts), not sent. Returns its web link, or "" if it couldn't be made."""
        if DRY_RUN:
            print(f"   [dry run] would draft: {subject[:70]}")
            return "(dry run)"
        msg = {"subject": subject, "body": {"contentType": "HTML", "content": html},
               "toRecipients": [{"emailAddress": {"address": to_addr}}],
               "ccRecipients": [{"emailAddress": {"address": a}} for a in cc]}
        r = self.send("POST", f"{GRAPH}/users/{R.SEND_FROM}/messages", json=msg)
        if not r.ok:
            print(f"   ! draft failed ({r.status_code})")
            return ""
        return s(r.json().get("webLink")) or "Drafts"


# ── The log (Quarterly Return Log.xlsx) ───────────────────────────────
class Log:
    """Rows as dicts, newest first. Writes single cells (so the Clerk's and Treasurer's own edits in Excel are
       kept) and adds new rows at the top."""

    def __init__(self, g):
        self.g = g
        self.item = g.item(LOG_NAME)
        if not self.item:
            self.create()
        self.url = f"{GRAPH}/drives/{DRIVE_ID}/items/{self.item['id']}" if self.item.get("id") else ""
        self.headers, self.rows = list(COLUMNS), []
        self.load()

    def create(self):
        from openpyxl import Workbook
        from openpyxl.worksheet.table import Table, TableStyleInfo
        wb = Workbook()
        ws = wb.active
        ws.title = SHEET
        ws.append(COLUMNS)
        ws.append([""] * len(COLUMNS))          # an Excel table needs one row; it is ignored
        t = Table(displayName=TABLE, ref=f"A1:{col_letter(len(COLUMNS) - 1)}2")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
        ws.freeze_panes = "B2"
        for i in range(len(COLUMNS)):
            ws.column_dimensions[col_letter(i)].width = 18
        buf = io.BytesIO()
        wb.save(buf)
        print(f"Creating {LOG_NAME}")
        self.item = self.g.upload([LOG_NAME], buf.getvalue(),
                                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def load(self):
        from openpyxl import load_workbook
        if not self.url:
            return
        wb = load_workbook(io.BytesIO(self.g.download(self.item["id"])), data_only=True)
        vals = list(wb[SHEET].iter_rows(values_only=True)) if SHEET in wb.sheetnames else []
        heads = [s(h) for h in vals[0]] if vals else []
        self.rows = [{h: v for h, v in zip(heads, r)} for r in vals[1:]
                     if any(x not in (None, "") for x in r) and s(r[0])]
        self.headers = heads or list(COLUMNS)
        missing = [c for c in COLUMNS if c not in self.headers]
        if missing:
            print(f" ! the log is missing {len(missing)} column(s); add them at the right end of the table: "
                  + ", ".join(missing))

    def patch(self, address, values):
        if DRY_RUN:
            return True
        url = self.url + f"/workbook/worksheets/{urllib.parse.quote(SHEET)}/range(address='{address}')"
        r = self.g.send("PATCH", url, json={"values": values})
        if not r.ok:
            print(f"   ! write {address} failed ({r.status_code})")
        return r.ok

    def find(self, rid):
        return next((r for r in self.rows if s(r.get("return_id")) == rid), None)

    def add_row(self, values):
        row = [cell(values.get(h, "")) for h in self.headers]
        if DRY_RUN:
            print(f"   [dry run] would add log row {values.get('return_id')}")
        else:
            r = self.g.send("POST", self.url + f"/workbook/tables/{TABLE}/rows", json={"index": 0, "values": [row]})
            r.raise_for_status()
        self.rows.insert(0, dict(values))

    def sheet_row(self, rid, tries=4):
        # A row added a moment ago can take a few seconds to show up in Excel's reads, so look again
        # before giving up (the Jan 1 2027 test return missed its receipt stamp this way).
        for attempt in range(tries):
            r = self.g.get(self.url + f"/workbook/tables/{TABLE}/columns/return_id")
            r.raise_for_status()
            for i, v in enumerate(r.json().get("values", [])):
                if v and s(v[0]) == rid:
                    return i + 1
            if attempt < tries - 1:
                time.sleep(2 + 2 * attempt)
        return None

    def write(self, row, updates):
        row.update(updates)
        rid = s(row.get("return_id"))
        if DRY_RUN:
            print(f"   [dry run] would write {sorted(updates)} for {rid}")
            return True
        n = self.sheet_row(rid)
        if not n:
            print(f"   ! {rid}: row not found when writing back")
            return False
        ok = True
        for col, value in updates.items():
            if col not in self.headers:
                ok = False
                continue
            ok &= self.patch(f"{col_letter(self.headers.index(col))}{n}", [[cell(value)]])
        return ok


# ── Quarters, due dates and the tax ───────────────────────────────────
def due_date(year, quarter):
    """Ordinance 2026-08, Section VI.B: April 30, July 31, October 31, and January 31 of the next year."""
    return {1: date(year, 4, 30), 2: date(year, 7, 31), 3: date(year, 10, 31), 4: date(year + 1, 1, 31)}[quarter]


def quarter_label(year, quarter):
    return f"{('1st', '2nd', '3rd', '4th')[quarter - 1]} quarter {year}"


def months_late(due, on):
    """Each month or part of a month after the due date counts as one (see the note at the top)."""
    if on <= due:
        return 0
    n = (on.year - due.year) * 12 + (on.month - due.month)
    if on.day > due.day:
        n += 1
    return max(1, n)


def money_in(v):
    """A dollar amount from the form: '1,234.50', '$1234.5', '' -> (value or None, ok)."""
    t = s(v).replace("$", "").replace(",", "").strip()
    if not t:
        return 0.0, True
    if not re.fullmatch(r"\d{1,9}(\.\d{1,2})?", t):
        return None, False
    x = float(t)
    return (x, True) if x <= MAX_MONEY else (None, False)


def cents(x):
    return math.floor(x * 100 + 0.5 + 1e-9) / 100


def work_out(l1, l2, l3, due, filed_on):
    """Lines 4 to 7 (the form's own math is shown to the filer; this is the record)."""
    l4 = max(0.0, cents(l1 - l2 - l3))
    l5 = cents(l4 * TAX_RATE)
    m = months_late(due, filed_on)
    l6 = cents(LATE_FEE + l5 * INTEREST_RATE * m) if m else 0.0
    return l4, l5, l6, cents(l5 + l6), m


def money(x):
    return f"${x:,.2f}"


# ── Checking a return ─────────────────────────────────────────────────
def free_id(wanted, rows, on=None):
    used = {s(r.get("return_id")) for r in rows}
    if ID_RE.match(s(wanted)) and wanted not in used:
        return wanted
    m = re.match(r"^QTR-(\d{8})-", s(wanted))
    head = "QTR-" + (m.group(1) if m else (on or today()).strftime("%Y%m%d")) + "-"
    free = [f"{n:02d}" for n in range(100) if head + f"{n:02d}" not in used]
    if not free:
        free = [f"{n:03d}" for n in range(100, 1000) if head + f"{n:03d}" not in used]
    return head + secrets.choice(free)


def check_return(raw, on=None):
    """Returns (cleaned answers, marketplace files [(name, ext, bytes)], problems)."""
    on = on or today()
    problems = []
    f = raw.get("fields") if isinstance(raw.get("fields"), dict) else None
    if not f:
        return {}, [], ["no answers"]
    if s(f.get("website")):
        problems.append("the hidden box was filled in (a robot)")
    out = {}
    year = s(f.get("tax_year"))
    if not re.fullmatch(r"\d{4}", year) or int(year) not in (on.year - 1, on.year):
        problems.append("tax year")
    quarter = s(f.get("quarter"))
    if quarter not in ("1", "2", "3", "4"):
        problems.append("quarter")
    out["tax_year"], out["quarter"] = year, quarter
    for k, label, req in (("license_number", "Town license number", True),
                          ("business_name", "business name", True), ("business_address", "business address", True),
                          ("owner_name", "owner or resident manager", True), ("phone", "phone", True),
                          ("email", "email", True)):
        t = clean(f.get(k) if k != "license_number" else (f.get(k) or f.get("authorization_number")), LIMITS[k] + 1)
        if req and not t:
            problems.append(label)
        elif len(t) > LIMITS[k]:
            problems.append(label + " too long")
        elif k == "email" and t and not EMAIL_RE.match(t):
            problems.append("email")
        elif k == "phone" and t and not PHONE_RE.match(t):
            problems.append("phone")
        out[k] = t
    vals = {}
    for k, label in (("line1", "line 1"), ("line2", "line 2"), ("line3", "line 3")):
        x, ok = money_in(f.get(k))
        if not ok:
            problems.append(label)
        vals[k] = x or 0.0
    if vals["line2"] + vals["line3"] > vals["line1"] + 0.005:
        problems.append("lines 2 and 3 are more than line 1")
    if not (f.get("certify") is True or s(f.get("certify")).lower() in ("true", "yes", "on", "1")):
        problems.append("certification not checked")
    sig = raw.get("signature") if isinstance(raw.get("signature"), dict) else {}
    how = "Drawn" if s(sig.get("method")) == "drawn" else "Typed"
    signed = clean(sig.get("name") or f.get("signed_name"), LIMITS["signed_name"])
    if how == "Typed" and not signed:
        problems.append("signature")
    out["signed_name"], out["signed_how"] = signed, how
    files, total = [], 0
    for a in (raw.get("attachments") or []):
        if not isinstance(a, dict) or s(a.get("field")) != "marketplace_docs":
            continue
        ext = FILE_TYPES.get(s(a.get("type")).lower())
        try:
            data = base64.b64decode(s(a.get("data")), validate=True)
        except Exception:
            data = b""
        if not ext or not data or not any(data.startswith(m) for m in MAGIC[ext]):
            problems.append("marketplace statement: file type")
            continue
        if len(data) > MAX_FILE_BYTES:
            problems.append("marketplace statement: file too big")
            continue
        total += len(data)
        files.append((R.safe_filename(a.get("name"))[:80] or f"statement.{ext}", ext, data))
    if total > MAX_TOTAL_BYTES * 1.05:
        problems.append("statements too big together")
    if vals["line3"] > 0 and not files:
        problems.append("marketplace statement missing (line 3 is used)")
    form_total, _ = money_in(f.get("line7"))
    out.update({"line1_gross": vals["line1"], "line2_exempt": vals["line2"], "line3_marketplace": vals["line3"],
                "form_total": form_total if form_total is not None else ""})
    png = ""
    if how == "Drawn":
        try:
            png_bytes = base64.b64decode(s(sig.get("png")), validate=True)
            if png_bytes.startswith(b"\x89PNG") and len(png_bytes) < 500_000:
                png = png_bytes
        except (ValueError, TypeError):
            pass
        if not png:
            problems.append("drawn signature")
    out["_signature_png"] = png
    return out, files, problems


# ── Licenses ───────────────────────────────────────────────────────────
def norm_auth(v):
    return re.sub(r"[^A-Z0-9]", "", s(v).upper())


def reg_number(r):
    """A license's number in the register (license_number, or authorization_number as the register first had it)."""
    return s(r.get("license_number")) or s(r.get("authorization_number"))


def active_permits(rows, year):
    """Issued Short Term Rental licenses for a license year, by license number."""
    out = {}
    for r in rows:
        if s(r.get("status")) != "Issued" or not reg_number(r):
            continue
        if s(r.get("license_year")) != str(year):
            continue
        out[norm_auth(reg_number(r))] = r
    return out


# ── 1. Hub notes ──────────────────────────────────────────────────────
def process_notes(g, log, state, results):
    paper_scan.join(g, DRIVE_ID, NOTES)       # a paper return's scan, if the Hub sent it in pieces
    for it in sorted(g.children(NOTES), key=lambda x: x.get("name", "")):
        name = it.get("name", "")
        if "file" not in it or paper_scan.is_hub_file(name):    # scans wait beside their note
            continue
        m = NOTE_RE.match(name)
        try:
            note = json.loads(g.download(it["id"]).decode("utf-8-sig")) if m else {}
        except Exception:
            note = {}
        result = apply_note(log, state, note, g) if m else "Unexpected file name; nothing changed."
        print(f" Hub note: {result.split('.')[0]}")
        results.insert(0, {"key": m.group(1) if m else "", "at": now_stamp(), "result": result, "note": name})
        g.move(it["id"], NOTES, NOTES_DONE)


def file_scan(g, note, rid, year, q):
    """A paper return's scan (Luke, Jan 2, 2027: a spot for the scan wherever paper is an option), filed in the
       return's folder, Returns/<year>/Q<n>/<number>/. Returns (folder link, words for the result)."""
    name = s(note.get("scan"))
    if not name or g is None:
        return "", ""
    key = s(note.get("scan_key"))
    link, why = paper_scan.take(g, [NOTES], name, key, [RETURNS, str(year), f"Q{q}", rid], f"{rid} paper return")
    if why:
        return "", f" The scan wasn't saved: {why}."
    try:
        folder = folder_view_link(s((g.item(RETURNS, str(year), f"Q{q}", rid) or {}).get("webUrl")))
    except Exception:
        folder = ""
    return folder, " The scan is in its folder."


def apply_note(log, state, note, g=None):
    kind = s(note.get("kind"))
    stamp = now_stamp()
    if kind == "scan":
        # the scan of a paper return added after it was logged
        row = log.find(s(note.get("return_id")))
        if not row:
            return "No such return in the log."
        year, q = s(row.get("tax_year")), s(row.get("quarter"))
        folder, words = file_scan(g, note, s(row.get("return_id")), year, q)
        if not folder:
            return (words.strip() or "No scan came with the note.") + " Nothing changed."
        notes = s(row.get("notes"))
        log.write(row, {"folder_link": s(row.get("folder_link")) or folder,
                        "notes": (notes + "\n" if notes else "") + f"{stamp}: Paper return scan added"})
        return "Scan added." + words
    if kind in ("paid", "note", "void"):
        row = log.find(s(note.get("return_id")))
        if not row:
            return "No such return in the log."
        text = clean(note.get("note"), LIMITS["note"])
        notes = s(row.get("notes"))
        add = (lambda t: (notes + "\n" if notes else "") + f"{stamp}: {t}")
        if kind == "paid":
            log.write(row, {"status": "Paid", "paid": as_date(note.get("date")) and as_date(note.get("date")).isoformat()
                            or today().isoformat(), "payment_note": clean(note.get("payment_note"), LIMITS["payment_note"])})
            return "Marked paid."
        if kind == "void":
            log.write(row, {"status": "Void", "notes": add("Void" + (f": {text}" if text else ""))})
            return "Marked void."
        if not text:
            return "Nothing to add."
        log.write(row, {"notes": add(text)})
        return "Note added."
    if kind == "paper":
        # a paper return the Treasurer or Clerk got by mail, so the reminders know it came in
        year, q = s(note.get("tax_year")), s(note.get("quarter"))
        auth = clean(note.get("license_number") or note.get("authorization_number"), LIMITS["license_number"])
        got = as_date(note.get("received")) or today()
        if not re.fullmatch(r"\d{4}", year) or q not in ("1", "2", "3", "4") or not auth:
            return "A paper return needs the tax year, quarter and license number; nothing changed."
        total, ok = money_in(note.get("total"))
        rid = free_id("", log.rows, got)
        due = due_date(int(year), int(q))
        text = clean(note.get("note"), LIMITS["note"])
        folder, words = file_scan(g, note, rid, year, q)
        log.add_row({"return_id": rid, "received": got.isoformat(), "source": "Paper", "status": "Filed",
                     "tax_year": year, "quarter": q, "license_number": auth,
                     "business_name": clean(note.get("business_name"), LIMITS["business_name"]),
                     "line7_total": total if ok and s(note.get("total")) else "",
                     "days_late": max(0, (got - due).days), "folder_link": folder,
                     "notes": f"{stamp}: Paper return" + (f": {text}" if text else "") + (" (scan in its folder)" if folder else "")})
        return f"Paper return logged as {rid}." + words
    key = s(note.get("license_quarter") or note.get("permit_quarter"))
    if not re.fullmatch(r"[A-Z0-9]{1,40}\|\d{4}Q[1-4]", key):
        return "Unknown license or quarter; nothing changed."
    st = state.setdefault(key, {})
    if kind == "stop_reminders":
        st["stopped"] = stamp
        st["stopped_why"] = clean(note.get("note"), 200)
        return "Reminders stopped for this license and quarter."
    if kind == "resume_reminders":
        st.pop("stopped", None)
        st.pop("stopped_why", None)
        return "Reminders started again."
    if kind == "attorney_sent":
        st["attorney_sent"] = stamp
        return "Attorney letter request marked sent."
    return "Unknown kind of note; nothing changed."


# ── 2. Intake ─────────────────────────────────────────────────────────
def intake(g, log, permits_by_year, settings, alerts):
    for it in sorted((i for i in g.children(INCOMING) if "file" in i), key=lambda x: x.get("createdDateTime", "")):
        name = it.get("name", "")
        if not INCOMING_RE.match(name):
            print("   an unexpected file in Incoming goes to Rejected")
            g.move(it["id"], INCOMING, REJECTED)
            continue
        try:
            raw = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            raw = None
        if not isinstance(raw, dict):
            g.move(it["id"], INCOMING, REJECTED)
            continue
        filed_on = R.received_date(it)
        fields, files, problems = check_return(raw, filed_on)
        if problems:
            print(f"   a return was refused ({len(problems)} problem(s)); it goes to Rejected")
            alerts.append(("Refused", "", "A quarterly return from the website was refused: " + "; ".join(problems)
                           + ". It is in Short Term Rental Tax Returns/Incoming/Rejected."))
            g.move(it["id"], INCOMING, REJECTED)
            continue
        take_return(g, log, permits_by_year, settings, alerts, it, raw, fields, files, filed_on)


def folder_view_link(web_url):
    """Turns a folder's plain SharePoint address into the library's folder view
    (.../Shared Documents/Forms/AllItems.aspx?id=...). The plain address wouldn't open from the Treasurer
    email (Luke, Jan 1 2027); the view address is the one SharePoint itself shows for an open folder."""
    u = urllib.parse.urlsplit(web_url or "")
    parts = u.path.split("/")
    if not u.scheme or len(parts) < 5 or parts[1] not in ("sites", "teams"):
        return web_url or ""
    lib = "/".join(parts[:4])
    fid = urllib.parse.quote(urllib.parse.unquote(u.path), safe="")
    return f"{u.scheme}://{u.netloc}{lib}/Forms/AllItems.aspx?id={fid}"


def take_return(g, log, permits_by_year, settings, alerts, it, raw, fields, files, filed_on):
    wanted = s(raw.get("return_id"))
    rid = free_id(wanted, log.rows, filed_on)
    year, q = int(fields["tax_year"]), int(fields["quarter"])
    due = due_date(year, q)
    l4, l5, l6, l7, m = work_out(fields["line1_gross"], fields["line2_exempt"], fields["line3_marketplace"], due, filed_on)
    permit = permits_by_year(year).get(norm_auth(fields["license_number"]))
    folder = [RETURNS, str(year), f"Q{q}", rid]
    g.ensure_folder(*folder)
    saved = []
    for n, (fname, ext, data) in enumerate(files, start=1):
        nm = f"{rid} statement {n}.{ext}" if not fname.lower().endswith("." + ext) else f"{rid} {fname}"
        g.upload(folder + [nm], data, {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}[ext])
        saved.append(nm)
    png = fields.pop("_signature_png", "")
    if png:
        g.upload(folder + [f"{rid} signature.png"], png, "image/png")
    row = dict(fields)
    row.update({"return_id": rid, "received": filed_on.isoformat(), "source": "Online", "status": "Filed",
                "license_matched": "Yes" if permit else "No", "line4_taxable": l4, "line5_tax": l5, "line6_late": l6,
                "line7_total": l7, "days_late": max(0, (filed_on - due).days), "marketplace_files": "; ".join(saved),
                "intake_file": it.get("name", "")})
    try:
        row["folder_link"] = folder_view_link(s((g.item(*folder) or {}).get("webUrl")))
    except Exception:
        row["folder_link"] = ""
    g.upload(folder + [f"{rid} answers.json"],
             json.dumps({"return_id": rid, "form_number": wanted, "received": row["received"],
                         "fields": {k: v for k, v in row.items() if k not in ("folder_link", "intake_file")}},
                        indent=1).encode("utf-8"), "application/json")
    log.add_row(row)
    print(f" Logged {rid}" + (" (renumbered)" if rid != wanted else "") + f", {quarter_label(year, q)}"
          + ("" if permit else ", license not matched"))
    alerts.append(("New return", rid, (("Renumbered from " + wanted + ". ") if rid != wanted else "")
                   + ("" if permit else "The license number isn't an issued Short Term Rental license for that year. ")))
    send_receipt(g, log, settings, row, wanted if rid != wanted else "")
    send_treasurer(g, log, settings, row, folder, saved)
    g.move(it["id"], INCOMING, PROCESSED)


# ── Emails ────────────────────────────────────────────────────────────
def wrap(headline, body_html, banner="", footer=True):
    """The records emails' frame, with "Short Term Rental Tax" in the band and the Treasurer in the footer."""
    foot = (f'Town of Winchester &middot; {escape(R.TOWN_ADDR)}<br>{CONTACT_TITLE} &middot; {CONTACT_PHONE} &middot; '
            f'<a href="mailto:{CONTACT_EMAIL}" style="color:#00505A;">{CONTACT_EMAIL}</a>')
    html = R.wrap(headline, body_html, banner).replace(">Public Records Request<", ">Short Term Rental Tax<")
    i, j = html.rfind('<div style="background:#F5F2EC;'), html.rfind("</div></div></body>")
    if footer and i > 0 and j > i:
        html = html[:i] + ('<div style="background:#F5F2EC;padding:16px 26px;color:#6b5f3e;font-size:11px;'
                           'line-height:1.55;text-align:center;">' + foot) + html[j:]
    return html


def test_banner(real_to):
    return ('<div style="background:#FFF4CC;border:2px solid #B08A00;margin:0;padding:12px 26px;color:#5a4500;'
            'font-size:14px;line-height:1.45;"><strong>Test mode:</strong> this email would have gone to '
            f'{escape(real_to)}. It came to you instead. Short Term Rental tax returns are still in test mode '
            '(settings.json in Internal Only/Short Term Rental Tax Returns).</div>')


def contact_signature():
    return ('<p style="margin-top:22px;margin-bottom:10px;">Sincerely,</p>'
            '<div style="font-family:Electrolize,Aptos,Calibri,Helvetica,sans-serif;font-size:12pt;color:#000;line-height:1.35;">'
            f'<b>{CONTACT_TITLE}</b><br>Town of Winchester<br>Vilas County, WI<br>{CONTACT_PHONE}<br>'
            f'<a href="mailto:{CONTACT_EMAIL}" style="color:#00505A;text-decoration:none;">{CONTACT_EMAIL}</a></div>')


def send(g, settings, to_addr, subject, headline, body, cc=()):
    """Sends to to_addr (and cc), or to the Clerk alone while test mode is on."""
    if settings.get("test_mode", True):
        real = to_addr + (" (copy to " + ", ".join(cc) + ")" if cc else "")
        return g.send_mail(TEST_TO, "[TEST] " + subject, wrap(headline, body, test_banner(real)))
    return g.send_mail(to_addr, subject, wrap(headline, body), cc=tuple(cc))


def lines_table(row):
    def tr(n, label, key, bold=False):
        v = row.get(key)
        w = "700" if bold else "400"
        return (f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;">{n}</td>'
                f'<td style="padding:4px 14px 4px 0;font-weight:{w};">{escape(label)}</td>'
                f'<td style="padding:4px 0;text-align:right;font-weight:{w};">{money(float(v or 0))}</td></tr>')
    return ('<table style="border-collapse:collapse;font-size:14px;margin:8px 0;">'
            + tr(1, "Gross room receipts", "line1_gross") + tr(2, "Exempt sales", "line2_exempt")
            + tr(3, "Receipts where a marketplace paid the tax", "line3_marketplace")
            + tr(4, "Taxable room receipts", "line4_taxable") + tr(5, "Gross tax (4.5%)", "line5_tax")
            + tr(6, "Late fee and interest", "line6_late") + tr(7, "Total tax due", "line7_total", True) + "</table>")


def send_receipt(g, log, settings, row, old_number):
    rid = s(row.get("return_id"))
    year, q = int(row["tax_year"]), int(row["quarter"])
    total = float(row.get("line7_total") or 0)
    first = s(row.get("owner_name")).split(" ")[0] or "there"
    renum = (f"<p>The website showed {escape(old_number)}, but another return had that number, so yours is "
             f"<strong>{escape(rid)}</strong>.</p>" if old_number else "")
    differs = ""
    ft = row.get("form_total")
    if ft not in ("", None) and abs(float(ft) - total) > 0.009:
        differs = (f"<p>The total on the website was {money(float(ft))}. The amount above is the one on record; "
                   "the Treasurer will contact you if anything needs a second look.</p>")
    pay = (f"<p><strong>Please mail a check or money order for {money(total)}</strong>, payable to the Town of "
           f"Winchester, to the Town Treasurer, 7228 County Hwy W, Winchester, WI 54557, or drop it off at Town Hall. "
           f"<strong>Write {escape(rid)} on your check&#8217;s memo line.</strong></p>" if total > 0
           else "<p>No tax is due for this quarter, so there&#8217;s nothing to pay.</p>")
    body = (f"<p>Hi {escape(first)},</p><p>The Town received your Short Term Rental tax return for the "
            f"{escape(quarter_label(year, q))}. Your return number is <strong>{escape(rid)}</strong>.</p>{renum}"
            + lines_table(row) + differs + pay
            + "<p>You filed online, so you don&#8217;t need to mail a paper copy of the return.</p>"
            + f"<p>Questions? Call the {CONTACT_TITLE} at {CONTACT_PHONE} or email {CONTACT_EMAIL}.</p>"
            + contact_signature())
    if send(g, settings, s(row.get("email")), f"Quarterly return {rid} received", "Quarterly return received", body):
        log.write(row, {"receipt_sent": now_stamp()})


def send_treasurer(g, log, settings, row, folder, saved):
    rid = s(row.get("return_id"))
    year, q = int(row["tax_year"]), int(row["quarter"])
    link = s(row.get("folder_link"))
    def tr(label, key):
        v = s(row.get(key))
        return (f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;">{escape(label)}</td>'
                f'<td style="padding:4px 0;">{escape(v)}</td></tr>') if v else ""
    body = (f"<p>A quarterly return came in online for the {escape(quarter_label(year, q))}.</p>"
            '<table style="border-collapse:collapse;font-size:14px;margin:8px 0;">'
            + tr("Return number", "return_id") + tr("License number", "license_number")
            + tr("License on record", "license_matched") + tr("Business", "business_name")
            + tr("Address", "business_address") + tr("Owner or manager", "owner_name") + tr("Phone", "phone")
            + tr("Email", "email") + tr("Days late", "days_late") + tr("Statements", "marketplace_files") + "</table>"
            + lines_table(row)
            + (f'<p><a href="{escape(link)}" style="color:#00505A;">Open its folder</a> (answers and statements).</p>'
               if link else "")
            + "<p>The filer was asked to mail or drop off a check or money order with the return number on the memo line.</p>")
    if send(g, settings, TREASURER_TO, f"Quarterly return {rid}: {quarter_label(year, q)}", "New quarterly return", body):
        log.write(row, {"treasurer_sent": now_stamp()})


# ── 3. Reminders and the attorney request ─────────────────────────────
def reminder_email(step, permit, year, q, due, today_):
    name = s(permit.get("owner_name")).split(" ")[0] or "there"
    prop = s(permit.get("property_name")) or s(permit.get("property_address"))
    auth = s(permit.get("license_number"))
    late = f"{money(LATE_FEE)} late fee plus interest of 1% a month on the unpaid balance"
    lead = {1: f"Your Short Term Rental tax return for the {quarter_label(year, q)} was due {R.short_date(due)}, and "
               "we haven&#8217;t received it yet.",
            2: f"This is a second reminder: your Short Term Rental tax return for the {quarter_label(year, q)} was due "
               f"{R.short_date(due)} and still hasn&#8217;t been received.",
            3: f"This is a final notice: your Short Term Rental tax return for the {quarter_label(year, q)} was due "
               f"{R.short_date(due)} and still hasn&#8217;t been received."}[step]
    extra = ("<p>Under Section VI.B of Ordinance 2026-08, a late or missing return can lead to cancellation of your "
             "Short Term Rental license. If the return isn&#8217;t filed within 15 days, the matter will be referred to "
             "the Town&#8217;s attorney.</p>" if step == 3 else "")
    body = (f"<p>Hi {escape(name)},</p><p>{lead}</p>"
            '<table style="border-collapse:collapse;font-size:14px;margin:8px 0;">'
            f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;">Property</td><td>{escape(prop)}</td></tr>'
            f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;">License number</td><td>{escape(auth)}</td></tr>'
            "</table>"
            f"<p>A return is required every quarter, even if no tax is due. Returns filed after the due date owe a {late} "
            "(Ordinance 2026-08, Section VI.B).</p>"
            "<p>The quickest way is to file online on the Short-Term Rental page at winchesterwi.com. You can also "
            f'<a href="{PAPER_URL}" style="color:#00505A;">print the paper return</a> and mail it with your check to the '
            "Town Treasurer, 7228 County Hwy W, Winchester, WI 54557, or drop both off at Town Hall.</p>" + extra
            + f"<p>Questions? Call the {CONTACT_TITLE} at {CONTACT_PHONE} or email {CONTACT_EMAIL}.</p>"
            + "<p>If you&#8217;ve already sent it, thank you, and please disregard this email.</p>" + contact_signature())
    subj = {1: "Reminder", 2: "Second reminder", 3: "Final notice"}[step]
    return f"{subj}: Short Term Rental tax return for the {quarter_label(year, q)}", subj, body


def attorney_email(items, today_):
    rows = ""
    for p, y, q, due, sent in items:
        rows += (f"<tr><td style='padding:4px 10px 4px 0;'>{escape(s(p.get('owner_name')))}</td>"
                 f"<td style='padding:4px 10px 4px 0;'>{escape(s(p.get('property_address')) or s(p.get('property_name')))}</td>"
                 f"<td style='padding:4px 10px 4px 0;'>{escape(reg_number(p))}</td>"
                 f"<td style='padding:4px 10px 4px 0;'>{escape(quarter_label(y, q))}</td>"
                 f"<td style='padding:4px 0;'>{escape(R.short_date(due))}</td></tr>")
        if sent:
            rows += (f"<tr><td></td><td colspan='4' style='padding:0 0 6px 0;color:#555;font-size:13px;'>"
                     f"Reminders sent {escape(', '.join(sent))}</td></tr>")
    return (f"<p>Hi Greg,</p><p>The Town hasn&#8217;t received the Short Term Rental tax return listed below, after three "
            "reminders. Could you please send a letter to the license holder about the missing return under Ordinance "
            "2026-08?</p>"
            "<table style='border-collapse:collapse;font-size:14px;margin:8px 0;'>"
            "<tr><th style='text-align:left;padding:4px 10px 4px 0;'>Owner</th><th style='text-align:left;padding:4px 10px 4px 0;'>Property</th>"
            "<th style='text-align:left;padding:4px 10px 4px 0;'>License</th><th style='text-align:left;padding:4px 10px 4px 0;'>Quarter</th>"
            "<th style='text-align:left;padding:4px 0;'>Due</th></tr>" + rows + "</table>"
            "<p>Let me know if you need anything else from the Town.</p>" + R.signature())


def reminders(g, permit_rows, log, state, settings, alerts, today_=None):
    today_ = today_ or today()
    start = as_date(settings.get("reminders_from")) or REMINDERS_FROM
    stamp = today_.isoformat() + now_stamp()[10:]
    filed = {}
    for r in log.rows:
        if s(r.get("status")) == "Void":
            continue
        filed[f"{norm_auth(r.get('license_number'))}|{s(r.get('tax_year'))}Q{s(r.get('quarter'))}"] = True
    attorney_items = []
    for year in (today_.year - 1, today_.year):
        permits = active_permits(permit_rows, year)
        for auth, p in permits.items():
            for q in (1, 2, 3, 4):
                due = due_date(year, q)
                days = (today_ - due).days
                if days < REMINDER_DAYS[0] or due < start:
                    continue
                key = f"{auth}|{year}Q{q}"
                if filed.get(key):
                    continue
                st = state.setdefault(key, {})
                if st.get("stopped"):
                    continue
                to = s(p.get("owner_email"))
                # one reminder per run: the highest step that is due and hasn't gone out
                for step in (3, 2, 1):
                    if days >= REMINDER_DAYS[step - 1] and not st.get(f"r{step}"):
                        if step > 1 and not st.get(f"r{step - 1}"):
                            continue           # the earlier one goes first (a license added late starts at 1)
                        last = as_date(st.get(f"r{step - 1}")) if step > 1 else None
                        if last and (today_ - last).days < MIN_GAP_DAYS:
                            break
                        if not EMAIL_RE.match(to):
                            if not st.get("no_email"):
                                st["no_email"] = stamp
                                alerts.append(("No email", "", f"License {reg_number(p)} has no "
                                               f"email address on file, so its {quarter_label(year, q)} reminders can't go out."))
                            break
                        subj, head, body = reminder_email(step, p, year, q, due, today_)
                        if send(g, settings, to, subj, head, body):
                            st[f"r{step}"] = stamp
                            print(f" Reminder {step} sent for a {quarter_label(year, q)} return")
                        break
                if days >= ATTORNEY_DAYS and st.get("r3") and not st.get("attorney_drafted"):
                    # wait 15 days after the final notice, however late it went out
                    r3 = as_date(st.get("r3"))
                    if r3 and (today_ - r3).days < ATTORNEY_DAYS - REMINDER_DAYS[2]:
                        continue
                    sent = [R.short_date(st[k]) for k in ("r1", "r2", "r3") if st.get(k)]
                    attorney_items.append((key, p, year, q, due, sent))
    for key, p, year, q, due, sent in attorney_items:
        body = attorney_email([(p, year, q, due, sent)], today_)
        subj = f"Town of Winchester: missing Short Term Rental tax return, {quarter_label(year, q)}"
        if settings.get("test_mode", True):
            link = g.draft_mail(TEST_TO, [], "[TEST] " + subj,
                                wrap("Letter request", body, test_banner(f"{ATTORNEY_TO} (copy to {ATTORNEY_CC})")))
        else:
            link = g.draft_mail(ATTORNEY_TO, [ATTORNEY_CC], subj, body)
        if link:
            state[key]["attorney_drafted"] = stamp
            alerts.append(("Attorney request", "", f"A letter request to {ATTORNEY_NAME} for license "
                           f"{reg_number(p)}, {quarter_label(year, q)}, is in your Outlook Drafts. "
                           "Read it over and send it when you're ready, then mark it sent in the Clerk Hub."))
        else:
            alerts.append(("Attorney request", "", f"The letter request for license {reg_number(p)}, "
                           f"{quarter_label(year, q)}, couldn't be saved in your Drafts. It will try again next run."))


# ── 4. Clerk email ────────────────────────────────────────────────────
def clerk_email(g, log, alerts):
    if not alerts:
        return
    lis = []
    for a, rid, text in alerts:
        row = log.find(rid) if rid else None
        if a == "New return" and row:
            year, q = int(row["tax_year"]), int(row["quarter"])
            lis.append(f'<li style="margin-bottom:10px;"><strong>Return {escape(rid)}</strong>: '
                       f"{escape(s(row.get('business_name')))}, {escape(quarter_label(year, q))}, "
                       f"{money(float(row.get('line7_total') or 0))} due"
                       + (f" <span style='color:#7a5a00;'>({escape(text.strip())})</span>" if text.strip() else "") + "</li>")
        else:
            lis.append(f'<li style="margin-bottom:10px;"><strong>{escape(a)}</strong>: {escape(text)}</li>')
    html = wrap("Short Term Rental tax returns", f'<ul style="padding-left:20px;">{"".join(lis)}</ul>'
                f"<p>{R.button(HUB_URL, 'Open the Clerk Hub')}</p>")
    g.send_mail(ALERT_TO, f"Short Term Rental tax returns: {len(alerts)} item(s)", html, reply_to=R.CLERK_EMAIL)


# ── 5. What the Hub shows (no amounts: just filed or not, paid or not, reminders) ──
def write_view(g, log, permit_rows, state, settings, results, today_=None):
    today_ = today_ or today()
    old = {}
    it = g.item(VIEW_FILE)
    if it and it.get("id"):
        try:
            old = json.loads(g.download(it["id"]).decode("utf-8"))
        except Exception:
            old = {}
    by_key = {}
    for r in log.rows:
        if s(r.get("status")) == "Void":
            continue
        k = f"{norm_auth(r.get('license_number'))}|{s(r.get('tax_year'))}Q{s(r.get('quarter'))}"
        by_key.setdefault(k, r)
    permits = []
    for year in (today_.year - 1, today_.year):
        for auth, p in active_permits(permit_rows, year).items():
            quarters = []
            for q in (1, 2, 3, 4):
                key = f"{auth}|{year}Q{q}"
                r = by_key.get(key)
                st = state.get(key, {})
                due = due_date(year, q)
                if r:
                    status = "Paid" if s(r.get("status")) == "Paid" else "Filed"
                elif st.get("stopped"):
                    status = "Reminders stopped"
                elif today_ <= due:
                    status = "Not due yet"
                elif st.get("attorney_sent"):
                    status = "Attorney letter sent"
                elif st.get("attorney_drafted"):
                    status = "Attorney request drafted"
                elif st.get("r3"):
                    status = "Reminder 3 sent"
                elif st.get("r2"):
                    status = "Reminder 2 sent"
                elif st.get("r1"):
                    status = "Reminder 1 sent"
                else:
                    status = "Not filed"
                quarters.append({"quarter": q, "due": due.isoformat(), "status": status, "key": key,
                                 "return_id": s(r.get("return_id")) if r else "",
                                 "filed": s(r.get("received")) if r else "", "late": bool(r and int(s(r.get("days_late")) or 0) > 0)})
            permits.append({"year": year, "license_number": reg_number(p),
                            "property_name": s(p.get("property_name")), "owner_name": s(p.get("owner_name")),
                            "quarters": quarters})
    unmatched = [{"return_id": s(r.get("return_id")), "license_number": s(r.get("license_number")),
                  "quarter": f"{s(r.get('tax_year'))}Q{s(r.get('quarter'))}"}
                 for r in log.rows if s(r.get("license_matched")) == "No" and s(r.get("status")) != "Void"][:50]
    kept = [x for x in (old.get("results") or []) if isinstance(x, dict)]
    view = {"generated": now_stamp(), "test_mode": bool(settings.get("test_mode", True)), "licenses": permits,
            "unmatched_returns": unmatched, "results": (results + kept)[:60],
            "log_link": s((log.item or {}).get("webUrl"))}
    g.upload([VIEW_FILE], json.dumps(view, indent=1).encode("utf-8"), "application/json")


# ── Settings and state ────────────────────────────────────────────────
def load_json(g, name, default):
    it = g.item(name)
    if not it or not it.get("id"):
        return default
    try:
        return json.loads(g.download(it["id"]).decode("utf-8-sig"))
    except Exception:
        return default


def load_settings(g):
    j = load_json(g, SETTINGS_FILE, {})
    j = j if isinstance(j, dict) else {}
    return {"test_mode": j.get("test_mode") is not False, "reminders_from": s(j.get("reminders_from"))}


def main():
    print("Quarterly returns run" + (" (dry run)" if DRY_RUN else ""))
    g = Graph()
    g.ensure_base()
    for parts in ([INCOMING], [INCOMING, PROCESSED], [INCOMING, REJECTED], [NOTES], [NOTES, NOTES_DONE], [RETURNS]):
        g.ensure_folder(*parts)
    settings = load_settings(g)
    print("Test mode is " + ("on" if settings["test_mode"] else "off"))
    if not g.item(SETTINGS_FILE) and not DRY_RUN:
        g.upload([SETTINGS_FILE], json.dumps({"test_mode": True}, indent=1).encode("utf-8"), "application/json")
    state = load_json(g, STATE_FILE, {})
    state = state if isinstance(state, dict) else {}
    log = Log(g)
    try:
        permit_rows = g.permit_rows()
    except Exception as e:
        print(f" ! the license register couldn't be read ({type(e).__name__}); reminders skipped this run")
        permit_rows = None
    alerts, results = [], []
    steps = (("hub notes", lambda: process_notes(g, log, state, results)),
             ("intake", lambda: intake(g, log, lambda y: active_permits(permit_rows or [], y), settings, alerts)),
             ("reminders", lambda: permit_rows is not None and reminders(g, permit_rows, log, state, settings, alerts)),
             ("clerk email", lambda: clerk_email(g, log, alerts)),
             ("hub view", lambda: write_view(g, log, permit_rows or [], state, settings, results)))
    failed = False
    for name, fn in steps:
        try:
            fn()
        except Exception as e:          # keep going; one bad step shouldn't stop the rest
            failed = True
            print(f" ! {name} failed: {type(e).__name__}")
    if not DRY_RUN:
        g.upload([STATE_FILE], json.dumps(state, indent=1, sort_keys=True).encode("utf-8"), "application/json")
    print("Done")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
