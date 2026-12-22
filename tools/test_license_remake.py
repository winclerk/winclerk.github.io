"""Make a certificate or license again from the Clerk Hub (remake notes), Dec 22, 2026.
Checks that dog_licenses.py and licenses.py rebuild the PDF from the register row, save it over
the old file, email and post nothing, and leave the register alone (no new tag, number, dates or
notes). Uses made-up rows only; nothing touches SharePoint or Outlook.
Run from the repo: python3 tools/test_license_remake.py"""
import io, os, sys, json, contextlib
from datetime import date
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO); os.chdir(REPO)
fails = 0
def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name); fails += (not cond)

# ── dog_licenses.py ─────────────────────────────────────────────────
import dog_licenses as D
class Resp:
    def __init__(s, body): s.content, s.status_code = body, 200
    def raise_for_status(s): pass
def no_net(*a, **k): raise AssertionError("network call in test")
for m in ("get", "post", "patch", "put", "delete"): setattr(D.requests, m, no_net)
SAVED, WRITES, FILED, MAILS = [], [], [], []
D.upload_pdf = lambda token, year, name, data: SAVED.append((year, name, data)) or f"https://example.sharepoint.com/{year}/{name}"
D.write_cells = lambda token, headers, app_id, upd: WRITES.append((app_id, dict(upd))) or True
D.file_request = lambda token, item, note, result: FILED.append((item["name"], result))
D.send_mail = lambda *a, **k: MAILS.append(a) or True
D.SIGNATURE["png"] = b"\x89PNG fake"
D.build_certificate = lambda r: b"%PDF-1.4 " + D.s(r.get("tag_number")).encode()

H = ["application_id", "status", "payment_status", "tag_number", "license_year", "issued_date", "owner_last",
     "pet_name", "license_cert_file", "license_cert_sent", "clerk_notes", "source", "imported_from"]
def dog_row(**k):
    r = dict(application_id="DOG-20261201-AB12", status="Issued", payment_status="Paid", tag_number="2051",
             license_year="2027", issued_date="2026-12-01", owner_last="Test", pet_name="Rex", source="Online",
             license_cert_file="https://example.sharepoint.com/2027/2027 Tag 2051 - Test - Rex.pdf",
             license_cert_sent="2026-12-01 10:00", clerk_notes="Marked paid in Clerk Hub 2026-12-01 (Cash).")
    r.update(k); return r
def dog_run(note, rows, name="request-DOG-20261201-AB12-1000.json"):
    SAVED.clear(); WRITES.clear(); FILED.clear(); MAILS.clear()
    D.list_requests = lambda token: [{"id": "n1", "name": name}]
    D.requests.get = lambda url, **k: Resp(json.dumps(note).encode())
    with contextlib.redirect_stdout(io.StringIO()):
        D.process_requests("tok", H, rows)
    return FILED[0][1] if FILED else ""

r = dog_row(); before = dict(r)
res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [r])
check("dog: remake is done", res.startswith("done: certificate made again"))
check("dog: saved under the same name in the license year's folder",
      SAVED and SAVED[0][0] == "2027" and SAVED[0][1] == "2027 Tag 2051 - Test - Rex.pdf")
check("dog: nothing emailed", not MAILS)
check("dog: register left alone when the link is the same", not WRITES and r == before)

r = dog_row(license_cert_file=""); res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [r])
check("dog: a missing link is filled in, and nothing else", WRITES == [("DOG-20261201-AB12", {"license_cert_file":
      "https://example.sharepoint.com/2027/2027 Tag 2051 - Test - Rex.pdf"})])

D.SIGNATURE["png"] = None
r = dog_row(); res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [r])
check("dog: no signature picture: refused, old PDF kept", res.startswith("refused: the clerk signature") and not SAVED)
D.SIGNATURE["png"] = b"\x89PNG fake"

for k, why in (({"status": "Received"}, "not an issued"), ({"payment_status": "Pending"}, "not an issued"),
               ({"source": D.QUICK_SOURCE}, "not an issued")):
    r = dog_row(**k); res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [r])
    check(f"dog: refused for {k}", res.startswith("refused: " + why) and not SAVED and not WRITES)
r = dog_row(status="Void"); res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [r])
check("dog: void row not changed", res.startswith("not changed") and not SAVED)
res = dog_run({"kind": "remake", "application_id": "DOG-20261201-AB12"}, [dog_row(imported_from="Ascent")])
check("dog: Ascent rows aren't made here", res == "refused: not in the register" and not SAVED)

# the Actions-tab reprint input still works the same way (it adds a clerk note, as before)
WRITES.clear(); SAVED.clear(); r = dog_row()
with contextlib.redirect_stdout(io.StringIO()):
    D.reprint("tok", H, [r], "DOG-20261201-AB12")
