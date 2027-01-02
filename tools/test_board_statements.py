"""Board statements (Jan 2 2027): pasted text becomes a document on the Communication template; a dropped file is
kept; only the chair, supervisors and staff can send one; the Clerk's office and the sender get the email.
No network. Run: python tools/test_board_statements.py"""
import io, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from datetime import date
import board_hub as B
import board_statements as S

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


def fake_template():
    """A small stand-in with the Communication template's placeholders, tables and footer."""
    from docx import Document
    d = Document()
    d.add_paragraph("TOWN OF WINCHESTER  \u2022  INTERNAL COMMUNICATION")
    d.add_paragraph("[AUDIENCE]  \u2022  [HOW IT IS DISTRIBUTED, e.g. WITH PAYROLL]")
    d.add_paragraph("[Communication Title]")
    t = d.add_table(rows=4, cols=2)
    for r, (k, v) in zip(t.rows, [("TO", "[Recipients]"), ("FROM", "Luke Huybrecht, Town Clerk"), ("DATE", "[Month D, YYYY]"), ("SUBJECT", "[One-line summary]")]):
        r.cells[0].text, r.cells[1].text = k, v
    d.add_paragraph("[Optional opening sentence.]")
    h = d.add_paragraph(); h.add_run("1   ").bold = True; h.add_run("[TOPIC HEADING]").bold = True
    b = d.add_paragraph(); b.add_run("[Body text for this topic. Use ").italic = True; b.add_run("bold").bold = True; b.add_run(" for dates.]")
    l = d.add_paragraph(); l.add_run("[Lead-in]:").bold = True; l.add_run(" [Optional bullet.]")
    h2 = d.add_paragraph(); h2.add_run("2   "); h2.add_run("[TOPIC HEADING]")
    d.add_paragraph("[Repeat the numbered topic block as needed. Delete unused blocks.]")
    d.add_paragraph("")
    k = d.add_table(rows=1, cols=1); k.rows[0].cells[0].text = "[KEY DATES / ACTION ITEMS]\n[Item]: [What]"
    d.add_paragraph("Questions? Contact the Clerk\u2019s Office at clerk@winchester.wi.gov")
    d.add_paragraph("Luke Huybrecht")
    d.add_paragraph("Town Clerk, Town of Winchester")
    f = d.sections[0].footer
    f.paragraphs[0].text = "Town of Winchester  \u2014  Communication  \u2014  [Communication Title]"
    f.add_paragraph("Page 1 of 1  |  Internal Communication \u2014 Clerk\u2019s Office")
    out = io.BytesIO(); d.save(out)
    return out.getvalue()


# paste -> blocks
text = "Road maintenance:\nThe crew finished plowing.\nTwo culverts need work.\n\n- Salt shed at 60 percent\n* Grader blade ordered\n2) Sign posts\n\nTRANSFER STATION\nBulk day went well.\n\n# Other\nI'll be absent in February."
bl = S.blocks_of(text)
check("headings, paragraphs and bullets are found", bl == [
    ("head", "Road maintenance"), ("para", "The crew finished plowing. Two culverts need work."),
    ("bullet", "Salt shed at 60 percent"), ("bullet", "Grader blade ordered"), ("bullet", "Sign posts"),
    ("head", "TRANSFER STATION"), ("para", "Bulk day went well."), ("head", "Other"), ("para", "I'll be absent in February.")])
check("a long line ending in a colon isn't a heading", S.blocks_of("x" * 80 + ":")[0][0] == "para")
check("a sentence in the middle of a paragraph isn't a heading", [k for k, _ in S.blocks_of("First line\nNOTE WELL\nmore")] == ["para"])
check("text is cut at 20,000 characters", sum(len(t) for _, t in S.blocks_of("a" * 30000)) == S.TEXT_MAX)

# meetings and names
check("meeting date and kind", S.meeting_of({"meeting_date": "2027-01-11", "meeting_kind": "S"}) == (date(2027, 1, 11), "S")
      and S.meeting_of({"meeting_date": "2027-01-11"})[1] == "R")
