"""
permit_scans.py: files the scans of paper permit applications that the Clerk Hub uploads.

Luke, Jan 2, 2027: "for every license or permit that has a paper copy available, the hub has a spot to upload
the scanned version of the paper application". Dog, operator's and Short Term Rental licenses keep theirs with
the license (dog_licenses.py and licenses.py). Permits have no license run, so this small run does it for them.
Today that's the driveway permit: it's the only permit with a paper form (Town Forms > Form_Driveway-Permit-
Application). Right-of-way and road construction permits are applied for online only. To add one later, give it
a block in PERMIT_TYPES.

Where things are (Records Archive > Permits > 2026 and Newer > Permit Applications, made on the first run):
  Requests/       the Clerk Hub uploads paper-<permit number>-<time>.pdf/.jpg/.png here (in pieces if over 1 MB;
                  hub_pieces.py joins them). A file whose permit number isn't in the tracker, or that isn't a
                  real PDF or picture, is moved to Requests/Not filed and its reason is listed in the view.
  Driveway/       the filed scans: "<permit number> - Paper application.pdf". A second scan for the same permit is
                  kept beside the first ("... 1.pdf"), never written over.
  scans-view.json what the Hub shows: every permit in the tracker (number, applicant, road, dates, status) with
                  its filed scans, and the results of the latest uploads.

The permit trackers (Driveway.xlsx and the others) are only read, never changed. No Claude, no credits.

Runs from .github/workflows/permit_scans.yml: whenever the portal sync starts (the Hub's upload asks Make to start
it), and every hour on weekdays.
"""
import io
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timezone

import requests
from openpyxl import load_workbook

import hub_pieces

GRAPH = "https://graph.microsoft.com/v1.0"
DRIVE_ID = "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67"   # Records Archive > Permits
BASE = "2026 and Newer"
APPS = "Permit Applications"            # in BASE
REQUESTS = "Requests"                   # in APPS: where the Hub uploads
NOT_FILED = "Not filed"                 # in REQUESTS
VIEW = "scans-view.json"                # in APPS
MAX_BYTES = 3 * 1024 * 1024             # the largest file the Hub sends (3 MB)
KEEP_RESULTS = 60                       # upload results kept in the view

# Permits with a paper form. code = the letters in the permit number (2026-DW-03).
PERMIT_TYPES = {
    "DW": {"label": "Driveway", "folder": "Driveway", "tracker": "01UVO6XCXZ4OT5KA376BBJUTCPENRSMERP", "sheet": "DW"},
}
SCAN_RE = re.compile(r"^paper-(\d{4}-(" + "|".join(PERMIT_TYPES) + r")-\d{1,3})-(\d{1,15})\.(pdf|jpg|png)$")
MAGIC = {"pdf": (b"%PDF",), "jpg": (b"\xff\xd8\xff",), "png": (b"\x89PNG",)}
CTYPE = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}
FILED_RE = re.compile(r"^(\d{4}-[A-Z]{2,3}-\d{1,3}) - Paper application( \d+)?\.(pdf|jpg|png)$")
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"


def s(v):
    return "" if v is None else str(v).strip()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Graph ─────────────────────────────────────────────────────────────
def get_token():
    r = requests.post(
        f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
        data={"client_id": os.environ["AZURE_CLIENT_ID"], "client_secret": os.environ["AZURE_CLIENT_SECRET"],
              "grant_type": "client_credentials", "scope": "https://graph.microsoft.com/.default"},
        timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]


