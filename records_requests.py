"""
records_requests.py: public records requests for the Town of Winchester, from the moment a
request arrives until the Clerk completes it. Plan approved by Luke on Dec 24, 2026.

Where everything is (Records Archive > Documents > Internal Only > Records Requests, private;
the portal sync never publishes anything in an "Internal Only" folder):

  Records Request Log.xlsx   the official log (Ordinance 2026-03, Section IV.D): one row per request
  Incoming/                  RR-YYYYMMDD-XXXX.json files that Make saves from the website form
  Hub notes/                 notes the Clerk Hub saves (note-...json) and Make saves from the
                             day-3 confirm page (choice-...json); each is filed in Hub notes/Processed
                             with what was done
  Uploads/                   pieces of files the Clerk Hub uploads for Complete request (the Hub can
                             send 1 MB at a time, so bigger files come in pieces and are joined here)
  Request files/<year>/<number>/   a copy of everything sent to the requester
  records-view.json          what the Clerk Hub's Records section shows (written every run)
  email-state.json           when the Inbox was last checked, and which emails were already looked at
  settings.json              {"test_mode": true}: while test mode is on, every email meant for a
                             requester goes to the Clerk instead (Luke, Dec 24, 2026). The Hub's
                             Records section turns it on and off. No file = test mode on.

Each run, in order:
  1. HUB NOTES: log a request (paper, email, phone, walk-in, mail), more time Yes / No (from the
     Hub or the confirm page), complete (files from the Hub or from SharePoint), deny, withdraw.
  2. INTAKE: each new website request in Incoming is checked and added to the log.
     EMAIL (when settings.json has "email_intake": true): mail in the Clerk's Inbox that reads like a
     records request is added to the log as an Email request; its received email waits until the Clerk
     presses Send received email (or Not a request) in the Hub. See EMAIL-INTAKE-SETUP.md.
  3. RECEIVED EMAILS: "We received your request" to each requester with an email address.
  4. DAY 3: at 9 AM Central on business day 3, if the request isn't completed, the Clerk gets an
     email asking whether more time is needed, with Yes and No buttons. The buttons open a page on the
     records portal (request-check.html) with one confirm button, because email security scanners open
     links in emails by themselves. The page sends the answer to Make, which saves it in Hub notes.
     Yes emails the requester that it's taking a little longer than usual, with a date (business day
     10 by default, the Ordinance 2026-03 standard). No changes nothing.
  5. OVERDUE: a request still open after business day 10 (or the promised date) is emailed to the
     Clerk once. Nothing goes to the requester automatically.
  6. CLERK EMAIL: new requests and anything that needs the Clerk, in one email.
  7. HUB VIEW: records-view.json for the Clerk Hub.

Business days: Monday to Friday, minus federal holidays (observed) and days the Clerk Hub's Close
office marks closed (from public/hours.json, which public_hours.py publishes). Day 1 is the first
business day after the day the request arrives. Wis. Stat. 19.35(4)(a) sets no number of days
("as soon as practicable and without delay"); the 10 working days come from Ordinance 2026-03.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public. This script never
commits anything and prints request numbers only, never names, addresses or emails.

Runs from .github/workflows/records_requests.yml. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID,
AZURE_CLIENT_SECRET (existing secrets). DRY_RUN=1 builds everything but sends and writes nothing.
IMPORT_OLD_LOG=1 copies the rows of the Microsoft Form's response workbook into the log once.
No Claude and no API keys other than the Town's own Microsoft app.
"""

import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import secrets
import sys
import urllib.parse
from datetime import date, datetime, timedelta
from html import escape

try:
    import requests
except ImportError:          # the tests run without it
    requests = None

# ── Settings ──────────────────────────────────────────────────────────
DRIVE_ID   = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq"   # Records Archive > Documents
BASE       = ["Internal Only", "Records Requests"]
LOG_NAME   = "Records Request Log.xlsx"
SHEET      = "Requests"
TABLE      = "RecordsRequests"
INCOMING, PROCESSED, REJECTED = "Incoming", "Processed", "Rejected"
NOTES, NOTES_DONE = "Hub notes", "Processed"
UPLOADS    = "Uploads"
FILES      = "Request files"
VIEW_FILE  = "records-view.json"
SETTINGS_FILE = "settings.json"

SEND_FROM  = "luke@winchester.wi.gov"      # real mailbox (clerk@ is a forward, not a mailbox)
ALERT_TO   = "luke@winchester.wi.gov"      # the Clerk's own emails (mail sent to clerk@ from this mailbox never arrives)
TEST_TO    = "luke@winchester.wi.gov"      # where requester emails go while test mode is on
CLERK_EMAIL = "clerk@winchester.wi.gov"    # replies go here
CLERK_NAME  = "Luke Huybrecht"
CLERK_TITLE = "Town Clerk, Town of Winchester"
CLERK_PHONE = "715-686-2123"
TOWN_ADDR   = "7228 CTH W, Winchester, WI 54557"
TOWN_SITE   = "winchesterwi.com"
CHECK_PAGE  = "https://records.winchesterwi.com/request-check.html"
HUB_URL     = "https://claude.ai/artifact/WkGzEtzk7daFTES3Q3DQ9y"
OLD_LOG_USER = "luke@winchester.wi.gov"
OLD_LOG_PATH = "Winchester Town Public Records Request Form.xlsx"   # the Microsoft Form's responses (OneDrive root)

CHECK_DAY      = 3        # business day of the Clerk's "need more time?" email
TYPICAL_DAYS   = 5        # "typically filled within 3 to 5 business days"
STANDARD_DAYS  = 10       # Ordinance 2026-03, Section V.B
CHECK_HOUR     = 9        # 9 AM Central
MAX_PROMISE_DAYS = 90     # a promised date further away than this is refused as a typo
EMAIL_MAX_BYTES  = 20_000_000    # files per email; more go in a second email ("part 2 of 2")
FILE_MAX_BYTES   = 20_000_000    # one file bigger than this can't be emailed
INLINE_MAX_BYTES = 3_000_000     # up to this, attachments go in one request; above, Outlook's upload
RECEIVED_MAX_AGE_DAYS = 366      # a received date older than this is refused as a typo

STATUSES   = ("Received", "More time", "Completed", "Denied", "Partly denied", "Withdrawn", "Not a request")
OPEN       = ("Received", "More time")
SOURCES    = ("Online", "Paper", "Email", "Phone", "In person", "Mail")
DELIVERIES = ("Emailed", "Pickup", "Mailed", "In person", "Phone")
RECORD_TYPES = ("Meeting minutes", "Financial reports", "Permits and licenses", "Tax roll and assessments",
                "Election records", "Other")
DEPARTMENTS = ("Clerk", "Treasurer", "Supervisor", "Chairman", "Planning and Zoning", "Town Crew", "Fire",
               "EMS", "Other", "Not sure")
FORM_DELIVERY = ("Digital (PDF), emailed", "Printed copy, mailed", "Printed copy, pickup", "View in person")
CONTACT_METHODS = ("Email", "Phone", "Mail", "None")

COLUMNS = ["request_id", "received", "source", "status", "contact_name", "contact_method", "email", "phone",
           "mailing_address", "record_types", "date_start", "date_end", "not_date_specific", "departments",
           "delivery", "additional_info", "needed_by", "fee_ack", "confirmation_sent", "check_day",
           "check_sent", "check_code", "more_time", "delay_sent", "promised_by", "overdue_sent", "completed",
           "how_completed", "files_sent", "fee", "denial_basis", "rate_code", "satisfaction", "notes",
           "intake_file"]

GRAPH = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
# Reference numbers: RR-YYYYMMDD-NN, two digits at the end (Luke, Dec 27 2026). The older
# RR-YYYYMMDD-XXXX (four letters and digits) stays valid for requests already logged.
RR_ID = r"RR-\d{8}-(?:\d{2,3}|[A-Z0-9]{4})"
ID_RE = re.compile(r"^" + RR_ID + r"$")
ANY_ID_RE = re.compile(r"^(" + RR_ID + r"|MSF-\d{1,6})$")
NOTE_RE = re.compile(r"^(note|choice)-(" + RR_ID + r"|MSF-\d{1,6})-(\d{1,15})\.json$")
PART_RE = re.compile(r"^upload-(" + RR_ID + r"|MSF-\d{1,6})-\d{1,15}-\d{1,3}-\d{1,4}\.part$")
CODE_RE = re.compile(r"^[A-Za-z0-9]{20,40}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LIMITS = {"contact_name": 120, "email": 120, "phone": 40, "mailing_address": 300, "record_other": 120,
          "additional_info": 2000, "dept_other": 120}
REPO = os.path.dirname(os.path.abspath(__file__))


# ── Small helpers ─────────────────────────────────────────────────────
def s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def clean(v, n):
    return re.sub(r"\s+", " ", s(v).replace("\r", " "))[:n].strip()


