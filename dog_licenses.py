"""
dog_licenses.py: dog license emails and certificates for the Town of Winchester.

Reads the Dog License Register (SharePoint: Records Archive > Permits >
2026 and Newer > Dog License Register.xlsx, table DogLicenses; found by its
file ID, so it can be renamed or moved within the library) and, for each row:

  1. CONFIRMATION: confirmation_sent is blank and the row has an email
       -> emails "We received your application" (with the QuickBooks pay link
          when payment is still Pending), then stamps confirmation_sent.
  2. CERTIFICATE: status = Issued, tag_number filled, payment_status = Paid,
     license_cert_sent blank
       -> builds a PDF license certificate, saves it to
          2026 and Newer/Dog License Certificates/<year>/, links it in
          license_cert_file, emails it to the owner (if there is an email),
          then stamps license_cert_sent.

  HUB (first): the Clerk Hub's Licenses tab saves small notes (mark paid, tag
     handed over, owner's tag choice, re-send certificate). For "mark paid":
     (request-<application>-<time>.json) in 2026 and Newer/Dog License Requests and
     asks Make to start this workflow. Each note sets payment_status = Paid plus how
     it was paid, the payment date and check number, and a clerk_notes line; then
     the note is filed in Requests/Processed with its result. The hub reads the
     register (and Processed, for a refused note) to show what happened.

  QUICK ISSUE: (also posted to the Teams Licenses chat through Make, form_type dog_counter_notice)
     at the counter the hub's Quick issue saves a quick-issue note (owner name, phone,
     dog name, spayed/neutered, payment, the tag already handed over). The run adds the row as
     Issued + Paid with source "Counter (quick issue)" and holds the certificate. Finish
     application (finish note + an optional rabies scan, uploaded as scan-<application>-<time>.<ext>
     in Dog License Requests) fills in the rest, moves any scan to Rabies Certificates/<year>, sets
     source to Counter, and the certificate is made on the same run.

  PAPER APPLICATION SCAN (Luke, Jan 2, 2027: every license with a paper form gets a spot in the Hub
     for the scanned paper application): Finish application can send a scan of the signed paper form
     (paper-<application>-<time>.jpg/png/pdf in Dog License Requests, optional), and any waiting or
     finishing application can get one with "Add paper application scan" (a paper-scan note). The run
     moves it to Dog Paper Applications/<license year> and puts its link in paper_application_file.
     A second scan for the same application is kept beside the first (never written over).

  RABIES CERTIFICATE (optional since Dec 21, 2026): the owner certifies under penalty of perjury
     that the dog is vaccinated and gives the expiration date; a photo or PDF of the certificate is
     optional. Make saves one, if sent, in Rabies Certificates/<year> after it answers the website,
     and this run puts its link in rabies_cert_file (link_rabies_files). The Clerk still checks the
     vaccination before Mark paid & issue.

  TAG HAND-OVER: tag_delivery holds the owner's choice (Mail / Pick up, or Counter
     from staff mode) and tag_given records when the tag left the office
     ("Mailed 2026-12-12"). Both columns are added at the far right of the register
     if missing. A counter license is marked handed over when it is issued.

  SIGNATURE: the certificate's signature line uses "Clerk signature.png" and
     "Clerk name.txt" from Dog License Certificates in SharePoint (never the public
     repo). Without the picture no certificate is made: it waits, and the Clerk's alert
     email says why. A missing name file shows the title only.

  MAILING ADDRESS AND TIMES (Dec 2026): optional mail_* columns hold a mailing address
     that differs from the home address (tags are mailed there), and paid_at, issued_at
     and tag_given_at record the date and time of each step. See MAIL_FIELDS below.

  0. TAGS (before 1 and 2): each new application for a license year listed on
     the register's "Tag Stock" sheet gets the lowest unused tag number in that
     year's range, oldest application first. A Void row gives its tag back.
     When payment_status is Paid and the row has a tag, the row is issued
     automatically (status Issued, issued_date and effective_date = today).
     A tag typed by hand (counter sales) is kept and never handed out again.
     The Tag Stock sheet is created on the first run (2027 = 2051-2125); add a
     row for each new license year.

  PHONES: every phone in the register is kept as 123-456-7890 (an extension stays as
     "ext. 12"). Counter entries are saved that way, and each run tidies any other row,
     website applications and Ascent rows included. A number that isn't a 10-digit US
     number is left exactly as typed. The log shows application numbers only.

Rows imported from Ascent are never emailed (their *_sent cells are pre-filled).
To re-send / reprint a certificate: clear license_cert_sent for that row.
To make a certificate again without emailing anyone (for example one that's no longer under
Recently issued): the Clerk Hub's "Find an issued license" > Make it again saves a remake note
(see apply_remake), or use the reprint input on the Actions tab.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public.
This script never commits anything and only prints application numbers,
never names, addresses or emails.

Runs from .github/workflows/dog_licenses.yml (after each website submission,
every 30 minutes on weekdays, and on demand from the Actions tab).
Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets).
DRY_RUN=1 builds everything but sends/writes nothing.
"""

import io
import time
import os
import json
import re
import sys
import base64
import urllib.parse
from datetime import datetime, date, timedelta
from html import escape

import requests
from openpyxl import load_workbook

import hub_pieces   # files the Clerk Hub sends in pieces (attachments up to 3 MB)

# ── Settings (successor-editable) ─────────────────────────────────────
DRIVE_ID      = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67"  # Records Archive > Permits
REGISTER_ID   = "01UVO6XCVWJUVXVDDT6RDLT4IJZSLYJXH5"   # Dog License Register.xlsx (file ID)
SHEET         = "Register"
TABLE         = "DogLicenses"
FOLDER        = "2026 and Newer"                       # where certificate PDFs are saved
CERT_FOLDER   = "Dog License Certificates"
TAG_SHEET     = "Tag Stock"
# Used only to create the Tag Stock sheet the first time. After that, edit the sheet.
DEFAULT_TAG_STOCK = [(2027, 2051, 2125)]
LOW_STOCK_WARNING = 5          # email the Clerk when this many tags are left
REQUESTS_FOLDER   = "Dog License Requests"   # in FOLDER; the Clerk Hub's mark-paid notes
PROCESSED_FOLDER  = "Processed"              # inside REQUESTS_FOLDER
PAY_METHODS = {"QuickBooks": "Online (QuickBooks)", "Cash": "Cash", "Check": "Check"}
NEW_COLUMNS = ["tag_delivery", "tag_given",   # added at the far right of the register if missing
               "certified", "signed_name"]   # website version 2 (Dec 2026): the owner's checked statement and signature
DELIVERY_CHOICES = ("Mail", "Pick up", "Counter")
HANDED_OVER = {"Mailed": "Mailed", "Picked up": "Picked up", "Counter": "Handed over at the counter"}
SIGNATURE_FILE = "Clerk signature.png"       # in CERT_FOLDER (private SharePoint, never the repo)
CLERK_NAME_FILE = "Clerk name.txt"           # in CERT_FOLDER: the name printed under the signature

SEND_FROM   = "luke@winchester.wi.gov"     # real mailbox (clerk@ is a forward, not a mailbox)
# "Waiting on you" emails: one as soon as something new needs the Clerk, then one each
# weekday morning at ALERT_HOUR (Central) while anything is still waiting.
# Change ALERT_TO (and SEND_FROM, if wanted) when notify@winchester.wi.gov is live.
ALERT_TO        = "luke@winchester.wi.gov"    # direct: mail sent to clerk@ from this mailbox never reached the inbox
ALERT_HOUR      = 9                          # 9 AM Central; the first run at or after it sends the reminder
ALERT_LATEST    = 12                         # ...as long as that run is before noon (GitHub sometimes skips runs)
ALERT_WEEKDAYS  = (0, 1, 2, 3, 4)            # Monday to Friday (0 = Monday)
ALERT_STATE     = "clerk-alerts.json"        # in REQUESTS_FOLDER: what was already emailed, and when
HUB_URL         = "https://claude.ai/artifact/WkGzEtzk7daFTES3Q3DQ9y"   # Clerk Hub (opens only for its owner)
NO_TAG_AFTER_MIN, NO_CONFIRM_AFTER_MIN = 10, 15   # same as the Clerk Hub's problem rules
# Payment reminder to the applicant: sent once, only when the Clerk presses "Send reminder email"
# in the Clerk Hub (it goes on the next run), and only if the application is still unpaid.
# UNPAID_ALERT_DAYS after an online application with no payment, the Clerk gets an email about it
# (Luke, Dec 19, 2026), with buttons that open the Clerk Hub's Send reminder email / Mark paid & issue.
# QUICK ISSUE (Clerk Hub, at the counter): the tag is handed over right away with only the basic
# details; the certificate waits until "Finish application" adds the rest and the rabies scan.
FEES = {"fixed": 5, "intact": 10, "late": 5}   # same as data-fee-* on the website form and FEES in the hub
QUICK_SOURCE = "Counter (quick issue)"          # source while the rest of the application is missing
RABIES_FOLDER = "Rabies Certificates"           # in FOLDER, one subfolder per license year
# Application numbers: DOG-YYYYMMDD-NN, two digits at the end (Luke, Dec 27 2026). The older
# DOG-YYYYMMDD-XXXX (four letters and digits) stays valid for applications already in the register.
DOG_ID = r"DOG-\d{8}-(?:\d{2,3}|[A-Z0-9]{4})"
SCAN_NAME_RE = re.compile(r"^scan-" + DOG_ID + r"-\d{1,15}\.(jpg|png|pdf)$")
PAPER_FOLDER = "Dog Paper Applications"         # in FOLDER, one subfolder per license year (Jan 2, 2027)
PAPER_NAME_RE = re.compile(r"^paper-" + DOG_ID + r"-\d{1,15}\.(jpg|png|pdf)$")
FINISH_FIELDS = {   # column: longest allowed (same limits as the website form)
    "owner_first": 60, "owner_last": 60, "phone": 20, "email": 120, "address1": 100, "address2": 100,
    "city": 60, "state": 2, "zip": 10, "pet_name": 40, "breed": 60, "color": 40, "sex": 6,
    "chip_number": 30, "veterinarian": 80, "rabies_expiration": 10, "vaccine_mfr": 40,
    "vaccine_serial": 40, "comments": 500, "replacement": 3,
}
FINISH_REQUIRED = ["owner_first", "owner_last", "phone", "address1", "city", "state", "zip", "pet_name",
                   "breed", "color", "sex", "veterinarian", "rabies_expiration", "vaccine_mfr"]

PAYMENT_REMINDER_DAYS = 0        # days between the Clerk's Send reminder email and the email (0 = right away)
UNPAID_ALERT_DAYS = 3            # days with no payment before the Clerk is emailed about an online application
# Teams: a counter license from the Clerk Hub's Quick issue is posted to the Licenses chat
# through Make (the same webhook the website and permit_notify.py use; Make picks the chat).
MAKE_HOOK = "https://hook.us2.make.com/gatf2jagb2qfxkmczko6gugq2qx80uxr"
NOT_RECEIVED = "Not received"               # payment_status while a reminder is pending
CLERK_EMAIL = "clerk@winchester.wi.gov"
CLERK_PHONE = "715-686-2123"
TOWN_ADDR   = "7228 CTH W, Winchester, WI 54557"
APPLY_URL   = "https://winchesterwi.com/dog-license-calculator/"

# QuickBooks pay links: same four as the website module (keep in sync)
PAY_LINKS = {
    ("Yes", False): "https://connect.intuit.com/pay/Winchester/scs-v1-60cde8697e174e12a7c3e9261b63702c6cd06c99c3bc406a95d02f004ae219a2bdaecd29f9ba4aa5a5fc28a964e81394-0?locale=EN_US",
    ("No",  False): "https://connect.intuit.com/pay/Winchester/scs-v1-4ec63a1109954ce7b9fa294ee0804180ce7094654bab4cdca0ef37ddc446689d002a119818454b0dad8b9abc6d881a75-0?locale=EN_US",
    ("Yes", True):  "https://connect.intuit.com/pay/Winchester/scs-v1-696e1a04f5154cad8c87739511d0f5ef053b7e20457f48e4ae5cf4fcb0ec577e9d3e4d6137e14262be22cc5b031a5fcf-0?locale=EN_US",
    ("No",  True):  "https://connect.intuit.com/pay/Winchester/scs-v1-6eb174297cff4ecfba8261f0a96cc00b61d918610b5a4a0a82433e5e8bff4d312fd6881da1104c36811ac1085d178cc2-0?locale=EN_US",
}

# Gaps Luke flagged on Dec 14, 2026 (fixed Dec 19):
# MAILING ADDRESS: an owner can give a mailing address that's different from where the dog lives
#   (a winter address, a PO box). Blank mail_* columns mean "same as the home address". The tag
#   is mailed there, and the certificate shows it under the home address.
MAIL_FIELDS = {"mail_address1": 100, "mail_address2": 100, "mail_city": 60, "mail_state": 2, "mail_zip": 10}
# TIMES: paid, issued and tag handed over now each get a date AND time (Central), next to the
#   existing date columns, which stay as they are:
#     paid_at       when the payment was recorded (the Clerk Hub button press; for a register
#                   edit, the run that first saw it). payment_date stays the day it was received.
#     issued_at     when the license was issued.
#     tag_given_at  when the tag was marked mailed, picked up or handed over.
TIME_COLUMNS = ["paid_at", "issued_at", "tag_given_at"]
# Added at the far right of the register if missing, after NEW_COLUMNS.
MORE_COLUMNS = list(MAIL_FIELDS) + TIME_COLUMNS + ["paper_application_file"]   # the scan of a paper form (Jan 2, 2027)
FINISH_FIELDS.update(MAIL_FIELDS)        # the Clerk Hub's Finish application form may send them too
# SIGNATURE: a certificate is never made without the clerk's signature picture. If
#   "Clerk signature.png" can't be read, certificates wait (nothing is emailed) and the Clerk's
#   alert email says why; they go out on the first run that can read it.
# REPRINT: Actions > Dog license emails and certificates > Run workflow, with an application
#   number in "reprint", rebuilds that license's certificate and saves it over the old PDF,
#   without emailing anyone (for printing and mailing a signed copy).
REPRINT = os.environ.get("REPRINT", "").strip().upper()

