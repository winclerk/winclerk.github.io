"""Short Term Rental tax quarterly returns (Dec 31 2026): website returns are checked, numbered, worked out,
filed and logged; the filer and the Treasurer get their emails; reminders go out 1, 15 and 30 days after
the due date and the attorney request is drafted at 45; test mode sends everything to the Clerk.
No network: a fake Graph keeps files in memory. Run: python tools/test_quarterly_returns.py"""
import base64, contextlib, io, json, os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("RECORDS_NOW", "2027-02-01 11:00")
import quarterly_returns as Q

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


class FakeGraph:
    def __init__(self):
        self.files, self.mail, self.drafts, self.n = {}, [], [], 0
    def _id(self):
        self.n += 1
        return f"id{self.n}"
    def put(self, parts, data, created="2027-02-01T16:00:00Z"):
        self.files[tuple(parts)] = {"id": self._id(), "name": parts[-1], "data": data, "createdDateTime": created, "file": {}}
    def by_id(self, item_id):
        return next(k for k, v in self.files.items() if v["id"] == item_id)
    def children(self, *parts):
        n = len(parts)
        return [dict(v) for k, v in self.files.items() if len(k) == n + 1 and k[:n] == tuple(parts)]
    def item(self, *parts):
        v = self.files.get(tuple(parts))
        if v:
            return dict(v)
        if parts and parts[0] == Q.RETURNS:
            return {"id": "folder", "webUrl": "https://example.sharepoint.com/" + "/".join(parts)}
        return None
    def download(self, item_id, drive=None):
        return self.files[self.by_id(item_id)]["data"]
    def upload(self, parts, data, ctype, rename=False):
        self.put(parts, data)
        return {"id": self.files[tuple(parts)]["id"], "webUrl": "x"}
    def move(self, item_id, *folder):
        k = self.by_id(item_id)
        v = self.files.pop(k)
        self.files[tuple(folder) + (k[-1],)] = v
        return True
    def ensure_folder(self, *parts):
        pass
    def send_mail(self, to, subject, html, attachments=(), cc=(), reply_to=None):
        self.mail.append((to, subject, html, tuple(cc), reply_to))
        return True
    def draft_mail(self, to, cc, subject, html):
        self.drafts.append((to, tuple(cc), subject, html))
        return "https://outlook.office.com/draft"


class FakeLog(Q.Log):
    def __init__(self, rows=None):
        self.rows, self.headers, self.writes, self.item = list(rows or []), list(Q.COLUMNS), [], {"webUrl": "log"}
    def add_row(self, values):
        self.rows.insert(0, dict(values))
    def write(self, row, updates):
        row.update(updates)
        self.writes.append((row.get("return_id"), updates))
        return True


def pdf(n=200):
    return b"%PDF-1.4\n" + os.urandom(n) + b"\n%%EOF\n"


PERMITS = [{"status": "Issued", "authorization_number": "WIN2027-01-26", "license_year": 2026, "owner_name": "Pat Host",
            "owner_email": "pat@example.com", "property_name": "Pine Cabin", "property_address": "1 Lake Rd"},
           {"status": "Issued", "license_number": "WIN2027-02-26", "license_year": 2026, "owner_name": "Sam Owner",
            "owner_email": "sam@example.com", "property_name": "Birch Lodge", "property_address": "2 Lake Rd"},
           {"status": "Pending", "authorization_number": "", "license_year": 2026, "owner_email": "x@example.com"}]

FIELDS = {"tax_year": "2026", "quarter": "4", "license_number": "WIN2027-01-26", "business_name": "Pine Cabin",
          "business_address": "1 Lake Rd, Winchester WI", "owner_name": "Pat Host", "phone": "715-555-1234",
          "email": "pat@example.com", "line1": "10,000.00", "line2": "500", "line3": "1500", "line7": "360.00",
          "certify": True, "website": ""}


def submission(g, rid, fields=None, files=None, sig=None, created="2027-02-01T16:00:00Z"):
    raw = {"form_type": "quarterly_return", "return_id": rid, "fields": dict(FIELDS, **(fields or {})),
           "signature": sig or {"method": "typed", "name": "Pat Host"},
           "attachments": [{"field": "marketplace_docs", "name": "airbnb.pdf", "type": "application/pdf",
                            "data": base64.b64encode(pdf()).decode()}] if files is None else files}
    g.put((Q.INCOMING, rid + ".json"), json.dumps(raw).encode(), created)