def clean_block(v, n):
    """Text that keeps its line breaks (the additional info box)."""
    t = s(v).replace("\r\n", "\n").replace("\r", "\n")
    t = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in t.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", t)[:n].strip()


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
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", t)
    if m:
        y = int(m.group(3)); y = y + 2000 if y < 100 else y
        try:
            return date(y, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def long_date(d):
    d = as_date(d)
    return f"{d.strftime('%A, %B')} {d.day}, {d.year}" if d else ""


def short_date(d):
    d = as_date(d)
    return f"{d.strftime('%B')} {d.day}, {d.year}" if d else ""


def chicago_now():
    if os.environ.get("RECORDS_NOW"):                    # tests
        return datetime.strptime(os.environ["RECORDS_NOW"], "%Y-%m-%d %H:%M")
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
    t = re.sub(r"[\\/:*?\"<>|#%\x00-\x1f]+", "-", s(t)).strip(" .-")
    return t[:120] or "file"


def path_url(*parts):
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


def cell(v):
    """A value as it goes into Excel: text that Excel would read as a formula or a number gets a
       leading apostrophe."""
    t = s(v)
    if t and (t[0] in "=+-@" or re.fullmatch(r"[0-9 ()+.\-]+", t)):
        return "'" + t
    return t


def new_code():
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789") for _ in range(24))


def money(v):
    try:
        return f"${float(str(v).replace('$', '').replace(',', '')):,.2f}"
    except (TypeError, ValueError):
        return ""


def split_list(v):
    return [x.strip() for x in re.split(r"[;\n]", s(v)) if x.strip()]


# ── Business days ─────────────────────────────────────────────────────
def _public_hours():
    p = os.path.join(REPO, "public", "public_hours.py")
    spec = importlib.util.spec_from_file_location("public_hours_for_records", p)
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


def closed_days(years):
    """Federal holidays (observed) for the years given, plus days the Clerk Hub's Close office marked
       closed, as published in public/hours.json."""
    out = set()
    try:
        ph = _public_hours()
        for y in years:
            out.update(ph.federal_holidays(y).keys())
    except Exception as e:
        print(f" ! holidays could not be worked out ({type(e).__name__}); counting weekdays only")
    try:
        with open(os.path.join(REPO, "public", "hours.json"), encoding="utf-8") as f:
            j = json.load(f)
        for k in list((j.get("holidays") or {}).keys()) + list((j.get("closed") or {}).keys()):
            d = as_date(k)
            if d:
                out.add(d)
    except (OSError, ValueError):
        pass
    return out


class Calendar:
    def __init__(self, closed=None):
        if closed is None:
            y = today().year
            closed = closed_days(range(y - 1, y + 3))
        self.closed = set(closed)

    def is_business(self, d):
        return d.weekday() < 5 and d not in self.closed

    def day_n(self, received, n):
        """Business day n after the day it arrived (day 1 = the first business day after it)."""
        d, k = as_date(received), 0
        while k < n:
            d += timedelta(days=1)
            if self.is_business(d):
                k += 1
        return d

    def count(self, received, on):
        """Which business day 'on' is for a request received on 'received' (0 on the day it came)."""
        d, k, on = as_date(received), 0, as_date(on)
        while d < on:
            d += timedelta(days=1)
            if self.is_business(d):
                k += 1
        return k


# ── Graph ─────────────────────────────────────────────────────────────
# Microsoft sometimes takes minutes to answer, or answers "busy" (429/5xx). Each call is tried up to
# GRAPH_TRIES times, waiting a little longer each time, before the run gives up (Luke, Dec 31 2026, after an
# incident reports run failed on one slow answer). A POST (an email, a new log row) is tried again only when
# Microsoft answered 429 or 503 (refused, so nothing was done), never after a timeout or another error, so
# nothing is sent or added twice.
GRAPH_TRIES = 4
GRAPH_WAITS = (5, 20, 60)
RETRY_STATUS = (429, 500, 502, 503, 504)


def _retry(do, method="GET", sleep=None):
    import time
    sleep = sleep or time.sleep
    safe = method.upper() != "POST"
    for n in range(GRAPH_TRIES):
        last = n == GRAPH_TRIES - 1
        try:
            r = do()
        except (requests.Timeout, requests.ConnectionError):
            if last or not safe:
                raise
            print(f"   (Microsoft didn't answer; trying again, {n + 2} of {GRAPH_TRIES})")
            sleep(GRAPH_WAITS[min(n, len(GRAPH_WAITS) - 1)])
            continue
        if r.status_code in (RETRY_STATUS if safe else (429, 503)) and not last:
            wait = GRAPH_WAITS[min(n, len(GRAPH_WAITS) - 1)]
            try:
                wait = max(wait, min(int(r.headers.get("Retry-After", 0)), 120))
            except (TypeError, ValueError):
                pass
            print(f"   (Microsoft answered {r.status_code}; trying again, {n + 2} of {GRAPH_TRIES})")
            sleep(wait)
            continue
        return r


class Graph:
    def __init__(self):
        r = _retry(lambda: requests.post(
            f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
            data={"client_id": os.environ["AZURE_CLIENT_ID"],
                  "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                  "grant_type": "client_credentials",
                  "scope": "https://graph.microsoft.com/.default"}, timeout=60), method="TOKEN")
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def path(self, *parts):
        return f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE, *parts)}:"

    def get(self, url, **kw):
        return _retry(lambda: requests.get(url, headers=self.h, timeout=120, **kw))

    def send(self, method, url, **kw):
        h = dict(self.h)
        h.update(kw.pop("headers", {}))
        return _retry(lambda: requests.request(method, url, headers=h, timeout=180, **kw), method=method)

    def item(self, *parts):
        r = self.get(self.path(*parts))
        return r.json() if r.ok else None

    def children(self, *parts):
        out, url = [], self.path(*parts) + "/children?$top=200"
        while url:
            r = self.get(url)
            if r.status_code == 404:
                return []
            r.raise_for_status()
            j = r.json()
            out += j.get("value", [])
            url = j.get("@odata.nextLink")
        return out

    def download(self, item_id, drive=DRIVE_ID):
        r = self.get(f"{GRAPH}/drives/{drive}/items/{item_id}/content")
        r.raise_for_status()
        return r.content

    def item_info(self, drive, item_id):
        r = self.get(f"{GRAPH}/drives/{drive}/items/{item_id}?$select=id,name,size,file,folder")
        return r.json() if r.ok else None

    def upload(self, parts, data, ctype, rename=False):
        """Save a file (creating folders on the way). Returns its item (id, webUrl). Files over 4 MB go
           through an upload session."""
        if DRY_RUN:
            print(f"   [dry run] would save {parts[-1][:14]}…")
            return {"id": "", "webUrl": "(dry run)"}
        if len(data) <= 4_000_000:
            url = self.path(*parts) + "/content" + ("?@microsoft.graph.conflictBehavior=rename" if rename else "")
            r = self.send("PUT", url, data=data, headers={"Content-Type": ctype})
            r.raise_for_status()
            return r.json()
        r = self.send("POST", self.path(*parts) + "/createUploadSession",
                      json={"item": {"@microsoft.graph.conflictBehavior": "rename" if rename else "replace"}})
        r.raise_for_status()
        up, size, chunk = r.json()["uploadUrl"], len(data), 320 * 1024 * 12
        for start in range(0, size, chunk):
            part = data[start:start + chunk]
            rr = requests.put(up, data=part, timeout=300, headers={
                "Content-Length": str(len(part)), "Content-Range": f"bytes {start}-{start + len(part) - 1}/{size}"})
            rr.raise_for_status()
        return rr.json()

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
            r = self.get(f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE[:i])}:")
            if r.ok:
                continue
            parent = (f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE[:i - 1])}:" if i > 1
                      else f"{GRAPH}/drives/{DRIVE_ID}/root")
            rr = self.send("POST", parent + "/children",
                           json={"name": BASE[i - 1], "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
            if not rr.ok and rr.status_code != 409:
                rr.raise_for_status()

    def move(self, item_id, *folder_parts):
        if DRY_RUN:
            return True
        self.ensure_folder(*folder_parts)
        dest = self.item(*folder_parts)
        r = self.send("PATCH", f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}",
                      json={"parentReference": {"id": dest["id"]}, "@microsoft.graph.conflictBehavior": "rename"})
        return r.ok

    def delete(self, item_id):
        if DRY_RUN:
            return True
        r = self.send("DELETE", f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}")
        return r.ok or r.status_code == 404

    def send_mail(self, to_addr, subject, html, attachments=()):
        """attachments: [(name, bytes, content type)]. Up to INLINE_MAX_BYTES together they go in one
           request; above that, the message is made as a draft, each file is added (big ones through
           Outlook's upload session) and then it's sent. Either way it's saved in Sent Items."""
        if DRY_RUN:
            print(f"   [dry run] would email: {subject[:70]} ({len(attachments)} file(s))")
            return True
        msg = {"subject": subject, "body": {"contentType": "HTML", "content": html},
               "toRecipients": [{"emailAddress": {"address": to_addr}}],
               "replyTo": [{"emailAddress": {"address": CLERK_EMAIL}}]}
        total = sum(len(d) for _, d, _ in attachments)
        if total <= INLINE_MAX_BYTES:
            if attachments:
                msg["attachments"] = [{"@odata.type": "#microsoft.graph.fileAttachment", "name": n, "contentType": c,
                                       "contentBytes": base64.b64encode(d).decode("ascii")} for n, d, c in attachments]
            r = self.send("POST", f"{GRAPH}/users/{SEND_FROM}/sendMail", json={"message": msg, "saveToSentItems": True})
            if r.status_code == 202:
                return True
            print(f"   ! send failed ({r.status_code})")
            return False
        r = self.send("POST", f"{GRAPH}/users/{SEND_FROM}/messages", json=msg)
        if not r.ok:
            print(f"   ! draft failed ({r.status_code})")
            return False
        mid = r.json()["id"]
        base = f"{GRAPH}/users/{SEND_FROM}/messages/{mid}"
        for n, d, c in attachments:
            if len(d) <= INLINE_MAX_BYTES:
                rr = self.send("POST", base + "/attachments", json={
                    "@odata.type": "#microsoft.graph.fileAttachment", "name": n, "contentType": c,
                    "contentBytes": base64.b64encode(d).decode("ascii")})
                ok = rr.ok
            else:
                rr = self.send("POST", base + "/attachments/createUploadSession",
                               json={"AttachmentItem": {"attachmentType": "file", "name": n, "size": len(d), "contentType": c}})
                ok = rr.ok
                if ok:
                    up, step = rr.json()["uploadUrl"], 3_000_000
                    for start in range(0, len(d), step):
                        part = d[start:start + step]
                        pr = requests.put(up, data=part, timeout=300, headers={
                            "Content-Type": "application/octet-stream", "Content-Length": str(len(part)),
                            "Content-Range": f"bytes {start}-{start + len(part) - 1}/{len(d)}"})
                        if not pr.ok:
                            ok = False
                            break
            if not ok:
                print(f"   ! attaching a file failed ({rr.status_code}); the draft is left in Drafts")
                return False
        r = self.send("POST", base + "/send")
        if r.status_code in (200, 202):
            return True
        print(f"   ! send failed ({r.status_code}); the draft is left in Drafts")
        return False

    def inbox_since(self, since_iso):
        """Messages in the Clerk's Inbox received at or after since_iso (UTC), oldest first, as plain text.
           Raises PermissionError when the app doesn't have Mail.Read yet."""
        sel = "id,subject,from,sender,receivedDateTime,internetMessageId,body,isDraft,internetMessageHeaders"
        url = (f"{GRAPH}/users/{SEND_FROM}/mailFolders/inbox/messages?$filter=receivedDateTime ge {since_iso}"
               f"&$orderby=receivedDateTime asc&$top=50&$select={sel}")
        out = []
        for _ in range(EMAIL_MAX_PAGES):
            r = requests.get(url, headers=dict(self.h, Prefer='outlook.body-content-type="text"'), timeout=120)
            if r.status_code in (401, 403):
                raise PermissionError(r.status_code)
            r.raise_for_status()
            j = r.json()
            out += j.get("value", [])
            url = j.get("@odata.nextLink")
            if not url:
                break
        return out

    def old_log_rows(self):
        """The Microsoft Form's response workbook in the Clerk's OneDrive, as a list of dicts."""
        from openpyxl import load_workbook
        r = self.get(f"{GRAPH}/users/{OLD_LOG_USER}/drive/root:/{path_url(OLD_LOG_PATH)}:/content")
        r.raise_for_status()
        wb = load_workbook(io.BytesIO(r.content), data_only=True)
        vals = list(wb[wb.sheetnames[0]].iter_rows(values_only=True))
        heads = [s(h) for h in vals[0]] if vals else []
        return [{h: v for h, v in zip(heads, row)} for row in vals[1:] if any(x not in (None, "") for x in row)]


# ── The log (Records Request Log.xlsx) ────────────────────────────────
class Register:
    """Rows as dicts, newest first. Reads the whole workbook once a run; writes single cells (so
       edits the Clerk makes in Excel to other cells are kept) and adds rows at the top."""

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
        ws.append([""] * len(COLUMNS))      # Excel tables need one row; it is ignored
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
        self.headers = self.ensure_columns(heads or list(COLUMNS))

    def ensure_columns(self, headers):
        for name in COLUMNS:
            if name in headers:
                continue
            if DRY_RUN:
                headers = headers + [name]
                continue
            r = self.g.send("POST", self.url + f"/workbook/tables/{TABLE}/columns/add", json={"index": None})
            if not r.ok:
                print(f" ! could not add column {name} ({r.status_code})")
                return headers
            idx = r.json().get("index", len(headers))
            if self.patch(f"{col_letter(idx)}1", [[name]]):
                headers = headers + [name]
        return headers

    def patch(self, address, values):
        if DRY_RUN:
            return True
        url = self.url + f"/workbook/worksheets/{urllib.parse.quote(SHEET)}/range(address='{address}')"
        r = self.g.send("PATCH", url, json={"values": values})
        if not r.ok:
            print(f"   ! write {address} failed ({r.status_code})")
        return r.ok

    def find(self, rid):
        return next((r for r in self.rows if s(r.get("request_id")) == rid), None)

    def add_row(self, values):
        row = [cell(values.get(h, "")) for h in self.headers]
        if DRY_RUN:
            print(f"   [dry run] would add log row {values.get('request_id')}")
        else:
            r = self.g.send("POST", self.url + f"/workbook/tables/{TABLE}/rows", json={"index": 0, "values": [row]})
            r.raise_for_status()
        self.rows.insert(0, dict(values))

    def sheet_row(self, rid):
        r = self.g.get(self.url + f"/workbook/tables/{TABLE}/columns/request_id")
        r.raise_for_status()
        for i, v in enumerate(r.json().get("values", [])):
            if v and s(v[0]) == rid:
                return i + 1
        return None

    def write(self, row, updates):
        row.update(updates)
        rid = s(row.get("request_id"))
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
                print(f"   ! column {col} missing")
                ok = False
                continue
            ok &= self.patch(f"{col_letter(self.headers.index(col))}{n}", [[cell(value)]])
        return ok


# ── Checking a request (the website form, or one the Clerk logs in the Hub) ──
def new_id(rows, on=None):
    on = on or today()
    used = {s(r.get("request_id")) for r in rows}
    head = "RR-" + on.strftime("%Y%m%d") + "-"
    free = [f"{n:02d}" for n in range(100) if head + f"{n:02d}" not in used]
    if not free:        # 100 requests in one day: three digits rather than none
        free = [f"{n:03d}" for n in range(100, 1000) if head + f"{n:03d}" not in used]
    return head + secrets.choice(free)


def pick(values, allowed):
    """Keep the choices that are on the list (case-insensitive), in the list's order."""
    vals = values if isinstance(values, list) else split_list(values)
    low = {s(v).lower() for v in vals}
    return [a for a in allowed if a.lower() in low]


def check_fields(f, paper=False):
    """Returns (cleaned answers, problems). paper=True: a request the Clerk typed in from the Hub,
       where the fee statement isn't asked (the requester didn't see the online form)."""
    problems = []
    if not isinstance(f, dict):
        return {}, ["no answers"]
    out = {}
    out["contact_name"] = clean(f.get("contact_name"), LIMITS["contact_name"])
    method = clean(f.get("contact_method"), 10).title()
    out["contact_method"] = method if method in CONTACT_METHODS else ("None" if not method else "")
    if not out["contact_method"]:
        problems.append("unknown contact method")
    out["email"] = clean(f.get("email"), LIMITS["email"])
    out["phone"] = clean(f.get("phone"), LIMITS["phone"])
    out["mailing_address"] = clean_block(f.get("mailing_address"), LIMITS["mailing_address"])
    if out["email"] and not EMAIL_RE.match(out["email"]):
        problems.append("email address doesn't look right")
    if out["contact_method"] == "Email" and not out["email"]:
        problems.append("contact by email, but no email address")
    if out["contact_method"] == "Phone" and not out["phone"]:
        problems.append("contact by phone, but no phone number")
    if out["contact_method"] == "Mail" and not out["mailing_address"]:
        problems.append("contact by mail, but no mailing address")
    types = pick(f.get("record_types"), RECORD_TYPES)
    other = clean(f.get("record_other"), LIMITS["record_other"])
    if "Other" in types and other:
        types = [t for t in types if t != "Other"] + [f"Other: {other}"]
    if not types:
        problems.append("no type of record chosen")
    out["record_types"] = "; ".join(types)
    out["not_date_specific"] = "Yes" if f.get("not_date_specific") in (True, "Yes", "yes", "on", "true") else ""
    ds, de = as_date(f.get("date_start")), as_date(f.get("date_end"))
    if not out["not_date_specific"]:
        if not ds or not de:
            problems.append("date range missing")
        elif de < ds:
            problems.append("date range ends before it starts")
    out["date_start"] = ds.isoformat() if ds else ""
    out["date_end"] = de.isoformat() if de else ""
    out["additional_info"] = clean_block(f.get("additional_info"), LIMITS["additional_info"])
    if out["not_date_specific"] and not out["additional_info"]:
        problems.append("not date-specific, but nothing in the additional info box")
    depts = pick(f.get("departments"), DEPARTMENTS)
    dother = clean(f.get("dept_other"), LIMITS["dept_other"])
    if "Other" in depts and dother:
        depts = [d for d in depts if d != "Other"] + [f"Other: {dother}"]
    if not depts and not paper:
        problems.append("no department chosen")
    out["departments"] = "; ".join(depts)
    deliv = pick(f.get("delivery"), FORM_DELIVERY)
    if not deliv:
        problems.append("no delivery choice")
    out["delivery"] = "; ".join(deliv)
    nb = as_date(f.get("needed_by"))
    out["needed_by"] = nb.isoformat() if nb else ""
    ack = f.get("fee_ack") in (True, "Yes", "yes", "Agree", "on", "true")
    if not ack and not paper:
        problems.append("fee statement not checked")
    out["fee_ack"] = "Yes" if ack else ("Paper form" if paper else "")
    return out, problems


def received_date(item):
    """The Chicago date SharePoint got the file (not a date the website sent)."""
    t = s(item.get("createdDateTime"))
    try:
        from zoneinfo import ZoneInfo
        d = datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo("UTC"))
        return d.astimezone(ZoneInfo("America/Chicago")).date()
    except Exception:
        return today()


