"""Fire and street signs (Jan 1 2027): the workbook is read, signs get reference numbers, Hub notes write single
cells, Kyle Larson's emails add signs with plain rules, and the Hub view and crew PDF are made. No network: a fake
Graph keeps files in memory and records every workbook write. Made-up addresses only (public repo).
Run: python tools/test_fire_signs.py"""
import io, json, os, sys
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("RECORDS_NOW", "2027-01-05 10:00")
import fire_signs as F

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


def workbook_bytes():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "2027"
    ws["A1"] = "Sign Install Notification Form"
    ws.append([]); ws.append([])
    ws.append(F.HEAD)                       # row 4
    ws2 = wb.create_sheet("2026")
    ws2["A1"] = "Sign Install Notification Form"
    ws2.append([]); ws2.append([])
    ws2.append(F.HEAD)
    rows = [
        [True, False, "Not built", 1111, "Test Trl", None, None, datetime(2026, 5, 1), "28-1", "cabin 1"],
        [True, True, datetime(2026, 12, 3), 2222, "Sample Ln", None, None, datetime(2026, 8, 3), "28-2", None],
        [True, True, datetime(2026, 11, 19), 3333, "CTH Q", None, None, datetime(2026, 9, 1), "28-3", None],
        [True, True, datetime(2026, 8, 27), 4444, "New View Dr", 1207, "Old Rd", datetime(2025, 10, 24), "28-4", None],
        [None, None, None, None, None, 7155550000, None, None, None, None],
        [True, True, datetime(2026, 11, 9), "NEW SIGN", "STOP AHEAD - Example Rd", None, None, None, None, None],
        [None, None, None, None, "Order through the sign company", None, "Need to order", None, None, None],
        [None, None, None, None, "Town roads - green signs", None, "Maple Rd", None, None, None],
        [None, None, None, None, None, None, "Birch Ln - faded", None, None, None],
    ]
    for r in rows:
        ws2.append(r)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


class FakeGraph:
    def __init__(self, mail=None, attachments=None):
        self.files, self.n, self.writes = {}, 0, []
        self.mail, self.att = mail or [], attachments or {}
        self.wb = {"id": "wb1", "webUrl": "https://example/wb", "parentReference": {"driveId": "od1"}}
    def _id(self):
        self.n += 1
        return f"id{self.n}"
    def put(self, parts, data):
        self.files[tuple(parts)] = {"id": self._id(), "name": parts[-1], "data": data, "file": {}}
    def by_id(self, i):
        return next(k for k, v in self.files.items() if v["id"] == i)
    def children(self, *parts):
        n = len(parts)
        return [dict(v) for k, v in self.files.items() if len(k) == n + 1 and k[:n] == tuple(parts)]
    def item(self, *parts):
        v = self.files.get(tuple(parts))
        return dict(v, webUrl="https://example/" + "/".join(parts)) if v else None
    def download(self, i, drive=None):
        return self.files[self.by_id(i)]["data"]
    def upload(self, parts, data, ctype, rename=False):
        self.put(parts, data)
        return {"id": self.files[tuple(parts)]["id"], "webUrl": "https://example/" + "/".join(parts)}
    def move(self, i, *folder):
        k = self.by_id(i); v = self.files.pop(k); self.files[tuple(folder) + (k[-1],)] = v
        return True
    def read_json(self, name, default):
        return F.Graph.read_json(self, name, default)
    def save_json(self, name, value):
        self.put([name], json.dumps(value, default=str).encode())
    def workbook_item(self, path):
        return self.wb
    def workbook_bytes(self, item):
        if not hasattr(self, "book"):
            self.book = workbook_bytes()
        return self.book
    def write_cells(self, item, sheet, address, values):
        """Records the write and applies it to the in-memory workbook, as Excel would."""
        from openpyxl import load_workbook
        from openpyxl.utils.cell import range_boundaries
        self.writes.append((sheet, address, values))
        wb = load_workbook(io.BytesIO(self.workbook_bytes(item)))
        c1, r1, _, _ = range_boundaries(address)
        for j, v in enumerate(values[0]):
            wb[sheet].cell(row=r1, column=c1 + j, value=(v if v != "" else None))
        b = io.BytesIO(); wb.save(b); self.book = b.getvalue()
        return True
    def kyle_mail_since(self, since):
        return list(self.mail)
    def attachments(self, mid):
        return self.att.get(mid, [])