def quiet(fn, *a, **k):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = fn(*a, **k)
    return r, out.getvalue()


# ── due dates and math ──
check("due dates", [Q.due_date(2026, q) for q in (1, 2, 3, 4)] ==
      [date(2026, 4, 30), date(2026, 7, 31), date(2026, 10, 31), date(2027, 1, 31)])
check("not late on the due date", Q.months_late(date(2027, 1, 31), date(2027, 1, 31)) == 0)
check("one day late = 1 month", Q.months_late(date(2027, 1, 31), date(2027, 2, 1)) == 1)
check("Feb 28 after Jan 31 = 1 month", Q.months_late(date(2027, 1, 31), date(2027, 2, 28)) == 1)
check("Mar 31 after Jan 31 = 2 months", Q.months_late(date(2027, 1, 31), date(2027, 3, 31)) == 2)
check("Apr 1 after Jan 31 = 3 months", Q.months_late(date(2027, 1, 31), date(2027, 4, 1)) == 3)
l4, l5, l6, l7, m = Q.work_out(10000, 500, 1500, date(2027, 1, 31), date(2027, 1, 30))
check("on time: lines 4-7", (l4, l5, l6, l7, m) == (8000.0, 360.0, 0.0, 360.0, 0))
l4, l5, l6, l7, m = Q.work_out(10000, 500, 1500, date(2027, 1, 31), date(2027, 3, 15))
check("late 2 months: $50 + 2% of $360", (l6, l7, m) == (57.2, 417.2, 2))
check("money parsing", [Q.money_in(x) for x in ("1,234.50", "$12", "", "1.234", "-5", "abc")] ==
      [(1234.5, True), (12.0, True), (0.0, True), (None, False), (None, False), (None, False)])
check("cents round half up", Q.cents(0.045 * 111) == 5.0 and Q.cents(2.675) == 2.68)

# ── checking a return ──
f, files, p = Q.check_return({"fields": dict(FIELDS), "signature": {"method": "typed", "name": "Pat Host"},
                              "attachments": [{"field": "marketplace_docs", "name": "a.pdf", "type": "application/pdf",
                                               "data": base64.b64encode(pdf()).decode()}]}, date(2027, 2, 1))
check("a good return passes", p == [] and len(files) == 1 and f["line1_gross"] == 10000.0)
f, files, p = Q.check_return({"fields": dict(FIELDS), "signature": {"method": "typed", "name": "Pat"}, "attachments": []},
                             date(2027, 2, 1))
check("line 3 needs a marketplace statement", any("marketplace statement missing" in x for x in p))
_, _, p = Q.check_return({"fields": dict(FIELDS, line3="0", line2="20000"), "signature": {"method": "typed", "name": "P"}},
                         date(2027, 2, 1))
check("lines 2+3 over line 1 refused", any("more than line 1" in x for x in p))
_, _, p = Q.check_return({"fields": dict(FIELDS, line3="0", certify=False, website="spam", quarter="5", tax_year="2019",
                                         email="nope"), "signature": {"method": "typed", "name": ""}}, date(2027, 2, 1))
check("bad answers listed", all(any(w in x for x in p) for w in ("robot", "tax year", "quarter", "certification", "email",
                                                                    "signature")))
_, _, p = Q.check_return({"fields": dict(FIELDS), "signature": {"method": "typed", "name": "P"},
                          "attachments": [{"field": "marketplace_docs", "name": "x.pdf", "type": "application/pdf",
                                           "data": base64.b64encode(b"MZ not a pdf").decode()}]}, date(2027, 2, 1))
check("a file that isn't a PDF is refused", any("file type" in x for x in p))

# ── intake, test mode ──
g, log = FakeGraph(), FakeLog()
submission(g, "QTR-20270201-07")
submission(g, "QTR-20270201-08", fields={"license_number": "", "authorization_number": "WIN9999-99", "line3": "0", "line7": "1.00"}, files=[],
           created="2027-02-01T16:05:00Z")