LOGO_PATH = "winchester-logo.png"   # in the repo root (optional)
GRAPH     = "https://graph.microsoft.com/v1.0"
DRY_RUN   = os.environ.get("DRY_RUN", "") == "1"
EMAIL_RE  = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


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
    t = s(v)
    if not t:
        return None
    if re.fullmatch(r"\d{4,5}(\.\d+)?", t):              # Excel serial number
        from datetime import timedelta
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


def now_stamp():
    try:
        from zoneinfo import ZoneInfo
        n = datetime.now(ZoneInfo("America/Chicago"))
    except Exception:
        n = datetime.now()
    return n.strftime("%Y-%m-%d %H:%M")


def stamp_from_ms(ms):
    """A Clerk Hub note's time (milliseconds, from its file name) as 'YYYY-MM-DD HH:MM' Central.
       Falls back to now if it's missing or not believable."""
    try:
        sec = int(ms) / 1000
        if not 1.7e9 < sec < datetime.utcnow().timestamp() + 600:
            raise ValueError
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(sec, ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return now_stamp()


def note_stamp(item):
    """When the Clerk pressed the button that saved this note (request-<application>-<ms>.json)."""
    return stamp_from_ms(s((item or {}).get("name")).rsplit("-", 1)[-1].split(".")[0])


def col_letter(i):  # 0-based
    out, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def safe_filename(t):
    return re.sub(r"[^A-Za-z0-9 ._-]+", "", t).strip()[:80] or "license"


def path_url(*parts):
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


# ── Graph ─────────────────────────────────────────────────────────────
def get_token():
    r = requests.post(
        f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
        data={
            "client_id": os.environ["AZURE_CLIENT_ID"],
            "client_secret": os.environ["AZURE_CLIENT_SECRET"],
            "grant_type": "client_credentials",
            "scope": "https://graph.microsoft.com/.default",
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def item_url(*parts):
    return f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*parts)}:"


REGISTER_URL = f"{GRAPH}/drives/{DRIVE_ID}/items/{REGISTER_ID}"

# Speed (Luke, Dec 21, 2026: "speed up the generation of the certificate"): every register write
# goes through one Excel workbook session for the run. Without a session each call has Excel find
# and open the workbook again, which made each cell write take a second or two. If a session can't
# be made, or stops working, the calls go on without one, as before.
XL = {"id": None, "tried": False}


def xl(method, url, token, **kw):
    """A workbook call, in this run's Excel session when there is one."""
    def call(session):
        h = {"Authorization": f"Bearer {token}"}
        if "json" in kw:
            h["Content-Type"] = "application/json"
        if session:
            h["workbook-session-id"] = session
        return getattr(requests, method.lower())(url, headers=h, timeout=60, **kw)
    if not XL["tried"] and not DRY_RUN:
        XL["tried"] = True
        try:
            r = requests.post(REGISTER_URL + "/workbook/createSession",
                              headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                              json={"persistChanges": True}, timeout=60)
            if r.ok and r.json().get("id"):
                XL["id"] = r.json()["id"]
            else:
                print(f"   (no workbook session: {r.status_code}; writing without one)")
        except Exception as e:          # never let the speed-up stop a run
            print(f"   (no workbook session: {type(e).__name__}; writing without one)")
    r = call(XL["id"])
    if XL["id"] and not r.ok and "session" in r.text.lower():   # the session ran out: once more without it
        print(f"   (workbook session stopped working: {r.status_code}; going on without it)")
        XL["id"] = None
        r = call(None)
    return r


def close_xl(token):
    if XL["id"]:
        try:
            requests.post(REGISTER_URL + "/workbook/closeSession",
                          headers={"Authorization": f"Bearer {token}", "workbook-session-id": XL["id"]}, timeout=30)
        except requests.RequestException:
            pass
        XL["id"] = None


def fetch_register(token):
    r = requests.get(REGISTER_URL + "/content",
                     headers={"Authorization": f"Bearer {token}"}, timeout=120)
    r.raise_for_status()
    wb = load_workbook(io.BytesIO(r.content), data_only=True)
    fetch_register.workbook = wb
    ws = wb[SHEET]
    rows = list(ws.iter_rows(values_only=True))
    headers = [s(h) for h in rows[0]]
    out = []
    for vals in rows[1:]:
        if not any(v not in (None, "") for v in vals):
            continue
        out.append({h: v for h, v in zip(headers, vals)})
    return headers, out


def current_sheet_row(token, app_id):
    """Find the row's CURRENT sheet row number right before writing: new
       submissions are inserted at the top, which shifts rows down."""
    r = xl("GET", REGISTER_URL + f"/workbook/tables/{TABLE}/columns/application_id", token)
    r.raise_for_status()
    values = r.json().get("values", [])
    for i, v in enumerate(values):        # values[0] is the header, on sheet row 1
        if v and s(v[0]) == app_id:
            return i + 1
    return None


def only_known(headers, updates):
    """Drop the Dec 2026 columns (MORE_COLUMNS) the register doesn't have yet, so a write never fails on them."""
    return {k: v for k, v in updates.items() if k in headers or k not in MORE_COLUMNS}


def write_cells(token, headers, app_id, updates):
    if DRY_RUN:
        print(f"   [dry run] would write {sorted(updates)} for {app_id}")
        return True
    row = current_sheet_row(token, app_id)
    if not row:
        print(f"   ! {app_id}: row not found when writing back")
        return False
    ok = True
    cells = {}
    for col, value in updates.items():
        if col not in headers:
            print(f"   ! column {col} missing from register")
            ok = False
            continue
        cells[headers.index(col)] = value
    # columns side by side go in one write (payment_status, payment_type, payment_date, ...)
    runs = []
    for i in sorted(cells):
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    for run in runs:
        addr = f"{col_letter(run[0])}{row}" + (f":{col_letter(run[-1])}{row}" if len(run) > 1 else "")
        url = (REGISTER_URL
               + f"/workbook/worksheets/{urllib.parse.quote(SHEET)}/range(address='{addr}')")
        r = xl("PATCH", url, token, json={"values": [[cells[i] for i in run]]})
        if not r.ok:
            print(f"   ! {app_id}: write {', '.join(headers[i] for i in run)} failed ({r.status_code})")
            ok = False
    return ok


def ensure_columns(token, headers):
    """Add NEW_COLUMNS and MORE_COLUMNS at the far right of the DogLicenses table if missing. Returns headers."""
    for name in NEW_COLUMNS + MORE_COLUMNS:
        if name in headers:
            continue
        if DRY_RUN:
            print(f"   [dry run] would add column {name}")
            continue
        r = xl("POST", REGISTER_URL + f"/workbook/tables/{TABLE}/columns/add", token, json={"index": None})
        if not r.ok:
            print(f" ! could not add column {name} ({r.status_code})")
            return headers
        idx = r.json().get("index", len(headers))
        ok = patch_range(token, SHEET, f"{col_letter(idx)}1", [[name]])   # header cell = column name
        if ok:
            headers = headers + [name]
            print(f"Added register column {name}")
        else:
            print(f" ! column added but naming it {name} failed")
            return headers
    return headers


def patch_range(token, sheet, address, values):
    if DRY_RUN:
        print(f"   [dry run] would write {sheet}!{address}")
        return True
    url = REGISTER_URL + f"/workbook/worksheets/{urllib.parse.quote(sheet)}/range(address='{address}')"
    r = xl("PATCH", url, token, json={"values": values})
    if not r.ok:
        print(f"   ! write {sheet}!{address} failed ({r.status_code})")
    return r.ok


ISSUE_HELP = ("1) Check the rabies vaccination (the expiration date, and the certificate in rabies_cert_file if one was sent). 2) Online applications: confirm the payment "
              "in QuickBooks. 3) Set payment_status = Paid (and payment_date). That's it: the tag number was assigned "
              "automatically when the application arrived, and marking it Paid issues the license. Within about 30 "
              "minutes on weekdays the owner is emailed the license certificate and a PDF copy is saved in "
              "Dog License Certificates.")
COUNTER_HELP = ("Use the online form with staff mode (see the guide). Leave the tag number blank and the next tag is "
                "assigned automatically; or type the tag you hand out. If you mark it paid at the counter, it is "
                "issued right away.")


def ensure_tag_stock(token, wb):
    """Read the Tag Stock sheet: {year: (first, last)}. Create it the first time."""
    if wb is None:
        return {y: (a, b) for y, a, b in DEFAULT_TAG_STOCK}
    if TAG_SHEET in wb.sheetnames:
        stock = {}
        for row in wb[TAG_SHEET].iter_rows(min_row=2, values_only=True):
            try:
                y, a, b = int(row[0]), int(row[1]), int(row[2])
            except (TypeError, ValueError, IndexError):
                continue
            if a <= b:
                stock[y] = (a, b)
        return stock
    print("Creating the Tag Stock sheet")
    if not DRY_RUN:
        r = xl("POST", REGISTER_URL + "/workbook/worksheets/add", token, json={"name": TAG_SHEET})
        if not r.ok:
            print(f"   ! could not add the Tag Stock sheet ({r.status_code})")
            return {y: (a, b) for y, a, b in DEFAULT_TAG_STOCK}
    values = [["license_year", "first_tag", "last_tag", "notes"]]
    for y, a, b in DEFAULT_TAG_STOCK:
        values.append([y, a, b, ""])
    values.append(["", "", "", ""])
    values.append(["How this works: each license year has its own tag numbers. Add a row (year, first tag, last tag) "
                   "before that year's applications start. New applications get the lowest unused tag in the range.",
                   "", "", ""])
    patch_range(token, TAG_SHEET, f"A1:D{len(values)}", values)
    # Update the How to use sheet to match the new process
    if "How to use" in wb.sheetnames:
        for i, row in enumerate(wb["How to use"].iter_rows(min_row=1, max_col=1, values_only=True), start=1):
            label = s(row[0])
            if label == "To issue a license":
                patch_range(token, "How to use", f"B{i}", [[ISSUE_HELP]])
            elif label == "Counter sales":
                patch_range(token, "How to use", f"B{i}", [[COUNTER_HELP]])
    return {y: (a, b) for y, a, b in DEFAULT_TAG_STOCK}


def tag_int(v):
    t = s(v).lstrip("'")
    return int(t) if t.isdigit() else None


def today_iso():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except Exception:
        return date.today().isoformat()


def submitted_key(r):
    v = r.get("submitted")
    if isinstance(v, datetime):
        return v
    try:
        return datetime.strptime(s(v)[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return datetime.max


def assign_tags(token, headers, rows, stock):
    """Give each untagged application the lowest unused tag for its license year,
       release tags from Void rows, and issue Paid rows. Returns counts."""
    assigned = released = issued = 0
    short = {}
    def ours(r):
        return s(r.get("application_id")) and s(r.get("imported_from")).lower() != "ascent"

    # Release tags held by Void rows (so they can be reused)
    for r in rows:
        if ours(r) and s(r.get("status")).lower() == "void" and tag_int(r.get("tag_number")) is not None:
            y = tag_int(r.get("license_year"))
            if y in stock:
                n = tag_int(r.get("tag_number"))
                note = (s(r.get("clerk_notes")) + f" Tag {n} released when voided.").strip()
                if write_cells(token, headers, s(r.get("application_id")), {"tag_number": "", "clerk_notes": note}):
                    r["tag_number"], r["clerk_notes"] = "", note
                    released += 1
                    print(f" - {s(r.get('application_id'))}: tag {n} released (void)")

    used = {}
    for r in rows:
        if s(r.get("status")).lower() == "void":
            continue
        y, n = tag_int(r.get("license_year")), tag_int(r.get("tag_number"))
        if y in stock and n is not None:
            used.setdefault(y, set()).add(n)

    for r in sorted((r for r in rows if ours(r)), key=submitted_key):
        if s(r.get("status")).lower() == "void" or s(r.get("tag_number")):
            continue
        y = tag_int(r.get("license_year"))
        if y not in stock:
            continue
        a, b = stock[y]
        free = [n for n in range(a, b + 1) if n not in used.get(y, set())]
        if not free:
            short[y] = short.get(y, 0) + 1
            continue
        n = free[0]
        if write_cells(token, headers, s(r.get("application_id")), {"tag_number": str(n)}):
            r["tag_number"] = str(n)
            used.setdefault(y, set()).add(n)
            assigned += 1
            print(f" - {s(r.get('application_id'))}: tag {n} assigned")

    # Paid + tag + still Received -> issued
    for r in rows:
        if not ours(r) or s(r.get("status")).lower() != "received":
            continue
        if s(r.get("payment_status")).lower() != "paid" or not s(r.get("tag_number")):
            continue
        day = as_date(r.get("issued_date"))
        day = day.isoformat() if day else today_iso()
        upd = {"status": "Issued", "issued_date": day, "issued_at": now_stamp()}
        if not s(r.get("paid_at")):
            upd["paid_at"] = upd["issued_at"]        # Paid typed straight into the register
        if not s(r.get("effective_date")):
            upd["effective_date"] = day
        upd = only_known(headers, upd)
        if write_cells(token, headers, s(r.get("application_id")), upd):
            r.update(upd)
            issued += 1
            print(f" - {s(r.get('application_id'))}: paid, issued")

    # Running low / out of tags: tell the Clerk (once per year per condition)
    for y, (a, b) in stock.items():
        left = (b - a + 1) - len(used.get(y, set()))
        if short.get(y) or left <= LOW_STOCK_WARNING:
            stock_alert(token, y, a, b, left, short.get(y, 0))
    return assigned, released, issued


def stock_alert(token, year, a, b, left, waiting):
    """Email the Clerk about low or empty tag stock; remember it in the Tag Stock notes column."""
    wb = getattr(fetch_register, "workbook", None)
    if wb is None or TAG_SHEET not in wb.sheetnames:
        return
    ws = wb[TAG_SHEET]
    for i, row in enumerate(ws.iter_rows(min_row=2, max_col=4, values_only=True), start=2):
        if tag_int(row[0]) != year:
            continue
        kind = "out" if waiting else "low"
        if f"{kind} alert sent" in s(row[3]).lower():
            return
        if waiting:
            subject = f"Dog tags: no {year} tags left ({waiting} application(s) waiting)"
            body = (f"<p>All {year} tags ({a}-{b}) are in use. {waiting} application(s) are waiting for a tag.</p>"
                    f"<p>Raise the last_tag for {year} on the register's Tag Stock sheet (or add the new tags), "
                    "and the waiting applications get tags on the next run.</p>")
        else:
            subject = f"Dog tags: {left} {year} tags left"
            body = (f"<p>Only {left} of the {year} tags ({a}-{b}) are left.</p>"
                    "<p>When more tags arrive, raise last_tag on the register's Tag Stock sheet.</p>")
        if send_mail(token, ALERT_TO, subject, wrap("Dog tag stock", body)):
            note = (s(row[3]) + f" {kind.capitalize()} alert sent {today_iso()}.").strip()
            patch_range(token, TAG_SHEET, f"D{i}", [[note]])
            print(f" - tag stock {year}: {kind} alert sent")
        return


# ── Clerk Hub requests ────────────────────────────────────────────────
REQUEST_NAME_RE = re.compile(r"^request-" + DOG_ID + r"-\d{1,15}\.json$")
APP_ID_RE = re.compile(r"^" + DOG_ID + r"$")


def join_hub_pieces(token):
    """Put back together any rabies scan the Clerk Hub sent in pieces (over 1 MB), before the notes are read."""
    try:
        r = requests.get(item_url(FOLDER, REQUESTS_FOLDER) + "?$select=id",
                         headers={"Authorization": f"Bearer {token}"}, timeout=60)
        folder_id = r.json().get("id") if r.status_code == 200 else None
        hub_pieces.join_pieces({"Authorization": f"Bearer {token}"}, DRIVE_ID, folder_id, dry_run=DRY_RUN)
    except Exception as e:     # never let a piece stop the run; the scan waits for the next run
        print(f" - attachment pieces: skipped this run ({type(e).__name__})")


def list_requests(token):
    """The hub's notes waiting in Dog License Requests (oldest first). [] if the folder is missing."""
    r = requests.get(item_url(FOLDER, REQUESTS_FOLDER) + "/children?$select=id,name,file&$top=200",
                     headers={"Authorization": f"Bearer {token}"}, timeout=60)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    notes = [i for i in r.json().get("value", []) if "file" in i and REQUEST_NAME_RE.match(i.get("name", ""))]
    return sorted(notes, key=lambda i: int(i["name"].rsplit("-", 1)[1].split(".")[0]))


def note_date(note, key):
    """A YYYY-MM-DD date from the note (default today), not in the future. Returns (date, reason)."""
    day = s(note.get(key)) or today_iso()
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return None, "bad date"
    if d > date.fromisoformat(today_iso()):
        return None, "date is in the future"
    return d, None


def check_request(note):
    """Return (clean request, None) or (None, reason it was refused)."""
    kind = s(note.get("kind")) if isinstance(note, dict) else ""
    if kind not in ("mark-paid", "tag-given", "set-delivery", "reissue", "not-received", "not-received-undo",
                    "quick-issue", "finish", "remake", "paper-scan"):
        return None, "unknown request kind"
    app_id = s(note.get("application_id"))
    if not APP_ID_RE.match(app_id):
        return None, "bad application number"
    if kind == "quick-issue":
        return check_quick(note, app_id)
    if kind == "finish":
        return check_finish(note, app_id)
    if kind == "paper-scan":
        paper, why = check_paper_name(note, app_id)
        if why:
            return None, why
        if not paper:
            return None, "no paper application scan"
        return {"kind": kind, "application_id": app_id, "paper_scan": paper}, None
    if kind == "tag-given":
        how = s(note.get("how"))
        if how not in HANDED_OVER:
            return None, "unknown hand-over"
        d, why = note_date(note, "date")
        if why:
            return None, why
        return {"kind": kind, "application_id": app_id, "how": how, "day": d}, None
    if kind == "set-delivery":
        choice = s(note.get("choice"))
        if choice not in ("Mail", "Pick up"):
            return None, "unknown tag choice"
        return {"kind": kind, "application_id": app_id, "choice": choice}, None
    if kind in ("reissue", "not-received", "not-received-undo", "remake"):
        return {"kind": kind, "application_id": app_id}, None
    method = s(note.get("payment_type"))
    if method not in PAY_METHODS:
        return None, "unknown payment method"
    check = s(note.get("check_number"))
    if method == "Check":
        if not re.fullmatch(r"\d{1,12}", check):
            return None, "check number missing or not a number"
    else:
        check = ""
    day = s(note.get("payment_date")) or today_iso()
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return None, "bad payment date"
    if d > date.fromisoformat(today_iso()):
        return None, "payment date is in the future"
    if note.get("rabies_checked") is not True:
        return None, "rabies vaccination not marked as checked"
    return {"kind": kind, "application_id": app_id, "method": method, "check": check, "day": d}, None


def clean_text(v, longest):
    """Trimmed text with no line breaks or control characters, or None if too long / not text."""
    if v is None:
        return ""
    if not isinstance(v, str):
        return None
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip()
    return t if len(t) <= longest else None


def phone_ok(t):
    return bool(re.fullmatch(r"[0-9()+.\- ]{7,20}", t)) and len(re.sub(r"\D", "", t)) >= 10


PHONE_PLACEHOLDERS = {"n/a", "na", "none", "-", "--", "tbd", "unknown"}
PHONE_EXT = re.compile(r"^(.*?)[\s,]*(?:x|ext\.?|extension)\s*(\d{1,6})\s*$", re.I)


def format_phone(value):
    """Return value as 123-456-7890 (with ' ext. N' kept), '' for blank, the value
       unchanged for placeholders like n/a, or None when it can't be converted.
       Same rules as sync_permits.py, licenses.py and the website's phone snippet."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):            # Excel stores 7155550100 as a number
        if isinstance(value, float) and not value.is_integer():
            return None
        text = str(int(value))
    else:
        text = str(value).strip().lstrip("'")
    if not text:
        return ""
    if text.lower() in PHONE_PLACEHOLDERS:
        return text
    ext = ""
    m = PHONE_EXT.match(text)
    if m:
        text, ext = m.group(1), f" ext. {m.group(2)}"
    if re.search(r"[A-Za-z]", text):
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01":
        return None
    return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}{ext}"


def tidy_phone(value):
    """The phone as it should be saved: 123-456-7890 when possible, otherwise as typed."""
    new = format_phone(value)
    return new if new is not None else s(value)


def normalize_phones(token, headers, rows):
    """Rewrite every register phone that isn't 123-456-7890 yet (website applications arrive
       from Make as typed; Ascent rows came in as (715) 555-0100). Updates the rows in memory
       too, so certificates and emails use the tidy number. Returns (fixed, left_as_typed)."""
    if "phone" not in headers:
        return 0, 0
    changes, left = {}, 0
    for r in rows:
        raw = r.get("phone")
        if raw is None or s(raw) == "":
            continue
        new = format_phone(raw)
        app_id = s(r.get("application_id"))
        if new is None:
            left += 1
            print(f" - {app_id or 'a row with no application number'}: phone isn't a 10-digit number; left as typed")
            continue
        if isinstance(raw, str) and new == raw:
            continue
        r["phone"] = new                          # downstream sees the tidy number either way
        if app_id:
            changes[app_id] = new
        else:
            left += 1
            print(" - a row with no application number: phone not tidied (can't find the row safely)")
    if not changes:
        return 0, left
    if DRY_RUN:
        print(f"   [dry run] would tidy {len(changes)} phone number(s)")
        return len(changes), left
    # Find each row's CURRENT sheet row once (Make inserts new applications at the top).
    try:
        r = xl("GET", REGISTER_URL + f"/workbook/tables/{TABLE}/columns/application_id", token)
        r.raise_for_status()
        where = {s(v[0]): i + 1 for i, v in enumerate(r.json().get("values", [])) if v and s(v[0])}
    except requests.RequestException as e:
        print(f" - phones: couldn't read the register's rows ({type(e).__name__}); trying again next run")
        return 0, left
    letter = col_letter(headers.index("phone"))
    fixed = 0
    for app_id, new in changes.items():
        row = where.get(app_id)
        if not row or row == 1:
            print(f"   ! {app_id}: row not found when tidying the phone")
            continue
        if patch_range(token, SHEET, f"{letter}{row}", [[new]]):
            fixed += 1
    return fixed, left


def check_quick(note, app_id):
    """A quick issue from the Clerk Hub: tag handed over at the counter with the basic details."""
    q = {"kind": "quick-issue", "application_id": app_id}
    for key, longest in (("owner_first", 60), ("owner_last", 60), ("phone", 20), ("pet_name", 40)):
        t = clean_text(note.get(key), longest)
        if not t:
            return None, f"{key} missing or too long"
        q[key] = t
    if not phone_ok(q["phone"]):
        return None, "phone number isn't a 10-digit number"
    year = tag_int(note.get("license_year"))
    this_year = date.fromisoformat(today_iso()).year
    if year not in (this_year, this_year + 1):
        return None, "license year must be this year or next"
    q["year"] = year
    tag = s(note.get("tag_number")).lstrip("'")
    if not re.fullmatch(r"\d{1,8}", tag):
        return None, "tag number missing or not a number"
    q["tag"] = tag
    fixed = s(note.get("spayed_neutered"))
    if fixed not in ("Yes", "No"):
        return None, "spayed/neutered must be Yes or No"
    q["fixed"] = fixed
    timing = s(note.get("timing")) or "ontime"
    if timing not in ("ontime", "late") or (timing == "late" and year > this_year):
        return None, "on time / late is wrong"
    q["late"] = timing == "late"
    method = s(note.get("payment_type"))
    if method not in PAY_METHODS:
        return None, "unknown payment method"
    check = s(note.get("check_number"))
    if method == "Check":
        if not re.fullmatch(r"\d{1,12}", check):
            return None, "check number missing or not a number"
    else:
        check = ""
    q["method"], q["check"] = method, check
    if note.get("rabies_seen") is not True:
        return None, "rabies vaccination not marked as checked"
    # an optional separate mailing address (Luke, Dec 28, 2026): all of street, city, state and ZIP, or none
    mail = {}
    for key, longest in MAIL_FIELDS.items():
        t = clean_text(note.get(key), longest)
        if t is None:
            return None, f"{key} too long"
        mail[key] = t
    if any(mail.values()):
        if not (mail["mail_address1"] and mail["mail_city"]):
            return None, "mailing address needs a street and a city"
        if not re.fullmatch(r"[A-Za-z]{2}", mail["mail_state"]):
            return None, "mailing state must be 2 letters"
        mail["mail_state"] = mail["mail_state"].upper()
        if not re.fullmatch(r"\d{5}(-\d{4})?", mail["mail_zip"]):
            return None, "mailing ZIP code isn't 5 digits"
        q["mail"] = mail
    sub = s(note.get("submitted"))
    q["submitted"] = sub if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", sub) else now_stamp()
    return q, None


def check_finish(note, app_id):
    """The rest of a quick-issue application, from the Clerk Hub's Finish application form."""
    fields = note.get("fields")
    if not isinstance(fields, dict):
        return None, "no fields"
    out = {}
    for key, v in fields.items():
        if key not in FINISH_FIELDS:
            return None, f"unknown field {key}"
        t = clean_text(v, FINISH_FIELDS[key])
        if t is None:
            return None, f"{key} too long"
        out[key] = t
    if out.get("email") and not EMAIL_RE.match(out["email"]):
        return None, "email isn't an email address"
    if out.get("state"):
        if not re.fullmatch(r"[A-Za-z]{2}", out["state"]):
            return None, "state must be 2 letters"
        out["state"] = out["state"].upper()
    if out.get("zip") and not re.fullmatch(r"\d{5}(-\d{4})?", out["zip"]):
        return None, "ZIP code isn't 5 digits"
    if out.get("mail_state"):
        if not re.fullmatch(r"[A-Za-z]{2}", out["mail_state"]):
            return None, "mailing state must be 2 letters"
        out["mail_state"] = out["mail_state"].upper()
    if out.get("mail_zip") and not re.fullmatch(r"\d{5}(-\d{4})?", out["mail_zip"]):
        return None, "mailing ZIP code isn't 5 digits"
    if out.get("mail_address1") and not (out.get("mail_city") and out.get("mail_state") and out.get("mail_zip")):
        return None, "mailing address needs a city, state and ZIP code"
    if out.get("phone") and not phone_ok(out["phone"]):
        return None, "phone number isn't a 10-digit number"
    if out.get("sex") and out["sex"] not in ("Male", "Female"):
        return None, "sex must be Male or Female"
    if out.get("replacement") and out["replacement"] not in ("Yes", "No"):
        return None, "replacement must be Yes or No"
    if out.get("rabies_expiration"):
        try:
            datetime.strptime(out["rabies_expiration"], "%Y-%m-%d")
        except ValueError:
            return None, "rabies expiration isn't a date"
    scan = s(note.get("scan"))
    if scan and not (SCAN_NAME_RE.match(scan) and scan.startswith("scan-" + app_id + "-")):
        return None, "bad scan file name"
    paper, why = check_paper_name(note, app_id)
    if why:
        return None, why
    return {"kind": "finish", "application_id": app_id, "fields": out, "scan": scan, "paper_scan": paper}, None


def check_paper_name(note, app_id):
    """The optional paper_scan file name in a note: (name or "", None) or (None, reason)."""
    paper = s(note.get("paper_scan"))
    if paper and not (PAPER_NAME_RE.match(paper) and paper.startswith("paper-" + app_id + "-")):
        return None, "bad paper application file name"
    return paper, None


def add_register_row(token, headers, values):
    """Add one row at the top of the DogLicenses table (where Make adds website applications)."""
    if DRY_RUN:
        print(f"   [dry run] would add register row {values.get('application_id')}")
        return True
    row = [values.get(h, "") for h in headers]
    r = xl("POST", REGISTER_URL + f"/workbook/tables/{TABLE}/rows/add", token, json={"index": 0, "values": [row]})
    if not r.ok:
        print(f"   ! could not add register row ({r.status_code})")
    return r.ok


def post_counter_notice(values):
    """Ask Make to post a counter license to the Teams Licenses chat. Never stops the run."""
    if DRY_RUN:
        print(f"   [dry run] would post {values['application_id']} to the Licenses chat")
        return False
    body = {"form_type": "dog_counter_notice", "source": "Clerk Hub"}
    for k in ("application_id", "owner_first", "owner_last", "phone", "pet_name", "license_year",
              "tag_number", "payment_type", "total_due", "tag_delivery"):
        v = values.get(k, "")
        body[k] = v.lstrip("'") if isinstance(v, str) else v
    try:
        r = requests.post(MAKE_HOOK, json=body, timeout=30)
        ok = r.status_code < 400
    except requests.RequestException:
        ok = False
    if not ok:
        print(f" - {values['application_id']}: couldn't post to the Licenses chat (the license itself is saved)")
    return ok


def quick_issue(token, headers, rows, req, item, note):
    """Create the register row for a tag handed over at the counter. The certificate waits for Finish."""
    app_id, tag, year = req["application_id"], req["tag"], req["year"]
    if any(s(x.get("application_id")) == app_id for x in rows):
        return file_request(token, item, note, "not changed: already in the register")
    day = today_iso()
    notes = [f"Quick issue at the counter in Clerk Hub {day}; rabies vaccination checked. "
             "Finish the application (address, dog, vaccine) to make the certificate."]
    # The tag is already in the owner's hands. If an application that isn't issued yet holds the
    # same number, that one gets a new tag on this run; if an issued license holds it, flag both.
    for other in rows:
        if (s(other.get("status")).lower() == "void" or tag_int(other.get("license_year")) != year
                or tag_int(other.get("tag_number")) != int(tag)):
            continue
        other_id = s(other.get("application_id"))
        if s(other.get("status")).lower() == "received":
            line = f"Tag {tag} went to counter sale {app_id}; a new tag is assigned on this run."
            upd = {"tag_number": "", "clerk_notes": (s(other.get("clerk_notes")) + " " + line).strip()}
            if write_cells(token, headers, other_id, upd):
                other.update(upd)
                print(f" - {other_id}: tag {tag} given up for a counter sale")
                continue
        notes.append(f"Tag {tag} is also on {other_id}: check which tag each owner has.")
        print(f" - {app_id}: tag {tag} is also on {other_id}")
    fee = FEES["fixed" if req["fixed"] == "Yes" else "intact"]
    late = FEES["late"] if req["late"] else 0
    phone = tidy_phone(req["phone"])
    values = {
        "application_id": app_id, "submitted": req["submitted"], "source": QUICK_SOURCE, "status": "Issued",
        "license_year": str(year), "tag_number": tag, "issued_date": day, "effective_date": day,
        "end_date": f"{year}-12-31", "payment_status": "Paid", "payment_type": PAY_METHODS[req["method"]],
        "payment_date": day, "check_number": ("'" + req["check"]) if req["check"] else "",
        "license_fee": fee, "late_fee": late, "total_due": fee + late, "replacement": "No",
        "license_type": "Single", "owner_first": req["owner_first"], "owner_last": req["owner_last"],
        "phone": ("'" + phone) if phone.isdigit() else phone, "pet_name": req["pet_name"], "species": "Dog",
        "spayed_neutered": req["fixed"], "confirmation_sent": "Skipped (issued right away)",
        "clerk_notes": " ".join(notes), "tag_delivery": "Counter",
        "tag_given": f"{HANDED_OVER['Counter']} {day}",
    }
    if req.get("mail"):
        values.update(req["mail"])
        values["mail_zip"] = "'" + req["mail"]["mail_zip"]      # keep leading zeros as text
    at = note_stamp(item)
    values.update({"paid_at": at, "issued_at": at, "tag_given_at": at})
    if add_register_row(token, headers, values):
        row = dict(values)
        row["check_number"], row["phone"] = req["check"], phone
        if req.get("mail"):
            row["mail_zip"] = req["mail"]["mail_zip"]
        rows.append(row)
        print(f" - {app_id}: quick issue, tag {tag}")
        post_counter_notice(values)
        file_request(token, item, note, f"done: tag {tag} recorded; finish the application for the certificate")
    else:
        print(f" - {app_id}: quick issue could not be written; trying again next run")


RENUMBERED = []      # (new number, old number, owner) this run, for the Clerk's alert


def free_dog_id(old, rows):
    """Same date as old, two digits nobody in the register has (three once a day has all 100)."""
    taken = {s(r.get("application_id")) for r in rows}
    head = old[:13]                                   # "DOG-YYYYMMDD-"
    free = [head + f"{n:02d}" for n in range(100) if head + f"{n:02d}" not in taken]
    if not free:
        free = [head + str(n) for n in range(100, 1000) if head + str(n) not in taken]
    return free[int.from_bytes(os.urandom(2), "big") % len(free)]


def rename_dog_files(token, row, old, new):
    """Rabies photo and drawn signature Make saved as "<old> - <owner last> - ...": give the
       renumbered application's own files its new number, so they link to the right row."""
    owner = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ._-]+", "", s(row.get("owner_last")))).strip()[:60] or "dog"
    pet = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ._-]+", "", s(row.get("pet_name")))).strip()[:60] or "dog"
    year = s(row.get("license_year"))
    if not year or DRY_RUN:
        return
    auth = {"Authorization": f"Bearer {token}"}
    try:
        g = requests.get(item_url(FOLDER, RABIES_FOLDER, year) + "/children?$select=id,name&$top=999", headers=auth, timeout=60)
    except requests.RequestException:
        return
    if not g.ok:
        return
    mine = (f"{old} - {owner} - {pet}.", f"{old} - {owner} - signature.png")
    for f in g.json().get("value", []):
        name = s(f.get("name"))
        if name.startswith(mine[0]) or name == mine[1]:
            to = new + name[len(old):]
            r = requests.patch(f"{GRAPH}/drives/{DRIVE_ID}/items/{f['id']}", headers=auth, json={"name": to}, timeout=60)
            print(f"   {'renamed' if r.ok else '! could not rename'} {name} -> {to}")


