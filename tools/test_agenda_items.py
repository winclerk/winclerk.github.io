"""Offline checks for agenda_items.py (no network, no secrets).
Run from the repo root:  python tools/test_agenda_items.py
Needs: requests. Uses small made-up Word files, never real Town documents."""
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agenda_items as A  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print("FAIL:", what)


NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')


def p(text, lvl=None, num="12", bold=False, drawing=False, pid="1A2B3C4D"):
    ppr = '<w:pStyle w:val="ListParagraph"/>' if lvl is not None else ""
    if lvl is not None:
        ppr += f'<w:numPr><w:ilvl w:val="{lvl}"/><w:numId w:val="{num}"/></w:numPr>'
    rpr = "<w:rPr><w:b/><w:bCs/></w:rPr>" if bold else '<w:rPr><w:color w:val="000000"/></w:rPr>'
    draw = '<w:r><w:rPr><w:noProof/></w:rPr><w:drawing><wp:anchor xmlns:wp="x"/></w:drawing></w:r>' if drawing else ""
    run = f"<w:r>{rpr}<w:t>{text}</w:t></w:r>" if text else ""
    return f'<w:p w14:paraId="{pid}" w14:textId="77777777"><w:pPr>{ppr}</w:pPr>{draw}{run}</w:p>'


def docx(paras):
    xml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>' + "".join(paras) + "<w:sectPr/></w:body></w:document>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
        z.writestr("word/header1.xml", "<w:hdr/>")
    return buf.getvalue()


def doc_xml(data):
    return zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")


def items_of(data):
    return [(A.para_text(x), A.para_level(x)) for _, _, x in A.body_paras(doc_xml(data))]


# ── future items: formatted minutes (plain heading + bullets) ──
minutes = docx([p("31. Approval of Vouchers"), p("The vouchers were approved."), p("Future Agenda Items"),
                p("Road Bids", 0, "1"), p("Park Tree Removal", 0, "1"), p("", 0, "1"), p("Road  Bids", 0, "1"),
                p("Adjournment"), p("Meeting adjourned at 8:31 PM."), p("Something after", 0, "1")])
fi = A.future_items(minutes)
check(fi == ["Road Bids", "Park Tree Removal", "Road Bids"], f"minutes bullets read, stop at Adjournment: {fi}")

# raw notes style (numbered heading, items one level down)
notes = docx([p("Future Agenda Items", 0), p("STR committee", 1), p("detail", 2), p("Lawnmower", 1),
              p("Approval of Vouchers", 0), p("Adjournment 8:31pm", 0)])
check(A.future_items(notes) == ["STR committee", "Lawnmower"], "numbered heading: only the next level, stop at next heading")
check(A.future_items(docx([p("Adjournment")])) == [], "no heading: no items")
check(A.future_items(docx([p("9. Future Agenda Items:"), p("• Typed bullet")]))  == [], "plain heading + plain text line: no list, nothing read")

# ── names, keys, ids ──
check(A.minutes_key("Minutes_RTBM_20261214_DRAFT.docx") == ("RTBM_20261214", True), "draft minutes key")
check(A.minutes_key("Minutes_STBM_20261223.docx") == ("STBM_20261223", False), "final minutes key")
check(A.minutes_key("Minutes_RTBM_20261214_NOTES.docx") is None, "raw notes never read")
check(A.minutes_key("Minutes_RTBM_20261214_DRAFT.pdf") is None, "PDF not read")
check(A.norm("Winchester 125th – FD/EMS!") == "winchester 125th fd ems", "norm")
check(A.item_id("RTBM_20261214", "Park Tree Removal") == A.item_id("RTBM_20261214", "park tree removal."), "id ignores case/punctuation")
check(A.clean_text("  • Road   bids ") == "Road bids", "clean bullet and spaces")
check(len(A.clean_text("x" * 500)) == A.MAX_TEXT, "long text cut")

