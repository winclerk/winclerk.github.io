"""Offline checks for agenda_distribute.py (no network, no secrets).
Run from the repo root:  python tools/test_agenda_distribute.py
Needs: requests, pypdf, reportlab."""
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agenda_distribute as A  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL:", what)


# settings
s = A.parse_settings("""# comment
To: townboard@winchester.wi.gov
To: TOWNBOARD@winchester.wi.gov
To: someone@library.example.org
CC: reporter@paper.example.com
CC: someone@library.example.org
Copies to print: 12
Print two-sided: yes
Signature: Pat Clerk
Signature: Book | https://example.com/book?a&b
""")
check(s["to"] == ["townboard@winchester.wi.gov", "someone@library.example.org"], "To de-duplicated")
check(s["cc"] == ["reporter@paper.example.com"], "CC drops an address already in To")
check(s["copies"] == 12 and s["two_sided"] is True and not s["problems"], "copies / two-sided / no problems")
bad = A.parse_settings("To: ADELINE-ADDRESS-NEEDED\nCopies to print: 500\n")
check(len(bad["problems"]) == 2, "placeholder address and too many copies are problems")
check(A.parse_settings("")["problems"] == ["no To address"], "empty settings: no To")

# notes
ok, why = A.check_note("agenda-send-1765555555555.json",
                       {"kind": "send", "item_id": "01A4XDPT4I3LJR6FEZCVAYQFGP343MNZG3", "subject": " Hi  there ",
                        "message": "a\r\nb", "to": ["evil@example.com"]})
check(why is None and ok["subject"] == "Hi there" and ok["message"] == "a\nb" and "to" not in ok, "good note; recipients ignored")
check(A.check_note("agenda-send-1.json", {"kind": "send", "item_id": "x" * 20})[1] == "unknown file name", "short stamp refused")
check(A.check_note("agenda-test-1765555555555.json", {"kind": "send", "item_id": "x" * 20})[1] == "kind does not match the file name", "kind mismatch")
check(A.check_note("agenda-test-1765555555555.json", {"kind": "test", "item_id": "../x"})[1] == "missing agenda file", "bad item id")
check(A.check_note("agenda-test-1765555555555.json", {"kind": "test", "item_id": "x" * 20, "subject": "s" * 200})[1] == "subject is too long", "long subject")
check(A.check_note("agenda-send-1765555555555.json", {"kind": "send", "item_id": "x" * 20, "resend": "yes"})[0]["resend"] is False, "resend must be true exactly")

# names, subjects, places
check(A.default_subject("Agenda_RTBM_20261109.pdf") == "Winchester Agenda - 11/9/26", "subject like the Clerk's")
check(A.default_subject("Agenda_STBM_20261202.pdf") == "Winchester Special Meeting Agenda - 12/2/26", "special meeting subject")
check(A.default_subject("Agenda.pdf") == "Winchester Agenda", "no date")
check(A.is_agenda("Agenda_RTBM_20261214.pdf") and A.is_agenda("Agenda_20260511.pdf"), "agenda names")
check(not A.is_agenda("Template_Agenda_RTBM_20261007.pdf") and not A.is_agenda("Agenda_RTBM_20261214.docx")
      and not A.is_agenda("Minutes_RTBM_20261109.pdf") and not A.is_agenda("Agenda_Template.pdf"), "non-agendas refused")
nm = {"parentReference": {"path": "/drives/b!x/root:/All%20Town%20Board%20Files/Next%20Meeting"}}
prev = {"parentReference": {"path": "/drives/b!x/root:/All Town Board Files/Previous Regular Meetings/RTBM_20261109"}}
other = {"parentReference": {"path": "/drives/b!x/root:/Internal Stuff"}}
check(A.where_ok("send", nm) and not A.where_ok("send", prev), "real send only from Next Meeting")
check(A.where_ok("test", prev) and A.where_ok("print", nm) and not A.where_ok("test", other), "test/print anywhere in board files")
check(A.default_message(datetime(2026, 1, 1, 9)).startswith("Good morning,")
      and A.default_message(datetime(2026, 1, 1, 14)).startswith("Good afternoon,"), "greeting by time")

# html is escaped; only https links
h = A.email_html("<b>x</b>\nline2", ["Pat <Clerk>", "Town Clerk", "Book | https://example.com/a?b&c", "Bad | javascript:alert(1)"])
check("&lt;b&gt;x&lt;/b&gt;<br>line2" in h and "<b>Pat &lt;Clerk&gt;</b>" in h, "message and name escaped")
check('href="https://example.com/a?b&amp;c"' in h and "javascript" not in h, "only https links")
h2 = A.email_html("hi", ["Pat", "Clerk", "pat@example.gov", "Book | https://example.com/b"])
check("font-family:Electrolize" in h2 and 'href="mailto:pat@example.gov"' in h2, "signature font and email link")
check("font-family:Electrolize" not in h2.split("</div>")[0], "message stays in Aptos")

