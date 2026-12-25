"""Offline checks for the Teams meeting step (agenda_meeting.py and do_meeting in agenda_distribute.py).
No network, no secrets. Run from the repo root:  python tools/test_agenda_meeting.py
Needs: requests."""
import io
import os
import re
import sys
import zipfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agenda_distribute as A  # noqa: E402
import agenda_meeting as MT  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL:", what)


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RPR = '<w:rPr><w:color w:val="000000" w:themeColor="text1"/></w:rPr>'


def par(*texts, ppr='<w:pPr><w:jc w:val="center"/></w:pPr>'):
    runs = "".join(f'<w:r>{RPR}<w:t xml:space="preserve">{t}</w:t></w:r>' for t in texts)
    return f'<w:p w14:paraId="1">{ppr}{runs}</w:p>'.replace(' w14:paraId="1"', "")


def make_docx(when="Wednesday, January 6, 2027 at 10:00 AM", join="Click Here to Join Meeting \u2014 insert hyperlink", id_runs=("Meeting ID: XXX XXX XXX XXX XX  \u2022  Passcode: XXXXXXXX",)):
    body = (par("Agenda") + par("Special Town Board Meeting") + par(when)
            + par("Winchester Town Hall ", "\u2022", " 7228 CTH W, Winchester, WI 54557")
            + par("Microsoft Teams Meeting") + par(join)
            + par(*id_runs) + par("1. Call to order"))
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{body}<w:sectPr/></w:body></w:document>'
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="x/styles" Target="styles.xml"/><Relationship Id="rId9" Type="x/h" Target="https://winclerk.github.io/" TargetMode="External"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels", rels)
    return buf.getvalue()


JOIN = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_ABC%40thread.v2/0?context=%7b%22Tid%22%3a%22t%22%7d"

# names, lengths, times
check(MT.meeting_title("Agenda_RTBM_20270111_DRAFT.docx") == "Regular Town Board Meeting", "regular title")
check(MT.meeting_title("Agenda_STBM_20261223_DRAFT.docx") == "Special Town Board Meeting", "special title")
check(MT.meeting_title("Agenda_ATBM_20270411_DRAFT.docx") == "Town Board Meeting", "other title")
check(MT.clean_length(None, "Agenda_RTBM_x") == 180 and MT.clean_length("90", "Agenda_STBM_x") == 90
      and MT.clean_length(7, "Agenda_STBM_x") == 60, "lengths: defaults and allowed values only")
text = MT.docx_text(make_docx())
check(MT.meeting_start(text, datetime(2027, 1, 6)) == datetime(2027, 1, 6, 10, 0), "reads the date and time")
check(MT.meeting_start(text, datetime(2027, 1, 7)) is None, "date must match the file name")
check(MT.meeting_start("Monday, December 14, 2026 at 6:00 PM") == datetime(2026, 12, 14, 18, 0), "PM")
check(MT.meeting_start("Monday, January 11, 2027 at 12:30 PM") == datetime(2027, 1, 11, 12, 30), "12:30 PM")
check(MT.meeting_start("Monday, January 11, 2027 at 12:00 AM") == datetime(2027, 1, 11, 0, 0), "midnight")
check(MT.meeting_start("Monday, February 30, 2027 at 6:00 PM") is None, "impossible date")
check(MT.meeting_place(text) == "Winchester Town Hall, 7228 CTH W, Winchester, WI 54557", "place from the draft")
check(MT.to_utc(datetime(2026, 12, 23, 10, 0)) == datetime(2026, 12, 23, 16, 0, tzinfo=timezone.utc), "winter offset")
check(MT.to_utc(datetime(2027, 7, 12, 18, 0)) == datetime(2027, 7, 12, 23, 0, tzinfo=timezone.utc), "summer offset")
check(MT.still_placeholder(text) and not MT.still_placeholder("Meeting ID: 123 456"), "placeholder seen")

# join details from an event (town hall copy or a meeting Outlook made)
ev = {"onlineMeeting": {"joinUrl": JOIN},
      "body": {"content": '<span>Meeting ID:</span> <span>\r\n273 127 732 484 482</span><br><span>Passcode:</span> <span>Nq2XW7Ct</span>'}}
