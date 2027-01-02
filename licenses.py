"""
licenses.py: applications, emails and issued copies for the Town's licenses
(everything except dogs, which stay in dog_licenses.py).

The settings for each license (questions, files, fee, pay link, term, checks,
number format, form PDF) are in license_types.py. This script does the same steps
for every license that is turned on there:

  1. INTAKE: the website form sends the application to Make, which saves it as
     <application number>.json in SharePoint
     (Records Archive > Permits > 2026 and Newer > License Applications > Incoming)
     and starts this workflow. Each new file is checked (required answers, lengths,
     email, attachment type and size). A good one:
       - saves each attached file to License Applications/<license>/<year>/
       - prints the answers onto the Town's own form and saves that PDF beside them
       - adds a row at the top of the license's table in License Register.xlsx
       - moves the .json to Incoming/Processed
     A file that fails the checks moves to Incoming/Rejected and the Clerk is emailed.
  2. CONFIRMATION: emails the applicant "We received your application" with the
     pay link (while payment is still pending) and a copy of their filled form.
  3. ISSUE: when payment_status is Paid and every check column for that license
     (for accommodations: clerk_validated and treasurer_validated) has a date or
     initials, it gives the next number, sets status Issued, reprints the form
     with the Town's section filled in, saves it, and emails it to the owner.
     Licenses with "handover" set (operator's licenses) aren't emailed: the PDF is
     saved for printing, Make posts "ready" to the Licenses chat in Teams, and the
     Clerk records in the Clerk Hub how the holder was contacted, can send them a
     ready-for-pickup email, and records when it was picked up or mailed.
  4. RENEWAL REMINDER: on and after the license's reminder date, emails each holder
     of an issued license that ends this year who hasn't applied for next year.
  5. CLERK EMAILS: one email when something new needs the Clerk, and one each
     weekday morning while anything still waits.
  0. CLERK HUB NOTES (first): the Clerk Hub's Licenses tab saves notes in
     License Applications/Requests (mark paid, check done, resend, contacted, ready
     email, handed over); each is applied to the
     register and filed in Requests/Processed with its result.

The register (License Register.xlsx in 2026 and Newer) is created on the first run,
with one sheet and table per license. Missing columns are added at the far right.
The Clerk works in the register directly: set payment_status to Paid (and
payment_type, payment_date, check_number), and type a date or initials in the
check columns. To re-send an issued copy: clear license_sent for that row. To make an issued
copy again without emailing or posting anything (for example one that's no longer under Recently
issued in the Clerk Hub): the Hub's "Find an issued license" > Make it again saves a remake note.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public.
This script never commits anything and only prints application numbers,
never names, addresses or emails.

Runs from .github/workflows/licenses.yml. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID,
AZURE_CLIENT_SECRET (existing secrets). DRY_RUN=1 builds everything but sends and
writes nothing. LOCAL_TEST=1 is used by the tests only.
"""

import io
import os
import re
import random
import sys
import json
import base64
import urllib.parse
from datetime import datetime, date, timedelta
from html import escape

import requests

from license_types import LICENSE_TYPES
import hub_pieces   # files the Clerk Hub sends in pieces (attachments up to 3 MB)

# ── Settings (successor-editable) ─────────────────────────────────────
DRIVE_ID        = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67"  # Records Archive > Permits
FOLDER          = "2026 and Newer"
REGISTER_NAME   = "License Register.xlsx"            # in FOLDER (created on the first run)
APPS_FOLDER     = "License Applications"             # in FOLDER
INCOMING        = "Incoming"                         # in APPS_FOLDER: where Make saves new applications
PROCESSED       = "Processed"                        # in INCOMING
REJECTED        = "Rejected"                         # in INCOMING
ALERT_STATE     = "clerk-alerts.json"                # in APPS_FOLDER
REQUESTS        = "Requests"                         # in APPS_FOLDER: notes the Clerk Hub saves
REQUESTS_DONE   = "Processed"                        # in REQUESTS: each note, with what was done
SIGNATURE_FOLDER = "Dog License Certificates"        # the Clerk's signature and name files (same as dogs)
SIGNATURE_FILE  = "Clerk signature.png"
CLERK_NAME_FILE = "Clerk name.txt"
TREASURER_SIGNATURE_FILE = "Treasurer signature.png"  # printed on the Short-Term Rental License (Dec 31, 2026)

SEND_FROM   = "luke@winchester.wi.gov"    # real mailbox (clerk@ is a forward, not a mailbox)
ALERT_TO    = "clerk@winchester.wi.gov"   # change when notify@winchester.wi.gov is live
ALERT_HOUR, ALERT_LATEST, ALERT_WEEKDAYS = 9, 12, (0, 1, 2, 3, 4)
CLERK_EMAIL = "clerk@winchester.wi.gov"
CLERK_PHONE = "715-686-2123"


def contact(cfg):
    """Who an applicant contacts about this license: the license's own "contact" in license_types.py
       (Short Term Rental: the Town Treasurer, Dec 31, 2026), or the Clerk."""
    c = cfg.get("contact") or {}
    return {"title": c.get("title", ""), "phone": c.get("phone", CLERK_PHONE), "email": c.get("email", CLERK_EMAIL)}


def questions(cfg):
    c = contact(cfg)
    if c["title"]:
        return (f"<p>For any questions, please call {escape(c['title'])} at {escape(c['phone'])} or email "
                f'<a href="mailto:{escape(c["email"])}">{escape(c["email"])}</a>.</p>')
    return f"<p>For any questions, please call {escape(c['phone'])} or reply to this email.</p>"
TOWN_ADDR   = "7228 CTH W, Winchester, WI 54557"
# Make's webhook (same one the website forms use): "license_ready_notice" posts to the
# Licenses chat in Teams when a handed-over license is ready
MAKE_HOOK   = "https://hook.us2.make.com/gatf2jagb2qfxkmczko6gugq2qx80uxr"

MAX_FILE_BYTES  = 3_500_000          # each attachment, same as the dog form
MAX_TOTAL_BYTES = 3_500_000          # all attachments together (Make's request size)
FILE_TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png",
              "image/heic": "heic", "image/heif": "heif"}
MAGIC = {"pdf": [b"%PDF"], "jpg": [b"\xff\xd8\xff"], "png": [b"\x89PNG"],
         "heic": [b"ftyp"], "heif": [b"ftyp"]}

GRAPH   = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[0-9()+.\- x]{7,30}$")
_PHONE_EXT = re.compile(r"^(.*?)[\s,]*(?:x|ext\.?|extension)\s*(\d{1,6})\s*$", re.I)


def format_phone(value):
    """123-456-7890 (with ' ext. N' kept) for a 10-digit US number or 1 + 10 digits;
       None when it isn't one, so the caller can keep what was typed (Luke, Dec 17, 2026)."""
    text = s(value)
    ext = ""
    m = _PHONE_EXT.match(text)
    if m:
        text, ext = m.group(1), f" ext. {m.group(2)}"
    if not text or re.search(r"[A-Za-z]", text):
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01":
        return None
    return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}{ext}"

BASE_COLUMNS = ["application_id", "submitted", "source", "status"]
PAY_METHODS = {"Cash": "Cash", "Check": "Check", "QuickBooks": "Online (QuickBooks)"}   # Clerk Hub choices
# Application numbers end in two digits (Luke, Dec 27 2026): OPR-YYMMDD-NN for operator's
# licenses, PREFIX-YYYYMMDD-NN for the rest. The older endings (OPR-261218-KM and
# ACC-20261218-AB12) stay valid for applications already sent in.
ID_TAIL = r"(?:\d{6}-(?:\d{2,3}|[A-Z]{2})|\d{8}-(?:\d{2,3}|[A-Z0-9]{4}))"
REQUEST_NAME_RE = re.compile(r"^request-([A-Z]{3}-" + ID_TAIL + r")-(\d{1,15})\.json$")
STATE_COLUMNS = ["payment_status", "payment_type", "payment_date", "check_number", "fee",
                 "issued_date", "expires", "attachments", "application_pdf", "issued_pdf",
                 "confirmation_sent", "license_sent", "renewal_notice_sent", "clerk_notes"]
# Only for licenses handed over in person or by mail ("handover" in license_types.py)
HANDOVER_COLUMNS = ["contacted", "ready_email_sent", "handed_over"]
# Only for licenses emailed and also mailed as a formal copy ("mail_copy", Short Term Rental, Dec 31, 2026)
MAIL_COPY_COLUMNS = ["license_pdf", "mailed"]
# Paper applications typed in from the Clerk Hub (Luke, Dec 18, 2026: "i don't want to invent
# signatures"): these answers are never filled in for the applicant.
PAPER_SKIP_FIELDS = ("signed_name",)
# The scan of a paper form, saved by the Clerk Hub in Requests beside its note
# paper-<number>-<time>.pdf for the form itself, paper-<number>-<time>-<attachment key>.pdf for the others
PAPER_SCAN_RE = re.compile(r"^paper-([A-Z]{3}-" + ID_TAIL + r")-(\d{1,15})(?:-([a-z_]{1,30}))?\.(pdf|jpg|png)$")
PAPER_MAX_AGE_DAYS = 366     # a received date older than this is refused as a typo
READY_QUEUED = "Queued"          # ready_email_sent while the email waits for this run


# ── Small helpers ─────────────────────────────────────────────────────
def s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = s(v).lstrip("'")
    if not t:
        return None
    if re.fullmatch(r"\d{4,5}(\.\d+)?", t):              # Excel serial number
        return (datetime(1899, 12, 30) + timedelta(days=float(t))).date()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M"):
        try:
            return datetime.strptime(t[:16], fmt).date()
        except ValueError:
            pass
    return None


def fmt_date(v):
    d = as_date(v)
    return d.strftime("%B %-d, %Y") if d else s(v)


def money(v):
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return s(v)


def chicago_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Chicago")).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def now_stamp():
    return chicago_now().strftime("%Y-%m-%d %H:%M")


def today():
    return chicago_now().date()


def col_letter(i):  # 0-based
    out, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def safe_filename(t):
    return re.sub(r"[^A-Za-z0-9 ._-]+", "", t).strip()[:80] or "file"


def path_url(*parts):
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


def cell(v):
    """A value as it goes into Excel: text that Excel would read as a formula or a number
       (phone, ZIP, permit numbers) gets a leading apostrophe."""
    t = s(v)
    if t and (t[0] in "=+-@" or re.fullmatch(r"[0-9 ()+.\-]+", t)):
        return "'" + t
    return t


def norm(v):
    return re.sub(r"\s+", " ", s(v).lower().lstrip("'")).strip()


def columns_for(cfg):
    names = BASE_COLUMNS + [f[0] for f in cfg["fields"] if f[2] != "check"]
    # license_year is set at intake for every license; it is listed here so it is kept in the
    # register even when the form doesn't ask for it (operator's licenses)
    names += ["license_year", "certified"] + [c for c, _ in cfg["checks"]] + [cfg["number_column"]] + STATE_COLUMNS
    if cfg.get("handover"):
        names += HANDOVER_COLUMNS
    if cfg.get("mail_copy"):
        names += MAIL_COPY_COLUMNS
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def license_year_for(cfg, d):
    m, dd = cfg["term"]["next_year_from"]
    return d.year + 1 if (d.month, d.day) >= (m, dd) else d.year


def year_for_application(cfg, vals, applied):
    """The license year an application is for: the one running on the day it arrived, or the
       next one when its answers match the license type's "next_year_if" (operator's licenses:
       a renewal from someone who already holds a license for the current year)."""
    year = license_year_for(cfg, applied)
    rule = cfg.get("next_year_if")
    if rule and all(s(vals.get(k)) == v for k, v in rule.items()):
        year += 1
    return year


