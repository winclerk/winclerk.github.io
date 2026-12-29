"""
doc_intake.py: reads, names and files the scans in INBOUND-SCANS, after the Clerk approves them.

No Claude, no API credits. Everything runs on GitHub with Microsoft Graph and free tools
(pypdf / PyMuPDF for text, Tesseract for scans with no text, python-docx for Word).

HOW IT WORKS
  1. The scanner (and anything you save there) puts files in the Clerk's OneDrive:
     WINCHESTER-TOWN-RECORDS/INBOUND-SCANS
  2. This script reads each NEW file, works out what kind of document it is (doc_types.json),
     its date, a short description and a document number, and suggests a file name in the
     town's format (Document-Type_Description_YYYYMMDD) and a folder.
     Nothing is renamed or moved at this step. The suggestions go into review/queue.json.
  3. The Clerk Hub's Documents section shows the list. The Clerk can change the type, name or
     folder, then press File it (one file or all the ready ones). The hub saves a small note.
  4. On its next run this script checks each note and only then renames and moves the file.
     It never overwrites a file, never deletes a file, and only moves files that are still in
     INBOUND-SCANS. Every move is logged so the hub can Undo it (the file goes back to
     INBOUND-SCANS under its old name).
  5. What the Clerk approves teaches it: the vendor (first line of the document) is remembered
     with the type, description and folder chosen, so the next bill from them comes out right.

WHERE THINGS LIVE (all in the Clerk's own OneDrive, never on the public portal):
  WINCHESTER-TOWN-RECORDS/INBOUND-SCANS            the files waiting (scanner output)
  WINCHESTER-TOWN-RECORDS/INBOUND-SCANS-REVIEW/
      queue.json       the suggestions the hub shows (rebuilt each run)
      folders.json     the folder tree the hub offers to file into (refreshed daily)
      learned.json     vendors and folders learned from approvals
      filed-log.json   what was filed where (for Undo)
      intake-<kind>-<time>.json   notes from the hub, waiting to be done
      Processed/       each note, filed with its result

NOTE KINDS
  file   {"items":[{"id","name","folder"}]}  rename + move each listed file (folder is a path under
         WINCHESTER-TOWN-RECORDS; it must already exist). "type" and "description" may be included
         so the approval can be learned.
  skip   {"items":[{"id"}]}   leave the file where it is and stop suggesting it ("Leave in scans").
  unskip {"items":[{"id"}]}   suggest it again.
  undo   {"items":[{"id"}]}   move a filed file back to INBOUND-SCANS under its old name.
  rescan {"items":[{"id"}]}   read the file again (e.g. after doc_types.json changed).
  folders {}                  refresh folders.json now.

HOW IT STARTS (doc_intake.yml): every 30 minutes on weekdays 7 AM to 6 PM Central, right after
every "Dog license emails and certificates" run (the hub starts that through Make, so pressing
File it is picked up in a minute or two), and on demand from the Actions tab.

PRIVACY: winclerk.github.io is a PUBLIC repo and its Actions logs are public. This script never
commits anything and never prints a file name, a name, an amount or any document text; it prints
counts only.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET (existing secrets).
DRY_RUN=1 reads and suggests everything but saves, renames and moves nothing.
"""

import io
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone

try:
    import requests
except ImportError:  # the pure helpers are tested without it
    requests = None

# ── Settings (successor-editable) ─────────────────────────────────────
OWNER         = "luke@winchester.wi.gov"           # whose OneDrive holds the records
ROOT          = "WINCHESTER-TOWN-RECORDS"
INBOX         = "INBOUND-SCANS"                    # under ROOT
REVIEW        = "INBOUND-SCANS-REVIEW"             # under ROOT, made on the first run
PROCESSED     = "Processed"
QUEUE_FILE    = "queue.json"
FOLDERS_FILE  = "folders.json"
LEARNED_FILE  = "learned.json"
FILED_LOG     = "filed-log.json"
TYPES_FILE    = os.path.join(os.path.dirname(os.path.abspath(__file__)), "doc_types.json")
MAX_NEW_PER_RUN   = int(os.environ.get("MAX_NEW") or 40)   # files read per run (a scan with no text takes ~5 s)
MAX_BYTES         = 25 * 1024 * 1024
TEXT_PAGES        = 4           # pages read for text
OCR_PAGES         = 2           # pages read with Tesseract when a page has no text
TEXT_KEEP         = 400         # characters kept per file for the hub's "What it says" line
LOG_KEEP          = 500
SKIP_FOLDER_NAMES = {"INBOUND-SCANS", "INBOUND-SCANS-REVIEW", "PROCESSED", "QB-BACKUPS",
                     "How-to screen recordings", "CLAUDE REFERENCE FILES", ".trashbox", "Processed"}
FOLDER_DEPTH      = 4
CENTRAL_TZ        = "America/Chicago"
READABLE = (".pdf", ".docx", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".txt")

GRAPH   = "https://graph.microsoft.com/v1.0"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"

