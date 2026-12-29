"""
quorum_notices.py - board members post their own quorum notices. No clerk step, no Claude,
no API credits: it runs on GitHub with Microsoft Graph.

HOW IT WORKS
  1. A board member opens the "Quorum Notices" list on the Town Board SharePoint site
     (/sites/TownBoard) and adds a row: the meeting or event, who is hosting it, when,
     where, a short description and their title. "What to do" starts on "Post it".
     Less than 24 hours before the meeting it won't post without a "Good cause" reason (printed
     on the notice), and never less than 2 hours before (Wis. Stat. 19.84(3)).
  2. On its next run (every 30 minutes, and after each portal sync) this script fills in the
     Town's quorum notice template (TEMPLATES > Template_Notice_Quorum_*.docx, the newest
     one, so editing the template changes every future notice), saves the Word copy in
     Governance > Notices > Internal Only and the PDF in Governance > Notices as
     Notice_Quorum_<Event>_<YYYYMMDD>.pdf, then starts the portal sync. From there it shows
     on the records portal and the window sign and goes in the posting record, the same as
     a notice the Clerk posts by hand (and on the website once the news posting is on).
  3. It writes back to the row ("Notice status") so the board member can see it worked,
     and emails the PDF to the Clerk, townboard@ and whoever added the row. If it went up
     less than 24 hours before the meeting, the email and the status say so.
  4. Editing the row after it posted makes a new PDF in its place (same file, so its link
     stays the same; a new date or name gets a new file and the old one is put away).
     Setting "What to do" to "Cancel it" (or deleting the row) takes the notice down:
     the PDF moves to Notices > Internal Only > Taken Down. Nothing is ever deleted.
  5. Rows for meetings more than 2 days past are left alone.

SETUP: the first run makes the list and its columns if the Winchester Sync app is allowed
to (Microsoft Graph application permission Sites.Manage.All). If not, it emails the Clerk once
with the steps: grant that permission, or make the list and columns by hand.

PRIVACY: winclerk.github.io is a PUBLIC repo and its Actions logs are public. This script
never prints a name, an email address or a notice's text; it prints counts only, and it
commits nothing.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets);
     GITHUB_TOKEN + GITHUB_REPOSITORY (to start the portal sync; optional);
     DRY_RUN=1 (read and report, change nothing); NO_EMAIL=1 (send no email).
"""

import base64
import copy
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

try:
    import requests
except ImportError:  # the pure helpers are tested without it
    requests = None

# ── Settings (successor-editable) ─────────────────────────────────────
HOST           = "townofwinchester54557.sharepoint.com"
LIST_SITE      = "/sites/TownBoard"             # where board members add rows (same site the sync reads)
LIST_NAME      = "Quorum Notices"
NOTICE_SITE    = "/sites/Governance"
NOTICE_LIBRARY = "Notices"
WORD_FOLDER    = "Internal Only"                 # Word copies (never public)
DOWN_FOLDER    = "Internal Only/Taken Down"      # cancelled / replaced PDFs
STATE_FILE     = "Internal Only/quorum-notices-state.json"
TEMPLATE_OWNER = "luke@winchester.wi.gov"        # whose OneDrive holds TEMPLATES
TEMPLATE_DIR   = "WINCHESTER-TOWN-RECORDS/10_INTERNAL-ADMIN/TEMPLATES"
TEMPLATE_START = "Template_Notice_Quorum"
BODY_NAME      = "Winchester Town Board"
CLERK_EMAIL    = "luke@winchester.wi.gov"
BOARD_EMAIL    = "townboard@winchester.wi.gov"
SEND_FROM      = "luke@winchester.wi.gov"
SYNC_WORKFLOW  = "sync.yml"
CENTRAL        = ZoneInfo("America/Chicago")
SHORT_NOTICE_H = 24                              # less than this needs a good cause reason
MIN_NOTICE_H   = 2                               # Wis. Stat. 19.84(3): never less than 2 hours
DONE_AFTER     = dt.timedelta(days=2)
TIMEOUT        = 45

ACTION_POST, ACTION_DRAFT, ACTION_CANCEL = "Post it", "Not yet (draft)", "Cancel it"
TITLES = ["Town Chair", "Town Supervisor", "Town Clerk"]

