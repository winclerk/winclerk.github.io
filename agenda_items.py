"""
agenda_items.py: the Clerk Hub's agenda item lists (Priority and Future). No Claude, no API credits.

THREE JOBS, every run:

1. READ FUTURE AGENDA ITEMS FROM NEW MINUTES
   Finds formatted Town Board minutes (Minutes_RTBM_20261214_DRAFT.docx, or the final
   Minutes_RTBM_20261214.docx) in Next Meeting > Internal Only and in the newest archive folders
   (Previous Regular / Special Meetings > <TYPE>_<DATE> > Internal Only). These are the files the
   minutes skill makes from the _NOTES file. The bullets under the "Future Agenda Items" heading are
   saved in "Agenda items from minutes.json" (System Status > Agenda Distribution). The Clerk Hub's
   Agenda tab adds them to its Future list the next time it opens.
   - Raw _NOTES files are never read: items come in once the formatted minutes exist.
   - Each meeting is read once. A meeting older than the newest one already read is skipped, so
     old minutes never refill the lists. The very first run reads only the newest meeting.
   - This script only ever writes that one file; the lists themselves ("Agenda items.json") belong
     to the hub, so the two never overwrite each other.

2. PUT TICKED ITEMS IN AN AGENDA WORD DRAFT
   The hub saves a note items-<time>.json in Agenda Distribution: { kind: "items", draft_id,
   items: [{ id, text, section: "discussion" | "new" }] }. The draft must be a Word file named like
   Agenda_RTBM_20270111_DRAFT.docx in Next Meeting > Internal Only. Each item becomes a numbered
   item under "Discussion/possible action on:" (or "New Business:"), filling the template's
   [Agenda item] placeholders first, then adding new lines after the last item. Placeholders left
   over in a section that got items are removed. An item whose wording is already on the agenda
   is skipped. The draft is saved only if nobody changed it meanwhile (If-Match), and not while
   it is open in Word (SharePoint answers "locked"; the hub then asks to close it and try again).
   The note is filed in Processed with the result, like the agenda notes.

3. SCHEDULED ITEMS (for a later meeting)
   In the hub you can schedule ticked items for a later meeting (a date and time). They stay in
   "Agenda items.json" with that date. Once an agenda Word draft for that date shows up in
   Next Meeting > Internal Only (Agenda_RTBM_20270208_DRAFT.docx), this script puts them in it the
   same way as job 2, and notes each one in "Agenda items placed.json". The hub then moves them to
   "On an agenda". This script only READS "Agenda items.json"; the hub alone writes it.
   An item is placed once: if the draft is open in Word, the next run tries again.

HOW IT STARTS (agenda_items.yml): after every "Dog license emails and certificates" run (the hub
starts that through Make, and the minutes skill's portal sync starts it too), hourly on weekdays
as a backup, and on demand from the Actions tab.

PRIVACY: winclerk.github.io is a PUBLIC repo, so its Actions logs are public. Nothing is
committed, and logs show file names and counts only, never an item's wording.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets). DRY_RUN=1 reads
and builds everything but saves, renames and moves nothing.
"""

import hashlib
import io
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import zipfile
from datetime import datetime, timezone
from html import escape, unescape

import requests

import board_hub as B

# ── Settings (successor-editable) ─────────────────────────────────────
HOST          = "townofwinchester54557.sharepoint.com"
STATUS_SITE   = "/sites/SystemStatus"
WORK_FOLDER   = "Agenda Distribution"
PROCESSED     = "Processed"
INBOX_FILE    = "Agenda items from minutes.json"
LIST_FILE     = "Agenda items.json"            # the hub's lists (read only here)
PLACED_FILE   = "Agenda items placed.json"     # scheduled items this script put in a draft
OK_FILE       = "Agenda OK.json"               # the chair's OK on each draft agenda (board_hub.py)
KEEP_PLACED   = 300
BOARD_DRIVE   = "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV"
DRAFT_FOLDER  = "All Town Board Files/Next Meeting/Internal Only"
# Where minutes are looked for: Next Meeting's Internal Only (and its held-minutes folder), then the
# newest ARCHIVE_COUNT meeting folders of each archive, and their Internal Only folders.
MINUTES_HOME  = ["All Town Board Files/Next Meeting/Internal Only",
                 "All Town Board Files/Next Meeting/Internal Only/Minutes Held for Next Regular Meeting"]
