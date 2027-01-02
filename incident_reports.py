"""
incident_reports.py: incident reports from Town employees, officials and Fire Department members, from the
website form to the Clerk's log. Built Dec 30, 2026 (Luke: "incident report form and log with the option to
upload documentation up to 10MB"; filled in by staff, officials and volunteers, not the public).

Where everything is (Records Archive > Documents > Internal Only > Incident Reports, private; the portal sync
never publishes anything in an "Internal Only" folder):

  Incident Report Log.xlsx       the log: one row per report
  Incoming/                      what Make saves from the website form:
                                   <upload_key>.json            the report itself (saved last)
                                   <upload_key>-f<N>-p<M>.b64   piece M of attached file N, as base64 text
                                 Make takes at most 5 MB per webhook call, so the form sends each file in pieces
                                 of under 3.6 MB of text and this script joins them again.
  Hub notes/                     notes the Clerk Hub saves (note-IR-...-<ms>.json): reviewed, closed, reopened,
                                 a note, an insurance claim number. Each is filed in Hub notes/Processed.
  Reports/<year>/<number>/       the report as a PDF, its answers as JSON, and every attached file
  incidents-view.json            what the Clerk Hub's Incident reports section shows (written every run)
  chat-queue.json                Teams posts waiting for 8 AM (or for Make to answer)

Each run:
  1. HUB NOTES from the Clerk Hub.
  2. INTAKE: each report in Incoming whose pieces have all arrived (or that has waited 30 minutes for missing
     ones) is checked, numbered, filed and added to the log.
  3. EMAILS: the Clerk gets each new report in full; the person who reported it gets a receipt if they gave an
     email address.
  4. TEAMS: each new report, and each change the Clerk Hub makes (reviewed, closed, reopened, a note or claim
     number), is posted to the "Incident Reports" chat in Teams with the report PDF attached (Luke, Dec 31
     2026). Make posts it (route "Incident chat notice"), since the Town's Microsoft app can't post to chats.
     Posts go out only 8 AM to 6 PM Central, like every Teams alert (Luke, Dec 27 2026); outside those hours
     they wait in chat-queue.json and the first run after 8 AM posts them. The PDF is made again after each
     change, so it always shows the status and notes.
  5. HUB VIEW.

Reference numbers: IR-YYYYMMDD-NN (two digits at the end, Luke's rule for every workflow, Dec 27 2026). The form
draws the two digits; if that number is already in the log, this script gives the report a free one and the
receipt says so.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public. This script never commits anything
and prints report numbers only, never names or what happened.

Runs from .github/workflows/incident_reports.yml. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET
(existing secrets). DRY_RUN=1 builds everything but sends and writes nothing. No Claude and no API keys other
than the Town's own Microsoft app.
"""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import sys
import urllib.parse
from datetime import datetime, timedelta
from html import escape

import requests

import board_hub as B
import records_requests as R
import paper_scan
from records_requests import s, clean, clean_block, as_date, chicago_now, now_stamp, today, col_letter, cell

# ── Settings ──────────────────────────────────────────────────────────
DRIVE_ID = R.DRIVE_ID                                   # Records Archive > Documents
BASE     = ["Internal Only", "Incident Reports"]
LOG_NAME = "Incident Report Log.xlsx"
SHEET    = "Reports"
TABLE    = "IncidentReports"
INCOMING, PROCESSED, REJECTED = "Incoming", "Processed", "Rejected"
NOTES, NOTES_DONE = "Hub notes", "Processed"
REPORTS  = "Reports"
VIEW_FILE = "incidents-view.json"
CHAT_QUEUE = "chat-queue.json"
MAKE_HOOK = "https://hook.us2.make.com/gatf2jagb2qfxkmczko6gugq2qx80uxr"   # "Permit email workflow"
CHAT_START, CHAT_END = 8, 18             # Teams posts only 8 AM to 6 PM Central (Luke, Dec 27 2026)
CHAT_TRIES = 12                          # a post Make keeps refusing is dropped after this many runs
HUB_URL  = R.HUB_URL
ALERT_TO = R.ALERT_TO

MAX_FILES       = 5
MAX_TOTAL_BYTES = 10 * 1024 * 1024       # "documentation up to 10MB" (Luke, Dec 30 2026), all files together
MAX_PIECES      = 8                      # per file: 10 MB of base64 is about 3.7 pieces of 3.6 MB
PIECE_WAIT_MIN  = 30                     # a report waits this long for pieces that haven't arrived
REVIEW_DAYS     = 2                      # business days; the Hub shows a report as waiting after this

STATUSES = ("New", "Reviewed", "Closed")
ROLES = ("Town employee", "Town Board member or official", "Fire Department member", "Election worker",
         "Volunteer", "Other")
TYPES = ("Injury or illness", "Vehicle or equipment damage", "Damage to Town property",
         "Damage to someone else's property", "Near miss or safety concern", "Other")
HURT_WHO = ("Me", "Another Town worker or volunteer", "Someone from the public")
TREATMENT = ("None needed", "First aid at the scene", "Clinic or doctor", "Emergency room", "Ambulance")
YES_NO = ("Yes", "No")
YES_NO_UNSURE = ("Yes", "No", "Not sure yet")
FILE_KINDS = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png",
              "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

COLUMNS = ["report_id", "received", "source", "status", "problems", "reporter_name", "reporter_role", "reporter_phone",
           "reporter_email", "told", "incident_date", "incident_time", "location", "incident_types", "description",
           "injured_who", "injured_name", "injury", "treatment", "work_missed", "damage", "vehicle_unit",
           "property_owner", "police_called", "police_report", "witnesses", "actions_taken", "files",
           "missing_files", "signed_name", "signed_how", "receipt_sent", "reviewed", "closed", "claim_number",
           "notes", "folder_link", "intake_file",
           # the Town Board's side of the staff Hub (board_hub.py, Luke Jan 2 2027): the supervisor or chair who
           # may post this incident's status, and the status lines posted ("<time> | <name> | <status>")
           "board_updater", "status_updates"]