submission(g, "QTR-20270201-09", fields={"certify": False}, created="2027-02-01T16:06:00Z")
g.put((Q.INCOMING, "evil.txt"), b"x")
alerts = []
_, out = quiet(Q.intake, g, log, lambda y: Q.active_permits(PERMITS, y), {"test_mode": True}, alerts)
check("two returns logged", [r["return_id"] for r in log.rows] == ["QTR-20270201-08", "QTR-20270201-07"])
r7 = log.find("QTR-20270201-07")
check("lines worked out and license matched", r7["line4_taxable"] == 8000.0 and r7["line5_tax"] == 360.0
      and r7["line6_late"] == 57.2 - 57.2 + 50.0 + 3.6 and r7["license_matched"] == "Yes" and r7["source"] == "Online")
check("filed Feb 1 = 1 day late, $53.60 late fee and interest", r7["line6_late"] == 53.6 and r7["line7_total"] == 413.6
      and r7["days_late"] == 1)
check("unknown license number flagged (old field name still read)", log.find("QTR-20270201-08")["license_matched"] == "No"
      and log.find("QTR-20270201-08")["license_number"] == "WIN9999-99")
check("refused and unexpected files went to Rejected",
      (Q.INCOMING, Q.REJECTED, "QTR-20270201-09.json") in g.files and (Q.INCOMING, Q.REJECTED, "evil.txt") in g.files)
check("good ones went to Processed", (Q.INCOMING, Q.PROCESSED, "QTR-20270201-07.json") in g.files)
check("statement and answers filed in the return's folder",
      any(k[:4] == (Q.RETURNS, "2026", "Q4", "QTR-20270201-07") and k[-1].endswith("airbnb.pdf") for k in g.files)
      and (Q.RETURNS, "2026", "Q4", "QTR-20270201-07", "QTR-20270201-07 answers.json") in g.files)
check("test mode: every email to the Clerk", g.mail and all(m[0] == Q.TEST_TO and m[1].startswith("[TEST] ") for m in g.mail))
receipt = next(m for m in g.mail if "QTR-20270201-07 received" in m[1])
check("receipt: memo line, no paper copy, total, would-have-gone-to", "memo line" in receipt[2]
      and "don&#8217;t need to mail a paper copy" in receipt[2] and "$413.60" in receipt[2] and "pat@example.com" in receipt[2])
check("receipt: mail or drop off at Town Hall, no online payment", "drop it off at Town Hall" in receipt[2]
      and "pay online" not in receipt[2].lower())
check("receipt notes a website total that differs", "total on the website was $360.00" in receipt[2])
tre = next(m for m in g.mail if m[1].startswith("[TEST] Quarterly return QTR-20270201-07:"))
check("Treasurer email names John in test mode", Q.TREASURER_TO in tre[2])
check("logs show no names or amounts", "Pat" not in out and "$" not in out and "example.com" not in out)
check("receipt and Treasurer stamps written", any(u.get("receipt_sent") for _, u in log.writes)
      and any(u.get("treasurer_sent") for _, u in log.writes))
check("refused return alert", any(a[0] == "Refused" for a in alerts))

# renumber on a clash
g2, log2 = FakeGraph(), FakeLog([{"return_id": "QTR-20270201-07", "license_number": "X", "tax_year": "2026",
                                  "quarter": "3", "status": "Filed"}])
submission(g2, "QTR-20270201-07")
quiet(Q.intake, g2, log2, lambda y: Q.active_permits(PERMITS, y), {"test_mode": True}, [])
new = log2.rows[0]["return_id"]
check("clash renumbered", new != "QTR-20270201-07" and new.startswith("QTR-20270201-"))
check("receipt explains the new number", any("another return had that number" in m[2] for m in g2.mail))

# live mode: the real addresses
g3, log3 = FakeGraph(), FakeLog()
submission(g3, "QTR-20270201-11")
quiet(Q.intake, g3, log3, lambda y: Q.active_permits(PERMITS, y), {"test_mode": False}, [])
check("live: receipt to filer, return to Treasurer", sorted(m[0] for m in g3.mail) == ["John@winchester.wi.gov", "pat@example.com"])

