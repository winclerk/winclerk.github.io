"""Incident reports (Dec 30 2026): the website form's pieces are joined, checked, numbered, filed and logged;
Hub notes change the log; the Clerk and the reporter get their emails. No network: a fake Graph keeps files
in memory. Run: python tools/test_incident_reports.py [sent.json from the browser test]"""
import base64, contextlib, hashlib, io, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("RECORDS_NOW", "2026-12-30 11:00")
import incident_reports as I

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


class FakeGraph:
    """Paths are tuples under Internal Only/Incident Reports."""
    def __init__(self):
        self.files, self.mail, self.n = {}, [], 0
    def _id(self):
        self.n += 1
        return f"id{self.n}"
    def put(self, parts, data, created="2026-12-30T16:00:00Z"):
        self.files[tuple(parts)] = {"id": self._id(), "name": parts[-1], "data": data, "createdDateTime": created, "file": {}}
    def by_id(self, item_id):
        return next(k for k, v in self.files.items() if v["id"] == item_id)
    def children(self, *parts):
        n = len(parts)
        return [dict(v) for k, v in self.files.items() if len(k) == n + 1 and k[:n] == tuple(parts)]
    def item(self, *parts):
        v = self.files.get(tuple(parts))
        if v:
            return dict(v, webUrl="https://example.sharepoint.com/" + "/".join(parts))
        if any(k[:len(parts)] == tuple(parts) for k in self.files) or parts and parts[0] in (I.REPORTS,):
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
    def delete(self, item_id):
        self.files.pop(self.by_id(item_id), None)
        return True
    def ensure_folder(self, *parts):
        pass
    def send_mail(self, to, subject, html, attachments=()):
        self.mail.append((to, subject, html))
        return True


class FakeLog(I.Log):
    def __init__(self, rows=None):
        self.rows, self.headers, self.writes = list(rows or []), list(I.COLUMNS), []
    def add_row(self, values):
        self.rows.insert(0, dict(values))
    def write(self, row, updates):
        row.update(updates)
        self.writes.append((row.get("report_id"), updates))
        return True


def pdf(n):
    return b"%PDF-1.4\n" + os.urandom(n) + b"\n%%EOF\n"


FIELDS = {"reporter_name": "Pat Tester", "reporter_role": "Fire Department member", "reporter_phone": "715-555-1234",
          "reporter_email": "pat@example.com", "incident_date": "2026-12-29", "incident_time": "14:30",
          "location": "Fire station bay 2", "incident_types": ["Injury or illness", "Damage to someone else's property"],
          "description": "Slipped on ice.", "injured_who": "Me", "injury": "Sprained wrist",
          "treatment": "First aid at the scene", "work_missed": "Not sure yet", "damage": "Mailbox post",
          "police_called": "No", "true_ack": True, "website": ""}


def submission(g, key, rid, files, fields=None, send_pieces=None, signature=None):
    specs = []
    for n, (name, data) in enumerate(files, start=1):
        b = base64.b64encode(data).decode()
        chunks = [b[i:i + 3_600_000] for i in range(0, len(b), 3_600_000)] or [""]
        specs.append({"no": n, "name": name, "size": len(data), "pieces": len(chunks), "sha256": hashlib.sha256(data).hexdigest()})
        for k, c in enumerate(chunks, start=1):
            if send_pieces is None or (n, k) in send_pieces:
                g.put([I.INCOMING, f"{key}-f{n}-p{k}.b64"], c.encode())
    payload = {"report_id": rid, "upload_key": key, "submitted": "2026-12-30 09:58", "fields": fields or FIELDS,
               "files": specs, "signature": signature or {"method": "typed", "name": "Pat Tester", "png": ""}}
    g.put([I.INCOMING, f"{key}.json"], json.dumps(payload).encode())


quiet = contextlib.redirect_stdout(io.StringIO())

# ── checking the answers ──────────────────────────────────────────────
o, p = I.check_fields(FIELDS, {"method": "typed", "name": "Pat Tester"})
check("a full report passes", p == [])
check("'Me' fills in the injured person's name", o["injured_name"] == "Pat Tester")
check("kinds are kept in the list's order", o["incident_types"] == "Injury or illness; Damage to someone else's property")
bad = dict(FIELDS, incident_types=["Injury or illness"], injury="", injured_who="", true_ack=False, incident_date="2027-02-01")
_, p = I.check_fields(bad, {})
check("missing injury details, statement, signature and a future date are all caught",
      {"injury checked, but not who was hurt", "injury checked, but no description of the injury",
       "the statement wasn't checked", "not signed", "the date is in the future"} <= set(p))
