"""Offline checks for quorum_notices.py (no network, no secrets).
Run from the repo root:  python tools/test_quorum_notices.py
Needs: requests, python-docx. Uses a made-up template and made-up rows, never real Town data."""
import datetime as dt
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import quorum_notices as Q  # noqa: E402
from docx import Document  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails += 1


def make_template():
    d = Document()
    for t in ["NOTICE OF QUORUM", "[Board/Committee Name]", "[Day, Month DD, YYYY at H:MM AM/PM]",
              "[Meeting Location] • [Street Address, City, WI ZIP]", "",
              "Notice is hereby given, pursuant to Wis. Stat. § 19.84, that a quorum of the Winchester Town Board "
              "will be present at the following meeting: [Name of Meeting/Committee]. ", "", "AGENDA",
              "[Brief description of the meeting purpose/agenda.]", "", "", "Luke Huybrecht, Town Clerk",
              "Posted [Month DD, YYYY]", "", "Pursuant to the ADA, reasonable accommodations ..."]:
        d.add_paragraph(t)
    p = d.paragraphs[5]
    p.add_run("The Winchester Town Board will not take formal action at this meeting.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def text_of(docx):
    return "\n".join(p.text for p in Document(io.BytesIO(docx)).paragraphs)


class Resp:
    def __init__(self, obj=None, content=b"", status=200):
        self._obj, self.content, self.status_code = obj, content, status

    def json(self):
        return self._obj


class FakeGraph:
    """Just enough of Graph for quorum_notices: one site with a list, one Notices drive, a OneDrive."""

    def __init__(self, can_make_list=True):
        self.files = {}          # path in Notices -> bytes
        self.ids = {}            # item id -> path
        self.n = 0
        self.lists = {}          # list id -> {"rows": [...], "cols": set()}
        self.can_make_list = can_make_list
        self.mail = []
        self.patches = []
        self.template = make_template()
        self.calls = []

    def _id(self, path):
        for k, v in self.ids.items():
            if v == path:
                return k
        self.n += 1
        k = f"i{self.n}"
        self.ids[k] = path
        return k

    def json(self, path, **kw):
        r = self.req("GET", path, **kw)
        return None if r is None else r.json()

    def req(self, method, path, ok404=False, **kw):
        from urllib.parse import unquote
        self.calls.append((method, path))
        if method == "GET" and path.startswith("/sites/") and ":/sites/" in path:
            return Resp({"id": "SITE-" + path.rsplit("/", 1)[-1]})
        if path.endswith("/drives"):
            return Resp({"value": [{"id": "NDRIVE", "name": "Notices", "webUrl": "https://x/sites/Governance/Notices"}]})
        if path.endswith("/lists") and method == "GET":
            return Resp({"value": [{"id": k, "displayName": Q.LIST_NAME} for k in self.lists]})
        if path.endswith("/lists") and method == "POST":
            if not self.can_make_list:
                import requests
                e = requests.HTTPError("403")
                e.response = Resp(status=403)
                raise e
            self.lists["L1"] = {"rows": [], "cols": {c["name"] for c in kw["json"]["columns"]}}
            return Resp({"id": "L1"})
        if "/columns" in path:
            if method == "GET":
                lid = path.split("/lists/")[1].split("/")[0]
                return Resp({"value": [{"id": "c", "name": n} for n in self.lists[lid]["cols"]] + [{"id": "t", "name": "Title"}]})
            return Resp({})
        if "/items" in path and "/lists/" in path:
            lid = path.split("/lists/")[1].split("/")[0]
            if method == "GET":
                return Resp({"value": json.loads(json.dumps(self.lists[lid]["rows"]))})
            if method == "PATCH":
                iid = path.split("/items/")[1].split("/")[0]
                self.patches.append((iid, kw["json"]))
                for r in self.lists[lid]["rows"]:
                    if r["id"] == iid:
                        r["fields"].update(kw["json"])
                return Resp({})
        if path.startswith("/users/") and path.endswith("/drive"):
            return Resp({"id": "ODRIVE"})
        if path.startswith("/drives/ODRIVE/root:"):
            return Resp({"value": [{"id": "T1", "name": "Template_Notice_Quorum_20260903.docx",
                                    "lastModifiedDateTime": "2026-09-04"},
                                   {"id": "T0", "name": "Template_Ordinance.docx"}]})
        if path == "/drives/ODRIVE/items/T1/content":
            return Resp(content=self.template)
        if path.startswith("/drives/NDRIVE/root:/"):
            rest = unquote(path[len("/drives/NDRIVE/root:/"):])
            if rest.endswith(":/content") and method == "PUT":
                p = rest[:-len(":/content")]
                self.files[p] = kw["data"]
                return Resp({"id": self._id(p)})
            if rest.endswith(":/children") and method == "POST":
                p = rest[:-len(":/children")] + "/" + kw["json"]["name"]
                self.files[p] = None
                return Resp({"id": self._id(p)})
            if rest in self.files:
                return Resp({"id": self._id(rest)})
            if ok404:
                return None
            raise RuntimeError("missing " + rest)
        if path == "/drives/NDRIVE/root/children" and method == "POST":
            p = kw["json"]["name"]
            self.files[p] = None
            return Resp({"id": self._id(p)})
        if path.startswith("/drives/NDRIVE/items/"):
            iid = path.split("/items/")[1].split("/")[0]
            if method == "GET" and path.endswith("/content"):
                if (kw.get("params") or {}).get("format") == "pdf":
                    return Resp(content=b"%PDF-1.4 " + self.files[self.ids[iid]][:20])
                return Resp(content=self.files[self.ids[iid]])
            if method == "PATCH":
                old = self.ids[iid]
                folder = self.ids[kw["json"]["parentReference"]["id"]]
                new = folder + "/" + kw["json"]["name"]
                self.files[new] = self.files.pop(old)
                self.ids[iid] = new
                return Resp({})
        if path.startswith("/users/") and path.endswith("/sendMail"):
            self.mail.append(kw["json"]["message"])
            return Resp({})
        raise RuntimeError(f"unexpected {method} {path}")

    def add_row(self, iid, **f):
        row = {"id": iid, "createdBy": {"user": {"displayName": "Pat Example", "email": "pat@example.org"}},
               "fields": {"NoticeAction": Q.ACTION_POST, **f}}
        self.lists["L1"]["rows"].append(row)
        return row["fields"]

    def row(self, iid):
        return next(r for r in self.lists["L1"]["rows"] if r["id"] == iid)["fields"]


NOW = dt.datetime(2026, 12, 23, 20, 0, tzinfo=dt.timezone.utc)   # Dec 23, 2:00 PM Central
syncs = []


def go(g, now=NOW):
    return Q.run(g, now=now, start_sync=lambda: syncs.append(1) or True)


# ── pure helpers
check(Q.when_text(dt.datetime(2026, 10, 27, 16, 0, tzinfo=dt.timezone.utc)) ==
      "Tuesday, October 27, 2026 at 11:00 AM", "time in Central, the template's wording")
check(Q.when_text(dt.datetime(2026, 10, 27, 16, 0, tzinfo=dt.timezone.utc),
                  dt.datetime(2026, 10, 27, 17, 30, tzinfo=dt.timezone.utc)).endswith("11:00 AM to 12:30 PM"),
      "end time on the same day")
check(Q.when_text(dt.datetime(2027, 1, 14, 15, 0, tzinfo=dt.timezone.utc)).startswith("Thursday, January 14, 2027 at 9:00 AM"),
      "winter time (CST) handled")
check(Q.notice_name("MWVB Annual Meeting", dt.datetime(2026, 10, 27, 16, tzinfo=dt.timezone.utc)) ==
      "Notice_Quorum_MWVB-Annual-Meeting_20261027", "file name matches the town's pattern")
check(Q.notice_name("Quorum notice", dt.datetime(2026, 9, 9, 15, tzinfo=dt.timezone.utc)) ==
      "Notice_Quorum_20260909", "a title that only says quorum notice gives the plain name")
check(Q.notice_name('Fees & "Rates" <b>', dt.datetime(2026, 9, 9, 15, tzinfo=dt.timezone.utc)) ==
      "Notice_Quorum_Fees-Rates-B_20260909", "odd characters dropped from the file name")
check(Q.clean_block("<p>One&nbsp;line</p><p>Two</p>\n\n\n three ") == "One line\nTwo\n\nthree",
      "rich text box HTML turned into plain paragraphs")
check(Q.problems_with({}, NOW) == ["add the meeting or event name", "add when it starts", "add the place",
                                    "add what the meeting is about"], "empty row lists what to fill in")
check("the start time has already passed" in Q.problems_with({"StartTime": "2026-12-01T15:00:00Z"}, NOW),
      "past start time caught")
check(Q.action_of({"NoticeAction": "Cancel it"}) == Q.ACTION_CANCEL and Q.action_of({}) == Q.ACTION_POST,
      "what to do read, Post it by default")

word, found, left = Q.fill_template(make_template(), {
    "board": "Winchester Town Board", "when": "Tuesday, October 27, 2026 at 11:00 AM",
    "place_line": "Community Center • 5733 Airport Rd, Manitowish Waters, WI 54545",
    "meeting": 'MWVB "Annual" Meeting & Lunch <b>', "purpose": "Line one.\nLine two.",
    "signer": "Pat Example, Town Supervisor", "posted": "December 23, 2026"})
t = text_of(word)
check(not left and "[" not in t, "every placeholder filled")
check('present at the following meeting: MWVB "Annual" Meeting & Lunch <b>. The Winchester Town Board will not take formal action'
      in t, "meeting name and the no-action sentence kept, characters kept as text")
check("Line one.\nLine two." in t, "two-paragraph description kept as two paragraphs")
check("Pat Example, Town Supervisor\nPosted December 23, 2026" in t and "Luke Huybrecht" not in t,
      "signed by the board member, not the Clerk")
check("Community Center • 5733 Airport Rd" in t, "place and address on one line")
w2, _, _ = Q.fill_template(make_template(), {"board": "B", "when": "W", "place_line": "Town Hall",
                                             "meeting": "M", "purpose": "P", "signer": "S", "posted": "D"})
check("Town Hall\n" in text_of(w2) and "•" not in text_of(w2).split("\n")[3], "no address: no stray bullet")

w3, _, _ = Q.fill_template(make_template(), {"board": "B", "when": "W", "place_line": "P", "meeting": "M",
                                             "purpose": "First.\nSecond.\nThird.", "signer": "S", "posted": "D"})
d3 = Document(io.BytesIO(w3)).paragraphs
check(len(d3) < len(Document(io.BytesIO(make_template())).paragraphs) + 2, "added paragraphs offset by removed empty lines (one of each kept)")
check([p.text for p in d3 if p.text][-1].startswith("Pursuant to the ADA"), "ADA line still last")

# ── a full run
g = FakeGraph()
s = go(g)
check("L1" in g.lists and {"StartTime", "NoticeAction", "NoticeStatus"} <= g.lists["L1"]["cols"],
      "first run makes the list and its columns")
check(s["posted"] == 0 and not g.mail, "empty list: nothing posted, no email")

f = g.add_row("1", Title="MWVB Annual Meeting", Host="Visitors Bureau", StartTime="2027-01-14T17:00:00Z",
              Place="Community Center", Address="5733 Airport Rd, Manitowish Waters, WI 54545",
              Purpose="Tourism plans.", SignerTitle="Town Supervisor")
s = go(g)
pdf = "Notice_Quorum_MWVB-Annual-Meeting_20270114.pdf"
check(s["posted"] == 1 and pdf in g.files and g.files[pdf].startswith(b"%PDF"), "row posted as a PDF in Notices")
check("Internal Only/Notice_Quorum_MWVB-Annual-Meeting_20270114.docx" in g.files, "Word copy in Internal Only")
check(g.row("1").get("NoticeStatus", "").startswith("Posted ") and g.row("1").get("NoticeFile") == pdf,
      "row shows it posted and the file name")
m = g.mail[-1]
to = {r["emailAddress"]["address"] for r in m["toRecipients"]}
check(to == {"luke@winchester.wi.gov", "townboard@winchester.wi.gov", "pat@example.org"}, "emailed Clerk, board, and the board member")
check(m["attachments"][0]["name"] == pdf and "24 hours" not in m["body"]["content"], "PDF attached, no short-notice warning")
check(syncs, "portal sync started after posting")

n_mail = len(g.mail)
s = go(g)
check(s["posted"] == 0 and s["updated"] == 0 and len(g.mail) == n_mail, "second run: nothing changes, no repeat email")

g.row("1")["Purpose"] = "Tourism plans, updated."
s = go(g)
check(s["updated"] == 1 and pdf in g.files and "Updated" in g.row("1")["NoticeStatus"], "edited row updates the same file")

g.row("1")["StartTime"] = "2027-01-15T17:00:00Z"
s = go(g)
new_pdf = "Notice_Quorum_MWVB-Annual-Meeting_20270115.pdf"
check(new_pdf in g.files and pdf not in g.files and any(k.startswith("Internal Only/Taken Down/") for k in g.files),
      "new date: new file, old one put away, nothing deleted")

g.row("1")["NoticeAction"] = "Cancel it"
s = go(g)
check(s["down"] == 1 and new_pdf not in g.files and "Taken down" in g.row("1")["NoticeStatus"],
      "cancel takes the notice down")
check("taken down" in g.mail[-1]["subject"], "cancel emailed")

# short notice needs a good cause
g.add_row("2", Title="Road tour", StartTime="2026-12-24T14:00:00Z", Place="Town Hall", Purpose="Look at roads.",
          SignerTitle="Town Chair")
n_mail = len(g.mail)
s = go(g)
check(s["posted"] == 0 and "good cause" in g.row("2")["NoticeStatus"] and len(g.mail) == n_mail,
      "under 24 hours with no good cause: not posted, the row asks for it")
g.row("2")["GoodCause"] = "Storm damage on Hwy W needs a look before Friday."
s = go(g)
word = text_of(g.files["Internal Only/Notice_Quorum_Road-Tour_20261224.docx"])
check(s["posted"] == 1 and "Good cause for less than 24 hours' notice: Storm damage on Hwy W" in word,
      "good cause given: posted, and the reason is printed on the notice")
check("good cause" in g.row("2")["NoticeStatus"] and "Storm damage" in g.mail[-1]["body"]["content"],
      "row and email show it went up with a good cause")
g.add_row("2b", Title="Too late", StartTime="2026-12-23T21:00:00Z", Place="Hall", Purpose="x", GoodCause="Emergency")
s = go(g)
check("2 hours" in g.row("2b")["NoticeStatus"] and not any("Too-Late" in k for k in g.files),
      "less than 2 hours away: not posted even with a good cause")

# problems
g.add_row("3", Title="", StartTime="2026-12-01T14:00:00Z", Place="", Purpose="")
n_mail = len(g.mail)
s = go(g)
st = g.row("3")["NoticeStatus"]
check(st.startswith("Not posted yet:") and "passed" in st and len(g.mail) == n_mail, "missing parts: told on the row, no email")

# a posted notice edited inside 24 hours with no good cause stays up as it was
g.add_row("7", Title="Budget walk", StartTime="2026-12-24T15:00:00Z", Place="Hall", Purpose="Walk.")
go(g, now=dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc))
bw = "Notice_Quorum_Budget-Walk_20261224.pdf"
first = g.files.get(bw)
g.row("7")["Purpose"] = "Walk, changed."
go(g)
check(g.files.get(bw) == first and g.row("7")["NoticeStatus"].startswith("Change not posted:"),
      "late edit without good cause: old notice stays up, row says the change didn't post")