NOTE_RE   = re.compile(r"^intake-(file|skip|unskip|undo|rescan|folders)-\d{10,15}\.json$")
ITEM_RE   = re.compile(r"^[A-Za-z0-9!]{10,80}$")
NAME_RE   = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*(_[A-Za-z0-9][A-Za-z0-9.-]*)*\.[a-z0-9]{2,5}$")
FOLDER_RE = re.compile(r"^[^/\\:*?\"<>|]+(/[^/\\:*?\"<>|]+){0,8}$")

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
for _k, _v in list(MONTHS.items()):
    MONTHS[_k[:3]] = _v
MONTHS["sept"] = 9


# ── Pure helpers (tested in tools/test_doc_intake.py) ─────────────────
def load_types(path=TYPES_FILE):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    types = data["types"]
    seen = set()
    for t in types:
        assert t["id"] not in seen, "duplicate type " + t["id"]
        seen.add(t["id"])
        for k in ("keywords", "strong", "anti", "file"):
            t[k] = [w.lower() for w in t.get(k, [])]
    return types


def norm(text):
    """Lower case, single spaces, curly quotes made straight (OCR text is messy)."""
    t = (text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", t.lower()).strip()


def _has(hay, word):
    # whole-word match for short words (so "ts" or "aye" don't match inside other words)
    if len(word) <= 4 or word.isalpha():
        return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", hay) is not None
    return word in hay


def scanner_hint(filename):
    """The part of a scanner-made name that came from the document: 20260817_Quality Heating, Inc... -> text."""
    base = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", filename or "")
    base = re.sub(r"_\d{3}$", "", base)                   # ScanSnap's _001 copies
    m = re.match(r"^(\d{8})_(.*)$", base)
    return (m.group(2) if m else base).replace("_", " ").strip()


def classify(types, text, filename):
    """Scores every type. Returns [(score, type), ...] best first (only types that scored)."""
    body = norm(text)[:20000]
    fname = norm(scanner_hint(filename))
    out = []
    for t in types:
        s = 0
        for w in t["keywords"]:
            if _has(body, w):
                s += 1
        for w in t["strong"]:
            if _has(body, w):
                s += 3
        for w in t["anti"]:
            if _has(body, w):
                s -= 2
        for w in t["file"]:
            w = w.strip()
            if w and _has(fname, w):
                s += 3
        if s > 0:
            out.append((s, t))
    out.sort(key=lambda x: -x[0])
    return out


def confidence(scored):
    if not scored:
        return "none"
    top = scored[0][0]
    gap = top - (scored[1][0] if len(scored) > 1 else 0)
    if top >= 6 and gap >= 3:
        return "high"
    if top >= 3 and gap >= 1:
        return "medium"
    return "low"


def _mkdate(y, m, d):
    try:
        y = int(y)
        if y < 100:
            y += 2000
        return date(y, int(m), int(d))
    except (ValueError, TypeError):
        return None


DATE_PATTERNS = [
    # January 15, 2026 / Jan. 15 2026 / Sept 9, 2026
    (re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b"),
     lambda m: _mkdate(m.group(3), MONTHS[m.group(1)], m.group(2))),
    # 15 January 2026
    (re.compile(r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec)[a-z]*\.?,?\s+(\d{4})\b"),
     lambda m: _mkdate(m.group(3), MONTHS[m.group(2)], m.group(1))),
    # 2026-01-15
    (re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b"), lambda m: _mkdate(m.group(1), m.group(2), m.group(3))),
    # 01/15/2026 or 1-15-26
    (re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})\b"), lambda m: _mkdate(m.group(3), m.group(1), m.group(2))),
    # 30-JUN-26
    (re.compile(r"\b(\d{1,2})-(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)-(\d{2,4})\b"),
     lambda m: _mkdate(m.group(3), MONTHS[m.group(2)], m.group(1))),
]
# 20260223 (only used when no other date is found)
COMPACT_DATE = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
DATE_LABEL_RE = re.compile(
    r"(statement date|invoice date|billing date|bill date|document date|meeting date|pay date|date issued|"
    r"issue date|order date|date of issue|dated|adopted|date)\s*[:#]?\s*", re.I)


def find_dates(text, limit=4000):
    """All dates in the text, in order, as (position, date)."""
    t = norm(text)[:limit]
    found = []
    for rx, fn in DATE_PATTERNS:
        for m in rx.finditer(t):
            d = fn(m)
            if d:
                found.append((m.start(), d))
    found.sort(key=lambda x: x[0])
    return found


def pick_date(text, filename, today=None, prefer_labeled=True):
    """Returns (date or None, how) where how is 'labeled', 'text', 'scanner' or ''."""
    today = today or date.today()
    lo, hi = date(1990, 1, 1), today + timedelta(days=120)
    t = norm(text)[:4000]
    if prefer_labeled:
        for lm in DATE_LABEL_RE.finditer(t):
            near = t[lm.end(): lm.end() + 40]
            for rx, fn in DATE_PATTERNS:
                m = rx.match(near) or rx.search(near[:25])
                if m:
                    d = fn(m)
                    if d and lo <= d <= hi:
                        return d, "labeled"
    for _, d in find_dates(t):
        if lo <= d <= hi:
            return d, "text"
    for m in COMPACT_DATE.finditer(t):
        d = _mkdate(*m.groups())
        if d and lo <= d <= hi:
            return d, "text"
    m = re.match(r"^(20\d{2})(\d{2})(\d{2})(?:_|\.|$)", filename or "")
    if m:
        d = _mkdate(*m.groups())
        if d and date(2000, 1, 1) <= d <= today:
            return d, "scanner"
    return None, ""


STOP_LINES = re.compile(
    r"^(invoice|statement|bill|receipt|page \d|date|bill to|sold to|ship to|remit to|customer|account|"
    r"town of winchester$|winchester,? wi|7228|po box|p\.?o\.? box|phone|fax|tel|www\.|http|email|e-mail|qty|description|"
    r"amount|total|terms|due|thank|sold by|order|original|copy|duplicate|pay|net)\b", re.I)


def first_name_line(text):
    """The first line that looks like a business or person name (the sender, on most bills)."""
    for raw in (text or "").splitlines()[:25]:
        line = raw.strip(" \t•*-_|:;,.")
        if len(line) < 3 or len(line) > 60:
            continue
        letters = sum(c.isalpha() for c in line)
        if letters < 3 or letters < len(line) * 0.6:
            continue
        if STOP_LINES.match(line):
            continue
        if re.search(r"\b(wi|wisconsin|mn|il)\s+\d{5}\b", line, re.I) or re.search(r"\d{3}[) .-]+\d{3}[ .-]\d{4}", line):
            continue
        if re.match(r"^\d", line):
            continue
        return line
    return ""


GENERIC_WORDS = {"signed", "scan", "scanned", "final", "copy", "draft", "doc", "document", "pdf", "img", "new", "the",
                 "town", "of", "winchester", "and", "for", "a", "an", "to", "publication", "affidavit"}


def name_hint(filename, type_name=""):
    """Words from a file name someone typed (not a scanner's number) that could describe it."""
    hint = scanner_hint(filename)
    if re.fullmatch(r"[\d _.-]*", hint) or re.match(r"^\d{8}", os.path.basename(filename or "")) and len(hint) > 40:
        return ""
    words = [w for w in re.findall(r"[A-Za-z]+", hint)
             if w.lower() not in GENERIC_WORDS and w.lower() not in norm(type_name).split()]
    return " ".join(words[:5])


def caps_title(text):
    """The first ALL-CAPS heading of three words or more (e.g. INVITATION TO BID-CLEANING SERVICES)."""
    for raw in (text or "").splitlines()[:60]:
        line = raw.strip(" .:-_")
        letters = [c for c in line if c.isalpha()]
        if len(letters) < 10 or len(line.split()) < 3:
            continue
        if sum(c.isupper() for c in letters) < len(letters) * 0.9:
            continue
        if re.match(r"^(state of|county of|town of winchester$|ss$)", line, re.I):
            continue
        return line
    return ""


KEEP_UPPER = {"LLC", "WTLC", "NEMSD", "EMS", "ROW", "BOR", "PC", "WI", "DNR", "DOR", "WEC", "ETF", "IRS", "USA", "ATV", "UTV"}


def slug(text, max_len=40):
    """Free text -> Title-Case-With-Hyphens (letters, digits and hyphens only)."""
    words = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", text or "")
    mixed = any(c.islower() for c in (text or ""))
    out = []
    for w in words:
        w = w.replace("'", "")
        if (w.isupper() and len(w) <= 5 and mixed) or w in KEEP_UPPER:   # acronyms like NEMSD, WTLC, LLC
            out.append(w)
        elif w.isdigit():
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:].lower())
        if len("-".join(out)) > max_len:
            out.pop()
            break
    return "-".join(out)


