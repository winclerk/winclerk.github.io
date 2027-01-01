"""
fire_signs.py: fire number (address) signs and road signs, from request to the county's notice. Built Jan 1, 2027
(Luke: "We need to add fire and street signs as a tab in the hub"; he picked the preview on Dec 31, 2026, with no
90-day clock ("we only order twice a year") and the parcel optional, and asked that Kyle Larson's emails keep the
list up to date).

THE RECORD is Luke's own workbook, Fire Numbers.xlsx in his OneDrive (Attachments folder; settings.json can point
elsewhere). One sheet per year ("2026", "2027"), header row "Ordered | Installed | Date | New address number |
Pending_street | Old Add Number | Old Street | Notification Date | Map Number | Notes". It is the file he sends the
county, so this script only ever writes single cells in those ten columns, through Excel's own API (the workbook
keeps its checkboxes, colors and his notes), and never uploads a new copy. Rows this script reads:
  - a fire number sign: column D is an address number (like 14265 or "6834 (x2)")
  - another road sign: column D is "NEW SIGN" (his own wording), column E says what and where
  - a road name sign: column D is "ROAD NAME SIGN", column E is the road
  - the "Need to order" list under his notes (column G): road name signs still to order. They stay where he wrote
    them; when one is marked ordered, it gets its own row on the current year's sheet.
New signs (from the Hub or Kyle's emails) go in the first empty row of the current year's sheet.

WHAT THE WORKBOOK DOESN'T HOLD (reference numbers, fee, paid date, when the county was told, holds, who asked and how
to reach them) is kept in Records Archive > Internal Only > Fire and Street Signs > signs-data.json, so none of it
goes to the county with the workbook.

Folder (Records Archive > Documents > Internal Only > Fire and Street Signs, private):
  settings.json         {"workbook_path": "Attachments/Fire Numbers.xlsx", "kyle_mail": true}
  signs-data.json       the Hub-only details above, and which of Kyle's emails have been read
  signs-view.json       what the Clerk Hub's Fire and street signs section shows (written every run)
  Crew install list.pdf the signs ordered and still to go in (not those on hold), to print for the crew
  Hub notes/            what the Hub's buttons save; each is filed in Hub notes/Processed once done

KYLE'S EMAILS (Kyle Larson, Vilas County Addressing Coordinator, kylars@vilascountywi.gov). Each run reads the
Clerk's mailbox for new mail from that one address (the Mail.Read permission set up Dec 30, 2026, which reaches
luke@ only), with plain rules, no AI:
  - "New address assignment for 14265 Harris Creek Ln, Winchester" (also several numbers: "13554, 13566 & 13574
    Basecamp Loop"): each address not in the workbook yet is added as a fire number sign.
  - an attached Excel list of pending sign installations: each address not in the workbook yet is added, and the
    Hub shows which signs he still lists as pending that the workbook has as installed (those belong in the next
    county update).
  - monthly county-wide memos and short replies are skipped.
  - anything else (road name selections, readdressing letters) is listed in the Hub under "From Kyle" to look at.
    There the Clerk can press Ask Claude, which reads that one email with his own Claude usage and suggests the
    signs to add; nothing is added until he presses Add.

Reference numbers: FS- (fire number), RS- (road name), OS- (other road sign), then the date and two digits
(Luke's rule for every workflow, Dec 27 2026), e.g. FS-20270105-07. Given once and kept in signs-data.json.

PRIVACY: winclerk.github.io is a PUBLIC repo, so Actions logs are public. This script never commits anything and
prints counts and reference numbers only, never addresses, names or email text.

Runs from .github/workflows/fire_signs.yml. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing
secrets). DRY_RUN=1 reads everything and writes nothing. No Claude and no credits on GitHub.
"""

import io
import json
import os
import random
import re
import sys
import urllib.parse
from datetime import date, datetime, timedelta

import requests

import records_requests as R
from records_requests import s, clean, as_date, now_stamp, today

# ── Settings ──────────────────────────────────────────────────────────
DRIVE_ID   = R.DRIVE_ID                                  # Records Archive > Documents
BASE       = ["Internal Only", "Fire and Street Signs"]
SETTINGS   = "settings.json"
DATA_FILE  = "signs-data.json"
VIEW_FILE  = "signs-view.json"
CREW_PDF   = "Crew install list.pdf"
NOTES, NOTES_DONE = "Hub notes", "Processed"
OWNER      = "luke@winchester.wi.gov"                   # whose OneDrive holds the workbook, whose mailbox is read
WORKBOOK_PATH = "Attachments/Fire Numbers.xlsx"
KYLE       = "kylars@vilascountywi.gov"
KYLE_START = "2026-12-23T00:00:00Z"                     # Luke sent Kyle the full workbook on Dec 22, 2026
SEEDED_COUNTY = "2026-12-22"                            # installs in that workbook were reported to the county then
NOTE_TRIES = 6                                          # a note the workbook keeps refusing is dropped after this
GRAPH      = R.GRAPH
DRY_RUN    = os.environ.get("DRY_RUN", "") == "1"

HEAD = ["Ordered", "Installed", "Date", "New address number", "Pending_street", "Old Add Number", "Old Street",
        "Notification Date", "Map Number", "Notes"]
