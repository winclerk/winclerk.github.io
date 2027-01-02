"""Public records requests (records_requests.py), Dec 24, 2026.
Runs every step against a pretend SharePoint, log and mailbox with made-up requests: website intake,
received emails (test mode and real), business days and holidays, the day-3 email and its confirm-page
answers, more time, complete (uploaded pieces, SharePoint files, big sets split into emails), deny,
withdraw, requests logged in the Hub, overdue reminders, ratings, the Hub's view file and copying the
Microsoft Form's log. Nothing touches SharePoint or Outlook.
Run from the repo: python3 tools/test_records_requests.py"""
import re
import contextlib, hashlib, io, json, os, sys
from datetime import date
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO); os.chdir(REPO)
sys.dont_write_bytecode = True
import records_requests as R

fails = 0
def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name); fails += (not cond)

def no_net(*a, **k): raise AssertionError("network call in test")
if R.requests:
    for m in ("get", "post", "patch", "put", "delete", "request"): setattr(R.requests, m, no_net)

# ── a pretend SharePoint and mailbox ─────────────────────────────────
class FakeGraph:
    def __init__(self):
        self.files, self.mail, self.n, self.other = {}, [], 0, {}
    def _id(self):
        self.n += 1; return f"ID{self.n:030d}"
    def put(self, parts, data, created="2026-12-24T16:00:00Z"):
        it = {"id": self._id(), "name": parts[-1], "file": {}, "data": data, "createdDateTime": created,
              "webUrl": "https://example.sharepoint.com/" + "/".join(parts)}
        self.files[tuple(parts)] = it; return it
    def item(self, *parts):
        it = self.files.get(tuple(parts)); return dict(it) if it else None
    def children(self, *parts):
        return [dict(v) for k, v in self.files.items() if k[:-1] == tuple(parts)]
    def download(self, item_id, drive=R.DRIVE_ID):
        if drive != R.DRIVE_ID: return self.other[(drive, item_id)]["data"]
        for v in self.files.values():
            if v["id"] == item_id: return v["data"]
        raise KeyError(item_id)
    def item_info(self, drive, item_id):
        it = self.other.get((drive, item_id)); return {"id": item_id, "name": it["name"], "size": len(it["data"]), "file": {}} if it else None
    def upload(self, parts, data, ctype, rename=False):
        k = tuple(parts)
        if rename and k in self.files:
            stem, _, ext = parts[-1].rpartition("."); k = tuple(parts[:-1]) + (f"{stem} 1.{ext}",)
        return self.put(list(k), data)
    def ensure_folder(self, *parts): pass
    def move(self, item_id, *folder):
        for k, v in list(self.files.items()):
            if v["id"] == item_id:
                del self.files[k]; self.files[tuple(folder) + (k[-1],)] = v; return True
    def delete(self, item_id):
        for k, v in list(self.files.items()):
            if v["id"] == item_id: del self.files[k]
        return True
    def send_mail(self, to, subject, html, attachments=()):
        self.mail.append({"to": to, "subject": subject, "html": html, "files": [n for n, _, _ in attachments],
                          "bytes": sum(len(d) for _, d, _ in attachments)}); return True

class FakeRegister(R.Register):
    def __init__(self, g, rows=None):
        self.g, self.headers, self.rows, self.writes = g, list(R.COLUMNS), list(rows or []), []
    def add_row(self, values): self.rows.insert(0, dict(values))
    def write(self, row, updates): row.update(updates); self.writes.append((row.get("request_id"), dict(updates))); return True

CAL = R.Calendar(closed={date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18)})
def at(stamp): os.environ["RECORDS_NOW"] = stamp
def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a)

FIELDS = {"contact_name": "Pat Example", "contact_method": "Email", "email": "pat@example.com",
          "record_types": ["Meeting minutes", "Other"], "record_other": "Road plans",
          "date_start": "2026-10-01", "date_end": "2026-10-31", "departments": ["Clerk"],
          "delivery": ["Digital (PDF), emailed"], "additional_info": "The October regular meeting.\nAll pages.",
          "fee_ack": True}
def web(g, rid="RR-20261224-AB2C", fields=None, created="2026-12-24T16:00:00Z", name=None):
    p = {"request_id": rid, "submitted": "2026-12-24 10:00", "fields": fields or dict(FIELDS)}
    g.put([R.INCOMING, name or rid + ".json"], json.dumps(p).encode(), created)

# ── business days ────────────────────────────────────────────────────
check("day 1 after Thursday Dec 24 skips Christmas and the weekend", CAL.day_n("2026-12-24", 1) == date(2026, 12, 28))
check("day 3 is Wednesday Dec 30", CAL.day_n("2026-12-24", 3) == date(2026, 12, 30))
check("day 10 skips New Year's Day", CAL.day_n("2026-12-24", 10) == date(2027, 1, 11))
check("Monday request: day 3 is Thursday", CAL.day_n("2027-01-04", 3) == date(2027, 1, 7))
check("Friday request: day 3 is Wednesday", CAL.day_n("2027-01-08", 3) == date(2027, 1, 13))
check("MLK Day is skipped", CAL.day_n("2027-01-15", 1) == date(2027, 1, 19))
check("count on the day it came is 0", CAL.count("2026-12-24", "2026-12-24") == 0)
check("count on Dec 30 is 3", CAL.count("2026-12-24", "2026-12-30") == 3)
real = R.Calendar(closed=R.closed_days([2026, 2027]))
check("real holidays include Christmas 2026 and Juneteenth 2027", date(2026, 12, 25) in real.closed and date(2027, 6, 18) in real.closed)