# ── which meetings to read ──
found = {"RTBM_20261109": {}, "RTBM_20261214": {}, "STBM_20261202": {}}
check(A.meetings_to_read({}, found) == ["RTBM_20261214"], "first run: newest only")
inbox = {"meetings": {"RTBM_20261214": {}}}
found2 = dict(found, STBM_20261223={}, RTBM_20270111={})
check(A.meetings_to_read(inbox, found2) == ["STBM_20261223", "RTBM_20270111"], "later runs: only newer, oldest first")
check(A.meetings_to_read(inbox, {}) == [], "nothing found")
inbox = {}
n = A.merge_meeting(inbox, "RTBM_20261214", "Minutes_RTBM_20261214_DRAFT.docx", fi, now="2026-12-22T00:00:00Z")
check(n == 2 and [r["text"] for r in inbox["meetings"]["RTBM_20261214"]["items"]] == ["Road Bids", "Park Tree Removal"], "merge drops repeats")
for i in range(30):
    A.merge_meeting(inbox, f"RTBM_2027{i:04d}", "x", ["a"])
check(len(inbox["meetings"]) == A.KEEP_MEETINGS and "RTBM_20261214" not in inbox["meetings"], "inbox keeps the newest meetings")

# ── notes from the hub ──
good = {"kind": "items", "draft_id": "01A4XDPT47M3ZTUEE2EJAY3M7C7UMT6DAC",
        "items": [{"id": "abc123", "text": " Park tree removal ", "section": "new"}, {"id": "x y", "text": "bad id"},
                  {"id": "d2", "text": "", "section": "discussion"}, {"id": "e3", "text": "Lawnmower", "section": "weird"}]}
c, why = A.check_note("items-1766371200000.json", good)
check(why is None and [i["id"] for i in c["items"]] == ["abc123", "e3"], f"note checked: {why} {c}")
check(c["items"][0] == {"id": "abc123", "text": "Park tree removal", "section": "new"} and c["items"][1]["section"] == "discussion", "note sections")
check(A.check_note("agenda-send-1.json", good)[1] == "not an items note", "other notes refused")
check(A.check_note("items-1766371200000.json", dict(good, draft_id="../x"))[1] is not None, "bad draft id refused")
check(A.check_note("items-1766371200000.json", dict(good, items=[]))[1] is not None, "empty refused")
check(A.parent_path({"parentReference": {"path": "/drives/b!x/root:/All%20Town%20Board%20Files/Next%20Meeting/Internal%20Only"}})
      == A.DRAFT_FOLDER, "parent path")

# ── putting items in a draft ──
agenda = docx([p("Public Comments", 0, bold=True),
               p("Discussion/possible action on:", 0, bold=True), p("[Agenda item]", 1, pid="AAAA0001"),
               p("[Agenda item]", 1), p("[Agenda item]", 1), p(""),
               p("New Business:", 0, bold=True), p("[New business item]", 1, drawing=True), p("[New business item]", 1),
               p(""), p("Future Agenda Items", 0, bold=True), p("Adjournment", 0, bold=True)])
its = [{"id": "a", "text": "Road bids & <quotes>", "section": "discussion"},
       {"id": "b", "text": "Park tree removal", "section": "discussion"},
       {"id": "c", "text": "Lawnmower", "section": "new"},
       {"id": "d", "text": "PUBLIC comments!", "section": "discussion"}]
out, rep = A.add_to_draft(agenda, its)
got = items_of(out)
texts = [t for t, _ in got if t]
check(rep["added"] == ["a", "b", "c"] and rep["skipped"] == {"d": "already on the agenda"}, f"report {rep}")
check(texts == ["Public Comments", "Discussion/possible action on:", "Road bids & <quotes>", "Park tree removal",
                "New Business:", "Lawnmower", "Future Agenda Items", "Adjournment"], f"placeholders filled/removed: {texts}")