ARCHIVES      = ["All Town Board Files/Previous Regular Meetings", "All Town Board Files/Previous Special Meetings"]
ARCHIVE_COUNT = 2
MAX_ITEMS     = 40          # per meeting, and per note
MAX_TEXT      = 200         # characters per item
KEEP_MEETINGS = 24          # meetings remembered in the inbox file

GRAPH   = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"

NOTE_RE    = re.compile(r"^items-\d{10,15}\.json$")
# Minutes_RTBM_20261214_DRAFT.docx / Minutes_STBM_20261223.docx (never _NOTES)
MINUTES_RE = re.compile(r"^Minutes_([A-Za-z]{1,4}TBM)_(20\d{6})(_DRAFT)?\.docx$", re.IGNORECASE)
DRAFT_RE   = re.compile(r"^Agenda_[A-Za-z]{1,4}TBM_20\d{6}_DRAFT\.docx$", re.IGNORECASE)
ITEM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9!]{10,80}$")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# ── Pure helpers (tested in tools/test_agenda_items.py) ───────────────
def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(text):
    """Wording key for spotting the same item twice: lower case, letters and digits only."""
    t = unicodedata.normalize("NFKD", str(text or "")).lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def clean_text(text):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"^[\u2022\u25cf\u25aa\-\*\u2013]+\s*", "", t)   # a typed bullet
    return t[:MAX_TEXT].strip()


def item_id(meeting, text):
    return hashlib.sha1((meeting + "|" + norm(text)).encode("utf-8")).hexdigest()[:12]


def minutes_key(name):
    """'Minutes_RTBM_20261214_DRAFT.docx' -> ('RTBM_20261214', is_draft) or None."""
    m = MINUTES_RE.match(name or "")
    if not m:
        return None
    return m.group(1).upper() + "_" + m.group(2), bool(m.group(3))


def key_date(key):
    return key.rsplit("_", 1)[-1]


# ---- Word XML: paragraphs as slices of document.xml, so everything else stays byte for byte ----
PARA_RE = re.compile(r"<w:p(?:\s[^>]*)?>.*?</w:p>|<w:p(?:\s[^>]*)?/>", re.S)


def body_paras(xml):
    """[(start, end, xml)] for each top-level paragraph in the body (paragraphs in tables included)."""
    start = xml.find("<w:body>")
    out = []
    for m in PARA_RE.finditer(xml, start if start >= 0 else 0):
        out.append((m.start(), m.end(), m.group(0)))
    return out


def para_text(p):
    p = re.sub(r"<w:delText[^>]*>.*?</w:delText>", "", p, flags=re.S)
    parts = re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>|<w:(tab)\s*/>", p)
    return unescape("".join(t if t else ("\t" if tab else "") for t, tab in parts))


def para_level(p):
    """(ilvl, numId) when the paragraph is a numbered/bulleted list item, else None."""
    m = re.search(r"<w:numPr>(.*?)</w:numPr>", p, re.S)
    if not m:
        return None
    lv = re.search(r'<w:ilvl w:val="(\d+)"', m.group(1))
    nid = re.search(r'<w:numId w:val="(\d+)"', m.group(1))
    if nid and nid.group(1) == "0":
        return None
    return (int(lv.group(1)) if lv else 0, nid.group(1) if nid else "")


FUTURE_RE = re.compile(r"^\s*(\d+[.)]\s*)?future\s+agenda\s+items\s*:?\s*$", re.IGNORECASE)


def future_items(docx_bytes):
    """The bullets under the 'Future Agenda Items' heading of formatted minutes (or an agenda)."""
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    paras = [(para_text(p), para_level(p)) for _, _, p in body_paras(xml)]
    for i, (t, lvl) in enumerate(paras):
        if not FUTURE_RE.match(t):
            continue
        out = []
        for t2, lvl2 in paras[i + 1:]:
            if not t2.strip():
                continue               # a spacer line
            if lvl is not None:        # numbered heading (as in raw notes): items are one level deeper
                if lvl2 is None or lvl2[0] <= lvl[0]:
                    break
                if lvl2[0] != lvl[0] + 1:
                    continue
            elif lvl2 is None:         # plain heading (formatted minutes): items are the list lines after it
                break
            c = clean_text(t2)
            if c:
                out.append(c)
            if len(out) >= MAX_ITEMS:
                break
        return out
    return []


