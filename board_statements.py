"""board_statements.py: the chair's and supervisors' statements before a Town Board meeting.

Luke, Jan 2, 2027: "Supervisors/chair: submit their statements prior to the meeting; should offer the option to
drag and drop their own file or copy and paste into a block that'll format it into a document".

HOW IT WORKS
  1. On the Town Board page of the staff Hub (hub/board/) a member picks the meeting and either drops in their own
     file (Word, PDF, OpenDocument, RTF or text) or pastes their statement. The page saves it in
     Town Board site > All Town Board Files > Board Hub - Internal Only > Notes as statement-<time>.json, with a
     dropped file beside it as statement-<time>-upload.<ext>.
  2. This script (run by the "Quorum notices" workflow, every 30 minutes, 6 AM to 10 PM Central) checks who saved
     it (SharePoint's own record, against Board Hub roles.json), then files it in
     Next Meeting > Internal Only > Statements as Statement_<R|S>TBM_<YYYYMMDD>_<Role>-<Last name>:
       - pasted text becomes a Word document on the Town's newest Communication template (TEMPLATES >
         Template_Communication_<date>.docx), with a PDF made from it;
       - a dropped file is kept as it is, with a PDF made from it (a PDF is kept as the PDF).
     A second statement from the same member for the same meeting replaces the first.
  3. It emails the PDF to the Clerk's office and to the member. Nobody else: board members don't see each other's
     statements before the meeting. The Clerk decides when a statement goes in the meeting's packet.

No Claude, no credits. PUBLIC repo: logs show counts and results only, never names, addresses or text.
Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET; DRY_RUN=1; NO_EMAIL=1.
"""
import copy
import io
import re
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import board_hub as B
import quorum_notices as Q

CENTRAL = ZoneInfo("America/Chicago")
DEST = "All Town Board Files/Next Meeting/Internal Only/Statements"
TEMPLATE_START = "Template_Communication_2"      # the dated templates only (not _YYYYMMDD)
CLERK_OFFICE = "clerk@winchester.wi.gov"
TEXT_MAX = 20000
UPLOAD_RE = re.compile(r"^statement-(\d{10,15})-upload\.(docx|doc|pdf|odt|rtf|txt)$", re.IGNORECASE)
TITLES = {"chair": "Town Chair", "supervisor": "Town Supervisor", "staff": "Town Clerk"}
ROLE_WORD = {"chair": "Chair", "supervisor": "Supervisor", "staff": "Clerk"}


# ── Pure helpers (tested in tools/test_board_statements.py) ───────────
def meeting_of(note):
    """(date, 'R'|'S') or None."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(note.get("meeting_date") or ""))
    if not m:
        return None
    try:
        d = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return d, ("S" if str(note.get("meeting_kind") or "").lower().startswith("s") else "R")


def meeting_words(d, kind):
    return f"{'Special' if kind == 'S' else 'Regular'} meeting, {d.strftime('%B')} {d.day}, {d.year}"


def file_stem(d, kind, role, last):
    last = re.sub(r"[^A-Za-z0-9]+", "-", last or "").strip("-") or "Member"
    return f"Statement_{kind}TBM_{d.strftime('%Y%m%d')}_{ROLE_WORD.get(role, 'Member')}-{last}"


def last_name(name, email):
    n = str(name or "").strip()
    if n:
        return n.split()[-1]
    return str(email or "").split("@")[0].split(".")[-1].capitalize()


HEAD_RE = re.compile(r"^(#{1,3}\s*)?(.{2,70}?)(:)?$")
BULLET_RE = re.compile(r"^\s*(?:[-*\u2022\u25aa\u2013]|\d{1,2}[.)])\s+(.*)$")


def blocks_of(text):
    """Pasted text -> [('head'|'para'|'bullet', text)]. Lines run together into paragraphs; a blank line ends one.
       A short line that starts a paragraph and starts with #, ends with a colon or is in capitals is a heading."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")[:TEXT_MAX]
    out, para = [], []

    def flush():
        if para:
            out.append(("para", " ".join(para)))
            para.clear()
    for raw in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if not line:
            flush()
            continue
        b = BULLET_RE.match(line)
        if b and b.group(1).strip():
            flush()
            out.append(("bullet", b.group(1).strip()))
            continue
        letters = re.sub(r"[^A-Za-z]", "", line)
        if not para and len(line) <= 70 and (line.startswith("#") or (line.endswith(":") and len(line) > 2)
                                          or (len(letters) >= 3 and letters.isupper())):
            out.append(("head", line.lstrip("#").strip().rstrip(":").strip()))
            continue
        para.append(line)
    flush()
    return out