GRAPH = R.GRAPH
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
IR_ID = r"IR-\d{8}-\d{2,3}"
ID_RE = re.compile(r"^" + IR_ID + r"$")
KEY_RE = re.compile(r"^[A-Za-z0-9]{16}$")
REPORT_NAME_RE = re.compile(r"^([A-Za-z0-9]{16})\.json$")
PIECE_NAME_RE = re.compile(r"^([A-Za-z0-9]{16})-f([1-5])-p([1-8])\.b64$")
NOTE_RE = re.compile(r"^note-(" + IR_ID + r")-(\d{1,15})\.json$")
EMAIL_RE = R.EMAIL_RE
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
LIMITS = {"reporter_name": 120, "role_other": 80, "reporter_phone": 40, "reporter_email": 120, "told": 200,
          "location": 300, "type_other": 120, "description": 4000, "injured_name": 120, "injury": 1000,
          "damage": 1000, "vehicle_unit": 80, "property_owner": 300, "police_report": 120, "witnesses": 1000,
          "actions_taken": 2000, "signed_name": 120, "note": 1000, "claim_number": 60}


# ── Graph, pointed at Internal Only/Incident Reports ──────────────────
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


# ── The log (Incident Report Log.xlsx) ────────────────────────────────
class Log:
    """Rows as dicts, newest first. Writes single cells (so the Clerk's own edits in Excel are kept) and adds
       new rows at the top."""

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
        self.headers = self.ensure_columns(heads or list(COLUMNS))

    def ensure_columns(self, headers):
        """A column added to COLUMNS later (problems, Dec 31 2026) is added at the right end of the table."""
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
                print(f" Added column {name} to the log")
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
        return next((r for r in self.rows if s(r.get("report_id")) == rid), None)

    def add_row(self, values):
        row = [cell(values.get(h, "")) for h in self.headers]
        if DRY_RUN:
            print(f"   [dry run] would add log row {values.get('report_id')}")
        else:
            r = self.g.send("POST", self.url + f"/workbook/tables/{TABLE}/rows", json={"index": 0, "values": [row]})
            r.raise_for_status()
        self.rows.insert(0, dict(values))

    def sheet_row(self, rid):
        r = self.g.get(self.url + f"/workbook/tables/{TABLE}/columns/report_id")
        r.raise_for_status()
        for i, v in enumerate(r.json().get("values", [])):
            if v and s(v[0]) == rid:
                return i + 1
        return None

    def write(self, row, updates):
        row.update(updates)
        rid = s(row.get("report_id"))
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


# ── Checking a report ─────────────────────────────────────────────────
def one_of(v, allowed):
    t = clean(v, 80).lower()
    return next((a for a in allowed if a.lower() == t), "")


def many_of(v, allowed):
    vals = v if isinstance(v, list) else re.split(r"[;\n]", s(v))
    low = {s(x).lower() for x in vals}
    return [a for a in allowed if a.lower() in low]


def free_id(wanted, rows, on=None):
    """The form's number if nobody has it yet, otherwise a free one for the same day."""
    used = {s(r.get("report_id")) for r in rows}
    if ID_RE.match(s(wanted)) and wanted not in used:
        return wanted
    m = re.match(r"^IR-(\d{8})-", s(wanted))
    head = "IR-" + (m.group(1) if m else (on or today()).strftime("%Y%m%d")) + "-"
    free = [f"{n:02d}" for n in range(100) if head + f"{n:02d}" not in used]
    if not free:
        free = [f"{n:03d}" for n in range(100, 1000) if head + f"{n:03d}" not in used]
    return head + secrets.choice(free)


def check_fields(f, signature=None):
    """Returns (cleaned answers, problems)."""
    problems = []
    if not isinstance(f, dict):
        return {}, ["no answers"]
    if s(f.get("website")):
        problems.append("the hidden box was filled in (a robot)")
    o = {}
    o["reporter_name"] = clean(f.get("reporter_name"), LIMITS["reporter_name"])
    if not o["reporter_name"]:
        problems.append("no name")
    role = one_of(f.get("reporter_role"), ROLES)
    if not role:
        problems.append("no role")
    other = clean(f.get("role_other"), LIMITS["role_other"])
    o["reporter_role"] = f"Other: {other}" if role == "Other" and other else role
    o["reporter_phone"] = clean(f.get("reporter_phone"), LIMITS["reporter_phone"])
    if len(re.sub(r"\D", "", o["reporter_phone"])) < 10:
        problems.append("no phone number")
    o["reporter_email"] = clean(f.get("reporter_email"), LIMITS["reporter_email"])
    if o["reporter_email"] and not EMAIL_RE.match(o["reporter_email"]):
        problems.append("email address doesn't look right")
    o["told"] = clean(f.get("told"), LIMITS["told"])
    d = as_date(f.get("incident_date"))
    if not d:
        problems.append("no date")
    elif d > today():
        problems.append("the date is in the future")
    o["incident_date"] = d.isoformat() if d else ""
    t = clean(f.get("incident_time"), 5)
    o["incident_time"] = t if TIME_RE.match(t) else ""
    o["location"] = clean_block(f.get("location"), LIMITS["location"])
    if not o["location"]:
        problems.append("no location")
    kinds = many_of(f.get("incident_types"), TYPES)     # the boxes checked, from the list
    tother = clean(f.get("type_other"), LIMITS["type_other"])
    types = list(kinds)
    if "Other" in types and tother:
        types = [x for x in types if x != "Other"] + [f"Other: {tother}"]
    if not types:
        problems.append("no kind of incident checked")
    o["incident_types"] = "; ".join(types)
    o["description"] = clean_block(f.get("description"), LIMITS["description"])
    if not o["description"]:
        problems.append("no description")
    # The injury and damage parts go by the boxes checked, never by words typed under Other (Dec 31 2026:
    # "Possible paint chip damage..." under Other made a report fail the damage check).
    hurt = "Injury or illness" in kinds
    o["injured_who"] = one_of(f.get("injured_who"), HURT_WHO) if hurt else ""
    o["injured_name"] = clean(f.get("injured_name"), LIMITS["injured_name"]) if hurt else ""
    if o["injured_who"] == "Me":
        o["injured_name"] = o["reporter_name"]
    o["injury"] = clean_block(f.get("injury"), LIMITS["injury"]) if hurt else ""
    o["treatment"] = one_of(f.get("treatment"), TREATMENT) if hurt else ""
    o["work_missed"] = one_of(f.get("work_missed"), YES_NO_UNSURE) if hurt else ""
    if hurt and not o["injured_who"]:
        problems.append("injury checked, but not who was hurt")
    if hurt and not o["injury"]:
        problems.append("injury checked, but no description of the injury")
    damage = any(x in kinds for x in ("Vehicle or equipment damage", "Damage to Town property",
                                       "Damage to someone else's property"))
    o["damage"] = clean_block(f.get("damage"), LIMITS["damage"]) if damage else ""
    o["vehicle_unit"] = clean(f.get("vehicle_unit"), LIMITS["vehicle_unit"]) if damage else ""
    o["property_owner"] = clean_block(f.get("property_owner"), LIMITS["property_owner"]) if damage else ""
    if damage and not o["damage"]:
        problems.append("damage checked, but nothing says what was damaged")
    o["police_called"] = one_of(f.get("police_called"), YES_NO)
    o["police_report"] = clean(f.get("police_report"), LIMITS["police_report"]) if o["police_called"] == "Yes" else ""
    o["witnesses"] = clean_block(f.get("witnesses"), LIMITS["witnesses"])
    o["actions_taken"] = clean_block(f.get("actions_taken"), LIMITS["actions_taken"])
    if f.get("true_ack") not in (True, "Yes", "yes", "on", "true"):
        problems.append("the statement wasn't checked")
    sig = signature if isinstance(signature, dict) else {}
    drawn = s(sig.get("method")) == "drawn" and bool(s(sig.get("png")))
    o["signed_name"] = o["reporter_name"] if drawn else clean(sig.get("name") or f.get("signed_name"), LIMITS["signed_name"])
    o["signed_how"] = "Drawn" if drawn else ("Typed" if o["signed_name"] else "")
    if not o["signed_name"]:
        problems.append("not signed")
    return o, problems


