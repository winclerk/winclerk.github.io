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

print("All agenda_distribute checks passed." if not fails else f"{fails} check(s) failed.")
sys.exit(1 if fails else 0)