def _set(p, text):
    runs = p.runs
    if not runs:
        p.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def fill_statement(docx_bytes, v):
    """The Communication template filled in. v: meeting, title, name, signer_title, date, subject, text."""
    from docx import Document
    from docx.text.paragraph import Paragraph
    doc = Document(io.BytesIO(docx_bytes))
    P = list(doc.paragraphs)
    find = lambda pat: next((p for p in P if re.search(pat, p.text)), None)
    kicker, audience, title = find(r"INTERNAL COMMUNICATION"), find(r"^\[AUDIENCE\]"), find(r"^\[Communication Title\]")
    opening, body = find(r"^\[Optional opening"), find(r"^\[Body text")
    head = find(r"\[TOPIC HEADING\]")
    bullet = find(r"^\[Lead-in\]")
    questions = find(r"^Questions\? Contact")
    if not all([kicker, audience, title, body, head, bullet]):
        raise RuntimeError("the Communication template has changed: placeholders not found")
    _set(kicker, kicker.text.replace("INTERNAL COMMUNICATION", "STATEMENT TO THE TOWN BOARD"))
    _set(audience, "TOWN BOARD  \u2022  " + v["meeting"].upper())
    _set(title, v["title"])
    # TO / FROM / DATE / SUBJECT
    rows = {"TO": "Town of Winchester Town Board", "FROM": f"{v['name']}, {v['signer_title']}", "DATE": v["date"], "SUBJECT": v["subject"]}
    tables = list(doc.tables)
    for t in tables:
        for r in t.rows:
            k = r.cells[0].text.strip().upper()
            if k in rows and len(r.cells) > 1:
                _set(r.cells[1].paragraphs[0], rows[k])
    # the Key Dates box and the Questions line aren't used (the Town memo style, Dec 28 2026)
    for t in tables:
        if "KEY DATES" in t.rows[0].cells[0].text.upper():
            t._tbl.getparent().remove(t._tbl)
    if questions is not None:
        questions._p.getparent().remove(questions._p)
    # the body: built from copies of the template's heading, body and bullet paragraphs
    protos = {"head": copy.deepcopy(head._p), "para": copy.deepcopy(body._p), "bullet": copy.deepcopy(bullet._p)}
    anchor = opening._p if opening is not None else body._p.getprevious()
    n = 0
    for kind, txt in blocks_of(v["text"]) or [("para", "")]:
        el = copy.deepcopy(protos[kind])
        anchor.addnext(el)
        anchor = el
        p = Paragraph(el, body._parent)
        if kind == "head":
            n += 1
            p.runs[0].text = f"{n}   "
            p.runs[1].text = txt.upper()
            for r in p.runs[2:]:
                r._r.getparent().remove(r._r)
        else:
            _set(p, txt)
            if p.runs:
                p.runs[0].bold = None
                p.runs[0].italic = None        # the template's sample text is italic; a statement isn't
    for p in [opening, head, body, bullet] + [x for x in P if re.search(r"^\[Repeat the numbered|\[TOPIC HEADING\]", x.text)]:
        if p is not None and p._p.getparent() is not None:
            p._p.getparent().remove(p._p)
    # footer: "Town of Winchester — Communication — [Communication Title]" and "... | Internal Communication — Clerk's Office"
    for sec in doc.sections:
        for part in (sec.footer, sec.first_page_footer, sec.even_page_footer):
            for p in part.paragraphs:
                for r in p.runs:
                    if "[Communication Title]" in r.text:
                        r.text = r.text.replace("Communication  \u2014  [Communication Title]", "Statement  \u2014  " + v["title"]).replace("[Communication Title]", v["title"])
                    if "Internal Communication" in r.text:
                        r.text = re.sub(r"Internal Communication \u2014 Clerk\u2019s Office", "Statement to the Town Board \u2014 " + v["name"], r.text)
    # signature
    P = list(doc.paragraphs)
    for i, p in enumerate(P):
        if p.text.strip() == "Luke Huybrecht" and i + 1 < len(P) and "Town of Winchester" in P[i + 1].text:
            _set(p, v["name"])
            _set(P[i + 1], f"{v['signer_title']}, Town of Winchester")
            break
    texts = [p.text for p in doc.paragraphs] + [p.text for sec in doc.sections for part in (sec.footer, sec.first_page_footer) for p in part.paragraphs]
    leftover = [t for t in texts if re.search(r"\[[A-Za-z][^\]]*\]", t)]
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), leftover


def check_note(note, by_email, roles, upload):
    """(meeting (date, kind), None) or (None, why refused). upload: the dropped file's item or None."""
    who = B.role_of(roles, by_email)
    if who not in ("chair", "supervisor", "staff"):
        return None, "refused: saved by someone without a Board Hub role"
    m = meeting_of(note)
    if not m:
        return None, "refused: no meeting date"
    if note.get("file"):
        if not upload:
            return None, "refused: the dropped file isn't in Notes"
        if B.saved_by(upload)[0] != by_email:
            return None, "refused: the dropped file was saved by someone else"
    elif not str(note.get("text") or "").strip():
        return None, "refused: the statement is empty"
    return m, None


def mail_html(name, words):
    e = Q.esc
    return ('<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1f2a2e">'
            f"<p>{e(name)} sent a statement for the Town Board's {e(words)}. The PDF is attached.</p>"
            "<p>It's filed in Next Meeting &gt; Internal Only &gt; Statements. Only the Clerk's office and the member "
            "who sent it get this email.</p>"
            '<p style="color:#5b6b70;font-size:12px">Sent by the Town of Winchester records system from the Town Board '
            "page of the Clerk Hub.</p></div>")