# ── Emails ────────────────────────────────────────────────────────────
def wrap(headline, body_html, banner=""):
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#f5f5f5;font-family:Helvetica,Arial,sans-serif;">'
        '<div style="max-width:640px;margin:0 auto;background:#fff;">'
        + banner +
        '<div style="background:#193C3C;padding:18px 26px;">'
        '<div style="color:#A59664;font-size:11px;letter-spacing:1.4px;text-transform:uppercase;font-weight:700;">Town of Winchester, Wisconsin</div>'
        '<div style="color:#fff;font-size:16px;margin-top:2px;">Public Records Request</div></div>'
        f'<div style="padding:28px 26px;"><h1 style="margin:0 0 14px 0;color:#193C3C;font-size:22px;line-height:1.25;">{escape(headline)}</h1>'
        f'<div style="color:#222;font-size:15px;line-height:1.55;">{body_html}</div></div>'
        '<div style="background:#F5F2EC;padding:16px 26px;color:#6b5f3e;font-size:11px;line-height:1.55;text-align:center;">'
        f'Town of Winchester &middot; {escape(TOWN_ADDR)}<br>{escape(CLERK_PHONE)} &middot; '
        f'<a href="mailto:{CLERK_EMAIL}" style="color:#00505A;">{CLERK_EMAIL}</a></div>'
        '</div></body></html>')


def test_banner(real_to):
    who = escape(real_to) if real_to else "the requester"
    return ('<div style="background:#FFF4CC;border:2px solid #B08A00;margin:0;padding:12px 26px;color:#5a4500;font-size:14px;line-height:1.45;">'
            f'<strong>Test mode:</strong> this email would have gone to {who}. It came to you instead. '
            'Turn test mode off in the Clerk Hub (Records) when you&#8217;re ready.</div>')


def button(href, label, bg="#00505A", fg="#ffffff"):
    return (f'<a href="{escape(href)}" style="display:inline-block;margin:6px 10px 6px 0;background:{bg};color:{fg};'
            f'border:2px solid #193C3C;text-decoration:none;padding:12px 22px;border-radius:8px;font-weight:600;">{escape(label)}</a>')


# Luke's own Outlook signature, line for line (read from his sent mail, Dec 27 2026), in
# Electrolize with teal links. His Outlook copy links the address to erin@; this links luke@.
SIGNATURE_HTML = (
    '<div style="font-family:Electrolize,Aptos,Calibri,Helvetica,sans-serif;font-size:12pt;color:#000;line-height:1.35;">'
    '<b>Luke Huybrecht</b><br><b>Town Clerk</b><br>Town of Winchester<br>Vilas County, WI<br>(715) 686-2123<br>'
    '<a href="mailto:luke@winchester.wi.gov" style="color:#00505A;text-decoration:none;">luke@winchester.wi.gov</a><br><br>'
    '<a href="https://bookings.cloud.microsoft/bookwithme/user/583b9dbb86a14579a5db10ea5ee8d463%40winchester.wi.gov?anonymous&amp;ismsaljsauthenabled" '
    'style="color:#00505A;"><b>Book an Appointment</b></a></div>')


def signature():
    return '<p style="margin-top:22px;margin-bottom:10px;">Sincerely,</p>' + SIGNATURE_HTML


def dear(row):
    return f"<p>Dear {escape(s(row.get('contact_name')) or 'Requestor')},</p>"