KINDS = {"fire": "Fire number sign", "street": "Road name sign", "other": "Other road sign"}
PREFIX = {"fire": "FS", "street": "RS", "other": "OS"}
FEES = ("$50 new address", "$50 replacement", "No charge, readdress", "No fee, road sign")   # Policy 2026-04
STEPS = ("paid", "ordered", "installed", "county")
NOTE_RE = re.compile(r"^note-([A-Za-z0-9-]{1,40})-(\d{1,15})\.json$")
KEY_RE = re.compile(r"^[a-z0-9|#&,:;!? .'/()-]{3,220}$")
NUM_RE = re.compile(r"^\d{3,6}(?: ?\(x\d\))?$")
ROAD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .'/&()-]{1,79}$")
LIMITS = {"road": 80, "text": 160, "map": 40, "notes": 300, "requester": 120, "contact": 120, "hold": 80}


def norm(t):
    return re.sub(r"\s+", " ", s(t).lower().replace(".", "")).strip()


def sign_key(number, road):
    return norm(number) + "|" + norm(road)


def us_date(d):
    d = as_date(d)
    return f"{d.month}/{d.day}/{d.year}" if d else ""


def iso(d):
    d = as_date(d)
    return d.isoformat() if d else ""


# ── Graph ─────────────────────────────────────────────────────────────
def path_url(*parts):
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


class Graph(R.Graph):
    def path(self, *parts):
        return f"{GRAPH}/drives/{DRIVE_ID}/root:/{path_url(*BASE, *parts)}:"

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

    def read_json(self, name, default):
        it = self.item(name)
        if not it or not it.get("id"):
            return default
        try:
            return json.loads(self.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            return default

    def save_json(self, name, value):
        self.upload([name], json.dumps(value, indent=1, default=str).encode("utf-8"), "application/json")

    # the workbook, in the Clerk's OneDrive
    def workbook_item(self, path):
        r = self.get(f"{GRAPH}/users/{OWNER}/drive/root:/{path_url(*path.split('/'))}")
        return r.json() if r.ok else None

    def workbook_bytes(self, item):
        r = self.get(f"{GRAPH}/drives/{item['parentReference']['driveId']}/items/{item['id']}/content")
        r.raise_for_status()
        return r.content

    def write_cells(self, item, sheet, address, values):
        """Writes one range through Excel's own API (keeps checkboxes and formatting). Returns True, or the
           HTTP status when Excel refused (423/409 = the file is busy; try again next run)."""
        if DRY_RUN:
            print(f"   [dry run] would write {sheet}!{address}")
            return True
        url = (f"{GRAPH}/drives/{item['parentReference']['driveId']}/items/{item['id']}/workbook/worksheets/"
               f"{urllib.parse.quote(sheet)}/range(address='{address}')")
        r = self.send("PATCH", url, json={"values": values})
        if r.ok:
            return True
        print(f"   ! workbook write {sheet}!{address} refused ({r.status_code})")
        return r.status_code

    # Kyle's mail
    def kyle_mail_since(self, since_iso):
        sel = "id,subject,receivedDateTime,internetMessageId,body,hasAttachments,webLink,isDraft,from"
        flt = f"from/emailAddress/address eq '{KYLE}' and receivedDateTime ge {since_iso}"
        url = f"{GRAPH}/users/{OWNER}/messages?$filter={urllib.parse.quote(flt)}&$top=50&$select={sel}"
        out, fallback = [], False
        for _ in range(6):
            r = requests.get(url, headers=dict(self.h, Prefer='outlook.body-content-type="text"'), timeout=120)
            if r.status_code in (401, 403):
                raise PermissionError(r.status_code)
            if r.status_code == 400 and not fallback:      # some mailboxes refuse the two filters together
                fallback = True
                url = (f"{GRAPH}/users/{OWNER}/messages?$filter={urllib.parse.quote('receivedDateTime ge ' + since_iso)}"
                       f"&$top=50&$select={sel}")
                continue
            r.raise_for_status()
            j = r.json()
            out += j.get("value", [])
            url = j.get("@odata.nextLink")
            if not url:
                break
        out = [m for m in out if s(((m.get("from") or {}).get("emailAddress") or {}).get("address")).lower() == KYLE]
        return sorted(out, key=lambda m: s(m.get("receivedDateTime")))

    def attachments(self, mid):
        r = self.get(f"{GRAPH}/users/{OWNER}/messages/{mid}/attachments?$select=id,name,contentType,size,isInline")
        if not r.ok:
            return []
        out = []
        for a in r.json().get("value", []):
            if a.get("isInline") or not re.search(r"\.xlsx$", s(a.get("name")), re.I) or int(a.get("size") or 0) > 3_000_000:
                continue
            rr = self.get(f"{GRAPH}/users/{OWNER}/messages/{mid}/attachments/{a['id']}/$value")
            if rr.ok:
                out.append((s(a.get("name")), rr.content))
        return out


# ── Reading the workbook ──────────────────────────────────────────────
def header_row(ws):
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 15)):
        vals = [norm(c.value) for c in row[:10]]
        if len(vals) >= 5 and vals[0] == "ordered" and vals[1] == "installed" and "address number" in vals[3]:
            return row[0].row
    return None


def kind_of(d):
    t = s(d).upper()
    if t == "NEW SIGN":
        return "other"
    if t == "ROAD NAME SIGN":
        return "street"
    if NUM_RE.match(s(d).lower()):
        return "fire"
    return None