# ── Files ─────────────────────────────────────────────────────────────
def kind_of(data):
    """The file's real type from its first bytes (not from its name)."""
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"PK\x03\x04" and b"word/" in data[:4000]:
        return "docx"
    return ""


def file_name(n, name, kind):
    stem = R.safe_filename(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", s(name)))[:80] or "file"
    return f"{n:02d}-{stem}.{kind}"


def join_file(spec, pieces):
    """spec: the form's description of one file. pieces: {piece number: base64 text}. Returns (bytes, problem)."""
    try:
        count = int(spec.get("pieces"))
    except (TypeError, ValueError):
        return None, "piece count missing"
    if not 1 <= count <= MAX_PIECES:
        return None, "too many pieces"
    missing = [p for p in range(1, count + 1) if p not in pieces]
    if missing:
        return None, f"{len(missing)} of {count} piece(s) never arrived"
    try:
        data = base64.b64decode("".join(re.sub(r"\s+", "", pieces[p]) for p in range(1, count + 1)), validate=True)
    except (ValueError, TypeError):
        return None, "the file didn't come through whole"
    want = s(spec.get("sha256")).lower()
    if want and hashlib.sha256(data).hexdigest() != want:
        return None, "the file didn't come through whole"
    if not kind_of(data):
        return None, "not a PDF, photo or Word file"
    return data, ""


# ── The report as a PDF (the record to print or send to the insurance agent) ──
def report_pdf(row):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    teal, gold = colors.HexColor("#193C3C"), colors.HexColor("#A59664")
    st = {"k": ParagraphStyle("k", fontName="Helvetica-Bold", fontSize=8, textColor=gold, leading=11),
          "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=18, textColor=teal, leading=22),
          "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=10, textColor=colors.HexColor("#444444"), leading=13),
          "lab": ParagraphStyle("lab", fontName="Helvetica-Bold", fontSize=9, textColor=teal, leading=12),
          "val": ParagraphStyle("val", fontName="Helvetica", fontSize=9.5, leading=12.5)}

    def para(t, style="val"):
        return Paragraph(escape(s(t)).replace("\n", "<br/>") or "&nbsp;", st[style])

    def section(title, pairs):
        rows = [[para(a, "lab"), para(b)] for a, b in pairs if s(b)]
        if not rows:
            return []
        t = Table(rows, colWidths=[1.8 * inch, 4.9 * inch])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.75, gold),
                               ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D9D2BF")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F5F2EC")),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return [Spacer(1, 10), para(title.upper(), "k"), Spacer(1, 3), t]

    r = row
    when = R.long_date(r.get("incident_date")) + (f" at {nice_time(r.get('incident_time'))}" if s(r.get("incident_time")) else "")
    story = [para("TOWN OF WINCHESTER, VILAS COUNTY, WISCONSIN", "k"), para("Incident Report " + s(r.get("report_id")), "h"),
             para(f"Received {s(r.get('received'))} ({s(r.get('source')) or 'Online'}). Internal record: not for public posting.", "sub")]
    story += section("Reported by", [("Name", r.get("reporter_name")), ("Role", r.get("reporter_role")),
                                     ("Phone", r.get("reporter_phone")), ("Email", r.get("reporter_email")),
                                     ("Who they told", r.get("told"))])
    story += section("What happened", [("When", when), ("Where", r.get("location")), ("Kind", r.get("incident_types")),
                                       ("What happened", r.get("description"))])
    story += section("Injury or illness", [("Who was hurt", r.get("injured_who")), ("Name", r.get("injured_name")),
                                           ("The injury", r.get("injury")), ("Treatment", r.get("treatment")),
                                           ("Missed work", r.get("work_missed"))])
    story += section("Damage", [("What was damaged", r.get("damage")), ("Vehicle or unit", r.get("vehicle_unit")),
                                ("Owner (not the Town)", r.get("property_owner"))])
    story += section("Other details", [("Police or sheriff called", r.get("police_called")),
                                       ("Their report number", r.get("police_report")), ("Witnesses", r.get("witnesses")),
                                       ("Done since / could prevent it", r.get("actions_taken")),
                                       ("Files attached", r.get("files")), ("Files that didn't arrive", r.get("missing_files"))])
    story += section("Status and notes", [("Status", r.get("status")), ("Reviewed", r.get("reviewed")),
                                          ("Closed", r.get("closed")), ("Insurance claim number", r.get("claim_number")),
                                          ("Notes", r.get("notes"))])
    story += section("Statement", [("Statement", "The person reporting checked: \u201cThe information in this report is true "
                                                 "and complete to the best of my knowledge.\u201d"),
                                   ("Signed", f"{s(r.get('signed_name'))} ({s(r.get('signed_how')).lower()} signature)")])
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.9 * inch, rightMargin=0.9 * inch, topMargin=0.8 * inch,
                      bottomMargin=0.8 * inch, title="Incident Report " + s(r.get("report_id"))).build(story)
    return buf.getvalue()