# ── website intake and the received email (test mode) ────────────────
at("2026-12-24 10:05")
g = FakeGraph(); reg = FakeRegister(g); alerts, results = [], []
web(g)
quiet(R.intake, g, reg, CAL, alerts)
row = reg.find("RR-20261224-AB2C")
check("intake: added to the log", row is not None and row["status"] == "Received" and row["source"] == "Online")
check("intake: Other type keeps its words", row and row["record_types"] == "Meeting minutes; Other: Road plans")
check("intake: received date from SharePoint (Chicago)", row and row["received"] == "2026-12-24")
check("intake: day 3 date stored", row and row["check_day"] == "2026-12-30")
check("intake: file moved to Processed", (R.INCOMING, R.PROCESSED, "RR-20261224-AB2C.json") in g.files)
check("intake: Clerk alert for the new request", alerts == [("New request", "RR-20261224-AB2C", "")])
settings = {"test_mode": True}
quiet(R.confirmations, g, reg, settings, alerts)
m = g.mail[-1] if g.mail else {}
check("test mode: received email goes to the Clerk, not the requester", m.get("to") == R.TEST_TO and m["subject"].startswith("[Test] "))
check("test mode: says who it would have gone to", "pat@example.com" in m.get("html", "") and "Test mode" in m.get("html", ""))
check("received email: 3 to 5 business days and the reference number", "3 to 5 business days" in m.get("html", "") and "RR-20261224-AB2C" in m.get("html", ""))
check("received email: additional info shown with its line break", "The October regular meeting.<br>All pages." in m.get("html", ""))
check("received email: stamped as a test", row["confirmation_sent"].startswith("Test "))
n = len(g.mail); quiet(R.confirmations, g, reg, settings, alerts)
check("received email: not sent twice", len(g.mail) == n)

# real mode
g2 = FakeGraph(); reg2 = FakeRegister(g2); web(g2, "RR-20261224-ZZ9Q"); quiet(R.intake, g2, reg2, CAL, [])
quiet(R.confirmations, g2, reg2, {"test_mode": False}, [])
check("test mode off: received email goes to the requester", g2.mail and g2.mail[0]["to"] == "pat@example.com" and not g2.mail[0]["subject"].startswith("[Test]"))
check("received email: printed-copy fee line only for printed copies", "0.25 a page" not in g2.mail[0]["html"])

# rejected and duplicate requests
g3 = FakeGraph(); reg3 = FakeRegister(g3); al3 = []
bad = dict(FIELDS, record_types=[]); web(g3, "RR-20261224-BAD1", bad)
quiet(R.intake, g3, reg3, CAL, al3)
check("intake: no record type is rejected", not reg3.rows and (R.INCOMING, R.REJECTED, "RR-20261224-BAD1.json") in g3.files)
check("intake: Clerk told why", al3 and "no type of record chosen" in al3[0][2])
web(g3, "RR-20261224-SPAM", dict(FIELDS, website="http://spam")); quiet(R.intake, g3, reg3, CAL, al3)
check("intake: spam box filled in is rejected", not reg3.find("RR-20261224-SPAM"))
web(g3, "RR-20261224-NODT", dict(FIELDS, date_start="", date_end="", not_date_specific=True)); quiet(R.intake, g3, reg3, CAL, al3)
check("intake: not date-specific with details is accepted", reg3.find("RR-20261224-NODT") is not None)
web(g3, "RR-20261224-NOD2", dict(FIELDS, date_start="", date_end="", not_date_specific=True, additional_info="")); quiet(R.intake, g3, reg3, CAL, al3)
check("intake: not date-specific with no details is rejected", reg3.find("RR-20261224-NOD2") is None)
anon = {"contact_method": "None", "record_types": ["Financial reports"], "date_start": "2026-01-01", "date_end": "2026-06-30",
        "departments": ["Treasurer"], "delivery": ["View in person"], "fee_ack": True}
web(g3, "RR-20261224-ANON", anon); quiet(R.intake, g3, reg3, CAL, al3)
check("intake: anonymous request accepted (19.35(1)(i))", reg3.find("RR-20261224-ANON") is not None)
quiet(R.confirmations, g3, reg3, {"test_mode": True}, al3)
check("anonymous: nothing emailed, log says no email address", reg3.find("RR-20261224-ANON")["confirmation_sent"] == "No email address" and len(g3.mail) == 1)
web(g, "RR-20261224-AB2C"); quiet(R.intake, g, reg, CAL, alerts)
check("intake: the same request twice is rejected", sum(1 for r in reg.rows if r["request_id"] == "RR-20261224-AB2C") == 1)

# ── day 3 ────────────────────────────────────────────────────────────
at("2026-12-30 08:30"); n = len(g.mail); quiet(R.day3_checks, g, reg, CAL, [])
check("day 3: nothing before 9 AM", len(g.mail) == n)
at("2026-12-30 09:15"); quiet(R.day3_checks, g, reg, CAL, [])
m = g.mail[-1]
check("day 3: email to the Clerk", m["to"] == R.ALERT_TO and "need more time" in m["subject"])
code = row["check_code"]
check("day 3: a code is made and both buttons carry it", R.CODE_RE.match(code) and m["html"].count(code) == 2)
check("day 3: Yes link proposes business day 10 (Jan 11)", "d=2027-01-11" in m["html"] and "a=yes" in m["html"] and "a=no" in m["html"])
check("day 3: stamped, not sent twice", row["check_sent"] and (quiet(R.day3_checks, g, reg, CAL, []) or True) and len(g.mail) == n + 1)