class Graph:
    def __init__(self, token):
        self.h = {"Authorization": f"Bearer {token}"}

    def path(self, *parts):
        return f"{GRAPH}/drives/{DRIVE_ID}/root:/" + "/".join(urllib.parse.quote(p, safe="") for p in parts) + ":"

    def get(self, *parts):
        r = requests.get(self.path(*parts), headers=self.h, timeout=60)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def folder(self, *parts):
        """The folder at parts, made (with its parents) if it isn't there."""
        it = self.get(*parts)
        if it:
            return it
        parent = self.folder(*parts[:-1]) if len(parts) > 1 else None
        if DRY_RUN:
            print(f"   [dry run] would make folder {'/'.join(parts)}")
            return {"id": "", "webUrl": ""}
        r = requests.post(f"{GRAPH}/drives/{DRIVE_ID}/items/{parent['id']}/children",
                          headers={**self.h, "Content-Type": "application/json"},
                          json={"name": parts[-1], "folder": {}, "@microsoft.graph.conflictBehavior": "fail"}, timeout=60)
        if r.status_code == 409:          # made by another run a moment ago
            return self.get(*parts)
        r.raise_for_status()
        print(f"Made folder {'/'.join(parts)}")
        return r.json()

    def children(self, item_id):
        out, url = [], f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}/children?$select=id,name,file,size,webUrl,createdDateTime&$top=200"
        while url:
            r = requests.get(url, headers=self.h, timeout=60)
            r.raise_for_status()
            j = r.json()
            out += j.get("value", [])
            url = j.get("@odata.nextLink")
        return out

    def download(self, item_id):
        r = requests.get(f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}/content", headers=self.h, timeout=120)
        r.raise_for_status()
        return r.content

    def upload(self, folder_id, name, data, ctype, how="rename"):
        r = requests.put(f"{GRAPH}/drives/{DRIVE_ID}/items/{folder_id}:/{urllib.parse.quote(name, safe='')}:/content"
                         f"?@microsoft.graph.conflictBehavior={how}",
                         headers={**self.h, "Content-Type": ctype}, data=data, timeout=180)
        r.raise_for_status()
        return r.json()

    def move(self, item_id, folder_id):
        r = requests.patch(f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}?@microsoft.graph.conflictBehavior=rename",
                           headers={**self.h, "Content-Type": "application/json"},
                           json={"parentReference": {"id": folder_id}}, timeout=60)
        r.raise_for_status()

    def delete(self, item_id):
        requests.delete(f"{GRAPH}/drives/{DRIVE_ID}/items/{item_id}", headers=self.h, timeout=60)


