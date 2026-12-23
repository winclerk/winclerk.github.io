"""
agenda_distribute.py: emails and prints the Town Board meeting agenda for the Clerk Hub.

No Claude, no API credits: the Clerk Hub's Agenda tab saves a small note in SharePoint,
starts a GitHub run (through Make), and this script does the rest with Microsoft Graph.

WHERE THINGS LIVE (SharePoint, System Status site > Documents > Agenda Distribution):
  agenda-<kind>-<time>.json      notes from the Clerk Hub, waiting to be done
  Processed/                     each note, filed with its result once done
  Print sets/                    "Print set - <agenda> (12 copies).pdf": one Print = all copies
                                 ("Print two-sided: yes" in the settings starts each copy on a new sheet)
  Agenda email settings.txt      who gets the agenda (To / CC), copies to print, signature,
                                 and who is invited to a Teams meeting the hub sets up (Invite:)
  Test copies/                   filled-in agenda copies from "Try it on a test copy"
  sent-log.json                  what was sent and when (stops the same agenda going twice)

NOTE KINDS (kind is in the file name and the note):
  test   emails the agenda ONLY to SEND_FROM (the Clerk), so you can check it first.
  send   emails the agenda to the To / CC people in the settings file, then makes the
         print set. Refused if a To / CC line isn't a complete address, or if this same
         version of the agenda was already sent (unless the note says "resend": true).
  print  only makes the print set.
  meeting / meetingtest   set up the Teams meeting and put its join details in the Word draft:
         see agenda_meeting.py (needs Calendars.ReadWrite for the Clerk's mailbox).

FROM A WORD DRAFT (the note has draft_id, or draft_link, in place of item_id):
  The draft is a Word file in "Next Meeting/Internal Only" named like
  Agenda_RTBM_20261214_DRAFT.docx (or already without _DRAFT). Microsoft turns it into a PDF.
  send   renames the Word file to Agenda_RTBM_20261214.docx (it stays in Internal Only), saves
         Agenda_RTBM_20261214.pdf in Next Meeting (replacing an older PDF of that name), then
         emails and prints that PDF as above. Refused if this same version of the draft was
         already sent, or if Internal Only already holds a different Agenda_RTBM_20261214.docx.
  test   emails the PDF only to the Clerk; renames and saves nothing.
  print  makes the print set from the PDF; renames and saves nothing.
  draft_link may be any SharePoint link to the file (Copy link, or the address bar in Word);
  it is used only to find the file, and only a file in Internal Only is ever used.

THE AGENDA must be a PDF whose name starts with "Agenda" (never a Template_ file) in the
Town Board site's "All Town Board Files/Next Meeting" folder. A test or a print may use an
agenda anywhere under "All Town Board Files" (handy when Next Meeting is empty).
Recipients ALWAYS come from the settings file, never from a note.

HOW IT STARTS (agenda_distribute.yml):
  - right after every "Dog license emails and certificates" run (the hub starts that run
    through Make's "Portal sync" scenario with workflow = dog_licenses.yml),
  - every hour at :15 on weekdays during the work day as a backup, and on demand from the
    Actions tab.
  With no notes waiting it reads one folder and stops (a few seconds).

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public. This script
never commits anything and never prints an email address, a subject or a message; it prints
note names, file names and counts only.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets).
DRY_RUN=1 reads everything and builds the email and the print set, but sends, saves and
moves nothing.
"""

import base64
import io
import json
import os
import re
import sys
import urllib.parse
import time
from datetime import datetime, timedelta, timezone
from html import escape

import requests

import agenda_meeting as MT

# ── Settings (successor-editable) ─────────────────────────────────────
HOST            = "townofwinchester54557.sharepoint.com"
STATUS_SITE     = "/sites/SystemStatus"            # where the notes and settings live
WORK_FOLDER     = "Agenda Distribution"            # in that site's Documents library
PROCESSED       = "Processed"
PRINT_FOLDER    = "Print sets"
SETTINGS_FILE   = "Agenda email settings.txt"
SENT_LOG        = "sent-log.json"
TEST_COPIES     = "Test copies"
# Where the agendas live: the Documents library that holds "All Town Board Files" (found by its
# drive ID, the same ID the Clerk Hub uses; Graph > /drives/<id> shows it if it ever changes).
BOARD_DRIVE     = "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV"
BOARD_ROOT      = "All Town Board Files"
NEXT_MEETING    = "All Town Board Files/Next Meeting"
DRAFT_FOLDER    = "All Town Board Files/Next Meeting/Internal Only"
SEND_FROM       = "luke@winchester.wi.gov"         # Clerk mailbox; tests go only here
DEFAULT_COPIES  = 12
MAX_COPIES      = 50
MAX_ATTACH      = 3 * 1024 * 1024                  # Graph sendMail takes about 3 MB of attachment
MAX_SUBJECT     = 150
MAX_MESSAGE     = 3000
LOG_KEEP        = 60                               # entries kept in sent-log.json
CENTRAL_TZ      = "America/Chicago"

GRAPH   = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"

NOTE_RE   = re.compile(r"^agenda-(test|send|print|meeting|meetingtest)-\d{10,15}\.json$")
MEETING_KINDS = ("meeting", "meetingtest")
AGENDA_RE = re.compile(r"^agenda[ _-].*\.pdf$", re.IGNORECASE)
EMAIL_RE  = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
ITEM_RE   = re.compile(r"^[A-Za-z0-9!]{10,80}$")
# Agenda_RTBM_20261214_DRAFT.docx -> Agenda_RTBM_20261214 (R/S/A... TBM, any meeting letters)
DRAFT_RE  = re.compile(r"^(Agenda_[A-Za-z]{1,4}TBM_20\d{6})(_DRAFT)?\.docx$", re.IGNORECASE)
MAX_LINK  = 2000