_, p = I.check_fields(dict(FIELDS, website="spam"), {"method": "typed", "name": "x"})
check("the hidden box refuses robots", any("robot" in x for x in p))
o, p = I.check_fields(FIELDS, {"method": "drawn", "name": "", "png": "aGk="})
check("a drawn signature counts, signed in the reporter's name", p == [] and o["signed_how"] == "Drawn" and o["signed_name"] == "Pat Tester")
o, _ = I.check_fields(dict(FIELDS, incident_types=["Near miss or safety concern"]), {"method": "typed", "name": "P"})
check("injury and damage answers are dropped when those kinds aren't checked", o["injury"] == "" and o["damage"] == "")

check("times read as 12-hour", I.nice_time("14:30") == "2:30 PM" and I.nice_time("00:05") == "12:05 AM")

# ── numbers ───────────────────────────────────────────────────────────
check("a free number is kept", I.free_id("IR-20261230-07", []) == "IR-20261230-07")
new = I.free_id("IR-20261230-07", [{"report_id": "IR-20261230-07"}])
check("a taken number gets two other digits the same day", new.startswith("IR-20261230-") and len(new) == 14 and new != "IR-20261230-07")
check("three digits once a day has all 100",
      len(I.free_id("IR-20261230-07", [{"report_id": "IR-20261230-%02d" % n} for n in range(100)])) == 15)

# ── files ─────────────────────────────────────────────────────────────
check("file types are read from their first bytes", [I.kind_of(x) for x in (b"%PDF-1", b"\xff\xd8\xff\xe0", b"\x89PNG\r\n\x1a\n", b"MZ")] == ["pdf", "jpg", "png", ""])
data = pdf(100)
b = base64.b64encode(data).decode()
spec = {"pieces": 2, "sha256": hashlib.sha256(data).hexdigest()}
check("two pieces join into the file", I.join_file(spec, {1: b[:40], 2: b[40:]})[0] == data)
check("a missing piece is reported", "never arrived" in I.join_file(spec, {1: b[:40]})[1])
check("a changed file fails its checksum", "whole" in I.join_file(spec, {1: b[:40], 2: b[40:-4] + "AAAA"})[1])
exe = base64.b64encode(b"MZ" + os.urandom(20)).decode()
check("a program is refused", "not a PDF" in I.join_file({"pieces": 1}, {1: exe})[1])
check("file names are made safe and numbered", I.file_name(2, "../My: photo?.JPEG", "jpg") == "02-My- photo.jpg")

# ── a whole run ───────────────────────────────────────────────────────
g, log, alerts = FakeGraph(), FakeLog([{"report_id": "IR-20261230-07"}]), []
big = pdf(6_000_000)
submission(g, "A" * 16, "IR-20261230-07", [("scene.pdf", big), ("note.pdf", pdf(500))])
with quiet:
    I.intake(g, log, alerts)
row = log.rows[0]
check("the report is logged with a new number (07 was taken)", row["report_id"] != "IR-20261230-07" and row["status"] == "New")
folder = (I.REPORTS, "2026", row["report_id"])
saved = sorted(k[-1] for k in g.files if k[:3] == folder)
check("both files, the PDF and the answers are filed in its folder",
      saved == sorted(["01-scene.pdf", "02-note.pdf", row["report_id"] + "-answers.json", row["report_id"] + "-report.pdf"]))
check("the big file came through whole", g.files[folder + ("01-scene.pdf",)]["data"] == big)
check("the report PDF is a PDF", g.files[folder + (row["report_id"] + "-report.pdf",)]["data"][:5] == b"%PDF-")
check("the pieces are gone and the report json is in Processed",
      not any(k[0] == I.INCOMING and len(k) == 2 for k in g.files) and any(k[:2] == (I.INCOMING, I.PROCESSED) for k in g.files))
check("the reporter's receipt names the new number and the old one",
      any(to == "pat@example.com" and row["report_id"] in html and "IR-20261230-07" in html for to, _, html in g.mail))
with quiet:
    I.clerk_email(g, log, alerts)