def run(g, data=None):
    """One run of main()'s steps with the fake Graph."""
    data = data if data is not None else {}
    data.setdefault("signs", {})
    wbk = F.Workbook(g.workbook_bytes(g.wb))
    data["current_sheet"] = wbk.current
    F.sync_data(data, wbk)
    w = F.Writer(g, g.wb, wbk)
    used = {v.get("ref") for v in data["signs"].values() if v.get("ref")}
    results = []
    F.process_notes(g, w, data, results, used)
    F.read_kyle(g, w, data, used, [])
    signs = F.build_signs(wbk, data)
    F.write_view(g, signs, data, results, g.wb, "")
    return data, signs, results, wbk


# 1. First run: reading and seeding
g = FakeGraph()
data, signs, results, wbk = run(g)
by = {x["name"]: x for x in signs}
check("current sheet is 2027", wbk.current == "2027")
check("5 workbook signs + 2 on the Need to order list", len(signs) == 7)
check("phone-number row and notes are not signs", "7155550000" not in json.dumps(signs))
check("reference numbers FS-/OS-/RS- with two digits",
      all(__import__("re").fullmatch(r"(FS|OS|RS)-\d{8}-\d{2}", x["ref"]) for x in signs))
check("'Not built' puts the sign on hold, off Needs attention",
      by["1111 Test Trl"]["hold"] == "Not built yet" and by["1111 Test Trl"]["level"] == "")
check("installed by Dec 22 counts as told to the county", by["2222 Sample Ln"]["steps"]["county"] == F.SEEDED_COUNTY)
check("other road sign needs no county notice", by["STOP AHEAD - Example Rd"]["steps"]["county"] == "not needed")
check("readdress has no charge", by["4444 New View Dr"]["fee"] == "No charge, readdress")
check("Need to order items show as To order", by["Maple Rd"]["tag"] == "To order" and by["Birch Ln - faded"]["kind"] == "street")
check("nothing written to the workbook on a plain run", g.writes == [])
view = json.loads(g.files[(F.VIEW_FILE,)]["data"])
check("view lists Lange (2 road signs) and crew (nothing: the one ordered sign is on hold)",
      len(view["lists"]["lange"]) == 2 and view["lists"]["crew"] == [])
check("crew PDF made", (F.CREW_PDF,) in g.files and g.files[(F.CREW_PDF,)]["data"][:4] == b"%PDF")
refs_before = {x["key"]: x["ref"] for x in signs}

# 2. Hub notes: add, steps, hold, the Need to order list
def note(g, slug, body):
    g.put([F.NOTES, f"note-{slug}-{len(g.files)}.json"], json.dumps(body).encode())

note(g, "add", {"kind": "add", "sign_kind": "fire", "number": "5555", "road": "Example Creek Rd", "county_date": "2027-01-04",
                "requester": "Pat Example", "contact": "715-555-0101", "fee": "$50 new address", "shared": True})
note(g, "add2", {"kind": "add", "sign_kind": "fire", "number": "2222", "road": "Sample Lane"})           # already there
note(g, "paid", {"kind": "step", "key": "5555|example creek rd (2 signs, shared driveway)", "step": "paid", "date": "2027-01-05"})
order_key = "order|maple rd"
note(g, "ord", {"kind": "step", "key": order_key, "step": "ordered", "date": "2027-01-05"})
inst_key = "1111|test trl"
note(g, "inst", {"kind": "step", "key": inst_key, "step": "installed", "date": "2027-01-05"})
note(g, "bad", {"kind": "add", "number": "12", "road": "x"})
data, signs, results, wbk = run(g, data)
by = {x["name"]: x for x in signs}
res = " | ".join(r["result"] for r in results)
check("add writes one full row in the first empty row of 2027",
      any(w[0] == "2027" and w[1] == "A5:J5" and w[2][0][3] == 5555 for w in g.writes))
