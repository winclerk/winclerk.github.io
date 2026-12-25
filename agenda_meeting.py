"""
agenda_meeting.py: the Clerk Hub's "Set up Teams meeting" step for an agenda Word draft.

Used by agenda_distribute.py (same run, same notes folder, same settings file). No Claude, no credits.

WHAT IT DOES (note kind "meeting", from the Word draft's card in the Agenda tab):
  1. Reads the meeting's date and time from the Word draft (the line under the heading, like
     "Wednesday, December 23, 2026 at 10:00 AM"), and checks it against the date in the file name.
  2. Looks on the Clerk's Outlook calendar for a Teams meeting or Teams town hall that starts at
     that exact time. If there is one (for example a town hall set up by hand in Teams), it uses
     that one and sends nothing.
  3. If there is none, it makes a Teams meeting on the Clerk's calendar ("Regular Town Board
     Meeting" or "Special Town Board Meeting", at the Town Hall, with the Next Meeting folder link)
     and invites the "Invite:" people in Agenda email settings.txt. Outlook sends the invites from
     the Clerk's mailbox, as if the Clerk had sent them. The "Co-organizer:" people are then made
     co-organizers of that meeting (or presenters, if Teams won't take co-organizer). That needs
     OnlineMeetings.ReadWrite.All and a Teams application access policy; without them the meeting
     is still made and the result says to set the co-organizer in Teams > Meeting options.
  4. Puts the join link ("Click Here to Join Meeting"), the Meeting ID and the passcode into the
     Word draft, in place of the template's placeholder lines, and saves the draft. SharePoint keeps
     the earlier version in Version history.

NOTE KIND "meetingtest" (the card's "Try it on a test copy" button):
  makes a "[TEST]" Teams meeting on the Clerk's calendar with NOBODY invited, at the same time,
  and saves the filled-in agenda as a separate copy in Agenda Distribution/Test copies.
  The Word draft itself is not changed. "[TEST]" meetings are never picked up as the real one.

PERMISSION: the Winchester Sync app needs Calendars.ReadWrite for the Clerk's mailbox. An Exchange
admin can grant it for that one mailbox only (Exchange Online "RBAC for Applications"); see the PR.
Until then a meeting note is filed as "refused: ... calendar" and nothing else changes.

PRIVACY: the repo is public, so nothing here prints a link, an address, an ID or a passcode.
"""

import io
import re
import zipfile
from datetime import datetime, timedelta, timezone
from html import escape, unescape
from xml.sax.saxutils import escape as xml_escape

CENTRAL_TZ    = "America/Chicago"
OUTLOOK_TZ    = "Central Standard Time"       # Outlook's name for the same zone (handles daylight time)
TOWN_HALL     = "Winchester Town Hall, 7228 CTH W, Winchester, WI 54557"
LENGTHS       = (30, 45, 60, 90, 120, 150, 180, 240)   # minutes the hub offers
DEFAULT_LEN   = {"R": 180, "S": 60}           # Regular 6-9 PM; Special about an hour
TEST_TAG      = "[TEST]"
JOIN_WORDS    = "Click Here to Join Meeting"

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
WHEN_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"(\d{1,2}),?\s+(20\d{2})\s+at\s+(\d{1,2})(?::(\d{2}))?\s*([AaPp])\.?\s*[Mm]\.?")
MEETING_ID_RE = re.compile(r"Meeting\s*ID\s*:?\s*((?:\d[\d\s]{6,30}\d))", re.I)
PASSCODE_RE   = re.compile(r"Passcode\s*:?\s*([A-Za-z0-9]{4,20})")
JOIN_URL_RE   = re.compile(r"^https://teams\.microsoft\.com/(?:l/meetup-join|meet)/[^\s\"'<>]+$")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HYPERLINK_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"


# ── Pure helpers (tested in tools/test_agenda_meeting.py) ─────────────
def kind_letter(draft_name):
    """'Agenda_STBM_20261223_DRAFT.docx' -> 'S' (R = regular, S = special, other letters as given)."""
    m = re.match(r"^Agenda_([A-Za-z]{1,4})TBM_", draft_name or "", re.I)
    return m.group(1).upper() if m else ""


def meeting_title(draft_name):
    k = kind_letter(draft_name)
    return {"R": "Regular Town Board Meeting", "S": "Special Town Board Meeting"}.get(k, "Town Board Meeting")


def default_length(draft_name):
    return DEFAULT_LEN.get(kind_letter(draft_name), 60)


def clean_length(value, draft_name):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default_length(draft_name)
    return n if n in LENGTHS else default_length(draft_name)


def paragraphs(document_xml):
    """[(start, end, text)] for each <w:p> in document.xml (text = its w:t pieces joined)."""
    out = []
    for m in re.finditer(r"<w:p[ >].*?</w:p>", document_xml, re.S):
        texts = re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", m.group(0))
        out.append((m.start(), m.end(), unescape("".join(texts))))
    return out