def summary_rows(row, clerk=False):
    pairs = [("Reference number", row.get("request_id")),
             ("Received", short_date(row.get("received")))]
    pairs.append(("Records requested", row.get("record_types")))
    if s(row.get("not_date_specific")) == "Yes":
        pairs.append(("Time period", "Not date-specific"))
    elif s(row.get("date_start")):
        a, b = short_date(row.get("date_start")), short_date(row.get("date_end"))
        pairs.append(("Time period", a if a == b else f"{a} to {b}"))
    if s(row.get("additional_info")):
        pairs.append(("Additional information", row.get("additional_info")))
    if clerk:
        pairs += [("Departments", row.get("departments")), ("Delivery", row.get("delivery")),
                  ("Needed by", short_date(row.get("needed_by"))), ("Source", row.get("source")),
                  ("Name", s(row.get("contact_name")) or "Not given"),
                  ("Contact", contact_line(row))]
    trs = "".join(
        f'<tr><td style="padding:6px 14px 6px 0;vertical-align:top;font-weight:600;color:#555;font-size:13px;white-space:nowrap;">{escape(k)}</td>'
        f'<td style="padding:6px 0;vertical-align:top;color:#222;font-size:14px;">{escape(s(v).lstrip(chr(39))).replace(chr(10), "<br>")}</td></tr>'
        for k, v in pairs if s(v))
    return f'<table style="border-collapse:collapse;margin:16px 0;width:100%;">{trs}</table>'


def contact_line(row):
    m = s(row.get("contact_method"))
    if m == "Email":
        return f"Email: {s(row.get('email'))}"
    if m == "Phone":
        return f"Phone: {s(row.get('phone'))}"
    if m == "Mail":
        return "Mail: " + s(row.get("mailing_address")).replace("\n", ", ")
    bits = [x for x in (s(row.get("email")), s(row.get("phone"))) if x]
    return ", ".join(bits) if bits else "None given"


def printed(row):
    d = s(row.get("delivery")).lower()
    return "printed copy" in d


def received_email(row):
    fee = ""
    if printed(row):
        fee = ("<p>Printed copies are $0.25 a page ($0.50 for color), plus postage if they&#8217;re mailed. "
               "We&#8217;ll let you know the amount before anything is charged. Electronic copies are free where practicable.</p>")
    body = (dear(row) +
            f"<p>Thank you for contacting the Town of Winchester. This confirms that we received your public records request on "
            f"{escape(long_date(row.get('received')))}. Requests are typically completed within 3 to 5 business days. "
            "We&#8217;ll email you when the records are ready, or sooner if we need more time or more information.</p>"
            + summary_rows(row) + fee +
            "<p>If you have a question about your request, reply to this email or call the Clerk&#8217;s office and provide your reference number.</p>"
            + signature())
    return f"Public records request received ({s(row.get('request_id'))})", wrap("Your records request has been received", body)


def delay_email(row):
    body = (dear(row) +
            f"<p>We&#8217;re writing with an update on your public records request received on {escape(long_date(row.get('received')))} "
            f"(reference number {escape(s(row.get('request_id')))}). It&#8217;s taking a little longer than usual to locate the requested documents. "
            f"We expect to have them to you by {escape(long_date(row.get('promised_by')))}.</p>"
            "<p>Thank you for your patience.</p>" + signature())
    return f"Update on your public records request ({s(row.get('request_id'))})", wrap("Your request is taking a little longer", body)


def rate_link(row, n):
    q = urllib.parse.urlencode({"id": s(row.get("request_id")), "c": s(row.get("rate_code")), "a": "rate", "r": str(n)})
    return f"{CHECK_PAGE}?{q}"


def rating_block(row):
    if not CODE_RE.match(s(row.get("rate_code"))):
        return ""
    links = " ".join(
        f'<a href="{escape(rate_link(row, n))}" style="display:inline-block;margin:4px 6px 4px 0;padding:8px 13px;border:2px solid #193C3C;'
        f'border-radius:8px;color:#193C3C;text-decoration:none;font-weight:600;">{n}</a>' for n in range(1, 6))
    return ('<p style="margin-top:20px;"><strong>How did we do?</strong> Choose 1 (not satisfied) to 5 (very satisfied). '
            'It&#8217;s optional and takes one click on the page that opens.</p>' + f"<p>{links}</p>")


def fee_line(row, how):
    amt = money(row.get("fee"))
    if not amt or amt == "$0.00":
        return ""
    when = {"Pickup": "when you pick them up", "Mailed": "within 30 days", "Emailed": "within 30 days"}.get(how, "")
    return (f"<p>The fee for these records is {escape(amt)}, under the Town&#8217;s fee schedule (Ordinance 2026-03). "
            f"Please pay it {when}, by cash or check payable to the Town of Winchester.</p>" if when else
            f"<p>The fee for these records is {escape(amt)}, under the Town&#8217;s fee schedule (Ordinance 2026-03).</p>")


def completed_email(row, how, message, names, part=None):
    rid = s(row.get("request_id"))
    note = f"<p>{escape(message).replace(chr(10), '<br>')}</p>" if message else ""
    if how == "Emailed":
        what = ("The requested records are attached to this email." if len(names) != 1 else
                "The requested record is attached to this email.")
        if part:
            what += f" Because of their size, they come in {part[1]} emails; this is part {part[0]} of {part[1]}."
        files = "".join(f"<li>{escape(n)}</li>" for n in names)
        body_files = f"<ul>{files}</ul>" if files else ""
    elif how == "Pickup":
        what = (f"The requested records are ready for pickup at Town Hall, {escape(TOWN_ADDR)}. "
                "Please bring this email or your reference number when you come.")
        body_files = ""
    else:   # Mailed
        what = "The requested records have been mailed to the address you gave."
        body_files = ""
    body = (dear(row) +
            f"<p>Your public records request received on {escape(long_date(row.get('received')))} (reference number {escape(rid)}) has been filled. {what}</p>"
            + body_files + note + fee_line(row, how) +
            "<p>Please contact me if you have any questions.</p>" + signature()
            + (rating_block(row) if not part or part[0] == part[1] else ""))
    subj = f"Public records request filled ({rid})" + (f", part {part[0]} of {part[1]}" if part else "")
    return subj, wrap("Your request has been filled", body)


def denied_email(row, partial, basis, message, names):
    rid = s(row.get("request_id"))
    how = "in part" if partial else "in whole"
    files = ""
    if partial and names:
        files = ("<p>The records that can be released are attached:</p><ul>" + "".join(f"<li>{escape(n)}</li>" for n in names) + "</ul>")
    note = f"<p>{escape(message).replace(chr(10), '<br>')}</p>" if message else ""
    body = (dear(row) +
            f"<p>Your public records request submitted on {escape(long_date(row.get('received')))} (reference number {escape(rid)}) has been reviewed. "
            f"The Town of Winchester must deny this request {how} on the following basis:</p>"
            f"<p style=\"padding:12px 14px;background:#F5F2EC;border:1px solid #DDD4C2;border-radius:8px;\">{escape(basis).replace(chr(10), '<br>')}</p>"
            + files + note +
            "<p>If you disagree with this determination, Wisconsin law provides the following options:</p>"
            "<ol><li>You may bring a court action for mandamus to compel release of the records (Wis. Stat. &sect; 19.37(1)(a)).</li>"
            "<li>You may submit a written request to the Vilas County District Attorney or the Wisconsin Attorney General asking them "
            "to bring a mandamus action on your behalf (Wis. Stat. &sect; 19.37(1)(b)). Wisconsin Attorney General: doj.wi.gov</li></ol>"
            + signature())
    return f"Public records request, notice of denial ({rid})", wrap("Notice of denial" + (" in part" if partial else ""), body)


def check_email(row, cal):
    rid = s(row.get("request_id"))
    code = s(row.get("check_code"))
    promise = cal.day_n(row.get("received"), STANDARD_DAYS)
    yes = f"{CHECK_PAGE}?" + urllib.parse.urlencode({"id": rid, "c": code, "a": "yes", "d": promise.isoformat()})
    no = f"{CHECK_PAGE}?" + urllib.parse.urlencode({"id": rid, "c": code, "a": "no"})
    typical = cal.day_n(row.get("received"), TYPICAL_DAYS)
    who = s(row.get("contact_name")) or "Requestor (no name given)"
    tell = ("Yes emails them that it&#8217;s taking a little longer than usual, with a date." if s(row.get("email"))
            else "They gave no email address, so Yes only records it: let them know yourself (" + escape(contact_line(row)) + ").")
    body = (f"<p>Today is business day {CHECK_DAY} for the records request from <strong>{escape(who)}</strong>. "
            f"The typical 3 to 5 business days run through {escape(long_date(typical))}.</p>"
            + summary_rows(row, clerk=True) +
            f"<p><strong>Do you need more time?</strong> {tell} No changes nothing. Each button opens a page with one confirm button, "
            "so nothing happens until you press it there. On Yes, that page lets you change the date.</p>"
            f"<p>{button(yes, 'Yes, I need more time', '#7F7245')}{button(no, 'No', '#ffffff', '#193C3C')}</p>"
            f"<p style=\"color:#555;font-size:13px;\">The same buttons are on this request in the Clerk Hub (Records). "
            f"If it isn&#8217;t completed, you&#8217;ll get one more email after business day {STANDARD_DAYS} ({escape(short_date(promise))}).</p>")
    return f"Records request {rid} from {who}: need more time?", wrap("Do you need more time?", body)


def send_to_requester(g, row, subject, html, settings, attachments=()):
    """Sends to the requester's email, or to the Clerk while test mode is on. Returns how it went:
       'sent', 'test' (went to the Clerk), 'no email' or 'failed'."""
    to = s(row.get("email"))
    if not EMAIL_RE.match(to):
        return "no email"
    if settings.get("test_mode", True):
        html = html.replace('<div style="max-width:640px;margin:0 auto;background:#fff;">',
                            '<div style="max-width:640px;margin:0 auto;background:#fff;">' + test_banner(to), 1)
        return "test" if g.send_mail(TEST_TO, "[Test] " + subject, html, attachments) else "failed"
    return "sent" if g.send_mail(to, subject, html, attachments) else "failed"


def sent_word(how, stamp):
    return {"sent": stamp, "test": f"Test {stamp} (to the Clerk)"}.get(how, "")


# ── 1. Hub notes ──────────────────────────────────────────────────────
def file_note(g, item, note, result):
    out = dict(note) if isinstance(note, dict) else {}
    out.update({"result": result, "processed": now_stamp()})
    g.upload([NOTES, NOTES_DONE, item["name"]], json.dumps(out, indent=1).encode(), "application/json")
    g.delete(item["id"])