check("dog: reprint input still saves and notes it", SAVED and WRITES and "reprinted" in WRITES[0][1]["clerk_notes"])

# ── licenses.py (operator's licenses) ───────────────────────────────
import licenses as L
from license_types import LICENSE_TYPES
cfg = LICENSE_TYPES["operator"]
L.today = lambda: date(2026, 12, 22)
class FakeG:
    def __init__(s, notes): s.notes = dict(notes); s.saved = {}; s.deleted = []; s.mails = []
    def children(s, *parts):
        if parts[-1] != "Requests": return []
        return [{"file": {}, "name": n, "id": n} for n in s.notes]
    def download(s, i): return json.dumps(s.notes[i]).encode()
    def upload(s, parts, data, ctype, rename=False):
        path = "/".join(parts)
        s.saved[path] = json.loads(data) if ctype == "application/json" else data
        return {"id": "x", "webUrl": "https://example.sharepoint.com/" + path}
    def delete(s, i): s.deleted.append(i); return True
    def send_mail(s, *a, **k): s.mails.append(a); return True
class FakeReg:
    def __init__(s, rows): s.rows = {"operator": rows, "accommodations": []}; s.writes = []
    def write(s, key, c, row, upd): row.update(upd); s.writes.append(dict(upd)); return True
POSTS = []
L.post_ready_notice = lambda *a, **k: POSTS.append(a) or True
L.requests.post = no_net
L.SIGNATURE["png"] = None
L.license_sheet = lambda c, row: b"%PDF-1.4 sheet " + L.s(row.get("license_number")).encode()
PDF_PATH = "License Applications/Operators/2027/OPR-261216-CL - License.pdf"
def op_row(**k):
    r = dict(application_id="OPR-261216-CL", status="Issued", payment_status="Paid", license_year="2027",
             license_number="2026-17", issued_date="2026-12-18", expires="2027-06-30",
             license_sent="Saved for pickup 2026-12-18 14:37", handed_over="Picked up 2026-12-18",
             issued_pdf="https://example.sharepoint.com/" + PDF_PATH, clerk_notes="x")
    r.update(k); return r
N = "request-OPR-261216-CL-1000.json"
def op_run(note, rows):
    POSTS.clear(); g, reg = FakeG({N: note}), FakeReg(rows)
    with contextlib.redirect_stdout(io.StringIO()):
        L.process_requests(g, reg)
    return g, reg, g.saved.get("License Applications/Requests/Processed/" + N, {}).get("result", "")

L.SIGNATURE["png"] = b"\x89PNG fake"
r = op_row(); before = dict(r)
g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-CL"}, [r])
check("operator: remake is done", res == "done: license made again and saved over the old PDF (not emailed)")
check("operator: saved over the same PDF", g.saved.get(PDF_PATH) == b"%PDF-1.4 sheet 2026-17")
check("operator: nothing emailed or posted to Teams", not g.mails and not POSTS)
check("operator: register left alone (number, dates, hand-over, notes)", not reg.writes and r == before)
check("operator: note filed", g.deleted == [N])

r = op_row(issued_pdf=""); g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-CL"}, [r])
check("operator: a missing link is filled in, and nothing else", reg.writes == [{"issued_pdf": "https://example.sharepoint.com/" + PDF_PATH}])

L.SIGNATURE["png"] = None
r = op_row(); g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-CL"}, [r])
check("operator: no signature picture: refused, old PDF kept", res.startswith("refused: the clerk signature") and PDF_PATH not in g.saved)
L.SIGNATURE["png"] = b"\x89PNG fake"

for k, want in (({"status": "Received"}, "refused: the license hasn't"), ({"license_sent": ""}, "refused: the license hasn't"),
                ({"status": "Void"}, "not changed: the application is Void")):
    r = op_row(**k); g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-CL"}, [r])
    check(f"operator: {k} -> {want}", res.startswith(want) and PDF_PATH not in g.saved and not reg.writes)
g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-CL"}, [])
check("operator: not in the register refused", res == "refused: not in the register")
g, reg, res = op_run({"kind": "remake", "application_id": "OPR-261216-ZZ"}, [op_row()])
check("operator: mismatched number refused", res == "refused: application number doesn't match the file name")

# the real license sheet still builds for a remake (license_card.py, test data)
import importlib; importlib.reload(L)
L.SIGNATURE["png"] = None
pdf, doc = L.issued_document(None, cfg, dict(op_row(), name="Test Person", employment="Not specified"))
check("operator: real license sheet builds", pdf[:4] == b"%PDF" and doc == "License")

print("FAILURES:", fails)
sys.exit(1 if fails else 0)