class Workbook:
    """The signs in Fire Numbers.xlsx, read once a run (values only), plus where the next new row goes."""

    def __init__(self, data_bytes, today_d=None):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data_bytes), data_only=True)
        self.signs, self.order_list, self.sheets = [], [], []
        years = []
        for ws in wb.worksheets:
            h = header_row(ws)
            if not h:
                continue
            self.sheets.append(ws.title)
            if re.fullmatch(r"\d{4}", ws.title.strip()):
                years.append(ws.title)
            last = h
            for row in ws.iter_rows(min_row=h + 1, max_row=ws.max_row):
                v = [row[i].value if i < len(row) else None for i in range(10)]
                if all(x in (None, "") for x in v):
                    continue
                k = kind_of(v[3])
                if k:
                    last = row[0].row
                    c = v[2]
                    self.signs.append({
                        "sheet": ws.title, "row": row[0].row, "kind": k,
                        "number": s(v[3]) if k == "fire" else "", "road": s(v[4]),
                        "ordered": v[0] is True, "installed": v[1] is True,
                        "installed_on": iso(c) if isinstance(c, (datetime, date)) else "",
                        "c_text": "" if isinstance(c, (datetime, date)) else s(c),
                        "old_number": s(v[5]), "old_road": s(v[6]), "county_date": iso(v[7]),
                        "map": s(v[8]), "notes": s(v[9])})
            # his "Need to order" list (column G, under a cell that says so)
            for col in range(1, 11):
                hits = [c for c in ws.iter_cols(min_col=col, max_col=col, min_row=h + 1, values_only=False)][0]
                for i, c in enumerate(hits):
                    if norm(c.value) == "need to order":
                        for cc in hits[i + 1:]:
                            if cc.value in (None, ""):
                                break
                            self.order_list.append({"sheet": ws.title, "cell": cc.coordinate, "text": s(cc.value)})
                        break
            ws._last_sign_row = last
        self.wb = wb
        y = str((today_d or today()).year)
        self.current = y if y in years else (sorted(years)[-1] if years else (self.sheets[-1] if self.sheets else ""))

    def keys(self):
        out = set()
        for x in self.signs:
            out.add(sign_key(x["number"], x["road"]) if x["kind"] == "fire" else sign_key(x["kind"], x["road"]))
        return out

    def next_row(self, taken=()):
        """The first empty row (A to J) after the last sign row of the current year's sheet."""
        ws = self.wb[self.current]
        h = header_row(ws)
        r = max(getattr(ws, "_last_sign_row", h), h) + 1
        while True:
            if r not in taken and all(ws.cell(row=r, column=c).value in (None, "") for c in range(1, 11)):
                return r
            r += 1


def key_of(x):
    return sign_key(x["number"], x["road"]) if x["kind"] == "fire" else sign_key(x["kind"], x["road"])


def same_place(a_num, a_road, b_num, b_road):
    """The same fire number even when the road is written differently ("CTH O" and "Old County O",
       "E. Birch Lake Rd" and "E Birch Lake Rd"): same digits, and a word or county-road letter in common."""
    da, db = re.sub(r"\D", "", s(a_num))[:6], re.sub(r"\D", "", s(b_num))[:6]
    if not da or da != db:
        return False
    la, lb = LETTER_ROAD_RE.match(norm(a_road)), LETTER_ROAD_RE.match(norm(b_road))
    if la and lb:
        return la.group(1)[-1] == lb.group(1)[-1]
    wa = {x for x in re.findall(r"[a-z]{3,}", norm(a_road)) if x not in SUFFIX}
    wb = {x for x in re.findall(r"[a-z]{3,}", norm(b_road)) if x not in SUFFIX}
    return bool(wa & wb) or norm(a_road) == norm(b_road)


def in_workbook(wbk, num, road):
    return any(x["kind"] == "fire" and same_place(x["number"], x["road"], num, road) for x in wbk.signs)


# ── Reference numbers and the Hub-only details ───────────────────────
def new_ref(kind, day, used):
    stem = f"{PREFIX[kind]}-{(as_date(day) or today()).strftime('%Y%m%d')}-"
    free = [n for n in range(1, 100) if f"{stem}{n:02d}" not in used]
    n = random.choice(free) if free else 100 + len(used)
    return f"{stem}{n:02d}"


def seed_info(x):
    """What a sign already in the workbook on the first run gets: no fee to collect (it was handled before the
       Hub), and the county counted as told when it was installed by the Dec 22, 2026 list."""
    info = {"first_seen": iso(today()), "before_hub": True}
    if x["installed"] and x["kind"] != "other" and (not x["installed_on"] or x["installed_on"] <= SEEDED_COUNTY):
        info["county_on"] = SEEDED_COUNTY
        info["county_note"] = "Sent with the Dec 22, 2026 workbook"
    return info


def sync_data(data, wbk):
    """Every workbook sign gets a data entry (and a reference number); entries whose row is gone are kept for a
       while so a reference number isn't lost when a row is edited, then dropped."""
    signs = data.setdefault("signs", {})
    first = not data.get("seeded")
    used = {v.get("ref") for v in signs.values() if v.get("ref")}
    for x in wbk.signs:
        k = key_of(x)
        v = signs.get(k)
        if v is None:
            v = seed_info(x) if first else {"first_seen": iso(today())}
            v["kind"] = x["kind"]
            v["ref"] = new_ref(x["kind"], x["county_date"] or today(), used)
            used.add(v["ref"])
            signs[k] = v
        v["last_seen"] = iso(today())
        v.pop("gone_since", None)
    for o in wbk.order_list:
        k = "order|" + norm(o["text"])
        v = signs.get(k)
        if v is None:
            v = {"first_seen": iso(today()), "kind": "street", "before_hub": first,
                 "ref": new_ref("street", today(), used)}
            used.add(v["ref"])
            signs[k] = v
        v["last_seen"] = iso(today())
        v.pop("gone_since", None)
    live = {key_of(x) for x in wbk.signs} | {"order|" + norm(o["text"]) for o in wbk.order_list}
    for k in list(signs):
        if k in live:
            continue
        v = signs[k]
        v.setdefault("gone_since", iso(today()))
        if as_date(v["gone_since"]) and (today() - as_date(v["gone_since"])).days > 60:
            del signs[k]
    data["seeded"] = data.get("seeded") or iso(today())