# ── the permit trackers (read only) ─────────────────────────────────────
def cell_text(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return s(v)


def tracker_rows(data, sheet_hint):
    """The tracker's rows as dicts (header row = column names). Blank rows are skipped."""
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    ws = wb[sheet_hint] if sheet_hint in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    head = [s(h) for h in rows[0]]
    out = []
    for r in rows[1:]:
        d = {h: cell_text(v) for h, v in zip(head, r) if h}
        if any(d.values()):
            out.append(d)
    return out


def permit_summary(code, r):
    """What the Hub shows for one permit (the tracker is internal, so the applicant's name is fine here)."""
    where = s(r.get("parcel")) or s(r.get("mailing_address"))
    return {
        "type": code, "label": PERMIT_TYPES[code]["label"],
        "permit_number": s(r.get("permit_number")), "applicant": s(r.get("applicant")),
        "road": s(r.get("road")), "where": where[:120], "submitted": s(r.get("submitted"))[:10],
        "board_date": s(r.get("board_date")), "status": s(r.get("map_status")),
    }


# ── filing ───────────────────────────────────────────────────────────
def check_upload(name, data, known):
    """(permit number, ext, None) or (None, None, reason). known: permit numbers in the trackers."""
    m = SCAN_RE.match(name)
    if not m:
        return None, None, "the file name isn't one the Hub makes"
    number, ext = m.group(1), m.group(4)
    if number not in known:
        return None, None, f"{number} isn't in the {PERMIT_TYPES[m.group(2)]['label']} tracker"
    if not data:
        return None, None, "the file is empty"
    if len(data) > MAX_BYTES:
        return None, None, "the file is over 3 MB"
    if not any(data.startswith(mg) for mg in MAGIC[ext]):
        return None, None, f"the file isn't a real {ext.upper()}"
    return number, ext, None


def filed_scans(items):
    """{permit number: [{name, url, filed}]} from the files in the type folders."""
    out = {}
    for it in items:
        m = FILED_RE.match(it.get("name", ""))
        if m and "file" in it:
            out.setdefault(m.group(1), []).append({"name": it["name"], "url": it.get("webUrl", ""),
                                                  "filed": s(it.get("createdDateTime"))[:10]})
    for v in out.values():
        v.sort(key=lambda x: (x["filed"], x["name"]))
    return out


def run(g):
    apps = g.folder(BASE, APPS)
    req = g.folder(BASE, APPS, REQUESTS)
    nf = g.folder(BASE, APPS, REQUESTS, NOT_FILED)
    folders = {code: g.folder(BASE, APPS, t["folder"]) for code, t in PERMIT_TYPES.items()}

    old = {}
    it = g.get(BASE, APPS, VIEW)
    if it:
        try:
            old = json.loads(g.download(it["id"]).decode("utf-8-sig"))
        except (ValueError, requests.RequestException):
            old = {}
    results = [r for r in (old.get("results") or []) if isinstance(r, dict)]

    permits, known = [], set()
    for code, t in PERMIT_TYPES.items():
        rows = tracker_rows(g.download(t["tracker"]), t["sheet"])
        for r in rows:
            p = permit_summary(code, r)
            permits.append(p)
            if p["permit_number"]:
                known.add(p["permit_number"])
    print(f"{len(permits)} permits in the trackers")

    if req.get("id") and not DRY_RUN:
        hub_pieces.join_pieces(g.h, DRIVE_ID, req["id"])
    waiting = [i for i in (g.children(req["id"]) if req.get("id") else [])
               if "file" in i and i["name"].startswith("paper-") and not hub_pieces.is_piece(i["name"])]
    for item in sorted(waiting, key=lambda i: i["name"]):
        name = item["name"]
        try:
            data = g.download(item["id"])
        except requests.RequestException as e:
            print(f" - {name}: couldn't read ({type(e).__name__}); trying again next run")
            continue
        number, ext, why = check_upload(name, data, known)
        if DRY_RUN:
            print(f"   [dry run] {name}: {'would file it for ' + number if number else 'would not file: ' + why}")
            continue
        if why:
            g.move(item["id"], nf["id"])
            results.append({"file": name, "ok": False, "result": "Not filed: " + why + ".", "at": now_iso()})
            print(f" - {name}: not filed ({why})")
            continue
        code = number.split("-")[1]
        up = g.upload(folders[code]["id"], f"{number} - Paper application.{ext}", data, CTYPE[ext])
        g.delete(item["id"])
        results.append({"file": name, "ok": True, "permit_number": number, "url": up.get("webUrl", ""),
                        "result": f"Filed as {up.get('name', '')}.", "at": now_iso()})
        print(f" - {number}: paper application scan filed")

    scans = {}
    for code, f in folders.items():
        if f.get("id"):
            scans.update(filed_scans(g.children(f["id"])))
    for p in permits:
        p["scans"] = scans.get(p["permit_number"], [])
    view = {
        "_help": "Made by permit_scans.py (GitHub). The Clerk Hub's Driveway permits part reads it. Don't edit it by hand.",
        "updated": now_iso(), "requests_id": req.get("id", ""),
        "folders": {code: f.get("webUrl", "") for code, f in folders.items()},
        "types": {code: t["label"] for code, t in PERMIT_TYPES.items()},
        "permits": permits, "results": results[-KEEP_RESULTS:],
    }
    body = json.dumps(view, indent=1).encode("utf-8")
    if DRY_RUN:
        print(f"   [dry run] would save {VIEW} ({len(permits)} permits)")
    elif apps.get("id"):
        g.upload(apps["id"], VIEW, body, "application/json", how="replace")
    return view


def main():
    run(Graph(get_token()))


if __name__ == "__main__":
    main()