g.row("7")["NoticeAction"] = "Cancel it"
s = go(g)
check(bw not in g.files and s["down"] == 1, "it can still be cancelled after that")

# draft
g.add_row("4", Title="Draft one", StartTime="2027-02-01T14:00:00Z", Place="Hall", Purpose="x", NoticeAction="Not yet (draft)")
s = go(g)
check(s["waiting"] == 1 and not any("Draft-One" in k for k in g.files), "draft is not posted")

# deleted row
g.lists["L1"]["rows"] = [r for r in g.lists["L1"]["rows"] if r["id"] != "2"]
s = go(g)
check(s["down"] == 1 and "Notice_Quorum_Road-Tour_20261224.pdf" not in g.files, "deleted row: notice taken down")

# same name from two rows
g.add_row("5", Title="Joint meeting", StartTime="2027-03-01T15:00:00Z", Place="A", Purpose="a")
g.add_row("6", Title="Joint meeting", StartTime="2027-03-01T18:00:00Z", Place="B", Purpose="b")
go(g)
check("Notice_Quorum_Joint-Meeting_20270301.pdf" in g.files and "Notice_Quorum_Joint-Meeting_20270301-6.pdf" in g.files,
      "two rows with the same name and day get two files")

# past rows left alone
later = dt.datetime(2027, 3, 10, tzinfo=dt.timezone.utc)
g.row("5")["Purpose"] = "changed long after"
s = go(g, now=later)
check(s["updated"] == 0 and s["left"] >= 1, "rows for meetings over 2 days past are left alone")