# ── Where each sign stands ────────────────────────────────────────────
def build_signs(wbk, data):
    out = []
    signs = data.get("signs", {})
    for x in wbk.signs:
        v = signs.get(key_of(x), {})
        out.append(stand(x, v, key_of(x)))
    for o in wbk.order_list:
        k = "order|" + norm(o["text"])
        v = signs.get(k, {})
        if v.get("moved_to"):
            continue
        x = {"sheet": o["sheet"], "row": None, "cell": o["cell"], "kind": "street", "number": "", "road": o["text"],
             "ordered": False, "installed": False, "installed_on": "", "c_text": "", "old_number": "",
             "old_road": "", "county_date": "", "map": "", "notes": "On the workbook's Need to order list"}
        out.append(stand(x, v, k))
    return out


def stand(x, v, key):
    kind = x["kind"]
    fee = v.get("fee") or ("No fee, road sign" if kind != "fire" else ("No charge, readdress" if x["old_number"] else ""))
    fee_needed = kind == "fire" and fee in ("$50 new address", "$50 replacement")
    hold = v.get("hold") or ("Not built yet" if norm(x["c_text"]) == "not built" else "")
    name = (f"{x['number']} {x['road']}" if kind == "fire" else x["road"]).strip()
    steps = {
        "requested": v.get("requested") or x["county_date"] or v.get("first_seen", ""),
        "paid": v.get("paid_on") or ("not needed" if not fee_needed else ("before the Hub" if v.get("before_hub") else "")),
        "ordered": (v.get("ordered_on") or "yes") if x["ordered"] else "",
        "installed": (x["installed_on"] or "yes") if x["installed"] else "",
        "county": "not needed" if kind == "other" else v.get("county_on", ""),
    }
    if x["ordered"] and v.get("before_hub") and not v.get("paid_on") and fee_needed:
        steps["paid"] = "before the Hub"
    level, tag = "", ""
    if hold and not x["installed"]:
        tag = "On hold: " + hold
    elif x["installed"] and not steps["county"]:
        level, tag = "amber", "Tell the county"
    elif not x["ordered"] and fee_needed and not steps["paid"]:
        level, tag = "amber", "Fee not paid"
    elif not x["ordered"]:
        level, tag = "amber", "To order"
    elif not x["installed"]:
        tag = "Ordered, waiting on the crew"
    nxt = next((st for st in ("paid", "ordered", "installed", "county") if not steps[st]), "")
    return {"key": key, "ref": v.get("ref", ""), "kind": kind, "kind_label": KINDS[kind], "name": name,
            "number": x["number"], "road": x["road"], "old_number": x["old_number"], "old_road": x["old_road"],
            "map": x["map"], "county_date": x["county_date"], "notes": x["notes"], "sheet": x["sheet"],
            "row": x["row"], "fee": fee, "hold": hold if not x["installed"] else "", "steps": steps, "next": nxt,
            "level": level, "tag": tag, "requester": v.get("requester", ""), "contact": v.get("contact", ""),
            "shared": bool(v.get("shared")), "source": v.get("source", "Workbook"),
            "county_note": v.get("county_note", ""), "before_hub": bool(v.get("before_hub")),
            "done": bool(x["installed"] and steps["county"])}


# ── Hub notes ─────────────────────────────────────────────────────────
class Writer:
    """Writes to the workbook and keeps the in-memory copy in step, so later notes in the same run see the change."""

    def __init__(self, g, item, wbk):
        self.g, self.item, self.wbk, self.taken = g, item, wbk, set()

    def find(self, key):
        return next((x for x in self.wbk.signs if key_of(x) == key), None)

    def cells(self, x, col_from, values):
        cols = "ABCDEFGHIJ"
        a = cols.index(col_from)
        addr = f"{col_from}{x['row']}:{cols[a + len(values) - 1]}{x['row']}"
        return self.g.write_cells(self.item, x["sheet"], addr, [values])

    def add_row(self, kind, number, road, old_number="", old_road="", county_date="", map_no="", notes="",
                ordered=False):
        r = self.wbk.next_row(self.taken)
        d_val = int(number) if kind == "fire" and number.isdigit() else (
            number if kind == "fire" else ("ROAD NAME SIGN" if kind == "street" else "NEW SIGN"))
        vals = [bool(ordered), False, "", d_val, road, int(old_number) if old_number.isdigit() else old_number,
                old_road, us_date(county_date), map_no, notes]
        ok = self.g.write_cells(self.item, self.wbk.current, f"A{r}:J{r}", [vals])
        if ok is not True:
            return ok
        self.taken.add(r)
        self.wbk.signs.append({"sheet": self.wbk.current, "row": r, "kind": kind,
                               "number": s(number) if kind == "fire" else "", "road": road, "ordered": bool(ordered),
                               "installed": False, "installed_on": "", "c_text": "", "old_number": old_number,
                               "old_road": old_road, "county_date": iso(county_date), "map": map_no, "notes": notes})
        return True


