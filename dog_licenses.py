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

  TAG HAND-OVER: tag_delivery holds the owner's choice (Mail / Pick up, or Counter
     from staff mode) and tag_given records when the tag left the office
     ("Mailed 2026-12-12"). Both columns are added at the far right of the register
     if missing. A counter license is marked handed over when it is issued.

  SIGNATURE: the certificate's signature line uses "Clerk signature.png" and
     "Clerk name.txt" from Dog License Certificates in SharePoint (never the public
     repo). Missing files leave the line blank / show the title only.

  0. TAGS (before 1 and 2): each new application for a license year listed on
     the register's "Tag Stock" sheet gets the lowest unused tag number in that
     year's range, oldest application first. A Void row gives its tag back.
     When payment_status is Paid and the row has a tag, the row is issued
     automatically (status Issued, issued_date and effective_date = today).
     A tag typed by hand (counter sales) is kept and never handed out again.
     The Tag Stock sheet is created on the first run (2027 = 2051-2125); add a
     row for each new license year.

Rows imported from Ascent are never emailed (their *_sent cells are pre-filled).
To re-send / reprint a certificate: clear license_cert_sent for that row.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public.
This script never commits anything and only prints application numbers,
never names, addresses or emails.

Runs from .github/workflows/dog_licenses.yml (after each website submission,
every 30 minutes on weekdays, and on demand from the Actions tab).
Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets).
DRY_RUN=1 builds everything but sends/writes nothing.
"""

import io
import os
import json
import re
import sys
import base64
import urllib.parse
from datetime import datetime, date
from html import escape

import requests
from openpyxl import load_workbook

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
NEW_COLUMNS = ["tag_delivery", "tag_given"]  # added at the far right of the register if missing
DELIVERY_CHOICES = ("Mail", "Pick up", "Counter")
HANDED_OVER = {"Mailed": "Mailed", "Picked up": "Picked up", "Counter": "Handed over at the counter"}
SIGNATURE_FILE = "Clerk signature.png"       # in CERT_FOLDER (private SharePoint, never the repo)
CLERK_NAME_FILE = "Clerk name.txt"           # in CERT_FOLDER: the name printed under the signature

SEND_FROM   = "luke@winchester.wi.gov"     # real mailbox (clerk@ is a forward, not a mailbox)
# "Waiting on you" emails: one as soon as something new needs the Clerk, then one each
# weekday morning at ALERT_HOUR (Central) while anything is still waiting.
# Change ALERT_TO (and SEND_FROM, if wanted) when notify@winchester.wi.gov is live.
ALERT_TO        = "clerk@winchester.wi.gov"
ALERT_HOUR      = 9                          # 9 AM Central; the first run at or after it sends the reminder
ALERT_LATEST    = 12                         # ...as long as that run is before noon (GitHub sometimes skips runs)
ALERT_WEEKDAYS  = (0, 1, 2, 3, 4)            # Monday to Friday (0 = Monday)
ALERT_STATE     = "clerk-alerts.json"        # in REQUESTS_FOLDER: what was already emailed, and when
HUB_URL         = "https://claude.ai/artifact/WkGzEtzk7daFTES3Q3DQ9y"   # Clerk Hub (opens only for its owner)
NO_TAG_AFTER_MIN, NO_CONFIRM_AFTER_MIN = 10, 15   # same as the Clerk Hub's problem rules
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
    r = requests.get(REGISTER_URL + f"/workbook/tables/{TABLE}/columns/application_id",
                     headers={"Authorization": f"Bearer {token}"}, timeout=60)
    r.raise_for_status()
    values = r.json().get("values", [])
    for i, v in enumerate(values):        # values[0] is the header, on sheet row 1
        if v and s(v[0]) == app_id:
            return i + 1
    return None


def write_cells(token, headers, app_id, updates):
    if DRY_RUN:
        print(f"   [dry run] would write {sorted(updates)} for {app_id}")
        return True
    row = current_sheet_row(token, app_id)
    if not row:
        print(f"   ! {app_id}: row not found when writing back")
        return False
    ok = True
    for col, value in updates.items():
        if col not in headers:
            print(f"   ! column {col} missing from register")
            ok = False
            continue
        addr = f"{col_letter(headers.index(col))}{row}"
        url = (REGISTER_URL
               + f"/workbook/worksheets/{urllib.parse.quote(SHEET)}/range(address='{addr}')")
        r = requests.patch(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                           json={"values": [[value]]}, timeout=60)
        if not r.ok:
            print(f"   ! {app_id}: write {col} failed ({r.status_code})")
            ok = False
    return ok


def ensure_columns(token, headers):
    """Add NEW_COLUMNS at the far right of the DogLicenses table if they're missing. Returns headers."""
    for name in NEW_COLUMNS:
        if name in headers:
            continue
        if DRY_RUN:
            print(f"   [dry run] would add column {name}")
            continue
        auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        r = requests.post(REGISTER_URL + f"/workbook/tables/{TABLE}/columns/add", headers=auth,
                          json={"index": None}, timeout=60)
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
    r = requests.patch(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                       json={"values": values}, timeout=60)
    if not r.ok:
        print(f"   ! write {sheet}!{address} failed ({r.status_code})")
    return r.ok


