"""Offline checks for clerks_report.py (no network, no secrets).
Run from the repo root:  python tools/test_clerks_report.py
Needs: requests. Uses made-up rows and a small made-up Word file, never real Town records."""
import io
import os
import sys
import zipfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clerks_report as C  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL:", what)


# ---- dates and the report's window ----
check(C.as_date("2026-12-16") == date(2026, 12, 16), "ISO date")
check(C.as_date("2026-12-16T03:10:00Z") == date(2026, 12, 15), "UTC stamp is read as the Central day")
check(C.as_date("12/28/2026") == date(2026, 12, 28), "US date")
check(C.as_date("46020") == date(2025, 12, 29), "Excel serial")
check(C.as_date("") is None and C.as_date("soon") is None, "no date")

meetings = [
    {"id": "regular-2026-11-09", "type": "regular", "date": "2026-11-09", "title": "Regular Town Board Meeting - November 9, 2026", "documents": []},
    {"id": "regular-2026-12-14", "type": "regular", "date": "2026-12-14", "title": "Regular Town Board Meeting - December 14, 2026", "documents": []},
    {"id": "special-2026-12-23", "type": "special", "date": "2026-12-23", "status": "complete", "title": "Special Town Board Meeting - December 23, 2026",
     "documents": [{"label": "Special Meeting Agenda", "filename": "Agenda_STBM_20261223.pdf", "posted": "2026-12-22"},
                   {"label": "Notice Quorum Library Board 20261220", "filename": "Notice_Quorum_Library-Board_20261220.pdf", "posted": "2026-12-19"}]},
    {"id": "regular-2027-01-11", "type": "regular", "date": "2027-01-11", "time": "6:00 PM", "title": "Regular Town Board Meeting - January 11, 2027", "documents": []},
    {"id": "regular-2027-02-08", "type": "regular", "date": "2027-02-08", "time": "6:00 PM", "title": "Regular Town Board Meeting - February 8, 2027", "documents": []},
]
nxt, last, start, end = C.pick_window(meetings, date(2027, 1, 2))
check(nxt[0] == date(2027, 1, 11) and last[0] == date(2026, 12, 14), "prepped meeting and the regular meeting before it")
check(start == date(2026, 12, 15) and end == date(2027, 1, 11), "window starts the day after the last regular meeting")
check(C.pick_window(meetings, date(2027, 1, 11))[0][0] == date(2027, 1, 11), "the meeting day itself still preps that meeting")
check(C.pick_window(meetings, date(2027, 3, 1))[0] is None, "nothing coming up")

mi = C.meeting_items(meetings, start, end, nxt[0])
texts = [i["text"] for i in mi]
check(any(t.startswith("December 23 Special Town Board Meeting held; agenda posted Dec. 22") for t in texts), "special meeting held")
check(any("Notice Quorum Library Board" in t and "(Dec. 19)" in t for t in texts), "notice posted in the window")
check(not any("December 14" in t for t in texts), "the last regular meeting itself is not in the window")

# ---- licenses and permits ----
rows = [{"submitted": "2026-12-16", "status": "Issued", "issued_date": "2026-12-18"},
        {"submitted": "2026-12-20", "status": "Pending payment", "issued_date": ""},
        {"submitted": "2026-11-20", "status": "Issued", "issued_date": "2026-12-17"},
        {"submitted": "2026-12-21", "status": "Void", "issued_date": ""}]
rec, iss, wait = C.register_counts(rows, start, end)
check((rec, iss, wait) == (2, 2, 1), f"register counts {(rec, iss, wait)}")
check(C.license_line("Dog licenses", 2, 2, 1) == "Dog licenses: 2 received and 2 issued (1 of those still in process).", "license line")
check(C.license_line("Dog licenses", 0, 0, 0) == "", "no line when nothing happened")
dogs = [{"submitted": None, "status": "Issued", "issued_date": "2026-12-20", "source": "Ascent import", "imported_from": "Ascent"}]
check(not any(i["id"] == "lic-dog" for i in C.license_items({}, dogs, [], {}, start, end)), "Ascent imports are left out")
permits = [{"permit_number": "2026-ROW-14", "submitted": "2026-12-18T15:00:00Z", "map_status": "approved", "board_date": "2027-01-11", "title": "Pole work"},
           {"permit_number": "2026-ROW-EXAMPLE", "submitted": "2026-12-18", "map_status": "approved", "title": "x"}]