# template problem: one email, not one per run
g2 = FakeGraph()
go(g2)
g2.add_row("1", Title="X", StartTime="2027-01-14T17:00:00Z", Place="P", Purpose="Q")
g2.template = b"not a word file"
go(g2)
go(g2)
errs = [m for m in g2.mail if "could not be posted" in m["subject"]]
check(len(errs) == 1, "a failure emails the Clerk once, then keeps retrying quietly")

# app may not make lists
g3 = FakeGraph(can_make_list=False)
go(g3)
go(g3)
check(len(g3.mail) == 1 and "Set up" in g3.mail[0]["subject"], "no permission to make the list: one setup email")

# dry run changes nothing
g4 = FakeGraph()
go(g4)
g4.add_row("1", Title="X", StartTime="2027-01-14T17:00:00Z", Place="P", Purpose="Q")
Q.DRY = True
before = dict(g4.files)
go(g4)
Q.DRY = False
check(g4.files == before and not g4.mail and not g4.patches, "dry run saves, emails and changes nothing")

# test notice: Clerk only, nothing public, list untouched
g5 = FakeGraph()
go(g5)
Q.send_test(g5, now=NOW)
tm = g5.mail[-1]
check([r["emailAddress"]["address"] for r in tm["toRecipients"]] == ["luke@winchester.wi.gov"] and "TEST" in tm["subject"],
      "test notice emails only the Clerk")
check(all(k.startswith("Internal Only/Tests") or k.startswith("Internal Only") and k.endswith("state.json") or k in ("Internal Only",)
          for k in g5.files) and any(k.endswith(".pdf") for k in g5.files if k.startswith("Internal Only/Tests/")),
      "test PDF saved only under Internal Only > Tests")
check(not g5.patches and not any(k.startswith("Notice_") for k in g5.files), "test leaves the list and Notices alone")

print("\n" + ("ALL PASS" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