def report_folder(row):
    rid = s(row.get("report_id"))
    return [REPORTS, str((as_date(s(row.get("received"))[:10]) or today()).year), rid]


def save_pdf(g, row):
    """(Re)makes the report PDF in the report's folder. Never stops the run."""
    try:
        g.upload(report_folder(row) + [f"{s(row.get('report_id'))}-report.pdf"], report_pdf(row), "application/pdf")
        return True
    except Exception as e:
        print(f"   ! the PDF couldn't be made ({type(e).__name__})")
        return False


# Teams posts this run found (kind, report number, note text); post_chat() queues and sends them.
CHAT_EVENTS = []


# ── 1. Hub notes ──────────────────────────────────────────────────────
def process_notes(g, log, results):
    paper_scan.join(g, R.DRIVE_ID, NOTES)     # scans the Hub sent in pieces
    for it in sorted(g.children(NOTES), key=lambda x: x.get("name", "")):
        name = it.get("name", "")
        if "file" not in it or paper_scan.is_hub_file(name):    # scans wait beside their note
            continue
        m = NOTE_RE.match(name)
        if not m:
            print("   skipping a note with an unexpected name")
            g.move(it["id"], NOTES, NOTES_DONE)
            continue
        rid = m.group(1)
        try:
            note = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            note = {}
        row = log.find(rid)
        if s(note.get("kind")) == "paper" and not row:
            result, rid, row = take_paper(g, log, rid, note)
        elif s(note.get("kind")) == "scan" and row:
            result = add_scan(g, log, row, note)
        else:
            result = apply_note(log, row, note) if row else "No such report in the log."
        print(f" Hub note for {rid}: {result.split('.')[0]}")
        if row and result in CHANGED:
            save_pdf(g, row)
            CHAT_EVENTS.append({"kind": s(note.get("kind")), "report_id": rid, "at": now_stamp(),
                                "note": clean_block(note.get("note"), LIMITS["note"]),
                                "claim_number": clean(note.get("claim_number"), LIMITS["claim_number"])})
        results.insert(0, {"report_id": rid, "at": now_stamp(), "result": result, "note": name})
        g.move(it["id"], NOTES, NOTES_DONE)


CHANGED = ("Marked reviewed.", "Closed.", "Reopened.", "Note added.", "Scan added.")


def take_paper(g, log, wanted, note):
    """A report turned in on paper (Incident Reporting policy: "On paper: get a paper copy from the Town Clerk and
       turn it in"), typed in from the Clerk Hub with its scan (Luke, Jan 2, 2027). Logged like an online report,
       source Paper; the paper holds the rest, so only the name, role and date are checked.
       Returns (result, report number, row or None)."""
    f = note.get("fields") if isinstance(note.get("fields"), dict) else {}
    name = clean(f.get("reporter_name"), LIMITS["reporter_name"])
    role = one_of(f.get("reporter_role"), ROLES)
    d = as_date(f.get("incident_date"))
    if not name or not role or not d or d > today():
        return "Not logged: a paper report needs the name, role and incident date.", wanted, None
    got = as_date(note.get("received")) or today()
    rid = free_id(wanted, log.rows, got)
    row = {k: "" for k in COLUMNS}
    row.update({"report_id": rid, "received": got.isoformat() + " 00:00", "source": "Paper", "status": "New",
                "reporter_name": name, "reporter_role": role, "incident_date": d.isoformat(),
                "location": clean_block(f.get("location"), LIMITS["location"]),
                "incident_types": "; ".join(many_of(f.get("incident_types"), TYPES)),
                "description": clean_block(f.get("description"), LIMITS["description"]) or "See the paper report.",
                "signed_name": name, "signed_how": "Paper", "intake_file": s(note.get("scan"))})
    folder = report_folder(row)
    g.ensure_folder(*folder)
    link, why = paper_scan.take(g, [NOTES], s(note.get("scan")), s(note.get("scan_key")), folder, f"{rid}-paper-report")
    row["files"] = f"{rid}-paper-report (scan)" if link else ""
    row["missing_files"] = "" if link else f"paper report scan ({why})"
    try:
        row["folder_link"] = s((g.item(*folder) or {}).get("webUrl"))
    except Exception:
        row["folder_link"] = ""
    text = clean_block(note.get("note"), LIMITS["note"])
    if text:
        row["notes"] = f"{now_stamp()}: {text}"
    save_pdf(g, row)
    log.add_row(row)
    CHAT_EVENTS.append({"kind": "new", "report_id": rid, "at": now_stamp(), "note": "", "claim_number": ""})
    return (f"Paper report logged as {rid}." + ("" if link else f" The scan wasn't saved: {why}.")), rid, row