# The list's columns. "Title" is SharePoint's own column, shown as "Meeting or event".
COLUMNS = [
    {"name": "Host", "displayName": "Hosted by", "text": {}},
    {"name": "StartTime", "displayName": "Starts", "required": True,
     "dateTime": {"format": "dateTime", "displayAs": "standard"}},
    {"name": "EndTime", "displayName": "Ends (optional)",
     "dateTime": {"format": "dateTime", "displayAs": "standard"}},
    {"name": "Place", "displayName": "Place", "required": True, "text": {}},
    {"name": "Address", "displayName": "Street address, city", "text": {}},
    {"name": "Purpose", "displayName": "What the meeting is about", "required": True,
     "text": {"allowMultipleLines": True, "linesForEditing": 6}},
    {"name": "GoodCause", "displayName": "Good cause (only if less than 24 hours before)",
     "text": {"allowMultipleLines": True, "linesForEditing": 3}},
    {"name": "SignerTitle", "displayName": "Your title", "required": True,
     "choice": {"allowTextEntry": True, "choices": TITLES, "displayAs": "dropDownMenu"}},
    {"name": "NoticeAction", "displayName": "What to do", "required": True,
     "defaultValue": {"value": ACTION_POST},
     "choice": {"allowTextEntry": False, "choices": [ACTION_POST, ACTION_DRAFT, ACTION_CANCEL],
                "displayAs": "dropDownMenu"}},
    {"name": "NoticeStatus", "displayName": "Notice status (filled in for you)", "text": {}},
    {"name": "NoticeFile", "displayName": "Notice file (filled in for you)", "text": {}},
]
CONTENT_FIELDS = ("Title", "Host", "StartTime", "EndTime", "Place", "Address", "Purpose", "SignerTitle",
                  "GoodCause")

DRY = os.environ.get("DRY_RUN", "").strip() not in ("", "0", "false")
NO_EMAIL = os.environ.get("NO_EMAIL", "").strip() not in ("", "0", "false")
TEST = os.environ.get("TEST_NOTICE", "").strip() not in ("", "0", "false")
TEST_FOLDER = "Internal Only/Tests"             # test notices: never public


def log(msg):
    print(msg, flush=True)


# ── Pure helpers (tested offline) ─────────────────────────────────────
def parse_utc(s):
    if not s:
        return None
    s = str(s).strip()
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _clock(t):
    return t.strftime("%I:%M %p").lstrip("0")


def _long_date(t):
    return f"{t.strftime('%A, %B')} {t.day}, {t.year}"


def when_text(start, end=None):
    """'Tuesday, October 27, 2026 at 11:00 AM' (+ ' to 12:30 PM')."""
    s = start.astimezone(CENTRAL)
    out = f"{_long_date(s)} at {_clock(s)}"
    if end:
        e = end.astimezone(CENTRAL)
        if e > s:
            out += f" to {_clock(e)}" if e.date() == s.date() else f" to {_long_date(e)} at {_clock(e)}"
    return out


def clean(s, limit=None):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:limit].rstrip() if limit else s


def clean_block(s):
    """Multi-line text: keep paragraph breaks, tidy spaces, drop HTML a rich text box adds."""
    s = re.sub(r"<br\s*/?>|</p>|</div>", "\n", str(s or ""), flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    lines = [clean(x) for x in s.splitlines()]
    out, blank = [], False
    for x in lines:
        if x:
            out.append(x)
            blank = False
        elif out and not blank:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def slug(title):
    words = re.findall(r"[A-Za-z0-9]+", str(title or ""))
    while words and words[0].lower() in ("notice", "of", "quorum", "a"):
        words.pop(0)
    out = []
    for w in words:
        out.append(w if (w.isupper() or not w.islower()) else w[:1].upper() + w[1:])
    s = "-".join(out)[:40].rstrip("-")
    return s


def notice_name(title, start):
    d = start.astimezone(CENTRAL).strftime("%Y%m%d")
    s = slug(title)
    return f"Notice_Quorum_{s}_{d}" if s else f"Notice_Quorum_{d}"


def fields_hash(f):
    keep = {k: str(f.get(k) or "") for k in CONTENT_FIELDS}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:16]


def action_of(f):
    a = clean(f.get("NoticeAction"))
    if a.lower().startswith("cancel"):
        return ACTION_CANCEL
    if a.lower().startswith("not yet") or a.lower().startswith("draft") or a.lower().startswith("hold"):
        return ACTION_DRAFT
    return ACTION_POST