# sent log
item = {"id": "A1", "cTag": "c1"}
log = {"sends": [{"kind": "send", "item_id": "A1", "version": "c1", "sent_central": "Dec 12"}]}
check(A.already_sent(log, item) and not A.already_sent(log, {"id": "A1", "cTag": "c2"}), "same version only")
check(not A.already_sent({"sends": [{"kind": "test", "item_id": "A1", "version": "c1"}]}, item), "a test doesn't count")

# print set
from reportlab.pdfgen import canvas  # noqa: E402
from pypdf import PdfReader  # noqa: E402


def pdf(pages):
    b = io.BytesIO()
    c = canvas.Canvas(b)
    for i in range(pages):
        c.drawString(72, 720, f"page {i + 1}")
        c.showPage()
    c.save()
    return b.getvalue()


one = pdf(1)
out, n = A.build_print_set(one, 12)
check(n == 1 and len(PdfReader(io.BytesIO(out)).pages) == 12, "12 copies of 1 page")
out, n = A.build_print_set(one, 12, two_sided=True)
check(len(PdfReader(io.BytesIO(out)).pages) == 23, "two-sided pads between copies")
out, n = A.build_print_set(pdf(2), 3, two_sided=True)
check(len(PdfReader(io.BytesIO(out)).pages) == 6, "even pages need no padding")
check(len(out) < len(pdf(2)) * 4, "copies share page content (small file)")
check(A.print_name("Agenda_RTBM_20261214.pdf", 12) == "Print set - Agenda_RTBM_20261214 (12 copies).pdf", "print set name")

# ── Word drafts ───────────────────────────────────────────────────────
check(A.draft_final("Agenda_RTBM_20261214_DRAFT.docx") == "Agenda_RTBM_20261214", "draft name -> final")
check(A.draft_final("agenda_stbm_20261202_draft.docx") == "agenda_stbm_20261202", "lower case draft")
check(A.draft_final("Agenda_RTBM_20261214.docx") == "Agenda_RTBM_20261214", "already renamed is fine")
check(A.draft_final("Template_Agenda_RTBM_20261007.docx") is None and A.draft_final("Agenda_RTBM_20261214_DRAFT.pdf") is None
      and A.draft_final("Minutes_RTBM_20261214_NOTES.docx") is None, "non-drafts refused")
L = "https://townofwinchester54557.sharepoint.com/:w:/r/_layouts/15/Doc.aspx?sourcedoc=%7BAB%7D&file=Agenda_RTBM_20261214_DRAFT.docx&action=default"
check(A.draft_link_ok(L) and A.name_from_link(L) == "Agenda_RTBM_20261214_DRAFT.docx", "Word address-bar link")
P = "https://townofwinchester54557.sharepoint.com/Shared%20Documents/All%20Town%20Board%20Files/Next%20Meeting/Internal%20Only/Agenda_RTBM_20261214_DRAFT.docx"
check(A.name_from_link(P) == "Agenda_RTBM_20261214_DRAFT.docx", "path link")
check(A.name_from_link("https://townofwinchester54557.sharepoint.com/:w:/s/TownBoard/EabcDEF?e=xyz") == "", "sharing link has no name")
check(not A.draft_link_ok("https://evil.example.com/x.docx") and not A.draft_link_ok("http://townofwinchester54557.sharepoint.com/x")
      and not A.draft_link_ok("https://townofwinchester54557.sharepoint.com.evil.com/x"), "only Town https links")
ok, why = A.check_note("agenda-send-1765555555555.json", {"kind": "send", "draft_link": L})
check(why is None and ok["draft_link"] == L and ok["item_id"] == "", "note with a link")
check(A.check_note("agenda-send-1765555555555.json", {"kind": "send", "draft_link": "https://evil.example.com/a"})[1]
      == "the link isn't a Town SharePoint link", "bad link refused")
check(A.check_note("agenda-send-1765555555555.json", {"kind": "send", "draft_id": "../x"})[1] == "missing Word draft", "bad draft id")


class FakeGraph:
    board_drive = "BOARD"

    def __init__(self, name="Agenda_RTBM_20261214_DRAFT.docx", folder=A.DRAFT_FOLDER, pdf=b"%PDF-1.4 x", clash=False, mail_ok=True):
        self.draft = {"id": "DRAFT0000001", "name": name, "file": {}, "cTag": "c1", "webUrl": "https://x/d",
                      "parentReference": {"path": "/drives/BOARD/root:/" + folder, "driveId": "BOARD"}}
        self.pdf, self.clash, self.mail_ok = pdf, clash, mail_ok
        self.renamed, self.saved, self.mails, self.puts = [], [], [], []

    def find_draft(self, draft_id, link):
        return self.draft if draft_id == "DRAFT0000001" or link else None

    def board_item(self, path, by_path=False):
        if self.clash and path.endswith("Agenda_RTBM_20261214.docx"):
            return {"id": "OTHER000001", "name": "Agenda_RTBM_20261214.docx"}
        return None

    def as_pdf(self, item_id):
        return self.pdf

    def rename_board(self, item_id, new):
        self.renamed.append(new); return True

    def save_to_next_meeting(self, name, data):
        self.saved.append(name); return {"id": "PDF00000001", "name": name, "cTag": "p1", "webUrl": "https://x/p"}

    def send_mail(self, to, cc, subject, html, filename, data):
        self.mails.append((tuple(to), tuple(cc), subject, filename)); return self.mail_ok

    def put(self, parts, data, ctype):
        self.puts.append(parts); return {"webUrl": "https://x/print"}