check(MT.join_details(ev) == (JOIN, "273 127 732 484 482", "Nq2XW7Ct"), "join link, ID and passcode")
check(MT.join_details({"onlineMeeting": {"joinUrl": "https://evil.example/x"}})[0] == "", "only a Teams join link")
check(MT.organizer_oid("https://teams.microsoft.com/l/meetup-join/19%3ameeting_X%40thread.v2/0?context=%7b%22Tid%22%3a%22c44a66b3-31a3-48da-8f74-ddbcc0ede07e%22%2c%22Oid%22%3a%22b412d163-9fe1-41a6-bf11-1b6690bf92ab%22%7d")
      == "b412d163-9fe1-41a6-bf11-1b6690bf92ab" and MT.organizer_oid(JOIN) == "", "organizer ID from the join link")
check(MT.join_details({"onlineMeeting": {"joinUrl": "https://teams.microsoft.com/meet/2885824531228205?p=abc"}})[0] != "", "new short Teams links too")

start = datetime(2027, 1, 6, 16, 0, tzinfo=timezone.utc)
th = {"id": "E1", "subject": "Special Town Board Meeting", "isCancelled": False,
      "start": {"dateTime": "2027-01-06T16:00:00.0000000"}, "onlineMeeting": {"joinUrl": JOIN}}
check(MT.pick_existing([th], start) == (th, None), "finds the meeting at that time")
check(MT.pick_existing([dict(th, subject="[TEST] Special Town Board Meeting")], start) == (None, None), "ignores [TEST]")
check(MT.pick_existing([dict(th, isCancelled=True)], start) == (None, None), "ignores cancelled")
check(MT.pick_existing([dict(th, start={"dateTime": "2027-01-06T16:30:00"})], start) == (None, None), "other time")
check(MT.pick_existing([dict(th, onlineMeeting=None)], start) == (None, None), "no Teams link")
two = dict(th, id="E2", onlineMeeting={"joinUrl": JOIN + "x"})
check(MT.pick_existing([th, two], start)[1] is not None, "two different meetings: asks to fix")

p = MT.event_payload("Special Town Board Meeting", datetime(2027, 1, 6, 10), 90, MT.TOWN_HALL, ["a@b.gov"], "https://x/nm")
check(p["start"]["dateTime"] == "2027-01-06T10:00:00" and p["end"]["dateTime"] == "2027-01-06T11:30:00"
      and p["isOnlineMeeting"] and p["onlineMeetingProvider"] == "teamsForBusiness"
      and p["attendees"] == [{"emailAddress": {"address": "a@b.gov"}, "type": "required"}], "event payload")
pt = MT.event_payload("Special Town Board Meeting", datetime(2027, 1, 6, 10), 90, MT.TOWN_HALL, ["a@b.gov"], "", test=True)
check(pt["attendees"] == [] and pt["subject"].startswith("[TEST] "), "test meeting invites nobody")

# filling the draft
new, why = MT.fill_join_info(make_docx(), JOIN, "273 127 732 484 482", "Nq2XW7Ct")
check(why is None, "fill: " + str(why))
z = zipfile.ZipFile(io.BytesIO(new)); doc = z.read("word/document.xml").decode(); rels = z.read("word/_rels/document.xml.rels").decode()
check("insert hyperlink" not in doc and "XXX" not in doc, "placeholders gone")
m = re.search(r'<w:hyperlink r:id="(rId\d+)"', doc)
check(m and m.group(1) == "rId10" and 'Target="' + JOIN.replace("&", "&amp;") + '"' in rels, "link added to a new relationship")
t = MT.docx_text(new)
check("Click Here to Join Meeting" in t and "Meeting ID: 273 127 732 484 482  \u2022  Passcode: Nq2XW7Ct" in t, "lines read right")
again, _ = MT.fill_join_info(new, JOIN, "111 222 333", "zz99")
check("Meeting ID: 111 222 333" in MT.docx_text(again) and MT.docx_text(again).count("Click Here") == 1, "filling twice replaces")
split = make_docx(id_runs=("Meeting ID: ", "268", " 776 520 495 ", "541", "  \u2022", "  Passcode: ", "5aE2W2AM"))
s2, _ = MT.fill_join_info(split, JOIN, "1 2 3 4 5 6 7 8", "")
check("Meeting ID: 1 2 3 4 5 6 7 8" in MT.docx_text(s2) and "Passcode" not in MT.docx_text(s2), "split runs and no passcode")
check(MT.fill_join_info(make_docx(), "https://evil.example/x", "", "")[1] == "no Teams join link", "bad link refused")
nojoin = make_docx(join="Teams link")
check(MT.fill_join_info(nojoin, JOIN, "", "")[1].startswith("the draft has no"), "no join line: refused")