def expires_for(cfg, year):
    if cfg["term"].get("kind") == "june30":          # e.g. operator's licenses: July 1 to June 30
        return date(int(year), 6, 30)
    return date(int(year), 12, 31)


def period_label(cfg, year):
    """How the license year reads to people: 2027 for a calendar year, 2026-27 for a
       license that runs July 1, 2026 to June 30, 2027 (stored as 2027, the year it ends)."""
    y = s(year)
    if cfg["term"].get("kind") == "june30" and re.fullmatch(r"\d{4}", y):
        return f"{int(y) - 1}-{y[-2:]}"
    return y


def received_date(item):
    """The Chicago date SharePoint got the application file (not the date the website
       sent, which the applicant could change, and not the day this run picked it up)."""
    t = s(item.get("createdDateTime"))
    try:
        from zoneinfo import ZoneInfo
        d = datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo("UTC"))
        return d.astimezone(ZoneInfo("America/Chicago")).date()
    except Exception:
        return today()


def fee_for(cfg, year, applied):
    """The fee for an application. With "fee_proration": "monthly" (operator's licenses),
       the yearly fee x the months left in the license period, counting the month applied
       in through June, / 12, rounded to the cent at the end: $20 in December = 20 x 7 / 12
       = $11.67. Never more than the full fee."""
    full = float(cfg["fee"])
    if cfg.get("fee_proration") != "monthly":
        return full
    end = expires_for(cfg, year)
    months = (end.year * 12 + end.month) - (applied.year * 12 + applied.month) + 1
    months = max(1, min(12, months))
    return round(full * months / 12 + 1e-9, 2)


def age_on(born, d):
    return d.year - born.year - ((d.month, d.day) < (born.month, born.day))