# confirm page answers (Make saves choice-...json)
def note(g, rid, body, prefix="note", t="1798200000000"):
    g.put([R.NOTES, f"{prefix}-{rid}-{t}.json"], json.dumps(body).encode())
def run_notes(g, reg, settings=None, parts=None):
    results = []; al = []
    quiet(R.process_notes, g, reg, CAL, settings or {"test_mode": True}, al, results)
    return results, al
note(g, "RR-20261224-AB2C", {"kind": "choice", "request_id": "RR-20261224-AB2C", "choice": "more_time", "code": "X" * 24, "new_date": ""}, "choice")
res, _ = run_notes(g, reg)
check("confirm page: wrong code refused", res and res[0]["result"] == "refused: the code doesn't match" and row["status"] == "Received")
check("confirm page: the note is filed with its result", any(k[:2] == (R.NOTES, R.NOTES_DONE) for k in g.files))
n = len(g.mail)
note(g, "RR-20261224-AB2C", {"kind": "choice", "request_id": "RR-20261224-AB2C", "choice": "more_time", "code": code, "new_date": ""}, "choice", "1798200000001")
res, _ = run_notes(g, reg)
check("Yes: status More time, promised business day 10", row["status"] == "More time" and row["promised_by"] == "2027-01-11")
m = g.mail[-1]
check("Yes: delay email (test mode, to the Clerk) with the date", len(g.mail) == n + 1 and m["to"] == R.TEST_TO
      and "taking a little longer than usual" in m["html"] and "January 11, 2027" in m["html"])
check("Yes: logged", row["more_time"].startswith("Yes (") and row["delay_sent"].startswith("Test "))
note(g, "RR-20261224-AB2C", {"kind": "choice", "request_id": "RR-20261224-AB2C", "choice": "no_more_time", "code": code}, "choice", "1798200000002")
res, _ = run_notes(g, reg)
check("second answer: not changed", res[0]["result"].startswith("not changed: already answered") and len(g.mail) == n + 1)

# No, and a picked date, from the Hub
g4 = FakeGraph(); reg4 = FakeRegister(g4); web(g4, "RR-20261224-NO01"); quiet(R.intake, g4, reg4, CAL, [])
note(g4, "RR-20261224-NO01", {"kind": "choice", "request_id": "RR-20261224-NO01", "choice": "no_more_time"})
res, _ = run_notes(g4, reg4)
check("No from the Hub: recorded, nothing sent", reg4.rows[0]["more_time"].startswith("No (") and not g4.mail and reg4.rows[0]["status"] == "Received")
web(g4, "RR-20261224-DT01"); quiet(R.intake, g4, reg4, CAL, [])
note(g4, "RR-20261224-DT01", {"kind": "choice", "request_id": "RR-20261224-DT01", "choice": "more_time", "new_date": "2027-01-20"})
res, _ = run_notes(g4, reg4)
note(g4, "RR-20261224-DT01", {"kind": "choice", "request_id": "RR-20261224-DT01", "choice": "more_time", "new_date": "2027-01-15"}, t="1798200000099")
res2, _ = run_notes(g4, reg4)
check("Hub: a second date must be later", res2[0]["result"].startswith("refused: pick a date after"))
note(g4, "RR-20261224-DT01", {"kind": "choice", "request_id": "RR-20261224-DT01", "choice": "more_time", "new_date": "2027-02-01"}, t="1798200000100")
res2, _ = run_notes(g4, reg4)
check("Hub: a later date sends a second update", reg4.find("RR-20261224-DT01")["promised_by"] == "2027-02-01" and "February 1, 2027" in g4.mail[-1]["html"])
check("Yes with a picked date", len(g4.mail) == 2 and "January 20, 2027" in g4.mail[0]["html"])

# ── complete ─────────────────────────────────────────────────────────
at("2027-01-04 11:00")
pdf = b"%PDF-1.4 " + b"x" * 1_500_000
pieces = [pdf[i:i + 700_000] for i in range(0, len(pdf), 700_000)]
names = [f"upload-RR-20261224-AB2C-1799000000000-1-{i + 1}.part" for i in range(len(pieces))]
for nm, chunk in zip(names[:-1], pieces[:-1]): g.put([R.UPLOADS, nm], chunk)
comp = {"kind": "complete", "request_id": "RR-20261224-AB2C", "delivery": "Emailed", "message": "Here are the October minutes.",
        "fee": "", "files": [{"name": "Minutes_RTBM_20261012.pdf", "size": len(pdf), "sha256": hashlib.sha256(pdf).hexdigest(), "parts": names}]}
note(g, "RR-20261224-AB2C", comp, t="1799000000100")
res, _ = run_notes(g, reg)
check("complete: waits while a piece is missing (note kept)", not res and row["status"] == "More time"
      and (R.NOTES, "note-RR-20261224-AB2C-1799000000100.json") in g.files)