def merge_meeting(inbox, key, file_name, items, now=None):
    """Add one meeting's items to the inbox dict (dropping repeats within the meeting). Returns count."""
    meetings = inbox.setdefault("meetings", {})
    seen, rows = set(), []
    for t in items:
        k = norm(t)
        if not k or k in seen:
            continue
        seen.add(k)
        rows.append({"id": item_id(key, t), "text": t})
    meetings[key] = {"file": file_name, "read": now or utc_now(), "items": rows}
    if len(meetings) > KEEP_MEETINGS:
        for old in sorted(meetings, key=key_date)[:len(meetings) - KEEP_MEETINGS]:
            del meetings[old]
    return len(rows)


def meetings_to_read(inbox, found):
    """found: {key: file_info}. Which keys to read now: none older than the newest already read;
    on the very first run only the newest."""
    done = (inbox or {}).get("meetings", {})
    if not found:
        return []
    if not done:
        newest = max(found, key=key_date)
        return [newest]
    latest = max(key_date(k) for k in done)
    return sorted((k for k in found if k not in done and key_date(k) >= latest), key=key_date)


def parent_path(item):
    """'All Town Board Files/Next Meeting/Internal Only' from a driveItem's parentReference.path."""
    p = urllib.parse.unquote(((item or {}).get("parentReference") or {}).get("path") or "")
    return p.split("root:", 1)[1].strip("/") if "root:" in p else ""


DATE_RE = re.compile(r"^20\d\d-\d\d-\d\d$")
DRAFT_DATE_RE = re.compile(r"^Agenda_([A-Za-z]{1,4})TBM_(20\d{2})(\d{2})(\d{2})_DRAFT\.docx$", re.IGNORECASE)


def scheduled_items(lists, placed):
    """Items in the hub's lists that are scheduled for a meeting date and not placed yet:
    [{id, text, section, date, kind}]."""
    done = (placed or {}).get("placed", {}) if isinstance(placed, dict) else {}
    out = []
    for key in ("priority", "future"):
        for r in (lists or {}).get(key, []) if isinstance(lists, dict) else []:
            if not isinstance(r, dict):
                continue
            m = r.get("meeting")
            iid, text = r.get("id"), clean_text(r.get("text"))
            if not isinstance(m, dict) or not DATE_RE.match(str(m.get("date", ""))):
                continue
            if not isinstance(iid, str) or not ITEM_ID_RE.match(iid) or not text or iid in done:
                continue
            out.append({"id": iid, "text": text, "section": "new" if r.get("section") == "new" else "discussion",
                        "date": m["date"], "kind": "special" if m.get("kind") == "special" else "regular"})
    return out


def draft_for(drafts, date, kind):
    """The Word draft for a meeting date: [{name, ...}] -> one, preferring the matching meeting kind."""
    hits = []
    for d in drafts:
        m = DRAFT_DATE_RE.match(d.get("name", ""))
        if m and f"{m.group(2)}-{m.group(3)}-{m.group(4)}" == date:
            hits.append((m.group(1).upper().startswith("S") == (kind == "special"), d))
    hits.sort(key=lambda h: not h[0])
    return hits[0][1] if hits else None


def check_note(name, note):
    """(clean note, None) or (None, reason refused)."""
    if not NOTE_RE.match(name or ""):
        return None, "not an items note"
    if not isinstance(note, dict) or note.get("kind") != "items":
        return None, "the note couldn't be read"
    did = note.get("draft_id")
    if not isinstance(did, str) or not DRIVE_ID_RE.match(did):
        return None, "the note doesn't say which Word draft"
    raw = note.get("items")
    if not isinstance(raw, list) or not raw:
        return None, "the note has no items"
    items = []
    for r in raw[:MAX_ITEMS]:
        if not isinstance(r, dict):
            continue
        iid, text = r.get("id"), clean_text(r.get("text"))
        if not isinstance(iid, str) or not ITEM_ID_RE.match(iid) or not text:
            continue
        items.append({"id": iid, "text": text, "section": "new" if r.get("section") == "new" else "discussion"})
    if not items:
        return None, "the note has no readable items"
    return {"kind": "items", "draft_id": did, "items": items}, None