def ordinal(n):
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# ── Graph ─────────────────────────────────────────────────────────────
class Graph:
    def __init__(self):
        r = requests.post(
            f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
            data={"client_id": os.environ["AZURE_CLIENT_ID"],
                  "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                  "grant_type": "client_credentials",
                  "scope": "https://graph.microsoft.com/.default"}, timeout=60)
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def path(self, *parts):
        return f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(FOLDER, *parts)}:"

    def get(self, url, **kw):
        return requests.get(url, headers=self.h, timeout=120, **kw)

    def send(self, method, url, **kw):
        h = dict(self.h)
        h.update(kw.pop("headers", {}))
        return requests.request(method, url, headers=h, timeout=120, **kw)

    def item(self, *parts):
        r = self.get(self.path(*parts))
        return r.json() if r.ok else None

    def children(self, *parts):
        r = self.get(self.path(*parts) + "/children?$top=200")
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json().get("value", [])

    def download(self, item_id):
        r = self.get(f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}/content")
        r.raise_for_status()
        return r.content

    def upload(self, parts, data, ctype, rename=False):
        """Save a file (creating folders on the way). Returns its item (id, webUrl)."""
        if DRY_RUN:
            print(f"   [dry run] would save {parts[-1][:12]}…")
            return {"id": "", "webUrl": "(dry run)"}
        url = self.path(*parts) + "/content"
        if rename:
            url += "?@microsoft.graph.conflictBehavior=rename"
        r = self.send("PUT", url, data=data, headers={"Content-Type": ctype})
        r.raise_for_status()
        return r.json()

    def ensure_folder(self, *parts):
        if DRY_RUN or self.item(*parts):
            return
        parent = self.path(*parts[:-1]) if len(parts) > 1 else f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(FOLDER)}:"
        r = self.send("POST", parent + "/children",
                      json={"name": parts[-1], "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
        if not r.ok and r.status_code != 409:
            r.raise_for_status()

    def move(self, item_id, *folder_parts):
        if DRY_RUN:
            return True
        self.ensure_folder(*folder_parts)
        dest = self.item(*folder_parts)
        r = self.send("PATCH", f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}",
                      json={"parentReference": {"id": dest["id"]},
                            "@microsoft.graph.conflictBehavior": "rename"})
        return r.ok

    def delete(self, item_id):
        if DRY_RUN:
            return True
        r = self.send("DELETE", f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}")
        return r.ok or r.status_code == 404

    def send_mail(self, to_addr, subject, html, attachments=(), reply_to=CLERK_EMAIL):
        if DRY_RUN:
            print(f"   [dry run] would email: {subject[:60]}")
            return True
        msg = {"subject": subject, "body": {"contentType": "HTML", "content": html},
               "toRecipients": [{"emailAddress": {"address": to_addr}}],
               "replyTo": [{"emailAddress": {"address": reply_to or CLERK_EMAIL}}]}
        if attachments:
            msg["attachments"] = [{"@odata.type": "#microsoft.graph.fileAttachment", "name": n,
                                   "contentType": "application/pdf",
                                   "contentBytes": base64.b64encode(d).decode("ascii")}
                                  for n, d in attachments]
        r = self.send("POST", f"{GRAPH}/users/{SEND_FROM}/sendMail",
                      json={"message": msg, "saveToSentItems": True})
        if r.status_code == 202:
            return True
        print(f"   ! send failed ({r.status_code})")
        return False


# ── Register (License Register.xlsx) ──────────────────────────────────
class Register:
    def __init__(self, g):
        self.g = g
        self.item = g.item(REGISTER_NAME)
        if not self.item:
            self.create()
        self.url = f"{GRAPH}/drives/{DRIVE_ID}/items/{self.item['id']}" if self.item.get("id") else ""
        self.headers, self.rows = {}, {}
        self.load()

    def create(self):
        """First run: a workbook with one sheet and table per turned-on license."""
        from openpyxl import Workbook
        from openpyxl.worksheet.table import Table, TableStyleInfo
        wb = Workbook()
        wb.remove(wb.active)
        for key, cfg in LICENSE_TYPES.items():
            if not cfg.get("enabled"):
                continue
            ws = wb.create_sheet(cfg["sheet"])
            cols = columns_for(cfg)
            ws.append(cols)
            ws.append([""] * len(cols))      # Excel tables need one row; it is ignored
            t = Table(displayName=cfg["table"], ref=f"A1:{col_letter(len(cols) - 1)}2")
            t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(t)
            ws.freeze_panes = "B2"
            for i in range(len(cols)):
                ws.column_dimensions[col_letter(i)].width = 18
        buf = io.BytesIO()
        wb.save(buf)
        print("Creating License Register.xlsx")
        self.item = self.g.upload([REGISTER_NAME], buf.getvalue(),
                                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def load(self):
        from openpyxl import load_workbook
        if not self.url:                      # dry run on the first run
            for key, cfg in LICENSE_TYPES.items():
                if cfg.get("enabled"):
                    self.headers[key], self.rows[key] = columns_for(cfg), []
            return
        wb = load_workbook(io.BytesIO(self.g.download(self.item["id"])), data_only=True)
        for key, cfg in LICENSE_TYPES.items():
            if not cfg.get("enabled"):
                continue
            if cfg["sheet"] not in wb.sheetnames:
                self.add_sheet(cfg)
                self.headers[key], self.rows[key] = columns_for(cfg), []
                continue
            vals = list(wb[cfg["sheet"]].iter_rows(values_only=True))
            headers = [s(h) for h in vals[0]] if vals else []
            rows = [{h: v for h, v in zip(headers, r)} for r in vals[1:]
                    if any(x not in (None, "") for x in r) and s(r[0])]
            self.headers[key] = self.ensure_columns(cfg, headers)
            self.rows[key] = rows

    def add_sheet(self, cfg):
        if DRY_RUN:
            print(f"   [dry run] would add sheet {cfg['sheet']}")
            return
        cols = columns_for(cfg)
        r = self.g.send("POST", self.url + "/workbook/worksheets/add", json={"name": cfg["sheet"]})
        r.raise_for_status()
        addr = f"A1:{col_letter(len(cols) - 1)}1"
        self.patch(cfg["sheet"], addr, [cols])
        r = self.g.send("POST", self.url + "/workbook/tables/add",
                        json={"address": f"{cfg['sheet']}!{addr}", "hasHeaders": True})
        r.raise_for_status()
        tid = r.json().get("id")
        self.g.send("PATCH", self.url + f"/workbook/tables/{tid}", json={"name": cfg["table"]})
        print(f"Added sheet {cfg['sheet']}")

    def ensure_columns(self, cfg, headers):
        for name in columns_for(cfg):
            if name in headers:
                continue
            if DRY_RUN:
                print(f"   [dry run] would add column {name}")
                headers = headers + [name]
                continue
            r = self.g.send("POST", self.url + f"/workbook/tables/{cfg['table']}/columns/add", json={"index": None})
            if not r.ok:
                print(f" ! could not add column {name} ({r.status_code})")
                return headers
            idx = r.json().get("index", len(headers))
            if self.patch(cfg["sheet"], f"{col_letter(idx)}1", [[name]]):
                headers = headers + [name]
                print(f"Added column {name} to {cfg['sheet']}")
        return headers

    def patch(self, sheet, address, values):
        if DRY_RUN:
            return True
        url = self.url + f"/workbook/worksheets/{urllib.parse.quote(sheet)}/range(address='{address}')"
        r = self.g.send("PATCH", url, json={"values": values})
        if not r.ok:
            print(f"   ! write {sheet}!{address} failed ({r.status_code})")
        return r.ok

    def add_row(self, key, cfg, values):
        """Insert at the top of the table (newest first, like the other registers)."""
        headers = self.headers[key]
        row = [cell(values.get(h, "")) for h in headers]
        if DRY_RUN:
            print(f"   [dry run] would add register row {values.get('application_id')}")
        else:
            r = self.g.send("POST", self.url + f"/workbook/tables/{cfg['table']}/rows",
                            json={"index": 0, "values": [row]})
            r.raise_for_status()
        self.rows[key].insert(0, dict(values))

    def sheet_row(self, cfg, app_id):
        r = self.g.get(self.url + f"/workbook/tables/{cfg['table']}/columns/application_id")
        r.raise_for_status()
        for i, v in enumerate(r.json().get("values", [])):
            if v and s(v[0]) == app_id:
                return i + 1
        return None

    def write(self, key, cfg, row, updates):
        row.update(updates)
        app_id = s(row.get("application_id"))
        if DRY_RUN:
            print(f"   [dry run] would write {sorted(updates)} for {app_id}")
            return True
        n = self.sheet_row(cfg, app_id)
        if not n:
            print(f"   ! {app_id}: row not found when writing back")
            return False
        ok = True
        headers = self.headers[key]
        for col, value in updates.items():
            if col not in headers:
                print(f"   ! column {col} missing")
                ok = False
                continue
            ok &= self.patch(cfg["sheet"], f"{col_letter(headers.index(col))}{n}", [[cell(value)]])
        return ok


# ── Intake: checking an application ───────────────────────────────────
def check_application(p, paper=False):
    """Returns (license key, cleaned answers, attachments [(key, label, ext, bytes)], problems).
       paper=True is for a paper form the Clerk typed in from the Clerk Hub: there is no
       certification box or typed signature (the applicant signed the paper form, and its
       scan is the record), email and phone are optional, and no attachment is required."""
    problems = []
    key = s(p.get("license_type"))
    cfg = LICENSE_TYPES.get(key)
    if not cfg or not cfg.get("enabled"):
        return key, {}, [], ["unknown license type"]
    app_id = s(p.get("application_id"))
    if not re.fullmatch("(?:" + "|".join([cfg["prefix"]] + cfg.get("old_prefixes", [])) + ")-" + ID_TAIL, app_id):
        problems.append("application number")
    raw = p.get("fields") if isinstance(p.get("fields"), dict) else {}
    out = {"application_id": app_id}

    def needed(req):
        """required may be True/False or (field, value): required only when that answer was given.
        A conditional answer that doesn't apply (its condition isn't met) is not kept."""
        if isinstance(req, (tuple, list)):
            f, val = req
            return s(out.get(f) if f in out else raw.get(f)) == val, True
        return bool(req), False

    for fkey, label, kind, required, extra in cfg["fields"]:
        v = raw.get(fkey)
        t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s(v))
        required, conditional = needed(required)
        if paper and (fkey in PAPER_SKIP_FIELDS or kind == "check"):
            if kind == "check":
                out["certified"] = ""
            else:
                out[fkey] = ""
            continue                                # never typed in for the applicant
        if paper and kind in ("email", "phone"):
            required = False
        if conditional and not required:
            out[fkey] = ""
            continue
        if kind == "check":
            ok = v is True or t.lower() in ("true", "yes", "on", "1")
            if required and not ok:
                problems.append(label)
            out["certified"] = "Yes" if ok else ""
            continue
        if kind == "flag":                          # an optional checkbox, kept as Yes or blank
            out[fkey] = "Yes" if (v is True or t.lower() in ("true", "yes", "on", "1")) else ""
            continue
        if not t:
            if required:
                problems.append(label)
            out[fkey] = ""
            continue
        if kind == "text" and extra and len(t) > extra:
            problems.append(f"{label} too long")
        elif kind == "email" and (not EMAIL_RE.match(t) or len(t) > (extra or 120)):
            problems.append(label)
        elif kind == "phone" and not PHONE_RE.match(t):
            problems.append(label)
        elif kind == "phone":
            t = format_phone(t) or t                # 123-456-7890 whenever it's a 10-digit number
        elif kind == "choice" and t not in extra:
            problems.append(label)
        elif kind == "year":
            y = today().year
            if not re.fullmatch(r"\d{4}", t) or int(t) not in (y, y + 1):
                problems.append(label)
        elif kind == "date":                       # extra = youngest allowed age, if any
            try:
                born = date.fromisoformat(t)
            except ValueError:
                born = None
            if not born or born.year < 1900 or born > today() or (extra and age_on(born, today()) < extra):
                problems.append(label)
        out[fkey] = t
    nb = cfg.get("no_business")                     # (flag, field, wording): no specific business
    if nb and out.get(nb[0]) == "Yes":
        out[nb[1]] = nb[2]
    files = []
    total = 0
    got = {s(a.get("field")): a for a in (p.get("attachments") or []) if isinstance(a, dict)}
    for akey, label, required in cfg["attachments"]:
        required, _ = needed(required)
        if paper:
            required = False
        a = got.get(akey)
        if not a or not s(a.get("data")):
            if required:
                problems.append(label)
            continue
        ext = FILE_TYPES.get(s(a.get("type")).lower())
        try:
            data = base64.b64decode(s(a.get("data")), validate=True)
        except Exception:
            data = b""
        total += len(data)
        if not ext or not data:
            problems.append(f"{label}: file type")
            continue
        if len(data) > MAX_FILE_BYTES:
            problems.append(f"{label}: file too big")
            continue
        head = data[:16]
        if not any(head.startswith(m) or (m == b"ftyp" and head[4:8] == m) for m in MAGIC[ext]):
            problems.append(f"{label}: file isn't a real {ext.upper()}")
            continue
        files.append((akey, label, ext, data))
    if total > MAX_TOTAL_BYTES * 1.05:
        problems.append("attachments too big together")
    # A finger-drawn signature (website version 2) comes as the "signature" attachment, a PNG
    if not paper and out.get("signature_method") == "Drawn":
        sig = next((f for f in files if f[0] == "signature"), None)
        if not sig or sig[2] != "png":
            problems.append("drawn signature picture")
    return key, out, files, problems


# ── PDFs ──────────────────────────────────────────────────────────────
SIGNATURE = {"png": None, "name": "", "treasurer_png": None}
APPLICANT_SIGNATURES = {}      # application number -> the drawn signature (PNG bytes) seen this run


def signature_file_name(app_id):
    return f"{app_id} - Signature.png"     # saved beside the application, as each attachment is


def applicant_signature(g, cfg, row):
    """The applicant's finger-drawn signature for a row (website version 2), or None.
       Typed signatures print as "/s/ name", as before."""
    if s(row.get("signature_method")) != "Drawn":
        return None
    app_id = s(row.get("application_id"))
    if app_id in APPLICANT_SIGNATURES:
        return APPLICANT_SIGNATURES[app_id]
    png = None
    try:
        r = g.get(g.path(APPS_FOLDER, cfg["folder"], s(row.get("license_year")), signature_file_name(app_id)) + "/content")
        if r.ok and r.content[:8] == b"\x89PNG\r\n\x1a\n":
            png = r.content
    except requests.RequestException:
        pass
    APPLICANT_SIGNATURES[app_id] = png
    return png


def load_signature(g):
    try:
        r = g.get(g.path(SIGNATURE_FOLDER, SIGNATURE_FILE) + "/content")
        if r.ok and r.content[:8] == b"\x89PNG\r\n\x1a\n":
            SIGNATURE["png"] = r.content
        r = g.get(g.path(SIGNATURE_FOLDER, CLERK_NAME_FILE) + "/content")
        if r.ok and r.content.strip():
            SIGNATURE["name"] = r.content.decode("utf-8-sig", "replace").strip().splitlines()[0][:60]
        r = g.get(g.path(SIGNATURE_FOLDER, TREASURER_SIGNATURE_FILE) + "/content")
        if r.ok and r.content[:8] == b"\x89PNG\r\n\x1a\n":
            SIGNATURE["treasurer_png"] = r.content
    except requests.RequestException:
        pass


def _digits(v):
    return re.sub(r"\D", "", s(v).lstrip("'"))


def _comb_parts(v, kind):
    """A value split for the boxes of a comb field: a date as MM / DD / YYYY, a phone as 3 / 3 / 4."""
    if kind == "date":
        d = as_date(v)
        return [f"{d.month:02d}", f"{d.day:02d}", f"{d.year}"] if d else []
    n = _digits(v)
    if len(n) == 11 and n.startswith("1"):
        n = n[1:]
    return [n[:3], n[3:6], n[6:]] if len(n) == 10 else []


def _yes(v):
    return s(v).strip().lower() in ("true", "yes", "1", "y", "x")


def fill_paper(cfg, row, issued=False):
    """The application of record on the Town's paper form (forms/paper/, made by paper_forms.py):
       the answers printed in its boxes, the boxes then flattened so the copy can't be edited.
       issued=True also writes the issue date and number on the office line."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, ArrayObject
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    from reportlab.pdfbase.pdfmetrics import stringWidth

    spec = cfg["paper_pdf"]
    here = os.path.dirname(os.path.abspath(__file__))
    reader = PdfReader(os.path.join(here, spec["file"]))
    ink = colors.HexColor("#0B2E6B")

    # every box in the PDF: name without its number -> list of (page, rect, words after the colon)
    boxes = {}
    for pi, page in enumerate(reader.pages):
        for a in page.get("/Annots") or []:
            a = a.get_object()
            if a.get("/Subtype") != "/Widget":
                continue
            name = s(a.get("/T") or (a.get("/Parent") or {}).get("/T"))
            tip = s(a.get("/TU") or (a.get("/Parent") or {}).get("/TU"))
            base = re.sub(r"_\d+$", "", name)
            rect = [float(x) for x in a["/Rect"]]
            if int(a.get("/Ff") or 0) & (1 << 24):          # a comb: one box for each character
                rect.append(int(a.get("/MaxLen") or 1))
            boxes.setdefault(base, []).append((pi, rect, tip.split(": ", 1)[1] if ": " in tip else tip))

    pages = {}            # page number -> list of drawing steps

    def text(base, value, at=0):
        value = s(value).lstrip("'")
        if not value or base not in boxes or at >= len(boxes[base]):
            return
        pi, r, _ = boxes[base][at]
        if len(r) == 5:                                     # comb: each character centered in its box
            x0, y0, x1, y1, n = r
            step = (x1 - x0 + 2) / n
            for i, ch in enumerate(value[:n]):
                pages.setdefault(pi, []).append(("char", x0 + i * step, y0, x0 + i * step + step - 2, y1, ch))
            return
        pages.setdefault(pi, []).append(("text",) + tuple(r) + (value,))

    def check(base, at=0):
        if base in boxes and at < len(boxes[base]):
            pi, r, _ = boxes[base][at]
            pages.setdefault(pi, []).append(("check",) + tuple(r[:4]))

    vals = dict(row)
    try:                                                    # the box already prints the $
        vals["fee"] = f"{float(s(row.get('fee')).lstrip(chr(39))):,.2f}"
    except ValueError:
        pass
    if spec.get("month"):                                   # the operator's month table
        try:
            full = abs(float(vals["fee"]) - float(cfg["fee"])) < 0.005
        except (KeyError, ValueError):
            full = False
        when = as_date(row.get("submitted"))
        month = "July" if full else (when.strftime("%B") if when else "")
        for i, (_, _, tip) in enumerate(boxes.get(spec["month"], [])):
            if month and tip == f"Applying in {month}":
                check(spec["month"], i)
    for base, col in spec.get("text", {}).items():
        text(base, vals.get(col))
    for base, (col, kind) in spec.get("comb", {}).items():
        for i, part in enumerate(_comb_parts(row.get(col), kind)):
            text(base, part, i)
    for base, (col, words) in spec.get("choice", {}).items():
        answer = s(row.get(col)).lstrip("'")
        want = (words or {}).get(answer, answer)
        for i, (_, _, tip) in enumerate(boxes.get(base, [])):
            if want and tip == want:
                check(base, i)
    for base, col in spec.get("flags", {}).items():
        if _yes(row.get(col)):
            check(base)
    for base in spec.get("always", []):
        check(base)

    # the signature: drawn picture or typed name, on the line beside the date boxes
    signed = s(row.get("signed_name")).lstrip("'")
    drawn = row.get("_signature_png")
    if "date" in boxes:
        pi, (dx0, dy0, *_), _ = boxes["date"][0]
        pages.setdefault(pi, []).append(("sign", 64, dy0, dx0 - 30, drawn, signed))

    # where the license year and the office line are, read from the page text
    marks = {}
    for pi, page in enumerate(reader.pages):
        def visit(t, cm, tm, fd, fs, pi=pi):
            t = t.strip()
            if not t:
                return
            x, y = tm[4] * cm[0] + cm[4], tm[5] * cm[3] + cm[5]
            if pi == 0 and y > 690 and x > 440 and re.fullmatch(r"\d{4}(-\d{2})?", t):
                marks["year"] = (pi, y)
            if t.startswith("Entered in Hub"):
                marks["office"] = (pi, x, y)
        page.extract_text(visitor_text=visit)

    year = period_label(cfg, row.get("license_year")) if s(row.get("license_year")) else ""
    app_id = s(row.get("application_id")).lstrip("'")
    writer = PdfWriter()
    for pi, page in enumerate(reader.pages):
        W, H = float(page.mediabox.width), float(page.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(W, H))
        c.setFillColor(ink)
        c.setStrokeColor(ink)
        for step in pages.get(pi, []):
            if step[0] == "char":
                _, x0, y0, x1, y1, ch = step
                c.setFont("Helvetica", 10)
                c.drawCentredString((x0 + x1) / 2, y0 + 3.5, ch)
            elif step[0] == "text":
                _, x0, y0, x1, y1, value = step
                size = 9.5
                room = x1 - x0 - 6
                while size > 6 and stringWidth(value, "Helvetica", size) > room:
                    size -= 0.5
                while stringWidth(value, "Helvetica", size) > room and len(value) > 3:
                    value = value[:-2] + "…"
                c.setFont("Helvetica", size)
                c.drawString(x0 + 3, y0 + (y1 - y0 - size) / 2 + 1.5, value)
            elif step[0] == "check":
                _, x0, y0, x1, y1 = step
                c.setLineWidth(1.4)
                p = c.beginPath()
                p.moveTo(x0 + 2, y0 + (y1 - y0) * 0.5)
                p.lineTo(x0 + (x1 - x0) * 0.42, y0 + 2)
                p.lineTo(x1 - 1.5, y1 - 1.5)
                c.drawPath(p, stroke=1, fill=0)
            elif step[0] == "sign":
                _, x, y, x_end, png, name = step
                room = max(60, x_end - x)
                note = f"(signed online, {app_id})" if app_id else "(signed online)"
                done = False
                if png:
                    from reportlab.lib.utils import ImageReader
                    try:
                        img = ImageReader(io.BytesIO(png))
                        iw, ih = img.getSize()
                        h = 17.0                  # stands on the line, below the box's label
                        w = min(room * 0.5, h * iw / max(ih, 1))
                        h = w * ih / max(iw, 1)
                        c.drawImage(img, x, y + 6, width=w, height=h, mask="auto")
                        c.setFont("Helvetica", 7)
                        c.drawString(x + w + 6, y + 9, note)
                        done = True
                    except Exception:
                        pass                      # an unreadable picture falls back to the typed line
                if not done and name:
                    t, size = f"/s/ {name}  {note}", 9.5
                    while size > 6 and stringWidth(t, "Helvetica", size) > room:
                        size -= 0.5
                    c.setFont("Helvetica", size)
                    c.drawString(x, y + 9, t)
        if pi == 0:
            if year and "year" in marks:      # the year box shows this application's year
                yb = marks["year"][1]
                c.setFillColor(colors.white)
                c.rect(463, yb - 4, 106, 22, stroke=0, fill=1)
                c.setFillColor(colors.HexColor("#193C3C"))
                c.setFont("Helvetica-Bold", 18 if len(year) <= 4 else 15)
                c.drawCentredString(516, yb, year)
                c.setFillColor(ink)
            c.setFont("Helvetica", 7.5)
            top = "   ".join(x for x in [
                f"Online application {app_id}" if app_id else "",
                f"received {fmt_date(row.get('submitted'))}" if s(row.get("submitted")) else "",
                f"email {s(row.get('email')).lstrip(chr(39))}" if s(row.get("email")) else ""] if x)
            c.drawString(40, H - 24, top)
        if issued and marks.get("office", (None,))[0] == pi:
            _, ox, oy = marks["office"]
            number = s(row.get(cfg["number_column"])).lstrip("'")
            words = f"Issued {fmt_date(row.get('issued_date'))}" + (f", number {number}" if number else "")
            size = 8.5
            while size > 6 and stringWidth(words, "Helvetica", size) > 168:
                size -= 0.5
            c.setFont("Helvetica", size)
            c.drawString(ox + 80, oy + 2, words)
        c.save()
        from pypdf import PdfReader as R2
        page.merge_page(R2(io.BytesIO(buf.getvalue())).pages[0])
        # flatten: drop the fill-in boxes so the record can't be typed over
        annots = [a for a in (page.get("/Annots") or []) if a.get_object().get("/Subtype") != "/Widget"]
        if annots:
            page[NameObject("/Annots")] = ArrayObject(annots)
        elif "/Annots" in page:
            del page["/Annots"]
        writer.add_page(page)
    writer.add_metadata({"/Title": f"{cfg['name']} {app_id}", "/Author": "Town of Winchester"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def fill_form(cfg, row, issued=False):
    """The Town's form with the answers printed on it. issued=True also fills the
       'For Town use only' lines. A license type with "paper_pdf" uses the paper form instead."""
    if cfg.get("paper_pdf"):
        return fill_paper(cfg, row, issued)
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors

    spec = cfg["form_pdf"]
    here = os.path.dirname(os.path.abspath(__file__))
    reader = PdfReader(os.path.join(here, spec["file"]))
    page = reader.pages[spec["page"]]
    W, H = float(page.mediabox.width), float(page.mediabox.height)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setFillColor(colors.HexColor("#0B2E6B"))

    def put(x, y_line, text, size=9.5, max_w=295):
        text = s(text).lstrip("'")
        if not text:
            return
        while size > 6 and c.stringWidth(text, "Helvetica", size) > max_w:
            size -= 0.5
        while c.stringWidth(text, "Helvetica", size) > max_w and len(text) > 3:
            text = text[:-2] + "…"
        c.setFont("Helvetica", size)
        c.drawString(x, H - y_line + 2.2, text)

    vals = dict(row)
    for fkey, _, kind, _, _ in cfg["fields"]:
        if kind == "date":
            vals[fkey] = fmt_date(row.get(fkey))
    vals["_signature"] = (f"/s/ {s(row.get('signed_name'))}  (signed online, application {s(row.get('application_id'))})"
                          if s(row.get("signed_name")) else "")
    vals["_signed_date"] = fmt_date(row.get("submitted"))
    signed = as_date(row.get("submitted"))
    if signed:
        vals.update(_signed_day=ordinal(signed.day), _signed_month=signed.strftime("%B"),
                    _signed_yy=signed.strftime("%y"))
    vals.update(spec.get("fixed", {}))
    for key, (keys, sep, suffix) in spec.get("joined", {}).items():   # e.g. business, street, town
        # the town line goes on only when every part is there ("Not specified" stands alone)
        vals[key] = sep.join(s(row.get(k)).lstrip("'") for k in keys if s(row.get(k))) + (suffix if all(s(row.get(k)) for k in keys) else "")
    if spec.get("footer_fields"):
        vals["_footer"] = "   ".join(f"{lbl}: {s(row.get(k)).lstrip(chr(39))}" for k, lbl in spec["footer_fields"]
                                     if s(row.get(k)))
    if issued:
        checks = cfg["checks"]
        vals["_clerk"] = s(row.get(checks[0][0])) if checks else ""
        vals["_treasurer"] = s(row.get(checks[1][0])) if len(checks) > 1 else ""
        vals["_number"] = s(row.get(cfg["number_column"]))
    drawn = row.get("_signature_png")
    for field, pos in spec["text"].items():
        x, y = pos[0], pos[1]
        max_w = pos[2] if len(pos) > 2 else (92 if field in ("_clerk", "_treasurer", "_number") else 295)
        if field == "_signature" and drawn:
            # The applicant's finger-drawn signature, standing on the signature line, with a note beside it
            from reportlab.lib.utils import ImageReader
            try:
                img = ImageReader(io.BytesIO(drawn))
                iw, ih = img.getSize()
                h = 26.0
                w = min(max_w * 0.45, h * iw / max(ih, 1))
                h = w * ih / max(iw, 1)
                c.drawImage(img, x, H - y + 1, width=w, height=h, mask="auto")
                put(x + w + 6, y, f"(signed online, {s(row.get('application_id'))})", size=7, max_w=max(40, max_w - w - 6))
                continue
            except Exception:
                pass                              # an unreadable picture falls back to the typed line
        put(x, y, vals.get(field, ""), max_w=max_w)
    c.setStrokeColor(colors.HexColor("#0B2E6B"))
    c.setLineWidth(1)
    for field, options in spec.get("circle", {}).items():
        box = options.get(s(row.get(field)))
        if box:
            x0, x1, t, b = box
            c.ellipse(x0 - 2.5, H - b - 2.5, x1 + 2.5, H - t + 2.5, stroke=1, fill=0)
    if issued:
        c.setFont("Helvetica", 7.5)
        c.drawString(390, H - 755 + 2.2, f"Issued {fmt_date(row.get('issued_date'))}, expires {fmt_date(row.get('expires'))}")
    c.save()

    from pypdf import PdfReader as R2
    overlay = R2(io.BytesIO(buf.getvalue())).pages[0]
    writer = PdfWriter()
    for i, p in enumerate(reader.pages):
        if i == spec["page"]:
            p.merge_page(overlay)
            if spec.get("crop"):                 # keep one copy of a form printed twice on a page
                x0, top, x1, bottom = spec["crop"]
                from pypdf.generic import RectangleObject
                p.mediabox = p.cropbox = RectangleObject([x0, H - bottom, x1, H - top])
        writer.add_page(p)
    writer.add_metadata({"/Title": f"{cfg['name']} {s(row.get('application_id'))}",
                         "/Author": "Town of Winchester"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def fill_license(cfg, row):
    """The license itself, for licenses whose issued document is the Town's own license
       design (license_pdf in license_types.py), with the blanks filled in."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    from reportlab.lib.utils import ImageReader

    spec = cfg["license_pdf"]
    here = os.path.dirname(os.path.abspath(__file__))
    reader = PdfReader(os.path.join(here, spec["file"]))
    page = reader.pages[0]
    W, H = float(page.mediabox.width), float(page.mediabox.height)
    issued = as_date(row.get("issued_date")) or today()
    ends = as_date(row.get("expires")) or expires_for(cfg, row.get("license_year"))
    fee = s(row.get("fee")) or f"{cfg['fee']:.2f}"
    try:
        fee = f"{float(fee):,.2f}"
    except ValueError:
        pass
    vals = dict(row)
    vals.update({
        "_number": s(row.get(cfg["number_column"])),
        "_issued_md": f"{issued.strftime('%B')} {ordinal(issued.day)}", "_issued_yy": issued.strftime("%y"),
        "_issued_day": ordinal(issued.day), "_issued_month": issued.strftime("%B"),
        "_fee": fee,
        "_ends_md": f"{ends.strftime('%B')} {ordinal(ends.day)}", "_ends_yy": ends.strftime("%y"),
        "_given_yy": issued.strftime("%y"),
        "_clerk_name": SIGNATURE["name"],
    })
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setFillColor(colors.black)
    abbr = lambda d: {1: "Jan.", 2: "Feb.", 8: "Aug.", 9: "Sept.", 10: "Oct.", 11: "Nov.", 12: "Dec."}.get(
        d.month, d.strftime("%B"))
    short = {"_issued_md": f"{abbr(issued)} {ordinal(issued.day)}", "_ends_md": f"{abbr(ends)} {ordinal(ends.day)}"}
    for field, (x, y_bottom, size, max_w) in spec["text"].items():
        text = s(vals.get(field)).lstrip("'")
        if not text:
            continue
        if field in short and c.stringWidth(text, "Helvetica", min(size, 9)) > max_w and len(text) > len(short[field]):
            text = short[field]                     # e.g. Sept. 17th where September 17th won't fit
        while size > 7 and c.stringWidth(text, "Helvetica", size) > max_w:
            size -= 0.5
        c.setFont("Helvetica", size)
        c.drawString(x, H - y_bottom + 2.4, text)
    sig = spec.get("signature")                  # the Clerk's saved signature, as on dog certificates
    if sig and SIGNATURE["png"]:
        x0, x1, y_line, h = sig
        img = ImageReader(io.BytesIO(SIGNATURE["png"]))
        iw, ih = img.getSize()
        w = min(x1 - x0, h * iw / ih)
        c.drawImage(img, x0 + (x1 - x0 - w) / 2, H - y_line, width=w, height=w * ih / iw, mask="auto")
    c.save()
    overlay = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
    page.merge_page(overlay)
    writer = PdfWriter()
    writer.add_page(page)
    writer.add_metadata({"/Title": f"{cfg['name']} {vals['_number']}", "/Author": "Town of Winchester"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def license_sheet(cfg, row):
    """The Town's own license sheet (license_card.py): the employer copy plus two wallet
       cards, with renewal QR codes on the card backs (page 2, print double-sided, flip on
       short edge)."""
    import license_card
    issued = as_date(row.get("issued_date")) or today()
    ends = as_date(row.get("expires")) or expires_for(cfg, row.get("license_year"))
    fee = s(row.get("fee")) or f"{cfg['fee']:.2f}"
    try:
        fee = f"{float(fee):,.2f}"
    except ValueError:
        pass
    v = {
        "number": s(row.get(cfg["number_column"])),
        "name": s(row.get("name")).lstrip("'"),
        "premises": s(row.get("employment")).lstrip("'"),
        "premises_street": s(row.get("premises_street")).lstrip("'"),
        # no town line under "Not specified"
        "premises_city": cfg.get("premises_city", "") if s(row.get("premises_street")) else "",
        "issued": issued, "ends": ends, "fee": fee,
        # the license after this one: July 1 of the end year to June 30 the year after
        "next_period": f"{ends.year}-{str(ends.year + 1)[-2:]}",
        "renew_url": s(cfg.get("apply_url")),
        "signature_png": SIGNATURE["png"],
        "clerk_name": SIGNATURE["name"],
    }
    return getattr(license_card, cfg["license_sheet"] + "_sheet")(v)


def license_doc(cfg, row):
    """The license document emailed with the approved form, for a license type with "license_doc"
       in license_types.py (Short Term Rental, Dec 31, 2026: str_license.py, the gold version of the
       liquor license, signed by the Town Treasurer). None for other license types."""
    if cfg.get("license_doc") != "str_license":
        return None
    import str_license
    issued = as_date(row.get("issued_date")) or today()
    ends = as_date(row.get("expires")) or expires_for(cfg, row.get("license_year"))
    fee = s(row.get("fee")) or f"{cfg['fee']:.2f}"
    try:
        f = float(fee)
        fee = f"{f:,.0f}" if f == int(f) else f"{f:,.2f}"
    except ValueError:
        pass
    addr = s(row.get("property_address")).lstrip("'")
    # "1234 Sample Rd, Winchester, WI 54557" -> two lines, split at the first comma
    lines = [x.strip() for x in addr.split(",", 1)] if "," in addr else [addr]
    v = {
        "number": s(row.get(cfg["number_column"])),
        "holder": s(row.get("owner_name")).lstrip("'"),
        "property": s(row.get("property_name")).lstrip("'"),
        "address": [x for x in lines if x] or [""],
        "issued": issued, "ends": ends, "fee": fee,
        "treasurer_sig": SIGNATURE["treasurer_png"],
    }
    return str_license.short_term_rental_license(v)


# ── Email HTML ────────────────────────────────────────────────────────
def detail_rows(pairs):
    trs = "".join(
        f'<tr><td style="padding:6px 14px 6px 0;vertical-align:top;font-weight:600;color:#555;font-size:13px;">{escape(k)}</td>'
        f'<td style="padding:6px 0;vertical-align:top;color:#222;font-size:14px;">{escape(s(v).lstrip(chr(39)))}</td></tr>'
        for k, v in pairs if s(v))
    return f'<table style="border-collapse:collapse;margin:18px 0;width:100%;">{trs}</table>'


def wrap(cfg, headline, body_html):
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#f5f5f5;font-family:Helvetica,Arial,sans-serif;">'
        '<div style="max-width:640px;margin:0 auto;background:#fff;">'
        '<div style="background:#193C3C;padding:18px 26px;">'
        '<div style="color:#A59664;font-size:11px;letter-spacing:1.4px;text-transform:uppercase;font-weight:700;">Town of Winchester, Wisconsin</div>'
        f'<div style="color:#fff;font-size:16px;margin-top:2px;">{escape(cfg["name"])}</div></div>'
        f'<div style="padding:28px 26px;"><h1 style="margin:0 0 14px 0;color:#193C3C;font-size:22px;line-height:1.25;">{escape(headline)}</h1>'
        f'<div style="color:#222;font-size:15px;line-height:1.55;">{body_html}</div></div>'
        '<div style="background:#F5F2EC;padding:16px 26px;color:#6b5f3e;font-size:11px;line-height:1.55;text-align:center;">'
        f'Town of Winchester &middot; {escape(TOWN_ADDR)}<br>{escape(contact(cfg)["phone"])} &middot; '
        f'<a href="mailto:{escape(contact(cfg)["email"])}" style="color:#00505A;">{escape(contact(cfg)["email"])}</a></div>'
        '</div></body></html>')


def button(href, label):
    return (f'<p style="margin:18px 0;"><a href="{escape(href)}" style="display:inline-block;background:#00505A;color:#fff;'
            f'text-decoration:none;padding:12px 22px;border-radius:6px;font-weight:600;">{escape(label)}</a></p>')


def hello(cfg, row):
    """The greeting, as its own paragraph (Luke, Dec 18). With "greet_first_name" in the
       license's settings it uses only the first word of the name ("Hello Pat,")."""
    name = s(row.get(cfg["greeting_field"]))
    if name and cfg.get("greet_first_name"):
        name = name.split()[0]
    return f"<p>Hello {escape(name)},</p>" if name else "<p>Hello,</p>"


PAY_PLANS = {"Mail": "Mail (cash or check)", "Drop off": "Drop off (cash or check)"}


def expected_payment(cfg, plan, fee):
    """payment_type for a new online application: Mail or Drop off as they chose, otherwise
       Online (QuickBooks) when the fixed pay link fits this fee, otherwise blank."""
    if s(plan) in PAY_PLANS:
        return PAY_PLANS[s(plan)]
    link_fits = cfg.get("pay_link") and not (
        cfg.get("pay_link_full_fee_only") and abs(float(fee) - float(cfg["fee"])) > 0.005)
    return "Online (QuickBooks)" if link_fits else ""


def confirmation_email(cfg, row):
    paid = s(row.get("payment_status")).lower() == "paid"
    fee = s(row.get("fee")) or cfg["fee"]
    body = (f"{hello(cfg, row)}<p>We received your application for a {escape(period_label(cfg, row.get('license_year')))} "
            f"{escape(cfg['name'])} for <strong>{escape(s(row.get(cfg['title_field'])))}</strong>. "
            "A copy of the form you filled in is attached.</p>")
    body += detail_rows([("Application number", row.get("application_id")),
                         (cfg.get("year_label", "Permit year"), period_label(cfg, row.get("license_year")))]
                        + [(lbl, row.get(k)) for lbl, k in cfg.get("email_rows", [("Property", "property_address")])]
                        + [("Fee", money(fee) + " fee"),
                           ("Payment", "Received" if paid else "Not received yet")])
    link = cfg.get("pay_link")
    if link and cfg.get("pay_link_full_fee_only"):          # one fixed link only matches the full fee
        try:
            if abs(float(fee) - float(cfg["fee"])) > 0.005:
                link = None
        except (TypeError, ValueError):
            link = None
    chose = s(row.get("payment_type")).split(" (")[0]          # Mail or Drop off, if that's what they picked
    if not paid and chose in PAY_PLANS:
        where = cfg.get("pay_offline") or {"payee": "the Town of Winchester", "address": "7228 County Hwy W, Winchester, WI 54557"}
        body += (f"<p>You chose to {'mail' if chose == 'Mail' else 'drop off'} the {escape(money(fee))} fee, cash or a check. "
                 f"Make checks payable to {escape(where['payee'])} and {'mail them' if chose == 'Mail' else 'bring them'} "
                 f"to {escape(where['address'])}. If you pay by check, please write your application number, "
                 f"{escape(s(row.get('application_id')))}, in its memo line.</p>")
        link = offline = None
    else:
        offline = cfg.get("pay_offline")                    # check or cash: who to pay and where
    if not paid and link:
        body += "<p>If you haven't paid yet, you can pay the fee online now:</p>" + button(
            link, f"Pay the {money(fee)} fee with QuickBooks")
    if not paid and offline:
        lead = (f"You can also pay by {offline['methods']}." if link
                else f"Please pay the {money(fee)} fee by {offline['methods']}.")
        body += (f"<p>{escape(lead)} Make checks payable to {escape(offline['payee'])} and mail or bring them "
                 f"to {escape(offline['address'])}.</p>")
    if cfg.get("confirm_note"):
        body += f"<p><strong>{escape(cfg['confirm_note'])}</strong></p>"
    body += ("<p>" + escape(cfg.get("review_text", "The Town Clerk and Treasurer will review your application and "
             "attachments. Once it's approved, you'll get an email with your authorization number and a copy of the "
             "approved form.")) + "</p>"
             + questions(cfg))
    return wrap(cfg, "Application received", body)


def issued_email(cfg, row, reissue=False):
    body = (f"{hello(cfg, row)}<p>Your {escape(period_label(cfg, row.get('license_year')))} {escape(cfg['name'])} for "
            f"<strong>{escape(s(row.get(cfg['title_field'])))}</strong> has been "
            f"{escape(cfg.get('issued_word', 'approved'))}. "
            f"{escape(cfg.get('issued_attached', 'Your copy of the approved form is attached.'))}</p>")
    if reissue:
        body += "<p>This updated copy replaces the one we sent earlier.</p>"
    body += detail_rows([(cfg.get("number_label", "Authorization number"), row.get(cfg["number_column"]))]
                        + [(lbl, row.get(k)) for lbl, k in cfg.get("email_rows", [("Property", "property_address")])]
                        + [("Valid through", fmt_date(row.get("expires")))])
    note = cfg.get("issued_note", "Please put your authorization number on each quarterly tax return. "
                                  "Returns and payment go to the Town Treasurer.")
    if note:
        body += f"<p>{escape(note)}</p>"
    body += questions(cfg)
    return wrap(cfg, cfg.get("issued_headline", "Your authorization is approved"), body)


def ready_email(cfg, row):
    # Luke (Dec 18): "The 2026-27 Operator's License for <full name, bold> is ready."
    body = (f"{hello(cfg, row)}<p>The {escape(period_label(cfg, row.get('license_year')))} {escape(cfg['name'])} for "
            f"<strong>{escape(s(row.get(cfg['title_field'])))}</strong> is ready. You can pick it up at "
            f"{escape(cfg.get('pickup_place', 'the Town Clerk’s office at ' + TOWN_ADDR))}.</p>")
    body += detail_rows([(cfg.get("number_label", "License number"), row.get(cfg["number_column"])),
                         ("Valid through", fmt_date(row.get("expires")))])
    body += (f"<p>If you'd rather have it mailed, or have any questions, please call {escape(CLERK_PHONE)} "
             "or reply to this email.</p>")
    return wrap(cfg, "Your license is ready for pickup", body)


def renewal_email(cfg, row, next_year):
    body = (f"{hello(cfg, row)}<p>Your {escape(cfg['name'])} for "
            f"<strong>{escape(s(row.get(cfg['title_field'])))}</strong> ends on "
            f"{escape(fmt_date(row.get('expires')))}. Please renew it for {next_year} before "
            f"{escape(cfg['renewal_deadline_text'])}. The renewal fee is {money(cfg['fee'])}.</p>")
    body += detail_rows([(cfg.get("number_label", "Authorization number"), row.get(cfg["number_column"]))]
                        + [(lbl, row.get(k)) for lbl, k in cfg.get("email_rows", [("Property", "property_address")])])
    body += button(cfg["apply_url"], "Renew online")
    body += questions(cfg)
    return wrap(cfg, f"Time to renew for {next_year}", body)


def fresh_id(app_id, rows):
    """A number not in the register yet: same prefix and date as app_id, two free digits at the
       end (three once a day has all 100)."""
    taken = {s(r.get("application_id")) for r in rows}
    head = app_id.rsplit("-", 1)[0] + "-"
    free = [head + f"{n:02d}" for n in range(100) if head + f"{n:02d}" not in taken]
    if not free:
        free = [head + str(n) for n in range(100, 1000) if head + str(n) not in taken]
    if not free:
        raise RuntimeError("no free application number for " + head)
    return random.choice(free)


# ── Steps ─────────────────────────────────────────────────────────────
def intake(g, reg, alerts):
    files = [f for f in g.children(APPS_FOLDER, INCOMING) if "file" in f and f["name"].endswith(".json")]
    for f in sorted(files, key=lambda x: x.get("createdDateTime", "")):
        try:
            p = json.loads(g.download(f["id"]).decode("utf-8"))
        except Exception:
            p = {}
        key, vals, atts, problems = check_application(p if isinstance(p, dict) else {})
        app_id = vals.get("application_id") or "(no number)"
        cfg = LICENSE_TYPES.get(key)
        same = next((r for r in reg.rows.get(key, []) if s(r.get("application_id")) == app_id), None) if cfg else None
        if same is not None:
            if (s(same.get("submitted"))[:16] == s(p.get("submitted"))[:16]
                    and s(same.get("email")).lower() == s(vals.get("email")).lower()):
                problems = ["already in the register"]          # the same application sent twice
            elif not problems:                                  # two people drew the same number
                old_id = app_id
                app_id = vals["application_id"] = fresh_id(old_id, reg.rows.get(key, []))
                print(f" ~ {old_id} was already used: numbered {app_id}")
                alerts.append(("Application renumbered", app_id,
                               f"The website gave it {old_id}, which another application already has. "
                               f"Its confirmation email shows {app_id}."))
        if problems:
            print(f" - {app_id}: rejected ({'; '.join(problems)[:200]})")
            g.move(f["id"], APPS_FOLDER, INCOMING, REJECTED)
            alerts.append(("Application not added", app_id, "Problems: " + "; ".join(problems)))
            continue
        applied = received_date(f)
        year = vals.get("license_year") or str(year_for_application(cfg, vals, applied))
        base = [APPS_FOLDER, cfg["folder"], year]
        g.ensure_folder(APPS_FOLDER)
        g.ensure_folder(APPS_FOLDER, cfg["folder"])
        g.ensure_folder(*base)
        links = []
        for akey, label, ext, data in atts:
            ctype = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}.get(ext, "application/octet-stream")
            name = signature_file_name(app_id) if akey == "signature" else f"{app_id} - {safe_filename(label)}.{ext}"
            it = g.upload(base + [name], data, ctype, rename=akey != "signature")
            links.append(it.get("webUrl", ""))
            if akey == "signature":
                APPLICANT_SIGNATURES[app_id] = data
        vals.update({
            "submitted": s(p.get("submitted"))[:16] or now_stamp(),
            "source": "Online", "status": "Received", "license_year": year,
            "payment_status": "Pending",
            # how the applicant said they'll pay (website form, Dec 19, 2026); until it's marked paid this is
            # what to expect. A prorated fee can't use the fixed link, so it's check or cash.
            "payment_type": expected_payment(cfg, vals.get("pay_plan"), fee_for(cfg, year, applied)),
            "fee": f"{fee_for(cfg, year, applied):.2f}", "expires": expires_for(cfg, year).isoformat(),
            "attachments": " ".join(links),
        })
        pdf = fill_form(cfg, dict(vals, _signature_png=APPLICANT_SIGNATURES.get(app_id)))
        it = g.upload(base + [f"{app_id} - Application.pdf"], pdf, "application/pdf", rename=True)
        vals["application_pdf"] = it.get("webUrl", "")
        reg.add_row(key, cfg, vals)
        g.move(f["id"], APPS_FOLDER, INCOMING, PROCESSED)
        alerts.append(("New application", app_id, "Check payment, then fill in: " +
                       ", ".join(lbl for _, lbl in cfg["checks"])))
        print(f" + {app_id}: added")


# ── Clerk Hub notes ───────────────────────────────────────────────────
# The Clerk Hub's Licenses tab doesn't edit the register itself. It saves a small note,
# request-<application number>-<time>.json, in License Applications/Requests and starts
# this workflow. Each note is checked, applied to the register, then saved in
# Requests/Processed with its result ("done: ..." / "not changed: ..." / "refused: ...")
# so the hub can show what happened. Kinds:
#   mark-paid   payment_type (Cash, Check, QuickBooks), payment_date, check_number for a check
#   check-done  check (a check column of that license), date, initials (required)
#   resend      email the issued license again (clears license_sent)
#   For licenses with "handover" set, once issued:
#   contacted   method (one of contact_methods), date: how the holder was told it's ready
#   ready-email send the ready-for-pickup email (sent later in the same run)
#   handed-over method (one of handover_methods: Picked up, Mailed), date
#   mailed      date (mail_copy licenses, Short Term Rental: the formal copy was mailed)
#   paper-application  a paper form the Clerk typed in: fields (the answers), received (the
#               date the office got it), scan (paper-<number>-<time>.pdf/.jpg/.png saved beside
#               the note, required) and files ({attachment key: paper-<number>-<time>-<key>.pdf},
#               required on the same terms as online: proof of training for new applications). Adds a register row with source "Paper": no
#               certification or signature is filled in, no form is printed with the answers,
#               and no confirmation email goes out. The scan is saved as the application.
def note_day(note, key):
    t = s(note.get(key)) or today().isoformat()
    try:
        d = datetime.strptime(t, "%Y-%m-%d").date()
    except ValueError:
        return None, "bad date"
    if d > today():
        return None, "date is in the future"
    return d, None


def check_request(note, app_id, cfg):
    """(clean request, None) or (None, why it was refused)."""
    if not isinstance(note, dict):
        return None, "not readable"
    kind = s(note.get("kind"))
    if s(note.get("application_id")) != app_id:
        return None, "application number doesn't match the file name"
    if kind == "mark-paid":
        method = s(note.get("payment_type"))
        if method not in PAY_METHODS:
            return None, "unknown payment method"
        if method not in cfg.get("pay_methods", PAY_METHODS):
            return None, f"{cfg['name']} payments are {' or '.join(m.lower() for m in cfg['pay_methods'])} only"
        check = s(note.get("check_number")) if method == "Check" else ""
        if method == "Check" and not re.fullmatch(r"\d{1,12}", check):
            return None, "check number missing or not a number"
        d, why = note_day(note, "payment_date")
        if why:
            return None, why
        return {"kind": kind, "method": method, "check": check, "day": d}, None
    if kind == "check-done":
        col = s(note.get("check"))
        if col not in [c for c, _ in cfg["checks"]]:
            return None, "unknown check"
        initials = s(note.get("initials")).upper()
        if not initials:                            # required (Luke, Dec 18, 2026)
            return None, "initials are required"
        if not re.fullmatch(r"[A-Z]{1,4}", initials):
            return None, "initials should be 1 to 4 letters"
        d, why = note_day(note, "date")
        if why:
            return None, why
        return {"kind": kind, "check": col, "initials": initials, "day": d}, None
    if kind == "resend":
        if cfg.get("handover"):
            return None, "this license is handed over, not emailed"
        return {"kind": kind}, None
    if kind in ("contacted", "handed-over"):
        if not cfg.get("handover"):
            return None, "this license is emailed, not handed over"
        allowed = cfg.get("contact_methods" if kind == "contacted" else "handover_methods", [])
        method = s(note.get("method"))
        if method not in allowed:
            return None, "unknown method"
        d, why = note_day(note, "date")
        if why:
            return None, why
        return {"kind": kind, "method": method, "day": d}, None
    if kind == "mailed":
        if not cfg.get("mail_copy"):
            return None, "this license has no mailed copy"
        d, why = note_day(note, "date")
        if why:
            return None, why
        return {"kind": kind, "day": d}, None
    if kind == "ready-email":
        if not cfg.get("handover"):
            return None, "this license is emailed, not handed over"
        return {"kind": kind}, None
    return None, "unknown request kind"


def apply_request(row, req, cfg):
    """(updates, result) for one checked note. updates is None when nothing changes."""
    status = s(row.get("status"))
    stamp = today().isoformat()
    notes = s(row.get("clerk_notes"))
    if status in ("Void", "Denied", "Withdrawn"):
        return None, f"not changed: the application is {status}"
    if req["kind"] == "mark-paid":
        if s(row.get("payment_status")).lower() == "paid":
            return None, "not changed: already Paid"
        how = PAY_METHODS[req["method"]] + (f" #{req['check']}" if req["check"] else "")
        upd = {"payment_status": "Paid", "payment_type": PAY_METHODS[req["method"]],
               "payment_date": req["day"].isoformat(),
               "clerk_notes": (notes + f" Marked paid in Clerk Hub {stamp} ({how}).").strip()}
        if req["check"]:
            upd["check_number"] = req["check"]
        return upd, "done: marked Paid"
    if req["kind"] == "check-done":
        label = dict(cfg["checks"])[req["check"]]
        if s(row.get(req["check"])):
            return None, f"not changed: {label.lower()} already recorded"
        value = (req["initials"] + " " if req["initials"] else "") + req["day"].isoformat()
        return ({req["check"]: value,
                 "clerk_notes": (notes + f" {label} recorded in Clerk Hub {stamp}.").strip()},
                f"done: {label.lower()} recorded")
    if req["kind"] == "mailed":
        if status != "Issued":
            return None, "not changed: the license isn't issued yet"
        if s(row.get("mailed")):
            return None, f"not changed: already {s(row.get('mailed')).lower()}"
        value = f"Mailed {req['day'].isoformat()}"
        return ({"mailed": value,
                 "clerk_notes": (notes + f" License mailed ({req['day'].isoformat()}), recorded in Clerk Hub {stamp}.").strip()},
                "done: mailed recorded")
    if req["kind"] in ("contacted", "ready-email", "handed-over"):
        if status != "Issued":
            return None, "not changed: the license isn't issued yet"
        done = s(row.get("handed_over"))
        if done:
            return None, f"not changed: already {done.split(' 20')[0].lower()}"
        if req["kind"] == "handed-over":
            value = f"{req['method']} {req['day'].isoformat()}"
            return ({"handed_over": value,
                     "clerk_notes": (notes + f" {req['method']} ({req['day'].isoformat()}), recorded in Clerk Hub {stamp}.").strip()},
                    f"done: {req['method'].lower()} recorded")
        if req["kind"] == "contacted":
            entry = f"{req['method']} {req['day'].isoformat()}"
            prev = s(row.get("contacted"))
            if entry in prev.split("; "):
                return None, "not changed: already recorded"
            return ({"contacted": f"{prev}; {entry}" if prev else entry},
                    f"done: {req['method'].lower()} contact recorded")
        # ready-email
        if not EMAIL_RE.match(s(row.get(cfg["email_field"]))):
            return None, "refused: no email address on the application"
        if s(row.get("ready_email_sent")) == READY_QUEUED:
            return None, "not changed: the email is already on its way"
        return {"ready_email_sent": READY_QUEUED}, "done: the ready-for-pickup email will be sent"
    # resend
    if status != "Issued" or not s(row.get("license_sent")):
        return None, "refused: the license hasn't been sent yet"
    return ({"license_sent": "", "clerk_notes": (notes + f" License re-sent from Clerk Hub {stamp}.").strip()},
            "done: the license will be emailed again")


def file_request(g, item, note, result):
    """Save the note with its result in Requests/Processed, then take it out of Requests."""
    body = dict(note) if isinstance(note, dict) else {"raw": s(note)[:500]}
    body["result"] = result
    body["processed"] = now_stamp()
    try:
        g.upload([APPS_FOLDER, REQUESTS, REQUESTS_DONE, item["name"]],
                 json.dumps(body, indent=1).encode("utf-8"), "application/json", rename=True)
    except Exception as e:
        print(f"   ! could not file {item['name'][:30]} ({type(e).__name__}); left in place")
        return False
    g.delete(item["id"])
    return True


def paper_application(g, reg, key, cfg, app_id, note, items):
    """Add a paper application the Clerk typed in. Returns the result for the note."""
    received, why = note_day(note, "received")
    if why:
        return "refused: received date: " + why
    if (today() - received).days > PAPER_MAX_AGE_DAYS:
        return "refused: received date is more than a year ago"
    fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
    _, vals, _, problems = check_application(
        {"license_type": key, "application_id": app_id, "fields": fields}, paper=True)
    if problems:
        return "refused: " + "; ".join(problems)[:300]
    rows = reg.rows.get(key, [])
    same = cfg.get("renewal_key") or ["name", "dob"]   # who the application is for (operator: name + dob; accommodations: property + owner email)
    for r in rows:              # the same note twice (a run stopped before filing it)
        if (s(r.get("source")) == "Paper"
                and all((as_date(r.get(f)) == as_date(vals.get(f))) if f == "dob" else (norm(r.get(f)) == norm(vals.get(f))) for f in same)
                and as_date(r.get("submitted")) == received):
            return "not changed: already in the register as " + s(r.get("application_id"))
    if any(s(r.get("application_id")) == app_id for r in rows):
        app_id = vals["application_id"] = fresh_id(app_id, rows)
    # The scan of the signed paper form is always required; each of the license's attachments
    # is required on the same terms as online (proof of training: new applications only), and
    # one the Clerk adds anyway is kept (Luke, Dec 18, 2026).
    wanted = [("scan", "Paper application", True)] + [
        (akey, label, (s(vals.get(req[0])) == req[1]) if isinstance(req, (tuple, list)) else bool(req))
        for akey, label, req in cfg["attachments"]]
    given = note.get("files") if isinstance(note.get("files"), dict) else {}
    found = []
    for akey, label, required in wanted:
        name = s(note.get("scan")) if akey == "scan" else s(given.get(akey))
        if not name:
            if required:
                return f"refused: {label.lower()} file is required"
            continue
        m = PAPER_SCAN_RE.match(name)
        if not m or m.group(1) != s(note.get("application_id")) or (m.group(3) or "scan") != akey:
            return f"refused: {label.lower()} file name doesn't match"
        item = next((i for i in items if i.get("name") == name and "file" in i), None)
        if item is None:
            return f"refused: {label.lower()} file not found in Requests"
        data = g.download(item["id"])
        ext = m.group(4)
        if not data or len(data) > MAX_FILE_BYTES * 3:
            return f"refused: {label.lower()} file is empty or too big"
        if not any(data[:16].startswith(mg) for mg in MAGIC[ext]):
            return f"refused: {label.lower()} file isn't a real {ext.upper()}"
        found.append((label, item, data, ext))
    year = str(year_for_application(cfg, vals, received))
    base = [APPS_FOLDER, cfg["folder"], year]
    g.ensure_folder(APPS_FOLDER, cfg["folder"])
    g.ensure_folder(*base)
    links = []
    for label, item, data, ext in found:
        ctype = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}[ext]
        it = g.upload(base + [f"{app_id} - {safe_filename(label)}.{ext}"], data, ctype, rename=True)
        links.append(it.get("webUrl", ""))
    vals.update({
        "submitted": received.isoformat(), "source": "Paper", "status": "Received",
        "license_year": year, "payment_status": "Pending", "payment_type": "",
        "fee": f"{fee_for(cfg, year, received):.2f}", "expires": expires_for(cfg, year).isoformat(),
        "attachments": " ".join(links[1:]), "application_pdf": links[0],
        "clerk_notes": f"Paper application received {received.isoformat()}, entered in Clerk Hub {today().isoformat()}.",
    })
    reg.add_row(key, cfg, vals)
    for _, item, _, _ in found:
        g.move(item["id"], APPS_FOLDER, REQUESTS, REQUESTS_DONE)
    return f"done: added from a paper application as {app_id}"