g.put([R.UPLOADS, names[-1]], pieces[-1])
n = len(g.mail); res, _ = run_notes(g, reg)
check("complete: done", res and res[0]["result"].startswith("done: completed, emailed") and row["status"] == "Completed")
m = g.mail[-1]
check("complete: one email with the joined file", len(g.mail) == n + 1 and m["files"] == ["Minutes_RTBM_20261012.pdf"] and m["bytes"] == len(pdf))
check("complete: message and rating links in the email", "Here are the October minutes." in m["html"] and "a=rate" in m["html"] and row["rate_code"] in m["html"])
check("complete: copy saved in Request files", (R.FILES, "2026", "RR-20261224-AB2C", "Minutes_RTBM_20261012.pdf") in g.files)
check("complete: pieces deleted", not any(k[0] == R.UPLOADS for k in g.files))
check("complete: log says what was sent", "Minutes_RTBM_20261012.pdf" in row["files_sent"] and row["how_completed"].startswith("Emailed"))
note(g, "RR-20261224-AB2C", dict(comp, files=[]), t="1799000000200"); res, _ = run_notes(g, reg)
check("complete twice: not changed", res[0]["result"].startswith("not changed: the request is already completed"))

# rating from the page
note(g, "RR-20261224-AB2C", {"kind": "choice", "request_id": "RR-20261224-AB2C", "choice": "rate", "rating": "5", "code": row["rate_code"]}, "choice", "1799000000300")
res, _ = run_notes(g, reg)
check("rating saved", row["satisfaction"] == "5")
note(g, "RR-20261224-AB2C", {"kind": "choice", "request_id": "RR-20261224-AB2C", "choice": "rate", "rating": "1", "code": "Y" * 24}, "choice", "1799000000301")
res, _ = run_notes(g, reg)
check("rating with the wrong code refused", row["satisfaction"] == "5" and res[0]["result"].startswith("refused"))

# a big set from SharePoint, split into two emails
g5 = FakeGraph(); reg5 = FakeRegister(g5); web(g5, "RR-20261224-BIG1"); quiet(R.intake, g5, reg5, CAL, [])
drive = "b!" + "A" * 40
for i in range(3):
    g5.other[(drive, f"ITEM{i:026d}")] = {"name": f"Report_{i}.pdf", "data": b"%PDF" + b"y" * 9_000_000}
note(g5, "RR-20261224-BIG1", {"kind": "complete", "request_id": "RR-20261224-BIG1", "delivery": "Emailed",
     "files": [{"name": f"Report_{i}.pdf", "drive": drive, "item": f"ITEM{i:026d}"} for i in range(3)]})
res, _ = run_notes(g5, reg5, {"test_mode": False})
check("big set: split into 2 emails", len(g5.mail) == 2 and g5.mail[0]["files"] == ["Report_0.pdf", "Report_1.pdf"]
      and "part 1 of 2" in g5.mail[0]["subject"] and "part 2 of 2" in g5.mail[1]["subject"])
check("big set: rating only in the last email", "a=rate" not in g5.mail[0]["html"] and "a=rate" in g5.mail[1]["html"])
g5.other[(drive, "HUGE" + "0" * 22)] = {"name": "Huge.pdf", "data": b"z" * 21_000_000}
web(g5, "RR-20261224-BIG2"); quiet(R.intake, g5, reg5, CAL, [])
note(g5, "RR-20261224-BIG2", {"kind": "complete", "request_id": "RR-20261224-BIG2", "delivery": "Emailed",
     "files": [{"name": "Huge.pdf", "drive": drive, "item": "HUGE" + "0" * 22}]}, t="1799000000500")
res, _ = run_notes(g5, reg5)
check("one file over 20 MB is refused", res[0]["result"].startswith("refused: Huge.pdf is over 20 MB"))

# other deliveries
g6 = FakeGraph(); reg6 = FakeRegister(g6); web(g6, "RR-20261224-PU01"); quiet(R.intake, g6, reg6, CAL, [])
note(g6, "RR-20261224-PU01", {"kind": "complete", "request_id": "RR-20261224-PU01", "delivery": "Pickup", "fee": "3.25"})
res, _ = run_notes(g6, reg6)
check("pickup: ready email with the fee", "ready for pickup" in g6.mail[-1]["html"] and "$3.25" in g6.mail[-1]["html"] and reg6.rows[0]["fee"] == "3.25")
web(g6, "RR-20261224-AN02", anon); quiet(R.intake, g6, reg6, CAL, [])
note(g6, "RR-20261224-AN02", {"kind": "complete", "request_id": "RR-20261224-AN02", "delivery": "Emailed",
     "files": [{"name": "Report_0.pdf", "drive": drive, "item": "ITEM" + "0" * 26}]}, t="1799000000600")
res, _ = run_notes(g6, reg6)
check("emailed with no email address is refused", res[0]["result"].startswith("refused: there's no email address"))
note(g6, "RR-20261224-AN02", {"kind": "complete", "request_id": "RR-20261224-AN02", "delivery": "In person"}, t="1799000000601")
res, _ = run_notes(g6, reg6)
check("shown in person: completed, nothing sent", reg6.find("RR-20261224-AN02")["status"] == "Completed" and len(g6.mail) == 1)
note(g6, "RR-20261224-AN02", {"kind": "complete", "request_id": "RR-20261224-AN02", "delivery": "Pickup", "fee": "abc"}, t="1799000000602")
res, _ = run_notes(g6, reg6)
check("bad fee refused (already completed first)", res[0]["result"].startswith("not changed"))

# ── deny, withdraw, notes ────────────────────────────────────────────
g7 = FakeGraph(); reg7 = FakeRegister(g7); web(g7, "RR-20261224-DN01"); quiet(R.intake, g7, reg7, CAL, [])
note(g7, "RR-20261224-DN01", {"kind": "deny", "request_id": "RR-20261224-DN01", "basis": "short"})
res, _ = run_notes(g7, reg7)
check("deny: a basis is required", res[0]["result"].startswith("refused: give the legal basis"))
note(g7, "RR-20261224-DN01", {"kind": "deny", "request_id": "RR-20261224-DN01", "partial": False,
     "basis": "Wis. Stat. 19.36(10)(b): records of a current employee's discipline."}, t="1798200000009")