x = doc_xml(out)
check(x.count("<w:drawing>") == 1, "picture on the New Business placeholder kept")
check("Road bids &amp; &lt;quotes&gt;" in x, "text escaped")
check(all(lv == (1, "12") for t, lv in got if t in ("Road bids & <quotes>", "Park tree removal", "Lawnmower")), "items at level 2 of the agenda list")
z = zipfile.ZipFile(io.BytesIO(out))
check(z.read("word/header1.xml") == b"<w:hdr/>", "other parts untouched")

# more items than placeholders: new lines after the last item, without the Word ids or pictures
many = [{"id": f"i{n}", "text": f"Item {n}", "section": "new"} for n in range(4)]
out2, rep2 = A.add_to_draft(agenda, many)
t2 = [t for t, _ in items_of(out2) if t]
check(t2[t2.index("New Business:") + 1:t2.index("Future Agenda Items")] == ["Item 0", "Item 1", "Item 2", "Item 3"], f"overflow appended: {t2}")
x2 = doc_xml(out2)
check(x2.count("<w:drawing>") == 1 and x2.count('w14:paraId="1A2B3C4D"') == 11 and x2.count('<w:p ') + x2.count('<w:p>') == 14, "clones carry no picture and no duplicate paragraph ids")
check(t2[t2.index("Discussion/possible action on:") + 1] == "[Agenda item]", "a section with no new items is left alone")

# existing typed items: new ones go after them, nothing duplicated
typed = docx([p("Discussion/possible action on:", 0, bold=True), p("Short-Term Rentals", 1), p("Committee status", 2),
              p("Vehicle devices", 1), p(""), p("Adjournment", 0)])
out3, rep3 = A.add_to_draft(typed, [{"id": "a", "text": "Lawnmower", "section": "new"}, {"id": "b", "text": "vehicle devices", "section": "discussion"}])
t3 = [t for t, _ in items_of(out3) if t]
check(t3 == ["Discussion/possible action on:", "Short-Term Rentals", "Committee status", "Vehicle devices", "Lawnmower", "Adjournment"], f"appended after sub-items: {t3}")
check(rep3["fallback"] == ["a"] and rep3["skipped"] == {"b": "already on the agenda"}, "no New Business heading: goes under Discussion")

# nothing new: no file to save
none, rep4 = A.add_to_draft(typed, [{"id": "b", "text": "Vehicle devices", "section": "discussion"}])
check(none is None and not rep4["added"], "nothing to add -> nothing saved")
try:
    A.add_to_draft(docx([p("Adjournment", 0)]), its)
    check(False, "no Discussion heading should raise")
except ValueError:
    pass

# ── scheduled items ──
lists = {"priority": [{"id": "s1", "text": "Road bids", "section": "new", "meeting": {"date": "2027-02-08", "time": "18:00", "kind": "regular"}},
                      {"id": "s2", "text": "No date"},
                      {"id": "s3", "text": "Bad date", "meeting": {"date": "Feb 8"}}],
         "future": [{"id": "s4", "text": "Special one", "meeting": {"date": "2027-02-08", "kind": "special"}},
                    {"id": "s5", "text": "Done already", "meeting": {"date": "2027-02-08"}}]}
sch = A.scheduled_items(lists, {"placed": {"s5": {}}})
check([s["id"] for s in sch] == ["s1", "s4"] and sch[0]["section"] == "new" and sch[1]["kind"] == "special", f"scheduled items: {sch}")
check(A.scheduled_items("junk", None) == [], "junk lists")
drafts = [{"name": "Agenda_RTBM_20270208_DRAFT.docx", "id": "r"}, {"name": "Agenda_STBM_20270208_DRAFT.docx", "id": "s"},
          {"name": "Agenda_RTBM_20270308_DRAFT.docx", "id": "m"}]
check(A.draft_for(drafts, "2027-02-08", "regular")["id"] == "r" and A.draft_for(drafts, "2027-02-08", "special")["id"] == "s", "draft by date and kind")
check(A.draft_for(drafts[2:], "2027-03-08", "special")["id"] == "m", "kind is only a preference")
check(A.draft_for(drafts, "2027-04-12", "regular") is None, "no draft yet")

print("agenda_items tests:", "all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