def process_requests(g, reg):
    prefixes = {p: key for key, cfg in LICENSE_TYPES.items() if cfg.get("enabled")
                for p in [cfg["prefix"]] + cfg.get("old_prefixes", [])}
    notes = []
    # scans the Clerk Hub sent in pieces (over 1 MB) are put back together before the notes are read
    try:
        folder = g.item(APPS_FOLDER, REQUESTS)
        if folder:
            hub_pieces.join_pieces(g.h, DRIVE_ID, folder.get("id"), dry_run=DRY_RUN)
    except Exception as e:     # never let a piece stop the run; the scan waits for the next run
        print(f" - attachment pieces: skipped this run ({type(e).__name__})")
    items = g.children(APPS_FOLDER, REQUESTS)
    for it in items:
        m = REQUEST_NAME_RE.match(it.get("name", "")) if "file" in it else None
        if m:
            notes.append((int(m.group(2)), m.group(1), it))
    for _, app_id, it in sorted(notes, key=lambda x: x[0]):
        key = prefixes.get(app_id[:3])
        try:
            note = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            note = None
        if key and isinstance(note, dict) and s(note.get("kind")) == "remake":
            cfg = LICENSE_TYPES[key]
            row = next((r for r in reg.rows.get(key, []) if s(r.get("application_id")) == app_id), None)
            if s(note.get("application_id")) != app_id:
                result = "refused: application number doesn't match the file name"
            elif row is None:
                result = "refused: not in the register"
            elif s(row.get("status")) in ("Void", "Denied", "Withdrawn"):
                result = f"not changed: the application is {s(row.get('status'))}"
            else:
                try:
                    result = remake(g, reg, key, cfg, row)
                except Exception as e:
                    print(f" - {app_id}: remake failed ({type(e).__name__}); trying again next run")
                    continue
            print(f" - {app_id}: hub remake: {result.split(':')[0]}")
            file_request(g, it, note, result)
            continue
        if key and isinstance(note, dict) and s(note.get("kind")) == "paper-application":
            cfg = LICENSE_TYPES[key]
            if s(note.get("application_id")) != app_id:
                result = "refused: application number doesn't match the file name"
            else:
                try:
                    result = paper_application(g, reg, key, cfg, app_id, note, items)
                except Exception as e:
                    print(f" - {app_id}: paper application failed ({type(e).__name__}); trying again next run")
                    continue
            print(f" - {app_id}: hub paper-application: {result.split(':')[0]}")
            file_request(g, it, note, result)
            continue
        if not key:
            req, why = None, "not a license this system handles"
        else:
            cfg = LICENSE_TYPES[key]
            req, why = check_request(note, app_id, cfg)
        if not req:
            print(f" - {app_id}: hub note refused ({why})")
            file_request(g, it, note, "refused: " + why)
            continue
        row = next((r for r in reg.rows.get(key, []) if s(r.get("application_id")) == app_id), None)
        if row is None:
            print(f" - {app_id}: hub note refused (not in the register)")
            file_request(g, it, note, "refused: not in the register")
            continue
        upd, result = apply_request(row, req, cfg)
        if upd and not reg.write(key, cfg, row, upd):
            print(f" - {app_id}: hub note could not be written; trying again next run")
            continue
        print(f" - {app_id}: hub {req['kind']}: {result.split(':')[0]}")
        file_request(g, it, note, result)