res, _ = run_notes(g7, reg7)
r7 = reg7.find("RR-20261224-DN01"); m = g7.mail[-1]
check("deny: status Denied, basis kept", r7["status"] == "Denied" and "19.36(10)(b)" in r7["denial_basis"])
check("deny: email names mandamus, 19.37 and the Attorney General", "mandamus" in m["html"] and "19.37(1)(a)" in m["html"] and "doj.wi.gov" in m["html"])
web(g7, "RR-20261224-WD01"); quiet(R.intake, g7, reg7, CAL, [])
note(g7, "RR-20261224-WD01", {"kind": "note", "request_id": "RR-20261224-WD01", "text": "Called; they may not need it."}, t="1798200000010")
note(g7, "RR-20261224-WD01", {"kind": "withdraw", "request_id": "RR-20261224-WD01", "reason": "No longer needed"}, t="1798200000011")
n = len(g7.mail); res, _ = run_notes(g7, reg7)
r = reg7.find("RR-20261224-WD01")
check("note added, then withdrawn with nothing sent", "they may not need it" in r["notes"] and r["status"] == "Withdrawn" and len(g7.mail) == n)

# ── logged in the Hub ────────────────────────────────────────────────
at("2027-01-04 10:00")
g8 = FakeGraph(); reg8 = FakeRegister(g8)
note(g8, "RR-20270104-PAP1", {"kind": "log", "request_id": "RR-20270104-PAP1", "source": "Paper", "received": "2027-01-04",
     "send_confirmation": False, "fields": {"contact_name": "Sam Sample", "contact_method": "Mail",
     "mailing_address": "1 Main St\nWinchester, WI 54557", "record_types": ["Tax roll and assessments"],
     "date_start": "2026-01-01", "date_end": "2026-12-31", "delivery": ["Printed copy, mailed"]}})
note(g8, "RR-20270104-EM01", {"kind": "log", "request_id": "RR-20270104-EM01", "source": "Email", "received": "2027-01-04",
     "send_confirmation": True, "fields": dict(FIELDS, fee_ack=False)}, t="1798200000020")
note(g8, "RR-20270104-BAD9", {"kind": "log", "request_id": "RR-20270104-BAD9", "source": "Online", "received": "2027-01-04",
     "fields": dict(FIELDS)}, t="1798200000021")
res, _ = run_notes(g8, reg8)
p = reg8.find("RR-20270104-PAP1"); e = reg8.find("RR-20270104-EM01")
check("Hub log: paper request added without a department or fee box", p and p["source"] == "Paper" and p["fee_ack"] == "Paper form")
check("Hub log: no received email when unchecked", p and p["confirmation_sent"].startswith("Not sent"))
check("Hub log: 'Online' isn't a Hub source", res[-1]["result"].startswith("refused: choose how the request came in"))
quiet(R.confirmations, g8, reg8, {"test_mode": True}, [])
check("Hub log: received email when checked", e and e["confirmation_sent"].startswith("Test ") and len(g8.mail) == 1)

# ── paper request scan (Jan 2, 2027) ─────────────────────────────────
import hashlib as _h
g10 = FakeGraph(); reg10 = FakeRegister(g10)
scan = b"%PDF-1.4 paper request scan"
g10.put([R.UPLOADS, "upload-RR-20270104-11-1798200000100-1-1.part"], scan[:10])
g10.put([R.UPLOADS, "upload-RR-20270104-11-1798200000100-1-2.part"], scan[10:])
note(g10, "RR-20270104-11", {"kind": "log", "request_id": "RR-20270104-11", "source": "Paper", "received": "2027-01-04",
     "send_confirmation": False, "fields": {"contact_name": "Sam Sample", "contact_method": "None", "record_types": ["Tax roll and assessments"],
     "date_start": "2026-01-01", "date_end": "2026-12-31", "delivery": ["Printed copy, mailed"]},
     "scan_files": [{"name": "request.pdf", "size": len(scan), "sha256": _h.sha256(scan).hexdigest(),
                     "parts": ["upload-RR-20270104-11-1798200000100-1-1.part", "upload-RR-20270104-11-1798200000100-1-2.part"]}]}, t="1798200000101")
res, _ = run_notes(g10, reg10)
r10 = reg10.find("RR-20270104-11")
saved = g10.files.get((R.FILES, "2027", "RR-20270104-11", "Paper request - request.pdf"))
check("Hub log with a scan: request logged and the scan kept in Request files", r10 and saved and saved["data"] == scan)
check("Hub log with a scan: the pieces are removed", not any(k[0] == R.UPLOADS for k in g10.files))
check("Hub log with a scan: result and note say so", "scan saved" in res[-1]["result"] and "Scan of the paper request" in r10["notes"])
g11 = FakeGraph(); reg11 = FakeRegister(g11)
note(g11, "RR-20270104-12", {"kind": "log", "request_id": "RR-20270104-12", "source": "Mail", "received": "2027-01-04",
     "send_confirmation": False, "fields": {"contact_name": "", "contact_method": "None", "record_types": ["Tax roll and assessments"],
     "date_start": "2026-01-01", "date_end": "2026-12-31", "delivery": ["Printed copy, mailed"]},
     "scan_files": [{"name": "r.pdf", "size": 5, "parts": ["upload-RR-20270104-12-1-1-1.part"]}]}, t="1798200000102")