ISSUE_HELP = ("1) Check the rabies certificate (link in rabies_cert_file). 2) Online applications: confirm the payment "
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
        r = requests.post(REGISTER_URL + "/workbook/worksheets/add",
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                          json={"name": TAG_SHEET}, timeout=60)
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
        upd = {"status": "Issued", "issued_date": day}
        if not s(r.get("effective_date")):
            upd["effective_date"] = day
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
        if send_mail(token, CLERK_EMAIL, subject, wrap("Dog tag stock", body)):
            note = (s(row[3]) + f" {kind.capitalize()} alert sent {today_iso()}.").strip()
            patch_range(token, TAG_SHEET, f"D{i}", [[note]])
            print(f" - tag stock {year}: {kind} alert sent")
        return


# ── Clerk Hub requests ────────────────────────────────────────────────
REQUEST_NAME_RE = re.compile(r"^request-DOG-\d{8}-[A-Z0-9]{4}-\d{1,15}\.json$")
APP_ID_RE = re.compile(r"^DOG-\d{8}-[A-Z0-9]{4}$")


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
    if kind not in ("mark-paid", "tag-given", "set-delivery", "reissue"):
        return None, "unknown request kind"
    app_id = s(note.get("application_id"))
    if not APP_ID_RE.match(app_id):
        return None, "bad application number"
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
    if kind == "reissue":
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
        return None, "rabies certificate not marked as checked"
    return {"kind": kind, "application_id": app_id, "method": method, "check": check, "day": d}, None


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
    elif kind == "set-delivery":
        updates = {"tag_delivery": req["choice"]}
        msg = "done: tag choice " + req["choice"]
    else:  # reissue
        if status != "issued" or not s(row.get("license_cert_sent")):
            return file_request(token, item, note, "refused: no certificate has been sent yet")
        line = f"Certificate re-sent from Clerk Hub {today_iso()}."
        updates = {"license_cert_sent": "", "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip()}
        msg = "done: certificate will be re-sent"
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
        if req["kind"] != "mark-paid":
            apply_other(token, headers, row, req, item, note)
            continue
        if s(row.get("payment_status")).lower() == "paid":
            print(f" - {app_id}: hub request ignored (already Paid)")
            file_request(token, item, note, "not changed: already Paid")
            continue
        how = PAY_METHODS[req["method"]] + (f" #{req['check']}" if req["check"] else "")
        line = f"Marked paid in Clerk Hub {today_iso()} ({how}); rabies certificate checked."
        updates = {
            "payment_status": "Paid",
            "payment_type": PAY_METHODS[req["method"]],
            "payment_date": req["day"].isoformat(),
            "clerk_notes": (s(row.get("clerk_notes")) + " " + line).strip(),
        }
        if req["check"]:
            updates["check_number"] = "'" + req["check"]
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


def mailing_address(r):
    city = ", ".join(x for x in [s(r.get("city")), " ".join(x for x in [s(r.get("state")), s(r.get("zip")).lstrip("'")] if x)] if x)
    return ", ".join(x for x in [s(r.get("address1")), s(r.get("address2")), city] if x)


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
    body += detail_rows([
        ("Application number", s(r.get("application_id"))),
        ("License year", s(r.get("license_year"))),
        ("Tag number", s(r.get("tag_number"))),
        ("Dog", " / ".join(x for x in [s(r.get("pet_name")), s(r.get("breed")), s(r.get("color"))] if x)),
        ("Total due", money(r.get("total_due"))),
        ("Payment", "Received" if not pending else "Not yet reviewed"),
        ("Getting your tag", delivery_text(r)),
    ])
    if pending and pay:
        body += "<p>If you haven't paid yet, you can pay online now:</p>" + button(pay, f"Pay {money(r.get('total_due'))} with QuickBooks")
    body += ("<p>Once payment is received and your rabies certificate is verified, the Town Clerk will issue the tag. "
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
def build_certificate(r):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas

    TD, TM, TAN, GOLD = (colors.HexColor(c) for c in ("#193C3C", "#00505A", "#F5F2EC", "#A59664"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    W, H = LETTER
    yr = s(r.get("license_year"))
    c.setTitle(f"{yr} Dog License - Tag {s(r.get('tag_number'))}")
    c.setAuthor("Town of Winchester")

    # Certificate panel (top of the page; full border, no single-edge accent)
    x0, y0, w, h = 0.6 * inch, H - 8.0 * inch, W - 1.2 * inch, 7.4 * inch
    c.setFillColor(colors.white)
    c.setStrokeColor(TD)
    c.setLineWidth(2)
    c.roundRect(x0, y0, w, h, 10, stroke=1, fill=0)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.75)
    c.roundRect(x0 + 6, y0 + 6, w - 12, h - 12, 7, stroke=1, fill=0)

    top = y0 + h - 0.45 * inch
    lx = x0 + 0.35 * inch
    if os.path.exists(LOGO_PATH):
        try:
            from PIL import Image as PILImage
            from reportlab.lib.utils import ImageReader
            im = PILImage.open(LOGO_PATH).convert("RGBA")
            im.thumbnail((240, 240))
            c.drawImage(ImageReader(im), lx, top - 0.75 * inch, width=0.8 * inch, height=0.8 * inch,
                        preserveAspectRatio=True, mask="auto")
            lx += 0.95 * inch
        except Exception:
            pass
    c.setFillColor(GOLD)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(lx, top - 0.12 * inch, "TOWN OF WINCHESTER  ·  VILAS COUNTY, WISCONSIN")
    c.setFillColor(TD)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(lx, top - 0.48 * inch, f"{yr} Dog License")

    # Tag box (right)
    bx, bw, bh = x0 + w - 2.15 * inch, 1.8 * inch, 0.9 * inch
    by = top - 0.82 * inch
    c.setFillColor(TAN)
    c.setStrokeColor(GOLD)
    c.roundRect(bx, by, bw, bh, 6, stroke=1, fill=1)
    c.setFillColor(TM)
    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(bx + bw / 2, by + bh - 0.2 * inch, "TAG NUMBER")
    c.setFillColor(TD)
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(bx + bw / 2, by + 0.18 * inch, s(r.get("tag_number")))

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
        return yy

    colw = (w - 0.9 * inch) / 2
    ytop = top - 1.25 * inch
    owner = " ".join(x for x in [s(r.get("owner_first")), s(r.get("owner_last"))] if x)
    addr = "\n".join(x for x in [
        s(r.get("address1")), s(r.get("address2")),
        " ".join(x for x in [s(r.get("city")) + ("," if s(r.get("city")) else ""), s(r.get("state")), s(r.get("zip"))] if x),
    ] if x)
    y1 = block(x0 + 0.35 * inch, ytop, "Owner", [("Name", owner), ("Address", addr), ("Phone", s(r.get("phone")))], colw)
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
            bw, bh = (sx2 - sx1) - 12, 0.82 * inch            # box above the line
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

    # Below the certificate
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica", 9)
    c.drawCentredString(W / 2, y0 - 0.35 * inch,
                        f"Town of Winchester  ·  {TOWN_ADDR}  ·  {CLERK_PHONE}  ·  {CLERK_EMAIL}")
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
            items.append((f"wait:{app}", "Waiting on you",
                          f"{who(r)}: check the payment ({pay}) and the rabies certificate, then Mark paid & issue"))
        elif status == "received" and paid:
            items.append((f"problem:paid:{app}", "Problems", f"{who(r)}: marked Paid but not issued yet"))
        if status == "issued" and paid and s(r.get("tag_number")) and not s(r.get("license_cert_sent")):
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
                addr = ", ".join(mailing_address(r))
                items.append((f"handover:{app}", "Hand over the tag",
                              f"{who(r)}: mail the tag to {addr}, then Mark as mailed"))
            elif choice == "Counter":
                items.append((f"handover:{app}", "Hand over the tag", f"{who(r)}: counter sale; mark it handed over"))
            else:
                contact = " or ".join(x for x in [s(r.get("phone")), s(r.get("email"))] if x)
                items.append((f"handover:{app}", "Hand over the tag",
                              f"{who(r)}: ask the owner whether to mail it or hold it for pickup" + (f" ({contact})" if contact else "")))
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


def alert_email(items, new_keys, reminder):
    order = ["Problems", "Waiting on you", "Hand over the tag", "Waiting for pickup"]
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
        lis = "".join(f'<li style="margin:0 0 8px 0;">{"<b>New:</b> " if k in new_keys else ""}{escape(txt)}</li>' for k, txt in rows)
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


def main():
    print("Authenticating with Microsoft Graph...")
    token = get_token()
    headers, rows = fetch_register(token)
    print(f"Register: {len(rows)} rows")
    sent_conf = sent_cert = waiting_pay = 0

    stock = ensure_tag_stock(token, getattr(fetch_register, "workbook", None))
    headers = ensure_columns(token, headers)
    load_signature(token)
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

        # 2. Certificate
        if status == "issued" and s(r.get("tag_number")) and not s(r.get("license_cert_sent")):
            if s(r.get("payment_status")).lower() != "paid":
                waiting_pay += 1
                print(f" - {app_id}: issued but payment_status is not Paid; certificate held")
                continue
            pdf = build_certificate(r)
            fname = safe_filename(f"{s(r.get('license_year'))} Tag {s(r.get('tag_number'))} - "
                                  f"{s(r.get('owner_last'))} - {s(r.get('pet_name'))}") + ".pdf"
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
            if write_cells(token, headers, app_id, {"tag_given": given}):
                r["tag_given"] = given

    clerk_alerts(token, stock)
    print(f"Done. Marked paid from the hub: {hub_paid}  Tags assigned: {assigned}  Released: {released}  Issued on payment: {auto_issued}  "
          f"Confirmations: {sent_conf}  Certificates emailed: {sent_cert}  Held for payment: {waiting_pay}")


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        print(f"Graph request failed ({code}). Check that the Dog License Register (file ID {REGISTER_ID}) still exists in Records Archive > Permits.")
        sys.exit(1)