# ---- putting items in the agenda draft ----
DISCUSSION_RE = re.compile(r"^\s*(\d+[.)]\s*)?discussion\s*/?\s*(and\s*)?(possible\s+)?action", re.IGNORECASE)
NEWBIZ_RE     = re.compile(r"^\s*(\d+[.)]\s*)?new\s+business\b", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"^\s*\[[^\]]{0,60}\]\s*$")
RUN_RE = re.compile(r"<w:r(?:\s[^>]*)?>.*?</w:r>|<w:r(?:\s[^>]*)?/>", re.S)


def _text_run(rpr, text):
    return f"<w:r>{rpr}<w:t xml:space=\"preserve\">{escape(text, quote=False)}</w:t></w:r>"


def _first_rpr(p):
    for r in RUN_RE.findall(p):
        if "<w:t" in r:
            m = re.search(r"<w:rPr>.*?</w:rPr>", r, re.S)
            return m.group(0) if m else ""
    m = re.search(r"<w:pPr>.*?<w:rPr>(.*?)</w:rPr>.*?</w:pPr>", p, re.S)
    return f"<w:rPr>{m.group(1)}</w:rPr>" if m else ""


def _set_text(p, text):
    """Same paragraph (same numbering and look), new wording. Runs without text (a drawing) stay."""
    rpr = _first_rpr(p)
    keep = [r for r in RUN_RE.findall(p) if "<w:t" not in r and "<w:tab" not in r and "<w:br" not in r]
    head = re.match(r"<w:p(?:\s[^>]*)?>", p).group(0)
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", p, re.S)
    return head + (ppr.group(0) if ppr else "") + "".join(keep) + _text_run(rpr, text) + "</w:p>"


def _clone(p, text):
    """A new list item shaped like p, with no drawings or bookmarks, and no Word ids."""
    head = re.match(r"<w:p(?:\s[^>]*)?>", p).group(0)
    head = re.sub(r'\s+w14:(paraId|textId)="[^"]*"', "", head)
    head = re.sub(r'\s+w:rsid\w*="[^"]*"', "", head)
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", p, re.S)
    return head + (ppr.group(0) if ppr else "") + _text_run(_first_rpr(p), text) + "</w:p>"


def _drawing_runs(p):
    return [r for r in RUN_RE.findall(p) if "<w:t" not in r and ("<w:drawing" in r or "<mc:AlternateContent" in r or "<w:pict" in r)]


def _find_section(paras, rx):
    """(heading index, [member indexes]) for a heading like 'Discussion/possible action on:'."""
    for i, (_, _, p) in enumerate(paras):
        lvl = para_level(p)
        if lvl is None or not rx.match(para_text(p)):
            continue
        members = []
        for j in range(i + 1, len(paras)):
            l2 = para_level(paras[j][2])
            if l2 is None or l2[1] != lvl[1] or l2[0] <= lvl[0]:
                break
            members.append(j)
        return i, members, lvl
    return None


def agenda_item_keys(xml):
    return {norm(para_text(p)) for _, _, p in body_paras(xml) if para_level(p) and norm(para_text(p))}