# ── Pure helpers (tested in tools/test_agenda_distribute.py) ──────────
def parse_settings(text):
    """Settings file text -> dict(to, cc, copies, two_sided, signature, problems)."""
    out = {"to": [], "cc": [], "invite": [], "cohosts": [], "copies": DEFAULT_COPIES, "two_sided": False, "signature": [],
           "problems": [], "invite_problems": []}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key, val = key.strip().lower(), val.strip()
        if key in ("to", "cc"):
            out[key].append(val)
            if not EMAIL_RE.match(val):
                out["problems"].append(f"{key.upper()} line is not a complete email address")
        elif key == "invite":
            if EMAIL_RE.match(val):
                if val.lower() not in (x.lower() for x in out["invite"]):
                    out["invite"].append(val)
            else:
                out["invite_problems"].append("an Invite line is not a complete email address")
        elif key == "co-organizer":
            if EMAIL_RE.match(val):
                if val.lower() not in (x.lower() for x in out["cohosts"]):
                    out["cohosts"].append(val)
            else:
                out["invite_problems"].append("a Co-organizer line is not a complete email address")
        elif key == "copies to print":
            if re.fullmatch(r"\d{1,3}", val) and 1 <= int(val) <= MAX_COPIES:
                out["copies"] = int(val)
            else:
                out["problems"].append(f"Copies to print must be a number from 1 to {MAX_COPIES}")
        elif key == "print two-sided":
            out["two_sided"] = val.lower() in ("yes", "y", "true", "1")
        elif key == "signature":
            out["signature"].append(val)
    seen, to = set(), []
    for a in out["to"]:
        if a.lower() not in seen:
            seen.add(a.lower()); to.append(a)
    cc = []
    for a in out["cc"]:
        if a.lower() not in seen:
            seen.add(a.lower()); cc.append(a)
    out["to"], out["cc"] = to, cc
    if not out["to"]:
        out["problems"].append("no To address")
    return out


def check_note(name, note):
    """(clean note, None) or (None, why it was refused). Recipients never come from a note."""
    m = NOTE_RE.match(name or "")
    if not m:
        return None, "unknown file name"
    if not isinstance(note, dict):
        return None, "not a note"
    kind = str(note.get("kind") or "")
    if kind != m.group(1):
        return None, "kind does not match the file name"
    item = str(note.get("item_id") or "")
    draft = str(note.get("draft_id") or "")
    link = str(note.get("draft_link") or "").strip()
    if draft or link:
        item = ""
        if draft and not ITEM_RE.match(draft):
            return None, "missing Word draft"
        if not draft and not draft_link_ok(link):
            return None, "the link isn't a Town SharePoint link"
    elif kind in MEETING_KINDS:
        return None, "a Teams meeting is set up from a Word draft only"
    elif not ITEM_RE.match(item):
        return None, "missing agenda file"
    subject = " ".join(str(note.get("subject") or "").split())
    message = str(note.get("message") or "").replace("\r\n", "\n").replace("\r", "\n")
    if len(subject) > MAX_SUBJECT:
        return None, "subject is too long"
    if len(message) > MAX_MESSAGE:
        return None, "message is too long"
    return {"kind": kind, "item_id": item, "draft_id": draft, "draft_link": link if not draft else "",
            "subject": subject, "message": message.strip(), "resend": note.get("resend") is True,
            "length_minutes": note.get("length_minutes")}, None


def draft_link_ok(link):
    if not link or len(link) > MAX_LINK or re.search(r"[\s\"'<>]", link):
        return False
    u = urllib.parse.urlsplit(link)
    return u.scheme == "https" and u.hostname == HOST


def name_from_link(link):
    """The file name a SharePoint link carries, if any: ?file=<name> (Word in the browser) or the
    last part of a path link. Sharing links (/:w:/...) carry none."""
    u = urllib.parse.urlsplit(link)
    q = urllib.parse.parse_qs(u.query)
    for key in ("file", "File"):
        if q.get(key):
            return q[key][0].strip()
    last = urllib.parse.unquote(u.path.rsplit("/", 1)[-1])
    return last if last.lower().endswith(".docx") else ""


def draft_final(name):
    """'Agenda_RTBM_20261214_DRAFT.docx' -> 'Agenda_RTBM_20261214' (None if not an agenda draft)."""
    m = DRAFT_RE.match(name or "")
    return m.group(1) if m else None


def share_token(link):
    return "u!" + base64.urlsafe_b64encode(link.encode("utf-8")).decode("ascii").rstrip("=")


def meeting_date(filename):
    """Agenda_RTBM_20261214.pdf -> datetime(2026, 12, 14) or None."""
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", filename or "")
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def default_subject(filename):
    """Same wording the Clerk uses by hand: 'Winchester Agenda - 11/9/26'."""
    d = meeting_date(filename)
    kind = "Special Meeting Agenda" if re.search(r"STBM|special", filename or "", re.IGNORECASE) else "Agenda"
    if not d:
        return f"Winchester {kind}"
    return f"Winchester {kind} - {d.month}/{d.day}/{d.year % 100:02d}"


def default_message(now=None):
    hour = (now or central_now()).hour
    hello = "Good morning," if hour < 12 else "Good afternoon," if hour < 17 else "Good evening,"
    return f"{hello}\n\nPlease see attached.\n\nThanks,"