# do_meeting with a fake Graph
DRAFT = "Agenda_STBM_20270106_DRAFT.docx"


class FakeGraph:
    def __init__(self, name=DRAFT, folder=A.DRAFT_FOLDER, docx=None, cal=200, existing=(), made=True, save="ok"):
        self.draft = {"id": "DRAFT0000001", "name": name, "file": {}, "eTag": "e1", "webUrl": "https://x/d",
                      "parentReference": {"path": "/drives/BOARD/root:/" + folder, "driveId": "BOARD"}}
        self.docx = docx or make_docx()
        self.cal, self.existing, self.made, self.save = cal, list(existing), made, save
        self.created, self.saved, self.puts = [], [], []

    def find_draft(self, draft_id, link):
        return self.draft

    def board_file(self, item_id):
        return self.docx, "e1"

    def calendar_ok(self):
        return self.cal

    def events_at(self, start_utc):
        return self.existing

    def event(self, event_id):
        for e in self.existing + self.created:
            if e["id"] == event_id:
                return dict(e, webLink="https://outlook/x",
                            body={"content": "Meeting ID: 999 888 777 666  Passcode: Ab12Cd"})
        return None

    def create_event(self, payload):
        self.created.append({"id": "NEW1", "subject": payload["subject"], "payload": payload,
                             "onlineMeeting": {"joinUrl": JOIN}, "webLink": "https://outlook/new",
                             "body": {"content": "Meeting ID: 123 456 789 012 34 Passcode: Xy9Zz1"}})
        return self.created[-1] if self.made else None

    def next_meeting_url(self):
        return "https://x/nm"

    def replace_board_file(self, item_id, data, etag):
        self.saved.append(data); return self.save

    def put(self, parts, data, ctype):
        self.puts.append((parts, data)); return {"webUrl": "https://x/test"}

    def set_cohosts(self, url, addresses, meeting_id=""):
        self.cohosts = (url, list(addresses)); return getattr(self, "cohost_answer", "ok")


S = A.parse_settings("To: a@b.gov\nInvite: townboard@winchester.wi.gov\nInvite: TOWNBOARD@winchester.wi.gov\nInvite: x@y.gov\n")
check(S["invite"] == ["townboard@winchester.wi.gov", "x@y.gov"] and not S["invite_problems"], "Invite lines, de-duplicated")
check(A.parse_settings("To: a@b.gov\nInvite: nobody\n")["invite_problems"], "bad Invite line")


def note(kind, **kw):
    n = {"kind": kind, "item_id": "", "draft_id": "DRAFT0000001", "draft_link": "", "subject": "", "message": "",
         "resend": False, "length_minutes": 90}
    n.update(kw); return n


ok, why = A.check_note("agenda-meeting-1797900000000.json", {"kind": "meeting", "draft_id": "DRAFT0000001", "length_minutes": 90})
check(why is None and ok["length_minutes"] == 90, "meeting note accepted")
check(A.check_note("agenda-meetingtest-1797900000000.json", {"kind": "meetingtest", "item_id": "x" * 20})[1]
      == "a Teams meeting is set up from a Word draft only", "meeting needs a draft")

g = FakeGraph(); log = {}
r = A.do_meeting(g, S, log, note("meeting"), wait=0)
check(r["result"].startswith("done: Teams meeting made, invites sent"), "made: " + r["result"])
pl = g.created[0]["payload"]
check([a["emailAddress"]["address"] for a in pl["attendees"]] == ["townboard@winchester.wi.gov", "x@y.gov"]
      and pl["subject"] == "Special Town Board Meeting" and pl["end"]["dateTime"] == "2027-01-06T11:30:00", "invites from settings")
check(g.saved and "Meeting ID: 123 456 789 012 34" in MT.docx_text(g.saved[0]), "draft saved with join details")
check(log["meetings"][0]["event_id"] == "NEW1" and r["invited"] == 2, "logged")

g = FakeGraph(existing=[{"id": "TH1", "subject": "Special Town Board Meeting", "isCancelled": False,
                         "start": {"dateTime": "2027-01-06T16:00:00"}, "onlineMeeting": {"joinUrl": JOIN}}])
r = A.do_meeting(g, S, {}, note("meeting"), wait=0)
check(r["result"].startswith("done: used the Teams meeting already") and not g.created
      and "999 888 777 666" in MT.docx_text(g.saved[0]), "uses the town hall already on the calendar; no invite")