def confirmations(g, reg):
    for key, rows in reg.rows.items():
        cfg = LICENSE_TYPES[key]
        for row in rows:
            if s(row.get("confirmation_sent")) or s(row.get("source")) != "Online":
                continue
            to = s(row.get(cfg["email_field"]))
            if not EMAIL_RE.match(to):
                continue
            app_id = s(row.get("application_id"))
            pdf = fill_form(cfg, dict(row, _signature_png=applicant_signature(g, cfg, row)))
            if g.send_mail(to, f"Application received: {cfg['name']} {app_id}", confirmation_email(cfg, row),
                           [(f"{app_id} - Application.pdf", pdf)], reply_to=contact(cfg)["email"]):
                reg.write(key, cfg, row, {"confirmation_sent": now_stamp()})
                print(f" > {app_id}: confirmation sent")


def number_series(cfg, row):
    """Which series a new number belongs to. "issue_year" (operator's licenses): the
       calendar year it is issued, so numbers start over on January 1. Otherwise the
       license year."""
    if cfg.get("number_series") == "issue_year":
        d = as_date(row.get("issued_date")) or today()
        return str(d.year)
    return s(row.get("license_year"))


def next_number(cfg, rows, row=None):
    """The next {seq}. With number_per_year, numbers start over each year (the license
       year, or the issue year when number_series is "issue_year"), and first_number is
       {year: first seq} for the year(s) that started before this system; a later year
       with no numbers yet starts at 1."""
    rx = re.compile(cfg["number_regex"])
    per_year = cfg.get("number_per_year") and row is not None
    year = number_series(cfg, row) if row is not None else ""
    if per_year and cfg.get("number_series") == "issue_year":
        pool = [r for r in rows if s(r.get(cfg["number_column"])).startswith(year + "-")]
    elif per_year:
        pool = [r for r in rows if s(r.get("license_year")) == year]
    else:
        pool = rows
    seqs = [int(m.group(1)) for r in pool for m in [rx.match(s(r.get(cfg["number_column"])))] if m]
    if seqs:
        return max(seqs) + 1
    first = cfg.get("first_number")
    if per_year:
        first = first or {}
        if year in first:
            return first[year]
        if first and re.fullmatch(r"\d{4}", year) and int(year) > max(int(k) for k in first):
            return 1
        return None
    return first