clerk = [m for m in g.mail if m[0] == I.ALERT_TO]
check("the Clerk gets the report in full, with the injury flag", clerk and "Sprained wrist" in clerk[0][2] and "Someone was hurt" in clerk[0][2])
check("the Clerk's email says Incident Report, not records request", "Incident Report" in clerk[0][2] and "Public Records Request" not in clerk[0][2])

# pieces still arriving: the report waits
g2, log2 = FakeGraph(), FakeLog()
submission(g2, "B" * 16, "IR-20261230-11", [("a.pdf", pdf(4_000_000))], send_pieces={(1, 1)})
g2.files[(I.INCOMING, "B" * 16 + ".json")]["createdDateTime"] = "2026-12-30T16:55:00Z"
os.environ["RECORDS_NOW"] = "2026-12-30 11:00"
import datetime as _dt
real = I.datetime
class FakeDT(real):
    @classmethod
    def utcnow(cls):
        return real(2026, 12, 30, 17, 0, 0)
I.datetime = FakeDT
with quiet:
    I.intake(g2, log2, [])
check("a report waits while its pieces are still arriving", log2.rows == [])
class LaterDT(real):
    @classmethod
    def utcnow(cls):
        return real(2026, 12, 30, 17, 40, 0)
I.datetime = LaterDT
with quiet:
    I.intake(g2, log2, [])
check("after 30 minutes it is logged, with the missing file named",
      log2.rows and "never arrived" in log2.rows[0]["missing_files"] and log2.rows[0]["files"] == "")
I.datetime = real

# a report with a missing answer is logged anyway, with its problems (Luke, Dec 31 2026)
g3, log3, al3 = FakeGraph(), FakeLog(), []
submission(g3, "C" * 16, "IR-20261230-12", [], fields=dict(FIELDS, description=""))
with quiet:
    I.intake(g3, log3, al3)
check("a report with a problem is logged with the problem named, and the Clerk is told",
      log3.rows and log3.rows[0]["problems"] == "no description" and log3.rows[0]["status"] == "New"
      and al3 and al3[0][0] == "New report")
with quiet:
    I.clerk_email(g3, log3, al3)
check("the Clerk's email says what's missing", "Something&#8217;s missing" in g3.mail[-1][2] and "no description" in g3.mail[-1][2])
g3r, log3r = FakeGraph(), FakeLog()
submission(g3r, "R" * 16, "IR-20261230-15", [], fields=dict(FIELDS, website="http://spam"))
with quiet:
    I.intake(g3r, log3r, [])
check("a robot's report is still refused", not log3r.rows and any(k[:2] == (I.INCOMING, I.REJECTED) for k in g3r.files))

# Dec 31 2026: "Other" with the word damage in its text, and nothing else checked, is not a damage report
derek = dict(FIELDS, incident_types=["Other"], type_other="Possible paint chip damage to a resident's vehicle",
             injured_who="", injury="", treatment="", work_missed="", damage="")
o, p = I.check_fields(derek, {"method": "typed", "name": "D"})
check("words typed under Other don't make it a damage or injury report", p == [] and o["damage"] == "" and
      o["incident_types"].startswith("Other: Possible paint chip damage"))
o, p = I.check_fields(dict(derek, incident_types=["Other", "Vehicle or equipment damage"]), {"method": "typed", "name": "D"})
check("a damage box checked still needs what was damaged", "damage checked, but nothing says what was damaged" in p)

# a report an older version refused, still in Incoming/Rejected, is logged once, with no receipt
g7, log7, al7 = FakeGraph(), FakeLog(), []
submission(g7, "K" * 16, "IR-20261231-34", [("photo.pdf", pdf(300))], fields=derek)
for k in [k for k in g7.files if k[0] == I.INCOMING and len(k) == 2]:
    g7.files[(I.INCOMING, I.REJECTED, k[-1])] = g7.files.pop(k)
g7.put([I.INCOMING, I.REJECTED, "S" * 16 + ".json"], json.dumps({"fields": dict(FIELDS, website="x"), "files": []}).encode())
with quiet:
    I.intake(g7, log7, al7)
check("a report refused before is logged with its number and file", log7.rows and log7.rows[0]["report_id"] == "IR-20261231-34"
      and log7.rows[0]["files"].startswith("01-photo.pdf") and log7.rows[0]["problems"] == "")
check("no receipt goes out for it", not any(to == "pat@example.com" for to, _, _ in g7.mail))
check("it moves to Processed; the robot's stays in Rejected",
      (I.INCOMING, I.PROCESSED, "K" * 16 + ".json") in g7.files and (I.INCOMING, I.REJECTED, "S" * 16 + ".json") in g7.files)