S = A.parse_settings("To: a@b.gov\nTo: c@d.org\nCC: e@f.com\nCopies to print: 2\n")
from reportlab.pdfgen import canvas  # noqa: E402
buf = io.BytesIO(); cv = canvas.Canvas(buf); cv.drawString(72, 720, "Agenda"); cv.showPage(); cv.save()
REAL = buf.getvalue()


def note(kind, **kw):
    n = {"kind": kind, "item_id": "", "draft_id": "DRAFT0000001", "draft_link": "", "subject": "", "message": "", "resend": False}
    n.update(kw); return n


g = FakeGraph(pdf=REAL); log = {}
r = A.do_note(g, S, log, note("send"))
check(r["result"] == "done: published and sent", "draft send: " + r["result"])
check(g.renamed == ["Agenda_RTBM_20261214.docx"] and g.saved == ["Agenda_RTBM_20261214.pdf"], "renamed and saved in Next Meeting")
check(g.mails and g.mails[0][0] == ("a@b.gov", "c@d.org") and g.mails[0][1] == ("e@f.com",)
      and g.mails[0][3] == "Agenda_RTBM_20261214.pdf" and g.mails[0][2] == "Winchester Agenda - 12/14/26", "emailed the PDF to the settings people")
check(r.get("print_url") and r.get("copies") == 2, "print set made")
check(log["sends"][-1]["draft_id"] == "DRAFT0000001" and log["sends"][-1]["draft_version"] == "c1", "log keeps the draft version")
g2 = FakeGraph(pdf=REAL)
r2 = A.do_note(g2, S, log, note("send"))
check(r2["result"].startswith("refused: this version of the draft was already sent") and not g2.renamed and not g2.mails, "same draft twice refused")
r2b = A.do_note(FakeGraph(pdf=REAL), S, log, note("send", resend=True))
check(r2b["result"] == "done: published and sent", "resend allowed")
g3 = FakeGraph(pdf=REAL)
r3 = A.do_note(g3, S, {}, note("test"))
check(r3["result"] == "done: test sent to the Clerk" and not g3.renamed and not g3.saved
      and g3.mails[0][0] == (A.SEND_FROM,) and g3.mails[0][2].startswith("[TEST] "), "draft test: only the Clerk, nothing renamed")
g4 = FakeGraph(folder="All Town Board Files/Next Meeting", pdf=REAL)
check(A.do_note(g4, S, {}, note("send"))["result"] == "refused: the Word draft must be in Next Meeting > Internal Only" and not g4.mails, "outside Internal Only refused")
g5 = FakeGraph(name="Minutes_RTBM_20261214_NOTES.docx", pdf=REAL)
check(A.do_note(g5, S, {}, note("send"))["result"].startswith("refused: the Word file's name"), "wrong name refused")
g6 = FakeGraph(clash=True, pdf=REAL)
r6 = A.do_note(g6, S, {}, note("send"))
check(r6["result"].startswith("refused: Internal Only already has") and not g6.renamed and not g6.saved, "name clash refused before any change")
g7 = FakeGraph(pdf=b"<html>")
r7 = A.do_note(g7, S, {}, note("send"))
check(r7["result"].startswith("failed: Microsoft couldn't turn") and not g7.renamed, "conversion failure changes nothing")
bad_s = A.parse_settings("")
g8 = FakeGraph(pdf=REAL)
check(A.do_note(g8, bad_s, {}, note("send"))["result"].startswith("refused: fix Agenda email settings") and not g8.renamed, "bad settings: nothing renamed")
g9 = FakeGraph(name="Agenda_RTBM_20261214.docx", pdf=REAL)
r9 = A.do_note(g9, S, {}, note("send"))
check(r9["result"] == "done: published and sent" and not g9.renamed and g9.saved, "already-renamed draft publishes without a rename")
g10 = FakeGraph(pdf=REAL, mail_ok=False)
r10 = A.do_note(g10, S, {}, note("send"))
check(r10["result"].startswith("failed: the PDF is saved in Next Meeting"), "mail failure after publishing says so")

print("All agenda_distribute checks passed." if not fails else f"{fails} check(s) failed.")
sys.exit(1 if fails else 0)