check("a bad date is no meeting", S.meeting_of({"meeting_date": "2027-02-30"}) is None and S.meeting_of({}) is None)
check("meeting words", S.meeting_words(date(2027, 1, 11), "R") == "Regular meeting, January 11, 2027")
check("file name", S.file_stem(date(2027, 1, 11), "R", "supervisor", "O'Brien") == "Statement_RTBM_20270111_Supervisor-O-Brien")
check("last name from the name, else the address", S.last_name("Sam Q. One", "") == "One" and S.last_name("", "pat.chair@winchester.wi.gov") == "Chair")

# who may send
ROLES = B.clean_roles({"staff": ["luke@winchester.wi.gov"], "chair": "chair@winchester.wi.gov", "supervisors": ["sup1@winchester.wi.gov"]})
note = {"meeting_date": "2027-01-11", "text": "Hello"}
check("a supervisor can send", S.check_note(note, "sup1@winchester.wi.gov", ROLES, None)[1] is None)
check("someone without a role can't", "without a Board Hub role" in S.check_note(note, "x@y.com", ROLES, None)[1])
check("an empty statement is refused", "empty" in S.check_note({"meeting_date": "2027-01-11", "text": "  "}, "chair@winchester.wi.gov", ROLES, None)[1])
up = {"name": "statement-1767370000000-upload.docx", "createdBy": {"user": {"email": "sup1@winchester.wi.gov"}}}
fnote = {"meeting_date": "2027-01-11", "file": up["name"]}
check("a dropped file saved by the same person is taken", S.check_note(fnote, "sup1@winchester.wi.gov", ROLES, up)[1] is None)
check("a dropped file saved by someone else is refused", "someone else" in S.check_note(fnote, "chair@winchester.wi.gov", ROLES, up)[1])
check("a missing dropped file is refused", "isn't in Notes" in S.check_note(fnote, "sup1@winchester.wi.gov", ROLES, None)[1])
check("note names: statement", B.parse_note_name("statement-1767370000000.json") == ("statement", "", "1767370000000")
      and B.parse_note_name("statement-1767370000000-upload.docx") is None)

# the document
from docx import Document
out, left = S.fill_statement(fake_template(), {"meeting": "Regular meeting, January 11, 2027", "title": "Supervisor's Statement",
                              "name": "Sam One", "signer_title": "Town Supervisor", "date": "January 2, 2027",
                              "subject": "Statement for the regular meeting, January 11, 2027", "text": text})
doc = Document(io.BytesIO(out))
paras = [p.text for p in doc.paragraphs]
check("no placeholders left", left == [] and not any("[" in p for p in paras))
check("kicker, meeting line and title", paras[:3] == ["TOWN OF WINCHESTER  \u2022  STATEMENT TO THE TOWN BOARD",
                                                     "TOWN BOARD  \u2022  REGULAR MEETING, JANUARY 11, 2027", "Supervisor's Statement"])
rows = {r.cells[0].text: r.cells[1].text for r in doc.tables[0].rows}
check("TO / FROM / DATE / SUBJECT", rows == {"TO": "Town of Winchester Town Board", "FROM": "Sam One, Town Supervisor",
                                           "DATE": "January 2, 2027", "SUBJECT": "Statement for the regular meeting, January 11, 2027"})
check("the Key Dates box and Questions line are gone", len(doc.tables) == 1 and not any(p.startswith("Questions?") for p in paras))
check("headings are numbered in capitals", "1   ROAD MAINTENANCE" in paras and "2   TRANSFER STATION" in paras and "3   OTHER" in paras)
check("the statement's words are all there, in order", [p for p in paras if p][3:12] == [
    "1   ROAD MAINTENANCE", "The crew finished plowing. Two culverts need work.", "Salt shed at 60 percent", "Grader blade ordered",
    "Sign posts", "2   TRANSFER STATION", "Bulk day went well.", "3   OTHER", "I'll be absent in February."])