FONT = "font-family:Aptos,Calibri,Helvetica,sans-serif;font-size:12pt;color:#000"
# Matches Luke's own Outlook signature: Electrolize, name and title bold, teal links.
SIG_FONT = "font-family:Electrolize,Aptos,Calibri,Helvetica,sans-serif;font-size:12pt;color:#000"
TEAL = "#00505a"
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def signature_html(lines):
    out = []
    for i, line in enumerate(lines):
        if " | " in line:
            words, url = line.split(" | ", 1)
            url = url.strip()
            if re.match(r"^https://[^\s\"'<>]+$", url):
                # a blank line before the booking link, as in Outlook
                out.append(f'<br><a href="{escape(url, quote=True)}" style="color:{TEAL}"><b>{escape(words.strip())}</b></a>')
                continue
            line = words
        line = line.strip()
        if EMAIL_RE.match(line):
            addr = escape(line, quote=True)
            out.append(f'<a href="mailto:{addr}" style="color:{TEAL};text-decoration:none">{escape(line)}</a>')
            continue
        text = escape(line)
        out.append(f"<b>{text}</b>" if i < 2 else text)
    return "<br>".join(out)


def email_html(message, signature):
    body = "<br>".join(escape(l) for l in message.split("\n"))
    sig = signature_html(signature)
    return (f'<div style="{FONT}">{body}</div>'
            + (f'<div style="{SIG_FONT};margin-top:14px">{sig}</div>' if sig else ""))


def is_agenda(name):
    return bool(AGENDA_RE.match(name or "")) and "template" not in (name or "").lower()


def parent_path(item):
    """'All Town Board Files/Next Meeting' from a driveItem's parentReference.path."""
    p = ((item or {}).get("parentReference") or {}).get("path") or ""
    p = urllib.parse.unquote(p)
    return p.split("root:", 1)[1].strip("/") if "root:" in p else ""


def where_ok(kind, item):
    """Real sends need the agenda in Next Meeting; tests and prints may use any Town Board file."""
    p = parent_path(item)
    if kind == "send":
        return p == NEXT_MEETING
    return p == BOARD_ROOT or p.startswith(BOARD_ROOT + "/")


def already_sent(log, item):
    ctag = item.get("cTag") or item.get("eTag") or ""
    for e in (log or {}).get("sends", []):
        if e.get("item_id") == item.get("id") and e.get("version") == ctag and e.get("kind") == "send":
            return e
    return None


def draft_already_sent(log, draft):
    ctag = draft.get("cTag") or ""
    for e in (log or {}).get("sends", []):
        if (e.get("kind") == "send" and e.get("draft_id") == draft.get("id")
                and ctag and e.get("draft_version") == ctag):
            return e
    return None