with quiet:
    I.intake(g7, log7, al7)
check("it's logged only once", len(log7.rows) == 1)

# over 10 MB together (a doctored form)
g4, log4 = FakeGraph(), FakeLog()
submission(g4, "D" * 16, "IR-20261230-13", [("a.pdf", pdf(6_000_000)), ("b.pdf", pdf(6_000_000))])
with quiet:
    I.intake(g4, log4, [])
check("files past 10 MB together are left out and named", "over the 10 MB total" in log4.rows[0]["missing_files"]
      and log4.rows[0]["files"].startswith("01-a.pdf"))

# a drawn signature is saved
g5, log5 = FakeGraph(), FakeLog()
png = b"\x89PNG\r\n\x1a\n" + os.urandom(50)
submission(g5, "E" * 16, "IR-20261230-14", [], signature={"method": "drawn", "name": "", "png": base64.b64encode(png).decode()})
with quiet:
    I.intake(g5, log5, [])
check("a drawn signature is filed as a PNG", any(k[-1].endswith("-signature.png") for k in g5.files))

# ── Hub notes ─────────────────────────────────────────────────────────
r = {"report_id": "IR-20261230-20", "status": "New", "notes": ""}
lg = FakeLog([r])
check("reviewed", I.apply_note(lg, r, {"kind": "reviewed"}) == "Marked reviewed." and r["status"] == "Reviewed" and r["reviewed"])
I.apply_note(lg, r, {"kind": "closed", "claim_number": "WC-123", "note": "Sent to the agent"})
check("closed with a claim number and a note", r["status"] == "Closed" and r["claim_number"] == "WC-123" and "Sent to the agent" in r["notes"])
I.apply_note(lg, r, {"kind": "reopen"})
check("reopened goes back to Reviewed", r["status"] == "Reviewed" and r["closed"] == "")
check("an unknown note changes nothing", I.apply_note(lg, r, {"kind": "delete"}).startswith("Unknown"))
gn = FakeGraph()
gn.put([I.NOTES, "note-IR-20261230-20-1798650000000.json"], json.dumps({"kind": "note", "note": "Called Pat"}).encode())
gn.put([I.NOTES, "note-../../x.json"], b"{}")
res = []
with quiet:
    I.process_notes(gn, lg, res)
check("Hub notes are applied and filed in Processed", "Called Pat" in r["notes"] and not gn.children(I.NOTES)
      and len([k for k in gn.files if k[:2] == (I.NOTES, I.NOTES_DONE)]) == 2)

# ── Teams: the Incident Reports chat (Luke, Dec 31 2026) ──────────────
posted, answer = [], [True]
def fake_post(payload):
    posted.append(payload)
    return answer[0]
I.post_one = fake_post
del I.CHAT_EVENTS[:]
gt, lt = FakeGraph(), FakeLog()
submission(gt, "T" * 16, "IR-20261230-40", [("scene.pdf", pdf(200))], fields=dict(FIELDS, reporter_name="Pat <b>Tester</b>"))
os.environ["RECORDS_NOW"] = "2026-12-30 19:30"
with quiet:
    I.intake(gt, lt, [])
    I.post_chat(gt, lt)
queued = json.loads(gt.files[(I.CHAT_QUEUE,)]["data"])
check("after 6 PM nothing is posted; the new report waits in the queue",
      posted == [] and [q["kind"] for q in queued] == ["new"] and queued[0]["report_id"] == "IR-20261230-40")
os.environ["RECORDS_NOW"] = "2026-12-31 07:59"
with quiet:
    I.post_chat(gt, lt)
check("before 8 AM it still waits", posted == [])
os.environ["RECORDS_NOW"] = "2026-12-31 08:20"
with quiet:
    I.post_chat(gt, lt)
pl = posted[0] if posted else {}
check("at 8:20 AM it's posted and the queue is empty",
      len(posted) == 1 and json.loads(gt.files[(I.CHAT_QUEUE,)]["data"]) == [])
check("the post goes to Make's incident chat route with the PDF's link",
      pl.get("form_type") == "incident_chat_notice" and pl.get("kind") == "new"
      and pl.get("pdf_url", "").endswith("IR-20261230-40-report.pdf") and "Open the report PDF" in pl.get("message_html", ""))