check("live: filers' emails reply to the Treasurer", all(m[4] in (None, "John@winchester.wi.gov") for m in g3.mail))
rc = next(m for m in g3.mail if m[0] == "pat@example.com")[2]
check("receipt names the Treasurer's phone and email, not the Clerk's", "608-772-2671" in rc and "John@winchester.wi.gov" in rc
      and "clerk@" not in rc and "686-2123" not in rc and "Town Treasurer" in rc)
check("license wording: no permit or authorization in filers' emails", all(not any(w in (m[1] + m[2]).lower()
      for w in ("permit", "authoriz")) for m in g3.mail))
check("Short Term Rental wording, no accommodations or room tax", all("ccommodation" not in m[1] + m[2] and "oom tax" not in
      (m[1] + m[2]).lower() for m in g3.mail + g.mail) and "Short Term Rental" in rc)

# drawn signature saved
g4, log4 = FakeGraph(), FakeLog()
png = b"\x89PNG\r\n\x1a\n" + b"0" * 50
submission(g4, "QTR-20270201-12", sig={"method": "drawn", "png": base64.b64encode(png).decode()})
quiet(Q.intake, g4, log4, lambda y: Q.active_permits(PERMITS, y), {"test_mode": True}, [])
check("drawn signature saved", (Q.RETURNS, "2026", "Q4", "QTR-20270201-12", "QTR-20270201-12 signature.png") in g4.files)

# ── reminders ──
def run_rem(day, log, state, settings=None):
    g = FakeGraph()
    alerts = []
    quiet(Q.reminders, g, PERMITS, log, state, settings or {"test_mode": True}, alerts, date.fromisoformat(day))
    return g, alerts

state, logr = {}, FakeLog([dict(log.find("QTR-20270201-07"))])
g, _ = run_rem("2027-01-31", logr, state)
check("nothing on the due date", not g.mail)
g, _ = run_rem("2027-02-01", logr, state)
check("reminder 1 only to the license that hasn't filed", len(g.mail) == 1 and "sam@example.com" in g.mail[0][2]
      and g.mail[0][1].startswith("[TEST] Reminder:"))
check("no reminders for 2026 Q1-Q3 (before reminders start)", "3rd quarter" not in g.mail[0][1])
g, _ = run_rem("2027-02-02", logr, state)
check("reminder 1 isn't sent twice", not g.mail)
g, _ = run_rem("2027-02-15", logr, state)
check("reminder 2 at 15 days", len(g.mail) == 1 and "Second reminder" in g.mail[0][1])
g, _ = run_rem("2027-03-02", logr, state)
check("final notice at 30 days mentions the attorney", len(g.mail) == 1 and "Final notice" in g.mail[0][1]
      and "attorney" in g.mail[0][2])
g, _ = run_rem("2027-03-16", logr, state)
check("nothing between 30 and 45 days", not g.mail and not g.drafts)
g, alerts = run_rem("2027-03-17", logr, state)
check("attorney request drafted at 45 days (test: to the Clerk, not sent)", len(g.drafts) == 1 and not g.mail
      and g.drafts[0][0] == Q.TEST_TO and not g.drafts[0][1] and "gharrold@hsdlaw.net" in g.drafts[0][3]
      and "gjh.sec@hsdlaw.net" in g.drafts[0][3])
check("Clerk told it's in Drafts", any(a[0] == "Attorney request" and "Drafts" in a[2] for a in alerts))
g, _ = run_rem("2027-03-18", logr, state)
check("drafted once", not g.drafts)

state_live = {}
for d in ("2027-02-01", "2027-02-15", "2027-03-02"):
    run_rem(d, logr, state_live, {"test_mode": False})
g, _ = run_rem("2027-03-17", logr, state_live, {"test_mode": False})
check("live: attorney draft to Greg with cc", g.drafts and g.drafts[0][0] == "gharrold@hsdlaw.net"
      and g.drafts[0][1] == ("gjh.sec@hsdlaw.net",) and "Hi Greg" in g.drafts[0][3])

# a permit found late catches up one step at a time, a week apart
state2 = {}
g, _ = run_rem("2027-03-10", logr, state2)
check("late start sends reminder 1 first", len(g.mail) == 1 and g.mail[0][1].startswith("[TEST] Reminder:"))
g, _ = run_rem("2027-03-12", logr, state2)
check("then waits a week", not g.mail)
g, _ = run_rem("2027-03-17", logr, state2)
check("then reminder 2", len(g.mail) == 1 and "Second reminder" in g.mail[0][1])