body = next(p for p in doc.paragraphs if p.text.startswith("The crew"))
check("body text isn't italic or bold", all(not r.italic and not r.bold for r in body.runs))
check("signed by the member", paras[-2:] == ["Sam One", "Town Supervisor, Town of Winchester"])
foot = [p.text for p in doc.sections[0].footer.paragraphs]
check("footer names the statement", foot == ["Town of Winchester  \u2014  Statement  \u2014  Supervisor's Statement",
                                             "Page 1 of 1  |  Statement to the Town Board \u2014 Sam One"])
try:
    from docx import Document as D2
    d = D2(); d.add_paragraph("nothing here"); b2 = io.BytesIO(); d.save(b2)
    S.fill_statement(b2.getvalue(), {"meeting": "m", "title": "t", "name": "n", "signer_title": "s", "date": "d", "subject": "x", "text": "y"})
    check("a template without placeholders stops", False)
except RuntimeError:
    check("a template without placeholders stops", True)

# the email goes to the Clerk's office and the sender only
sent = []
S.Q.NO_EMAIL = False
S.Q.DRY = False
class FakeBoard:
    inst = None
    def __init__(self, h):
        self.filed, self.deleted = [], []
        FakeBoard.inst = self
    def ensure(self): pass
    def roles(self): return ROLES
    def path(self, *p, **k): return "/".join(p)
    def notes(self, kinds):
        return [(("statement", "", "1"), {"id": "n1", "name": "statement-1.json", "createdBy": {"user": {"email": "sup1@winchester.wi.gov", "displayName": "Sam One"}}}),
                (("statement", "", "2"), {"id": "n2", "name": "statement-2.json", "createdBy": {"user": {"email": "x@y.com"}}})]
    def read_note(self, it): return {"meeting_date": "2027-01-11", "text": text, "title": ""}
    def _req(self, method, url, **kw):
        class R:
            def raise_for_status(s): pass
            def json(s): return {"value": []}
        self.deleted.append((method, url)); return R()
    def file_note(self, it, note, result): self.filed.append((it["name"], result, note))
class G:
    token = "t"
    def __init__(self): self.puts = []
    def req(self, method, url, **kw):
        class R:
            def __init__(s, v): s.v = v
            def json(s): return s.v
        self.puts.append(url); return R({"id": "saved" + str(len(self.puts))})
real = (S.B.Board, S.template, S.Q.to_pdf, S.Q.send_mail, S.Q.ensure_folder)
S.B.Board = FakeBoard
S.template = lambda g: fake_template()
S.Q.to_pdf = lambda g, d, i: b"%PDF-1.4 fake"
S.Q.send_mail = lambda g, to, subj, html, attach=None: sent.append((to, subj, attach and attach[0]))
S.Q.ensure_folder = lambda g, d, p: None
try:
    g = G()
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        S.run(g)
    log = buf.getvalue()
    check("the docx and the PDF are saved in Statements", any("Statement_RTBM_20270111_Supervisor-One.docx" in u for u in g.puts)
          and any("Statement_RTBM_20270111_Supervisor-One.pdf" in u for u in g.puts) and all("Next%20Meeting/Internal%20Only/Statements" in u for u in g.puts))
    check("the email goes to the Clerk's office and the sender only, with the PDF", len(sent) == 1 and
          sent[0][0] == ["clerk@winchester.wi.gov", "sup1@winchester.wi.gov"] and sent[0][2] == "Statement_RTBM_20270111_Supervisor-One.pdf")
    res = [(n, r.split(":")[0]) for n, r, _ in FakeBoard.inst.filed]
    check("the member's note is filed done; the stranger's refused", res == [("statement-1.json", "done"), ("statement-2.json", "refused")])
    check("Processed keeps no statement text", all("text" not in nt for _, _, nt in FakeBoard.inst.filed))
    check("the public log has no names or text", "Sam" not in log and "plowing" not in log and "sup1" not in log)
finally:
    S.B.Board, S.template, S.Q.to_pdf, S.Q.send_mail, S.Q.ensure_folder = real

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