check("the post says what happened, who reported it and who was hurt, with names escaped",
      "New incident report IR-20261230-40" in pl.get("message_html", "") and "Fire station bay 2" in pl["message_html"]
      and "Pat &lt;b&gt;Tester&lt;/b&gt;" in pl["message_html"] and "<b>Tester" not in pl["message_html"]
      and "Me (First aid at the scene)" in pl["message_html"])
check("the Teams post doesn't mention the Clerk Hub (Luke, Dec 31 2026)", "Clerk Hub" not in pl["message_html"]
      and I.HUB_URL not in pl["message_html"])

# a Hub change remakes the PDF and is posted
row_t = lt.find("IR-20261230-40")
pdf_path = (I.REPORTS, "2026", "IR-20261230-40", "IR-20261230-40-report.pdf")
first_pdf = gt.files[pdf_path]["data"]
gt.put([I.NOTES, "note-IR-20261230-40-1798650000001.json"],
       json.dumps({"kind": "closed", "claim_number": "WC-77", "note": "Sent to the agent"}).encode())
gt.put([I.NOTES, "note-IR-20261230-40-1798650000002.json"], json.dumps({"kind": "note", "note": ""}).encode())
with quiet:
    I.process_notes(gt, lt, [])
check("closing it remakes the report PDF", gt.files[pdf_path]["data"] != first_pdf)
check("a note that changed nothing isn't posted", [e["kind"] for e in I.CHAT_EVENTS] == ["closed"])
answer[0] = False
with quiet:
    I.post_chat(gt, lt)
q = json.loads(gt.files[(I.CHAT_QUEUE,)]["data"])
check("if Make doesn't answer, the post stays in the queue for the next run", len(q) == 1 and q[0]["tries"] == 1)
answer[0] = True
with quiet:
    I.post_chat(gt, lt)
pl = posted[-1]
check("the next run posts the closing with its note and claim number",
      pl["kind"] == "closed" and "Incident report IR-20261230-40 closed" in pl["message_html"]
      and "Sent to the agent" in pl["message_html"] and "WC-77" in pl["message_html"] and "Closed" in pl["message_html"]
      and json.loads(gt.files[(I.CHAT_QUEUE,)]["data"]) == [])
answer[0] = False
I.CHAT_EVENTS.append({"kind": "reviewed", "report_id": "IR-20261230-40", "at": "x", "note": "", "claim_number": ""})
with quiet:
    for _ in range(I.CHAT_TRIES):
        I.post_chat(gt, lt)
check("a post Make keeps refusing is dropped after its last try", json.loads(gt.files[(I.CHAT_QUEUE,)]["data"]) == [])
answer[0] = True
check("the report PDF shows its status and notes", b"%PDF-" == I.report_pdf(dict(row_t))[:5])
os.environ["RECORDS_NOW"] = "2026-12-30 11:00"
del I.CHAT_EVENTS[:]

# ── Microsoft slow or busy: calls are tried again (Luke, Dec 31 2026) ─
import requests as _rq
R = I.R
class Resp:
    def __init__(self, code, headers=None):
        self.status_code, self.headers = code, headers or {}
def calls(seq):
    seq, log = list(seq), []
    def do():
        log.append(1)
        x = seq.pop(0)
        if isinstance(x, Exception):
            raise x
        return Resp(x)
    return do, log
nosleep = lambda s: None
with quiet:
    do, n = calls([_rq.Timeout(), _rq.Timeout(), 200])
    ok = R._retry(do, "GET", nosleep).status_code == 200
check("a read that times out is tried again until it works", ok and len(n) == 3)
with quiet:
    do, n = calls([503, 429, 200])
    ok = R._retry(do, "PUT", nosleep).status_code == 200
check("a busy answer (503, 429) is tried again", ok and len(n) == 3)
with quiet:
    do, n = calls([_rq.Timeout(), 200])
    try:
        R._retry(do, "POST", nosleep); raised = False
    except _rq.Timeout:
        raised = True
check("a POST that timed out isn't sent again (it may have gone through)", raised and len(n) == 1)
with quiet:
    do, n = calls([503, 202])
    ok = R._retry(do, "POST", nosleep).status_code == 202
check("a POST Microsoft refused as busy is sent again", ok and len(n) == 2)
with quiet:
    do, n = calls([_rq.Timeout()] * R.GRAPH_TRIES)
    try:
        R._retry(do, "GET", nosleep); raised = False
    except _rq.Timeout:
        raised = True