def post_ready_notice(cfg, row):
    """Ask Make to post a "ready" message to the Licenses chat in Teams. Never stops the run;
       the log shows only the application number."""
    app_id = s(row.get("application_id"))
    if DRY_RUN:
        print(f"   [dry run] would post {app_id} to the Licenses chat")
        return False
    body = {"form_type": "license_ready_notice", "application_id": app_id, "license": cfg["name"],
            "license_number": s(row.get(cfg["number_column"])), "name": s(row.get(cfg["title_field"])),
            "phone": s(row.get("phone")).lstrip("'"), "email": s(row.get(cfg["email_field"])),
            "expires": fmt_date(row.get("expires"))}
    try:
        r = requests.post(MAKE_HOOK, json=body, timeout=30)
        ok = r.status_code < 400
    except requests.RequestException:
        ok = False
    if not ok:
        print(f" - {app_id}: couldn't post to the Licenses chat (the license itself is saved)")
    return ok


def pickup_emails(g, reg):
    """Send each ready-for-pickup email the Clerk Hub asked for (ready_email_sent = Queued)."""
    for key, rows in reg.rows.items():
        cfg = LICENSE_TYPES[key]
        if not cfg.get("handover"):
            continue
        for row in rows:
            if s(row.get("ready_email_sent")) != READY_QUEUED:
                continue
            app_id = s(row.get("application_id"))
            to = s(row.get(cfg["email_field"]))
            if not EMAIL_RE.match(to) or s(row.get("handed_over")):
                reg.write(key, cfg, row, {"ready_email_sent": ""})
                continue
            if g.send_mail(to, f"Ready for pickup: {cfg['name']} {s(row.get(cfg['number_column']))}",
                           ready_email(cfg, row)):
                stamp = now_stamp()
                prev = s(row.get("contacted"))
                entry = f"Email {stamp[:10]}"
                reg.write(key, cfg, row, {"ready_email_sent": stamp,
                                          "contacted": prev if entry in prev.split("; ") else
                                          (f"{prev}; {entry}" if prev else entry)})
                print(f" > {app_id}: ready-for-pickup email sent")