res, _ = run_notes(g11, reg11)
check("Hub log: a scan whose pieces haven't arrived waits for the next run", not res and reg11.find("RR-20270104-12") is None)

# ── overdue ──────────────────────────────────────────────────────────
at("2027-01-20 09:00"); al = []
quiet(R.overdue, g8, reg8, CAL, al)
check("overdue: open requests past business day 10 go to the Clerk once", {a[1] for a in al} == {"RR-20270104-PAP1", "RR-20270104-EM01"})
al2 = []; quiet(R.overdue, g8, reg8, CAL, al2)
check("overdue: not repeated", not al2)

# ── the Clerk's email, the Hub's view and settings ───────────────────
g9 = FakeGraph(); reg9 = FakeRegister(g9); at("2026-12-28 10:00"); web(g9, "RR-20261228-VW01", created="2026-12-28T16:00:00Z")
al9 = []; quiet(R.intake, g9, reg9, CAL, al9); quiet(R.clerk_email, g9, reg9, al9, {"test_mode": True})
check("clerk email: new request with its details and the test-mode note", g9.mail and g9.mail[0]["to"] == R.ALERT_TO
      and "pat@example.com" in g9.mail[0]["html"] and "Test mode is on" in g9.mail[0]["html"])
at("2026-12-30 10:00"); quiet(R.write_view, g9, reg9, CAL, {"test_mode": True}, [{"request_id": "x", "result": "done"}])
v = json.loads(g9.files[(R.VIEW_FILE,)]["data"])
r = v["requests"][0]
check("view: business day and due dates", r["business_day"] == 2 and r["typical_by"] == "2027-01-05" and r["standard_by"] == "2027-01-12")
check("view: no codes in it", "check_code" not in r and "rate_code" not in r)
check("view: test mode and results", v["test_mode"] is True and v["results"][0]["result"] == "done")
check("settings: no file means test mode on", R.load_settings(g9) == {"test_mode": True, "email_intake": False})
g9.put([R.SETTINGS_FILE], b'{"test_mode": false}')
check("settings: off when the Hub turns it off", R.load_settings(g9) == {"test_mode": False, "email_intake": False})

# ── copying the Microsoft Form's log ─────────────────────────────────
g10 = FakeGraph(); reg10 = FakeRegister(g10)
from datetime import datetime as DT
g10.old_log_rows = lambda: [
    {"Id": 3, "Start time": DT(2026, 5, 14, 8, 35), "Contact name": "Alex Sample", "Contact method": "Email",
     "Contact details": "alex@example.com", "Records requested": "Financial Reports", "Date range (start)": DT(2017, 1, 1),
     "Date range (end)": DT(2017, 12, 31), "Select all departments relevant to your request": "Treasurer;Clerk",
     "Delivery preference and format": "Digital (PDF), emailed", "Urgency": 1, "Fee ack": "Agree", "Satisfied": 4,
     "Status": "Approved", "Notes": "Emailed 5/20/26"},
    {"Id": 6, "Start time": DT(2026, 7, 1, 15, 18), "Contact name": "Jo Sample", "Contact method": "Email",
     "Contact details": "jo@example.com", "Records requested": "Meeting Minutes", "Status": "Approved",
     "Notes": "No longer needed, closed 7/13/26"},
    {"Id": 14, "Start time": DT(2026, 12, 7, 18, 35), "Contact name": "Lee Sample", "Contact method": "Phone",
     "Contact details": "555-123-4567", "Records requested": "Permits & Licenses", "Status": "Rejected",
     "Notes": "Assessor data not available"}]
quiet(R.import_old_log, g10, reg10)
a, b, c = reg10.find("MSF-3"), reg10.find("MSF-6"), reg10.find("MSF-14")
check("import: three rows with MSF numbers", a and b and c)
check("import: emailed one completed on its date", a["status"] == "Completed" and a["completed"] == "2026-05-20" and a["how_completed"] == "Emailed")
check("import: no longer needed is withdrawn; rejected is denied", b["status"] == "Withdrawn" and c["status"] == "Denied" and c["phone"] == "555-123-4567")
check("import: nothing fires for imported rows", all(x["confirmation_sent"] == "Imported" and x["check_sent"] == "Imported" for x in (a, b, c)))
quiet(R.import_old_log, g10, reg10)
check("import: running it again adds nothing", len(reg10.rows) == 3)

# ── two-digit reference numbers (Luke, Dec 27 2026) ──────────────────
at("2026-12-24 10:05")
nid = R.new_id([{"request_id": "RR-20261224-%02d" % n} for n in range(99)], date(2026, 12, 24))
check("new number: the one free two-digit ending", nid == "RR-20261224-99")
full = R.new_id([{"request_id": "RR-20261224-%02d" % n} for n in range(100)], date(2026, 12, 24))
check("new number: three digits once all 100 are taken", re.match(r"^RR-20261224-\d{3}$", full) is not None)
check("new and old numbers are both valid", all(R.ID_RE.match(x) for x in ("RR-20261224-07", "RR-20261224-AB2C")))
check("a note file for a two-digit number is read", R.NOTE_RE.match("note-RR-20261224-07-1799000000000.json") is not None)
g11 = FakeGraph(); reg11 = FakeRegister(g11); al11 = []
web(g11, "RR-20261224-07"); quiet(R.intake, g11, reg11, CAL, al11)
web(g11, "RR-20261224-07", dict(FIELDS, record_types=["Financial reports"], additional_info="The 2025 audit."),
    created="2026-12-24T17:00:00Z", name="RR-20261224-07 1.json"); quiet(R.intake, g11, reg11, CAL, al11)