def insert_items(xml, items):
    """document.xml text + items -> (new xml, {"added": [ids], "skipped": {id: reason}, "moved": n}).
    Raises ValueError when the agenda has no 'Discussion/possible action on:' heading."""
    report = {"added": [], "skipped": {}, "fallback": []}
    have = agenda_item_keys(xml)
    want = {"discussion": [], "new": []}
    for it in items:
        k = norm(it["text"])
        if k in have:
            report["skipped"][it["id"]] = "already on the agenda"
            continue
        have.add(k)
        want[it["section"]].append(it)
    paras = body_paras(xml)
    if _find_section(paras, DISCUSSION_RE) is None:
        raise ValueError("no Discussion/possible action on: heading in the draft")
    if want["new"] and _find_section(paras, NEWBIZ_RE) is None:
        report["fallback"] = [it["id"] for it in want["new"]]
        want["discussion"] += want["new"]
        want["new"] = []
    for section, rx in (("discussion", DISCUSSION_RE), ("new", NEWBIZ_RE)):
        todo = want[section]
        if not todo:
            continue
        paras = body_paras(xml)
        head, members, lvl = _find_section(paras, rx)
        first = [j for j in members if para_level(paras[j][2])[0] == lvl[0] + 1]
        holders = [j for j in first if PLACEHOLDER_RE.match(para_text(paras[j][2]))]
        model = next((paras[j][2] for j in first if j not in holders), None) or (paras[holders[0]][2] if holders else None)
        if model is None:   # a heading with no items under it: copy the heading's look one level down
            model = re.sub(r'<w:ilvl w:val="\d+"', f'<w:ilvl w:val="{lvl[0] + 1}"', paras[head][2])
            model = re.sub(r"<w:b\s*/>|<w:bCs\s*/>|<w:b w:val=\"[^\"]*\"\s*/>|<w:bCs w:val=\"[^\"]*\"\s*/>", "", model)
        new = {}        # paragraph index -> replacement xml
        extra = []      # new paragraphs after the section
        queue = list(holders)
        for it in todo:
            if queue:
                j = queue.pop(0)
                new[j] = _set_text(paras[j][2], it["text"])
            else:
                extra.append(_clone(model, it["text"]))
            report["added"].append(it["id"])
        moved = []
        for j in queue:                       # unused placeholders in this section go
            moved += _drawing_runs(paras[j][2])
            new[j] = ""
        if moved:                             # a picture anchored to a removed placeholder stays on the page
            hp = new.get(head, paras[head][2])
            new[head] = hp[:hp.rfind("</w:p>")] + "".join(moved) + "</w:p>"
        last = members[-1] if members else head
        out, pos = [], 0
        for j, (s, e, p) in enumerate(paras):
            if j in new or j == last:
                out.append(xml[pos:s])
                out.append(new.get(j, p))
                if j == last:
                    out.append("".join(extra))
                pos = e
        out.append(xml[pos:])
        xml = "".join(out)
    return xml, report


def rebuild_docx(docx_bytes, new_xml):
    src = zipfile.ZipFile(io.BytesIO(docx_bytes))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for info in src.infolist():
            data = new_xml.encode("utf-8") if info.filename == "word/document.xml" else src.read(info.filename)
            out.writestr(info, data)
    return buf.getvalue()