check("added sign has an FS- number and its requester kept off the workbook",
      "Pat Example" not in json.dumps(g.writes) and by.get("5555 Example Creek Rd (2 signs, shared driveway)", {}).get("ref", "").startswith("FS-20270104-"))
check("duplicate spelled differently is refused", "Already in the workbook" in res)
check("paid step recorded", by["5555 Example Creek Rd (2 signs, shared driveway)"]["steps"]["paid"] == "2027-01-05")
check("Need to order item ordered becomes its own row, marked ordered",
      any(w[0] == "2027" and w[2][0][0] is True and w[2][0][3] == "ROAD NAME SIGN" and w[2][0][4] == "Maple Rd" for w in g.writes)
      and "Maple Rd" in by and by["Maple Rd"]["steps"]["ordered"])
check("installed writes B and C on the sign's own row", ("2026", "B5:C5", [[True, "1/5/2027"]]) in g.writes)
check("bad note is refused with a reason", "Unknown kind of sign." in res)
check("notes are filed in Processed", not [k for k in g.files if k[0] == F.NOTES and len(k) == 2])
check("reference numbers stay the same", all(refs_before[k] == v for k, v in
      {x["key"]: x["ref"] for x in signs}.items() if k in refs_before))

# 3. Kyle's emails
def msg(i, subject, body, att=False, when="2027-01-04T15:00:00Z"):
    return {"id": f"m{i}", "internetMessageId": f"<m{i}@x>", "subject": subject, "receivedDateTime": when,
            "body": {"content": body}, "hasAttachments": att, "webLink": "https://outlook/x" + str(i),
            "from": {"emailAddress": {"address": F.KYLE}}}

def pending_xlsx():
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["Sign Installations"]); ws.append([])
    ws.append(["New address number", "Pending_street", "Old_Add", "Old_Street", "Notification_date", "Map Number"])
    ws.append([2222, "Sample Ln", None, None, datetime(2026, 8, 3), "28-2"])     # installed here already
    ws.append([6666, "Pine Point Rd", None, None, datetime(2026, 12, 29), "28-6"])  # new
    b = io.BytesIO(); wb.save(b); return b.getvalue()

g.mail = [msg(1, "New address assignment for Example Rd.", "Good afternoon everyone, Attached is a new address "
                 "assignment for 7777 Example Rd, Winchester, WI.\nIf there are any questions..."),
          msg(2, "New address assignment for CTH Q", "Attached is a new address assignment for 3333 County Rd Q, Winchester, WI."),
          msg(3, "December 2026 Monthly Memo of Address Changes", "Attached is the memo", att=True),
          msg(4, "RE: Pending address sign installations.", "Thanks, I will get these updated today."),
          msg(5, "New private road name selected.", "I received the private road name selections..."),
          msg(6, "Spring 2027 sign installation list", "Attached is an Excel spreadsheet of all the pending sign installations", att=True)]
g.att = {"m6": [("list.xlsx", pending_xlsx())]}
data, signs, results, wbk = run(g, data)
by = {x["name"]: x for x in signs}
items = data["kyle"]["items"]
states = sorted(v["state"] for v in items.values())
check("assignment email adds the sign", "7777 Example Rd" in by and by["7777 Example Rd"]["source"].startswith("Kyle's email"))
check("same number on a differently written county road isn't added twice", "3333 County Rd Q" not in by)
check("monthly memo and short reply skipped; road name email listed to look at; lists read",
      states == ["look", "read", "read", "read", "skipped", "skipped"])