def renumber_duplicates(token, headers, rows):
    """With two-digit numbers, two website applications on the same day can draw the same one.
       The register lists the newest first: every newer row with a number an older row already
       has gets a free number before its confirmation email goes out (which then shows it)."""
    count = {}
    for r in rows:
        k = s(r.get("application_id"))
        if APP_ID_RE.match(k):
            count[k] = count.get(k, 0) + 1
    for r in rows:                                    # newest first, the way the sheet lists them
        app_id = s(r.get("application_id"))
        if count.get(app_id, 0) < 2:
            continue
        count[app_id] -= 1                            # the oldest one keeps the number
        if s(r.get("confirmation_sent")):
            print(f"   ! {app_id}: on two applications, and this one's confirmation already went out; left as is")
            continue
        new = free_dog_id(app_id, rows)
        # current_sheet_row finds the topmost row with this number, which is this one
        if write_cells(token, headers, app_id, {"application_id": new}):
            rename_dog_files(token, r, app_id, new)
            r["application_id"], r["_renumbered_from"] = new, app_id
            RENUMBERED.append((new, app_id, s(r.get("owner_last"))))
            print(f" - {app_id}: renumbered {new} (another application already had {app_id})")


def link_rabies_files(token, headers, rows):
    """Fill rabies_cert_file for website applications whose certificate photo Make saved in
       Rabies Certificates/<year> ("<application> - <owner> - <dog>.<ext>"). One folder list per
       license year, only for this year's and next year's rows that still have no link."""
    if "rabies_cert_file" not in headers or DRY_RUN:
        return 0
    this_year = int(today_iso()[:4])
    want = {}
    for r in rows:
        app_id = s(r.get("application_id"))
        year = s(r.get("license_year"))
        if (app_id.startswith("DOG-") and not s(r.get("rabies_cert_file")) and s(r.get("status")).lower() != "void"
                and year in (str(this_year), str(this_year + 1))):
            want.setdefault(year, []).append(r)
    found = 0
    for year, wanted in want.items():
        try:
            g = requests.get(item_url(FOLDER, RABIES_FOLDER, year) + "/children?$select=name,webUrl&$top=999",
                             headers={"Authorization": f"Bearer {token}"}, timeout=60)
        except requests.RequestException:
            continue
        if not g.ok:
            continue
        files = [(s(f.get("name")), s(f.get("webUrl"))) for f in g.json().get("value", [])]
        for r in wanted:
            app_id = s(r.get("application_id"))
            link = next((u for n, u in files if n.startswith(app_id + " - ")
                         and not n.lower().endswith(" - signature.png") and u.startswith("https://")), "")
            if link and write_cells(token, headers, app_id, {"rabies_cert_file": link}):
                r["rabies_cert_file"] = link
                found += 1
                print(f" - {app_id}: rabies certificate linked")
    return found