def problems_with(f, now):
    """What a board member needs to fix before it can post (plain words)."""
    out = []
    start = parse_utc(f.get("StartTime"))
    if not clean(f.get("Title")):
        out.append("add the meeting or event name")
    if not start:
        out.append("add when it starts")
    elif start < now:
        out.append("the start time has already passed")
    else:
        hours = (start - now).total_seconds() / 3600
        if hours < MIN_NOTICE_H:
            out.append("it starts in less than 2 hours, and the law needs at least 2 hours' notice "
                       "even with good cause")
        elif hours < SHORT_NOTICE_H and not clean_block(f.get("GoodCause")):
            out.append("it's less than 24 hours away, so fill in the good cause for the short notice")
    end = parse_utc(f.get("EndTime"))
    if start and end and end <= start:
        out.append("the end time is before the start")
    if not clean(f.get("Place")):
        out.append("add the place")
    if not clean_block(f.get("Purpose")):
        out.append("add what the meeting is about")
    return out


def _lines(text, width):
    """Rough count of printed lines a piece of text takes (for keeping the notice on one page)."""
    return max(1, -(-len(str(text or "")) // width))


def signer_line(name, title):
    name, title = clean(name), clean(title)
    if name and title:
        return f"{name}, {title}"
    return name or title or BODY_NAME


def fill_template(docx_bytes, values):
    """Fill the Word template. values: board, when, place_line, meeting, purpose, signer, posted.
    Placeholders are replaced inside their runs so the template's fonts and layout stay."""
    from docx import Document
    doc = Document(io.BytesIO(docx_bytes))
    repl = {
        "[Board/Committee Name]": values["board"],
        "[Day, Month DD, YYYY at H:MM AM/PM]": values["when"],
        "[Meeting Location] • [Street Address, City, WI ZIP]": values["place_line"],
        "[Name of Meeting/Committee]": values["meeting"],
        "[Month DD, YYYY]": values["posted"],
    }
    paras = list(doc.paragraphs)
    found = set()
    for p in paras:
        for key, val in repl.items():
            if key not in p.text:
                continue
            done = False
            for r in p.runs:
                if key in r.text:
                    r.text = r.text.replace(key, val)
                    done = True
            if not done:  # placeholder split across runs: rebuild the paragraph in its first run
                txt = p.text.replace(key, val)
                for i, r in enumerate(p.runs):
                    r.text = txt if i == 0 else ""
            found.add(key)
    # The meeting place line may use its own pieces
    for p in paras:
        if "[Meeting Location]" in p.text or "[Street Address, City, WI ZIP]" in p.text:
            txt = p.text.replace("[Meeting Location] • [Street Address, City, WI ZIP]", values["place_line"])
            txt = txt.replace("[Meeting Location]", values["place_line"]).replace(" • [Street Address, City, WI ZIP]", "")
            txt = txt.replace("[Street Address, City, WI ZIP]", "")
            for i, r in enumerate(p.runs):
                r.text = txt if i == 0 else ""
            found.add("[Meeting Location] • [Street Address, City, WI ZIP]")
    # Good cause for short notice: its own paragraph right after "Notice is hereby given ..."
    if values.get("good_cause"):
        from docx.text.paragraph import Paragraph
        for k, p in enumerate(paras):
            if p.text.strip().startswith("Notice is hereby given"):
                gap = paras[k + 1] if k + 1 < len(paras) and not paras[k + 1].text.strip() else None
                anchor = gap or p
                new = copy.deepcopy(p._p)
                anchor._p.addnext(new)
                gp = Paragraph(new, p._parent)
                for i, r in enumerate(gp.runs):
                    r.text = ("Good cause for less than 24 hours' notice: " + values["good_cause"]) if i == 0 else ""
                    if i == 0:
                        r.italic = False
                if gap is not None:          # same empty line after it as after the notice paragraph
                    gp._p.addnext(copy.deepcopy(gap._p))
                found.add("good_cause")
                break
    # Purpose: one paragraph per block, copied from the placeholder's paragraph
    for p in paras:
        if "[Brief description" in p.text:
            blocks = [b for b in values["purpose"].split("\n") if b.strip()] or [""]
            txt0 = re.sub(r"\[Brief description[^\]]*\]", blocks[0], p.text)
            for i, r in enumerate(p.runs):
                r.text = txt0 if i == 0 else ""
            anchor = p
            for b in blocks[1:]:
                new = copy.deepcopy(p._p)
                anchor._p.addnext(new)
                from docx.text.paragraph import Paragraph
                np_ = Paragraph(new, p._parent)
                for i, r in enumerate(np_.runs):
                    r.text = b if i == 0 else ""
                anchor = np_
            found.add("purpose")
            break
    # Signature: the last non-empty line before "Posted ..."
    paras = list(doc.paragraphs)
    for i, p in enumerate(paras):
        if p.text.strip().startswith("Posted "):
            for j in range(i - 1, -1, -1):
                if paras[j].text.strip():
                    for k, r in enumerate(paras[j].runs):
                        r.text = values["signer"] if k == 0 else ""
                    found.add("signer")
                    break
            break
    # The template keeps its ADA line at the foot of the page with empty lines after "Posted".
    # Take out one empty line for each line the filled-in text added, so it stays on one page.
    extra = max(0, _lines(values["place_line"], 62) - 1) + max(0, _lines(values["when"], 62) - 1)
    extra += max(0, _lines(values["meeting"] + " " * 175, 88) - _lines(" " * 200, 88))
    blocks = [b for b in values["purpose"].split("\n") if b.strip()] or [""]
    extra += max(0, sum(_lines(b, 80) for b in blocks) + (len(blocks) - 1) - 1)
    if values.get("good_cause"):
        extra += _lines("Good cause for less than 24 hours' notice: " + values["good_cause"], 80) + 1
    paras = list(doc.paragraphs)
    posted_i = next((i for i, p in enumerate(paras) if p.text.strip().startswith("Posted ")), None)
    if posted_i is not None and extra:
        after, before = [], []
        for p in paras[posted_i + 1:]:          # empty lines between "Posted" and the ADA line
            if p.text.strip():
                break
            after.append(p)
        sign_i = posted_i - 1
        while sign_i > 0 and not paras[sign_i].text.strip():
            sign_i -= 1
        for p in reversed(paras[:sign_i]):      # empty lines between the description and the signature
            if p.text.strip():
                break
            before.append(p)
        spare = after[:max(0, len(after) - 1)] + before[:max(0, len(before) - 1)]  # keep one of each
        for p in spare[:extra]:
            p._p.getparent().remove(p._p)
    leftover = [p.text for p in doc.paragraphs if re.search(r"\[[A-Z][^\]]*\]", p.text)]
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), found, leftover


# ── Microsoft Graph ───────────────────────────────────────────────────
GRAPH = "https://graph.microsoft.com/v1.0"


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
        timeout = kw.pop("timeout", TIMEOUT)
        for attempt in range(3):
            r = self.s.request(method, url, headers=h, timeout=timeout, **kw)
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


def site_id(g, site):
    return g.json(f"/sites/{HOST}:{site}", params={"$select": "id"})["id"]


def library_drive(g, sid, name):
    for d in g.json(f"/sites/{sid}/drives")["value"]:
        seg = requests.utils.unquote((d.get("webUrl") or "").rstrip("/").split("/")[-1])
        if d.get("name") == name or seg.lower() == name.lower():
            return d["id"]
    raise RuntimeError(f"library {name} not found")


def find_list(g, sid):
    for l in g.json(f"/sites/{sid}/lists", params={"$select": "id,displayName"})["value"]:
        if l.get("displayName") == LIST_NAME:
            return l["id"]
    return None


def ensure_list(g, sid):
    """The list's id, making the list and any missing columns. Raises PermissionError when the
    app may not make lists."""
    lid = find_list(g, sid)
    if not lid:
        if DRY:
            return None
        try:
            r = g.req("POST", f"/sites/{sid}/lists", json={
                "displayName": LIST_NAME, "columns": COLUMNS, "list": {"template": "genericList"},
                "description": "Add a row to post a quorum notice. It goes up on the records portal and the "
                               "window sign, usually within the hour. Edit the row to change it, or set "
                               "What to do to Cancel it to take it down."})
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code in (401, 403):
                raise PermissionError("may not make lists") from e
            raise
        lid = r.json()["id"]
        try:
            title = g.json(f"/sites/{sid}/lists/{lid}/columns", params={"$filter": "name eq 'Title'"})["value"]
            if title:
                g.req("PATCH", f"/sites/{sid}/lists/{lid}/columns/{title[0]['id']}",
                      json={"displayName": "Meeting or event"})
        except Exception:
            pass
        log("  Made the Quorum Notices list.")
        return lid
    cols = g.json(f"/sites/{sid}/lists/{lid}/columns")["value"]
    have = {c.get("name") for c in cols}
    for c in cols:  # SharePoint's own Title column reads "Meeting or event" on the form
        if c.get("name") == "Title" and c.get("displayName") == "Title" and not DRY:
            try:
                g.req("PATCH", f"/sites/{sid}/lists/{lid}/columns/{c['id']}", json={"displayName": "Meeting or event"})
                log("  Renamed the Title column to Meeting or event.")
            except Exception as e:
                log(f"  Could not rename the Title column ({_why(e)}).")
    for c in COLUMNS:
        if c["name"] not in have and not DRY:
            try:
                g.req("POST", f"/sites/{sid}/lists/{lid}/columns", json=c)
                log("  Added a missing list column.")
            except Exception as e:
                log(f"  Could not add the {c['name']} column ({_why(e)}).")
    return lid


def _why(e):
    """HTTP status and Graph's error code only (logs are public: no names, no text)."""
    r = getattr(e, "response", None)
    if r is None:
        return type(e).__name__
    code = ""
    try:
        code = (r.json().get("error") or {}).get("code", "")
        msg = (r.json().get("error") or {}).get("message", "")
        if r.status_code == 400 and msg:
            code += ": " + msg[:160]
    except Exception:
        pass
    return f"HTTP {r.status_code} {code}".strip()


def list_rows(g, sid, lid):
    rows, url = [], f"/sites/{sid}/lists/{lid}/items"
    params = {"expand": "fields", "$top": "200"}
    while url:
        j = g.json(url, params=params)
        rows += j.get("value", [])
        url, params = j.get("@odata.nextLink"), None
    return rows


def set_row(g, sid, lid, item_id, **fields):
    if DRY:
        return
    g.req("PATCH", f"/sites/{sid}/lists/{lid}/items/{item_id}/fields", json=fields)


def get_file(g, drive, path):
    meta = g.json(f"/drives/{drive}/root:/{q(path)}", ok404=True, params={"$select": "id,eTag,webUrl"})
    if not meta:
        return None, None
    return g.req("GET", f"/drives/{drive}/items/{meta['id']}/content").content, meta


def put_file(g, drive, path, content, ctype="application/octet-stream"):
    return g.req("PUT", f"/drives/{drive}/root:/{q(path)}:/content", data=content,
                 headers={"Content-Type": ctype}, timeout=120).json()


def ensure_folder(g, drive, path):
    parent = ""
    for part in path.split("/"):
        here = f"{parent}/{part}" if parent else part
        if not g.json(f"/drives/{drive}/root:/{q(here)}", ok404=True, params={"$select": "id"}):
            base = f"/drives/{drive}/root:/{q(parent)}:/children" if parent else f"/drives/{drive}/root/children"
            g.req("POST", base, json={"name": part, "folder": {},
                                      "@microsoft.graph.conflictBehavior": "fail"})
        parent = here


def move_away(g, drive, path, new_name):
    """Move a posted PDF into Internal Only/Taken Down (never deletes)."""
    meta = g.json(f"/drives/{drive}/root:/{q(path)}", ok404=True, params={"$select": "id"})
    if not meta:
        return False
    ensure_folder(g, drive, DOWN_FOLDER)
    folder = g.json(f"/drives/{drive}/root:/{q(DOWN_FOLDER)}", params={"$select": "id"})
    g.req("PATCH", f"/drives/{drive}/items/{meta['id']}", json={
        "parentReference": {"id": folder["id"]}, "name": new_name,
        "@microsoft.graph.conflictBehavior": "rename"})
    return True


def to_pdf(g, drive, item_id):
    return g.req("GET", f"/drives/{drive}/items/{item_id}/content", params={"format": "pdf"},
                 timeout=180).content


def newest_template(g):
    drive = g.json(f"/users/{TEMPLATE_OWNER}/drive", params={"$select": "id"})["id"]
    kids = g.json(f"/drives/{drive}/root:/{q(TEMPLATE_DIR)}:/children",
                  params={"$select": "id,name,lastModifiedDateTime", "$top": "200"})["value"]
    pick = [k for k in kids if k.get("name", "").startswith(TEMPLATE_START) and k["name"].lower().endswith(".docx")]
    if not pick:
        raise RuntimeError("quorum notice template not found in TEMPLATES")
    pick.sort(key=lambda k: (k["name"], k.get("lastModifiedDateTime", "")), reverse=True)
    return g.req("GET", f"/drives/{drive}/items/{pick[0]['id']}/content").content


def send_mail(g, to, subject, html, attach=None):
    if NO_EMAIL or DRY:
        return
    seen, rcpt = set(), []
    for a in to:
        a = (a or "").strip()
        if a and "@" in a and a.lower() not in seen:
            seen.add(a.lower())
            rcpt.append({"emailAddress": {"address": a}})
    msg = {"subject": subject, "body": {"contentType": "HTML", "content": html}, "toRecipients": rcpt}
    if attach:
        name, data = attach
        msg["attachments"] = [{"@odata.type": "#microsoft.graph.fileAttachment", "name": name,
                               "contentType": "application/pdf",
                               "contentBytes": base64.b64encode(data).decode()}]
    g.req("POST", f"/users/{SEND_FROM}/sendMail", json={"message": msg, "saveToSentItems": True})


def start_portal_sync():
    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo or DRY:
        return False
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/{SYNC_WORKFLOW}/dispatches",
                          headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                          json={"ref": "main"}, timeout=30)
        return r.status_code == 204
    except Exception:
        return False