check(C.permit_line("Right-of-way permits", permits, start, end, True)
      == "Right-of-way permits: 1 received and 1 approved (2026-ROW-14 Pole work).", "permit line")
check("Pole work" not in C.permit_line("Driveway permits", permits, start, end, False), "driveway permits: no titles")
rv = {"requests": [{"received": "2026-12-20", "status": "Completed", "completed": "2026-12-22"},
                   {"received": "2026-12-29", "status": "Received", "completed": ""},
                   {"received": "2026-11-02", "status": "Not a request", "completed": "2026-12-30"}]}
check(C.records_line(rv, start, end) == "Public records requests: 2 received and 1 completed; 1 open.", C.records_line(rv, start, end))
sv = {"signs": [{"steps": {"requested": "2026-12-20", "ordered": "2026-12-28", "installed": ""}},
                {"steps": {"requested": "2024-11-19", "ordered": "yes", "installed": ""}}]}
check(C.signs_line(sv, start, end) == "Fire number and street signs: 1 requested and 1 ordered.", C.signs_line(sv, start, end))
sv2 = {"signs": [{"source": "Workbook", "steps": {"requested": "2027-01-01", "county": "2026-12-22"}}]}
check(C.signs_line(sv2, start, end) == "Fire number and street signs: 1 reported to the county.", C.signs_line(sv2, start, end))
ret = {"licenses": [{"year": 2026, "quarters": [{"quarter": 4, "due": "2027-01-31", "filed": "2027-01-05"}]}]}
check(C.returns_line(ret, start, end) == "Short Term Rental quarterly returns filed online: 1.", "returns count, no amounts or names")

# ---- pull requests ----
prs = [{"number": 60, "title": "Window sign 1.19: hours page fills the screen", "body": "", "merged_at": "2026-12-27T03:00:00Z"},
       {"number": 61, "title": "Window sign 1.21: hours page shows 20 seconds", "body": "", "merged_at": "2026-12-27T05:00:00Z"},
       {"number": 62, "title": "Sort menus on every records portal list", "body": "Before: ...\n\nClerk's report: The records portal's lists can now be sorted.", "merged_at": "2027-01-01T18:00:00Z"},
       {"number": 63, "title": "Tidy a test", "body": "Clerk's report: skip", "merged_at": "2027-01-01T18:00:00Z"},
       {"number": 64, "title": "Website news from SharePoint", "body": "", "merged_at": "2026-12-29T18:00:00Z"},
       {"number": 50, "title": "Old one", "body": "", "merged_at": "2026-12-10T18:00:00Z"}]
pi = {i["id"]: i for i in C.pr_items(prs, start, end)}
check(set(pi) == {"pr-window-sign", "pr-records-portal", "pr-website"}, f"areas {sorted(pi)}")
check(pi["pr-window-sign"]["text"] == "Window sign: hours page fills the screen; hours page shows 20 seconds.", pi["pr-window-sign"]["text"])
check(pi["pr-records-portal"]["text"] == "Records portal: The records portal's lists can now be sorted.", "a Clerk's report line is used")
check(pi["pr-records-portal"]["section"] == "Website Updates" and pi["pr-window-sign"]["section"] == "Projects & Operations", "sections")
check(not any("Tidy" in i["text"] for i in pi.values()), "Clerk's report: skip")
many = [{"number": n, "title": f"Dog certificate: change {n}", "body": "", "merged_at": "2026-12-28T18:00:00Z"} for n in range(70, 77)]
check(C.pr_items(many, start, end)[0]["text"].endswith("; and 3 more changes."), "long areas are cut")

# ---- coming up ----
lists = {"future": [{"id": "h1", "text": "Snowplow contract", "meeting": {"date": "2027-02-08"}}]}
ci = [i["text"] for i in C.coming_items(meetings, ret, lists, nxt[0])]
check(any(t.startswith("Regular Town Board Meeting: Monday, February 8, 2027 at 6:00 PM") for t in ci), "next meeting")
check(any("Q4 2026 are due Sunday, January 31, 2027" in t for t in ci), "return due date")
check(any("Snowplow contract" in t for t in ci), "scheduled agenda item")