# a paper return or a stop note ends the reminders
state3, logp = {}, FakeLog()
check("paper return logged", Q.apply_note(logp, state3, {"kind": "paper", "tax_year": "2026", "quarter": "4",
      "license_number": "WIN2027-02-26", "received": "2027-02-01"}).startswith("Paper return logged as QTR-20270201-"))
check("paper return needs a quarter", "nothing changed" in Q.apply_note(logp, state3, {"kind": "paper", "tax_year": "2026"}))
Q.apply_note(logp, state3, {"kind": "stop_reminders", "license_quarter": "WIN2027012026Q4"})
check("stop key format", "WIN2027012026Q4" not in state3)
Q.apply_note(logp, state3, {"kind": "stop_reminders", "permit_quarter": "WIN20270126|2026Q4", "note": "sold"})
g, _ = run_rem("2027-02-01", logp, state3)
check("paper return and stop note: no reminders", not g.mail)
Q.apply_note(logp, state3, {"kind": "resume_reminders", "license_quarter": "WIN20270126|2026Q4"})
g, _ = run_rem("2027-02-01", logp, state3)
check("resume sends again", len(g.mail) == 1 and "pat@example.com" in g.mail[0][2])

# no email on file
permits_noemail = [dict(PERMITS[1], owner_email="")]
g = FakeGraph(); st = {}; al = []
quiet(Q.reminders, g, permits_noemail, FakeLog(), st, {"test_mode": True}, al, date(2027, 2, 1))
check("no email: Clerk told once", not g.mail and any(a[0] == "No email" for a in al))

# reminders_from setting
g = FakeGraph(); al = []
quiet(Q.reminders, g, PERMITS, FakeLog(), {}, {"test_mode": True, "reminders_from": "2027-05-01"}, al, date(2027, 2, 1))
check("reminders_from setting holds them back", not g.mail)

# ── notes on returns ──
lg = FakeLog([{"return_id": "QTR-20270201-07", "status": "Filed", "notes": ""}])
check("paid", Q.apply_note(lg, {}, {"kind": "paid", "return_id": "QTR-20270201-07", "date": "2027-02-05",
                                     "payment_note": "check 1042"}) == "Marked paid." and lg.rows[0]["paid"] == "2027-02-05")
check("unknown return", Q.apply_note(lg, {}, {"kind": "note", "return_id": "QTR-20270201-99", "note": "x"}).startswith("No such"))

# ── Hub view ──
gv = FakeGraph()
Q.write_view(gv, lg, PERMITS, {"WIN20270226|2026Q4": {"r1": "2027-02-01 09:00"}}, {"test_mode": True}, [],
             date(2027, 2, 2))
view = json.loads(gv.files[(Q.VIEW_FILE,)]["data"])
qs = {p["license_number"]: p for p in view["licenses"] if p["year"] == 2026}
check("view: two issued licenses for 2026 (old and new register column)", len(qs) == 2)
check("view: reminder step shown, no amounts", qs["WIN2027-02-26"]["quarters"][3]["status"] == "Reminder 1 sent"
      and "line7" not in json.dumps(view) and "413" not in json.dumps(view))
check("view: test mode flag", view["test_mode"] is True)

# ── settings default ──
check("no settings file = test mode on", Q.load_settings(FakeGraph())["test_mode"] is True)
gs = FakeGraph(); gs.put((Q.SETTINGS_FILE,), b'{"test_mode": false}')
check("settings can turn it off", Q.load_settings(gs)["test_mode"] is False)

# ── a whole run (main) with the fakes ──
gm = FakeGraph()
gm.ensure_base = lambda: None
gm.permit_rows = lambda: PERMITS
submission(gm, "QTR-20270201-21")
gm.put((Q.NOTES, "note-paid-1798800000000.json"), b'{"kind": "paid", "return_id": "QTR-20270101-01"}')
real_graph, real_log = Q.Graph, Q.Log
Q.Graph, Q.Log = (lambda: gm), (lambda g: FakeLog())
try:
    _, out = quiet(Q.main)
finally:
    Q.Graph, Q.Log = real_graph, real_log