def add_to_draft(docx_bytes, items):
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    new_xml, report = insert_items(xml, items)
    return (rebuild_docx(docx_bytes, new_xml) if report["added"] else None), report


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

    def get(self, path, params=None, raw=False):
        r = requests.get(GRAPH + path, headers=self.h, params=params, timeout=120)
        if raw:
            return r
        r.raise_for_status()
        return r.json()

    def work_url(self, *parts):
        p = "/".join(urllib.parse.quote(x, safe="") for x in (WORK_FOLDER,) + parts)
        return f"/drives/{self.status_drive}/root:/{p}:"

    def board_path(self, path):
        return f"/drives/{BOARD_DRIVE}/root:/" + "/".join(urllib.parse.quote(x, safe="") for x in path.split("/")) + ":"

    def children(self, path):
        r = self.get(self.board_path(path) + "/children",
                     {"$select": "id,name,file,folder,eTag,parentReference", "$top": "200"}, raw=True)
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json().get("value", [])

    def put_work(self, parts, data, ctype, etag=None):
        if DRY_RUN:
            print(f"   [dry run] would save {'/'.join(parts)} ({len(data)} bytes)")
            return {}
        h = dict(self.h, **{"Content-Type": ctype})
        if etag:
            h["If-Match"] = etag
        r = requests.put(GRAPH + self.work_url(*parts) + "/content", headers=h, data=data, timeout=180)
        r.raise_for_status()
        return r.json()

    def read_work(self, name):
        """(text, eTag) or (None, None)."""
        r = self.get(self.work_url(name), {"$select": "id,eTag"}, raw=True)
        if r.status_code == 404:
            return None, None
        r.raise_for_status()
        etag = r.json().get("eTag")
        c = self.get(self.work_url(name) + "/content", raw=True)
        c.raise_for_status()
        return c.content.decode("utf-8-sig", errors="replace"), etag

    def board_bytes(self, item_id):
        r = self.get(f"/drives/{BOARD_DRIVE}/items/{urllib.parse.quote(item_id, safe='!')}/content", raw=True)
        r.raise_for_status()
        return r.content

    def board_item(self, item_id):
        r = self.get(f"/drives/{BOARD_DRIVE}/items/{urllib.parse.quote(item_id, safe='!')}",
                     {"$select": "id,name,eTag,file,parentReference"}, raw=True)
        if r.status_code in (400, 404):
            return None
        r.raise_for_status()
        return r.json()

    def save_board(self, item_id, data, etag):
        """Returns 'ok', 'changed' (someone saved it meanwhile) or 'locked' (open in Word)."""
        if DRY_RUN:
            print(f"   [dry run] would save the Word draft ({len(data)} bytes)")
            return "ok"
        h = dict(self.h, **{"Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            "If-Match": etag})
        r = requests.put(f"{GRAPH}/drives/{BOARD_DRIVE}/items/{urllib.parse.quote(item_id, safe='!')}/content",
                         headers=h, data=data, timeout=180)
        if r.status_code == 412:
            return "changed"
        if r.status_code == 423:
            return "locked"
        r.raise_for_status()
        return "ok"

    def waiting_notes(self):
        r = self.get(self.work_url() + "/children", {"$select": "id,name,file", "$top": "200"}, raw=True)
        if r.status_code == 404:
            return []
        r.raise_for_status()
        notes = [i for i in r.json().get("value", []) if "file" in i and NOTE_RE.match(i.get("name", ""))]
        return sorted(notes, key=lambda i: int(re.findall(r"\d+", i["name"])[-1]))

    def delete_work(self, item_id):
        if not DRY_RUN:
            requests.delete(f"{GRAPH}/drives/{self.status_drive}/items/{item_id}", headers=self.h, timeout=60)


# ── Job 1: minutes ────────────────────────────────────────────────────
def find_minutes(g):
    """{meeting key: graph item} preferring the final file, then the _DRAFT."""
    folders = list(MINUTES_HOME)
    for arch in ARCHIVES:
        subs = [c for c in g.children(arch) if "folder" in c and re.search(r"_20\d{6}$", c["name"])]
        subs.sort(key=lambda c: c["name"][-8:], reverse=True)
        for c in subs[:ARCHIVE_COUNT]:
            folders += [arch + "/" + c["name"], arch + "/" + c["name"] + "/Internal Only"]
    found = {}
    for f in folders:
        for c in g.children(f):
            k = minutes_key(c.get("name")) if "file" in c else None
            if not k:
                continue
            key, is_draft = k
            prev = found.get(key)
            if prev is None or (prev["_draft"] and not is_draft):
                found[key] = dict(c, _draft=is_draft)
    return found


def read_minutes(g):
    text, etag = g.read_work(INBOX_FILE)
    try:
        inbox = json.loads(text) if text else {}
        if not isinstance(inbox, dict):
            inbox = {}
    except ValueError:
        print(f"! {INBOX_FILE} couldn't be read; leaving it alone this run")
        return
    found = find_minutes(g)
    todo = meetings_to_read(inbox, found)
    print(f"Minutes found: {len(found)}; new to read: {len(todo)}")
    changed = False
    for key in todo:
        item = found[key]
        try:
            items = future_items(g.board_bytes(item["id"]))
        except (zipfile.BadZipFile, KeyError):
            print(f" - {item['name']}: not a readable Word file; skipped")
            continue
        n = merge_meeting(inbox, key, item["name"], items)
        changed = True
        print(f" - {item['name']}: {n} future agenda item(s)")
    if changed:
        inbox["_help"] = ("Written by agenda_items.py (GitHub) from the Future Agenda Items in Town Board minutes. "
                          "The Clerk Hub's Agenda tab adds new ones to its Future list. Edit the lists in the hub, not here.")
        inbox["updated"] = utc_now()
        try:
            g.put_work((INBOX_FILE,), json.dumps(inbox, indent=1).encode("utf-8"), "application/json", etag)
        except requests.HTTPError as e:
            print(f"! could not save {INBOX_FILE} ({e.response.status_code if e.response is not None else '?'}); next run tries again")


# ── Job 2: notes from the hub ─────────────────────────────────────────
def do_note(g, note):
    draft = g.board_item(note["draft_id"])
    if not draft or "file" not in draft:
        return {"result": "refused: the Word draft wasn't found"}
    if parent_path(draft) != DRAFT_FOLDER or not DRAFT_RE.match(draft.get("name", "")):
        return {"result": "refused: only an agenda Word draft (named like Agenda_RTBM_20270111_DRAFT.docx) in Next Meeting > Internal Only can be changed"}
    try:
        data, report = add_to_draft(g.board_bytes(draft["id"]), note["items"])
    except (zipfile.BadZipFile, KeyError):
        return {"result": "failed: the Word draft couldn't be read", "draft": draft["name"]}
    except ValueError:
        return {"result": "failed: the draft has no \"Discussion/possible action on:\" heading to add items under", "draft": draft["name"]}
    res = {"draft": draft["name"], "added": report["added"], "skipped": report["skipped"], "fallback": report["fallback"]}
    if not data:
        res["result"] = "done: nothing new to add"
        return res
    how = g.save_board(draft["id"], data, draft.get("eTag"))
    if how == "locked":
        return {"result": "failed: the Word draft is open, so SharePoint wouldn't let it be changed. Close it in Word and try again", "draft": draft["name"]}
    if how == "changed":
        return {"result": "failed: the Word draft changed while the items were being added. Try again", "draft": draft["name"]}
    res["result"] = f"done: added {len(report['added'])}"
    return res


def file_note(g, item, note, result):
    body = dict(note) if isinstance(note, dict) else {"raw": str(note)[:500]}
    body.update(result)
    body["processed"] = utc_now()
    if DRY_RUN:
        print(f"   [dry run] would file {item['name']}: {result.get('result', '').split(':')[0]}")
        return
    try:
        g.put_work((PROCESSED, item["name"]), json.dumps(body, indent=1).encode("utf-8"), "application/json")
    except requests.HTTPError as e:
        print(f"   ! could not file {item['name']} ({e.response.status_code if e.response is not None else '?'}); left in place")
        return
    g.delete_work(item["id"])


def run_notes(g):
    notes = g.waiting_notes()
    print(f"Item notes waiting: {len(notes)}")
    for item in notes:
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
                result = do_note(g, clean)
            except requests.HTTPError as e:
                print(f"   ! Graph error {e.response.status_code if e.response is not None else '?'}; note left for the next run")
                continue
        print(f"   {result['result'].split(':')[0]} ({len(result.get('added', []))} added, {len(result.get('skipped', {}))} skipped)")
        file_note(g, item, note, result)


# ── Job 3: scheduled items ────────────────────────────────────────────
def place_scheduled(g):
    text, _ = g.read_work(LIST_FILE)
    if not text:
        return
    try:
        lists = json.loads(text)
    except ValueError:
        print(f"! {LIST_FILE} couldn't be read; skipped scheduled items")
        return
    ptext, petag = g.read_work(PLACED_FILE)
    try:
        placed = json.loads(ptext) if ptext else {}
        if not isinstance(placed, dict):
            placed = {}
    except ValueError:
        print(f"! {PLACED_FILE} couldn't be read; leaving it alone this run")
        return
    todo = scheduled_items(lists, placed)
    print(f"Scheduled items waiting: {len(todo)}")
    if not todo:
        return
    drafts = [c for c in g.children(DRAFT_FOLDER) if "file" in c and DRAFT_RE.match(c.get("name", ""))]
    groups = {}
    for it in todo:
        d = draft_for(drafts, it["date"], it["kind"])
        if d:
            groups.setdefault(d["id"], (d, []))[1].append(it)
    print(f"Drafts ready for them: {len(groups)}")
    rows = placed.setdefault("placed", {})
    changed = False
    for d, items in groups.values():
        try:
            data, report = add_to_draft(g.board_bytes(d["id"]), items)
        except (zipfile.BadZipFile, KeyError, ValueError):
            print(f" - {d['name']}: couldn't add to this draft; skipped")
            continue
        if data:
            how = g.save_board(d["id"], data, d.get("eTag"))
            if how != "ok":
                print(f" - {d['name']}: {how}; next run tries again")
                continue
        now = utc_now()
        for iid in report["added"] + [k for k, why in report["skipped"].items() if why == "already on the agenda"]:
            rows[iid] = {"draft": d["name"], "at": now}
        changed = True
        print(f" - {d['name']}: {len(report['added'])} added, {len(report['skipped'])} already there")
    if changed:
        if len(rows) > KEEP_PLACED:
            for k in sorted(rows, key=lambda k: rows[k].get("at", ""))[:len(rows) - KEEP_PLACED]:
                del rows[k]
        placed["_help"] = ("Written by agenda_items.py (GitHub): scheduled agenda items it put in a meeting's Word draft. "
                           "The Clerk Hub moves them to On an agenda.")
        placed["updated"] = utc_now()
        try:
            g.put_work((PLACED_FILE,), json.dumps(placed, indent=1).encode("utf-8"), "application/json", petag)
        except requests.HTTPError as e:
            print(f"! could not save {PLACED_FILE} ({e.response.status_code if e.response is not None else '?'})")


# ── Job 4: the Town Board's side of the staff Hub (board_hub.py) ─────
# Luke, Jan 2 2027: the board sees the current lists (no names on who suggested what) and the chair can OK
# the agenda. Writes agenda.json in Board Hub - Internal Only; keeps the chair's OKs in Agenda OK.json.
def board_agenda(g):
    hub = B.Board(g.h)
    hub.ensure()
    roles = hub.roles()
    r = hub._req("GET", hub.path("Next Meeting", "Internal Only", base=["All Town Board Files"])
                 + "/children?$top=200&$select=id,name,webUrl,lastModifiedDateTime,file")
    r.raise_for_status()
    drafts = [{"id": i["id"], "name": i["name"], "url": i.get("webUrl", ""), "modified": i.get("lastModifiedDateTime", "")}
              for i in r.json().get("value", []) if "file" in i and DRAFT_RE.match(i.get("name", ""))]
    drafts.sort(key=lambda d: d["name"][-19:])
    text, etag = g.read_work(OK_FILE)
    try:
        oks = json.loads(text) if text else {}
    except ValueError:
        oks = {}
    oks = oks if isinstance(oks, dict) else {}
    by_id = {d["id"]: d for d in drafts}
    changed = False
    for (kind, _rid, _ms), it in hub.notes({"agenda-ok"}):
        note = hub.read_note(it) or {}
        email, display = B.saved_by(it)
        d = by_id.get(str(note.get("draft_id") or ""))
        if B.role_of(roles, email) != "chair":
            result = "refused: only the chair can OK the agenda"
        elif not d:
            result = "refused: that draft agenda isn't in Next Meeting any more"
        else:
            oks[d["id"]] = {"name": d["name"], "by": roles["names"].get(email) or display or email,
                            "at": utc_now(), "modified": d["modified"]}
            changed = True
            result = "done: agenda OK recorded"
        print(f" Board note agenda-ok: {result.split(':')[0]}")
        hub.file_note(it, note, result)
    kept = {k: v for k, v in oks.items() if k in by_id}          # drafts that left Next Meeting drop off
    changed = changed or kept != oks
    oks = kept
    if changed:
        g.put_work((OK_FILE,), json.dumps(oks, indent=1).encode("utf-8"), "application/json")
    lists_text, _ = g.read_work(LIST_FILE)
    try:
        lists = json.loads(lists_text) if lists_text else {}
    except ValueError:
        lists = {}
    hub.write("agenda.json", B.agenda_view(lists, drafts, oks, utc_now()))


def main():
    print("Signing in to Microsoft Graph...")
    g = Graph()
    run_notes(g)
    read_minutes(g)
    place_scheduled(g)
    try:
        board_agenda(g)
    except Exception as e:          # the board's copy never stops the agenda work
        print(f"! board agenda failed: {type(e).__name__}")


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as e:
        print(f"Graph request failed ({e.response.status_code if e.response is not None else '?'}).")
        sys.exit(1)