# ---- what the last report said ----
check(C.similar("Sent the weekly Winchester Town News (Dec. 8 edition).", "Sent the weekly Winchester Town News (Dec. 8 and 15 editions)."), "same thing")
check(not C.similar("December 23 Special Town Board Meeting held.", "November 13 Special Town Board Meeting held as scheduled."), "different dates")
check(not C.similar("Dog licenses: 4 received.", "Kept the online records portal syncing with SharePoint."), "different things")
its = [C.item("a", "Completed the 2026 WisDOT annual road certification.", "Projects & Operations"),
       C.item("b", "Dog licenses: 4 received.", "Licenses & Permits", kind="count")]
n = C.mark_repeats(its, ["Completed the 2026 WisDOT annual road certification.", "Dog licenses: 4 received."], "December 14")
check(n == 1 and its[0]["repeat"] and not its[0]["default"] and not its[1]["repeat"], "repeats unticked; count lines never compared")
check(C.report_key("Report_Clerks-Report_20261214.docx") and C.report_key("Clerks_Report_20260511.docx")
      and not C.report_key("Template_Clerks-Report_20260715.docx") and not C.report_key("Report_Clerk_202611.pdf"), "report file names")

# ---- notes ----
ok, why = C.check_note("clerks-report-1798880000000.json",
                       {"kind": "make", "meeting_date": "2027-01-11",
                        "sections": [{"title": "Licenses & Permits", "lines": ["• Dog licenses: 4 received.", "  "]}, {"title": "Empty", "lines": []}],
                        "ids": ["lic-dog", "bad id!"]}, ["2027-01-11"])
check(why is None and ok["sections"] == [{"title": "Licenses & Permits", "lines": ["Dog licenses: 4 received."]}] and ok["ids"] == ["lic-dog"], f"note {why}")
check(C.check_note("clerks-report-1.json", {}, [])[1], "bad note name")
check(C.check_note("clerks-report-1798880000000.json", {"kind": "make", "meeting_date": "2026-01-01", "sections": []}, ["2027-01-11"])[1],
      "only an upcoming meeting")

# ---- the Word draft ----
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def para(text, extra=""):
    return f"<w:p><w:pPr>{extra}</w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>{text}</w:t></w:r></w:p>"


BUL = '<w:pStyle w:val="ListParagraph"/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
HEAD = '<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="4" w:color="A59664"/></w:pBdr><w:spacing w:before="320"/>'
body = (para("[Template note — delete before finalizing]") + para(" ") + para("CLERK'S REPORT — [Month Day, Year]", '<w:spacing w:before="120" w:after="40"/>')
        + para("Luke Huybrecht, Town Clerk  •  [Regular / Special] Town Board Meeting") + para("Road Projects", HEAD)
        + para("[Item]", BUL) + para("Board of Review", HEAD) + para("[Item]", BUL))
doc = f'<?xml version="1.0"?><w:document {NS}><w:body>{body}<w:sectPr/></w:body></w:document>'
ftr = f'<?xml version="1.0"?><w:ftr {NS}><w:p><w:r><w:t>Clerk  •  [Month Day, Year]</w:t></w:r></w:p></w:ftr>'
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("word/document.xml", doc)
    z.writestr("word/footer1.xml", ftr)
    z.writestr("[Content_Types].xml", "<Types/>")
out = C.build_docx(buf.getvalue(), "2027-01-11", "Regular",
                   [{"title": "Licenses & Permits", "lines": ["Dog licenses: 4 received & 2 issued."]}])
z = zipfile.ZipFile(io.BytesIO(out))
x = z.read("word/document.xml").decode()
check("Template note" not in x and "[" not in x.split("<w:body>")[1], "placeholders and the template note are gone")
check("JANUARY" in x.upper() and "January 11, 2027" in x and "Regular Town Board Meeting" in x, "title and subtitle filled in")
check('w:before="360"' in x and x.count('w:before="360"') == 1, "18 pt above the title")
check("Licenses &amp; Permits" in x and "4 received &amp; 2 issued" in x, "sections, escaped")
check("Road Projects" not in x and "Board of Review" not in x, "the template's example sections are gone")
check("January 11, 2027" in z.read("word/footer1.xml").decode(), "footer date")
check(C.draft_name("2027-01-11") == "Report_Clerk_20270111_DRAFT.docx", "draft name")

print("clerks_report checks:", "all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