# ── The run ───────────────────────────────────────────────────────────
def template(g):
    drive = g.json(f"/users/{Q.TEMPLATE_OWNER}/drive", params={"$select": "id"})["id"]
    kids = g.json(f"/drives/{drive}/root:/{Q.q(Q.TEMPLATE_DIR)}:/children", params={"$select": "id,name", "$top": "200"})["value"]
    pick = sorted(k["name"] for k in kids if k.get("name", "").startswith(TEMPLATE_START) and k["name"].lower().endswith(".docx"))
    if not pick:
        raise RuntimeError("Communication template not found in TEMPLATES")
    item = next(k for k in kids if k["name"] == pick[-1])
    return g.req("GET", f"/drives/{drive}/items/{item['id']}/content").content


def put(g, name, data, ctype):
    if B.DRY_RUN:
        print(f"   [dry run] would save a statement file ({len(data)} bytes)")
        return {"id": "dry"}
    return g.req("PUT", f"/drives/{B.BOARD_DRIVE}/root:/{Q.q(DEST + '/' + name)}:/content",
                 data=data, headers={"Content-Type": ctype}, timeout=180).json()


def run(g):
    hub = B.Board({"Authorization": f"Bearer {g.token}"})
    hub.ensure()
    roles = hub.roles()
    waiting = hub.notes({"statement"})
    if not waiting:
        print("Statements: none waiting.")
        return
    if not B.DRY_RUN:
        Q.ensure_folder(g, B.BOARD_DRIVE, DEST)
    r = hub._req("GET", hub.path(B.NOTES) + "/children?$top=200&$select=id,name,file,createdBy")
    r.raise_for_status()
    uploads = {it["name"]: it for it in r.json().get("value", []) if UPLOAD_RE.match(it.get("name", ""))}
    tpl, done = None, 0
    for (_kind, _rid, _ms), it in waiting:
        note = hub.read_note(it) or {}
        email, display = B.saved_by(it)
        up = uploads.get(str(note.get("file") or "")) if note.get("file") else None
        meeting, why = check_note(note, email, roles, up)
        result = why
        if not why:
            try:
                d, kind = meeting
                role = B.role_of(roles, email)
                name = roles["names"].get(email) or display or email
                stem = file_stem(d, kind, role, last_name(name, email))
                title = str(note.get("title") or "").strip()[:100] or f"{TITLES[role].replace('Town ', '')}'s Statement"
                words = meeting_words(d, kind)
                if up and not up["name"].lower().endswith(".txt"):
                    ext = up["name"].rsplit(".", 1)[1].lower()
                    raw = hub._req("GET", f"/drives/{B.BOARD_DRIVE}/items/{up['id']}/content").content
                    saved = put(g, f"{stem}.{ext}", raw, "application/octet-stream")
                    pdf = raw if ext == "pdf" else (Q.to_pdf(g, B.BOARD_DRIVE, saved["id"]) if not B.DRY_RUN else b"")
                else:
                    text = note.get("text") or ""
                    if up:
                        text = hub._req("GET", f"/drives/{B.BOARD_DRIVE}/items/{up['id']}/content").content.decode("utf-8", "replace")
                    tpl = tpl or template(g)
                    now = datetime.now(CENTRAL)
                    docx_bytes, left = fill_statement(tpl, {"meeting": words, "title": title, "name": name,
                        "signer_title": TITLES[role], "date": f"{now.strftime('%B')} {now.day}, {now.year}",
                        "subject": f"Statement for the {words[0].lower() + words[1:]}", "text": text})
                    if left:
                        print(f"   ! {len(left)} template placeholder(s) left in a statement")
                    saved = put(g, f"{stem}.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                    pdf = Q.to_pdf(g, B.BOARD_DRIVE, saved["id"]) if not B.DRY_RUN else b""
                if not (up and up["name"].lower().endswith(".pdf")):
                    put(g, f"{stem}.pdf", pdf, "application/pdf")
                Q.send_mail(g, [CLERK_OFFICE, email], f"Statement for the {words}: {name}",
                            mail_html(name, words), attach=(f"{stem}.pdf", pdf) if pdf else None)
                if up and not B.DRY_RUN:
                    hub._req("DELETE", f"/drives/{B.BOARD_DRIVE}/items/{up['id']}")
                result = "done: filed"
                done += 1
            except Exception as e:                  # one statement's trouble doesn't stop the others
                result = f"failed: {type(e).__name__}"
        print(f" Statement: {result.split(':')[0]}")
        kept = {k: v for k, v in note.items() if k != "text"}   # Processed keeps no statement text
        hub.file_note(it, kept, result)
    print(f"Statements: {done} filed of {len(waiting)}.")


def main():
    g = Q.Graph()
    run(g)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Statements run failed: {type(e).__name__}")
        sys.exit(1)
