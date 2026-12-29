"""hub_pieces.py: puts back together the files the Clerk Hub uploads in pieces.

The Microsoft 365 connector the Clerk Hub uses takes at most 1 MB per file. So that the Hub can send
attachments up to 3 MB (Luke, Dec 28, 2026), it uploads a bigger file in pieces beside the note that
names it:

    scan-DOG-20261228-51-1798480000000.pdf.p1of3
    scan-DOG-20261228-51-1798480000000.pdf.p2of3
    scan-DOG-20261228-51-1798480000000.pdf.p3of3

join_pieces() runs at the start of dog_licenses.py, licenses.py and doc_intake.py. For every set whose
pieces have all arrived it saves the whole file under its own name (scan-DOG-...-1798480000000.pdf),
in the same folder, and then deletes the pieces. The scripts then find the file exactly as if the Hub
had sent it in one go. A set that is still missing a piece is left for the next run.

A piece name never matches the scripts' own file patterns, so a half-sent file is never read.
No Claude credits.
"""
import re
import urllib.parse

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
PIECE_RE = re.compile(r"^(?P<base>[^/\\]{1,200})\.p(?P<i>\d{1,2})of(?P<n>\d{1,2})$")
MAX_BYTES = 3 * 1024 * 1024      # the largest attachment the Hub sends (3 MB)
MAX_PIECES = 10


def is_piece(name):
    """True for a piece of a file the Hub is sending in parts (never read it as a file of its own)."""
    return bool(PIECE_RE.match(name or ""))


def _sets(items):
    """{base name: {"n": pieces expected, "parts": {i: item}, "bad": reason or ""}} for the folder's pieces."""
    sets = {}
    for it in items:
        if "file" not in it:
            continue
        m = PIECE_RE.match(it.get("name", ""))
        if not m:
            continue
        base, i, n = m.group("base"), int(m.group("i")), int(m.group("n"))
        s = sets.setdefault(base, {"n": n, "parts": {}, "bad": ""})
        if n != s["n"] or not (1 <= i <= n) or not (2 <= n <= MAX_PIECES):
            s["bad"] = "piece numbers don't add up"
        s["parts"][i] = it
    return sets


def join_pieces(headers, drive_id, folder_id, log=print, dry_run=False):
    """Join every complete set of pieces in the folder. Returns the names of the files saved whole.

    headers: {"Authorization": "Bearer ..."} for Microsoft Graph. Errors are logged, never raised,
    so a stuck piece can't stop the rest of the run."""
    if not folder_id:
        return []
    base_url = f"{GRAPH}/drives/{drive_id}/items/{folder_id}"
    try:
        r = requests.get(base_url + "/children?$select=id,name,file,size&$top=999", headers=headers, timeout=60)
        if not r.ok:
            log(f" - attachment pieces: couldn't list the folder ({r.status_code}); trying again next run")
            return []
        items = r.json().get("value", [])
    except requests.RequestException as e:
        log(f" - attachment pieces: couldn't list the folder ({type(e).__name__}); trying again next run")
        return []
    existing = {it.get("name"): it for it in items if "file" in it}
    made = []
    for base, s in sorted(_sets(items).items()):
        if s["bad"]:
            log(f" - attachment pieces for {base}: {s['bad']}; left as they are")
            continue
        if len(s["parts"]) < s["n"]:
            log(f" - attachment pieces for {base}: {len(s['parts'])} of {s['n']} here; waiting for the rest")
            continue
        try:
            chunks = []
            for i in range(1, s["n"] + 1):
                g = requests.get(f"{GRAPH}/drives/{drive_id}/items/{s['parts'][i]['id']}/content",
                                 headers=headers, timeout=120)
                g.raise_for_status()
                chunks.append(g.content)
            data = b"".join(chunks)
            if len(data) > MAX_BYTES:
                log(f" - attachment pieces for {base}: {len(data)} bytes is over the 3 MB limit; left as they are")
                continue
            same = existing.get(base)
            if same and same.get("size") == len(data):
                pass       # joined on an earlier run whose clean-up failed: only the pieces are left to delete
            elif dry_run:
                log(f"   [dry run] would join {s['n']} pieces into {base} ({len(data)} bytes)")
                continue
            else:
                # a different file already has this name (Documents uploads keep the file's own name): keep both
                how = "rename" if same else "fail"
                put = requests.put(base_url + ":/" + urllib.parse.quote(base, safe="") +
                                   ":/content?@microsoft.graph.conflictBehavior=" + how,
                                   headers={**headers, "Content-Type": "application/octet-stream"},
                                   data=data, timeout=180)
                put.raise_for_status()
                log(f" - attachment pieces: joined {s['n']} pieces into {base} ({len(data)} bytes)")
                made.append(base)
            if dry_run:
                continue
            for it in s["parts"].values():
                requests.delete(f"{GRAPH}/drives/{drive_id}/items/{it['id']}", headers=headers, timeout=60)
        except requests.RequestException as e:
            log(f" - attachment pieces for {base}: couldn't join them ({type(e).__name__}); trying again next run")
    return made
