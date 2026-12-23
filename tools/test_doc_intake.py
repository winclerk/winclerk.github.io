"""Offline checks for doc_intake.py (no network, no secrets).
Run from the repo root:  python tools/test_doc_intake.py
Uses made-up text, never real Town documents."""
import io
import os
import sys
import zipfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import doc_intake as D  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL:", what)


TYPES = D.load_types()
TODAY = date(2026, 12, 23)
TREE = {"01_TOWN-BOARD-MEETINGS (LIVE ON GITHUB)": {}, "02_GOVERNANCE (LIVE ON GITHUB)": {},
        "03_ELECTIONS": {"2026": {}}, "04_FINANCIAL": {"DISBURSEMENTS": {"INVOICES-AND-RECEIPTS": {}, "PAYROLL": {}}, "TAX-RECORDS": {}},
        "05_LICENSES-PERMITS": {"DRIVEWAY": {}}, "06_CORRESPONDENCE": {"2026": {}}, "07_WORKING-DOCS": {},
        "08_PLANNING-COMMISSION": {}, "10_INTERNAL-ADMIN": {"FORMS": {}, "PERSONNEL-FILES": {}, "PROCEDURES": {}}, "11_ROADS-INFRASTRUCTURE": {},
        "TOWN-FORMS-AND-INFO": {}}


def sug(text, name="20261201_scan.pdf", learned=None):
    return D.suggest(TYPES, {"id": "A" * 20, "name": name, "size": 100, "created": "2026-12-20T15:00:00Z"},
                     text, learned or {}, TREE, today=TODAY)


# ── registry ──
ids = [t["id"] for t in TYPES]
check(len(ids) == len(set(ids)), "type ids are unique")
check(all("/" not in t["name"] for t in TYPES), "no either/or type names")
for t in TYPES:
    p = D.build_name(t["pattern"], "pdf", TODAY, "Desc", "2026-01")
    check(D.NAME_RE.match(p) and "__" not in p, f"{t['id']} pattern makes a valid name: {p}")
    folder, exact = D.resolve_folder(TREE, t["folder"], 2026)
    check(exact, f"{t['id']} folder {t['folder']} is found in the tree")

# ── names ──
check(D.build_name("Invoice_{description}_{YYYYMMDD}", "PDF", date(2026, 8, 18), "Quality-Heating") == "Invoice_Quality-Heating_20260818.pdf", "invoice name")
check(D.build_name("Resolution_{number}_{description}_{YYYYMMDD}", "pdf", TODAY, "Fee-Schedule", "") == "Resolution_Fee-Schedule_20261223.pdf", "missing number is left out")
check(D.build_name("Minutes_RTBM_{YYYYMMDD}", "docx", date(2026, 7, 15), draft=True) == "Minutes_RTBM_20260715_DRAFT.docx", "draft minutes")
check(D.build_name("Application_Absentee-{description}_{YYYYMMDD}", "pdf", TODAY) == "Application_Absentee_20261223.pdf", "dangling hyphen trimmed")
check(D.build_name("Disbursements_{YYYYMM}", "pdf", date(2026, 9, 3)) == "Disbursements_202609.pdf", "month pattern")
check(D.slug("QUALITY HEATING, INC.") == "Quality-Heating-Inc", "all-caps slug is title case")
check(D.slug("NEMSD report for Winchester") == "NEMSD-Report-For-Winchester", "acronym kept in mixed text")
check(D.slug("x" * 80) == "", "over-long single word dropped")

# ── dates ──
check(D.pick_date("STATEMENT DATE 30-JUN-26 Amount due", "x.pdf", TODAY) == (date(2026, 6, 30), "labeled"), "DD-MON-YY labeled")
check(D.pick_date("Invoice Date: 8/18/2026", "x.pdf", TODAY)[0] == date(2026, 8, 18), "m/d/yyyy")
check(D.pick_date("Meeting held January 12, 2026 at 6 PM", "x.pdf", TODAY)[0] == date(2026, 1, 12), "month name")
check(D.pick_date("nothing here", "20260804_scan.pdf", TODAY) == (date(2026, 8, 4), "scanner"), "scanner prefix used last")
check(D.pick_date("nothing here", "20290315_scan.pdf", TODAY) == (None, ""), "future scanner prefix ignored")
check(D.pick_date("Adopted ... 20260223 - 6", "x.pdf", TODAY)[0] == date(2026, 2, 23), "compact date")

# ── classification ──
inv = sug("Invoice\nQuality Heating, Inc.\n9752 W. Lake Avenue\nMinocqua WI 54548\nBILL TO\nTOWN OF WINCHESTER\nINVOICE # 140260\nDATE 8/18/2026\nTERMS NET 30 DAYS\nDESCRIPTION QTY RATE AMOUNT\nTotal $646.00")
check(inv["type"] == "invoice" and inv["proposed"] == "Invoice_Quality-Heating_20260818.pdf", f"invoice suggestion: {inv['proposed']}")
check(inv["folder"] == "04_FINANCIAL/DISBURSEMENTS/INVOICES-AND-RECEIPTS" and inv["status"] == "ready", "invoice folder and ready")