def valid_add(n):
    """An "add" note from the Hub: {"kind": "add", "sign_kind": "fire" | "street" | "other", ...}."""
    kind = s(n.get("sign_kind"))
    if kind not in KINDS:
        return None, "Unknown kind of sign."
    number = clean(n.get("number"), 12) if kind == "fire" else ""
    road = clean(n.get("road"), LIMITS["road"] if kind != "other" else LIMITS["text"])
    if kind == "fire" and not NUM_RE.match(number.lower()):
        return None, "The address number should be 3 to 6 digits."
    if not road or (kind != "other" and not ROAD_RE.match(road)):
        return None, "The road (or what the sign says) is missing or has unusual characters."
    old_number = clean(n.get("old_number"), 12)
    if old_number and not re.fullmatch(r"\d{1,6}", old_number):
        return None, "The old address number should be digits only."
    fee = s(n.get("fee"))
    if fee and fee not in FEES:
        return None, "Unknown fee."
    return {"kind": kind, "number": number, "road": road, "old_number": old_number,
            "old_road": clean(n.get("old_road"), LIMITS["road"]),
            "county_date": iso(n.get("county_date")), "map": clean(n.get("map"), LIMITS["map"]),
            "notes": clean(n.get("notes"), LIMITS["notes"]), "requester": clean(n.get("requester"), LIMITS["requester"]),
            "contact": clean(n.get("contact"), LIMITS["contact"]), "fee": fee, "shared": bool(n.get("shared")),
            "hold": clean(n.get("hold"), LIMITS["hold"])}, ""


def add_sign(w, data, a, source, used):
    k = sign_key(a["number"], a["road"]) if a["kind"] == "fire" else sign_key(a["kind"], a["road"])
    if w.find(k) or (a["kind"] == "fire" and in_workbook(w.wbk, a["number"], a["road"])):
        hit = w.find(k) or next(x for x in w.wbk.signs if x["kind"] == "fire" and same_place(x["number"], x["road"], a["number"], a["road"]))
        k = key_of(hit)
        return None, "Already in the workbook (" + s(data["signs"].get(k, {}).get("ref")) + ")."
    road = a["road"] + (" (2 signs, shared driveway)" if a["shared"] and a["kind"] == "fire" else "")
    ok = w.add_row(a["kind"], a["number"], road if a["kind"] == "fire" else a["road"], a["old_number"],
                   a["old_road"], a["county_date"], a["map"], a["notes"])
    if ok is not True:
        return "retry", "The workbook is busy (open somewhere?); GitHub tries again next run."
    k = key_of(w.wbk.signs[-1])
    ref = new_ref(a["kind"], a["county_date"] or today(), used)
    used.add(ref)
    data["signs"][k] = {"ref": ref, "kind": a["kind"], "first_seen": iso(today()), "last_seen": iso(today()),
                        "added_on": iso(today()), "requested": a["county_date"] or iso(today()),
                        "fee": a["fee"] or ("$50 new address" if a["kind"] == "fire" and not a["old_number"] else ""),
                        "requester": a["requester"], "contact": a["contact"], "shared": a["shared"],
                        "hold": a["hold"], "source": source}
    return ref, f"Added {ref} to the {w.wbk.current} sheet (row {w.wbk.signs[-1]['row']})."


def apply_step(w, data, key, step, when, undo=False):
    v = data["signs"].get(key)
    if v is None:
        return "No such sign."
    x = w.find(key)
    d = iso(when) or iso(today())
    if step == "paid":
        if undo:
            v.pop("paid_on", None)
            return "Paid mark taken off."
        v["paid_on"] = d
        return "Marked paid " + us_date(d) + "."
    if step == "county":
        if undo:
            v.pop("county_on", None); v.pop("county_note", None)
            return "County mark taken off."
        v["county_on"] = d
        v.pop("county_note", None)
        return "Marked county notified " + us_date(d) + "."
    if step == "ordered":
        if x is None and key.startswith("order|"):
            if undo:
                return "Not ordered yet."
            text = next((o["text"] for o in w.wbk.order_list if "order|" + norm(o["text"]) == key), "")
            ok = w.add_row("street", "", text, ordered=True, notes="From the Need to order list")
            if ok is not True:
                return "retry"
            nk = key_of(w.wbk.signs[-1])
            data["signs"][nk] = dict(v, ordered_on=d, last_seen=iso(today()), source="Need to order list")
            v["moved_to"] = nk
            return "Marked ordered " + us_date(d) + " (now a row on the " + w.wbk.current + " sheet)."
        if x is None:
            return "That sign's row isn't in the workbook any more."
        ok = w.cells(x, "A", [not undo])
        if ok is not True:
            return "retry"
        x["ordered"] = not undo
        if undo:
            v.pop("ordered_on", None)
            return "Ordered mark taken off."
        v["ordered_on"] = d
        return "Marked ordered " + us_date(d) + "."
    if step == "installed":
        if x is None:
            return "That sign's row isn't in the workbook yet (order it first)."
        ok = w.cells(x, "B", [not undo, "" if undo else us_date(d)])
        if ok is not True:
            return "retry"
        x["installed"], x["installed_on"], x["c_text"] = (not undo), ("" if undo else d), ""
        if not undo:
            v.pop("hold", None)
        return ("Installed mark taken off." if undo else "Marked installed " + us_date(d) + ".")
    return "Unknown step."