check("same person, another request, same number: both kept, the second renumbered",
      len(reg11.rows) == 2 and any(a[0] == "Renumbered" for a in al11))
web(g11, "RR-20261224-07", created="2026-12-24T18:00:00Z", name="RR-20261224-07 2.json"); quiet(R.intake, g11, reg11, CAL, al11)
check("the same request sent again is still dropped", len(reg11.rows) == 2)
quiet(R.confirmations, g11, reg11, {"test_mode": False}, [])
h = g11.mail[0]["html"]
check("received email: Luke's wording", "This confirms that we received your public records request on" in h
      and "Requests are typically completed within 3 to 5 business days." in h
      and "provide your reference number" in h and "Your records request has been received" in h)
check("signature: Luke's Outlook lines and booking link", all(x in h for x in (
      "<b>Luke Huybrecht</b>", "<b>Town Clerk</b>", "Vilas County, WI", "(715) 686-2123",
      "mailto:luke@winchester.wi.gov", "Book an Appointment", "Electrolize")))
d = R.delay_email(dict(reg11.rows[0], promised_by="2027-01-11"))[1]
check("delay email: Luke's wording", "We&#8217;re writing with an update" in d and "We expect to have them to you by Monday, January 11, 2027." in d)

# ── requests that come by email (Luke, Dec 29 2026: "Log it, I OK the email") ──
def mail(subject, body, frm="sam.sample@example.org", name="Sam Sample", when="2026-12-29T10:45:22Z", mid=None, headers=None):
    return {"id": "M" + str(abs(hash(subject + body)) % 10**8), "subject": subject, "receivedDateTime": when,
            "from": {"emailAddress": {"address": frm, "name": name}}, "isDraft": False,
            "internetMessageId": mid or f"<{abs(hash(subject + body + frm))}@mail.example.org>",
            "body": {"contentType": "text", "content": body}, "internetMessageHeaders": headers or []}
ASK = ("Hello Town of Winchester,\r\n\r\nUnder the Wisconsin Public Records Law, please email the two most recent monthly "
       "invoices from each telephone and internet provider the Town uses.\r\n\r\nThank you,\r\nSam Sample\r\n")
L = R.looks_like_request
check("email: a records request by subject", L(mail("Public records request: phone invoices", ASK))[0])
check("email: a request in the body only", L(mail("Question for the clerk", "Hi, under the open records law I am requesting copies of the 2025 road contracts."))[0])
check("email: a reply is skipped", not L(mail("Re: Records Request", ASK))[0] and not L(mail("RE: Public records request", ASK))[0])
check("email: a forward is skipped", not L(mail("Fw: Public records request: phone invoices", ASK))[0])
check("email: mail from the Town is skipped", not L(mail("Public records request", ASK, frm="nicholas@winchester.wi.gov"))[0])
check("email: automatic senders are skipped", not L(mail("Public records request", ASK, frm="no-reply@example.org"))[0])
check("email: mailing lists are skipped", not L(mail("Public records law webinar", ASK, headers=[{"name": "List-Unsubscribe", "value": "<mailto:x@example.org>"}]))[0])
LU = [{"name": "List-Unsubscribe", "value": "<mailto:x@example.org>"}]
check("email: a request sent through a mailing service is kept (Millie Vance, Dec 29)",
      L(mail("Public records request: telecom invoices", ASK, headers=LU))[0]
      and L(mail("FOIA Request - Newly issued business licenses", ASK, headers=[{"name": "Precedence", "value": "bulk"}]))[0])
check("email: mailing-list mail about the law is still skipped",
      not L(mail("Open records training for clerks", ASK, headers=LU))[0]
      and not L(mail("Public records request: tips", "This month: how to answer a records request.", headers=LU))[0])
check("email: automatic messages are still skipped",
      not L(mail("Public records request: phone invoices", ASK, headers=[{"name": "Auto-Submitted", "value": "auto-generated"}]))[0])
check("email: out of office is skipped", not L(mail("Automatic reply: Public records request", ASK))[0])
check("email: mail about a logged request is skipped", not L(mail("Public records request RR-20261224-07", ASK))[0])
check("email: ordinary mail is skipped", not L(mail("Dog license question", "Is the dog license due in January? Thanks"))[0])
check("email: mentioning the law without asking is skipped",
      not L(mail("Newsletter", "This month: what the public records law means for clerks."))[0])
t = R.mail_text({"body": {"contentType": "text", "content": "Please send the minutes.\n\nOn Mon, Dec 28, 2026 at 9:00 AM Luke wrote:\n> old text"}})
check("email: quoted replies are cut off", t == "Please send the minutes.")
t = R.mail_text({"body": {"contentType": "text", "content": "Records from: January 2025 to June 2025, please.\nThanks"}})
check("email: a 'from:' in the request isn't taken for a quote", "January 2025 to June 2025" in t)
f = R.email_fields(mail("Public records request: phone invoices", ASK))
check("email: details filled in (name, address, type, not date-specific, emailed)",
      f["contact_name"] == "Sam Sample" and f["email"] == "sam.sample@example.org" and f["record_types"] == ["Financial reports"]
      and f["not_date_specific"] and f["delivery"] == ["Digital (PDF), emailed"] and f["additional_info"].startswith("Subject: Public records request: phone invoices"))