VENDOR_JUNK = re.compile(r"\b(inc|llc|ltd|co|corp|company|the)\b\.?", re.I)


def vendor_key(name):
    """A stable key for a sender name: lower case words, no Inc/LLC, first four words."""
    t = VENDOR_JUNK.sub(" ", (name or "").lower())
    words = re.findall(r"[a-z0-9]+", t)
    return " ".join(words[:4])


def doc_number(text, type_id, filename=""):
    """Resolution/ordinance/policy number (2026-03) or a form number (EL-154, ET-1313, W-9)."""
    t = norm(text)[:3000]
    if type_id in ("resolution", "ordinance", "policy"):
        m = re.search(r"(?:resolution|ordinance|policy)\s*(?:no\.?|number|#)?\s*(20\d{2})\s*[-–]\s*(\d{1,3})\b", t) \
            or re.search(r"(?<![\d-])(20\d{2})-(\d{1,2})(?![\d-])", scanner_hint(filename))
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}"
        return ""
    if type_id in ("form", "tax-form"):
        if type_id == "tax-form":
            if re.search(r"\bw-?4\b", t) or "withholding certificate" in t:
                return "W-4"
            m = re.search(r"\bform\s+(9[0-9]{2}|1099[- ]?[a-z]*)\b", t)
            if m:
                return m.group(1).upper().replace(" ", "-")
        m = re.search(r"\b(?:form|form number|form no\.?)\s*[:#]?\s*([a-z]{1,4}-\d{2,5}(?:-[a-z0-9]{1,3})?)\b", t) \
            or re.search(r"\b(el|et|at|uct|ucb|prb|pa|dor)-(\d{2,5})(-[a-z0-9]{1,3})?\b", t)
        if m:
            return (m.group(1) if m.lastindex == 1 else m.group(0)).upper()
    return ""