check("pending list adds the new address with its parcel", by.get("6666 Pine Point Rd", {}).get("map") == "28-6")
view = json.loads(g.files[(F.VIEW_FILE,)]["data"])
check("view shows the email to look at, with its Outlook link",
      any(i["state"] == "look" and i["web_link"].startswith("https://") for i in view["kyle"]["items"]))
check("signs Kyle still lists as pending but installed here are named", "2222|sample ln" in view["kyle"]["still_pending_but_installed"])
n = len(g.writes)
data, signs, results, wbk = run(g, data)
check("emails are read once", len(g.writes) == n)

# 4. Kyle item: Add from the Hub links it; set aside
mh = next(k for k, v in items.items() if v["state"] == "look")
note(g, "kadd", {"kind": "add", "sign_kind": "street", "road": "Hidden Pines Ln", "from_mail": mh})
note(g, "kadd2", {"kind": "add", "sign_kind": "street", "road": "Hidden Pines Ln"})
note(g, "kdone", {"kind": "kyle_done", "mail": mh})
data, signs, results, wbk = run(g, data)
by = {x["name"]: x for x in signs}
res = " | ".join(r["result"] for r in results)
check("road name sign added from Kyle's email, with the email as its source",
      by.get("Hidden Pines Ln", {}).get("ref", "").startswith("RS-") and by["Hidden Pines Ln"]["source"].startswith("Kyle's email"))
check("road name sign written as ROAD NAME SIGN", any(len(w[2][0]) == 10 and w[2][0][3] == "ROAD NAME SIGN" and w[2][0][4] == "Hidden Pines Ln" for w in g.writes))
check("the same road name sign isn't added twice", "Already in the workbook" in res)
check("set-aside email leaves the list", data["kyle"]["items"][mh]["state"] == "done")
check("road name sign: no fee step, county step needed", by["Hidden Pines Ln"]["steps"]["paid"] == "not needed"
      and by["Hidden Pines Ln"]["steps"]["county"] == "")

# 5. Undo, hold, edit, bulk county
k7 = next(x["key"] for x in signs if x["name"] == "7777 Example Rd")
note(g, "hold", {"kind": "hold", "key": k7, "reason": "Waiting on the owner"})
note(g, "edit", {"kind": "edit", "key": k7, "map": "28-77", "notes": "Call first"})
note(g, "bulk", {"kind": "step", "keys": ["1111|test trl"], "step": "county", "date": "2027-01-06"})
note(g, "undo", {"kind": "undo", "key": "1111|test trl", "step": "installed"})
data, signs, results, wbk = run(g, data)
by = {x["name"]: x for x in signs}
check("hold shows on the sign", by["7777 Example Rd"]["tag"] == "On hold: Waiting on the owner")
check("edit writes parcel and notes (I and J)", any(w[1].startswith("I") and w[2] == [["28-77", "Call first"]] for w in g.writes))
check("undo installed clears B and C", any(w[2] == [[False, ""]] for w in g.writes))
check("county mark saved", data["signs"]["1111|test trl"]["county_on"] == "2027-01-06")

# 6. A busy workbook: the note waits and is tried again
class Busy(FakeGraph):
    def write_cells(self, item, sheet, address, values):
        return 423
gb = Busy()
note(gb, "add", {"kind": "add", "sign_kind": "other", "road": "SLOW - CHILDREN"})
d2, s2, r2, _ = run(gb)
check("busy workbook: note stays for the next run", len([k for k in gb.files if k[0] == F.NOTES and len(k) == 2]) == 1)

# 7. Road names in Kyle's wording
check("road names read from his sentences", F.parse_assignments(
    "These are new address assignments for 101, 102 & 103 Camp Loop so I would put these at the bottom") ==
    [("101", "Camp Loop"), ("102", "Camp Loop"), ("103", "Camp Loop")])

print(("All passed" if not fails else f"{fails} failed"))
sys.exit(1 if fails else 0)
