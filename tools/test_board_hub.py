"""The Town Board's side of the staff Hub (Jan 2 2027): who may OK an agenda, pick an incident's updater or post
its status; what the board's copies hold. No network: a fake Board keeps notes and files in memory.
Run: python tools/test_board_hub.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("RECORDS_NOW", "2027-01-02 11:00")
import board_hub as B
import incident_reports as I

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

ROLES = B.clean_roles({"staff": ["Luke@winchester.wi.gov", "john@winchester.wi.gov", "adeline@winchester.wi.gov"],
                       "chair": "chair@winchester.wi.gov", "supervisors": ["sup1@winchester.wi.gov", "sup2@winchester.wi.gov", "chair@winchester.wi.gov", "not an email"],
                       "names": {"chair@winchester.wi.gov": "Pat Chair", "sup1@winchester.wi.gov": "Sam One"}})

# roles
check("addresses are lower-cased and bad ones dropped", "luke@winchester.wi.gov" in ROLES["staff"] and "not an email" not in ROLES["supervisors"])
check("the chair isn't also a supervisor", ROLES["supervisors"] == ["sup1@winchester.wi.gov", "sup2@winchester.wi.gov"])
check("role_of knows each role", [B.role_of(ROLES, e) for e in ("LUKE@winchester.wi.gov", "chair@winchester.wi.gov", "sup2@winchester.wi.gov", "x@y.com", "")]
      == ["staff", "chair", "supervisor", "", ""])
check("board_members lists the chair first, then supervisors, with names", [(m["email"], m["role"], m["name"]) for m in B.board_members(ROLES)]
      == [("chair@winchester.wi.gov", "chair", "Pat Chair"), ("sup1@winchester.wi.gov", "supervisor", "Sam One"), ("sup2@winchester.wi.gov", "supervisor", "")])
check("a broken roles file gives nobody a role", B.role_of(B.clean_roles("oops"), "luke@winchester.wi.gov") == "")

# note names
check("agenda OK note name", B.parse_note_name("agenda-ok-1767370000000.json") == ("agenda-ok", "", "1767370000000"))
check("status note name", B.parse_note_name("incident-status-IR-20261230-07-1767370000000.json") == ("incident-status", "IR-20261230-07", "1767370000000"))
check("an incident note needs its report number", B.parse_note_name("incident-status-1767370000000.json") is None)
check("other names are ignored", B.parse_note_name("incidents.json") is None and B.parse_note_name("agenda-ok-IR-20261230-07-1767370000000.json") is None)

# who saved it comes from SharePoint, not the note
item = {"createdBy": {"user": {"email": "Sup1@Winchester.wi.gov", "displayName": "Sam One"}}}
check("saved_by reads SharePoint's createdBy", B.saved_by(item) == ("sup1@winchester.wi.gov", "Sam One"))
check("saved_by falls back to userPrincipalName", B.saved_by({"createdBy": {"user": {"userPrincipalName": "john@winchester.wi.gov"}}})[0] == "john@winchester.wi.gov")
check("no createdBy means nobody", B.saved_by({})[0] == "")

# incident notes
row = {"report_id": "IR-20261230-07", "board_updater": "sup1@winchester.wi.gov"}
ok = lambda kind, note, by, r=row: B.check_incident_note(kind, note, by, ROLES, r)
check("staff can post a status", ok("incident-status", {"text": " Road  repaired. "}, "adeline@winchester.wi.gov") == ({"status_text": "Road repaired."}, None))
check("the incident's updater can post a status", ok("incident-status", {"text": "Insurer called back"}, "sup1@winchester.wi.gov")[1] is None)
check("another supervisor can't", "only this incident's updater" in ok("incident-status", {"text": "x"}, "sup2@winchester.wi.gov")[1])
check("the chair can't unless picked", "only this incident's updater" in ok("incident-status", {"text": "x"}, "chair@winchester.wi.gov")[1])
check("someone without a role can't", "without a Board Hub role" in ok("incident-status", {"text": "x"}, "x@y.com")[1])
check("an empty status is refused", "empty" in ok("incident-status", {"text": "   "}, "luke@winchester.wi.gov")[1])
check("a status is cut to 300 characters", len(ok("incident-status", {"text": "a" * 900}, "luke@winchester.wi.gov")[0]["status_text"]) == B.STATUS_MAX)
check("a note for a report that isn't there is refused", "no such report" in B.check_incident_note("incident-status", {"text": "x"}, "luke@winchester.wi.gov", ROLES, None)[1])
check("staff pick the chair as updater", ok("incident-updater", {"updater": "Chair@winchester.wi.gov"}, "john@winchester.wi.gov") == ({"board_updater": "chair@winchester.wi.gov"}, None))
check("staff can clear the updater", ok("incident-updater", {"updater": ""}, "luke@winchester.wi.gov") == ({"board_updater": ""}, None))
check("a supervisor can't pick the updater", "only staff" in ok("incident-updater", {"updater": "sup1@winchester.wi.gov"}, "sup1@winchester.wi.gov")[1])
check("the updater has to be the chair or a supervisor", "chair or a supervisor" in ok("incident-updater", {"updater": "adeline@winchester.wi.gov"}, "luke@winchester.wi.gov")[1])

# status lines
cell = B.status_line("2027-01-02 09:00", "Sam One", "Insurer called back") + "\n" + B.status_line("2027-01-02 10:00", "Luke", "Claim open | number pending")
check("status lines read back, a | in the text kept", B.parse_status_lines(cell) == [
    {"at": "2027-01-02 09:00", "by": "Sam One", "text": "Insurer called back"},
    {"at": "2027-01-02 10:00", "by": "Luke", "text": "Claim open | number pending"}])

# agenda view
lists = {"priority": [{"id": "a", "text": " Road plan ", "section": "new", "from": "Luke", "checked": True, "meeting": {"date": "2027-01-14"}}],
         "future": [{"id": "b", "text": "Dock rules", "from": "Dec 14 regular meeting minutes"}, {"text": "  "}, "junk"]}
drafts = [{"id": "d1", "name": "Agenda_RTBM_20270114_DRAFT.docx", "url": "https://x/d1", "modified": "2027-01-02T10:00:00Z"},
          {"id": "d2", "name": "Agenda_STBM_20270120_DRAFT.docx", "url": "", "modified": "2027-01-02T12:00:00Z"}]
oks = {"d1": {"by": "Pat Chair", "at": "2027-01-02T11:00:00Z", "modified": "2027-01-02T10:00:00Z"},
       "d2": {"by": "Pat Chair", "at": "2027-01-02T11:00:00Z", "modified": "2027-01-02T10:30:00Z"}}
v = B.agenda_view(lists, drafts, oks, "2027-01-02T13:00:00Z")
check("the lists carry text only: no names, ids or ticks", v["priority"] == [{"text": "Road plan", "section": "new", "for": "2027-01-14"}]
      and v["future"] == [{"text": "Dock rules", "section": "discussion", "for": ""}] and "from" not in str(v))
check("a draft OK'd and unchanged shows the OK", v["drafts"][0]["ok_by"] == "Pat Chair" and not v["drafts"][0]["changed_since_ok"])
check("a draft changed after its OK says so", v["drafts"][1]["changed_since_ok"])


# board_notes / board_view with fakes
class FakeBoard:
    inst = None
    def __init__(self, headers):
        FakeBoard.inst = self
        self.filed, self.written = [], {}
    def ensure(self): pass
    def roles(self): return ROLES
    def notes(self, kinds):
        out = []
        for name, by, note in NOTES:
            p = B.parse_note_name(name)
            if p and p[0] in kinds:
                out.append((p, {"id": name, "name": name, "file": {}, "createdBy": {"user": {"email": by, "displayName": by.split("@")[0]}}, "_note": note}))
        return out
    def read_note(self, it): return it["_note"]
    def file_note(self, it, note, result): self.filed.append((it["name"], result))
    def write(self, name, obj): self.written[name] = obj


class FakeLog:
    def __init__(self, rows):
        self.rows = rows
    def find(self, rid):
        return next((r for r in self.rows if r.get("report_id") == rid), None)
    def write(self, row, updates):
        row.update(updates)
        return True

class G:
    h = {}

NOTES = [
    ("incident-updater-IR-20261230-07-1767370000001.json", "john@winchester.wi.gov", {"updater": "sup2@winchester.wi.gov"}),
    ("incident-status-IR-20261230-07-1767370000002.json", "sup2@winchester.wi.gov", {"text": "Culvert replaced", "report_id": "IR-20261230-99"}),
    ("incident-status-IR-20261230-07-1767370000003.json", "sup1@winchester.wi.gov", {"text": "I think we should sue"}),
    ("incident-status-IR-20261230-07-1767370000004.json", "adeline@winchester.wi.gov", {"text": "Photos filed"}),
    ("agenda-ok-1767370000005.json", "chair@winchester.wi.gov", {"draft_id": "d1"}),
]
B_real = B.Board
I.B.Board = FakeBoard
try:
    rows = [{"report_id": "IR-20261230-07", "status": "Reviewed", "notes": "", "status_updates": "", "board_updater": "sup1@winchester.wi.gov",
             "reporter_name": "Pat Resident", "reporter_phone": "715-555-0100", "reporter_email": "pat@example.com", "incident_date": "12/29/2026",
             "description": "Tree on the road"}]
    log, results, board = FakeLog(rows), [], {}
    I.board_notes(G(), log, results, board)
    r = rows[0]
    check("staff changed the updater before the status notes ran", r["board_updater"] == "sup2@winchester.wi.gov")
    check("the new updater's status went in; the old updater's was refused", [l["text"] for l in B.parse_status_lines(r["status_updates"])] == ["Culvert replaced", "Photos filed"])
    check("a status goes on the report named in the file name, not in the note", I.B.parse_note_name(NOTES[1][0])[1] == "IR-20261230-07" and "Culvert" in r["status_updates"])
    check("the Clerk's notes column gets each status too", r["notes"].count("Status update from") == 2 and "Status update from sup2" in r["notes"])
    check("every incident note is filed with its result", [x[1].split(":")[0] for x in FakeBoard.inst.filed] == ["done", "done", "refused", "done"])
    check("agenda OK notes are left for agenda_items.py", all(not n.startswith("agenda-ok") for n, _ in FakeBoard.inst.filed))
    I.board_view(G(), log, board)
    out = FakeBoard.inst.written["incidents.json"]
    rep = out["reports"][0]
    check("incidents.json holds the board's view", rep["report_id"] == "IR-20261230-07" and rep["incident_date"] == "2026-12-29" and rep["updater"] == "sup2@winchester.wi.gov")
    check("incidents.json leaves out the reporter's contact details and the Clerk's notes",
          all(k not in rep for k in ("reporter_name", "reporter_phone", "reporter_email", "notes")) and "pat@example.com" not in str(out))
    check("incidents.json lists the members staff can pick", [m["email"] for m in out["members"]] == ["chair@winchester.wi.gov", "sup1@winchester.wi.gov", "sup2@winchester.wi.gov"])
finally:
    I.B.Board = B_real


# agenda_items.board_agenda: the chair's OK is recorded; anyone else's is refused; the lists are copied text only
import json
import agenda_items as A

class Resp:
    def __init__(self, v): self.v = v
    def raise_for_status(self): pass
    def json(self): return self.v

class FakeBoardA(FakeBoard):
    def path(self, *parts, **kw): return "/".join(parts)
    def _req(self, method, url, **kw):
        return Resp({"value": [{"id": "d1", "name": "Agenda_RTBM_20270114_DRAFT.docx", "webUrl": "https://x/d1", "lastModifiedDateTime": "2027-01-02T10:00:00Z", "file": {}},
                               {"id": "w", "name": "Agenda_RTBM_20270114_NOTES.docx", "file": {}}]})

class GA:
    h = {}
    def __init__(self): self.work = {A.LIST_FILE: json.dumps(lists), A.OK_FILE: json.dumps({"gone": {"name": "old"}})}; self.saved = {}
    def read_work(self, name): return (self.work.get(name), "e") if name in self.work else (None, None)
    def put_work(self, parts, data, ctype, etag=None): self.saved[parts[-1]] = json.loads(data)

NOTES = [("agenda-ok-1767370000006.json", "sup1@winchester.wi.gov", {"draft_id": "d1"}),
         ("agenda-ok-1767370000007.json", "chair@winchester.wi.gov", {"draft_id": "nope"}),
         ("agenda-ok-1767370000008.json", "chair@winchester.wi.gov", {"draft_id": "d1"}),
         ("incident-status-IR-20261230-07-1767370000009.json", "luke@winchester.wi.gov", {"text": "x"})]
A.B.Board = FakeBoardA
try:
    ga = GA()
    A.board_agenda(ga)
    fb = FakeBoardA.inst
    check("only the chair's OK on a draft that's there counts", [r.split(":")[0] for _, r in fb.filed] == ["refused", "refused", "done"])
    check("incident notes are left for incident_reports.py", all(not n.startswith("incident") for n, _ in fb.filed))
    check("the OK is kept with the chair's name; drafts gone from Next Meeting drop off", list(ga.saved[A.OK_FILE]) == ["d1"] and ga.saved[A.OK_FILE]["d1"]["by"] == "Pat Chair")
    ag = fb.written["agenda.json"]
    check("agenda.json has the draft (not the notes file) with its OK", [d["id"] for d in ag["drafts"]] == ["d1"] and ag["drafts"][0]["ok_by"] == "Pat Chair")
    check("agenda.json lists are text only", ag["priority"][0] == {"text": "Road plan", "section": "new", "for": "2027-01-14"} and "Luke" not in json.dumps(ag))
finally:
    A.B.Board = B_real

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