def add_scan(g, log, row, note):
    """A scan or photo for a report already in the log (a paper report, or a file too big for the online form)."""
    rid = s(row.get("report_id"))
    link, why = paper_scan.take(g, [NOTES], s(note.get("scan")), rid, report_folder(row), f"{rid}-added")
    if why:
        return f"The scan wasn't saved: {why}. Nothing changed."
    files = s(row.get("files"))
    notes = s(row.get("notes"))
    log.write(row, {"files": (files + "; " if files else "") + f"{rid}-added (from the Clerk Hub)",
                    "notes": (notes + "\n" if notes else "") + f"{now_stamp()}: File added in the Clerk Hub"})
    return "Scan added."


def apply_note(log, row, note):
    kind = s(note.get("kind"))
    stamp = now_stamp()
    text = clean_block(note.get("note"), LIMITS["note"])
    notes = s(row.get("notes"))
    add = (lambda t: (notes + "\n" if notes else "") + f"{stamp}: {t}")
    if kind == "reviewed":
        upd = {"status": "Reviewed", "reviewed": stamp}
        if text:
            upd["notes"] = add(text)
        log.write(row, upd)
        return "Marked reviewed."
    if kind == "closed":
        upd = {"status": "Closed", "closed": stamp}
        if not s(row.get("reviewed")):
            upd["reviewed"] = stamp
        claim = clean(note.get("claim_number"), LIMITS["claim_number"])
        if claim:
            upd["claim_number"] = claim
        if text:
            upd["notes"] = add(text)
        log.write(row, upd)
        return "Closed."
    if kind == "reopen":
        log.write(row, {"status": "Reviewed" if s(row.get("reviewed")) else "New", "closed": "",
                        "notes": add("Reopened" + (f": {text}" if text else ""))})
        return "Reopened."
    if kind == "note":
        upd = {}
        claim = clean(note.get("claim_number"), LIMITS["claim_number"])
        if claim:
            upd["claim_number"] = claim
        if text:
            upd["notes"] = add(text)
        if not upd:
            return "Nothing to add."
        log.write(row, upd)
        return "Note added."
    return "Unknown kind of note; nothing changed."


# ── 2. Intake ─────────────────────────────────────────────────────────
def received_at(item):
    t = s(item.get("createdDateTime"))
    try:
        return datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return datetime.utcnow()


def intake(g, log, alerts):
    items = [i for i in g.children(INCOMING) if "file" in i]
    reports = {}
    pieces = {}
    for it in items:
        name = it.get("name", "")
        m = REPORT_NAME_RE.match(name)
        if m:
            reports[m.group(1)] = it
            continue
        m = PIECE_NAME_RE.match(name)
        if m:
            pieces.setdefault(m.group(1), {}).setdefault(int(m.group(2)), {})[int(m.group(3))] = it
            continue
        print("   an unexpected file in Incoming goes to Rejected")
        g.move(it["id"], INCOMING, REJECTED)
    now = datetime.utcnow()
    for key, it in sorted(reports.items(), key=lambda kv: kv[1].get("createdDateTime", "")):
        try:
            raw = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            raw = None
        if not isinstance(raw, dict) or not isinstance(raw.get("fields"), dict):
            print("   a report that couldn't be read goes to Rejected")
            g.move(it["id"], INCOMING, REJECTED)
            continue
        specs = [f for f in (raw.get("files") or []) if isinstance(f, dict)][:MAX_FILES]
        have = pieces.get(key, {})
        waiting = any(len(have.get(i + 1, {})) < int(s(sp.get("pieces")) or 0) for i, sp in enumerate(specs))
        if waiting and now - received_at(it) < timedelta(minutes=PIECE_WAIT_MIN):
            print(f"   a report is waiting for its files to finish arriving")
            continue
        take_report(g, log, alerts, key, it, raw, specs, have)
    rescue_rejected(g, log, alerts)
    # pieces whose report never came: kept a day, then filed in Rejected
    for key, files in pieces.items():
        if key in reports:
            continue
        for fn in files.values():
            for p in fn.values():
                if now - received_at(p) > timedelta(hours=24):
                    g.move(p["id"], INCOMING, REJECTED)


def is_robot(raw):
    f = raw.get("fields") if isinstance(raw, dict) else None
    return isinstance(f, dict) and bool(s(f.get("website")))


def rescue_rejected(g, log, alerts):
    """Reports that an older version of this script refused for a missing answer are still in Incoming/Rejected.
       Each one that isn't in the log yet is logged with its problems, once, and no receipt goes out (the person
       sent it days ago). Robots' reports and files that aren't reports stay where they are."""
    logged = {s(r.get("intake_file")) for r in log.rows}
    for it in g.children(INCOMING, REJECTED):
        m = REPORT_NAME_RE.match(it.get("name", ""))
        if "file" not in it or not m or m.group(1) in logged:
            continue
        try:
            raw = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("fields"), dict) or is_robot(raw):
            continue
        key = m.group(1)
        specs = [f for f in (raw.get("files") or []) if isinstance(f, dict)][:MAX_FILES]
        have = {}
        for folder in ((INCOMING,), (INCOMING, REJECTED)):          # its file pieces, wherever they ended up
            for p in g.children(*folder):
                pm = PIECE_NAME_RE.match(p.get("name", ""))
                if pm and pm.group(1) == key and "file" in p:
                    have.setdefault(int(pm.group(2)), {})[int(pm.group(3))] = p
        print(" A report refused earlier is being logged")
        take_report(g, log, alerts, key, it, raw, specs, have, receipt=False, from_folder=(INCOMING, REJECTED))