g = FakeGraph()
r = A.do_meeting(g, S, {}, note("meetingtest"), wait=0)
check(r["result"].startswith("done: test meeting made") and g.created[0]["payload"]["attendees"] == []
      and not g.saved and g.puts and g.puts[0][0] == ("Test copies", "Agenda_STBM_20270106_TEST.docx"), "test: nobody invited, draft untouched")

# co-organizers
S2 = A.parse_settings("To: a@b.gov\nInvite: townboard@winchester.wi.gov\nCo-organizer: nicholas@winchester.wi.gov\n")
check(S2["cohosts"] == ["nicholas@winchester.wi.gov"] and S2["invite"] == ["townboard@winchester.wi.gov"], "Co-organizer line")
check(A.parse_settings("Co-organizer: nick")["invite_problems"], "bad Co-organizer line")
g = FakeGraph(); r = A.do_meeting(g, S2, {}, note("meeting"), wait=0)
check(g.cohosts == (JOIN, ["nicholas@winchester.wi.gov"]) and r["cohosts"] == "ok"
      and [a["emailAddress"]["address"] for a in g.created[0]["payload"]["attendees"]] == ["townboard@winchester.wi.gov"], "co-organizer set on a made meeting")
g = FakeGraph(); g.cohost_answer = "not_allowed"; r = A.do_meeting(g, S2, {}, note("meeting"), wait=0)
check(r["result"].startswith("done: Teams meeting made") and r["cohosts"] == "not_allowed", "no permission for roles: meeting still done, flagged")
g = FakeGraph(); A.do_meeting(g, S2, {}, note("meetingtest"), wait=0)
check(not hasattr(g, "cohosts"), "test meeting: no co-organizers")
g = FakeGraph(existing=[{"id": "TH1", "subject": "Special Town Board Meeting", "isCancelled": False,
                         "start": {"dateTime": "2027-01-06T16:00:00"}, "onlineMeeting": {"joinUrl": JOIN}}])
A.do_meeting(g, S2, {}, note("meeting"), wait=0)
check(not hasattr(g, "cohosts"), "meeting already on the calendar: roles left as they are")
lst = MT.with_cohosts([{"upn": "Nicholas@winchester.wi.gov", "role": "attendee", "identity": {"user": {"id": "1"}}},
                       {"upn": "x@y.gov", "role": "presenter", "extra": 1}], ["nicholas@winchester.wi.gov", "z@y.gov"])
check([(p["upn"], p.get("_set", False), p["role"]) for p in lst] == [("Nicholas@winchester.wi.gov", True, "attendee"),
      ("x@y.gov", False, "presenter"), ("z@y.gov", True, "attendee")] and "extra" not in lst[1], "full attendee list kept, co-organizers marked")

check(A.do_meeting(FakeGraph(cal=403), S, {}, note("meeting"), wait=0)["result"].startswith("refused: the Town's GitHub app isn't allowed"), "no permission")
g = FakeGraph()
check(A.do_meeting(g, A.parse_settings("To: a@b.gov\n"), {}, note("meeting"), wait=0)["result"].startswith("refused: add Invite:")
      and not g.created, "no Invite lines: nothing made")
check(A.do_meeting(FakeGraph(docx=make_docx(when="sometime soon")), S, {}, note("meeting"), wait=0)["result"].startswith("refused: the draft needs"), "no date line")
past = make_docx(when="Monday, December 14, 2026 at 6:00 PM")
check(A.do_meeting(FakeGraph(name="Agenda_RTBM_20261214_DRAFT.docx", docx=past), S, {}, note("meeting"), wait=0)["result"]
      .startswith("refused: the meeting time in the draft has already passed"), "past meeting")
check(A.do_meeting(FakeGraph(folder="All Town Board Files/Next Meeting"), S, {}, note("meeting"), wait=0)["result"]
      .startswith("refused: the Word draft must be in"), "only Internal Only")
check(A.do_meeting(FakeGraph(made=False), S, {}, note("meeting"), wait=0)["result"].startswith("failed: Outlook didn't make"), "create failed")
r = A.do_meeting(FakeGraph(save="locked"), S, {}, note("meeting"), wait=0)
check(r["result"].startswith("failed: the Word draft is open"), "locked draft")

print("All agenda meeting checks passed." if not fails else f"{fails} check(s) failed.")
sys.exit(1 if fails else 0)