def process_notes(g, reg, cal, settings, alerts, results):
    items = g.children(NOTES)
    notes = []
    for it in items:
        m = NOTE_RE.match(it.get("name", "")) if "file" in it else None
        if m:
            notes.append((int(m.group(3)), m.group(1), m.group(2), it))
    parts = {it["name"]: it for it in g.children(UPLOADS) if "file" in it and PART_RE.match(it.get("name", ""))}
    for _, prefix, rid, it in sorted(notes, key=lambda x: x[0]):
        try:
            note = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            note = None
        if not isinstance(note, dict):
            result = "refused: the note couldn't be read"
        elif s(note.get("request_id")) != rid:
            result = "refused: the request number doesn't match the file name"
        else:
            kind = s(note.get("kind"))
            try:
                if prefix == "choice":
                    result = apply_choice(g, reg, cal, settings, alerts, rid, note, from_page=True)
                elif kind == "log":
                    result = apply_log(g, reg, cal, settings, alerts, rid, note, parts)
                elif kind == "choice":
                    result = apply_choice(g, reg, cal, settings, alerts, rid, note, from_page=False)
                elif kind == "complete":
                    result = apply_complete(g, reg, settings, alerts, rid, note, parts)
                elif kind == "deny":
                    result = apply_deny(g, reg, settings, alerts, rid, note, parts)
                elif kind == "withdraw":
                    result = apply_withdraw(reg, rid, note)
                elif kind == "note":
                    result = apply_text_note(reg, rid, note)
                elif kind == "confirm":
                    result = apply_confirm(reg, rid, note)
                elif kind == "not_request":
                    result = apply_not_request(reg, rid, note)
                else:
                    result = "refused: unknown kind of note"
            except Retry as e:
                print(f" - {rid}: {e}; trying again next run")
                continue
        print(f" - {rid}: hub note: {result.split(':')[0]}")
        results.append({"request_id": rid, "kind": s((note or {}).get("kind")) or prefix, "result": result,
                        "at": now_stamp(), "note": it["name"]})
        file_note(g, it, note, result)


class Retry(Exception):
    pass


def apply_log(g, reg, cal, settings, alerts, rid, note, parts=None):
    if not ID_RE.match(rid):
        return "refused: request numbers from the Hub look like RR-20261224-AB12"
    if reg.find(rid):
        return "not changed: that request number is already in the log"
    source = s(note.get("source"))
    if source not in SOURCES or source == "Online":
        return "refused: choose how the request came in (paper, email, phone, in person or mail)"
    rec = as_date(note.get("received"))
    if not rec or rec > today() or (today() - rec).days > RECEIVED_MAX_AGE_DAYS:
        return "refused: the received date is missing or out of range"
    vals, problems = check_fields(note.get("fields"), paper=True)
    if problems:
        return "refused: " + "; ".join(problems)
    vals.update({"request_id": rid, "received": rec.isoformat(), "source": source, "status": "Received",
                 "check_day": cal.day_n(rec, CHECK_DAY).isoformat(), "notes": clean_block(note.get("clerk_notes"), 1000)})
    if not note.get("send_confirmation"):
        vals["confirmation_sent"] = "Not sent (logged in the Hub)"
    if cal.count(rec, today()) >= CHECK_DAY and not note.get("ask_day3"):
        vals["check_sent"] = "Not asked (logged after day 3)"
    # The scan of a paper or mailed request (Luke, Jan 2, 2027: a spot for the scan wherever paper is an option),
    # uploaded in Uploads pieces like Complete's files, kept in Request files/<year>/<number>/.
    scan_words, used = "", []
    if note.get("scan_files"):
        try:
            files, used = gather_files(g, rid, {"files": note.get("scan_files")}, parts or {})
        except ValueError as e:
            files, scan_words = [], f"; the scan wasn't saved: {e}"
        if files:
            save_copies(g, {"request_id": rid, "received": rec.isoformat()},
                        [("Paper request - " + n, d, c) for n, d, c in files], "scan")
            vals["notes"] = (vals["notes"] + "\n" if vals["notes"] else "") + \
                f"{now_stamp()}: Scan of the {source.lower()} request saved in Request files"
            scan_words = f"; scan saved in Request files"
    reg.add_row(vals)
    for pid in used:
        g.delete(pid)
    alerts.append(("Logged", rid, f"{source} request added to the log"))
    return f"done: added to the log ({source}){scan_words}"


def apply_choice(g, reg, cal, settings, alerts, rid, note, from_page):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    choice = s(note.get("choice"))
    if choice == "rate":
        if from_page and (not CODE_RE.match(s(note.get("code"))) or s(note.get("code")) != s(row.get("rate_code"))):
            return "refused: the code doesn't match"
        try:
            n = int(s(note.get("rating")))
        except ValueError:
            n = 0
        if not 1 <= n <= 5:
            return "refused: the rating must be 1 to 5"
        if not reg.write(row, {"satisfaction": str(n)}):
            raise Retry("rating could not be written")
        return f"done: rating {n} saved"
    if choice not in ("more_time", "no_more_time"):
        return "refused: unknown choice"
    if from_page and (not CODE_RE.match(s(note.get("code"))) or s(note.get("code")) != s(row.get("check_code"))):
        return "refused: the code doesn't match"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    answered = s(row.get("more_time"))
    # the emailed buttons answer once; in the Hub you can still say Yes later, or give a later date again
    if answered and (from_page or choice == "no_more_time"):
        return "not changed: already answered (" + answered + ")"
    stamp = now_stamp()
    if choice == "no_more_time":
        if not reg.write(row, {"more_time": f"No ({stamp})"}):
            raise Retry("answer could not be written")
        return "done: no more time needed; nothing sent"
    promise = as_date(note.get("new_date")) or cal.day_n(row.get("received"), STANDARD_DAYS)
    if promise <= today() or (promise - today()).days > MAX_PROMISE_DAYS:
        promise = cal.day_n(today(), 5) if promise <= today() else promise
        if (promise - today()).days > MAX_PROMISE_DAYS:
            return f"refused: the new date must be within {MAX_PROMISE_DAYS} days"
    before = as_date(row.get("promised_by"))
    if answered.startswith("Yes") and before and promise <= before:
        return f"refused: pick a date after the one already given ({short_date(before)})"
    upd = {"more_time": (answered + "; " if answered.startswith("Yes") else "") + f"Yes ({stamp})",
           "promised_by": promise.isoformat(), "status": "More time", "overdue_sent": ""}
    row_after = dict(row, **upd)
    subj, html = delay_email(row_after)
    how = send_to_requester(g, row_after, subj, html, settings)
    if how == "failed":
        raise Retry("the delay email didn't send")
    upd["delay_sent"] = sent_word(how, stamp) or "No email address: tell them yourself"
    if not reg.write(row, upd):
        raise Retry("answer could not be written")
    if how == "no email":
        alerts.append(("Tell the requester", rid, f"More time recorded, new date {short_date(promise)}. They gave no email address: "
                       f"let them know yourself ({contact_line(row)})."))
        return f"done: more time recorded to {promise.isoformat()}; no email address, so nothing was sent"
    return f"done: more time to {promise.isoformat()}; delay email " + ("sent to you (test mode)" if how == "test" else "sent")


def gather_files(g, rid, note, parts):
    """The files a complete or deny note lists, as [(name, bytes, content type)] plus the upload
       pieces to delete afterwards. Raises ValueError with what's wrong."""
    out, used = [], []
    files = note.get("files") or []
    if not isinstance(files, list) or len(files) > 40:
        raise ValueError("the file list can't be read (40 files at most)")
    for f in files:
        if not isinstance(f, dict):
            raise ValueError("the file list can't be read")
        name = safe_filename(f.get("name"))
        if f.get("drive") and f.get("item"):
            drive, item = s(f.get("drive")), s(f.get("item"))
            if not re.fullmatch(r"b![A-Za-z0-9_-]{20,80}", drive) or not re.fullmatch(r"[A-Z0-9]{20,40}", item):
                raise ValueError(f"{name}: the SharePoint file reference can't be read")
            info = g.item_info(drive, item)
            if not info or "file" not in info:
                raise ValueError(f"{name}: that SharePoint file can't be found")
            if int(info.get("size") or 0) > FILE_MAX_BYTES:
                raise ValueError(f"{name} is over {FILE_MAX_BYTES // 1_000_000} MB, too large to email")
            data = g.download(item, drive)
            name = safe_filename(info.get("name") or name)
        else:
            names = f.get("parts") or []
            if not isinstance(names, list) or not names:
                raise ValueError(f"{name}: no file pieces listed")
            chunks = []
            for pn in names:
                pn = s(pn)
                if not PART_RE.match(pn) or not pn.startswith(f"upload-{rid}-") or pn not in parts:
                    raise Retry(f"{name}: a file piece hasn't arrived yet")
                chunks.append(g.download(parts[pn]["id"]))
                used.append(parts[pn]["id"])
            data = b"".join(chunks)
            if f.get("size") is not None and int(f.get("size")) != len(data):
                raise ValueError(f"{name}: the pieces don't add up to the file (try again)")
            if f.get("sha256") and hashlib.sha256(data).hexdigest() != s(f.get("sha256")).lower():
                raise ValueError(f"{name}: the file changed on the way (try again)")
            if len(data) > FILE_MAX_BYTES:
                raise ValueError(f"{name} is over {FILE_MAX_BYTES // 1_000_000} MB, too large to email")
        out.append((name, data, content_type(name)))
    return out, used


def content_type(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
            "doc": "application/msword", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "xls": "application/vnd.ms-excel", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "csv": "text/csv", "txt": "text/plain", "tif": "image/tiff", "tiff": "image/tiff",
            "zip": "application/zip"}.get(ext, "application/octet-stream")


def batches(files):
    """Files grouped into emails of at most EMAIL_MAX_BYTES each, in the order given."""
    out, cur, size = [], [], 0
    for f in files:
        if cur and size + len(f[1]) > EMAIL_MAX_BYTES:
            out.append(cur); cur, size = [], 0
        cur.append(f); size += len(f[1])
    if cur:
        out.append(cur)
    return out or [[]]


def save_copies(g, row, files, label):
    """A copy of what was sent, in Request files/<year>/<number>/. Returns the folder's link."""
    rid = s(row.get("request_id"))
    year = (s(row.get("received"))[:4] or str(today().year))
    link = ""
    for name, data, ctype in files:
        it = g.upload([FILES, year, rid, name], data, ctype, rename=True)
        link = link or s(it.get("webUrl")).rsplit("/", 1)[0]
    return link


