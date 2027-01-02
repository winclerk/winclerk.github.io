"""board_hub.py: the Town Board's side of the staff Hub (https://records.winchesterwi.com/hub/board/).

Luke, Jan 2, 2027: the chair and supervisors get their own side of the Hub.
  - Agenda items: they see the current Priority and Future lists, read only, with no names on who
    suggested what. Suggestions are emailed to the Clerk from the board page; only the Clerk sees them.
  - The chair can mark a draft agenda OK; the Clerk sees the OK.
  - Incident reports are view only, except the Clerk (and staff: John and Adeline, Luke: "They can update")
    and one supervisor or the chair, picked per incident, who may post status updates. Updates are short
    dated status lines only: "The incidents should not have decisions made in them or discussions; they
    should only update the current status of the incidents."

Where it lives (Town Board site, All Town Board Files/Board Hub - Internal Only; the portal sync never
publishes a folder with "Internal Only" in its name):
  agenda.json       written by agenda_items.py: the lists (text only) and the draft agendas with the chair's OK
  incidents.json    written by incident_reports.py: the reports the board may read, with status updates
  Notes/            what the board page saves: agenda-ok-<ms>.json, statement-<ms>.json (board_statements.py), incident-status-<IR number>-<ms>.json,
                    incident-updater-<IR number>-<ms>.json. Each is checked, applied and filed in Notes/Processed
                    with its result.

Who is who: "Board Hub roles.json" in the System Status site's ClerkHubStatus folder (only staff can open it):
  { "staff": ["luke@winchester.wi.gov", ...], "chair": "...@winchester.wi.gov", "supervisors": ["..."] }
The first run makes it with the staff filled in; the Clerk types the chair's and supervisors' addresses.
A note counts only when SharePoint's own record of who saved it matches a role here, so nobody can post as
someone else. The board page shows sections by the Entra app's roles (STAFF-HUB-SETUP.md); this file is what
GitHub trusts.

No Claude, no credits. PUBLIC repo: prints note kinds and report numbers only, never names or text.
"""
import json
import os
import re
import urllib.parse
from datetime import datetime, timezone

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
HOST = "townofwinchester54557.sharepoint.com"
STATUS_SITE = "/sites/SystemStatus"
BOARD_DRIVE = "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV"    # Town Board site documents
BOARD_BASE = ["All Town Board Files", "Board Hub - Internal Only"]
NOTES = "Notes"
NOTES_DONE = "Processed"
ROLES_PATH = ["ClerkHubStatus", "Board Hub roles.json"]
DEFAULT_STAFF = ["luke@winchester.wi.gov", "john@winchester.wi.gov", "adeline@winchester.wi.gov"]
STATUS_MAX = 300            # characters in one status update
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"