def issued_document(g, cfg, row):
    """(PDF bytes, "License" or "Approved") for an issued row, the same way issue() makes it."""
    if cfg.get("license_sheet"):
        return license_sheet(cfg, row), "License"
    if cfg.get("license_pdf"):
        return fill_license(cfg, row), "License"
    return fill_form(cfg, dict(row, _signature_png=applicant_signature(g, cfg, row)), issued=True), "Approved"


def remake(g, reg, key, cfg, row):
    """The Clerk Hub's "Make it again" (remake note) for an issued license that's no longer under
       Recently issued (Luke, Dec 22, 2026): the license PDF is built again from its register row and
       saved over the old one, under the same name. Nothing is emailed or posted to Teams, and the
       register is left alone (same number, dates and hand-over); only a missing or different
       issued_pdf link is filled in. The note in Requests/Processed is the record. Returns the result."""
    if s(row.get("status")) != "Issued" or not s(row.get("license_sent")):
        return "refused: the license hasn't been issued and saved yet"
    if (cfg.get("license_sheet") or (cfg.get("license_pdf") or {}).get("signature")) and not SIGNATURE["png"]:
        return "refused: the clerk signature picture couldn't be read this run; try again"
    if cfg.get("license_doc") and not SIGNATURE["treasurer_png"]:
        return "refused: the Treasurer signature picture couldn't be read this run; try again"
    pdf, doc = issued_document(g, cfg, row)
    app_id = s(row.get("application_id"))
    it = g.upload([APPS_FOLDER, cfg["folder"], s(row.get("license_year")), f"{app_id} - {doc}.pdf"], pdf, "application/pdf")
    extra = license_doc(cfg, row)
    if extra:
        ex = g.upload([APPS_FOLDER, cfg["folder"], s(row.get("license_year")), f"{app_id} - License.pdf"], extra, "application/pdf")
        xlink = ex.get("webUrl", "")
        if cfg.get("mail_copy") and xlink and xlink != "(dry run)" and xlink != s(row.get("license_pdf")):
            reg.write(key, cfg, row, {"license_pdf": xlink})
    link = it.get("webUrl", "")
    if link and link != "(dry run)" and link != s(row.get("issued_pdf")):
        reg.write(key, cfg, row, {"issued_pdf": link})
    return (f"done: {doc.lower()}{' and license' if extra else ''} made again and saved over the old "
            f"PDF{'s' if extra else ''} (not emailed)")