def apply_complete(g, reg, settings, alerts, rid, note, parts):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    how = s(note.get("delivery"))
    if how not in DELIVERIES:
        return "refused: choose how the records were delivered"
    fee = s(note.get("fee")).replace("$", "").replace(",", "")
    if fee and not re.fullmatch(r"\d{1,5}(\.\d{1,2})?", fee):
        return "refused: the fee must be an amount like 2.50"
    message = clean_block(note.get("message"), 2000)
    if how == "Emailed" and not EMAIL_RE.match(s(row.get("email"))):
        return "refused: there's no email address on this request; choose Pickup, Mailed, In person or Phone"
    if how == "Emailed" and not note.get("files"):
        return "refused: add the files to send, or choose another way it was delivered"
    try:
        files, used = gather_files(g, rid, note, parts)
    except ValueError as e:
        return f"refused: {e}"
    stamp = now_stamp()
    row_after = dict(row, fee=fee, rate_code=s(row.get("rate_code")) or new_code())
    link = save_copies(g, row_after, files, "sent") if files else ""
    sent = []
    if how in ("Emailed", "Pickup", "Mailed") and EMAIL_RE.match(s(row.get("email"))):
        groups = batches(files) if how == "Emailed" else [[]]
        for i, grp in enumerate(groups, 1):
            part = (i, len(groups)) if len(groups) > 1 else None
            subj, html = completed_email(row_after, how, message if i == 1 else "", [n for n, _, _ in grp], part)
            res = send_to_requester(g, row_after, subj, html, settings, grp)
            if res == "failed":
                if i == 1:
                    raise Retry("the email with the records didn't send")
                alerts.append(("Email part failed", rid, f"Part {i} of {len(groups)} didn't send. Send the rest yourself; "
                               "copies are in Request files."))
                break
            sent.append(res)
    names = "; ".join(n for n, _, _ in files)
    how_text = how + (" (test mode: emailed to you)" if "test" in sent else "")
    upd = {"status": "Completed", "completed": stamp, "how_completed": how_text,
           "files_sent": (names + (f" | {link}" if link else ""))[:2000], "fee": fee,
           "rate_code": row_after["rate_code"]}
    if message:
        upd["notes"] = (s(row.get("notes")) + f"\n{stamp[:10]} message: {message}").strip()[:2000]
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    for pid in used:
        g.delete(pid)
    if how in ("Pickup", "Mailed") and not sent:
        alerts.append(("Let them know", rid, f"Marked {how.lower()}, but there's no email address: contact them yourself ({contact_line(row)})."))
    words = {"Emailed": "emailed", "Pickup": "ready for pickup", "Mailed": "mailed", "In person": "shown in person",
             "Phone": "given by phone"}[how]
    extra = f" in {len(sent)} emails" if len(sent) > 1 else ""
    if "test" in sent:
        extra += " (test mode: the email went to you)"
    return f"done: completed, {words}{extra}" + (f", {len(files)} file(s) saved in Request files" if files else "")


def apply_deny(g, reg, settings, alerts, rid, note, parts):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    basis = clean_block(note.get("basis"), 2000)
    if len(basis) < 10:
        return "refused: give the legal basis for the denial (Wis. Stat. 19.35(4)(b) requires the reasons in writing)"
    partial = bool(note.get("partial"))
    message = clean_block(note.get("message"), 2000)
    try:
        files, used = gather_files(g, rid, note, parts) if partial else ([], [])
    except ValueError as e:
        return f"refused: {e}"
    stamp = now_stamp()
    link = save_copies(g, row, files, "sent") if files else ""
    subj, html = denied_email(row, partial, basis, message, [n for n, _, _ in files])
    res = send_to_requester(g, row, subj, html, settings, files)
    if res == "failed":
        raise Retry("the denial email didn't send")
    status = "Partly denied" if partial else "Denied"
    upd = {"status": status, "completed": stamp, "denial_basis": basis,
           "how_completed": {"sent": "Written denial emailed", "test": "Written denial (test mode: emailed to you)",
                             "no email": "No email address: written denial not sent"}[res],
           "files_sent": ("; ".join(n for n, _, _ in files) + (f" | {link}" if link else ""))[:2000]}
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    for pid in used:
        g.delete(pid)
    if res == "no email":
        alerts.append(("Send the denial", rid, f"Recorded as {status.lower()}. There's no email address, so mail or hand them "
                       f"the written denial yourself ({contact_line(row)})."))
    return f"done: {status.lower()}" + {"sent": ", denial emailed", "test": ", denial emailed to you (test mode)",
                                        "no email": ", no email address so nothing was sent"}[res]


def apply_withdraw(reg, rid, note):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    reason = clean(note.get("reason"), 300) or "No longer needed"
    stamp = now_stamp()
    upd = {"status": "Withdrawn", "completed": stamp, "how_completed": "Withdrawn: " + reason}
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    return "done: marked withdrawn; nothing sent"


def apply_text_note(reg, rid, note):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    text = clean_block(note.get("text"), 1000)
    if not text:
        return "refused: the note is empty"
    upd = {"notes": (s(row.get("notes")) + f"\n{now_stamp()[:10]}: {text}").strip()[:2000]}
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    return "done: note added"


# ── 2. Intake ─────────────────────────────────────────────────────────
def intake(g, reg, cal, alerts):
    files = [f for f in g.children(INCOMING) if "file" in f and f["name"].endswith(".json")]
    for f in sorted(files, key=lambda x: x.get("createdDateTime", "")):
        try:
            p = json.loads(g.download(f["id"]).decode("utf-8"))
        except Exception:
            p = None
        p = p if isinstance(p, dict) else {}
        rid = s(p.get("request_id"))
        problems = []
        if not ID_RE.match(rid):
            problems.append("no request number")
        vals, more = check_fields(p.get("fields"))
        problems += more
        if p.get("fields", {}).get("website"):
            problems.append("the hidden spam box was filled in")
        same = reg.find(rid) if not problems else None
        if same is not None:
            # The same request sent twice is dropped. With two-digit numbers, a different request
            # from the same person on the same day can draw the same number, so it gets a new one.
            twice = s(same.get("email")).lower() == vals.get("email", "").lower() and all(
                s(same.get(k)) == s(vals.get(k)) for k in ("record_types", "date_start", "date_end", "additional_info"))
            if s(same.get("intake_file")) == f["name"] or twice:
                problems = ["already in the log"]
            else:
                old = rid
                rid = new_id(reg.rows)
                alerts.append(("Renumbered", rid, f"The website gave it {old}, which another request already has."))
        if problems:
            print(f" - {rid or '(no number)'}: rejected ({'; '.join(problems)[:200]})")
            g.move(f["id"], INCOMING, REJECTED)
            alerts.append(("Request not added", rid or f["name"], "Problems: " + "; ".join(problems)
                           + ". The file is in Records Requests > Incoming > Rejected."))
            continue
        rec = received_date(f)
        vals.update({"request_id": rid, "received": rec.isoformat(), "source": "Online", "status": "Received",
                     "check_day": cal.day_n(rec, CHECK_DAY).isoformat(), "intake_file": f["name"]})
        reg.add_row(vals)
        g.move(f["id"], INCOMING, PROCESSED)
        alerts.append(("New request", rid, ""))
        print(f" + {rid}: added")


# ── 2b. Requests that come by email (Luke, Dec 29, 2026: "Log it, I OK the email") ──
# Each run reads the Clerk's Inbox (luke@; clerk@ forwards to it) for mail received since the last
# check. A message that reads like a public records request is added to the log as an Email request,
# and its received email WAITS for the Clerk: in the Hub he presses "Send received email" (and can fix
# the type of records first) or "Not a request". Replies, forwards, the Town's own mail, mailing lists
# and automatic messages are skipped. Rules only, no AI. Needs the Mail.Read permission for the Town's
# Microsoft app (EMAIL-INTAKE-SETUP.md). Off until settings.json has "email_intake": true.
MAIL_STATE      = "email-state.json"       # {"since": ..., "seen": [...], "perm_alert": ...}
EMAIL_WAITING   = "Waiting for you (came by email)"
EMAIL_FIRST_LOOK_DAYS = 7                  # the first run looks back this far
EMAIL_OVERLAP_MIN = 30                     # each run looks a little further back than the last one
EMAIL_SAME_PERSON_DAYS = 7                 # same address already logged this close: ask, don't log again
EMAIL_MAX_PAGES = 10
OWN_DOMAINS     = ("winchester.wi.gov",)
SUBJECT_RE  = re.compile(r"\b(?:public|open)[\s-]+records?\b|\brecords?[\s-]+request|\bfoia\b|freedom\s+of\s+information", re.I)
BODY_LAW_RE = re.compile(r"\b(?:public|open)[\s-]+records?\s+(?:law|request|act)\b|\brecords?[\s-]+request\b|\bfoia\b|"
                         r"freedom\s+of\s+information|\b19\.3[1-9]\b", re.I)
BODY_ASK_RE = re.compile(r"\brequest(?:ing|ed)?\b|\bplease\s+(?:send|e-?mail|provide|forward|share|mail)\b|\bcop(?:y|ies)\s+of\b|"
                         r"\bwould\s+like\s+(?:a\s+copy|copies|to\s+(?:obtain|receive|get|see))\b|\bi\s+am\s+(?:asking|seeking)\b", re.I)
LIST_SUBJECT_RE = re.compile(r"\brecords?[\s-]+request|\b(?:foia|freedom\s+of\s+information(?:\s+act)?|open\s+records|public\s+records)"
                             r"\b.{0,40}\brequest|\brequest\b.{0,40}\b(?:public|open)\s+records?\b", re.I)
LIST_ASK_RE = re.compile(r"\brequesting\b|\bi\s+(?:would\s+like\s+to\s+)?request\b|\bplease\s+(?:send|e-?mail|provide|forward|share|mail)\b|"
                         r"\bwould\s+like\s+(?:a\s+copy|copies|to\s+(?:obtain|receive|get|see))\b|\bi\s+am\s+(?:asking|seeking)\b", re.I)
REPLY_RE    = re.compile(r"^\s*(?:re|fw|fwd|aw|sv|wg|tr)\s*(?:\[\d+\])?\s*:|^\s*(?:automatic\s+reply|auto(?:matic)?[\s-]*reply|"
                         r"out\s+of\s+(?:the\s+)?office|undeliverable|delivery\s+(?:status|failure|has\s+failed)|returned\s+mail|"
                         r"read\s*:|accepted\s*:|declined\s*:|tentative\s*:)", re.I)
NOREPLY_RE  = re.compile(r"^(?:no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|bounce[s]?|notifications?|alerts?)"
                         r"(?:[+.\-_].*)?@", re.I)
QUOTE_RE    = re.compile(r"^\s*(?:On\s.{4,200}\swrote:\s*$|-{2,}\s*Original Message\s*-{2,}|_{8,}\s*$|"
                         r"From:\s.+\n\s*(?:Sent|Date):|Sent from my\s.+$)", re.I | re.M)
TYPE_WORDS  = (("Meeting minutes", r"\bminutes\b|\bagendas?\b|\bmeeting\s+(?:recordings?|packets?)\b"),
               ("Financial reports", r"\binvoices?\b|\bbudgets?\b|\bfinancial\b|\bp\s?&\s?l\b|profit\s+and\s+loss|\bledgers?\b|"
                                     r"\bpayroll\b|\bcheck\s+register\b|\bbank\s+statements?\b|\bexpenditures?\b|\baudits?\b|"
                                     r"\bvouchers?\b|\bcontracts?\b|\bbills?\b"),
               ("Permits and licenses", r"\bpermits?\b|\blicen[cs]es?\b"),
               ("Tax roll and assessments", r"\btax\s+roll\b|\bassessments?\b|\bassessor\b|\bproperty\s+records?\b|\bparcels?\b|"
                                            r"\bboard\s+of\s+review\b"),
               ("Election records", r"\belections?\b|\bballots?\b|\bvoters?\b|\btabulators?\b|\bpoll\s+books?\b"))