mins = sug("DRAFT\nMinutes\nRegular Town Board Meeting\nJuly 15, 2026\nMeeting called to order at 6:00 PM. Roll call. Motion carried 3-0, seconded by Supervisor Newton. Motion to adjourn.")
check(mins["type"] == "minutes-rtbm" and mins["proposed"] == "Minutes_RTBM_20260715_DRAFT.pdf", f"draft minutes: {mins['proposed']}")
check(mins["folder"].startswith("01_TOWN-BOARD-MEETINGS"), "minutes go to 01_")

ag = sug("Agenda\nSpecial Town Board Meeting\nDecember 23, 2026 at 10:00 AM\nCall to order\nPublic comment\nDiscussion/possible action on HSA\nAdjournment")
check(ag["type"] == "agenda-stbm" and ag["proposed"] == "Agenda_STBM_20261223.pdf", f"special agenda: {ag['proposed']}")

res = sug("RESOLUTION NO. 2026-11\nReturned Payment Fee\nWHEREAS the Town...\nNOW THEREFORE BE IT RESOLVED by the Town Board\nAdopted December 14, 2026", name="Resolution 2026-11 Returned Payment Fee signed.pdf")
check(res["type"] == "resolution" and res["number"] == "2026-11", f"resolution number: {res['number']}")
check(res["proposed"] == "Resolution_2026-11_Returned-Payment-Fee_20261214.pdf", f"resolution name: {res['proposed']}")

w4 = sug("Form W-4 Employee's Withholding Certificate Department of the Treasury Internal Revenue Service filing status", name="Galen brownewell W4.pdf")
check(w4["type"] == "tax-form" and w4["proposed"] == "Form_W-4_Galen-Brownewell_20261220.pdf", f"W-4 name from typed file name: {w4['proposed']}")
check("no-date" in w4["flags"] and w4["status"] == "check", "no date -> upload date and check")

scan_person = sug("Employee Name Time Period regular time time clock", name="20260803_Employee Name Time ao Period_ iIJlC3.pdf")
check(scan_person["type"] == "timesheet" and scan_person["description"] == "" and "no-description" in scan_person["flags"], "no person name from a scanner name")

blank = sug("", name="20261214.pdf")
check(blank["type"] == "" and "no-text" in blank["flags"] and blank["status"] == "check", "no text -> no type, check")

# ── learning ──
learned = D.learn_from({}, {"type": "bill", "description": "Brightspeed-Internet", "folder": "04_FINANCIAL", "sender": "Brightspeed"})
b = sug("Brightspeed\nAccount summary\nStatement date: 11/13/2026\ninvoice amount due", learned=learned)
check(b["type"] == "bill" and b["description"] == "Brightspeed-Internet" and b["folder"] == "04_FINANCIAL", f"learned vendor used: {b['type']} {b['description']} {b['folder']}")
check(learned["types"]["bill"] == "04_FINANCIAL", "type folder learned")
check(D.vendor_key("QUALITY HEATING, INC.") == "quality heating", "vendor key drops Inc")

# ── folders ──
check(D.resolve_folder(TREE, "01_", 2026) == ("01_TOWN-BOARD-MEETINGS (LIVE ON GITHUB)", True), "prefix folder")
check(D.resolve_folder(TREE, "03_ELECTIONS/{YYYY}", 2025) == ("03_ELECTIONS", True), "missing year folder falls back to parent")
check(D.resolve_folder(TREE, "04_FINANCIAL/NOPE", 2026) == ("04_FINANCIAL", False), "missing folder stops at parent")
check(D.folder_ok(TREE, "04_FINANCIAL/DISBURSEMENTS") and not D.folder_ok(TREE, "04_FINANCIAL/NOPE"), "folder_ok")

# ── notes ──
good = {"items": [{"id": "01TW4WT7M3MKG56TP6UBHYX5PXBWWIPSIO", "name": "Invoice_Quality-Heating_20260818.pdf", "folder": "04_FINANCIAL/DISBURSEMENTS", "type": "invoice"}]}
c, why = D.check_note("intake-file-1798019943800.json", good)
check(why is None and c["items"][0]["folder"] == "04_FINANCIAL/DISBURSEMENTS", "good file note")
for bad_name in ("../x.pdf", "Invoice Quality.pdf", "Invoice_Q__x.pdf", "Invoice_Q.pdf.exe ", "a/b.pdf"):
    bad = {"items": [dict(good["items"][0], name=bad_name)]}
    check(D.check_note("intake-file-1798019943800.json", bad)[1], f"bad name refused: {bad_name}")
for bad_folder in ("../04_FINANCIAL", "INBOUND-SCANS", "04_FINANCIAL/../..", "", "a\\b"):
    bad = {"items": [dict(good["items"][0], folder=bad_folder)]}
    check(D.check_note("intake-file-1798019943800.json", bad)[1], f"bad folder refused: {bad_folder}")
check(D.check_note("intake-delete-1798019943800.json", good)[1], "unknown kind refused")
check(D.check_note("intake-skip-1798019943800.json", {"items": [{"id": "bad id"}]})[1], "bad id refused")
check(D.check_note("intake-folders-1798019943800.json", {})[1] is None, "folders note")

# ── Word text includes headers ──
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("word/header1.xml", "<w:hdr><w:p><w:r><w:t>DRAFT</w:t></w:r></w:p></w:hdr>")
    z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>Minutes body</w:t></w:r></w:p></w:body></w:document>")
txt = D.text_of("x.docx", buf.getvalue())
check("DRAFT" in txt and "Minutes body" in txt and txt.index("DRAFT") < txt.index("Minutes"), "docx header read first")

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