def apply_note(w, data, note, used):
    kind = s(note.get("kind"))
    if kind == "add":
        a, why = valid_add(note)
        if not a:
            return why
        ref, msg = add_sign(w, data, a, "Clerk Hub", used)
        if ref == "retry":
            return "retry"
        mh = s(note.get("from_mail"))
        if ref and re.fullmatch(r"[0-9a-f]{24}", mh):
            it = data.setdefault("kyle", {}).setdefault("items", {}).get(mh)
            if it:
                it.setdefault("added", []).append(ref)
                data["signs"][key_of(w.wbk.signs[-1])]["source"] = "Kyle's email of " + us_date(it.get("received"))
        return msg
    keys = note.get("keys") if isinstance(note.get("keys"), list) else [note.get("key")]
    keys = [s(k) for k in keys if KEY_RE.match(s(k))][:60]
    if kind in ("step", "undo"):
        step = s(note.get("step"))
        if step not in STEPS:
            return "Unknown step."
        if not keys:
            return "No such sign."
        res = [apply_step(w, data, k, step, note.get("date"), undo=kind == "undo") for k in keys]
        if any(r == "retry" for r in res):
            return "retry"
        return res[0] if len(res) == 1 else f"{len(res)} signs: " + res[0].split(" (")[0]
    if kind in ("hold", "unhold", "edit"):
        if not keys or keys[0] not in data["signs"]:
            return "No such sign."
        v, x = data["signs"][keys[0]], w.find(keys[0])
        if kind == "hold":
            v["hold"] = clean(note.get("reason"), LIMITS["hold"]) or "On hold"
            return "Put on hold."
        if kind == "unhold":
            v.pop("hold", None)
            v["hold_cleared"] = True
            return "Taken off hold."
        for f in ("requester", "contact"):
            if f in note:
                v[f] = clean(note.get(f), LIMITS[f])
        if s(note.get("fee")) in FEES:
            v["fee"] = s(note.get("fee"))
        if x is not None and ("map" in note or "notes" in note):
            m = clean(note.get("map", x["map"]), LIMITS["map"])
            t = clean(note.get("notes", x["notes"]), LIMITS["notes"])
            ok = w.cells(x, "I", [m, t])
            if ok is not True:
                return "retry"
            x["map"], x["notes"] = m, t
        return "Saved."
    if kind == "kyle_done":
        mh = s(note.get("mail"))
        it = data.get("kyle", {}).get("items", {}).get(mh)
        if not it:
            return "No such email."
        it["state"] = "done"
        return "Email set aside."
    return "Unknown note."


def process_notes(g, w, data, results, used):
    for it in sorted(g.children(NOTES), key=lambda x: x.get("name", "")):
        name = it.get("name", "")
        if "file" not in it:
            continue
        m = NOTE_RE.match(name)
        if not m:
            g.move(it["id"], NOTES, NOTES_DONE)
            continue
        try:
            note = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except Exception:
            note = {}
        result = apply_note(w, data, note if isinstance(note, dict) else {}, used) if w else "retry"
        if result == "retry":
            tries = data.setdefault("note_tries", {})
            tries[name] = int(tries.get(name) or 0) + 1
            if tries[name] < NOTE_TRIES:
                print(f" Hub note {m.group(1)}: workbook busy, trying again next run")
                continue
            result = "The workbook kept refusing the change; nothing was saved. Try again."
        data.get("note_tries", {}).pop(name, None)
        print(f" Hub note {m.group(1)}: {result.split('.')[0]}")
        results.insert(0, {"id": m.group(1), "at": now_stamp(), "result": result, "note": name})
        g.move(it["id"], NOTES, NOTES_DONE)


# ── Kyle's emails ─────────────────────────────────────────────────────
ASSIGN_RE = re.compile(r"new address (?:re)?assignments? for\s+((?:\d{3,6}\s*(?:,|&|and)?\s*)+)([^\n]{2,90})", re.I)
SUFFIX = {"rd", "road", "ln", "lane", "dr", "drive", "trl", "trail", "loop", "st", "street", "ave", "avenue", "ct",
          "court", "cir", "circle", "way", "view", "pass", "path", "point", "pt", "blvd", "rdg", "ridge", "run", "pl",
          "place", "bay", "trce", "xing", "hl", "hill"}
LETTER_ROAD_RE = re.compile(r"^((?:old\s+)?(?:cth|cty\s+rd|county\s+(?:rd|road|hwy|highway)?|hwy|highway|sth|ush)\s*-?\s*[a-z]{1,2})\b", re.I)


def road_from(text):
    """The road name at the start of text ("Harris Creek Ln, Winchester, WI." -> "Harris Creek Ln"), or ""."""
    t = re.split(r",|;|\(|\s-\s|\s+winchester\b", text.strip(), maxsplit=1, flags=re.I)[0].strip(" .")
    m = LETTER_ROAD_RE.match(t)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    words = t.split()
    for i, wd in enumerate(words[:8]):
        if wd.lower().strip(".") in SUFFIX and i > 0:
            return " ".join(words[:i + 1]).strip(" .")
    return ""


SKIP_SUBJECT_RE = re.compile(r"monthly memo of address changes", re.I)


def mail_text(msg):
    t = s((msg.get("body") or {}).get("content"))
    t = t.replace("\r\n", "\n").replace("\u00a0", " ")
    cut = re.search(r"\n\s*(From:|-----Original|On .{5,80} wrote:)", t)
    return t[:cut.start()] if cut else t