def mail_hash(internet_id):
    """What the log keeps of a message (intake_file "email <hash>"): never the message id itself."""
    return hashlib.sha256(s(internet_id).encode("utf-8")).hexdigest()[:24]


def mail_text(msg):
    """The message's own words: plain text, quoted replies and long signatures cut off."""
    t = s((msg.get("body") or {}).get("content"))
    if s((msg.get("body") or {}).get("contentType")).lower() == "html":
        t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", t)
        t = re.sub(r"<[^>]+>", " ", t)
        import html as _h
        t = _h.unescape(t)
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    m = QUOTE_RE.search(t)
    if m and m.start() > 0:
        t = t[:m.start()]
    t = "\n".join(ln for ln in t.split("\n") if not ln.lstrip().startswith(">"))
    return clean_block(t, 6000)


def header(msg, name):
    for h in msg.get("internetMessageHeaders") or []:
        if s(h.get("name")).lower() == name.lower():
            return s(h.get("value"))
    return ""


def looks_like_request(msg):
    """(True, "") for a message that reads like a new public records request; (False, why) otherwise."""
    frm = ((msg.get("from") or msg.get("sender") or {}).get("emailAddress") or {})
    addr = s(frm.get("address")).lower()
    subject = s(msg.get("subject"))
    if msg.get("isDraft"):
        return False, "draft"
    if not EMAIL_RE.match(addr):
        return False, "no sender address"
    if addr.rsplit("@", 1)[-1] in OWN_DOMAINS or any(addr.endswith("." + d) for d in OWN_DOMAINS):
        return False, "from the Town"
    if NOREPLY_RE.match(addr):
        return False, "automatic sender"
    if REPLY_RE.match(subject):
        return False, "reply or forward"
    if header(msg, "Auto-Submitted").lower() not in ("", "no"):
        return False, "automatic message"
    # Some people send requests through services that add mailing-list headers (Millie Vance's Dec 29
    # request came that way and was skipped). Mail with those headers is kept only when its subject
    # names a request and its body asks for records in so many words; a newsletter or webinar about the law is still skipped.
    listy = bool(header(msg, "List-Unsubscribe") or header(msg, "List-Id") or
                 header(msg, "Precedence").lower() in ("bulk", "list", "junk"))
    body = mail_text(msg)
    if re.search(r"\bRR-\d{8}-", subject + " " + body):
        return False, "about a request already logged"
    head = body[:2500]
    if listy:
        if LIST_SUBJECT_RE.search(subject) and LIST_ASK_RE.search(head):
            return True, ""
        return False, "mailing list"
    if SUBJECT_RE.search(subject):
        return True, ""
    if BODY_LAW_RE.search(head) and BODY_ASK_RE.search(head):
        return True, ""
    return False, "doesn't read like a records request"


def guess_types(subject, body):
    hay = subject + "\n" + body[:3000]
    out = [t for t, rx in TYPE_WORDS if re.search(rx, hay, re.I)]
    return out


def email_fields(msg):
    frm = ((msg.get("from") or msg.get("sender") or {}).get("emailAddress") or {})
    addr = s(frm.get("address"))
    name = clean(frm.get("name"), LIMITS["contact_name"])
    if name.lower() == addr.lower() or "@" in name:
        name = ""
    subject = clean(msg.get("subject"), 200)
    body = mail_text(msg)
    types = guess_types(subject, body)
    other = ""
    if not types:
        other = re.sub(r"^(?:(?:wisconsin\s+)?(?:public|open)\s+records?\s+(?:law\s+)?request|records?\s+request|foia(?:\s+request)?)"
                       r"\s*(?:\([^)]{0,80}\))?\s*[:\-–]?\s*", "", subject, flags=re.I).strip() or "See the email"
        types = ["Other"]
    info = (f"Subject: {subject}\n\n{body}" if subject else body)
    if len(info) > LIMITS["additional_info"]:
        info = info[:LIMITS["additional_info"] - 40].rstrip() + "\n[The rest is in the email.]"
    return {"contact_name": name, "contact_method": "Email", "email": addr, "record_types": types,
            "record_other": other[:LIMITS["record_other"]], "not_date_specific": True, "additional_info": info,
            "delivery": ["Digital (PDF), emailed"]}


def load_mail_state(g):
    it = g.item(MAIL_STATE)
    if it and it.get("id"):
        try:
            j = json.loads(g.download(it["id"]).decode("utf-8-sig"))
            if isinstance(j, dict):
                return it, j
        except Exception:
            pass
    return it, {}


def utc_iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now():
    from zoneinfo import ZoneInfo
    return chicago_now().replace(tzinfo=ZoneInfo("America/Chicago")).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def mail_received_date(msg):
    return received_date({"createdDateTime": s(msg.get("receivedDateTime"))})


def email_intake(g, reg, cal, settings, alerts):
    if not settings.get("email_intake"):
        print("Email intake is off")
        return
    _, state = load_mail_state(g)
    started = utc_now()
    since = s(state.get("since")) or utc_iso(started - timedelta(days=EMAIL_FIRST_LOOK_DAYS))
    try:
        msgs = g.inbox_since(since)
    except PermissionError:
        print(" ! email: reading the Inbox isn't allowed yet (Mail.Read)")
        if s(state.get("perm_alert")) != today().isoformat():
            alerts.append(("Email check", "Inbox", "I couldn't read your Inbox, so emailed requests weren't logged. "
                           "The Town's Microsoft app needs the Mail.Read permission (EMAIL-INTAKE-SETUP.md in the "
                           "GitHub repository). Until then, log emailed requests with Log a request."))
            state["perm_alert"] = today().isoformat()
            save_mail_state(g, state)
        return
    seen = list(state.get("seen") or [])
    logged_hashes = {s(r.get("intake_file"))[6:] for r in reg.rows if s(r.get("intake_file")).startswith("email ")}
    counts = {"looked": len(msgs), "logged": 0}
    skipped = {}
    for msg in msgs:
        h = mail_hash(msg.get("internetMessageId") or msg.get("id"))
        if h in seen or h in logged_hashes:
            continue
        ok, why = looks_like_request(msg)
        if not ok:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        seen.append(h)
        fields = email_fields(msg)
        vals, problems = check_fields(fields, paper=True)
        rec = mail_received_date(msg)
        if problems:
            alerts.append(("Email not logged", "Inbox", f"An email from {fields['email']} (\"{clean(msg.get('subject'), 120)}\") "
                           f"reads like a records request but couldn't be logged ({'; '.join(problems)}). "
                           "Use Log a request if it is one."))
            continue
        twin = next((r for r in reg.rows if s(r.get("email")).lower() == fields["email"].lower() and as_date(r.get("received"))
                     and abs((as_date(r.get("received")) - rec).days) <= EMAIL_SAME_PERSON_DAYS), None)
        if twin is not None:
            alerts.append(("Maybe already logged", s(twin.get("request_id")),
                           f"Another email from {fields['email']} (\"{clean(msg.get('subject'), 120)}\") reads like a records "
                           "request. It wasn't logged, because this request from the same address is already in the log. "
                           "If it's a new request, use Log a request."))
            continue
        rid = new_id(reg.rows, rec)
        vals.update({"request_id": rid, "received": rec.isoformat(), "source": "Email", "status": "Received",
                     "check_day": cal.day_n(rec, CHECK_DAY).isoformat(), "confirmation_sent": EMAIL_WAITING,
                     "notes": f"{today().isoformat()}: logged from an email on its own. Check the type of records before "
                              "sending the received email.",
                     "intake_file": "email " + h})
        if cal.count(rec, today()) >= CHECK_DAY:
            vals["check_sent"] = "Not asked (logged after day 3)"
        reg.add_row(vals)
        counts["logged"] += 1
        alerts.append(("From email", rid, ""))
        print(f" + {rid}: added from an email")
    state.update({"since": utc_iso(started - timedelta(minutes=EMAIL_OVERLAP_MIN)), "seen": seen[-400:],
                  "checked": now_stamp()})
    save_mail_state(g, state)
    print(f"Email: looked at {counts['looked']} message(s), logged {counts['logged']}")
    if skipped:
        print("Email: skipped " + ", ".join(f"{n} {why}" for why, n in sorted(skipped.items(), key=lambda x: -x[1])))


def save_mail_state(g, state):
    g.upload([MAIL_STATE], json.dumps(state, indent=1).encode("utf-8"), "application/json")


def apply_confirm(reg, rid, note):
    """The Clerk checked an emailed request: send its received email (in this same run)."""
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    if s(row.get("confirmation_sent")) != EMAIL_WAITING:
        return "not changed: its received email isn't waiting"
    upd = {"confirmation_sent": ""}
    if note.get("record_types") is not None:
        types = pick(note.get("record_types"), RECORD_TYPES)
        other = clean(note.get("record_other"), LIMITS["record_other"])
        if "Other" in types and other:
            types = [t for t in types if t != "Other"] + [f"Other: {other}"]
        if not types:
            return "refused: pick at least one type of record"
        upd["record_types"] = "; ".join(types)
    if not EMAIL_RE.match(s(row.get("email"))):
        upd["confirmation_sent"] = "No email address"
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    return "done: the received email goes out now" if not upd["confirmation_sent"] else "done: checked; there's no email address to send to"


def apply_not_request(reg, rid, note):
    row = reg.find(rid)
    if not row:
        return "refused: not in the log"
    if s(row.get("status")) not in OPEN:
        return f"not changed: the request is already {s(row.get('status')).lower()}"
    if s(row.get("source")) != "Email" or not s(row.get("intake_file")).startswith("email "):
        return "refused: only a request logged from an email can be marked not a request"
    reason = clean(note.get("reason"), 300) or "Not a records request"
    upd = {"status": "Not a request", "completed": now_stamp(), "how_completed": "Not a request: " + reason}
    if s(row.get("confirmation_sent")) == EMAIL_WAITING:
        upd["confirmation_sent"] = "Not sent (not a request)"
    if not reg.write(row, upd):
        raise Retry("the log could not be written")
    return "done: marked not a request; nothing sent"


# ── 3. Received emails ────────────────────────────────────────────────
def confirmations(g, reg, settings, alerts):
    for row in reg.rows:
        if s(row.get("confirmation_sent")) or s(row.get("status")) not in OPEN:
            continue
        rid = s(row.get("request_id"))
        if not EMAIL_RE.match(s(row.get("email"))):
            reg.write(row, {"confirmation_sent": "No email address"})
            if s(row.get("contact_method")) in ("Phone", "Mail"):
                alerts.append(("Let them know", rid, f"No email address. If you'd like to confirm you got it: {contact_line(row)}."))
            continue
        subj, html = received_email(row)
        how = send_to_requester(g, row, subj, html, settings)
        if how in ("sent", "test"):
            reg.write(row, {"confirmation_sent": sent_word(how, now_stamp())})
            print(f" > {rid}: received email {'sent to the Clerk (test mode)' if how == 'test' else 'sent'}")