def docx_text(docx_bytes):
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    return "\n".join(t for _, _, t in paragraphs(xml))


def meeting_start(text, file_date=None):
    """The agenda's 'Wednesday, December 23, 2026 at 10:00 AM' -> naive datetime (Central), or None.
    With file_date (from the file name), the dates must agree, or None."""
    m = WHEN_RE.search(text or "")
    if not m:
        return None
    month, day, year = MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
    hour, minute, ap = int(m.group(4)), int(m.group(5) or 0), m.group(6).upper()
    if not (1 <= hour <= 12 and 0 <= minute <= 59):
        return None
    hour = hour % 12 + (12 if ap == "P" else 0)
    try:
        start = datetime(year, month, day, hour, minute)
    except ValueError:
        return None
    if file_date and file_date.date() != start.date():
        return None
    return start


def meeting_place(text):
    """'Winchester Town Hall • 7228 CTH W, Winchester, WI 54557' -> 'Winchester Town Hall, 7228 CTH W, ...'."""
    for line in (text or "").splitlines():
        if "Town Hall" in line and "•" in line and len(line) < 120:
            return " ".join(line.replace("•", ",").replace(" ,", ",").split())
    return TOWN_HALL


def to_utc(local_naive):
    from zoneinfo import ZoneInfo
    return local_naive.replace(tzinfo=ZoneInfo(CENTRAL_TZ)).astimezone(timezone.utc)


def join_details(event):
    """From a Graph event: (join_url, meeting_id, passcode); missing ones are ''."""
    url = ((event or {}).get("onlineMeeting") or {}).get("joinUrl") or ""
    if not JOIN_URL_RE.match(url):
        url = ""
    body = ((event or {}).get("body") or {}).get("content") or ""
    text = unescape(re.sub(r"<[^>]+>", " ", body))
    text = " ".join(text.split())
    mid = MEETING_ID_RE.search(text)
    pas = PASSCODE_RE.search(text)
    meeting_id = " ".join(mid.group(1).split()) if mid else ""
    return url, meeting_id, (pas.group(1) if pas else "")


def organizer_oid(join_url):
    """The organizer's user ID from a meetup-join link's context ({"Tid":..,"Oid":..}), or ''."""
    from urllib.parse import unquote
    m = re.search(r'"Oid"\s*:\s*"([0-9a-fA-F-]{36})"', unquote(join_url or ""))
    return m.group(1) if m else ""


def same_start(event, start_utc):
    s = ((event or {}).get("start") or {}).get("dateTime") or ""
    try:
        got = datetime.fromisoformat(s[:19]).replace(tzinfo=timezone.utc)   # calendarView asked for UTC
    except ValueError:
        return False
    return abs((got - start_utc).total_seconds()) < 60


def pick_existing(events, start_utc):
    """Teams events on the calendar that start at the agenda's time (not cancelled, not [TEST]).
    Returns (event, None), (None, None) when there is none, or (None, why) when it can't choose."""
    hits = [e for e in (events or [])
            if not e.get("isCancelled") and same_start(e, start_utc)
            and not (e.get("subject") or "").strip().startswith(TEST_TAG)
            and JOIN_URL_RE.match(((e.get("onlineMeeting") or {}).get("joinUrl") or ""))]
    if not hits:
        return None, None
    urls = {(e.get("onlineMeeting") or {}).get("joinUrl") for e in hits}
    if len(urls) > 1:
        return None, "there are two Teams meetings on your calendar at that time; delete or move one"
    return hits[0], None


def event_body(next_meeting_url):
    link = (f'<a href="{escape(next_meeting_url, quote=True)}">Town Board - Documents - Next Meeting</a>'
            if next_meeting_url else "the Town Board site's Next Meeting folder")
    return (f'<div style="font-family:Aptos,Calibri,Helvetica,sans-serif;font-size:12pt">'
            f"<p>Meeting docs located here: {link}</p></div>")


def event_payload(title, start, minutes, place, invite, next_meeting_url, test=False):
    end = start + timedelta(minutes=minutes)
    return {
        "subject": (TEST_TAG + " " if test else "") + title,
        "body": {"contentType": "HTML", "content": event_body(next_meeting_url)},
        "start": {"dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": OUTLOOK_TZ},
        "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": OUTLOOK_TZ},
        "location": {"displayName": place},
        "attendees": [] if test else [{"emailAddress": {"address": a}, "type": "required"} for a in invite],
        "isOnlineMeeting": True,
        "onlineMeetingProvider": "teamsForBusiness",
        "allowNewTimeProposals": False,
        "responseRequested": True,
        "showAs": "busy",
        "isReminderOn": True,
        "reminderMinutesBeforeStart": 30,
    }