def issue(g, reg, alerts):
    for key, rows in reg.rows.items():
        cfg = LICENSE_TYPES[key]
        for row in rows:
            status = s(row.get("status"))
            app_id = s(row.get("application_id"))
            if status in ("Void", "Denied", "Withdrawn"):
                continue
            ready = (s(row.get("payment_status")).lower() == "paid"
                     and all(s(row.get(c)) for c, _ in cfg["checks"]))
            if status != "Issued" and ready:
                number = s(row.get(cfg["number_column"]))
                if not number:
                    seq = next_number(cfg, rows, row)
                    if seq is None:
                        alerts.append(("Starting number needed", app_id,
                                       f"Set first_number for {cfg['name']} in license_types.py, "
                                       "or type the number in the register yourself."))
                        continue
                    ly = s(row.get("license_year"))
                    iy = str((as_date(row.get("issued_date")) or today()).year)
                    number = cfg["number_format"].format(seq=seq, yy=ly[-2:], yyyy=ly, issued_yyyy=iy,
                                                         start=(int(ly) - 1) if ly.isdigit() else ly)
                upd = {"status": "Issued", cfg["number_column"]: number,
                       "issued_date": s(row.get("issued_date")) or today().isoformat()}
                if not s(row.get("expires")):
                    upd["expires"] = expires_for(cfg, row.get("license_year")).isoformat()
                reg.write(key, cfg, row, upd)
                status = "Issued"
                print(f" * {app_id}: issued")
            if status == "Issued" and not s(row.get("license_sent")):
                if cfg.get("license_doc") and not SIGNATURE["treasurer_png"]:
                    # Not sent without the Treasurer's signature; tried again on the next run
                    alerts.append(("License not sent yet", app_id,
                                   f"The Treasurer signature picture ({TREASURER_SIGNATURE_FILE} in "
                                   f"{SIGNATURE_FOLDER}) couldn't be read this run, so the {cfg['name']} "
                                   "wasn't emailed. It goes out on the next run that can read it."))
                    continue
                pdf, doc = issued_document(g, cfg, row)
                extra = license_doc(cfg, row)
                if cfg.get("license_sheet") and not s(cfg.get("apply_url")):
                    alerts.append(("Renewal QR code left off", app_id,
                                   f"Set apply_url for {cfg['name']} in license_types.py to the "
                                   "online form's page; until then the cards say to contact the Clerk."))
                year = s(row.get("license_year"))
                it = g.upload([APPS_FOLDER, cfg["folder"], year, f"{app_id} - {doc}.pdf"], pdf, "application/pdf")
                xlink = ""
                if extra:
                    ex = g.upload([APPS_FOLDER, cfg["folder"], year, f"{app_id} - License.pdf"], extra, "application/pdf")
                    xlink = ex.get("webUrl", "") if cfg.get("mail_copy") else ""
                if cfg.get("handover"):
                    # Saved for printing; the Clerk contacts the holder and hands it over
                    if reg.write(key, cfg, row, {"license_sent": "Saved for pickup " + now_stamp(),
                                                 "issued_pdf": it.get("webUrl", "")}):
                        print(f" > {app_id}: license saved for pickup")
                        if not post_ready_notice(cfg, row):
                            alerts.append(("License ready to hand over", app_id,
                                           "Print it from the register, contact the holder, and record it in the Clerk Hub."))
                    continue
                to = s(row.get(cfg["email_field"]))
                sent = True
                if EMAIL_RE.match(to):
                    sent = g.send_mail(to, f"{cfg.get('issued_subject', 'Approved')}: {cfg['name']} {s(row.get(cfg['number_column']))}",
                                       issued_email(cfg, row, reissue=bool(s(row.get("issued_pdf")))),
                                       ([(f"{s(row.get(cfg['number_column']))} - {cfg['name']}.pdf", extra),
                                         (f"{s(row.get(cfg['number_column']))} - Approved application.pdf", pdf)]
                                        if extra else
                                        [(f"{s(row.get(cfg['number_column']))} - {cfg['name']}.pdf", pdf)]),
                                       reply_to=contact(cfg)["email"])
                if sent:
                    reg.write(key, cfg, row, dict({"license_sent": now_stamp(), "issued_pdf": it.get("webUrl", "")},
                                                  **({"license_pdf": xlink} if xlink else {})))
                    print(f" > {app_id}: {doc.lower()} copy sent")


def renewals(g, reg):
    t = today()
    for key, rows in reg.rows.items():
        cfg = LICENSE_TYPES[key]
        if not cfg.get("renewal_notice"):            # reminders off for this license
            continue
        m, d = cfg["renewal_notice"]
        if (t.month, t.day) < (m, d):
            continue
        nxt = t.year + 1
        applied = {tuple(norm(r.get(k)) for k in cfg["renewal_key"])
                   for r in rows if s(r.get("license_year")) == str(nxt) and s(r.get("status")) not in ("Void", "Withdrawn")}
        for row in rows:
            if (s(row.get("status")) != "Issued" or s(row.get("license_year")) != str(t.year)
                    or s(row.get("renewal_notice_sent"))):
                continue
            if tuple(norm(row.get(k)) for k in cfg["renewal_key"]) in applied:
                continue
            to = s(row.get(cfg["email_field"]))
            if EMAIL_RE.match(to) and g.send_mail(to, f"Time to renew: {cfg['name']} for {nxt}",
                                                  renewal_email(cfg, row, nxt), reply_to=contact(cfg)["email"]):
                reg.write(key, cfg, row, {"renewal_notice_sent": now_stamp()})
                print(f" > {s(row.get('application_id'))}: renewal reminder sent")


def waiting_items(reg):
    out = []
    for key, rows in reg.rows.items():
        cfg = LICENSE_TYPES[key]
        for row in rows:
            status = s(row.get("status"))
            if status == "Issued" and cfg.get("handover") and not s(row.get("handed_over")):
                contacted = s(row.get("contacted"))
                out.append((cfg["name"], s(row.get("application_id")),
                            f"Waiting for pickup (contacted: {contacted})" if contacted
                            else "Ready to hand over: contact the holder"))
                continue
            if (status == "Issued" and cfg.get("mail_copy") and s(row.get("license_sent"))
                    and not s(row.get("mailed"))):
                out.append((cfg["name"], s(row.get("application_id")),
                            "Ready to mail: print the license, mail it, and mark it mailed in the Clerk Hub"))
                continue
            if status in ("Issued", "Void", "Denied", "Withdrawn"):
                continue
            need = []
            if s(row.get("payment_status")).lower() != "paid":
                need.append("payment")
            need += [lbl for c, lbl in cfg["checks"] if not s(row.get(c))]
            if need:
                out.append((cfg["name"], s(row.get("application_id")), "Waiting on: " + ", ".join(need)))
    return out


def clerk_emails(g, reg, alerts):
    state_parts = [APPS_FOLDER, ALERT_STATE]
    st = {}
    it = g.item(*state_parts)
    if it:
        try:
            st = json.loads(g.download(it["id"]).decode("utf-8"))
        except Exception:
            st = {}
    now = chicago_now()
    waiting = waiting_items(reg)
    morning = (now.weekday() in ALERT_WEEKDAYS and ALERT_HOUR <= now.hour < ALERT_LATEST
               and st.get("last_digest") != now.date().isoformat())
    if not alerts and not (morning and waiting):
        return
    items = [(a, b, c) for a, b, c in alerts] + ([("Still waiting", b, c) for _, b, c in waiting] if morning else [])
    lis = "".join(f"<li><strong>{escape(a)}</strong>: {escape(b)}. {escape(c)}</li>" for a, b, c in items)
    html = wrap({"name": "Licenses"}, "Licenses waiting on you",
                f"<ul>{lis}</ul><p>Open License Register.xlsx in Records Archive &gt; Permits &gt; {escape(FOLDER)}.</p>")
    if g.send_mail(ALERT_TO, f"Licenses: {len(items)} item(s) need you", html):
        if morning:
            st["last_digest"] = now.date().isoformat()
        g.upload(state_parts, json.dumps(st).encode(), "application/json")


def main():
    print("Licenses run" + (" (dry run)" if DRY_RUN else ""))
    g = Graph()
    for parts in ([APPS_FOLDER], [APPS_FOLDER, INCOMING], [APPS_FOLDER, REQUESTS],
                  [APPS_FOLDER, REQUESTS, REQUESTS_DONE]):
        g.ensure_folder(*parts)
    reg = Register(g)
    load_signature(g)
    alerts = []
    steps = (("hub notes", lambda: process_requests(g, reg)),
             ("intake", lambda: intake(g, reg, alerts)), ("confirmations", lambda: confirmations(g, reg)),
             ("issue", lambda: issue(g, reg, alerts)), ("pickup emails", lambda: pickup_emails(g, reg)),
             ("renewals", lambda: renewals(g, reg)),
             ("clerk emails", lambda: clerk_emails(g, reg, alerts)))
    failed = False
    for name, fn in steps:
        try:
            fn()
        except Exception as e:          # keep going; one bad step shouldn't stop the rest
            failed = True
            print(f" ! {name} failed: {type(e).__name__}")
    print("Done")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