def is_draft(text, filename):
    return bool(re.search(r"\bdraft\b", norm(text)[:3000])) or bool(re.search(r"draft", filename or "", re.I))


def build_name(pattern, ext, d, description="", number="", draft=False):
    """Fills a pattern. Missing pieces are left out, never written as blanks."""
    d = d or date.today()
    out = pattern
    out = out.replace("{YYYYMMDD}", d.strftime("%Y%m%d")).replace("{YYYYMM}", d.strftime("%Y%m")).replace("{YYYY}", d.strftime("%Y"))
    out = out.replace("{number}", number or "").replace("{description}", description or "")
    out = re.sub(r"-+_", "_", out)          # "Absentee-" with no description
    out = re.sub(r"_-+", "_", out)
    out = re.sub(r"_{2,}", "_", out).strip("_-")
    if draft:
        out += "_DRAFT"
    out = re.sub(r"[^A-Za-z0-9._-]", "", out)
    return out + "." + ext.lower().lstrip(".")


def resolve_folder(tree, path, year=None):
    """Turns a type's folder (like 04_FINANCIAL/DISBURSEMENTS or 01_ or 03_ELECTIONS/{YYYY}) into a real
    folder path in the tree. Returns (path, exact). A part that isn't there stops at its parent."""
    names = tree or {}
    parts = [p for p in (path or "").split("/") if p]
    got = []
    node = names
    exact = True
    for p in parts:
        if p == "{YYYY}":
            if year and str(year) in node:
                got.append(str(year)); node = node[str(year)]
            continue
        kids = list(node.keys())
        hit = next((k for k in kids if k == p), None)
        if hit is None and re.match(r"^\d\d_$", p):
            hit = next((k for k in kids if k.startswith(p)), None)
        if hit is None:
            hit = next((k for k in kids if k.lower() == p.lower()), None)
        if hit is None and re.match(r"^\d\d_", p):
            hit = next((k for k in kids if k.startswith(p[:3])), None)
        if hit is None:
            exact = False
            break
        got.append(hit)
        node = node[hit]
    return "/".join(got), exact


def folder_ok(tree, path):
    node = tree or {}
    for p in [x for x in (path or "").split("/") if x]:
        if p not in node:
            return False
        node = node[p]
    return bool(path)


def suggest(types, item, text, learned, tree, today=None):
    """One queue entry for a file in INBOUND-SCANS."""
    today = today or date.today()
    name = item["name"]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    scored = classify(types, text, name)
    sender = first_name_line(text) or ""
    vkey = vendor_key(sender)
    learn = (learned or {}).get("vendors", {}).get(vkey) if vkey else None
    flags = []
    t = None
    if learn:
        t = next((x for x in types if x["id"] == learn.get("type")), None)
    if t is None and scored:
        t = scored[0][1]
    conf = confidence(scored)
    if learn and t is not None and t["id"] == learn.get("type"):
        conf = "high" if conf in ("high", "medium") else "medium"
    d, how = pick_date(text, name, today)
    if not d:
        try:
            d = datetime.fromisoformat((item.get("created") or "").replace("Z", "+00:00")).date()
        except ValueError:
            d = today
        flags.append("no-date")
    elif how == "scanner":
        flags.append("date-from-scanner")
    out = {"id": item["id"], "name": name, "size": item.get("size", 0), "webUrl": item.get("webUrl", ""),
           "added": item.get("created", ""), "hash": item.get("hash", ""), "ext": ext,
           "date": d.isoformat(), "date_how": how or "upload", "confidence": conf,
           "candidates": [x[1]["id"] for x in scored[:4]], "sender": sender[:60],
           "text": re.sub(r"\s+", " ", text or "").strip()[:TEXT_KEEP], "flags": flags}
    if not (text or "").strip():
        flags.append("no-text")
    if t is None:
        out.update({"type": "", "proposed": "", "description": "", "number": "", "folder": "", "status": "check"})
        flags.append("no-type")
        return out
    number = doc_number(text, t["id"], name)
    if "{number}" in t["pattern"] and not number:
        flags.append("no-number")
    if learn and learn.get("description") and learn.get("type") == t["id"]:
        desc = learn["description"]
    elif t["id"] in ("pay-stub", "timesheet", "tax-form", "direct-deposit", "oath", "voter-registration",
                     "application-absentee", "resume"):
        # a person's name: OCR rarely reads it well, so use a name typed in the file name, else the Clerk types it
        drop = set(" ".join(w for x in types for w in x["file"] + [x["name"]]).lower().replace("-", " ").split())
        typed = "" if re.match(r"^\d{8}_", name) else name_hint(name, t["name"])      # scanner names are OCR guesses
        desc = slug(" ".join(w for w in typed.split() if w.lower() not in drop))
    elif t["id"].startswith(("agenda-", "minutes-")) or "{description}" not in t["pattern"]:
        desc = ""
    elif t["id"] in ("resolution", "ordinance", "policy", "notice", "affidavit", "election-notice", "agreement", "contract"):
        nh = re.sub(r"\b20\d{2}\b|\b\d+\b", " ", name_hint(name, t["name"]))
        desc = slug(nh) or slug(re.sub(r"(?i)\b(notice of|ordinance|resolution|policy)\b", " ", caps_title(text)))
    else:
        desc = slug(VENDOR_JUNK.sub(" ", sender)) if sender else slug(scanner_hint(name))
    if "{description}" in t["pattern"] and not desc:
        flags.append("no-description")
    draft = t["id"].startswith("minutes-") and is_draft(text, name)
    year = d.year
    folder, exact = ("", False)
    if learn and learn.get("folder") and learn.get("type") == t["id"] and folder_ok(tree, learn["folder"]):
        folder, exact = learn["folder"], True
    else:
        lt = (learned or {}).get("types", {}).get(t["id"])
        if lt and folder_ok(tree, lt):
            folder, exact = lt, True
        else:
            folder, exact = resolve_folder(tree, t["folder"], year)
    if not exact:
        flags.append("folder-partly")
    proposed = build_name(t["pattern"], ext, d, desc, number, draft)
    status = "ready" if conf == "high" and not ({"no-date", "no-description", "no-number", "no-type"} & set(flags)) else "check"
    out.update({"type": t["id"], "proposed": proposed, "description": desc, "number": number,
                "draft": draft, "folder": folder, "status": status})
    return out


