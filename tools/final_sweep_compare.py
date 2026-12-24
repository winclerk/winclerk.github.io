"""Read-only: downloads each website document and the records portal copy it
was matched to, and reports whether they are the same file or the same text.
Changes nothing."""
import json, hashlib, subprocess, sys, time, urllib.request, os, re, zipfile, io, difflib
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
pairs = json.load(open("tools/final_sweep_pairs.json"))

def get(url, tries=4):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read(), r.headers.get("Content-Type", "")
        except Exception as ex:
            err = ex; time.sleep(5 * (i + 1))
    return None, str(err)[:100]

def text(b, name):
    try:
        if b[:4] == b"%PDF":
            p = subprocess.run(["pdftotext", "-l", "3", "-", "-"], input=b, capture_output=True, timeout=60)
            t = p.stdout.decode("utf-8", "replace")
        elif b[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(b))
            n = "word/document.xml" if "word/document.xml" in z.namelist() else ("content.xml" if "content.xml" in z.namelist() else None)
            t = re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8", "replace")) if n else ""
        else:
            t = ""
    except Exception:
        t = ""
    return " ".join(t.split())[:4000].lower()

for src, cands in pairs.items():
    wb, wt = get(src)
    if wb is None:
        print("CMP\t" + src + "\tWEBFAIL\t" + wt, flush=True); continue
    wh = hashlib.sha256(wb).hexdigest()
    wtext = text(wb, src)
    best = None
    for name, u in cands:
        sep = "&" if "?" in u else "?"
        pb, pt = get(u + sep + "download=1")
        if pb is None or pb[:15].lower().startswith(b"<!doctype html") or pb[:6].lower() == b"<html>":
            res = ("PORTALFAIL", name, 0.0); best = best or res; continue
        if hashlib.sha256(pb).hexdigest() == wh:
            best = ("SAME", name, 1.0); break
        r = difflib.SequenceMatcher(None, wtext, text(pb, name)).ratio() if wtext else 0.0
        if not best or best[0] == "PORTALFAIL" or r > best[2]:
            best = ("TEXT", name, r)
    if not cands:
        best = ("NOCAND", "", 0.0)
    print("CMP\t%s\t%s\t%s\t%.2f\t%d\t%s" % (src, best[0], best[1], best[2], len(wb), "notext" if not wtext else ""), flush=True)