# ── Email wording ─────────────────────────────────────────────────────
def esc(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def mail_html(lines):
    body = "".join(f"<p>{x}</p>" for x in lines)
    return (f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1f2a2e">{body}'
            '<p style="color:#5b6b70;font-size:12px">Sent by the Town of Winchester records system. '
            'Change or cancel the notice in the Quorum Notices list on the Town Board SharePoint site.</p></div>')


# ── The run ───────────────────────────────────────────────────────────
def load_state(g, drive):
    raw, _ = get_file(g, drive, STATE_FILE)
    if raw is None:
        return {"items": {}, "setup_mail": ""}
    return json.loads(raw.decode("utf-8"))  # a damaged file stops the run (no duplicate notices)


def take_down(g, drive, rec, why):
    """Move this row's posted PDF away. True if something was taken down."""
    pdf = rec.get("file")
    if not pdf or rec.get("status") != "posted":
        return False
    stamp = dt.datetime.now(CENTRAL).strftime("%Y%m%d-%H%M")
    moved = False if DRY else move_away(g, drive, pdf, pdf.replace(".pdf", f"_{why}-{stamp}.pdf"))
    rec["status"] = "down"
    rec["down"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return moved or DRY


def run(g, now=None, start_sync=start_portal_sync):
    now = now or dt.datetime.now(dt.timezone.utc)
    summary = {"posted": 0, "updated": 0, "down": 0, "waiting": 0, "problems": 0, "left": 0}
    try:  # which Graph permissions this run's sign-in carries (names only; helps setup)
        part = g.token.split(".")[1]
        roles = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("roles", [])
        log("  App permissions: " + ", ".join(sorted(roles)))
    except Exception:
        pass
    lsid = site_id(g, LIST_SITE)
    nsid = site_id(g, NOTICE_SITE)
    drive = library_drive(g, nsid, NOTICE_LIBRARY)
    state = load_state(g, drive)
    try:
        lid = ensure_list(g, lsid)
    except PermissionError:
        log("  The app may not make the Quorum Notices list; emailing the setup steps once.")
        if not state.get("setup_mail"):
            send_mail(g, [CLERK_EMAIL], "Set up the Quorum Notices list (one time)", mail_html([
                "The quorum notice automation is installed, but the Winchester Sync app isn't allowed to "
                f"make its list on the Town Board site ({esc(LIST_SITE)}).",
                "Easiest: in the Microsoft Entra admin center, open App registrations > Winchester Sync > "
                "API permissions, add Microsoft Graph > Application > <b>Sites.Manage.All</b>, and press "
                "Grant admin consent. The next run (within 30 minutes) makes the list and all its columns.",
                f"Or make a list named <b>{LIST_NAME}</b> on that site yourself, with the columns listed at "
                "the top of quorum_notices.py in GitHub (same internal names)."]))
            state["setup_mail"] = now.isoformat()
            if not DRY:
                put_file(g, drive, STATE_FILE, json.dumps(state, indent=1).encode(), "application/json")
        return summary
    if not lid:
        log("  Dry run: the list doesn't exist yet.")
        return summary

    rows = list_rows(g, lsid, lid)
    template = None
    changed_files = False
    seen = set()
    for row in rows:
        iid = str(row["id"])
        seen.add(iid)
        f = row.get("fields") or {}
        rec = state["items"].setdefault(iid, {})
        start = parse_utc(f.get("StartTime"))
        if start and start + DONE_AFTER < now and (rec.get("status") in ("posted", "down")
                                                   or rec.get("problem") or rec.get("err")):
            summary["left"] += 1
            continue
        who = (row.get("createdBy") or {}).get("user") or {}
        who_email = who.get("email") or ""
        act = action_of(f)

        if act in (ACTION_CANCEL, ACTION_DRAFT):
            if rec.get("status") == "posted":
                if take_down(g, drive, rec, "cancelled" if act == ACTION_CANCEL else "draft"):
                    summary["down"] += 1
                    changed_files = True
                    set_row(g, lsid, lid, iid, NoticeStatus=f"Taken down {now.astimezone(CENTRAL):%b %d, %I:%M %p}")
                    send_mail(g, [CLERK_EMAIL, BOARD_EMAIL, who_email],
                              f"Quorum notice taken down: {clean(f.get('Title'), 80)}",
                              mail_html([f"The quorum notice for <b>{esc(clean(f.get('Title')))}</b> was taken down "
                                         "from the records portal and the window sign, at the request of "
                                         f"{esc(clean(who.get('displayName')) or 'a board member')}."]))
            elif act == ACTION_DRAFT:
                summary["waiting"] += 1
            continue

        h = fields_hash(f)
        if rec.get("status") == "posted" and rec.get("hash") == h:
            continue
        if rec.get("problem") == h:
            summary["problems"] += 1
            continue

        probs = problems_with(f, now)
        if probs:
            rec["problem"] = h            # a posted notice stays up as it was until the row is fixed
            summary["problems"] += 1
            lead = "Change not posted: " if rec.get("status") == "posted" else "Not posted yet: "
            set_row(g, lsid, lid, iid, NoticeStatus=lead + "; ".join(probs))
            continue

        try:
            if template is None:
                template = newest_template(g)
            end = parse_utc(f.get("EndTime"))
            place = clean(f.get("Place"), 120)
            addr = clean(f.get("Address"), 140)
            posted_on = now.astimezone(CENTRAL)
            values = {
                "board": BODY_NAME,
                "when": when_text(start, end),
                "place_line": f"{place} • {addr}" if addr else place,
                "meeting": clean(f.get("Title"), 120),
                "purpose": clean_block(f.get("Purpose"))[:3000],
                "signer": signer_line(who.get("displayName"), f.get("SignerTitle")),
                "posted": f"{posted_on.strftime('%B')} {posted_on.day}, {posted_on.year}",
                "good_cause": "",
            }
            hours = (start - now).total_seconds() / 3600
            short = hours < SHORT_NOTICE_H
            if short:
                values["good_cause"] = clean(clean_block(f.get("GoodCause")).replace("\n", " "), 600)
            word, _, leftover = fill_template(template, values)
            base = notice_name(f.get("Title"), start)
            # A different row already uses this name: add the row number
            for other_id, other in state["items"].items():
                if other_id != iid and other.get("file") == base + ".pdf" and other.get("status") == "posted":
                    base = f"{base}-{iid}"
                    break
            pdf_name = base + ".pdf"
            was_posted = rec.get("status") == "posted"
            if DRY:
                log("  Dry run: would post one notice.")
                continue
            ensure_folder(g, drive, WORD_FOLDER)
            wmeta = put_file(g, drive, f"{WORD_FOLDER}/{base}.docx", word,
                             "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            pdf = to_pdf(g, drive, wmeta["id"])
            if was_posted and rec.get("file") and rec["file"] != pdf_name:
                take_down(g, drive, rec, "replaced")
            put_file(g, drive, pdf_name, pdf, "application/pdf")
            changed_files = True
            rec.pop("problem", None)
            rec.pop("err", None)
            rec.update({"status": "posted", "hash": h, "file": pdf_name, "event": start.isoformat(),
                        "posted": rec.get("posted") if was_posted else now.isoformat()})
            status = ("Updated " if was_posted else "Posted ") + f"{posted_on:%b %d, %I:%M %p}"
            if short:
                status += f" ({max(0, int(hours))} hours before the meeting, with your good cause)"
            set_row(g, lsid, lid, iid, NoticeStatus=status, NoticeFile=pdf_name)
            summary["updated" if was_posted else "posted"] += 1
            lines = [f"The quorum notice for <b>{esc(values['meeting'])}</b> ({esc(values['when'])}) was "
                     f"{'updated' if was_posted else 'posted'} to the records portal and the window sign "
                     f"by {esc(clean(who.get('displayName')) or 'a board member')}. The PDF is attached."]
            if short:
                lines.append(f"<b>It went up {max(0, int(hours))} hours before the meeting</b>, less than the "
                             "24 hours Wisconsin's open meetings law asks for. The good cause given, which is "
                             f"printed on the notice: {esc(values['good_cause'])}")
            if leftover:
                lines.append("Part of the template wasn't filled in; please check the notice.")
            send_mail(g, [CLERK_EMAIL, BOARD_EMAIL, who_email],
                      f"Quorum notice {'updated' if was_posted else 'posted'}: {values['meeting'][:80]}",
                      mail_html(lines), attach=(pdf_name, pdf))
        except Exception as e:
            summary["problems"] += 1
            log(f"  One notice could not be made ({type(e).__name__}).")
            first_time = rec.get("err") != h
            rec["err"] = h                # retried every run; a posted notice stays up as it was
            try:
                if not first_time:
                    continue
                set_row(g, lsid, lid, iid, NoticeStatus="Not posted yet: something went wrong; the Clerk was emailed")
                send_mail(g, [CLERK_EMAIL], "A quorum notice could not be posted",
                          mail_html([f"The row for <b>{esc(clean(f.get('Title')))}</b> in the Quorum Notices list "
                                     f"could not be made into a notice ({esc(type(e).__name__)}: {esc(str(e)[:200])}). "
                                     "It will try again on the next run."]))
            except Exception:
                pass

    # Rows deleted from the list: take their notices down
    for iid, rec in list(state["items"].items()):
        if iid not in seen and rec.get("status") == "posted":
            ev = parse_utc(rec.get("event"))
            if ev and ev + DONE_AFTER < now:
                continue
            if take_down(g, drive, rec, "removed"):
                summary["down"] += 1
                changed_files = True
                send_mail(g, [CLERK_EMAIL, BOARD_EMAIL], "Quorum notice taken down",
                          mail_html([f"A row was deleted from the Quorum Notices list, so its notice "
                                     f"({esc(rec.get('file'))}) was taken down."]))

    if not DRY:
        put_file(g, drive, STATE_FILE, json.dumps(state, indent=1).encode(), "application/json")
    if changed_files:
        log("  Started the portal sync." if start_sync() else "  The portal sync will pick it up on its next run.")
    log("  Quorum notices: {posted} posted, {updated} updated, {down} taken down, {waiting} drafts, "
        "{problems} need a fix, {left} past.".format(**summary))
    return summary


def send_test(g, now=None):
    """A sample notice through the real template, PDF conversion and email, sent only to the
    Clerk. Saved in Notices > Internal Only > Tests, so it never reaches the portal or sign,
    and the list, the state file and the sync are left alone."""
    now = now or dt.datetime.now(dt.timezone.utc)
    start = (now + dt.timedelta(days=3)).astimezone(CENTRAL).replace(hour=10, minute=0, second=0, microsecond=0)
    posted_on = now.astimezone(CENTRAL)
    values = {
        "board": BODY_NAME,
        "when": when_text(start, start + dt.timedelta(hours=1, minutes=30)),
        "place_line": "Winchester Town Hall • 7228 County Hwy W, Winchester, WI 54557",
        "meeting": "TEST ONLY - Sample Quorum Notice",
        "purpose": "This is a test of the board quorum notice automation. It was not posted anywhere.",
        "signer": "Sample Board Member, Town Supervisor",
        "posted": f"{posted_on.strftime('%B')} {posted_on.day}, {posted_on.year}",
        "good_cause": "",
    }
    word, _, leftover = fill_template(newest_template(g), values)
    nsid = site_id(g, NOTICE_SITE)
    drive = library_drive(g, nsid, NOTICE_LIBRARY)
    base = f"TEST_Notice_Quorum_{posted_on:%Y%m%d-%H%M}"
    if DRY:
        log("  Dry run: would send one test notice to the Clerk.")
        return
    ensure_folder(g, drive, TEST_FOLDER)
    wmeta = put_file(g, drive, f"{TEST_FOLDER}/{base}.docx", word,
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    pdf = to_pdf(g, drive, wmeta["id"])
    put_file(g, drive, f"{TEST_FOLDER}/{base}.pdf", pdf, "application/pdf")
    lines = ["This is a <b>test</b> of the board quorum notice automation. It went only to you, and the "
             "notice was not posted to the portal, the window sign or the website.",
             "The attached PDF is what a board member's notice looks like, made from your quorum template. "
             "Real notices also go to townboard@ and to the board member who added the row.",
             f"Copies are in Governance &gt; Notices &gt; Internal Only &gt; Tests."]
    if leftover:
        lines.append("Part of the template wasn't filled in; please check the notice.")
    send_mail(g, [CLERK_EMAIL], "TEST quorum notice (only you got this)", mail_html(lines), attach=(base + ".pdf", pdf))
    log("  Sent one test notice to the Clerk.")


def main():
    if requests is None:
        log("requests is not installed")
        return 1
    try:
        if TEST:
            send_test(Graph())
        else:
            run(Graph())
    except Exception as e:
        log(f"Quorum notices step failed: {type(e).__name__}: {str(e)[:200]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