def check_note(name, note):
    """A hub note -> (clean note, None) or (None, why)."""
    m = NOTE_RE.match(name or "")
    if not m:
        return None, "not a note name"
    kind = m.group(1)
    if not isinstance(note, dict):
        return None, "unreadable note"
    if kind == "folders":
        return {"kind": kind, "items": []}, None
    items = note.get("items")
    if not isinstance(items, list) or not items or len(items) > 200:
        return None, "no items"
    clean = []
    for it in items:
        if not isinstance(it, dict) or not ITEM_RE.match(str(it.get("id", ""))):
            return None, "an item id is missing or odd"
        c = {"id": it["id"]}
        if kind == "file":
            nm = str(it.get("name", ""))
            fo = str(it.get("folder", "")).strip("/")
            if not NAME_RE.match(nm) or len(nm) > 160:
                return None, "a file name isn't in the town format (letters, digits, - and _ only)"
            if not FOLDER_RE.match(fo) or ".." in fo or fo.split("/")[0] in SKIP_FOLDER_NAMES:
                return None, "a folder isn't one the hub offers"
            c.update({"name": nm, "folder": fo,
                      "type": str(it.get("type", ""))[:40], "description": str(it.get("description", ""))[:60],
                      "sender": str(it.get("sender", ""))[:60]})
        clean.append(c)
    return {"kind": kind, "items": clean}, None


def learn_from(learned, item):
    """Remember an approval: sender -> type/description/folder, and type -> last folder."""
    learned.setdefault("vendors", {})
    learned.setdefault("types", {})
    if item.get("type"):
        learned["types"][item["type"]] = item["folder"]
        key = vendor_key(item.get("sender", ""))
        if key and len(key) >= 4:
            learned["vendors"][key] = {"type": item["type"], "description": item.get("description", ""),
                                       "folder": item["folder"], "at": utc_now()}
    return learned


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Reading text ──────────────────────────────────────────────────────
def text_of(name, data):
    """Text from a file's bytes. Scans with no text layer are read with Tesseract (if installed)."""
    low = name.lower()
    try:
        if low.endswith(".pdf"):
            return _pdf_text(data)
        if low.endswith(".docx"):
            return _docx_text(data)
        if low.endswith(".txt"):
            return data.decode("utf-8", errors="replace")
        if low.endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif")):
            return _ocr_image_bytes(data)
    except Exception as e:                 # a broken file must not stop the run
        print(f"   ! could not read one file ({type(e).__name__})")
    return ""


def _pdf_text(data):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    parts = []
    ocr_left = OCR_PAGES
    for i, page in enumerate(doc):
        if i >= TEXT_PAGES:
            break
        t = page.get_text() or ""
        if len(t.strip()) < 40 and ocr_left > 0 and shutil.which("tesseract"):
            ocr_left -= 1
            pix = page.get_pixmap(dpi=200)
            t = _ocr_image_bytes(pix.tobytes("png"))
        parts.append(t)
    return "\n".join(parts)


def _ocr_image_bytes(data):
    if not shutil.which("tesseract"):
        return ""
    import pytesseract
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    return pytesseract.image_to_string(img, timeout=60)