IR_ID = r"IR-\d{8}-\d{2,3}"
NOTE_RE = re.compile(r"^(agenda-ok|statement|incident-status|incident-updater)-(?:(" + IR_ID + r")-)?(\d{10,15})\.json$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


# ── Pure helpers (tested in tools/test_board_hub.py) ──────────────────
def norm_email(v):
    v = str(v or "").strip().lower()
    return v if EMAIL_RE.match(v) else ""


def clean_roles(raw):
    raw = raw if isinstance(raw, dict) else {}
    staff = sorted({e for e in (norm_email(x) for x in raw.get("staff") or []) if e})
    chair = norm_email(raw.get("chair"))
    sups = sorted({e for e in (norm_email(x) for x in raw.get("supervisors") or []) if e} - {chair})
    names = {norm_email(k): str(v)[:60] for k, v in (raw.get("names") or {}).items() if norm_email(k)}
    return {"staff": staff, "chair": chair, "supervisors": sups, "names": names}


def role_of(roles, email):
    """'staff', 'chair', 'supervisor' or '' for an address."""
    e = norm_email(email)
    if not e:
        return ""
    if e in roles["staff"]:
        return "staff"
    if e == roles["chair"]:
        return "chair"
    if e in roles["supervisors"]:
        return "supervisor"
    return ""


def board_members(roles):
    """The people who may be picked as an incident's updater: the chair and the supervisors."""
    out = ([roles["chair"]] if roles["chair"] else []) + list(roles["supervisors"])
    return [{"email": e, "name": roles["names"].get(e, ""), "role": "chair" if e == roles["chair"] else "supervisor"} for e in out]


def clean_status(text):
    """One status line: spaces squeezed, at most STATUS_MAX characters."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t[:STATUS_MAX].strip()


def parse_note_name(name):
    """(kind, report id or '', ms) or None."""
    m = NOTE_RE.match(name or "")
    if not m:
        return None
    kind, rid, ms = m.group(1), m.group(2) or "", m.group(3)
    if kind.startswith("incident") and not rid:
        return None
    if kind in ("agenda-ok", "statement") and rid:
        return None
    return kind, rid, ms


def saved_by(item):
    """The address SharePoint recorded for whoever saved the file (never what the note says about itself)."""
    u = ((item or {}).get("createdBy") or {}).get("user") or {}
    return norm_email(u.get("email") or u.get("userPrincipalName")), str(u.get("displayName") or "")[:60]


def check_incident_note(kind, note, by_email, roles, row):
    """(update dict for the caller, None) or (None, why refused). row is the report's log row (dict) or None."""
    if row is None:
        return None, "refused: no such report"
    who = role_of(roles, by_email)
    if not who:
        return None, "refused: saved by someone without a Board Hub role"
    if kind == "incident-updater":
        if who != "staff":
            return None, "refused: only staff pick an incident's updater"
        want = norm_email(note.get("updater")) if note.get("updater") else ""
        if want and role_of(roles, want) not in ("chair", "supervisor"):
            return None, "refused: the updater has to be the chair or a supervisor"
        return {"board_updater": want}, None
    if kind == "incident-status":
        text = clean_status(note.get("text"))
        if not text:
            return None, "refused: the status update is empty"
        if who in ("chair", "supervisor") and norm_email(row.get("board_updater")) != by_email:
            return None, "refused: only this incident's updater can post its status"
        return {"status_text": text}, None
    return None, "refused: unknown note"


def status_line(stamp, name, text):
    return f"{stamp} | {name} | {text}"


def parse_status_lines(cell):
    out = []
    for line in str(cell or "").splitlines():
        parts = line.split(" | ", 2)
        if len(parts) == 3 and parts[2].strip():
            out.append({"at": parts[0].strip(), "by": parts[1].strip(), "text": parts[2].strip()})
    return out


def agenda_view(lists, drafts, oks, now):
    """What agenda.json holds: list texts only (no 'from', no ids), and each draft with its OK."""
    def items(key):
        out = []
        for it in (lists or {}).get(key) or []:
            if isinstance(it, dict) and str(it.get("text") or "").strip():
                m = it.get("meeting") if isinstance(it.get("meeting"), dict) else None
                out.append({"text": str(it["text"]).strip()[:200],
                            "section": "new" if it.get("section") == "new" else "discussion",
                            "for": (m or {}).get("date", "")})
        return out
    ds = []
    for d in drafts:
        ok = oks.get(d["id"]) or {}
        changed = bool(ok) and ok.get("modified") and d.get("modified") and d["modified"] > ok["modified"]
        ds.append({"id": d["id"], "name": d["name"], "url": d.get("url", ""), "modified": d.get("modified", ""),
                   "ok_by": ok.get("by", ""), "ok_at": ok.get("at", ""), "changed_since_ok": bool(changed)})
    return {"generated": now, "priority": items("priority"), "future": items("future"), "drafts": ds}


# ── Graph (uses the caller's signed-in headers) ───────────────────────
class Board:
    def __init__(self, headers):
        self.h = headers
        self._status_drive = None

    def _req(self, method, url, **kw):
        h = dict(self.h)
        h.update(kw.pop("headers", {}))
        return requests.request(method, url if url.startswith("http") else GRAPH + url, headers=h, timeout=120, **kw)

    def path(self, *parts, drive=BOARD_DRIVE, base=BOARD_BASE):
        p = "/".join(urllib.parse.quote(x, safe="") for x in list(base) + list(parts))
        return f"/drives/{drive}/root:/{p}:"

    def status_drive(self):
        if not self._status_drive:
            r = self._req("GET", f"/sites/{HOST}:{STATUS_SITE}:/drive?$select=id")
            r.raise_for_status()
            self._status_drive = r.json()["id"]
        return self._status_drive

    def ensure(self):
        """Makes Board Hub - Internal Only, Notes and Notes/Processed if they're missing."""
        if DRY_RUN:
            return
        for i in range(1, len(BOARD_BASE) + 3):
            parts = (BOARD_BASE + [NOTES, NOTES_DONE])[:i]
            if self._req("GET", self.path(*parts, base=[])).ok:
                continue
            parent = self.path(*parts[:-1], base=[]) if len(parts) > 1 else f"/drives/{BOARD_DRIVE}/root"
            r = self._req("POST", parent + "/children", json={"name": parts[-1], "folder": {},
                                                                "@microsoft.graph.conflictBehavior": "fail"})
            if not r.ok and r.status_code != 409:
                r.raise_for_status()

    def roles(self):
        """Reads Board Hub roles.json; makes it (staff filled in) the first time."""
        url = self.path(*ROLES_PATH, drive=self.status_drive(), base=[])
        r = self._req("GET", url + "/content")
        if r.status_code == 404:
            tmpl = {"_help": "Who can do what on the Town Board's side of the staff Hub (board_hub.py). Type the "
                             "chair's and each supervisor's Town email address. staff can do everything; the chair "
                             "can OK a draft agenda; an incident's updater (picked by staff) can post its status.",
                    "staff": DEFAULT_STAFF, "chair": "", "supervisors": [], "names": {}}
            if not DRY_RUN:
                self._req("PUT", url + "/content", data=json.dumps(tmpl, indent=1).encode("utf-8"),
                          headers={"Content-Type": "application/json"})
            print(" Made Board Hub roles.json (the chair and supervisors are still to be filled in)")
            return clean_roles(tmpl)
        r.raise_for_status()
        try:
            return clean_roles(json.loads(r.content.decode("utf-8-sig")))
        except ValueError:
            print(" ! Board Hub roles.json isn't valid JSON; board notes are refused until it's fixed")
            return clean_roles({})

    def notes(self, kinds):
        """Waiting notes of these kinds, oldest first, each with SharePoint's createdBy."""
        r = self._req("GET", self.path(NOTES) + "/children?$top=200&$select=id,name,file,createdBy,createdDateTime")
        if r.status_code == 404:
            return []
        r.raise_for_status()
        out = []
        for it in r.json().get("value", []):
            p = parse_note_name(it.get("name"))
            if "file" in it and p and p[0] in kinds:
                out.append((p, it))
        return sorted(out, key=lambda x: int(x[0][2]))

    def read_note(self, item):
        r = self._req("GET", f"/drives/{BOARD_DRIVE}/items/{item['id']}/content")
        if not r.ok:
            return None
        try:
            v = json.loads(r.content.decode("utf-8-sig"))
            return v if isinstance(v, dict) else None
        except ValueError:
            return None

    def file_note(self, item, note, result):
        """Saves the note with its result in Notes/Processed, then takes it out of Notes."""
        body = dict(note or {})
        body["result"] = result
        body["processed"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if DRY_RUN:
            print(f"   [dry run] would file a note: {result.split(':')[0]}")
            return
        up = self._req("PUT", self.path(NOTES, NOTES_DONE, item["name"]) + "/content?@microsoft.graph.conflictBehavior=rename",
                       data=json.dumps(body, indent=1).encode("utf-8"), headers={"Content-Type": "application/json"})
        if up.ok:
            self._req("DELETE", f"/drives/{BOARD_DRIVE}/items/{item['id']}")

    def write(self, name, obj):
        if DRY_RUN:
            print(f"   [dry run] would save {name}")
            return
        r = self._req("PUT", self.path(name) + "/content", data=json.dumps(obj, indent=1).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        r.raise_for_status()