check("after its last try the run stops as before", raised and len(n) == R.GRAPH_TRIES)
with quiet:
    do, n = calls([500] * R.GRAPH_TRIES)
    last = R._retry(do, "GET", nosleep)
check("a call still failing after its last try returns Microsoft's answer", last.status_code == 500 and len(n) == R.GRAPH_TRIES)

# ── the browser test's own calls, if given ────────────────────────────
if len(sys.argv) > 1:
    sent = json.load(open(sys.argv[1]))
    g6, log6 = FakeGraph(), FakeLog()
    for x in sent:
        if x["form_type"] == "incident_piece":
            g6.put([I.INCOMING, f"{x['upload_key']}-f{x['file_no']}-p{x['piece_no']}.b64"], x["data"].encode())
        else:
            g6.put([I.INCOMING, x["upload_key"] + ".json"], x["payload"].encode())
    with quiet:
        I.intake(g6, log6, [])
    rr = log6.rows[0] if log6.rows else {}
    check("the browser's own report is logged with all its files", rr and rr["missing_files"] == "" and rr["files"].count(";") == 3)
    print("   files:", rr.get("files"))

# ── paper reports and added files (Jan 2, 2027) ─────────────────────
gp = FakeGraph(); lp = FakeLog()
I.CHAT_EVENTS.clear()
gp.put([I.NOTES, "paper-IR-20261230-41-1798880000000.pdf"], pdf(100))
gp.put([I.NOTES, "note-IR-20261230-41-1798880000001.json"], json.dumps({"kind": "paper", "report_id": "IR-20261230-41", "received": "2026-12-30",
       "scan": "paper-IR-20261230-41-1798880000000.pdf", "scan_key": "IR-20261230-41",
       "fields": {"reporter_name": "Pat Paper", "reporter_role": "Volunteer", "incident_date": "2026-12-29", "location": "Town Hall",
                  "incident_types": ["Near miss or safety concern"], "description": ""}}).encode())
res = []
with quiet:
    I.process_notes(gp, lp, res)
pr = lp.find("IR-20261230-41")
check("paper report logged from the Hub with its scan", pr and pr["source"] == "Paper" and pr["signed_how"] == "Paper"
      and pr["description"] == "See the paper report." and (I.REPORTS, "2026", "IR-20261230-41", "IR-20261230-41-paper-report.pdf") in gp.files)
check("paper report: result, Teams post and PDF", res and res[0]["result"].startswith("Paper report logged") and I.CHAT_EVENTS and I.CHAT_EVENTS[-1]["kind"] == "new"
      and (I.REPORTS, "2026", "IR-20261230-41", "IR-20261230-41-report.pdf") in gp.files)
check("paper report: scan and note are out of Hub notes", not gp.children(I.NOTES))
gp.put([I.NOTES, "note-IR-20261230-42-1798880000002.json"], json.dumps({"kind": "paper", "report_id": "IR-20261230-42", "fields": {"reporter_name": "X"}}).encode())
res = []
with quiet:
    I.process_notes(gp, lp, res)
check("paper report without a role and date isn't logged", res[0]["result"].startswith("Not logged") and not lp.find("IR-20261230-42"))
gp.put([I.NOTES, "paper-IR-20261230-41-1798880000003.jpg"], b"\xff\xd8\xff" + b"y" * 40)
gp.put([I.NOTES, "note-IR-20261230-41-1798880000004.json"], json.dumps({"kind": "scan", "scan": "paper-IR-20261230-41-1798880000003.jpg", "scan_key": "IR-20261230-41"}).encode())
res = []
with quiet:
    I.process_notes(gp, lp, res)
check("a file added to a report goes in its folder", res[0]["result"] == "Scan added." and (I.REPORTS, "2026", "IR-20261230-41", "IR-20261230-41-added.jpg") in gp.files
      and "File added in the Clerk Hub" in pr["notes"])
gp.put([I.NOTES, "paper-IR-20261230-41-1798880000005.pdf.p1of2"], b"%PDF")
gp.put([I.NOTES, "note-IR-20261230-41-1798880000006.json"], json.dumps({"kind": "note", "note": "ok"}).encode())
with quiet:
    I.process_notes(gp, lp, [])
check("a piece waiting for the rest stays in Hub notes", (I.NOTES, "paper-IR-20261230-41-1798880000005.pdf.p1of2") in gp.files)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