f = R.email_fields(mail("Public records request: snowplow GPS data", "I am requesting the snowplow GPS data for January."))
check("email: unknown type becomes Other with the subject", f["record_types"] == ["Other"] and f["record_other"] == "snowplow GPS data")

class MailGraph(FakeGraph):
    def __init__(self, inbox=(), denied=False):
        super().__init__(); self.inbox, self.denied, self.asked = list(inbox), denied, []
    def inbox_since(self, since):
        self.asked.append(since)
        if self.denied: raise PermissionError(403)
        return [m for m in self.inbox if m["receivedDateTime"] >= since]
at("2026-12-29 14:00")
ON = {"test_mode": False, "email_intake": True}
g12 = MailGraph([mail("Public records request: phone invoices", ASK),
                 mail("Re: Records Request", ASK, when="2026-12-29T11:00:00Z"),
                 mail("Lunch?", "Want to grab lunch?", when="2026-12-29T12:00:00Z")])
reg12 = FakeRegister(g12); al12 = []
quiet(R.email_intake, g12, reg12, CAL, {"test_mode": False}, al12)
check("email intake: off unless settings say so", not reg12.rows and not g12.asked)
quiet(R.email_intake, g12, reg12, CAL, ON, al12)
row = reg12.rows[0] if reg12.rows else {}
check("email intake: only the request is logged", len(reg12.rows) == 1 and row["source"] == "Email" and row["status"] == "Received")
check("email intake: first run looks back 7 days", g12.asked and g12.asked[0].startswith("2026-12-22"))
check("email intake: received date is the email's date, two-digit number", row.get("received") == "2026-12-29"
      and re.match(r"^RR-20261229-\d{2}$", row.get("request_id", "")) is not None)
check("email intake: received email waits for the Clerk", row.get("confirmation_sent") == R.EMAIL_WAITING)
check("email intake: the log keeps a hash, not the message id", row.get("intake_file", "").startswith("email ")
      and "@" not in row.get("intake_file", ""))
check("email intake: the Clerk is told", any(a[0] == "From email" for a in al12))
st = json.loads(g12.files[(R.MAIL_STATE,)]["data"])
check("email intake: remembers where it stopped", st["since"].startswith("2026-12-29T19:30") and len(st["seen"]) == 1)
quiet(R.confirmations, g12, reg12, ON, [])
check("received email: not sent while it waits", not g12.mail)
quiet(R.email_intake, g12, reg12, CAL, ON, [])
check("email intake: the same email isn't logged twice", len(reg12.rows) == 1)
g12.inbox.append(mail("Public records request: road contracts", "Please send the 2025 road contracts.", when="2026-12-29T20:00:00Z"))
al = []; quiet(R.email_intake, g12, reg12, CAL, ON, al)
check("email intake: same address within a week is asked about, not logged", len(reg12.rows) == 1 and any(a[0] == "Maybe already logged" for a in al))
quiet(R.clerk_email, g12, reg12, al12, ON)
check("Clerk email: says it came by email and what to press", g12.mail and "Logged from an email" in g12.mail[-1]["html"]
      and "Send received email" in g12.mail[-1]["html"])
g12.mail.clear()
rid = row["request_id"]
note(g12, rid, {"kind": "confirm", "request_id": rid, "record_types": ["Financial reports", "Other"], "record_other": "Phone contracts"})
res, _ = run_notes(g12, reg12, ON)
check("Send received email: done, types fixed", res and res[0]["result"].startswith("done") and row["record_types"] == "Financial reports; Other: Phone contracts")
quiet(R.confirmations, g12, reg12, {"test_mode": True}, [])
check("Send received email: goes out the same run (test mode: to the Clerk)", len(g12.mail) == 1 and g12.mail[0]["to"] == R.TEST_TO
      and "received" in g12.mail[0]["subject"].lower())
note(g12, rid, {"kind": "confirm", "request_id": rid}, t="1798200000200")
res, _ = run_notes(g12, reg12, ON)
check("Send received email: only once", res[0]["result"].startswith("not changed"))
g13 = MailGraph([mail("Public records request: phone invoices", ASK)]); reg13 = FakeRegister(g13)
quiet(R.email_intake, g13, reg13, CAL, ON, [])
r13 = reg13.rows[0]
note(g13, r13["request_id"], {"kind": "not_request", "request_id": r13["request_id"], "reason": "A reply about another request"})
res, _ = run_notes(g13, reg13, ON)
quiet(R.confirmations, g13, reg13, ON, [])
check("Not a request: closed, nothing sent", r13["status"] == "Not a request" and not g13.mail
      and r13["how_completed"] == "Not a request: A reply about another request")
web(g13, "RR-20261229-WB01"); quiet(R.intake, g13, reg13, CAL, [])
note(g13, "RR-20261229-WB01", {"kind": "not_request", "request_id": "RR-20261229-WB01"}, t="1798200000300")
res, _ = run_notes(g13, reg13, ON)
check("Not a request: refused for a website request", res[0]["result"].startswith("refused"))
g14 = MailGraph(denied=True); reg14 = FakeRegister(g14); al = []
quiet(R.email_intake, g14, reg14, CAL, ON, al); quiet(R.email_intake, g14, reg14, CAL, ON, al)
check("no Mail.Read yet: the Clerk is told once a day", len([a for a in al if a[0] == "Email check"]) == 1 and not reg14.rows)
g9.put([R.SETTINGS_FILE], json.dumps({"test_mode": False, "email_intake": True}).encode())
check("settings: email intake on", R.load_settings(g9) == {"test_mode": False, "email_intake": True})

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
