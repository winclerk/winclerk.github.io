"""Checks: paper application scans from the Clerk Hub (Jan 2, 2027).
Dog licenses (dog_licenses.py: finish note paper_scan, paper-scan note) and driveway permits (permit_scans.py).
No network. Run: python tools/test_paper_scans.py"""
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from openpyxl import Workbook  # noqa: E402

import dog_licenses as D  # noqa: E402
import permit_scans as P  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails += 1


def no_net(*a, **k):
    raise AssertionError("network call in test")


for m in ("get", "post", "patch", "put", "delete"):
    setattr(D.requests, m, no_net)

# ── dog licenses ─────────────────────────────────────────────────────
app = "DOG-20270102-07"
q, why = D.check_request({"kind": "paper-scan", "application_id": app, "paper_scan": f"paper-{app}-1798880000000.pdf"})
check(q and q["kind"] == "paper-scan" and q["paper_scan"].endswith(".pdf"), "paper-scan note accepted")
for bad in ("", f"paper-DOG-20270102-08-1798880000000.pdf", f"scan-{app}-1798880000000.pdf",
            f"paper-{app}-1798880000000.exe", f"paper-{app}-1798880000000.pdf.p1of2"):
    q, why = D.check_request({"kind": "paper-scan", "application_id": app, "paper_scan": bad})
    check(q is None and why, f"paper-scan refused for {bad or '(none)'}: {why}")

fields = {"owner_first": "Test", "owner_last": "Person"}
q, why = D.check_request({"kind": "finish", "application_id": app, "fields": fields})
check(q and q["paper_scan"] == "", "finish without a paper scan still accepted")
q, why = D.check_request({"kind": "finish", "application_id": app, "fields": fields, "paper_scan": f"paper-{app}-17.jpg"})
check(q and q["paper_scan"] == f"paper-{app}-17.jpg", "finish with a paper scan keeps it")
q, why = D.check_request({"kind": "finish", "application_id": app, "fields": fields, "paper_scan": "paper-x.jpg"})
check(q is None and "paper" in why, "finish with a bad paper scan name refused")
check("paper_application_file" in D.MORE_COLUMNS, "register gets a paper_application_file column")

moved, written, filed = [], [], []
D.move_scan = lambda token, scan, year, filename, folder=D.RABIES_FOLDER: moved.append((scan, year, filename, folder)) or "https://x/scan"
D.write_cells = lambda token, headers, app_id, updates: written.append(updates) or True
D.file_request = lambda token, item, note, result: filed.append(result)
row = {"application_id": app, "license_year": "2027", "owner_last": "Person", "pet_name": "Rex", "clerk_notes": "Old note."}
headers = list(row) + ["paper_application_file"]
req = {"kind": "paper-scan", "application_id": app, "paper_scan": f"paper-{app}-17.pdf"}
D.apply_paper_scan("t", headers, row, req, {"name": "n"}, {})
check(moved and moved[-1] == (f"paper-{app}-17.pdf", "2027", f"{app} - Person - Rex - Paper application.pdf", "Dog Paper Applications"),
      "paper scan moved to Dog Paper Applications/2027 with a readable name")
check(written and written[-1]["paper_application_file"] == "https://x/scan" and written[-1]["clerk_notes"].startswith("Old note. Paper application scan added"),
      "register gets the link and a clerk note")
check(filed and filed[-1].startswith("done"), "note filed as done")
D.move_scan = lambda *a, **k: None
n = len(filed)
D.apply_paper_scan("t", headers, row, req, {"name": "n"}, {})
check(len(filed) == n, "a scan that can't be moved leaves the note for the next run")

# finish with both scans
D.move_scan = lambda token, scan, year, filename, folder=D.RABIES_FOLDER: moved.append((scan, year, filename, folder)) or "https://x/" + folder
qrow = dict(row, source=D.QUICK_SOURCE, phone="7155551212", address1="1 Main", city="Winchester", state="WI", zip="54557",
            breed="Lab", color="Black", sex="Male", veterinarian="Vet", rabies_expiration="2028-01-01", vaccine_mfr="Zoetis",
            owner_first="Test")
hdr = list(qrow) + ["paper_application_file", "rabies_cert_file"]
written.clear()
D.apply_finish("t", hdr, qrow, {"application_id": app, "fields": {}, "scan": "", "paper_scan": f"paper-{app}-18.png"}, {"name": "n"}, {})
check(written and written[-1].get("paper_application_file") == "https://x/Dog Paper Applications" and written[-1]["source"] == "Counter",
      "finish files the paper scan and links it")