def with_cohosts(attendees, addresses):
    """The meeting's full attendee list (Graph needs all of it) with each address marked to become a
    co-organizer ("_set"), added if missing. Others keep their role."""
    want = {a.lower() for a in addresses}
    out, seen = [], set()
    for p in attendees or []:
        upn = (p.get("upn") or "").lower()
        q = {k: v for k, v in p.items() if k in ("upn", "role", "identity")}
        if upn in want:
            q["_set"] = True
            seen.add(upn)
        out.append(q)
    for a in addresses:
        if a.lower() not in seen:
            out.append({"upn": a, "role": "attendee", "_set": True})
            seen.add(a.lower())
    return out


def _first_rpr(par_xml):
    m = re.search(r"<w:r[ >](?:(?!</w:r>).)*?(<w:rPr>.*?</w:rPr>)", par_xml, re.S)
    return m.group(1) if m else ""


def _ppr(par_xml):
    m = re.search(r"<w:pPr>.*?</w:pPr>", par_xml, re.S)
    return m.group(0) if m else ""


def _p_open(par_xml):
    return re.match(r"<w:p(?: [^>]*)?>", par_xml).group(0)


def _link_rpr(rpr):
    """Run properties for the link: the line's own font and size, with link colour and underline."""
    inner = rpr[len("<w:rPr>"):-len("</w:rPr>")] if rpr else ""
    inner = re.sub(r"<w:color [^>]*/>|<w:u [^>]*/>|<w:rStyle [^>]*/>", "", inner)
    return f'<w:rPr><w:rStyle w:val="Hyperlink"/>{inner}<w:color w:val="00505A"/><w:u w:val="single"/></w:rPr>'


def fill_join_info(docx_bytes, join_url, meeting_id, passcode):
    """Put the join link, Meeting ID and passcode into the agenda's Teams lines.
    Returns (new docx bytes, None) or (None, why). Works on the template's placeholders and on
    lines filled in before (so running it again replaces the old details)."""
    if not JOIN_URL_RE.match(join_url or ""):
        return None, "no Teams join link"
    zin = zipfile.ZipFile(io.BytesIO(docx_bytes))
    xml = zin.read("word/document.xml").decode("utf-8")
    rels = zin.read("word/_rels/document.xml.rels").decode("utf-8")
    pars = paragraphs(xml)
    join_p = next((p for p in pars if JOIN_WORDS.lower() in p[2].lower()), None)
    id_p = next((p for p in pars if re.match(r"\s*Meeting\s*ID", p[2], re.I) and "passcode" in p[2].lower()), None)
    if not join_p:
        return None, "the draft has no \"Click Here to Join Meeting\" line"
    if id_p and id_p[0] < join_p[0]:
        id_p = None
    # link relationship
    ids = {int(n) for n in re.findall(r'Id="rId(\d+)"', rels)}
    rid = f"rId{max(ids | {0}) + 1}"
    rels = rels.replace("</Relationships>",
                        f'<Relationship Id="{rid}" Type="{HYPERLINK_TYPE}" '
                        f'Target="{xml_escape(join_url, {chr(34): "&quot;"})}" TargetMode="External"/></Relationships>')
    if f'xmlns:r="{R}"' not in xml[:3000]:
        return None, "the draft's Word file is in an unexpected format"
    edits = []
    jp = xml[join_p[0]:join_p[1]]
    rpr = _first_rpr(jp)
    new_join = (f"{_p_open(jp)}{_ppr(jp)}<w:hyperlink r:id=\"{rid}\" w:history=\"1\">"
                f"<w:r>{_link_rpr(rpr)}<w:t>{JOIN_WORDS}</w:t></w:r></w:hyperlink></w:p>")
    edits.append((join_p[0], join_p[1], new_join))
    if id_p:
        ip = xml[id_p[0]:id_p[1]]
        line = f"Meeting ID: {meeting_id or 'see the link above'}"
        if passcode:
            line += f"  \u2022  Passcode: {passcode}"
        new_id = f"{_p_open(ip)}{_ppr(ip)}<w:r>{_first_rpr(ip)}<w:t xml:space=\"preserve\">{xml_escape(line)}</w:t></w:r></w:p>"
        edits.append((id_p[0], id_p[1], new_id))
    for a, b, new in sorted(edits, reverse=True):
        xml = xml[:a] + new + xml[b:]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/document.xml":
                data = xml.encode("utf-8")
            elif info.filename == "word/_rels/document.xml.rels":
                data = rels.encode("utf-8")
            zout.writestr(info, data)
    return out.getvalue(), None


def still_placeholder(text):
    """True if the Teams lines still hold the template's placeholders."""
    t = text or ""
    return "insert hyperlink" in t.lower() or bool(re.search(r"Meeting ID:\s*X{3}", t))