def build_print_set(pdf_bytes, copies, two_sided=False):
    """One PDF holding the agenda `copies` times. Two-sided: a blank page after each odd-length copy
    so every copy starts on a new sheet."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(pdf_bytes))
    n = len(reader.pages)
    if n == 0:
        raise ValueError("the agenda PDF has no pages")
    writer = PdfWriter()
    for c in range(copies):
        for page in reader.pages:
            writer.add_page(page)
        if two_sided and n % 2 == 1 and c < copies - 1:
            box = reader.pages[-1].mediabox
            writer.add_blank_page(width=float(box.width), height=float(box.height))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), n


def print_name(agenda_name, copies):
    stem = re.sub(r"\.pdf$", "", agenda_name, flags=re.IGNORECASE)
    stem = re.sub(r"[^A-Za-z0-9 ._-]+", "", stem)[:80] or "Agenda"
    return f"Print set - {stem} ({copies} copies).pdf"


def central_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(CENTRAL_TZ))
    except Exception:
        return datetime.now()


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Graph ─────────────────────────────────────────────────────────────
class Graph:
    def __init__(self):
        r = requests.post(
            f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
            data={"client_id": os.environ["AZURE_CLIENT_ID"], "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                  "grant_type": "client_credentials", "scope": "https://graph.microsoft.com/.default"},
            timeout=60)
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.status_drive = self.get(f"/sites/{HOST}:{STATUS_SITE}:/drive", {"$select": "id"})["id"]
        self.board_drive = BOARD_DRIVE

    def get(self, path, params=None, raw=False):
        r = requests.get(GRAPH + path, headers=self.h, params=params, timeout=120)
        if raw:
            return r
        r.raise_for_status()
        return r.json()

    def work_url(self, *parts):
        p = "/".join(urllib.parse.quote(x, safe="") for x in (WORK_FOLDER,) + parts)
        return f"/drives/{self.status_drive}/root:/{p}:"

    def read_text(self, *parts):
        r = self.get(self.work_url(*parts) + "/content", raw=True)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content.decode("utf-8-sig", errors="replace")

    def put(self, parts, data, ctype):
        if DRY_RUN:
            print(f"   [dry run] would save {'/'.join(parts)} ({len(data)} bytes)")
            return {}
        r = requests.put(GRAPH + self.work_url(*parts) + "/content",
                         headers=dict(self.h, **{"Content-Type": ctype}), data=data, timeout=180)
        r.raise_for_status()
        return r.json()

    def delete(self, item_id):
        if DRY_RUN:
            return
        requests.delete(f"{GRAPH}/drives/{self.status_drive}/items/{item_id}", headers=self.h, timeout=60)

    def waiting_notes(self):
        r = self.get(self.work_url() + "/children", {"$select": "id,name,file", "$top": "200"}, raw=True)
        if r.status_code == 404:
            print(f"No '{WORK_FOLDER}' folder in {STATUS_SITE}; nothing to do.")
            return []
        r.raise_for_status()
        notes = [i for i in r.json().get("value", []) if "file" in i and NOTE_RE.match(i.get("name", ""))]
        return sorted(notes, key=lambda i: int(re.findall(r"\d+", i["name"])[-1]))

    def agenda(self, item_id):
        r = self.get(f"/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}",
                     {"$select": "id,name,size,file,cTag,eTag,parentReference,webUrl"}, raw=True)
        if r.status_code in (400, 404):
            return None
        r.raise_for_status()
        return r.json()

    def board_item(self, path_or_id, by_path=False):
        sel = {"$select": "id,name,size,file,cTag,eTag,parentReference,webUrl"}
        if by_path:
            p = "/".join(urllib.parse.quote(x, safe="") for x in path_or_id.split("/"))
            r = self.get(f"/drives/{self.board_drive}/root:/{p}", sel, raw=True)
        else:
            r = self.get(f"/drives/{self.board_drive}/items/{urllib.parse.quote(path_or_id, safe='!')}", sel, raw=True)
        if r.status_code in (400, 404):
            return None
        r.raise_for_status()
        return r.json()

    def find_draft(self, draft_id, link):
        """The Word draft, by id or by link. Only ever returns a file in the Board drive."""
        if draft_id:
            return self.board_item(draft_id)
        r = self.get(f"/shares/{share_token(link)}/driveItem",
                     {"$select": "id,name,parentReference"}, raw=True)
        if r.ok:
            got = r.json()
            if (got.get("parentReference") or {}).get("driveId") == self.board_drive:
                return self.board_item(got["id"])
        name = name_from_link(link)
        if name and "/" not in name:
            return self.board_item(DRAFT_FOLDER + "/" + name, by_path=True)
        return None

    def as_pdf(self, item_id):
        r = self.get(f"/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}/content",
                     {"format": "pdf"}, raw=True)
        r.raise_for_status()
        return r.content

    def rename_board(self, item_id, new_name):
        if DRY_RUN:
            print("   [dry run] would rename the Word draft")
            return True
        r = requests.patch(f"{GRAPH}/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}"
                           "?@microsoft.graph.conflictBehavior=fail",
                           headers=dict(self.h, **{"Content-Type": "application/json"}),
                           json={"name": new_name}, timeout=60)
        return r.ok

    def save_to_next_meeting(self, name, data):
        if DRY_RUN:
            print(f"   [dry run] would save {name} in Next Meeting ({len(data)} bytes)")
            return {"id": "DRYRUN", "name": name, "cTag": "dry", "webUrl": ""}
        p = "/".join(urllib.parse.quote(x, safe="") for x in (NEXT_MEETING + "/" + name).split("/"))
        r = requests.put(f"{GRAPH}/drives/{self.board_drive}/root:/{p}:/content",
                         headers=dict(self.h, **{"Content-Type": "application/pdf"}), data=data, timeout=180)
        r.raise_for_status()
        return r.json()

    def agenda_bytes(self, item_id):
        r = self.get(f"/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}/content", raw=True)
        r.raise_for_status()
        return r.content

    # ── calendar (Teams meeting step; needs Calendars.ReadWrite for SEND_FROM) ──
    def calendar_ok(self):
        r = self.get(f"/users/{SEND_FROM}/calendar", {"$select": "id"}, raw=True)
        return r.status_code

    def events_at(self, start_utc):
        """Events on the Clerk's calendar overlapping the minute the meeting starts (times in UTC)."""
        a = (start_utc - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        b = (start_utc + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        r = requests.get(f"{GRAPH}/users/{SEND_FROM}/calendarView",
                         headers=dict(self.h, Prefer='outlook.timezone="UTC"'),
                         params={"startDateTime": a, "endDateTime": b, "$top": "50",
                                 "$select": "id,subject,start,isCancelled,onlineMeeting,isOnlineMeeting"},
                         timeout=60)
        r.raise_for_status()
        return r.json().get("value", [])

    def event(self, event_id):
        r = requests.get(f"{GRAPH}/users/{SEND_FROM}/events/{urllib.parse.quote(event_id, safe='')}",
                         headers=dict(self.h, Prefer='outlook.timezone="UTC"'),
                         params={"$select": "id,subject,start,isCancelled,onlineMeeting,body,webLink"}, timeout=60)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def create_event(self, payload):
        """Makes the event; Outlook sends the invites to its attendees. Returns the event or None."""
        if DRY_RUN:
            print(f"   [dry run] would make a Teams meeting with {len(payload['attendees'])} invited")
            return None
        r = requests.post(f"{GRAPH}/users/{SEND_FROM}/events",
                          headers=dict(self.h, **{"Content-Type": "application/json"}), json=payload, timeout=120)
        if r.status_code != 201:
            print(f"   ! making the meeting failed ({r.status_code})")
            return None
        return r.json()

    def organizer_id(self, join_url):
        """Teams' onlineMeetings API wants the Clerk's user ID (a GUID), not the address. The join link
        carries it (context Oid); otherwise ask Graph."""
        oid = MT.organizer_oid(join_url)
        if oid:
            return oid
        r = self.get(f"/users/{SEND_FROM}", {"$select": "id"}, raw=True)
        return r.json().get("id", "") if r.ok else ""

    def find_online_meeting(self, join_url, meeting_id=""):
        """GET onlineMeetings by join link, or by Meeting ID if Teams won't take the link."""
        self.oid = self.organizer_id(join_url) or SEND_FROM
        flt = "JoinWebUrl eq '" + join_url.replace("'", "''") + "'"
        r = requests.get(f"{GRAPH}/users/{self.oid}/onlineMeetings", headers=self.h, params={"$filter": flt}, timeout=60)
        if (r.status_code == 400 or (r.ok and not r.json().get("value"))) and meeting_id:
            mid = re.sub(r"\D", "", meeting_id)
            r = requests.get(f"{GRAPH}/users/{self.oid}/onlineMeetings", headers=self.h, timeout=60,
                             params={"$filter": f"joinMeetingIdSettings/joinMeetingId eq '{mid}'"})
        return r

    def set_cohosts(self, join_url, addresses, meeting_id=""):
        """Makes these people co-organizers of the Teams meeting behind join_url (they keep their invite).
        Needs OnlineMeetings.ReadWrite.All plus a Teams application access policy for SEND_FROM.
        Returns 'ok', 'not_allowed' or 'failed'."""
        if DRY_RUN:
            print(f"   [dry run] would make {len(addresses)} co-organizer(s)")
            return "ok"
        r = self.find_online_meeting(join_url, meeting_id)
        if r.status_code in (401, 403):
            return "not_allowed"
        if not r.ok or not r.json().get("value"):
            print(f"   ! couldn't find the Teams meeting to set co-organizers ({r.status_code})")
            return "failed"
        meeting = r.json()["value"][0]
        people = MT.with_cohosts(((meeting.get("participants") or {}).get("attendees") or []), addresses)
        for role in ("coorganizer", "presenter"):
            body = {"participants": {"attendees": [dict(p, role=role) if p.get("_set") else p for p in people]}}
            for p in body["participants"]["attendees"]:
                p.pop("_set", None)
            r = requests.patch(f"{GRAPH}/users/{self.oid}/onlineMeetings/{urllib.parse.quote(meeting['id'], safe='')}",
                               headers=dict(self.h, **{"Content-Type": "application/json"}), json=body, timeout=60)
            if r.ok:
                return "ok" if role == "coorganizer" else "presenter"
            if r.status_code in (401, 403):
                return "not_allowed"
        print(f"   ! setting co-organizers failed ({r.status_code})")
        return "failed"

    def board_file(self, item_id):
        """(bytes, eTag) of a Board drive file."""
        meta = self.board_item(item_id)
        r = self.get(f"/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}/content", raw=True)
        r.raise_for_status()
        return r.content, (meta or {}).get("eTag") or ""

    def replace_board_file(self, item_id, data, etag):
        """Saves new contents over a Board drive file, only if nobody changed it meanwhile.
        Returns 'ok', 'changed' (someone saved it meanwhile) or 'locked' (open in Word)."""
        if DRY_RUN:
            print(f"   [dry run] would save the filled-in Word draft ({len(data)} bytes)")
            return "ok"
        h = dict(self.h, **{"Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"})
        if etag:
            h["If-Match"] = etag
        r = requests.put(f"{GRAPH}/drives/{self.board_drive}/items/{urllib.parse.quote(item_id, safe='!')}/content",
                         headers=h, data=data, timeout=180)
        if r.status_code in (200, 201):
            return "ok"
        if r.status_code == 412:
            return "changed"
        if r.status_code == 423:
            return "locked"
        r.raise_for_status()
        return "changed"

    def next_meeting_url(self):
        it = self.board_item(NEXT_MEETING, by_path=True)
        return (it or {}).get("webUrl") or ""

    def send_mail(self, to, cc, subject, html, filename, data):
        if DRY_RUN:
            print(f"   [dry run] would email {len(to)} To / {len(cc)} CC with {filename}")
            return True
        msg = {"subject": subject, "body": {"contentType": "HTML", "content": html},
               "toRecipients": [{"emailAddress": {"address": a}} for a in to],
               "ccRecipients": [{"emailAddress": {"address": a}} for a in cc],
               "attachments": [{"@odata.type": "#microsoft.graph.fileAttachment", "name": filename,
                                "contentType": "application/pdf",
                                "contentBytes": base64.b64encode(data).decode("ascii")}]}
        r = requests.post(f"{GRAPH}/users/{SEND_FROM}/sendMail",
                          headers=dict(self.h, **{"Content-Type": "application/json"}),
                          json={"message": msg, "saveToSentItems": True}, timeout=120)
        if r.status_code == 202:
            return True
        print(f"   ! send failed ({r.status_code})")
        return False


# ── One note ──────────────────────────────────────────────────────────
def from_draft(g, settings, log, note):
    """Word draft -> (item, name, pdf bytes, extra log fields, partial result) or (None, ..., result)."""
    kind = note["kind"]
    draft = g.find_draft(note["draft_id"], note["draft_link"])
    if not draft or "file" not in draft:
        return None, None, None, None, {"result": "refused: the Word draft wasn't found (moved, deleted, or not a Town Board file?)"}
    dname = draft.get("name", "")
    res = {"draft": dname, "draft_url": draft.get("webUrl", ""), "draft_id": draft["id"]}
    final = draft_final(dname)
    if not final:
        res["result"] = "refused: the Word file's name must look like Agenda_RTBM_20261214_DRAFT.docx"
        return None, None, None, None, res
    if parent_path(draft) != DRAFT_FOLDER:
        res["result"] = "refused: the Word draft must be in Next Meeting > Internal Only"
        return None, None, None, None, res
    if kind == "send":
        if settings["problems"]:
            res["result"] = "refused: fix Agenda email settings.txt first (" + "; ".join(sorted(set(settings["problems"]))) + ")"
            return None, None, None, None, res
        prev = draft_already_sent(log, draft)
        if prev and not note["resend"]:
            res["result"] = "refused: this version of the draft was already sent " + prev.get("sent_central", "")
            res["already_sent"] = prev.get("sent_central", "")
            return None, None, None, None, res
        word_name = final + ".docx"
        if dname != word_name:
            clash = g.board_item(DRAFT_FOLDER + "/" + word_name, by_path=True)
            if clash and clash.get("id") != draft["id"]:
                res["result"] = f"refused: Internal Only already has {word_name}; rename or move that one first"
                return None, None, None, None, res
    data = g.as_pdf(draft["id"])
    if not data.startswith(b"%PDF"):
        res["result"] = "failed: Microsoft couldn't turn the Word draft into a PDF"
        return None, None, None, None, res
    pdf_name = final + ".pdf"
    extra = {"draft_id": draft["id"], "draft_version": draft.get("cTag") or ""}
    if kind != "send":
        print(f"   {kind}: made {pdf_name} from the Word draft (not saved)")
        return {"id": draft["id"], "name": pdf_name}, pdf_name, data, extra, res
    if len(data) > MAX_ATTACH:
        res["result"] = "refused: the agenda PDF is over 3 MB, too big to attach; nothing was renamed or saved"
        return None, None, None, None, res
    if dname != final + ".docx":
        if not g.rename_board(draft["id"], final + ".docx"):
            res["result"] = "failed: SharePoint didn't rename the Word draft; nothing was saved or sent"
            return None, None, None, None, res
        res["draft"] = final + ".docx"
    saved = g.save_to_next_meeting(pdf_name, data)
    res.update({"published": pdf_name, "file_url": saved.get("webUrl", ""), "item_id": saved.get("id", "")})
    print(f"   send: {pdf_name} saved in Next Meeting" + (" (Word draft renamed)" if res["draft"] != dname else ""))
    return saved, pdf_name, data, extra, res


def do_meeting(g, settings, log, note, wait=10):
    """Teams meeting for a Word draft: find it on the Clerk's calendar or make it (and invite),
    then put the join details in the draft (meetingtest: in a test copy, nobody invited)."""
    test = note["kind"] == "meetingtest"
    draft = g.find_draft(note["draft_id"], note["draft_link"])
    if not draft or "file" not in draft:
        return {"result": "refused: the Word draft wasn't found (moved, deleted, or not a Town Board file?)"}
    dname = draft.get("name", "")
    res = {"draft": dname, "draft_url": draft.get("webUrl", ""), "draft_id": draft["id"]}
    final = draft_final(dname)
    if not final:
        res["result"] = "refused: the Word file's name must look like Agenda_RTBM_20261214_DRAFT.docx"
        return res
    if parent_path(draft) != DRAFT_FOLDER:
        res["result"] = "refused: the Word draft must be in Next Meeting > Internal Only"
        return res
    if not test and settings["invite_problems"]:
        res["result"] = "refused: fix the Invite lines in Agenda email settings.txt first"
        return res
    data, etag = g.board_file(draft["id"])
    try:
        text = MT.docx_text(data)
    except Exception:  # noqa: BLE001 (not a Word file we can read)
        res["result"] = "refused: the draft couldn't be read as a Word file"
        return res
    start = MT.meeting_start(text, meeting_date(dname))
    if not start:
        res["result"] = ("refused: the draft needs the meeting's day and time under the heading, like "
                         "\"Wednesday, December 23, 2026 at 10:00 AM\", on the date in the file name")
        return res
    if start <= central_now().replace(tzinfo=None):
        res["result"] = "refused: the meeting time in the draft has already passed"
        return res
    code = g.calendar_ok()
    if code in (401, 403):
        res["result"] = "refused: the Town's GitHub app isn't allowed to use your calendar yet (Calendars.ReadWrite)"
        return res
    if code >= 400:
        res["result"] = f"failed: Outlook didn't answer ({code}); nothing was changed"
        return res
    start_utc = MT.to_utc(start)
    minutes = MT.clean_length(note.get("length_minutes"), dname)
    res.update({"meeting_start": start.strftime("%a %b %-d, %Y %-I:%M %p"), "length_minutes": minutes})
    ev, how = None, ""
    if not test:
        hit, why = MT.pick_existing(g.events_at(start_utc), start_utc)
        if why:
            res["result"] = "refused: " + why
            return res
        if hit:
            ev, how = g.event(hit["id"]), "found"
    if ev is None:
        if not test and not settings["invite"]:
            res["result"] = "refused: add Invite: lines to Agenda email settings.txt (who gets the Teams invite) first"
            return res
        payload = MT.event_payload(MT.meeting_title(dname), start, minutes, MT.meeting_place(text),
                                   settings["invite"], g.next_meeting_url(), test=test)
        made = g.create_event(payload)
        if DRY_RUN:
            res["result"] = "done: dry run, nothing made or saved"
            return res
        if not made:
            res["result"] = "failed: Outlook didn't make the Teams meeting; nothing was sent or changed"
            return res
        how = "made"
        log.setdefault("meetings", []).append({"draft_id": draft["id"], "event_id": made.get("id", ""),
                                               "start": start.isoformat(), "test": test, "made": utc_now(),
                                               "invited": len(payload["attendees"])})
        res["invited"] = len(payload["attendees"])
        ev = made
        for _ in range(6):                 # Teams can take a moment to add the Meeting ID to the invite
            if all(MT.join_details(ev)[:2]):
                break
            time.sleep(wait)
            ev = g.event(made["id"]) or ev
    url, meeting_id, passcode = MT.join_details(ev)
    if how == "made" and not test and settings["cohosts"] and url:
        res["cohosts"] = g.set_cohosts(url, settings["cohosts"], meeting_id)
        res["cohost_count"] = len(settings["cohosts"])
    res.update({"meeting": how, "meeting_url": ev.get("webLink", ""), "meeting_id_found": bool(meeting_id),
                "passcode_found": bool(passcode)})
    if not url:
        res["result"] = ("failed: the Teams meeting is on your calendar, but Teams gave no join link yet; "
                         "nothing in the draft was changed. Try again in a few minutes")
        return res
    new, why = MT.fill_join_info(data, url, meeting_id, passcode)
    if why:
        res["result"] = "refused: " + why + " (the meeting is on your calendar; add the link by hand)"
        return res
    if test:
        saved = g.put((TEST_COPIES, final + "_TEST.docx"), new,
                      "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        res["test_copy_url"] = saved.get("webUrl", "")
        res["result"] = "done: test meeting made (nobody invited) and test copy saved"
        return res
    st = g.replace_board_file(draft["id"], new, etag)
    if st == "locked":
        res["result"] = ("failed: the Word draft is open for editing, so it couldn't be saved. The meeting is set; "
                         "close the draft and press Set up Teams meeting again (it reuses the same meeting)")
        return res
    if st == "changed":
        res["result"] = ("failed: the Word draft changed while this ran. The meeting is set; "
                         "press Set up Teams meeting again (it reuses the same meeting)")
        return res
    res["result"] = ("done: Teams meeting made, invites sent, and join details added to the draft" if how == "made"
                     else "done: used the Teams meeting already on your calendar and added its join details to the draft")
    return res


def do_note(g, settings, log, note):
    """Returns the result dict written into the Processed note."""
    kind = note["kind"]
    if kind in MEETING_KINDS:
        return do_meeting(g, settings, log, note)
    if note.get("draft_id") or note.get("draft_link"):
        item, name, data, extra, res = from_draft(g, settings, log, note)
        if item is None:
            return res
        return finish(g, settings, log, note, item, name, data, res, extra)
    item = g.agenda(note["item_id"])
    if not item or "file" not in item:
        return {"result": "refused: the agenda file wasn't found (moved or deleted?)"}
    name = item.get("name", "")
    res = {"file": name, "file_url": item.get("webUrl", "")}
    if not is_agenda(name):
        res["result"] = "refused: not an agenda PDF (the name must start with Agenda and end in .pdf)"
        return res
    if not where_ok(kind, item):
        res["result"] = ("refused: a real send needs the agenda in Next Meeting" if kind == "send"
                         else "refused: the agenda must be in All Town Board Files")
        return res
    if kind == "send":
        if settings["problems"]:
            res["result"] = "refused: fix Agenda email settings.txt first (" + "; ".join(sorted(set(settings["problems"]))) + ")"
            return res
        prev = already_sent(log, item)
        if prev and not note["resend"]:
            res["result"] = "refused: this version was already sent " + prev.get("sent_central", "")
            res["already_sent"] = prev.get("sent_central", "")
            return res

    data = g.agenda_bytes(item["id"])
    if not data.startswith(b"%PDF"):
        res["result"] = "refused: the file isn't a PDF"
        return res
    return finish(g, settings, log, note, item, name, data, res, {})


def finish(g, settings, log, note, item, name, data, res, extra):
    """Email (test / send) and print set (send / print) for an agenda PDF already in hand."""
    kind = note["kind"]
    if kind in ("test", "send"):
        if len(data) > MAX_ATTACH:
            res["result"] = "refused: the agenda PDF is over 3 MB, too big to attach"
            return res
        subject = note["subject"] or default_subject(name)
        message = note["message"] or default_message()
        html = email_html(message, settings["signature"])
        if kind == "test":
            to, cc = [SEND_FROM], []
            subject = "[TEST] " + subject
        else:
            to, cc = settings["to"], settings["cc"]
        if not g.send_mail(to, cc, subject, html, name, data):
            res["result"] = ("failed: the PDF is saved in Next Meeting, but Microsoft didn't accept the email; "
                             "nothing was sent. Use Send to the board on the PDF" if res.get("published")
                             else "failed: Microsoft didn't accept the email; nothing was sent")
            return res
        stamp = central_now().strftime("%b %-d, %-I:%M %p")
        res.update({"sent_central": stamp, "to_count": len(to), "cc_count": len(cc), "subject": subject})
        entry = {"kind": kind, "item_id": item["id"], "file": name,
                 "version": item.get("cTag") or item.get("eTag") or "",
                 "sent": utc_now(), "sent_central": stamp, "to_count": len(to), "cc_count": len(cc)}
        entry.update(extra or {})
        log.setdefault("sends", []).append(entry)
        print(f"   {kind}: emailed {name} to {len(to)} To / {len(cc)} CC")

    if kind in ("send", "print"):
        try:
            pdf, pages = build_print_set(data, settings["copies"], settings["two_sided"])
            saved = g.put((PRINT_FOLDER, print_name(name, settings["copies"])), pdf, "application/pdf")
            res.update({"print_url": saved.get("webUrl", ""), "copies": settings["copies"], "pages": pages})
            print(f"   print set: {settings['copies']} copies of {pages} page(s)")
        except Exception as e:  # noqa: BLE001 (the email already went; report the print problem)
            res["print_error"] = f"couldn't make the print set ({type(e).__name__})"
            print(f"   ! print set failed ({type(e).__name__})")

    res["result"] = {"test": "done: test sent to the Clerk", "send": "done: sent", "print": "done: print set ready"}[kind]
    if kind == "send" and res.get("published"):
        res["result"] = "done: published and sent"
    return res


def file_note(g, item, note, result):
    body = dict(note) if isinstance(note, dict) else {"raw": str(note)[:500]}
    body.update(result)
    body["processed"] = utc_now()
    if DRY_RUN:
        print(f"   [dry run] would file {item['name']}: {result.get('result')}")
        return
    try:
        g.put((PROCESSED, item["name"]), json.dumps(body, indent=1).encode("utf-8"), "application/json")
    except requests.HTTPError as e:
        print(f"   ! could not file {item['name']} ({e.response.status_code if e.response is not None else '?'}); left in place")
        return
    g.delete(item["id"])


def main():
    print("Signing in to Microsoft Graph...")
    g = Graph()
    if os.environ.get("CHECK_CALENDAR") == "1":
        code = g.calendar_ok()
        print(f"Calendar check: {'allowed' if code < 400 else 'not allowed'} ({code})")
        # Read-only: look up a [TEST] meeting from "Try it on a test copy" (or any Teams meeting) in the
        # next 60 days and ask Teams for it. Nothing is changed and no link is printed.
        now = datetime.now(timezone.utc)
        ev = requests.get(f"{GRAPH}/users/{SEND_FROM}/calendarView", headers=g.h, timeout=60,
                          params={"startDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  "endDateTime": (now + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  "$select": "id,subject,onlineMeeting,isOrganizer,isOnlineMeeting", "$top": "100"})
        vals = ev.json().get("value", []) if ev.ok else []
        urls = [e for e in vals
                if e.get("isOrganizer") and MT.JOIN_URL_RE.match(((e.get("onlineMeeting") or {}).get("joinUrl") or ""))]
        urls.sort(key=lambda e: not (e.get("subject") or "").startswith(MT.TEST_TAG))
        if not urls:
            print(f"Meeting roles check: no Teams meeting you organize in the next 60 days to check with "
                  f"(calendar {ev.status_code}, {len(vals)} events, {sum(1 for e in vals if e.get('isOnlineMeeting'))} online, "
                  f"{sum(1 for e in vals if e.get('onlineMeeting'))} with join info, {sum(1 for e in vals if e.get('isOrganizer'))} yours, "
                  f"{sum(1 for e in vals if (e.get('subject') or '').startswith(MT.TEST_TAG))} test)")
            return
        full = g.event(urls[0]["id"]) if urls[0].get("id") else None
        r = g.find_online_meeting(urls[0]["onlineMeeting"]["joinUrl"], MT.join_details(full)[1] if full else "")
        why = ""
        if not r.ok:
            try:
                err = r.json().get("error") or {}
                msg = re.sub(r"https?://\S+|\d{4,}", "#", str(err.get("message") or ""))[:160]
                why = " " + str(err.get("code") or "")[:40] + ": " + msg
            except ValueError:
                pass
        found = r.ok and bool(r.json().get("value"))
        print(f"Meeting roles check: {'allowed' if found else 'not allowed'} ({r.status_code}{why}"
              + ("" if found or not r.ok else ", meeting not found") + ")")
        return
    notes = g.waiting_notes()
    print(f"Notes waiting: {len(notes)}")
    if not notes:
        return
    settings = parse_settings(g.read_text(SETTINGS_FILE) or "")
    print(f"Settings: {len(settings['to'])} To, {len(settings['cc'])} CC, {settings['copies']} copies"
          + (f", {len(settings['problems'])} problem(s)" if settings["problems"] else ""))
    try:
        log = json.loads(g.read_text(SENT_LOG) or "{}")
        if not isinstance(log, dict):
            log = {}
    except ValueError:
        log = {}
    for item in notes:
        before = (len(log.get("sends", [])), len(log.get("meetings", [])))
        print(f" - {item['name']}")
        raw = g.get(f"/drives/{g.status_drive}/items/{item['id']}/content", raw=True)
        try:
            note = json.loads(raw.content.decode("utf-8-sig")) if raw.ok else None
        except ValueError:
            note = None
        clean, why = check_note(item["name"], note)
        if why:
            result = {"result": "refused: " + why}
        else:
            try:
                result = do_note(g, settings, log, clean)
            except requests.HTTPError as e:
                code = e.response.status_code if e.response is not None else "?"
                print(f"   ! Graph error {code}; note left for the next run")
                continue
        print(f"   {result['result'].split(':')[0]}")
        if (len(log.get("sends", [])), len(log.get("meetings", []))) != before:
            # saved right away, so a later problem can't lead to the same agenda going out twice
            log["sends"] = log.get("sends", [])[-LOG_KEEP:]
            log["meetings"] = log.get("meetings", [])[-LOG_KEEP:]
            try:
                g.put((SENT_LOG,), json.dumps(log, indent=1).encode("utf-8"), "application/json")
            except requests.HTTPError:
                print("   ! could not save sent-log.json")
        file_note(g, item, note, result)


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        print(f"Graph request failed ({code}).")
        sys.exit(1)