check("main: ran every step", "failed" not in out and out.strip().endswith("Done"))
check("main: wrote settings, state and view", all((n,) in gm.files for n in (Q.SETTINGS_FILE, Q.STATE_FILE, Q.VIEW_FILE)))
check("main: Clerk email listed the new return", any(m[1].startswith("Short Term Rental tax returns:") and m[0] == Q.ALERT_TO
                                                     for m in gm.mail))
check("main: test mode on, all mail to the Clerk", all(m[0] == Q.TEST_TO for m in gm.mail))
check("main: note filed", (Q.NOTES, Q.NOTES_DONE, "note-paid-1798800000000.json") in gm.files)

# folder links open the library's folder view (Luke, Jan 1 2027: the plain folder address wouldn't open)
_fl = Q.folder_view_link("https://x.sharepoint.com/sites/RecordsArchive/Shared%20Documents/Internal%20Only/A%20B/QTR-1")
check("folder link is the folder view", _fl == "https://x.sharepoint.com/sites/RecordsArchive/Shared%20Documents/Forms/AllItems.aspx"
      "?id=%2Fsites%2FRecordsArchive%2FShared%20Documents%2FInternal%20Only%2FA%20B%2FQTR-1")
check("folder link left alone when it isn't a site address", Q.folder_view_link("") == "" and Q.folder_view_link("(dry run)") == "(dry run)")

# ── paper return scans (Jan 2, 2027) ─────────────────────────────────
class ScanGraph(FakeGraph):
    def delete(self, item_id):
        self.files.pop(self.by_id(item_id), None)
        return True
gs = ScanGraph(); ls = FakeLog()
gs.put((Q.NOTES, "paper-WIN2027-01-26-2026Q4-1798880000000.pdf"), pdf())
r = Q.apply_note(ls, {}, {"kind": "paper", "tax_year": "2026", "quarter": "4", "license_number": "WIN2027-01-26", "received": "2027-01-10",
                          "scan": "paper-WIN2027-01-26-2026Q4-1798880000000.pdf", "scan_key": "WIN2027-01-26-2026Q4"}, gs)
row = ls.rows[0]
rid = row["return_id"]
check("paper return with a scan: logged, scan in the return's folder", "The scan is in its folder" in r
      and (Q.RETURNS, "2026", "Q4", rid, f"{rid} paper return.pdf") in gs.files and row["folder_link"])
check("paper return with a scan: removed from Hub notes", not any(k[0] == Q.NOTES for k in gs.files))
gs.put((Q.NOTES, "paper-" + rid + "-1798880000001.jpg"), b"\xff\xd8\xff" + b"x" * 50)
r = Q.apply_note(ls, {}, {"kind": "scan", "return_id": rid, "scan": "paper-" + rid + "-1798880000001.jpg", "scan_key": rid}, gs)
check("scan added to a paper return later", r.startswith("Scan added") and "Paper return scan added" in row["notes"]
      and any(k[-1].startswith(f"{rid} paper return") and k[-1].endswith(".jpg") for k in gs.files))
gs.put((Q.NOTES, "paper-" + rid + "-1798880000002.pdf"), b"not a pdf")
r = Q.apply_note(ls, {}, {"kind": "scan", "return_id": rid, "scan": "paper-" + rid + "-1798880000002.pdf", "scan_key": rid}, gs)
check("a fake PDF isn't saved", "isn't a real PDF" in r and "Nothing changed" in r)
r = Q.apply_note(ls, {}, {"kind": "paper", "tax_year": "2026", "quarter": "4", "license_number": "WIN2027-02-26", "received": "2027-01-10",
                          "scan": "paper-WIN2027-02-26-2026Q4-1.pdf", "scan_key": "WIN2027-02-26-2026Q4"}, gs)
check("paper return whose scan didn't arrive is still logged", "Paper return logged" in r and "didn't arrive" in r)
check("scans and pieces are skipped by the notes loop", Q.paper_scan.is_hub_file("paper-x12-1.pdf") and Q.paper_scan.is_hub_file("paper-x12-1.pdf.p1of2")
      and not Q.paper_scan.is_hub_file("note-x12-1.json"))

print("\n" + ("All passed" if not fails else f"{fails} failed"))
sys.exit(1 if fails else 0)