def take_report(g, log, alerts, key, it, raw, specs, have, receipt=True, from_folder=(INCOMING,)):
    """Logs one report. A report with problems (a missing answer, say) is still logged, with its problems in
       the log's problems column, so the Clerk sees it in the Hub (Luke, Dec 31 2026). Only a robot's report
       (the hidden box filled in) is refused."""
    if is_robot(raw):
        print("   a robot's report goes to Rejected")
        if tuple(from_folder) != (INCOMING, REJECTED):
            g.move(it["id"], INCOMING, REJECTED)
        return
    fields, problems = check_fields(raw.get("fields"), raw.get("signature"))
    wanted = s(raw.get("report_id"))
    rid = free_id(wanted, log.rows)
    renumbered = rid != wanted
    received = s(raw.get("submitted"))[:16] or now_stamp()
    folder = report_folder({"report_id": rid, "received": received})
    g.ensure_folder(*folder)
    saved, missing, total = [], [], 0
    for n, spec in enumerate(specs, start=1):
        label = R.safe_filename(spec.get("name"))[:80] or f"file {n}"
        texts = {}
        for p, pit in sorted(have.get(n, {}).items()):
            try:
                texts[p] = g.download(pit["id"]).decode("ascii", "ignore")
            except Exception:
                pass
        data, why = join_file(spec, texts)
        if data is not None and total + len(data) > MAX_TOTAL_BYTES:
            data, why = None, "over the 10 MB total"
        if data is None:
            missing.append(f"{label} ({why})")
            continue
        total += len(data)
        kind = kind_of(data)
        fname = file_name(n, spec.get("name"), kind)
        g.upload(folder + [fname], data, FILE_KINDS[kind])
        saved.append(f"{fname} ({size_text(len(data))})")
    row = dict(fields)
    row.update({"report_id": rid, "received": received, "source": "Online",
                "status": "New", "problems": "; ".join(problems), "files": "; ".join(saved),
                "missing_files": "; ".join(missing), "intake_file": key})
    try:
        folder_item = g.item(*folder) or {}
        row["folder_link"] = s(folder_item.get("webUrl"))
    except Exception:
        row["folder_link"] = ""
    g.upload(folder + [f"{rid}-answers.json"],
             json.dumps({"report_id": rid, "form_number": wanted, "fields": fields, "files": saved,
                         "missing_files": missing, "received": row["received"]}, indent=1).encode("utf-8"),
             "application/json")
    sig = raw.get("signature") if isinstance(raw.get("signature"), dict) else {}
    if fields["signed_how"] == "Drawn":
        try:
            png = base64.b64decode(s(sig.get("png")), validate=True)
            if kind_of(png) == "png" and len(png) < 500_000:
                g.upload(folder + [f"{rid}-signature.png"], png, "image/png")
        except (ValueError, TypeError):
            pass
    if not save_pdf(g, row):
        print("   (the answers are saved)")
    log.add_row(row)
    CHAT_EVENTS.append({"kind": "new", "report_id": rid, "at": now_stamp(), "note": "", "claim_number": ""})
    print(f" Logged {rid}" + (" (renumbered)" if renumbered else "") + f": {len(saved)} file(s)"
          + (f", {len(missing)} missing" if missing else "") + (f", {len(problems)} problem(s)" if problems else ""))
    alerts.append(("New report", rid, "Renumbered from " + wanted if renumbered else ""))
    if row["reporter_email"] and receipt:
        send_receipt(g, log, row, wanted if renumbered else "")
    g.move(it["id"], INCOMING, PROCESSED)
    for fn in have.values():
        for p in fn.values():
            g.delete(p["id"])


def nice_time(t):
    """14:30 -> 2:30 PM (the form's time box gives 24-hour times)."""
    m = TIME_RE.match(s(t))
    if not m:
        return s(t)
    h, mi = int(s(t).split(":")[0]), s(t).split(":")[1]
    return f"{(h % 12) or 12}:{mi} {'AM' if h < 12 else 'PM'}"