# ── 4. Day 3 ──────────────────────────────────────────────────────────
def day3_checks(g, reg, cal, alerts):
    now = chicago_now()
    for row in reg.rows:
        if s(row.get("status")) not in OPEN or s(row.get("check_sent")) or s(row.get("more_time")):
            continue
        rec = as_date(row.get("received"))
        if not rec:
            continue
        day = cal.day_n(rec, CHECK_DAY)
        if now.date() < day or (now.date() == day and now.hour < CHECK_HOUR):
            continue
        rid = s(row.get("request_id"))
        upd = {}
        if not CODE_RE.match(s(row.get("check_code"))):
            upd["check_code"] = new_code()
            if not reg.write(row, upd):
                continue
        subj, html = check_email(row, cal)
        if g.send_mail(ALERT_TO, subj, html):
            reg.write(row, {"check_sent": now_stamp()})
            print(f" > {rid}: day {CHECK_DAY} email sent to the Clerk")


# ── 5. Overdue ────────────────────────────────────────────────────────
def due_date(row, cal):
    return as_date(row.get("promised_by")) or cal.day_n(row.get("received"), STANDARD_DAYS)


def overdue(g, reg, cal, alerts):
    for row in reg.rows:
        if s(row.get("status")) not in OPEN or s(row.get("overdue_sent")) or not as_date(row.get("received")):
            continue
        due = due_date(row, cal)
        if today() <= due:
            continue
        rid = s(row.get("request_id"))
        why = (f"promised by {short_date(due)}" if s(row.get("promised_by"))
               else f"business day {STANDARD_DAYS} was {short_date(due)} (Ordinance 2026-03)")
        alerts.append(("Still open", rid, f"Not completed yet; {why}. Complete it, or use More time in the Hub to send a new date."))
        reg.write(row, {"overdue_sent": now_stamp()})


# ── 6. The Clerk's email ──────────────────────────────────────────────
def clerk_email(g, reg, alerts, settings):
    if not alerts:
        return
    new = [b for a, b, _ in alerts if a == "New request"]
    lis = []
    for a, rid, text in alerts:
        row = reg.find(rid) if ANY_ID_RE.match(s(rid)) else None
        if a == "New request" and row:
            lis.append(f'<li style="margin-bottom:14px;"><strong>New request {escape(rid)}</strong>'
                       f"{summary_rows(row, clerk=True)}</li>")
        elif a == "From email" and row:
            lis.append(f'<li style="margin-bottom:14px;"><strong>Logged from an email: {escape(rid)}</strong>'
                       f"{summary_rows(row, clerk=True)}<p style=\"margin:6px 0 0;\">Its received email waits for you. "
                       "In the Clerk Hub (Records), open it and press <strong>Send received email</strong>, or "
                       "<strong>Not a request</strong> if it isn&#8217;t one.</p></li>")
        else:
            lis.append(f"<li style=\"margin-bottom:8px;\"><strong>{escape(a)}</strong>: {escape(s(rid))}. {escape(text)}</li>")
    mode = ("<p style=\"color:#7a5a00;\"><strong>Test mode is on:</strong> emails meant for requesters come to you. "
            "Turn it off in the Clerk Hub (Records) when you&#8217;re ready.</p>" if settings.get("test_mode", True) else "")
    html = wrap("Records requests: " + (f"{len(new)} new" if new and len(new) == len(alerts) else "waiting on you"),
                mode + f"<ul style=\"padding-left:20px;\">{''.join(lis)}</ul>"
                + f"<p>{button(HUB_URL, 'Open the Clerk Hub (Records)')}</p>")
    subj = (f"New records request {new[0]}" if len(alerts) == 1 and new else f"Records requests: {len(alerts)} item(s)")
    g.send_mail(ALERT_TO, subj, html)


# ── 7. What the Hub shows ─────────────────────────────────────────────
VIEW_FIELDS = ["request_id", "received", "source", "status", "contact_name", "contact_method", "email", "phone",
               "mailing_address", "record_types", "date_start", "date_end", "not_date_specific", "departments",
               "delivery", "additional_info", "needed_by", "confirmation_sent", "check_day", "check_sent",
               "more_time", "delay_sent", "promised_by", "completed", "how_completed", "files_sent", "fee",
               "denial_basis", "satisfaction", "notes"]


def write_view(g, reg, cal, settings, results):
    old = {}
    it = g.item(VIEW_FILE)
    if it and it.get("id"):
        try:
            old = json.loads(g.download(it["id"]).decode("utf-8"))
        except Exception:
            old = {}
    rows = []
    for r in reg.rows[:300]:
        v = {k: s(r.get(k)) for k in VIEW_FIELDS}
        for k in ("received", "date_start", "date_end", "needed_by", "check_day", "promised_by"):
            d = as_date(r.get(k))
            v[k] = d.isoformat() if d else v[k]
        rec = as_date(r.get("received"))
        if rec and s(r.get("status")) in OPEN:
            v["business_day"] = cal.count(rec, today())
            v["typical_by"] = cal.day_n(rec, TYPICAL_DAYS).isoformat()
            v["standard_by"] = cal.day_n(rec, STANDARD_DAYS).isoformat()
            v["due"] = due_date(r, cal).isoformat()
        rows.append(v)
    kept = [x for x in (old.get("results") or []) if isinstance(x, dict)]
    view = {"generated": now_stamp(), "test_mode": bool(settings.get("test_mode", True)),
            "email_intake": bool(settings.get("email_intake")), "email_waiting": EMAIL_WAITING,
            "requests": rows, "results": (results + kept)[:60],
            "holidays_and_closed": sorted(d.isoformat() for d in cal.closed if d >= today() - timedelta(days=30))[:80]}
    g.upload([VIEW_FILE], json.dumps(view, indent=1).encode("utf-8"), "application/json")


def load_settings(g):
    it = g.item(SETTINGS_FILE)
    if not it or not it.get("id"):
        return {"test_mode": True, "email_intake": False}
    try:
        j = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        return {"test_mode": j.get("test_mode") is not False, "email_intake": j.get("email_intake") is True}
    except Exception:
        return {"test_mode": True, "email_intake": False}


# ── Copying the Microsoft Form's log in (once) ────────────────────────
def import_old_log(g, reg):
    try:
        rows = g.old_log_rows()
    except Exception as e:
        print(f" ! the old log couldn't be read ({type(e).__name__}); nothing imported")
        return 0
    added = 0
    for r in sorted(rows, key=lambda x: as_date(x.get("Start time")) or date.min):
        n = s(r.get("Id"))
        if not re.fullmatch(r"\d{1,6}", n):
            continue
        rid = f"MSF-{n}"
        if reg.find(rid):
            continue
        detail = s(r.get("Contact details"))
        method = s(r.get("Contact method")).title()
        notes = s(r.get("Notes"))
        status = s(r.get("Status"))
        low = notes.lower()
        if status.lower() == "rejected":
            st = "Denied"
        elif "no longer needed" in low and "emailed" not in low:
            st = "Withdrawn"
        else:
            st = "Completed"
        how = "Emailed" if "emailed" in low else "Phone" if "called" in low or "phone" in s(r.get("Delivery preference and format")).lower() else ""
        done = None
        for m in re.finditer(r"(\d{1,2}/\d{1,2}/\d{2,4})", notes):
            done = as_date(m.group(1))
        urgency = s(r.get("Urgency"))
        rec = as_date(r.get("Start time"))
        vals = {"request_id": rid, "received": rec.isoformat() if rec else "", "source": "Online (Microsoft Form)",
                "status": st, "contact_name": s(r.get("Contact name")),
                "contact_method": method if method in CONTACT_METHODS else ("None" if not method else method),
                "email": detail if EMAIL_RE.match(detail) else "",
                "phone": detail if re.fullmatch(r"[0-9()+.\- x]{7,30}", detail) else "",
                "record_types": s(r.get("Records requested")).rstrip(";").replace(";", "; "),
                "date_start": (as_date(r.get("Date range (start)")) or "") and as_date(r.get("Date range (start)")).isoformat(),
                "date_end": (as_date(r.get("Date range (end)")) or "") and as_date(r.get("Date range (end)")).isoformat(),
                "departments": s(r.get("Select all departments relevant to your request")).rstrip(";").replace(";", "; "),
                "delivery": s(r.get("Delivery preference and format")).rstrip(";").replace(";", "; "),
                "fee_ack": "Yes" if s(r.get("Fee ack")).lower() == "agree" else "",
                "confirmation_sent": "Imported", "check_sent": "Imported", "more_time": "Imported",
                "completed": done.isoformat() if done else "", "how_completed": how,
                "satisfaction": s(r.get("Satisfied")),
                "additional_info": detail if not EMAIL_RE.match(detail) and len(detail) > 40 else "",
                "notes": ("Copied from the Microsoft Form log. " + (f"Urgency {urgency}/5. " if urgency else "")
                          + (f"Old status: {status}. " if status else "") + notes).strip()}
        if st == "Denied":
            vals["denial_basis"] = notes
        reg.add_row(vals)
        added += 1
    print(f"Copied {added} row(s) from the Microsoft Form log")
    return added


# ── Main ──────────────────────────────────────────────────────────────
def main():
    print("Records requests run" + (" (dry run)" if DRY_RUN else ""))
    g = Graph()
    g.ensure_base()
    for parts in ([INCOMING], [INCOMING, PROCESSED], [INCOMING, REJECTED], [NOTES], [NOTES, NOTES_DONE], [UPLOADS], [FILES]):
        g.ensure_folder(*parts)
    reg = Register(g)
    cal = Calendar()
    settings = load_settings(g)
    print("Test mode is " + ("on" if settings["test_mode"] else "off"))
    print("Email intake is " + ("on" if settings.get("email_intake") else "off"))
    alerts, results = [], []
    if os.environ.get("IMPORT_OLD_LOG") == "1":
        import_old_log(g, reg)
    steps = (("hub notes", lambda: process_notes(g, reg, cal, settings, alerts, results)),
             ("intake", lambda: intake(g, reg, cal, alerts)),
             ("email", lambda: email_intake(g, reg, cal, settings, alerts)),
             ("received emails", lambda: confirmations(g, reg, settings, alerts)),
             ("day 3", lambda: day3_checks(g, reg, cal, alerts)),
             ("overdue", lambda: overdue(g, reg, cal, alerts)),
             ("clerk email", lambda: clerk_email(g, reg, alerts, settings)),
             ("hub view", lambda: write_view(g, reg, cal, settings, results)))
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
