"""paper_scan.py: files a scan of a paper form that the Clerk Hub uploaded beside its note.

Luke, Jan 2, 2027: wherever paper is an option, the Hub has a spot to upload the scan. The Hub uploads the
scan as paper-<number>-<time>.pdf/.jpg/.png into the same folder as its note (in pieces over 1 MB, which
hub_pieces.py joins), and names it in the note as "scan". The run that applies the note calls take() to check
the file and move it where that record's other files live. Used by quarterly_returns.py and
incident_reports.py (records_requests.py uses its own Uploads pieces). No Claude, no credits.
"""
import re

import hub_pieces

SCAN_RE = re.compile(r"^paper-([A-Za-z0-9._-]{3,60})-(\d{1,15})\.(pdf|jpg|png)$")
MAGIC = {"pdf": (b"%PDF",), "jpg": (b"\xff\xd8\xff",), "png": (b"\x89PNG",)}
CTYPE = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}
MAX_BYTES = 3 * 1024 * 1024


def is_hub_file(name):
    """A scan or a piece of one: never a note, so a notes loop leaves it where it is."""
    return bool(SCAN_RE.match(name or "")) or hub_pieces.is_piece(name or "")


def join(g, drive_id, *folder):
    """Join any scans the Hub sent in pieces into this folder. Never raises."""
    try:
        it = g.item(*folder)
        if it and it.get("id"):
            hub_pieces.join_pieces(g.h, drive_id, it["id"])
    except Exception as e:
        print(f" - scan pieces: skipped this run ({type(e).__name__})")


def check_name(name, key):
    """(ext, None) for a scan name that belongs to key (a record number), else (None, reason)."""
    m = SCAN_RE.match(name or "")
    if not m or m.group(1) != key:
        return None, "the scan's file name doesn't match"
    return m.group(3), None


def take(g, folder, name, key, dest, dest_name):
    """Move the scan `name` from folder (a path list) to dest/dest_name.<ext> (kept beside an older one, never
       over it). Returns (link, None) or (None, reason). The scan is removed from folder once it is saved."""
    ext, why = check_name(name, key)
    if why:
        return None, why
    item = next((i for i in g.children(*folder) if i.get("name") == name and "file" in i), None)
    if item is None:
        return None, "the scan didn't arrive (add it again)"
    data = g.download(item["id"])
    if not data or len(data) > MAX_BYTES:
        return None, "the scan is empty or over 3 MB"
    if not any(data.startswith(m) for m in MAGIC[ext]):
        return None, f"the scan isn't a real {ext.upper()}"
    it = g.upload(list(dest) + [f"{dest_name}.{ext}"], data, CTYPE[ext], rename=True)
    g.delete(item["id"])
    return (it.get("webUrl") or "saved"), None