def _docx_text(data):
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(data))
    parts = []
    names = [n for n in z.namelist() if re.match(r"word/(header\d*|document|footer\d*)\.xml$", n)]
    names.sort(key=lambda n: (0 if "header" in n else 1 if "document" in n else 2, n))
    for n in names:
        xml = z.read(n).decode("utf-8", errors="replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        parts.append(re.sub(r"<[^>]+>", "", xml))
    return "\n".join(parts)


# ── Graph ─────────────────────────────────────────────────────────────
class Graph:
    def __init__(self):
        r = requests.post(
            f"https://login.microsoftonline.com/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
            data={"client_id": os.environ["AZURE_CLIENT_ID"], "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                  "grant_type": "client_credentials", "scope": "https://graph.microsoft.com/.default"},
            timeout=60)
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.drive = self.get(f"/users/{OWNER}/drive", {"$select": "id"})["id"]

    def req(self, method, path, **kw):
        headers = dict(self.h, **kw.pop("headers", {}))
        for attempt in range(4):
            r = requests.request(method, GRAPH + path if path.startswith("/") else path,
                                 headers=headers, timeout=180, **kw)
            if r.status_code in (429, 503) and attempt < 3:
                time.sleep(int(r.headers.get("Retry-After", "5") or 5))
                continue
            return r
        return r

    def get(self, path, params=None, raw=False):
        r = self.req("GET", path, params=params)
        if raw:
            return r
        r.raise_for_status()
        return r.json()

    def path_url(self, *parts):
        p = "/".join(urllib.parse.quote(x, safe="") for x in (ROOT,) + parts)
        return f"/drives/{self.drive}/root:/{p}:"

    def children(self, *parts, item_id=None):
        url = (f"/drives/{self.drive}/items/{item_id}/children" if item_id else self.path_url(*parts) + "/children")
        out = []
        r = self.get(url, {"$select": "id,name,size,file,folder,webUrl,createdDateTime,parentReference", "$top": "200"}, raw=True)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        data = r.json()
        while True:
            out.extend(data.get("value", []))
            nxt = data.get("@odata.nextLink")
            if not nxt:
                break
            data = self.get(nxt)
        return out

    def item(self, item_id):
        r = self.get(f"/drives/{self.drive}/items/{urllib.parse.quote(item_id, safe='!')}",
                     {"$select": "id,name,size,file,parentReference,webUrl"}, raw=True)
        if r.status_code in (400, 404):
            return None
        r.raise_for_status()
        return r.json()

    def by_path(self, path):
        r = self.get(self.path_url(*[p for p in path.split("/") if p]), {"$select": "id,name,folder"}, raw=True)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def content(self, item_id):
        r = self.req("GET", f"/drives/{self.drive}/items/{item_id}/content")
        r.raise_for_status()
        return r.content

    def read_json(self, *parts):
        r = self.get(self.path_url(*parts) + "/content", raw=True)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        try:
            return json.loads(r.content.decode("utf-8-sig"))
        except ValueError:
            return None

    def put_json(self, parts, obj):
        data = json.dumps(obj, indent=1, ensure_ascii=False).encode("utf-8")
        if DRY_RUN:
            print(f"   [dry run] would save {parts[-1]} ({len(data)} bytes)")
            return
        r = self.req("PUT", self.path_url(*parts) + "/content", headers={"Content-Type": "application/json"}, data=data)
        r.raise_for_status()

    def ensure_review(self):
        if DRY_RUN or self.by_path(REVIEW + "/" + PROCESSED):
            return
        root = self.by_path("")
        rv = self.by_path(REVIEW)
        if not rv:
            r = self.req("POST", f"/drives/{self.drive}/items/{root['id']}/children",
                         json={"name": REVIEW, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
            r.raise_for_status()
            rv = r.json()
        r = self.req("POST", f"/drives/{self.drive}/items/{rv['id']}/children",
                     json={"name": PROCESSED, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
        if r.status_code not in (200, 201, 409):
            r.raise_for_status()

    def move(self, item_id, folder_id, new_name):
        if DRY_RUN:
            return True, "dry run"
        r = self.req("PATCH", f"/drives/{self.drive}/items/{item_id}",
                     json={"parentReference": {"id": folder_id}, "name": new_name,
                           "@microsoft.graph.conflictBehavior": "fail"})
        if r.status_code in (200, 201):
            return True, ""
        if r.status_code == 409:
            return False, "a file with that name is already in that folder"
        return False, f"OneDrive answered {r.status_code}"

    def delete(self, item_id):
        if not DRY_RUN:
            self.req("DELETE", f"/drives/{self.drive}/items/{item_id}")


def folder_tree(g):
    """Every folder under WINCHESTER-TOWN-RECORDS (FOLDER_DEPTH levels), as nested dicts."""
    def walk(item_id, depth):
        node = {}
        if depth > FOLDER_DEPTH:
            return node
        for c in g.children(item_id=item_id) or []:
            if "folder" in c and c["name"] not in SKIP_FOLDER_NAMES and not c["name"].startswith("."):
                node[c["name"]] = walk(c["id"], depth + 1)
        return node
    root = g.by_path("")
    return walk(root["id"], 1)


def folder_id(g, path):
    it = g.by_path(path)
    return it["id"] if it and "folder" in it else None


# ── The run ───────────────────────────────────────────────────────────
def do_note(g, kind, items, queue, learned, log, inbox_ids, inbox_id):
    results = []
    if kind == "file":
        for it in items:
            q = next((x for x in queue["items"] if x["id"] == it["id"]), None)
            if it["id"] not in inbox_ids:
                results.append({"id": it["id"], "result": "skipped: no longer in INBOUND-SCANS"}); continue
            cur = g.item(it["id"])
            ext = cur["name"].rsplit(".", 1)[-1].lower() if cur and "." in cur["name"] else ""
            if not cur or it["name"].rsplit(".", 1)[-1].lower() != ext:
                results.append({"id": it["id"], "result": "refused: the new name must keep the file's ." + (ext or "?")}); continue
            fid = folder_id(g, it["folder"])
            if not fid:
                results.append({"id": it["id"], "result": "refused: that folder isn't there any more"}); continue
            ok, why = g.move(it["id"], fid, it["name"])
            if ok:
                log.append({"id": it["id"], "from": cur["name"], "to": it["name"], "folder": it["folder"], "at": utc_now()})
                learn_from(learned, it)
                if q:
                    queue["items"].remove(q)
                results.append({"id": it["id"], "result": "done"})
            else:
                results.append({"id": it["id"], "result": "failed: " + why})
    elif kind in ("skip", "unskip"):
        skipped = set(queue.get("skipped", []))
        for it in items:
            (skipped.add if kind == "skip" else skipped.discard)(it["id"])
            results.append({"id": it["id"], "result": "done"})
        queue["skipped"] = sorted(skipped)
    elif kind == "rescan":
        drop = {it["id"] for it in items}
        queue["items"] = [x for x in queue["items"] if x["id"] not in drop]
        results = [{"id": i, "result": "done"} for i in drop]
    elif kind == "undo":
        for it in items:
            entry = next((e for e in reversed(log) if e["id"] == it["id"] and not e.get("undone")), None)
            if not entry:
                results.append({"id": it["id"], "result": "refused: not in the filed log"}); continue
            cur = g.item(it["id"])
            if not cur or cur["name"] != entry["to"]:
                results.append({"id": it["id"], "result": "refused: the file was renamed or moved since"}); continue
            ok, why = g.move(it["id"], inbox_id, entry["from"])
            if ok:
                entry["undone"] = utc_now()
            results.append({"id": it["id"], "result": "done" if ok else "failed: " + why})
    return results


def main():
    types = load_types()
    print(f"Document types: {len(types)}")
    print("Signing in to Microsoft Graph...")
    g = Graph()
    g.ensure_review()
    inbox = g.children(INBOX)
    if inbox is None:
        print("No INBOUND-SCANS folder; nothing to do.")
        return
    inbox_item = g.by_path(INBOX) or {}
    inbox_id = inbox_item.get("id")
    # files the Clerk Hub sent in pieces (over 1 MB) are put back together first; a piece is never read
    import hub_pieces
    if any(hub_pieces.is_piece(f.get("name")) for f in inbox):
        try:
            if hub_pieces.join_pieces(g.h, g.drive, inbox_id, dry_run=DRY_RUN):
                inbox = g.children(INBOX) or []
        except Exception as e:     # never let a piece stop the run; the file waits for the next run
            print(f" - upload pieces: skipped this run ({type(e).__name__})")
    files = [f for f in inbox if "file" in f and not f["name"].startswith(".") and not hub_pieces.is_piece(f["name"])]
    inbox_ids = {f["id"] for f in files}
    print(f"Files in INBOUND-SCANS: {len(files)}")

    queue = g.read_json(REVIEW, QUEUE_FILE) or {}
    queue = {"items": queue.get("items", []) if isinstance(queue.get("items"), list) else [],
             "skipped": queue.get("skipped", []) if isinstance(queue.get("skipped"), list) else []}
    learned = g.read_json(REVIEW, LEARNED_FILE) or {}
    log = g.read_json(REVIEW, FILED_LOG) or []
    if not isinstance(log, list):
        log = []
    tree_doc = g.read_json(REVIEW, FOLDERS_FILE) or {}
    tree = tree_doc.get("tree") if isinstance(tree_doc, dict) else None

    # 1. notes from the hub
    notes = [i for i in (g.children(REVIEW) or []) if "file" in i and NOTE_RE.match(i.get("name", ""))]
    notes.sort(key=lambda i: int(re.findall(r"\d+", i["name"])[-1]))
    print(f"Notes waiting: {len(notes)}")
    want_tree = not tree or (tree_doc.get("at", "")[:10] != utc_now()[:10])
    changed = False
    for n in notes:
        raw = g.get(f"/drives/{g.drive}/items/{n['id']}/content", raw=True)
        try:
            note = json.loads(raw.content.decode("utf-8-sig")) if raw.ok else None
        except ValueError:
            note = None
        clean, why = check_note(n["name"], note)
        if why:
            res = {"result": "refused: " + why}
        elif clean["kind"] == "folders":
            want_tree = True
            res = {"result": "done"}
        else:
            try:
                items = do_note(g, clean["kind"], clean["items"], queue, learned, log, inbox_ids, inbox_id)
            except requests.HTTPError as e:
                print(f"   ! OneDrive error {e.response.status_code if e.response is not None else '?'}; note left for the next run")
                continue
            done = sum(1 for x in items if x["result"] == "done")
            res = {"result": ("done" if done == len(items) else "partly done" if done else "failed") + f": {done} of {len(items)}",
                   "items": items}
            changed = True
            if clean["kind"] == "file":
                inbox_ids -= {x["id"] for x in items if x["result"] == "done"}
            if clean["kind"] == "undo":
                # undone files are back in INBOUND-SCANS: read them again below
                inbox = g.children(INBOX) or []
                files = [f for f in inbox if "file" in f and not f["name"].startswith(".") and not hub_pieces.is_piece(f["name"])]
                inbox_ids = {f["id"] for f in files}
            print(f" - a {clean['kind']} note: {res['result']}")
        body = dict(note) if isinstance(note, dict) else {}
        body.update(res)
        body["processed"] = utc_now()
        if not DRY_RUN:
            try:
                g.put_json((REVIEW, PROCESSED, n["name"]), body)
                g.delete(n["id"])
            except requests.HTTPError:
                print("   ! could not file a note; left in place")

    if want_tree:
        tree = folder_tree(g)
        g.put_json((REVIEW, FOLDERS_FILE), {"_help": "Folders under WINCHESTER-TOWN-RECORDS that the Clerk Hub offers. Made by doc_intake.py.",
                                             "at": utc_now(), "tree": tree})
        print(f"Folder list refreshed ({sum(1 for _ in _walk_names(tree))} folders)")

    # 2. read new files
    queue["items"] = [x for x in queue["items"] if x["id"] in inbox_ids]
    known = {x["id"] for x in queue["items"]}
    new = [f for f in files if f["id"] not in known]
    new.sort(key=lambda f: f.get("createdDateTime", ""), reverse=True)     # newest first
    todo = new[:MAX_NEW_PER_RUN]
    print(f"New files to read: {len(new)} (reading {len(todo)} this run)")
    read_ok = no_text = 0
    for f in todo:
        item = {"id": f["id"], "name": f["name"], "size": f.get("size", 0), "webUrl": f.get("webUrl", ""),
                "created": f.get("createdDateTime", "")}
        text = ""
        if f["name"].lower().endswith(READABLE) and f.get("size", 0) <= MAX_BYTES:
            try:
                text = text_of(f["name"], g.content(f["id"]))
            except requests.HTTPError:
                text = ""
        if text.strip():
            read_ok += 1
        else:
            no_text += 1
        queue["items"].append(suggest(types, item, text, learned, tree))
        changed = True
    # possible copies: same size and same suggested name
    seen = {}
    for x in queue["items"]:
        key = (x.get("size"), x.get("proposed"))
        if x.get("proposed") and key in seen:
            if "maybe-copy" not in x["flags"]:
                x["flags"].append("maybe-copy")
            x["copy_of"] = seen[key]
        else:
            seen[key] = x["id"]
    queue["items"].sort(key=lambda x: x.get("added", ""), reverse=True)
    queue["skipped"] = [i for i in queue["skipped"] if i in inbox_ids]
    print(f"Read: {read_ok} with text, {no_text} with none. Waiting for review: {len(queue['items'])} "
          f"({sum(1 for x in queue['items'] if x['status'] == 'ready')} ready, {len(new) - len(todo)} still to read)")

    by_type, by_conf = {}, {}
    for x in queue["items"]:
        by_type[x.get("type") or "(none)"] = by_type.get(x.get("type") or "(none)", 0) + 1
        by_conf[x.get("confidence")] = by_conf.get(x.get("confidence"), 0) + 1
    print("By type: " + ", ".join(f"{k} {v}" for k, v in sorted(by_type.items(), key=lambda kv: -kv[1])))
    print("By confidence: " + ", ".join(f"{k} {v}" for k, v in sorted(by_conf.items())))
    flags = {}
    for x in queue["items"]:
        for f in x.get("flags", []):
            flags[f] = flags.get(f, 0) + 1
    print("Flags: " + ", ".join(f"{k} {v}" for k, v in sorted(flags.items())))

    queue.update({"_help": "Suggestions for the files in INBOUND-SCANS, shown in the Clerk Hub's Documents section. Rebuilt by doc_intake.py; edit in the hub, not here.",
                  "at": utc_now(), "unread": len(new) - len(todo), "inbox_url": inbox_item.get("webUrl", ""), "types": [{"id": t["id"], "name": t["name"], "pattern": t["pattern"]} for t in types]})
    if changed or not DRY_RUN:
        g.put_json((REVIEW, QUEUE_FILE), queue)
        g.put_json((REVIEW, LEARNED_FILE), learned)
        g.put_json((REVIEW, FILED_LOG), log[-LOG_KEEP:])


def _walk_names(tree):
    for k, v in (tree or {}).items():
        yield k
        yield from _walk_names(v)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        code = getattr(getattr(e, "response", None), "status_code", "")
        print(f"Stopped: {type(e).__name__} {code}")
        sys.exit(1)