# ── driveway permits ─────────────────────────────────────────────────
wb = Workbook(); ws = wb.active; ws.title = "DW"
ws.append(["submitted", "map_status", "permit_number", "board_date", "applicant", "road", "parcel", "mailing_address"])
ws.append(["2026-09-03T16:16:34.152Z", "approved", "2026-DW-03", "9/1/2026", "Jenny Test", "Other Town road", "28-573-56", "1 Road"])
ws.append(["2027-01-02", "", "", "", "Paper Person", "Dam Rd", "", "5 Lane"])
ws.append([None] * 8)
buf = io.BytesIO(); wb.save(buf); xlsx = buf.getvalue()
rows = P.tracker_rows(xlsx, "DW")
check(len(rows) == 2 and rows[0]["permit_number"] == "2026-DW-03", "tracker rows read, blank row skipped")
sm = P.permit_summary("DW", rows[0])
check(sm["applicant"] == "Jenny Test" and sm["where"] == "28-573-56" and sm["submitted"] == "2026-09-03", "permit summary")

known = {"2026-DW-03"}
pdf = b"%PDF-1.4 test"
check(P.check_upload("paper-2026-DW-03-1798880000000.pdf", pdf, known)[:2] == ("2026-DW-03", "pdf"), "good PDF accepted")
for name, data, words in (("paper-2026-DW-04-17.pdf", pdf, "isn't in"), ("paper-2026-DW-03-17.pdf", b"hello", "real PDF"),
                          ("paper-2026-DW-03-17.jpg", pdf, "real JPG"), ("paper-2026-ROW-03-17.pdf", pdf, "file name"),
                          ("paper-2026-DW-03-17.pdf", b"%PDF" + b"x" * (3 * 1024 * 1024), "over 3 MB"),
                          ("paper-2026-DW-03-17.pdf", b"", "empty")):
    _, _, why = P.check_upload(name, data, known)
    check(why and words in why, f"refused {name}: {why}")
fs = P.filed_scans([{"name": "2026-DW-03 - Paper application.pdf", "file": {}, "webUrl": "u1", "createdDateTime": "2027-01-02T10:00:00Z"},
                    {"name": "2026-DW-03 - Paper application 1.jpg", "file": {}, "webUrl": "u2", "createdDateTime": "2027-01-03T10:00:00Z"},
                    {"name": "notes.txt", "file": {}}])
check(list(fs) == ["2026-DW-03"] and [x["url"] for x in fs["2026-DW-03"]] == ["u1", "u2"], "filed scans found, oldest first")


class FakeGraph:
    """Just enough of permit_scans.Graph for run()."""
    def __init__(self):
        self.h = {}
        self.files = {"req": [{"id": "a", "name": "paper-2026-DW-03-1.pdf", "file": {}},
                              {"id": "b", "name": "paper-2026-DW-09-2.pdf", "file": {}},
                              {"id": "c", "name": "paper-2026-DW-03-3.pdf.p1of2", "file": {}}],
                      "DW": []}
        self.data = {"a": pdf, "b": pdf, "tracker": xlsx}
        self.saved, self.moved, self.deleted = {}, [], []

    def folder(self, *parts):
        name = parts[-1]
        return {"id": {"Requests": "req", "Driveway": "DW"}.get(name, name), "webUrl": "https://sp/" + name}

    def get(self, *parts):
        return None

    def children(self, fid):
        return list(self.files.get(fid, []))

    def download(self, item_id):
        return self.data[P.PERMIT_TYPES["DW"]["tracker"] == item_id and "tracker" or item_id]

    def upload(self, folder_id, name, data, ctype, how="rename"):
        self.saved[(folder_id, name)] = data
        if folder_id == "DW":
            self.files["DW"].append({"id": "f", "name": name, "file": {}, "webUrl": "https://sp/f", "createdDateTime": "2027-01-02T10:00:00Z"})
        return {"name": name, "webUrl": "https://sp/f"}

    def move(self, item_id, folder_id):
        self.moved.append((item_id, folder_id))

    def delete(self, item_id):
        self.deleted.append(item_id)


P.hub_pieces.join_pieces = lambda *a, **k: []
g = FakeGraph()
view = P.run(g)
check(("DW", "2026-DW-03 - Paper application.pdf") in g.saved and "a" in g.deleted, "good scan filed in Driveway and removed from Requests")
check(("b", "Not filed") in g.moved, "scan for an unknown permit moved to Not filed")
check("c" not in g.deleted and all(m[0] != "c" for m in g.moved), "a piece is left alone")
p3 = next(p for p in view["permits"] if p["permit_number"] == "2026-DW-03")
check(len(p3["scans"]) == 1 and p3["scans"][0]["url"] == "https://sp/f", "view lists the filed scan with its permit")
check([r["ok"] for r in view["results"]] == [True, False], "view lists both results")
check(view["requests_id"] == "req" and ("Permit Applications", "scans-view.json") in g.saved, "view saved with the Requests folder id")

print("\n" + ("All passed." if not fails else f"{fails} FAILED."))
sys.exit(1 if fails else 0)
