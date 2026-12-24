"""Read-only: downloads each website document listed in final_sweep_pairs.json
and prints the start of its text (title, date, meeting), so it can be checked
against the portal copy it was matched to. Changes nothing."""
import json, subprocess, time, urllib.request, re, zipfile, io
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
pairs = json.load(open("tools/final_sweep_pairs.json"))
def get(url, tries=4):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except Exception as ex:
            err = ex; time.sleep(5 * (i + 1))
    return None
def text(b):
    try:
        if b[:4] == b"%PDF":
            return subprocess.run(["pdftotext", "-l", "2", "-", "-"], input=b, capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
        if b[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(b))
            for n in ("word/document.xml", "content.xml"):
                if n in z.namelist():
                    x = z.read(n).decode("utf-8", "replace")
                    x = re.sub(r"</w:p>|</text:p>|</text:h>", "\n", x)
                    return re.sub(r"<[^>]+>", "", x)
    except Exception:
        pass
    return ""
for src in pairs:
    b = get(src)
    if b is None:
        print("TXT\t" + src + "\tWEBFAIL", flush=True); continue
    t = " | ".join(l.strip() for l in text(b).splitlines() if l.strip())
    print("TXT\t%s\t%d\t%s" % (src, len(b), t[:700].replace("\t", " ")), flush=True)