def parse_assignments(text):
    out = []
    for m in ASSIGN_RE.finditer(text):
        road = road_from(m.group(2))
        if not road or not ROAD_RE.match(road):
            continue
        for n in re.findall(r"\d{3,6}", m.group(1)):
            out.append((n, road))
    return out


def parse_pending_xlsx(content):
    """Rows of Kyle's pending sign list: (number, street, old number, old street, notification date, map)."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception:
        return None
    rows = []
    found = False
    for ws in wb.worksheets:
        head = None
        for r in ws.iter_rows(values_only=True):
            vals = [norm(v) for v in r]
            if head is None:
                if any("address number" in v for v in vals) and any("street" in v for v in vals):
                    head = vals
                    found = True
                continue
            def col(*names):
                for i, h in enumerate(head):
                    if any(nm in h for nm in names):
                        return r[i] if i < len(r) else None
                return None
            num = s(col("new address number", "address number"))
            street = s(col("pending_street", "pending street", "street"))
            if not re.fullmatch(r"\d{3,6}", num) or not ROAD_RE.match(street):
                continue
            rows.append({"number": num, "road": street, "old_number": s(col("old_add", "old add", "old address")),
                         "old_road": s(col("old_street", "old street")), "county_date": iso(col("notification")),
                         "map": s(col("map"))[:LIMITS["map"]]})
    return rows if found else None


def read_kyle(g, w, data, used, alerts):
    k = data.setdefault("kyle", {})
    items = k.setdefault("items", {})
    since = k.get("last_check") or KYLE_START
    try:
        msgs = g.kyle_mail_since(since)
    except PermissionError:
        k["error"] = "The Town's Microsoft app can't read the Clerk's mailbox right now."
        print(" ! Kyle's mail: reading the mailbox isn't allowed")
        return
    k.pop("error", None)
    pending_live = k.setdefault("pending_at_county", {})
    added = skipped = look = 0
    fresh = sum(1 for m in msgs if R.mail_hash(m.get("internetMessageId") or m.get("id")) not in items)
    for msg in msgs:
        mh = R.mail_hash(msg.get("internetMessageId") or msg.get("id"))
        if mh in items or msg.get("isDraft"):
            continue
        subject = clean(msg.get("subject"), 160)
        entry = {"subject": subject, "received": s(msg.get("receivedDateTime"))[:19], "mail_id": s(msg.get("id")),
                 "web_link": s(msg.get("webLink")) if s(msg.get("webLink")).startswith("https://") else "",
                 "state": "look", "added": []}
        text = mail_text(msg)
        rec = as_date(entry["received"][:10])
        if SKIP_SUBJECT_RE.search(subject) or (re.match(r"^(re|fw|fwd):", subject, re.I) and not msg.get("hasAttachments")
                                               and not parse_assignments(text)):
            entry["state"] = "skipped"
            skipped += 1
            items[mh] = entry
            continue
        handled = False
        found = parse_assignments(text)
        for num, road in found:
            handled = True
            if not w or in_workbook(w.wbk, num, road):
                continue
            a = {"kind": "fire", "number": num, "road": road, "old_number": "", "old_road": "",
                 "county_date": iso(rec), "map": "", "notes": f"From Kyle Larson's email of {us_date(rec)}",
                 "requester": "", "contact": "", "fee": "$50 new address", "shared": False, "hold": ""}
            ref, _ = add_sign(w, data, a, f"Kyle's email of {us_date(rec)}", used)
            if ref == "retry":
                return
            if ref:
                entry["added"].append(ref)
                added += 1
        if msg.get("hasAttachments"):
            for name, content in g.attachments(msg["id"]):
                rows = parse_pending_xlsx(content)
                if rows is None:
                    continue
                handled = True
                pending_live.clear()
                for p in rows:
                    key = sign_key(p["number"], p["road"])
                    pending_live[key] = {"number": p["number"], "road": p["road"], "since": iso(rec)}
                    if not w or in_workbook(w.wbk, p["number"], p["road"]):
                        continue
                    a = {"kind": "fire", "number": p["number"], "road": p["road"], "old_number": p["old_number"],
                         "old_road": p["old_road"], "county_date": p["county_date"] or iso(rec), "map": p["map"],
                         "notes": f"From Kyle Larson's pending list of {us_date(rec)}", "requester": "",
                         "contact": "", "fee": "" if p["old_number"] else "$50 new address", "shared": False,
                         "hold": ""}
                    ref, _ = add_sign(w, data, a, f"Kyle's list of {us_date(rec)}", used)
                    if ref == "retry":
                        return
                    if ref:
                        entry["added"].append(ref)
                        added += 1
                k["pending_list_date"] = iso(rec)
        if handled:
            entry["state"] = "read"
        else:
            look += 1
        items[mh] = entry
    k["last_check"] = (datetime.utcnow() - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # keep a year of emails
    for mh in list(items):
        d = as_date(items[mh].get("received", "")[:10])
        if d and (today() - d).days > 366:
            del items[mh]
    print(f" Kyle's mail: {fresh} new, {added} sign(s) added, {look} to look at, {skipped} skipped")


# ── The crew's list (PDF) ─────────────────────────────────────────────
def crew_pdf(rows):
    from reportlab.lib.pagesizes import letter, landscape
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36,
                            title="Crew install list")
    st = getSampleStyleSheet()
    body = [Paragraph("Town of Winchester: signs to install", st["Title"]),
            Paragraph(f"Made {us_date(today())}. Write the date each sign goes in and give this back to the Clerk.",
                      st["Normal"]), Spacer(1, 12)]
    data = [["Sign", "Kind", "Parcel", "Notes", "Installed on"]]
    for r in rows:
        data.append([Paragraph(r["name"] + (" (2 signs)" if r["shared"] else ""), st["Normal"]), r["kind_label"],
                     r["map"], Paragraph(r["notes"], st["Normal"]), ""])
    if len(data) == 1:
        data.append(["Nothing to install right now.", "", "", "", ""])
    t = Table(data, colWidths=[200, 110, 80, 250, 80], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#5C6B6A")),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6F0F1")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 1), (-1, -1), 12)]))
    body.append(t)
    doc.build(body)
    return buf.getvalue()


# ── What the Hub shows ────────────────────────────────────────────────
def write_view(g, signs, data, results, wb_item, wb_error):
    old = g.read_json(VIEW_FILE, {})
    k = data.get("kyle", {})
    crew = [x for x in signs if x["steps"]["ordered"] and not x["steps"]["installed"] and not x["hold"]]
    lists = {"lange": [x["key"] for x in signs if not x["steps"]["ordered"] and not x["hold"]
                       and (x["steps"]["paid"] or x["kind"] != "fire")],
             "crew": [x["key"] for x in crew],
             "county": [x["key"] for x in signs if x["steps"]["installed"] and not x["steps"]["county"]]}
    crew_link = ""
    if crew or not g.item(CREW_PDF):
        try:
            it = g.upload([CREW_PDF], crew_pdf(crew), "application/pdf")
            crew_link = s((it or {}).get("webUrl"))
        except Exception as e:
            print(f" ! crew list PDF failed: {type(e).__name__}")
    if not crew_link:
        crew_link = s((g.item(CREW_PDF) or {}).get("webUrl"))
    pend = k.get("pending_at_county", {})
    still = [x["key"] for x in signs if x["kind"] == "fire" and x["steps"]["installed"]
             and any(same_place(p.get("number"), p.get("road"), x["number"], x["road"]) for p in pend.values())]
    kyle_items = sorted(({"mail": mh, **{f: v.get(f) for f in ("subject", "received", "web_link", "mail_id", "state", "added")}}
                         for mh, v in (k.get("items") or {}).items() if v.get("state") in ("look", "read")),
                        key=lambda x: s(x.get("received")), reverse=True)[:40]
    view = {"generated": now_stamp(), "current_sheet": data.get("current_sheet", ""),
            "workbook_link": s((wb_item or {}).get("webUrl")), "workbook_error": wb_error,
            "signs": signs, "lists": lists, "crew_pdf": crew_link,
            "kyle": {"items": kyle_items, "error": k.get("error", ""), "last_check": k.get("last_check", ""),
                     "pending_list_date": k.get("pending_list_date", ""),
                     "still_pending_but_installed": still},
            "fees": list(FEES), "results": (results + [x for x in (old.get("results") or []) if isinstance(x, dict)])[:60]}
    g.save_json(VIEW_FILE, view)


def main():
    print("Fire and street signs run" + (" (dry run)" if DRY_RUN else ""))
    g = Graph()
    g.ensure_base()
    for parts in ([NOTES], [NOTES, NOTES_DONE]):
        g.ensure_folder(*parts)
    settings = g.read_json(SETTINGS, None)
    if settings is None:
        settings = {"workbook_path": WORKBOOK_PATH, "kyle_mail": True,
                    "_help": "workbook_path: where Fire Numbers.xlsx is in the Clerk's OneDrive. kyle_mail: read Kyle "
                             "Larson's emails (true or false)."}
        if not DRY_RUN:
            g.save_json(SETTINGS, settings)
    data = g.read_json(DATA_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("signs", {})
    results, alerts, failed = [], [], False
    wb_item, wbk, w, wb_error = None, None, None, ""
    try:
        wb_item = g.workbook_item(s(settings.get("workbook_path")) or WORKBOOK_PATH)
        if not wb_item:
            wb_error = "Fire Numbers.xlsx wasn't found at " + (s(settings.get("workbook_path")) or WORKBOOK_PATH) + " in the Clerk's OneDrive."
        else:
            wbk = Workbook(g.workbook_bytes(wb_item))
            data["current_sheet"] = wbk.current
            sync_data(data, wbk)
            w = Writer(g, wb_item, wbk)
            print(f" Workbook: {len(wbk.signs)} signs, {len(wbk.order_list)} on the Need to order list")
    except Exception as e:
        failed, wb_error = True, "The workbook couldn't be read (" + type(e).__name__ + ")."
        print(f" ! workbook failed: {type(e).__name__}")
    used = {v.get("ref") for v in data["signs"].values() if v.get("ref")}
    for name, fn in (("hub notes", lambda: process_notes(g, w, data, results, used)),
                     ("kyle", lambda: read_kyle(g, w, data, used, alerts) if settings.get("kyle_mail", True) else None)):
        try:
            fn()
        except Exception as e:
            failed = True
            print(f" ! {name} failed: {type(e).__name__}")
    signs = build_signs(wbk, data) if wbk else []
    if not DRY_RUN:
        g.save_json(DATA_FILE, data)
    try:
        write_view(g, signs, data, results, wb_item, wb_error)
    except Exception as e:
        failed = True
        print(f" ! hub view failed: {type(e).__name__}")
    print("Done")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