def size_text(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


# ── 3. Emails ─────────────────────────────────────────────────────────
def wrap(headline, body_html):
    return R.wrap(headline, body_html).replace(">Public Records Request<", ">Incident Report<")


def summary_html(row):
    def line(label, key):
        v = s(row.get(key))
        return (f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;vertical-align:top;white-space:nowrap;">'
                f'{escape(label)}</td><td style="padding:4px 0;">{escape(v).replace(chr(10), "<br>")}</td></tr>') if v else ""
    when = R.short_date(row.get("incident_date")) + (f" at {nice_time(row.get('incident_time'))}" if s(row.get("incident_time")) else "")
    return ('<table style="border-collapse:collapse;font-size:14px;margin:8px 0;">'
            + line("Reported by", "reporter_name") + line("Role", "reporter_role") + line("Phone", "reporter_phone")
            + line("Email", "reporter_email") + line("Told", "told")
            + (f'<tr><td style="padding:4px 10px 4px 0;color:#193C3C;font-weight:700;">When</td><td>{escape(when)}</td></tr>' if when else "")
            + line("Where", "location") + line("Kind", "incident_types") + line("What happened", "description")
            + line("Who was hurt", "injured_who") + line("Name", "injured_name") + line("Injury", "injury")
            + line("Treatment", "treatment") + line("Missed work", "work_missed") + line("Damage", "damage")
            + line("Vehicle or unit", "vehicle_unit") + line("Owner", "property_owner") + line("Police called", "police_called")
            + line("Police report", "police_report") + line("Witnesses", "witnesses") + line("Done since", "actions_taken")
            + line("Files", "files") + line("Didn't arrive", "missing_files") + "</table>")


def send_receipt(g, log, row, old_number):
    rid = s(row.get("report_id"))
    first = s(row.get("reporter_name")).split(" ")[0] or "there"
    renum = (f"<p>The website showed {escape(old_number)}, but another report had that number, so yours is "
             f"<strong>{escape(rid)}</strong>.</p>" if old_number else "")
    files = s(row.get("files"))
    body = (f"<p>Hi {escape(first)},</p><p>The Clerk&#8217;s office received your incident report "
            f"<strong>{escape(rid)}</strong>.</p>{renum}"
            + (f"<p>Files received: {escape(files)}.</p>" if files else "")
            + (f"<p>These files didn&#8217;t come through: {escape(s(row.get('missing_files')))}. Please email them to "
               f"{R.CLERK_EMAIL} with your report number.</p>" if s(row.get("missing_files")) else "")
            + "<p>The Clerk reviews every report and will contact you if anything else is needed. If you were hurt and "
              "haven&#8217;t told your supervisor or the Clerk yet, please call 715-686-2123.</p>" + R.signature())
    ok = g.send_mail(s(row.get("reporter_email")), f"Incident report {rid} received", wrap("Incident report received", body))
    if ok:
        log.write(row, {"receipt_sent": now_stamp()})


def clerk_email(g, log, alerts):
    if not alerts:
        return
    lis = []
    new = [rid for a, rid, _ in alerts if a == "New report"]
    for a, rid, text in alerts:
        row = log.find(rid) if rid else None
        if a == "New report" and row:
            link = s(row.get("folder_link"))
            hurt = s(row.get("injured_who"))
            flag = ("<p style=\"margin:4px 0;color:#7a3b00;\"><strong>Someone was hurt.</strong> The Town&#8217;s insurance "
                    "agent may need to hear about it soon (Policy section 5.2).</p>" if hurt else "")
            if s(row.get("problems")):
                flag += ("<p style=\"margin:4px 0;color:#7a3b00;\"><strong>Something&#8217;s missing:</strong> "
                         f"{escape(s(row.get('problems')))}. It&#8217;s logged anyway; you may want to ask the person "
                         "who reported it.</p>")
            lis.append(f'<li style="margin-bottom:16px;"><strong>Incident report {escape(rid)}</strong>'
                       + (f" <span style=\"color:#7a5a00;\">({escape(text)})</span>" if text else "")
                       + flag + summary_html(row)
                       + (f'<p style="margin:4px 0;"><a href="{escape(link)}" style="color:#00505A;">Open its folder</a> '
                          "(report PDF, answers and files)</p>" if link else "") + "</li>")
        else:
            lis.append(f'<li style="margin-bottom:8px;"><strong>{escape(a)}</strong>: {escape(text)}</li>')
    html = wrap(f"{len(new)} new incident report(s)" if new else "Incident reports",
                f'<ul style="padding-left:20px;">{"".join(lis)}</ul>'
                f"<p>{R.button(HUB_URL, 'Open the Clerk Hub (Incident reports)')}</p>")
    subj = (f"New incident report {new[0]}" if len(new) == 1 and len(alerts) == 1
            else f"Incident reports: {len(alerts)} item(s)")
    g.send_mail(ALERT_TO, subj, html)


# ── 4. Teams: the "Incident Reports" chat ─────────────────────────────
CHAT_HEADLINES = {"new": "New incident report {rid}", "reviewed": "Incident report {rid} marked reviewed",
                  "closed": "Incident report {rid} closed", "reopen": "Incident report {rid} reopened",
                  "note": "Note added to incident report {rid}", "scan": "File added to incident report {rid}"}


def chat_window_open(now=None):
    now = now or chicago_now()
    return CHAT_START <= now.hour < CHAT_END


def chat_html(row, ev, pdf_url):
    """The Teams message for one event, built from the log row as it is now."""
    def tr(label, v):
        v = s(v)
        return (f'<tr><td style="padding:4px 12px 4px 0;font-weight:bold;vertical-align:top">{escape(label)}</td>'
                f'<td>{escape(v).replace(chr(10), "<br>")}</td></tr>') if v else ""
    rid = s(row.get("report_id"))
    kind = ev.get("kind")
    when = R.short_date(row.get("incident_date")) + (f" at {nice_time(row.get('incident_time'))}" if s(row.get("incident_time")) else "")
    who = ", ".join(x for x in (s(row.get("reporter_name")), s(row.get("reporter_role"))) if x)
    hurt = s(row.get("injured_who"))
    if hurt and s(row.get("treatment")):
        hurt += f" ({s(row.get('treatment'))})"
    rows = tr("Report", rid) + tr("Status", row.get("status"))
    if kind != "new":
        rows += tr("Note", ev.get("note")) + tr("Claim number", ev.get("claim_number") or row.get("claim_number"))
    rows += (tr("When", when) + tr("Where", row.get("location")) + tr("Kind", row.get("incident_types"))
             + tr("Reported by", who) + tr("Someone hurt", hurt) + tr("Damage", row.get("damage")))
    if kind == "new":
        rows += tr("Something's missing", row.get("problems")) + tr("Files that didn't arrive", row.get("missing_files"))
    links = []
    if pdf_url:
        links.append(f'<a href="{escape(pdf_url)}">Open the report PDF</a>')
    if s(row.get("folder_link")):
        links.append(f'<a href="{escape(s(row.get("folder_link")))}">Open its folder</a>')
    return (f"<h3>{escape(CHAT_HEADLINES.get(kind, 'Incident report {rid}').format(rid=rid))}</h3>"
            f'<table style="border-collapse:collapse;font-size:14px">{rows}</table><br>' + " · ".join(links))


def post_one(payload):
    """Asks Make to post one message. True only when Make answers that it posted."""
    if DRY_RUN:
        print(f"   [dry run] would post {payload['report_id']} ({payload['kind']}) to the Incident Reports chat")
        return True
    try:
        r = requests.post(MAKE_HOOK, json=payload, timeout=60)
        return r.status_code < 300 and bool((r.json() or {}).get("ok"))
    except (requests.RequestException, ValueError, AttributeError):
        return False


def post_chat(g, log):
    """Adds this run's events to chat-queue.json and, 8 AM to 6 PM Central, posts everything waiting."""
    it = g.item(CHAT_QUEUE)
    queue = []
    if it and it.get("id"):
        try:
            queue = [x for x in json.loads(g.download(it["id"]).decode("utf-8")) if isinstance(x, dict)]
        except Exception:
            queue = []
    before = json.dumps(queue)
    queue += CHAT_EVENTS
    del CHAT_EVENTS[:]
    if queue and not chat_window_open():
        print(f" Teams: {len(queue)} post(s) wait for 8 AM")
    elif queue:
        left = []
        for ev in queue:
            rid = s(ev.get("report_id"))
            row = log.find(rid)
            if not row:
                print(f" Teams: {rid} isn't in the log; post dropped")
                continue
            pdf = g.item(*(report_folder(row) + [f"{rid}-report.pdf"])) or {}
            payload = {"form_type": "incident_chat_notice", "report_id": rid, "kind": s(ev.get("kind")),
                       "message_html": chat_html(row, ev, s(pdf.get("webUrl"))), "pdf_url": s(pdf.get("webUrl"))}
            if post_one(payload):
                print(f" Teams: posted {rid} ({payload['kind']})")
                continue
            ev["tries"] = int(ev.get("tries") or 0) + 1
            if ev["tries"] >= CHAT_TRIES:
                print(f" Teams: gave up on {rid} ({payload['kind']}) after {CHAT_TRIES} tries")
                continue
            print(f" Teams: couldn't post {rid} ({payload['kind']}); trying again next run")
            left.append(ev)
        queue = left
    if json.dumps(queue) != before:
        g.upload([CHAT_QUEUE], json.dumps(queue, indent=1).encode("utf-8"), "application/json")


# ── 5. What the Hub shows ─────────────────────────────────────────────
VIEW_FIELDS = [c for c in COLUMNS if c != "intake_file"]


def write_view(g, log, results):
    old = {}
    it = g.item(VIEW_FILE)
    if it and it.get("id"):
        try:
            old = json.loads(g.download(it["id"]).decode("utf-8"))
        except Exception:
            old = {}
    cal = R.Calendar()
    rows = []
    for r in log.rows[:300]:
        v = {k: s(r.get(k)) for k in VIEW_FIELDS}
        d = as_date(r.get("incident_date"))
        v["incident_date"] = d.isoformat() if d else v["incident_date"]
        rec = as_date(r.get("received"))
        if rec and v["status"] == "New":
            v["review_by"] = cal.day_n(rec, REVIEW_DAYS).isoformat()
        rows.append(v)
    kept = [x for x in (old.get("results") or []) if isinstance(x, dict)]
    view = {"generated": now_stamp(), "reports": rows, "results": (results + kept)[:60],
            "log_link": s((log.item or {}).get("webUrl")),
            "max_total_mb": MAX_TOTAL_BYTES // (1024 * 1024), "max_files": MAX_FILES}
    g.upload([VIEW_FILE], json.dumps(view, indent=1).encode("utf-8"), "application/json")


# ── The Town Board's side of the staff Hub (board_hub.py) ─────────────
# Luke, Jan 2 2027: incident reports are view only for the board, "with the exception of me and one other
# supervisor or the chair (which is decided per incident) who can make changes to update the incidents. The
# incidents should not have decisions made in them or discussions; they should only update the current status".
# Staff (John, Adeline) can update too (Luke: "They can update").
BOARD_FIELDS = ["report_id", "received", "status", "incident_date", "incident_time", "location", "incident_types",
                "description", "injured_who", "injured_name", "injury", "treatment", "work_missed", "damage",
                "vehicle_unit", "property_owner", "police_called", "police_report", "witnesses", "actions_taken",
                "reviewed", "closed", "claim_number"]


def board_notes(g, log, results, board):
    """Status updates and updater picks from the board page (Town Board site > Board Hub - Internal Only > Notes)."""
    hub = B.Board(g.h)
    hub.ensure()
    roles = hub.roles()
    board["roles"], board["hub"] = roles, hub
    for (kind, rid, _ms), it in hub.notes({"incident-status", "incident-updater"}):
        note = hub.read_note(it) or {}
        email, display = B.saved_by(it)
        row = log.find(rid)
        upd, why = B.check_incident_note(kind, note, email, roles, row)
        if why:
            result = why
        elif kind == "incident-updater":
            log.write(row, {"board_updater": upd["board_updater"]})
            result = "done: updater set" if upd["board_updater"] else "done: updater cleared"
        else:
            stamp = now_stamp()
            name = roles["names"].get(email) or display or email
            prev = s(row.get("status_updates"))
            notes = s(row.get("notes"))
            log.write(row, {"status_updates": (prev + "\n" if prev else "") + B.status_line(stamp, name, upd["status_text"]),
                            "notes": (notes + "\n" if notes else "") + f"{stamp}: Status update from {name}: {upd['status_text']}"})
            result = "done: status posted"
        print(f" Board note {kind} for {rid}: {result.split(':')[0]}")
        results.insert(0, {"report_id": rid, "at": now_stamp(), "result": result, "note": it.get("name", "")})
        hub.file_note(it, note, result)


def board_view(g, log, board):
    """incidents.json for the board page: the reports (no reporter contact details or Clerk's notes),
       their status lines, who may post them, and the board members staff can pick from."""
    hub, roles = board.get("hub"), board.get("roles")
    if not hub:
        hub = B.Board(g.h)
        hub.ensure()
        roles = hub.roles()
    reports = []
    for r in log.rows[:200]:
        v = {k: s(r.get(k)) for k in BOARD_FIELDS}
        d = as_date(r.get("incident_date"))
        v["incident_date"] = d.isoformat() if d else v["incident_date"]
        up = B.norm_email(r.get("board_updater"))
        v["updater"] = up
        v["updater_name"] = roles["names"].get(up, "") if up else ""
        v["status_updates"] = B.parse_status_lines(r.get("status_updates"))
        reports.append(v)
    hub.write("incidents.json", {"generated": now_stamp(), "members": B.board_members(roles),
                                 "status_max": B.STATUS_MAX, "reports": reports})


def main():
    print("Incident reports run" + (" (dry run)" if DRY_RUN else ""))
    g = Graph()
    g.ensure_base()
    for parts in ([INCOMING], [INCOMING, PROCESSED], [INCOMING, REJECTED], [NOTES], [NOTES, NOTES_DONE], [REPORTS]):
        g.ensure_folder(*parts)
    log = Log(g)
    alerts, results = [], []
    board = {}
    steps = (("hub notes", lambda: process_notes(g, log, results)),
             ("board notes", lambda: board_notes(g, log, results, board)),
             ("intake", lambda: intake(g, log, alerts)),
             ("clerk email", lambda: clerk_email(g, log, alerts)),
             ("teams", lambda: post_chat(g, log)),
             ("hub view", lambda: write_view(g, log, results)),
             ("board view", lambda: board_view(g, log, board)))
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