def move_scan(token, scan, year, filename, folder=RABIES_FOLDER):
    """Move a file the hub uploaded (a rabies scan, or a paper application scan with folder=PAPER_FOLDER)
    into <folder>/<year>. Returns its link or None."""
    if DRY_RUN:
        print(f"   [dry run] would move {scan} to {folder}/{year}")
        return "(dry run)"
    auth = {"Authorization": f"Bearer {token}"}
    src = requests.get(item_url(FOLDER, REQUESTS_FOLDER, scan), headers=auth, timeout=60)
    if not src.ok:
        # moved on an earlier run whose register write failed?
        done = requests.get(item_url(FOLDER, folder, str(year), filename), headers=auth, timeout=60)
        if done.ok:
            return done.json().get("webUrl")
        print(f"   ! scan {scan} not found ({src.status_code})")
        return None
    dest = requests.get(item_url(FOLDER, folder, str(year)), headers=auth, timeout=60)
    if dest.status_code == 404:
        parent = requests.get(item_url(FOLDER, folder), headers=auth, timeout=60)
        if parent.status_code == 404:        # first paper scan: make the folder beside Rabies Certificates
            base = requests.get(item_url(FOLDER), headers=auth, timeout=60)
            if not base.ok:
                return None
            parent = requests.post(f"{GRAPH}/drives/{DRIVE_ID}/items/{base.json()['id']}/children",
                                   headers={**auth, "Content-Type": "application/json"},
                                   json={"name": folder, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"},
                                   timeout=60)
        if not parent.ok:
            return None
        dest = requests.post(f"{GRAPH}/drives/{DRIVE_ID}/items/{parent.json()['id']}/children",
                             headers={**auth, "Content-Type": "application/json"},
                             json={"name": str(year), "folder": {}, "@microsoft.graph.conflictBehavior": "fail"},
                             timeout=60)
    if not dest.ok:
        print(f"   ! {folder}/{year} not available ({dest.status_code})")
        return None
    r = requests.patch(f"{GRAPH}/drives/{DRIVE_ID}/items/{src.json()['id']}?@microsoft.graph.conflictBehavior=rename",
                       headers={**auth, "Content-Type": "application/json"},
                       json={"parentReference": {"id": dest.json()["id"]}, "name": filename}, timeout=60)
    if not r.ok:
        print(f"   ! could not move scan ({r.status_code})")
        return None
    return r.json().get("webUrl")


def apply_finish(token, headers, row, req, item, note):
    """Add the rest of a quick-issue application; the certificate is made later in this run."""
    app_id = req["application_id"]
    if s(row.get("source")) != QUICK_SOURCE:
        return file_request(token, item, note, "not changed: this application isn't waiting to be finished")
    merged = {k: s(row.get(k)).lstrip("'") for k in FINISH_FIELDS}
    merged.update({k: v for k, v in req["fields"].items() if v or k in ("email", "address2", "chip_number",
                                                                          "vaccine_serial", "comments", *MAIL_FIELDS)})
    missing = [k for k in FINISH_REQUIRED if not merged.get(k)]
    if missing:
        return file_request(token, item, note, "refused: still missing " + ", ".join(missing))
    # The rabies certificate scan is optional (Luke, Dec 21, 2026): the owner certifies the dog is vaccinated,
    # and the Clerk checks the vaccination before issuing. A scan sent with Finish is still filed.
    if merged.get("phone"):
        merged["phone"] = tidy_phone(merged["phone"])
    updates = {k: merged[k] for k in FINISH_FIELDS if merged[k] != s(row.get(k)).lstrip("'")}
    updates = only_known(headers, updates)
    for k in ("phone", "zip", "chip_number", "mail_zip"):
        if k in updates and updates[k].isdigit():
            updates[k] = "'" + updates[k]        # keep leading zeros / long numbers as text
    if req["scan"]:
        ext = req["scan"].rsplit(".", 1)[1]
        name = safe_filename(f"{app_id} - {merged['owner_last']} - {merged['pet_name']}") + "." + ext
        link = move_scan(token, req["scan"], s(row.get("license_year")) or "unknown", name)
        if not link:
            print(f" - {app_id}: finish waiting, the rabies scan couldn't be moved; trying again next run")
            return
        updates["rabies_cert_file"] = link
    if req.get("paper_scan"):
        link = move_paper(token, req["paper_scan"], row, merged)
        if not link:
            print(f" - {app_id}: finish waiting, the paper application scan couldn't be moved; trying again next run")
            return
        updates["paper_application_file"] = link
        updates = only_known(headers, updates)
    line = f"Application finished in Clerk Hub {today_iso()}."
    updates["source"] = "Counter"
    updates["clerk_notes"] = (s(row.get("clerk_notes")) + " " + line).strip()
    if write_cells(token, headers, app_id, updates):
        row.update({k: (v.lstrip("'") if isinstance(v, str) else v) for k, v in updates.items()})
        print(f" - {app_id}: finished from the Clerk Hub")
        file_request(token, item, note, "done: finished; certificate on this run")
    else:
        print(f" - {app_id}: finish could not be written; trying again next run")


def move_paper(token, paper, row, names=None):
    """Move a paper application scan into Dog Paper Applications/<license year>. Returns its link or None."""
    names = names or row
    ext = paper.rsplit(".", 1)[1]
    parts = [s(row.get("application_id")), s(names.get("owner_last")).lstrip("'"), s(names.get("pet_name")).lstrip("'"), "Paper application"]
    name = safe_filename(" - ".join(p for p in parts if p)) + "." + ext
    return move_scan(token, paper, s(row.get("license_year")) or "unknown", name, folder=PAPER_FOLDER)


def apply_paper_scan(token, headers, row, req, item, note):
    """File the scan of a signed paper application (any application that isn't Void)."""
    app_id = req["application_id"]
    link = move_paper(token, req["paper_scan"], row)
    if not link:
        print(f" - {app_id}: paper application scan couldn't be moved; trying again next run")
        return
    line = f"Paper application scan added in Clerk Hub {today_iso()}."
    updates = only_known(headers, {"paper_application_file": link,
                                   "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip()})
    if write_cells(token, headers, app_id, updates):
        row.update(updates)
        print(f" - {app_id}: paper application scan filed from the Clerk Hub")
        file_request(token, item, note, "done: paper application scan filed")
    else:
        print(f" - {app_id}: paper application scan link could not be written; trying again next run")


def file_request(token, item, note, result):
    """Save the note with its result in Processed, then remove it from the waiting folder."""
    if DRY_RUN:
        print(f"   [dry run] would file {item['name']}: {result}")
        return
    body = dict(note) if isinstance(note, dict) else {"raw": str(note)[:500]}
    body["result"] = result
    body["processed"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    url = item_url(FOLDER, REQUESTS_FOLDER, PROCESSED_FOLDER, item["name"]) + "/content"
    r = requests.put(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                     data=json.dumps(body, indent=1).encode("utf-8"), timeout=60)
    if not r.ok:
        print(f"   ! could not file {item['name']} ({r.status_code}); left in place")
        return
    requests.delete(f"{GRAPH}/drives/{DRIVE_ID}/items/{item['id']}",
                    headers={"Authorization": f"Bearer {token}"}, timeout=60)


def apply_other(token, headers, row, req, item, note):
    """tag-given, set-delivery and reissue notes from the Clerk Hub."""
    app_id, kind, status = req["application_id"], req["kind"], s(row.get("status")).lower()
    if kind == "tag-given":
        if status != "issued":
            return file_request(token, item, note, "refused: the license isn't issued yet")
        if s(row.get("tag_given")):
            return file_request(token, item, note, "not changed: already recorded as " + s(row.get("tag_given")))
        updates = {"tag_given": f"{HANDED_OVER[req['how']]} {req['day'].isoformat()}"}
        msg = "done: " + updates["tag_given"]
        # the time the Clerk pressed the button; if they recorded an earlier day, that day with no time
        at = note_stamp(item)
        updates["tag_given_at"] = at if at[:10] == req["day"].isoformat() else req["day"].isoformat()
    elif kind == "set-delivery":
        updates = {"tag_delivery": req["choice"]}
        msg = "done: tag choice " + req["choice"]
    elif kind == "not-received":
        if status != "received" or s(row.get("payment_status")).lower() == "paid":
            return file_request(token, item, note, "refused: the application is already paid or issued")
        if s(row.get("payment_status")) == NOT_RECEIVED:
            return file_request(token, item, note, "not changed: already marked not received")
        line = f"{NOT_RECEIVED_NOTE} {today_iso()}."
        updates = {"payment_status": NOT_RECEIVED, "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip()}
        msg = "done: marked not received; reminder due " + (date.fromisoformat(today_iso()) + timedelta(days=PAYMENT_REMINDER_DAYS)).isoformat()
    elif kind == "not-received-undo":
        if s(row.get("payment_status")) != NOT_RECEIVED:
            return file_request(token, item, note, "not changed: not marked not received")
        line = f"Payment reminder cancelled from Clerk Hub {today_iso()}."
        updates = {"payment_status": "Pending", "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip()}
        msg = "done: reminder cancelled"
    else:  # reissue
        if status != "issued" or not s(row.get("license_cert_sent")):
            return file_request(token, item, note, "refused: no certificate has been sent yet")
        line = f"Certificate re-sent from Clerk Hub {today_iso()}."
        updates = {"license_cert_sent": "", "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip()}
        msg = "done: certificate will be re-sent"
    updates = only_known(headers, updates)
    if write_cells(token, headers, app_id, updates):
        row.update(updates)
        if kind == "reissue":
            row["_reissue"] = True
        print(f" - {app_id}: {kind} from the Clerk Hub")
        file_request(token, item, note, msg)
    else:
        print(f" - {app_id}: hub {kind} could not be written; trying again next run")


def process_requests(token, headers, rows):
    """Apply the Clerk Hub's mark-paid notes to the register. Returns how many rows were marked Paid."""
    join_hub_pieces(token)
    try:
        items = list_requests(token)
    except requests.RequestException as e:
        print(f" - hub requests: could not list ({type(e).__name__}); trying again next run")
        return 0
    marked = 0
    for item in items:
        try:
            r = requests.get(f"{GRAPH}/drives/{DRIVE_ID}/items/{item['id']}/content",
                             headers={"Authorization": f"Bearer {token}"}, timeout=60)
            r.raise_for_status()
        except requests.RequestException as e:
            print(f" - {item['name']}: could not read ({type(e).__name__}); trying again next run")
            continue
        try:
            note = json.loads(r.content.decode("utf-8-sig"))
        except ValueError:
            print(f" - {item['name']}: refused (not readable)")
            file_request(token, item, {"raw": r.content[:500].decode("utf-8", "replace")}, "refused: not readable")
            continue
        req, why = check_request(note)
        if not req:
            print(f" - {item['name']}: refused ({why})")
            file_request(token, item, note, "refused: " + why)
            continue
        app_id = req["application_id"]
        if req["kind"] == "quick-issue":
            quick_issue(token, headers, rows, req, item, note)
            continue
        row = next((x for x in rows if s(x.get("application_id")) == app_id
                    and s(x.get("imported_from")).lower() != "ascent"), None)
        if row is None:
            print(f" - {app_id}: hub request refused (not in the register)")
            file_request(token, item, note, "refused: not in the register")
            continue
        status = s(row.get("status")).lower()
        if status == "void":
            print(f" - {app_id}: hub request ignored (void)")
            file_request(token, item, note, "not changed: the application is Void")
            continue
        if req["kind"] == "finish":
            apply_finish(token, headers, row, req, item, note)
            continue
        if req["kind"] == "remake":
            apply_remake(token, headers, row, item, note)
            continue
        if req["kind"] == "paper-scan":
            apply_paper_scan(token, headers, row, req, item, note)
            continue
        if req["kind"] != "mark-paid":
            apply_other(token, headers, row, req, item, note)
            continue
        if s(row.get("payment_status")).lower() == "paid":
            print(f" - {app_id}: hub request ignored (already Paid)")
            file_request(token, item, note, "not changed: already Paid")
            continue
        how = PAY_METHODS[req["method"]] + (f" #{req['check']}" if req["check"] else "")
        line = f"Marked paid in Clerk Hub {today_iso()} ({how}); rabies vaccination checked."
        updates = {
            "payment_status": "Paid",
            "payment_type": PAY_METHODS[req["method"]],
            "payment_date": req["day"].isoformat(),
            "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip(),
            "paid_at": note_stamp(item),
        }
        if req["check"]:
            updates["check_number"] = "'" + req["check"]
        updates = only_known(headers, updates)
        if write_cells(token, headers, app_id, updates):
            row.update(updates)
            if req["check"]:
                row["check_number"] = req["check"]
            marked += 1
            print(f" - {app_id}: marked Paid from the Clerk Hub")
            file_request(token, item, note, "done: marked Paid")
        else:
            print(f" - {app_id}: hub request could not be written; trying again next run")
    return marked


def upload_pdf(token, year, filename, data):
    if DRY_RUN:
        return "(dry run)"
    url = item_url(FOLDER, CERT_FOLDER, str(year), filename) + "/content"
    r = requests.put(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/pdf"},
                     data=data, timeout=120)
    r.raise_for_status()
    return r.json().get("webUrl", "")


def send_mail(token, to_addr, subject, html, attachment=None):
    if DRY_RUN:
        return True
    msg = {
        "subject": subject,
        "body": {"contentType": "HTML", "content": html},
        "toRecipients": [{"emailAddress": {"address": to_addr}}],
        "replyTo": [{"emailAddress": {"address": CLERK_EMAIL}}],
    }
    if attachment:
        name, data = attachment
        msg["attachments"] = [{
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": name, "contentType": "application/pdf",
            "contentBytes": base64.b64encode(data).decode("ascii"),
        }]
    r = requests.post(f"{GRAPH}/users/{SEND_FROM}/sendMail",
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                      json={"message": msg, "saveToSentItems": True}, timeout=60)
    if r.status_code == 202:
        return True
    print(f"   ! send failed ({r.status_code})")
    return False


# ── Email HTML ────────────────────────────────────────────────────────
def detail_rows(pairs):
    trs = "".join(
        f'<tr><td style="padding:6px 14px 6px 0;vertical-align:top;font-weight:600;color:#555;font-size:13px;white-space:nowrap;">{escape(k)}</td>'
        f'<td style="padding:6px 0;vertical-align:top;color:#222;font-size:14px;">{escape(v)}</td></tr>'
        for k, v in pairs if v)
    return f'<table style="border-collapse:collapse;margin:18px 0;width:100%;">{trs}</table>'


def wrap(headline, body_html):
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#f5f5f5;font-family:Helvetica,Arial,sans-serif;">'
        '<div style="max-width:640px;margin:0 auto;background:#fff;">'
        '<div style="background:#193C3C;padding:18px 26px;">'
        '<div style="color:#A59664;font-size:11px;letter-spacing:1.4px;text-transform:uppercase;font-weight:700;">Town of Winchester, Wisconsin</div>'
        '<div style="color:#fff;font-size:16px;margin-top:2px;">Dog Licensing</div></div>'
        f'<div style="padding:28px 26px;"><h1 style="margin:0 0 14px 0;color:#193C3C;font-size:22px;line-height:1.25;">{escape(headline)}</h1>'
        f'<div style="color:#222;font-size:15px;line-height:1.55;">{body_html}</div></div>'
        '<div style="background:#F5F2EC;padding:16px 26px;color:#6b5f3e;font-size:11px;line-height:1.55;text-align:center;">'
        f'Town of Winchester &middot; {escape(TOWN_ADDR)}<br>{escape(CLERK_PHONE)} &middot; '
        f'<a href="mailto:{CLERK_EMAIL}" style="color:#00505A;">{CLERK_EMAIL}</a></div>'
        '</div></body></html>')


def button(href, label):
    return (f'<p style="margin:18px 0;"><a href="{escape(href)}" style="display:inline-block;background:#00505A;color:#fff;'
            f'text-decoration:none;padding:12px 22px;border-radius:6px;font-weight:600;">{escape(label)}</a></p>')


def address_lines(r, prefix=""):
    """[street, unit, 'City, ST 12345'] for the home address, or the mailing one with prefix 'mail_'."""
    g = lambda k: s(r.get(prefix + k)).lstrip("'")
    city = ", ".join(x for x in [g("city"), " ".join(x for x in [g("state"), g("zip")] if x)] if x)
    return [x for x in [g("address1"), g("address2"), city] if x]


def has_mailing(r):
    """True when the owner gave a separate mailing address (street and city both filled in)."""
    return bool(s(r.get("mail_address1")) and s(r.get("mail_city")))


def mailing_address(r):
    """Where to mail the tag: the separate mailing address if there is one, otherwise the home address."""
    return ", ".join(address_lines(r, "mail_" if has_mailing(r) else ""))


def delivery_text(r):
    """How the owner gets the tag, in plain words ('' if they haven't said)."""
    choice = s(r.get("tag_delivery"))
    if choice == "Mail":
        return "Mailed to " + mailing_address(r)
    if choice == "Pick up":
        return "Pick up at Town Hall, " + TOWN_ADDR
    if choice == "Counter":
        return "Handed over at the counter"
    return ""


def confirmation_email(r):
    pending = s(r.get("payment_status")).lower() != "paid"
    late = (as_float(r.get("late_fee")) or 0) > 0
    pay = PAY_LINKS.get((s(r.get("spayed_neutered")) or "No", late), "")
    body = (f'<p>Hello {escape(s(r.get("owner_first")))}, your dog license application for '
            f'<strong>{escape(s(r.get("pet_name")))}</strong> has been received and will be reviewed shortly.</p>')
    if s(r.get("_renumbered_from")):
        body += (f'<p>Your application number is <strong>{escape(s(r.get("application_id")))}</strong>. The website showed '
                 f'{escape(s(r.get("_renumbered_from")))}, which another application received the same day already had.</p>')
    body += detail_rows([
        ("Application number", s(r.get("application_id"))),
        ("License year", s(r.get("license_year"))),
        ("Tag number", s(r.get("tag_number"))),
        ("Dog", " / ".join(x for x in [s(r.get("pet_name")), s(r.get("breed")), s(r.get("color"))] if x)),
        ("Mailing address", mailing_address(r) if has_mailing(r) else ""),
        ("Total due", money(r.get("total_due"))),
        ("Payment", "Received" if not pending else "Not yet reviewed"),
        ("Getting your tag", delivery_text(r)),
    ])
    chose = s(r.get("payment_type")).split(" (")[0]          # "How will you pay?" on the website form (Dec 19, 2026)
    if pending and chose in ("Mail", "Drop off"):
        body += (f"<p>You chose to {'mail' if chose == 'Mail' else 'drop off'} the {escape(money(r.get('total_due')))} in fees, "
                 f"cash or a check payable to the Town of Winchester, {'to' if chose == 'Mail' else 'at'} the Town Clerk's office, "
                 f"{escape(TOWN_ADDR)}. Please include your application number.</p>")
    elif pending and pay:
        body += "<p>If you haven't paid yet, you can pay online now:</p>" + button(pay, f"Pay {money(r.get('total_due'))} with QuickBooks")
    body += ("<p>Once payment is received and your dog's rabies vaccination is verified, the Town Clerk will issue the tag. "
             "You'll receive your license certificate confirmation via email.</p>"
             f"<p>For any questions, please call {escape(CLERK_PHONE)} or reply to this email.</p>")
    return wrap("Application received", body)


def certificate_email(r, reissue=False):
    body = (f'<p>Hello {escape(s(r.get("owner_first")))}, the {escape(s(r.get("license_year")))} dog license for '
            f'<strong>{escape(s(r.get("pet_name")))}</strong> has been issued. Your certificate is attached.</p>')
    if reissue:
        body += "<p>This updated certificate replaces the one we sent earlier.</p>"
    body += detail_rows([
        ("Tag number", s(r.get("tag_number"))),
        ("Valid through", fmt_date(r.get("end_date")) or f"December 31, {s(r.get('license_year'))}"),
        ("Rabies vaccination expires", fmt_date(r.get("rabies_expiration"))),
    ])
    choice, given = s(r.get("tag_delivery")), s(r.get("tag_given"))
    if given:
        tag = ""
    elif choice == "Mail":
        tag = f"<p>We'll mail your tag to {escape(mailing_address(r))}. If that address isn't right, please call {escape(CLERK_PHONE)}.</p>"
    elif choice == "Pick up":
        tag = (f"<p>Your tag is ready to pick up at Town Hall, {escape(TOWN_ADDR)}. "
               f"Please call {escape(CLERK_PHONE)} if you'd like to arrange a time or have it mailed instead.</p>")
    elif choice == "Counter":
        tag = ""
    else:
        tag = (f"<p>If you didn't pick up the tag in person, call the Town Clerk at {escape(CLERK_PHONE)} "
               "to make arrangements or to have it mailed to you.</p>")
    body += "<p>Keep the tag on your dog's collar.</p>" + tag
    body += f"<p>For any questions, please call {escape(CLERK_PHONE)} or reply to this email.</p>"
    return wrap("Your dog license", body)


SIGNATURE = {"png": None, "name": ""}


def load_signature(token):
    """Fetch the clerk's signature image and printed name from SharePoint (once per run)."""
    auth = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.get(item_url(FOLDER, CERT_FOLDER, SIGNATURE_FILE) + "/content", headers=auth, timeout=60)
        if r.ok and r.content[:8] == b"\x89PNG\r\n\x1a\n":
            SIGNATURE["png"] = r.content
        r = requests.get(item_url(FOLDER, CERT_FOLDER, CLERK_NAME_FILE) + "/content", headers=auth, timeout=60)
        if r.ok:
            SIGNATURE["name"] = r.content.decode("utf-8-sig", "replace").strip().splitlines()[0][:60] if r.content.strip() else ""
    except requests.RequestException:
        pass
    print("Signature: " + ("image found" if SIGNATURE["png"] else "no image") + (", name set" if SIGNATURE["name"] else ", no name"))


def as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ── PDF certificate ───────────────────────────────────────────────────
# Double-window #10 envelope (Luke, Dec 28, 2026). Every dog certificate is laid out so the page
# folds in thirds (bottom third up, top third down)
# and goes in the Town's double-window #10 envelope (4 1/8 x 9 1/2 in): the Town's return address
# shows through the upper window and the owner's address through the lower one.
# Window sizes are the ones in the mockup Luke approved on Dec 28 ("looks pretty close"), as
# (left, top, width, height) in inches on the envelope. Change them here if his envelopes differ.
FOLD_IN = 11 / 3                        # each third of a letter page, in inches
ENVELOPE_H = 4.125
UPPER_WINDOW = (0.5, 0.5, 3.5, 0.875)
LOWER_WINDOW = (0.875, ENVELOPE_H - 0.5 - 1.125, 4.5, 1.125)
PAGE_SHIFT_X = (9.5 - 8.5) / 2          # the folded page sits in the middle, left to right
PAGE_DROP_Y = ENVELOPE_H - FOLD_IN      # and rests on the bottom of the envelope
SLIDE_IN = 0.5                          # the page can slide this far either way, so text keeps clear
# Moves from Luke's test print in his envelopes (Dec 30, 2026): "the winchester header/logo need to
# be down about 3/4 inch and the to: address needs to be shifted left about 1/2 inch".
# Added to where the parts printed before; change these if a later test print is still off.
HEADER_DOWN_IN = 0.5                    # return address and logo, down (was 0.75; Luke Dec 30: "1/4 inch higher")
TO_LEFT_IN = 0.5                        # owner's address, left


def window_on_page(win):
    """(left, top, width, height) of an envelope window, in inches on the page."""
    l, t, w, h = win
    return l - PAGE_SHIFT_X, t - PAGE_DROP_Y, w, h


TO_LEADING = 13.5                       # points between the lines of the owner's address
TO_SIZE = 11
TO_MAX_WIDTH_IN = LOWER_WINDOW[2] - 2 * SLIDE_IN - 0.2   # widest the address block may be


def window_address_lines(r):
    """Owner's name and the address the tag is mailed to (mailing address if there is one)."""
    owner = " ".join(x for x in [s(r.get("owner_first")), s(r.get("owner_last"))] if x)
    return [x for x in [owner] + address_lines(r, "mail_" if has_mailing(r) else "") if x]   # 4 lines at most


PAPER_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms", "operator")


def _electrolize():
    """Register the Electrolize font from forms/operator (as paper_forms.py does); Helvetica-Bold if missing."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "Electrolize" in pdfmetrics.getRegisteredFontNames():
        return "Electrolize"
    for ext in (".ttf", ".bin"):
        path = os.path.join(PAPER_ASSETS, "Electrolize-Regular" + ext)
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("Electrolize", path))
                return "Electrolize"
            except Exception:
                break
    return "Helvetica-Bold"


def window_header(c, r, yr):
    """Top third of a mailed certificate: return address in the upper window, the title and tag
    number on the right (the paper forms' colors and fonts), the owner's address in the lower window."""
    from reportlab.lib.colors import HexColor, white, black
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase.pdfmetrics import stringWidth
    TEAL, GOLD, LINE, SUB = HexColor("#193C3C"), HexColor("#7F7245"), HexColor("#7F8F8F"), HexColor("#4D5C5C")
    W, H = LETTER
    font = _electrolize()

    # Return address, centred in the upper window: logo, then three short lines
    ul, ut, uw, uh = window_on_page(UPPER_WINDOW)
    logo = os.path.join(PAPER_ASSETS, "winchester-logo.png")
    lh_in = 0.5
    lw_in = lh_in * 460 / 304 if os.path.exists(logo) else 0
    ret = [("Helvetica-Bold", GOLD, "TOWN OF WINCHESTER"), ("Helvetica", SUB, "7228 County Hwy W"),
           ("Helvetica", SUB, "Winchester, WI 54557")]
    tw = max(stringWidth(t, f, 8.5) for f, _, t in ret) / inch
    gap = 0.1 if lw_in else 0
    x = ul + (uw - (lw_in + gap + tw)) / 2
    y = max(0.28, ut + (uh - lh_in) / 2)            # top of the block, inches from the top of the page;
                                                    # most printers leave the outer 1/4 in blank
    y += HEADER_DOWN_IN                             # Luke's test print, Dec 30
    if lw_in:
        c.drawImage(ImageReader(logo), x * inch, H - (y + lh_in) * inch, lw_in * inch, lh_in * inch, mask="auto")
    for i, (f, col, t) in enumerate(ret):
        c.setFont(f, 8.5); c.setFillColor(col)
        c.drawString((x + lw_in + gap) * inch, H - (y + 0.14 + i * 0.165) * inch, t)
    RETURN_BOX.update(left=x, top=y, right=x + lw_in + gap + tw, bottom=y + lh_in)

    # Title and tag number on the right, where the envelope covers them
    bw, bh, M = 112, 50, 40
    bx, btop = W - M - bw, 0.6 * inch
    right = bx - 14
    c.setFont("Helvetica-Bold", 10); c.setFillColor(GOLD)
    c.drawRightString(right, H - btop - 16, "VILAS COUNTY, WISCONSIN")
    c.setFont(font, 21); c.setFillColor(TEAL)
    c.drawRightString(right, H - btop - 40, f"{yr} Dog License")
    c.setStrokeColor(LINE); c.setLineWidth(0.9); c.setFillColor(white)
    c.rect(bx, H - btop - bh, bw, bh, stroke=1, fill=1)
    c.setFont("Helvetica-Bold", 10); c.setFillColor(SUB)
    c.drawCentredString(bx + bw / 2, H - btop - 13, "TAG NUMBER")
    tag = s(r.get("tag_number"))
    c.setFont("Helvetica-Bold", 18 if len(tag) <= 4 else 15); c.setFillColor(TEAL)
    c.drawCentredString(bx + bw / 2, H - btop - 38, tag)
    c.setFont("Helvetica", 9); c.setFillColor(SUB)
    c.drawRightString(W - M, H - btop - bh - 16, f"{CLERK_PHONE}  ·  {CLERK_EMAIL}")

    # Owner's address: a left-aligned block, centred both ways in the lower window
    ll, lt, lw, lh = window_on_page(LOWER_WINDOW)
    lines = window_address_lines(r)
    size = TO_SIZE
    widest = max(stringWidth(t, "Helvetica", size) for t in lines) / inch
    if widest > TO_MAX_WIDTH_IN:                    # a long line makes the whole block a little smaller
        size = max(8, size * TO_MAX_WIDTH_IN / widest)
        widest = max(stringWidth(t, "Helvetica", size) for t in lines) / inch
    lead = TO_LEADING * size / TO_SIZE
    x = max(0.3, ll + (lw - widest) / 2 - TO_LEFT_IN)   # Luke's test print, Dec 30; never past the printable edge
    cap = 0.72 * size                               # Helvetica's capital height
    first = (lt + lh / 2) * inch + cap / 2 - (len(lines) - 1) * lead / 2
    c.setFont("Helvetica", size); c.setFillColor(black)
    for i, t in enumerate(lines):
        c.drawString(x * inch, H - first - i * lead, t)


RETURN_BOX = {}                         # where the return address landed (for tools/test_cert_window.py)


SIG_BOX_IN = 0.82                       # height of the signature picture's box
FOLD_MARK_IN = 0.075                    # fold marks in the side margins (Luke: 1/4 of the first 0.3 in)
LAYOUT = {}                             # where the last certificate's parts landed (for tools/test_cert_window.py)


def build_certificate(r):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas

    TD, TM, GOLD = (colors.HexColor(c) for c in ("#193C3C", "#00505A", "#A59664"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    W, H = LETTER
    yr = s(r.get("license_year"))
    c.setTitle(f"{yr} Dog License - Tag {s(r.get('tag_number'))}")
    c.setAuthor("Town of Winchester")
    # Every certificate uses the double-window layout, mailed or handed over (Luke, Dec 28, 2026:
    # "It looks more official")
    # Top third: return address, title and tag number, and the owner's address in the windows
    window_header(c, r, yr)
    # Fold marks in the side margins
    c.setStrokeColor(colors.HexColor("#BBBBBB"))
    c.setLineWidth(0.5)
    for k in (1, 2):
        fy = H - k * FOLD_IN * inch
        c.line(0, fy, FOLD_MARK_IN * inch, fy)
        c.line(W - FOLD_MARK_IN * inch, fy, W, fy)

    # Certificate panel (full border, no single-edge accent): the lower two thirds of the page
    x0, y0, w, h = 0.6 * inch, 0.35 * inch, W - 1.2 * inch, H - FOLD_IN * inch - 0.47 * inch
    c.setFillColor(colors.white)
    c.setStrokeColor(TD)
    c.setLineWidth(2)
    c.roundRect(x0, y0, w, h, 10, stroke=1, fill=0)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.75)
    c.roundRect(x0 + 6, y0 + 6, w - 12, h - 12, 7, stroke=1, fill=0)

    top = y0 + h - 0.32 * inch

    def block(x, ytop, title, pairs, colw):

        c.setFillColor(TM)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(x, ytop, title.upper())
        c.setStrokeColor(colors.HexColor("#D8D8D8"))
        c.setLineWidth(0.5)
        c.line(x, ytop - 5, x + colw, ytop - 5)
        yy = ytop - 22
        for k, v in pairs:
            if not v:
                continue
            c.setFillColor(colors.HexColor("#666666"))
            c.setFont("Helvetica", 8)
            c.drawString(x, yy, k)
            c.setFillColor(colors.HexColor("#222222"))
            c.setFont("Helvetica", 11)
            yy -= 1
            for line in wrap_text(v, 40 if colw < 3.4 * inch else 60):
                yy -= 13
                c.drawString(x, yy, line)
            yy -= 15
        side = "left" if x < x0 + w / 2 else "right"
        lowest[side] = min(lowest[side], yy + 15 - 3)
        return yy

    lowest = {"left": H, "right": H}               # lowest text drawn in each column

    colw = (w - 0.9 * inch) / 2
    ytop = top - 0.12 * inch
    owner = " ".join(x for x in [s(r.get("owner_first")), s(r.get("owner_last"))] if x)
    addr = "\n".join(x for x in [
        s(r.get("address1")), s(r.get("address2")),
        " ".join(x for x in [s(r.get("city")) + ("," if s(r.get("city")) else ""), s(r.get("state")), s(r.get("zip"))] if x),
    ] if x)
    if has_mailing(r):                             # street and unit on one line, to keep room above the signature
        ml = address_lines(r, "mail_")
        mail = "\n".join([", ".join(ml[:-1]), ml[-1]])
    else:
        mail = ""
    y1 = block(x0 + 0.35 * inch, ytop, "Owner", [("Name", owner), ("Address", addr), ("Mailing address", mail),
                                                  ("Phone", s(r.get("phone")))], colw)
    sexfix = s(r.get("sex"))
    if s(r.get("spayed_neutered")) == "Yes":
        sexfix += " (spayed)" if sexfix.lower() == "female" else " (neutered)"
    y2 = block(x0 + 0.55 * inch + colw, ytop, "Dog", [
        ("Name", s(r.get("pet_name"))), ("Breed", s(r.get("breed"))), ("Color", s(r.get("color"))),
        ("Sex", sexfix), ("Microchip", s(r.get("chip_number"))),
    ], colw)
    ytop2 = min(y1, y2) - 6
    block(x0 + 0.35 * inch, ytop2, "Rabies vaccination", [
        ("Expires", fmt_date(r.get("rabies_expiration"))), ("Veterinarian", s(r.get("veterinarian"))),
        ("Vaccine", " / ".join(x for x in [s(r.get("vaccine_mfr")), s(r.get("vaccine_serial"))] if x)),
    ], colw)
    fee_pairs = [("License fee", money(r.get("license_fee")))]
    if (as_float(r.get("late_fee")) or 0) > 0:
        fee_pairs.append(("Late fee", money(r.get("late_fee"))))
    fee_pairs += [("Total paid", money(r.get("total_due"))),
                  ("Issued", fmt_date(r.get("issued_date")) or fmt_date(date.today())),
                  ("Valid through", fmt_date(r.get("end_date")) or f"December 31, {yr}")]
    block(x0 + 0.55 * inch + colw, ytop2, "License", fee_pairs, colw)

    # Signature line (image and name from SharePoint, see load_signature)
    ay = y0 + 0.62 * inch                          # baseline of the bottom text line (application number, clerk title)
    sy = ay + 34                                   # signature line sits above the name and title
    sx1 = x0 + 0.35 * inch                         # starts where the left column starts
    sx2 = sx1 + 2.7 * inch                         # ends short of the border
    if SIGNATURE["png"]:
        try:
            from PIL import Image as PILImage
            from reportlab.lib.utils import ImageReader
            im = PILImage.open(io.BytesIO(SIGNATURE["png"])).convert("RGBA")
            bw, bh = (sx2 - sx1) - 12, SIG_BOX_IN * inch   # box above the line
            scale = min(bw / im.width, bh / im.height)
            iw, ih = im.width * scale, im.height * scale
            drop = 0.30 * ih                                   # about 30% of the signature sits below the line
            c.drawImage(ImageReader(im), (sx1 + sx2 - iw) / 2, sy - drop, width=iw, height=ih, mask="auto")  # centred on the line
        except Exception:
            pass
    c.setStrokeColor(TD)
    c.setLineWidth(0.75)
    c.line(sx1, sy, sx2, sy)
    c.setFillColor(colors.HexColor("#444444"))
    if SIGNATURE["name"]:
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(sx1, sy - 24, SIGNATURE["name"])
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(sx1, sy - 34, "Town Clerk, Town of Winchester")
    else:
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(sx1, ay, "Town Clerk, Town of Winchester")
    c.setFillColor(colors.HexColor("#666666"))
    c.setFont("Helvetica", 8)
    c.drawString(x0 + 0.55 * inch + colw, ay, f"Application {s(r.get('application_id'))}")  # right column

    LAYOUT.update(left_lowest=lowest["left"], right_lowest=lowest["right"],
                  signature_top=sy + 0.7 * SIG_BOX_IN * inch, application_top=ay + 8,
                  panel=(x0, y0, w, h))
    c.showPage()
    c.save()
    return buf.getvalue()


def wrap_text(text, width):
    lines = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for wd in words:
            if len(cur) + len(wd) + 1 > width and cur:
                lines.append(cur)
                cur = wd
            else:
                cur = (cur + " " + wd).strip()
        lines.append(cur)
    return lines or [""]


# ── Main ──────────────────────────────────────────────────────────────

# ── Payment reminders ("Payment not received" in the Clerk Hub) ──────
NOT_RECEIVED_NOTE = "Payment not received (marked in Clerk Hub)"
REMINDER_SENT_NOTE = "Payment reminder emailed"


def not_received_since(r):
    """The date the Clerk marked payment not received (latest mark), or None."""
    days = re.findall(re.escape(NOT_RECEIVED_NOTE) + r" (\d{4}-\d{2}-\d{2})", s(r.get("clerk_notes")))
    return date.fromisoformat(days[-1]) if days else None


def reminder_sent_after(r, since):
    days = re.findall(re.escape(REMINDER_SENT_NOTE) + r" (\d{4}-\d{2}-\d{2})", s(r.get("clerk_notes")))
    return any(date.fromisoformat(d) >= since for d in days)


def payment_reminder_email(r):
    late = (as_float(r.get("late_fee")) or 0) > 0
    pay = PAY_LINKS.get((s(r.get("spayed_neutered")) or "No", late), "")
    body = (f'<p>Hello {escape(s(r.get("owner_first")))}, thank you for applying to license '
            f'<strong>{escape(s(r.get("pet_name")))}</strong> for {escape(s(r.get("license_year")))}. '
            f'We haven\'t received the {escape(money(r.get("total_due")))} license fee yet, so the license '
            'hasn\'t been issued.</p>')
    body += detail_rows([
        ("Application number", s(r.get("application_id"))),
        ("License year", s(r.get("license_year"))),
        ("Dog", " / ".join(x for x in [s(r.get("pet_name")), s(r.get("breed")), s(r.get("color"))] if x)),
        ("Total due", money(r.get("total_due"))),
    ])
    if pay:
        body += "<p>You can pay online now:</p>" + button(pay, f"Pay {money(r.get('total_due'))} with QuickBooks")
    body += (f"<p>You can also pay by cash or check at Town Hall, {escape(TOWN_ADDR)}, or mail a check payable to "
             "the Town of Winchester. Please include your application number.</p>"
             "<p>If you've already paid, please reply to this email so we can look into it. "
             f"For any questions, call {escape(CLERK_PHONE)}.</p>")
    return wrap("We haven't received your payment", body)


def payment_reminders(token, headers, rows):
    """Email each applicant the Clerk marked 'not received', once, PAYMENT_REMINDER_DAYS later."""
    sent = 0
    today = date.fromisoformat(today_iso())
    for r in rows:
        app_id = s(r.get("application_id"))
        if not APP_ID_RE.match(app_id) or s(r.get("imported_from")).lower() == "ascent":
            continue
        if s(r.get("status")).lower() != "received" or s(r.get("payment_status")) != NOT_RECEIVED:
            continue
        since = not_received_since(r)
        if not since or today < since + timedelta(days=PAYMENT_REMINDER_DAYS) or reminder_sent_after(r, since):
            continue
        email = s(r.get("email"))
        if not EMAIL_RE.match(email):
            continue          # no email: the Clerk sees it in the hub and the morning email
        if send_mail(token, email, f"Payment needed for your dog license application ({app_id})", payment_reminder_email(r)):
            line = f"{REMINDER_SENT_NOTE} {today.isoformat()}."
            note = (s(r.get("clerk_notes")) + " " + line).strip()
            if write_cells(token, headers, app_id, {"clerk_notes": note}):
                r["clerk_notes"] = note
            sent += 1
            print(f" - {app_id}: payment reminder emailed")
    return sent


# ── "Waiting on you" emails ──────────────────────────────────────────
def chicago_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Chicago")).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def as_datetime(v):
    """A submitted/issued value from the register as a datetime (Central), or None."""
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    t = s(v)
    if re.fullmatch(r"\d{4,5}(\.\d+)?", t):                 # Excel serial number
        from datetime import timedelta
        return datetime(1899, 12, 30) + timedelta(days=float(t))
    for fmt in ("%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(t[:16], fmt)
        except ValueError:
            pass
    return None


def clerk_items(rows, stock, now):
    """What needs the Clerk, by the Clerk Hub's rules. Returns [(key, section, text)]."""
    items = []
    def ours(r):
        return APP_ID_RE.match(s(r.get("application_id"))) and s(r.get("imported_from")).lower() != "ascent"
    def who(r):
        owner = " ".join(x for x in [s(r.get("owner_first")), s(r.get("owner_last"))] if x)
        tag = s(r.get("tag_number")).lstrip("'")
        return f"{owner}, {s(r.get('pet_name')) or 'dog'}" + (f" (tag {tag})" if tag else "") + f" · {s(r.get('application_id'))}"
    used = {}
    for r in rows:
        if s(r.get("status")).lower() == "void":
            continue
        y, n = tag_int(r.get("license_year")), tag_int(r.get("tag_number"))
        if y in stock and n is not None and stock[y][0] <= n <= stock[y][1]:
            used.setdefault(y, set()).add(n)
    for r in sorted((r for r in rows if ours(r)), key=lambda r: as_datetime(r.get("submitted")) or datetime.max):
        status = s(r.get("status")).lower()
        if status == "void":
            continue
        app = s(r.get("application_id"))
        paid = s(r.get("payment_status")).lower() == "paid"
        sub = as_datetime(r.get("submitted"))
        age = (now - sub).total_seconds() / 60 if sub else 0
        if status == "received" and not paid:
            pay = ", ".join(x for x in [s(r.get("payment_type")), money(r.get("total_due"))] if x)
            since = not_received_since(r) if s(r.get("payment_status")) == NOT_RECEIVED else None
            if since:
                due = since + timedelta(days=PAYMENT_REMINDER_DAYS)
                if not EMAIL_RE.match(s(r.get("email"))):
                    extra = f"; payment not received since {since.isoformat()}, no email on file, so call the owner"
                elif reminder_sent_after(r, since):
                    extra = f"; payment not received since {since.isoformat()}, reminder emailed to the owner"
                else:
                    extra = f"; payment not received since {since.isoformat()}, reminder emails the owner {due.isoformat()}"
            else:
                extra = ""
            days = (now.date() - sub.date()).days if sub else 0
            if (not since and days >= UNPAID_ALERT_DAYS and s(r.get("source")) == "Online"
                    and s(r.get("payment_status")).lower() == "pending"):
                items.append((f"unpaid:{app}", UNPAID_SECTION,
                              f"{who(r)}: no payment {days} days after applying ({money(r.get('total_due'))} due). "
                              "Send a reminder email, or Mark paid & issue if it has been paid"))
            else:
                items.append((f"wait:{app}", "Waiting on you",
                              f"{who(r)}: check the payment ({pay}) and the rabies vaccination, then Mark paid & issue{extra}"))
        elif status == "received" and paid:
            items.append((f"problem:paid:{app}", "Problems", f"{who(r)}: marked Paid but not issued yet"))
        if s(r.get("source")) == QUICK_SOURCE and status == "issued":
            items.append((f"finish:{app}", "Finish the application",
                          f"{who(r)}: tag handed over at the counter; add the rest of the application"))
        elif status == "issued" and paid and s(r.get("tag_number")) and not s(r.get("license_cert_sent")):
            items.append((f"problem:cert:{app}", "Problems", f"{who(r)}: issued, but no certificate yet"))
        if status == "received" and not s(r.get("tag_number")) and age > NO_TAG_AFTER_MIN:
            items.append((f"problem:tag:{app}", "Problems", f"{who(r)}: no tag number yet"))
        if (not s(r.get("confirmation_sent")) and EMAIL_RE.match(s(r.get("email")))
                and age > NO_CONFIRM_AFTER_MIN and status != "issued"):
            items.append((f"problem:confirm:{app}", "Problems", f"{who(r)}: confirmation email not sent"))
        if status == "issued" and paid and not s(r.get("tag_given")):
            choice = s(r.get("tag_delivery"))
            if choice == "Pick up":
                items.append((f"pickup:{app}", "Waiting for pickup",
                              f"{who(r)}: the owner will pick up the tag; Mark as picked up when they do"))
            elif choice == "Mail":
                addr = mailing_address(r)
                items.append((f"handover:{app}", "Hand over the tag",
                              f"{who(r)}: mail the tag to {addr}, then Mark as mailed"))
            elif choice == "Counter":
                items.append((f"handover:{app}", "Hand over the tag", f"{who(r)}: counter sale; mark it handed over"))
            else:
                contact = " or ".join(x for x in [s(r.get("phone")), s(r.get("email"))] if x)
                items.append((f"handover:{app}", "Hand over the tag",
                              f"{who(r)}: ask the owner whether to mail it or hold it for pickup" + (f" ({contact})" if contact else "")))
    for new, old, owner in RENUMBERED:
        items.append((f"renumbered:{new}", "Problems",
                      f"{owner or 'An owner'}: application renumbered {new}; the website showed {old}, which another "
                      "application the same day already had. Their confirmation email gives the new number"))
    if not SIGNATURE["png"] and any(k.startswith("problem:cert:") for k, _, _ in items):
        items.append(("problem:signature", "Problems",
                      f"Certificates are waiting because {SIGNATURE_FILE} couldn't be read from {CERT_FOLDER} in "
                      "SharePoint. Put the signature picture (PNG) back there, and they go out on the next run"))
    holders = {}
    for r in rows:
        if s(r.get("status")).lower() != "void" and tag_int(r.get("tag_number")) is not None:
            holders.setdefault((tag_int(r.get("license_year")), tag_int(r.get("tag_number"))), []).append(
                s(r.get("application_id")))
    for (y, n), ids in sorted(holders.items(), key=lambda kv: (kv[0][0] or 0, kv[0][1])):
        if len(ids) > 1 and y in stock:
            items.append((f"problem:dup:{y}:{n}", "Problems",
                          f"{y} tag {n} is on {len(ids)} licenses ({', '.join(ids)}); check which owner has it"))
    for y, (a, b) in sorted(stock.items()):
        left = (b - a + 1) - len(used.get(y, set()))
        if left <= LOW_STOCK_WARNING:
            items.append((f"stock:{y}", "Problems", f"{y} tags: {left} left ({a}-{b}); add more on the Tag Stock sheet"))
    return items


def read_alert_state(token):
    """(state, ok). ok is False when the state couldn't be read (then no alert is sent, to avoid repeats)."""
    try:
        r = requests.get(item_url(FOLDER, REQUESTS_FOLDER, ALERT_STATE) + "/content",
                         headers={"Authorization": f"Bearer {token}"}, timeout=60)
        if r.status_code == 404:
            return {"emailed": [], "last_reminder": ""}, True
        r.raise_for_status()
        st = json.loads(r.content.decode("utf-8-sig"))
        if not isinstance(st, dict):
            raise ValueError
        st.setdefault("emailed", []); st.setdefault("last_reminder", "")
        return st, True
    except (requests.RequestException, ValueError):
        return {}, False


def save_alert_state(token, state):
    if DRY_RUN:
        return True
    r = requests.put(item_url(FOLDER, REQUESTS_FOLDER, ALERT_STATE) + "/content",
                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                     data=json.dumps(state, indent=1).encode("utf-8"), timeout=60)
    if not r.ok:
        print(f"   ! could not save {ALERT_STATE} ({r.status_code})")
    return r.ok


UNPAID_SECTION = "Not paid after 3 days"


def alert_email(items, new_keys, reminder):
    order = ["Problems", UNPAID_SECTION, "Waiting on you", "Finish the application", "Hand over the tag", "Waiting for pickup"]
    n_new = sum(1 for k, _, _ in items if k in new_keys)
    if reminder:
        intro = f"<p>Good morning. {len(items)} dog license item{'s' if len(items) != 1 else ''} still need{'s' if len(items) == 1 else ''} you.</p>"
    else:
        intro = f"<p>{n_new} new dog license item{'s' if n_new != 1 else ''} need{'s' if n_new == 1 else ''} you.</p>"
    parts = [intro]
    for sec in order:
        rows = [(k, txt) for k, sc, txt in items if sc == sec]
        if not rows:
            continue
        def actions(k):
            # Both open the Clerk Hub, where the application has these two buttons (an email button
            # can't send anything by itself without signing in)
            if not k.startswith("unpaid:"):
                return ""
            link = ('<a href="{u}" style="display:inline-block;margin:6px 8px 0 0;padding:8px 14px;border-radius:8px;'
                    'background:{bg};color:{fg};border:2px solid #193C3C;text-decoration:none;font-weight:bold;">{t}</a>')
            return ("<br>" + link.format(u=escape(HUB_URL), bg="#7F7245", fg="#ffffff", t="Send reminder email")
                    + link.format(u=escape(HUB_URL), bg="#ffffff", fg="#193C3C", t="Mark as paid"))
        lis = "".join(f'<li style="margin:0 0 8px 0;">{"<b>New:</b> " if k in new_keys else ""}{escape(txt)}{actions(k)}</li>' for k, txt in rows)
        parts.append(f'<h2 style="margin:20px 0 8px 0;color:#00505A;font-size:16px;">{escape(sec)} ({len(rows)})</h2>'
                     f'<ul style="margin:0;padding-left:20px;">{lis}</ul>')
    parts.append(button(HUB_URL, "Open the Clerk Hub (Licenses)"))
    parts.append('<p style="color:#666;font-size:13px;">You get this email as soon as something new comes in, and each weekday '
                 f'morning at {ALERT_HOUR} AM while anything is still waiting. It stops once everything is handled.</p>')
    return wrap("Waiting on you" if not reminder else "Dog licenses this morning", "".join(parts))


def clerk_alerts(token, stock):
    """Email the Clerk about new items right away, and every weekday morning while any are waiting."""
    state, ok = read_alert_state(token)
    if not ok:
        print("Alerts: could not read the alert state; no alert sent this run")
        return
    _, rows = fetch_register(token)                     # fresh, after this run's changes
    now = chicago_now()
    items = clerk_items(rows, stock, now)
    keys = [k for k, _, _ in items]
    emailed = set(state.get("emailed", []))
    new_keys = {k for k in keys if k not in emailed}
    today = now.strftime("%Y-%m-%d")
    reminder_due = (items and now.weekday() in ALERT_WEEKDAYS and ALERT_HOUR <= now.hour < ALERT_LATEST
                    and state.get("last_reminder") != today)
    sent = False
    if reminder_due or new_keys:
        n = len(items)
        if reminder_due:
            subject = f"Dog licenses: {n} item{'s' if n != 1 else ''} waiting on you"
        else:
            subject = f"Dog licenses: {len(new_keys)} new item{'s' if len(new_keys) != 1 else ''} waiting on you"
        sent = send_mail(token, ALERT_TO, subject, alert_email(items, new_keys, bool(reminder_due)))
        print(f"Alerts: {'morning reminder' if reminder_due else 'new items'} email {'sent' if sent else 'NOT sent'} ({n} item(s))")
    else:
        print(f"Alerts: nothing new ({len(items)} item(s) waiting)")
    new_state = {"emailed": keys if sent else sorted(emailed & set(keys)),   # forget handled items
                 "last_reminder": today if (sent and reminder_due) else state.get("last_reminder", ""),
                 "updated": now_stamp()}
    if new_state["emailed"] != state.get("emailed") or new_state["last_reminder"] != state.get("last_reminder"):
        save_alert_state(token, new_state)


def certificate_name(r):
    return safe_filename(f"{s(r.get('license_year'))} Tag {s(r.get('tag_number'))} - "
                         f"{s(r.get('owner_last'))} - {s(r.get('pet_name'))}") + ".pdf"


def remake_problem(r):
    """Why this row's certificate can't be made again, or None. Used by the reprint input and the
       Clerk Hub's "Make it again" (remake note)."""
    if (s(r.get("status")).lower() != "issued" or s(r.get("payment_status")).lower() != "paid"
            or not s(r.get("tag_number")) or s(r.get("source")) == QUICK_SOURCE):
        return "not an issued, paid, finished license"
    if not SIGNATURE["png"]:
        return "the clerk signature picture couldn't be read this run"
    return None


def remake_certificate(token, r):
    """Build one issued license's certificate from its register row and save it over the old PDF
       (same name, same folder). Emails no one; the tag, dates and payment stay as they are.
       Returns (link, None) or (None, why)."""
    why = remake_problem(r)
    if why:
        return None, why
    try:
        return upload_pdf(token, s(r.get("license_year")) or "unknown", certificate_name(r), build_certificate(r)), None
    except Exception as e:
        return None, f"upload failed ({type(e).__name__})"


def reprint(token, headers, rows, app_id):
    """Rebuild one issued license's certificate and save it over the old PDF. Emails no one."""
    r = next((x for x in rows if s(x.get("application_id")) == app_id
              and s(x.get("imported_from")).lower() != "ascent"), None)
    if r is None or not APP_ID_RE.match(app_id):
        print(f"Reprint {app_id}: not in the register; nothing done")
        return
    link, why = remake_certificate(token, r)
    if why:
        print(f"Reprint {app_id}: {why}; nothing done")
        return
    line = f"Certificate reprinted with signature {now_stamp()} (not emailed)."
    upd = {"license_cert_file": link, "clerk_notes": (s(r.get("clerk_notes")) + " " + line).strip()}
    if write_cells(token, headers, app_id, upd):
        r.update(upd)
    print(f"Reprint {app_id}: certificate saved, not emailed")


def apply_remake(token, headers, row, item, note):
    """The Clerk Hub's "Make it again" for a license that's left Recently issued (Luke, Dec 22, 2026):
       the certificate is rebuilt from the register row and saved over the old PDF. Nothing is
       emailed, and the register is left alone (no new tag, dates or notes); only a missing or
       different certificate link is filled in. The note in Requests/Processed is the record."""
    app_id = s(row.get("application_id"))
    link, why = remake_certificate(token, row)
    if why:
        print(f" - {app_id}: remake refused ({why})")
        return file_request(token, item, note, "refused: " + why)
    if link and link != "(dry run)" and link != s(row.get("license_cert_file")):
        upd = only_known(headers, {"license_cert_file": link})
        if upd and write_cells(token, headers, app_id, upd):
            row.update(upd)
    print(f" - {app_id}: certificate made again from the Clerk Hub (not emailed)")
    file_request(token, item, note, "done: certificate made again and saved over the old PDF (not emailed)")


def main():
    t0 = time.monotonic()
    print("Authenticating with Microsoft Graph...")
    token = get_token()
    headers, rows = fetch_register(token)
    print(f"Register: {len(rows)} rows")
    sent_conf = sent_cert = waiting_pay = held_sig = 0

    stock = ensure_tag_stock(token, getattr(fetch_register, "workbook", None))
    headers = ensure_columns(token, headers)
    phones_fixed, phones_left = normalize_phones(token, headers, rows)
    if phones_fixed or phones_left:
        print(f"Phones tidied to 123-456-7890: {phones_fixed}  Left as typed: {phones_left}")
    load_signature(token)
    renumber_duplicates(token, headers, rows)
    link_rabies_files(token, headers, rows)
    if REPRINT:
        reprint(token, headers, rows, REPRINT)
    hub_paid = process_requests(token, headers, rows)
    assigned, released, auto_issued = assign_tags(token, headers, rows, stock)

    for r in rows:
        app_id = s(r.get("application_id"))
        if not app_id or s(r.get("imported_from")).lower() == "ascent":
            continue
        status = s(r.get("status")).lower()
        if status == "void":
            continue
        email = s(r.get("email"))
        has_email = bool(EMAIL_RE.match(email))
        issued_ready = (status == "issued" and s(r.get("tag_number"))
                        and s(r.get("payment_status")).lower() == "paid")

        # 1. Confirmation
        if not s(r.get("confirmation_sent")):
            if issued_ready:
                write_cells(token, headers, app_id, {"confirmation_sent": "Skipped (issued right away)"})
            elif not has_email:
                write_cells(token, headers, app_id, {"confirmation_sent": "No email on file"})
            else:
                if send_mail(token, email, f"Dog license application received ({app_id})", confirmation_email(r)):
                    write_cells(token, headers, app_id, {"confirmation_sent": now_stamp()})
                    sent_conf += 1
                    print(f" - {app_id}: confirmation sent")

        # 2. Certificate (never without the clerk's signature picture: it waits for a run that has it)
        if (status == "issued" and s(r.get("tag_number")) and not s(r.get("license_cert_sent"))
                and s(r.get("source")) != QUICK_SOURCE and s(r.get("payment_status")).lower() == "paid"
                and not SIGNATURE["png"]):
            held_sig += 1
            print(f" - {app_id}: certificate held: no clerk signature picture this run")
        elif status == "issued" and s(r.get("tag_number")) and not s(r.get("license_cert_sent")):
            if s(r.get("source")) == QUICK_SOURCE:
                print(f" - {app_id}: quick issue; certificate waits until the application is finished")
                continue
            if s(r.get("payment_status")).lower() != "paid":
                waiting_pay += 1
                print(f" - {app_id}: issued but payment_status is not Paid; certificate held")
                continue
            pdf = build_certificate(r)
            fname = certificate_name(r)
            try:
                link = upload_pdf(token, s(r.get("license_year")) or "unknown", fname, pdf)
            except Exception as e:
                print(f" - {app_id}: certificate upload failed ({type(e).__name__})")
                continue
            updates = {"license_cert_file": link}
            if has_email:
                if send_mail(token, email, f"Your {s(r.get('license_year'))} dog license for {s(r.get('pet_name'))}",
                             certificate_email(r, reissue=bool(r.get("_reissue"))), attachment=(fname, pdf)):
                    updates["license_cert_sent"] = now_stamp()
                    sent_cert += 1
                    print(f" - {app_id}: certificate saved and emailed")
            else:
                updates["license_cert_sent"] = "PDF saved (no email)"
                print(f" - {app_id}: certificate saved (no email on file)")
            write_cells(token, headers, app_id, updates)

        # 3. A counter license is handed over when it's issued
        if (issued_ready and s(r.get("tag_delivery")) == "Counter" and not s(r.get("tag_given"))
                and "tag_given" in headers):
            day = as_date(r.get("issued_date")) or date.fromisoformat(today_iso())
            given = f"{HANDED_OVER['Counter']} {day.isoformat()}"
            upd = only_known(headers, {"tag_given": given, "tag_given_at": s(r.get("issued_at")) or now_stamp()})
            if write_cells(token, headers, app_id, upd):
                r.update(upd)

    reminders = payment_reminders(token, headers, rows)
    clerk_alerts(token, stock)
    close_xl(token)
    print(f"Run took {time.monotonic() - t0:.1f} s")
    print(f"Done. Marked paid from the hub: {hub_paid}  Tags assigned: {assigned}  Released: {released}  Issued on payment: {auto_issued}  "
          f"Confirmations: {sent_conf}  Certificates emailed: {sent_cert}  Held for payment: {waiting_pay}  "
          f"Held for the signature: {held_sig}  Payment reminders: {reminders}")


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        print(f"Graph request failed ({code}). Check that the Dog License Register (file ID {REGISTER_ID}) still exists in Records Archive > Permits.")
        sys.exit(1)
