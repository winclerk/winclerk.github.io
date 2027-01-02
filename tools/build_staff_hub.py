"""build_staff_hub.py: copies the Clerk Hub into hub/ as the staff Hub, with Microsoft 365 sign-in in place of Claude.

The Clerk Hub is Luke's Claude page. John and Adeline (Luke, Dec 31, 2026: "John and Adeline should
realistically have the same access as me") use the same files at https://records.winchesterwi.com/hub/,
signed in with their own Town Microsoft 365 account. Nothing in the Hub's own files changes: this script
only copies them and adds the staff/ scripts at the top of index.html (see hub/staff/staff.js).

Run it whenever the Clerk Hub changes, with a folder holding every file of the live Hub (the same
paths the Claude page serves, sign/ included), then open a pull request with what changed in hub/:

    python3 tools/build_staff_hub.py /path/to/hub-files 1798702564-507a

The second argument is the Claude Hub version the files came from; it goes in hub/HUB-VERSION.txt.
Files in hub/ that the Hub no longer has are removed, except hub/staff/, hub/board/ (the Town Board page) and what this script makes.
No Claude, no credits.
"""
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "hub")
KEEP = {"staff", "board", "manifest.webmanifest", "HUB-VERSION.txt", "icon-192.png", "icon-512.png"}
MARK = "<!-- Staff Hub: Microsoft 365 sign-in in place of Claude (tools/build_staff_hub.py) -->"
HEAD_ADD = "\n".join([
    MARK,
    '<meta name="robots" content="noindex, nofollow">',
    '<link rel="manifest" href="manifest.webmanifest">',
    '<link rel="icon" href="icon-192.png">',
    '<link rel="stylesheet" href="staff/staff.css">',
    '<script src="staff/config.js"></script>',
    '<script src="staff/msal-browser.min.js"></script>',
    '<script src="staff/graphmcp.js"></script>',
    '<script src="staff/staff.js"></script>',
])
MANIFEST = """{
  "name": "Clerk Hub",
  "short_name": "Clerk Hub",
  "description": "Town of Winchester Clerk Hub, for Town staff signed in with Microsoft 365",
  "start_url": "./",
  "scope": "./",
  "display": "standalone",
  "background_color": "#F5F7F6",
  "theme_color": "#00505A",
  "icons": [
    {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}
  ]
}
"""


def add_head(html):
    """Puts the staff scripts right after <meta charset>, before any of the Hub's own scripts."""
    if MARK in html:
        raise SystemExit("index.html already has the staff scripts: give the Hub's own files, not hub/")
    m = re.search(r"<meta\s+charset=[^>]*>", html, re.I)
    if not m:
        raise SystemExit("index.html has no <meta charset> to put the staff scripts after")
    first_script = re.search(r"<script\b", html, re.I)
    if first_script and first_script.start() < m.end():
        raise SystemExit("index.html has a script before <meta charset>; the staff scripts must load first")
    return html[:m.end()] + "\n" + HEAD_ADD + html[m.end():]


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, version = os.path.abspath(sys.argv[1]), sys.argv[2].strip()
    if not re.fullmatch(r"[0-9A-Za-z-]{4,40}", version):
        raise SystemExit("version looks wrong: " + version)
    if not os.path.isfile(os.path.join(src, "index.html")):
        raise SystemExit("no index.html in " + src)
    wanted = set()
    for base, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            if n.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(base, n), src)
            if rel.split(os.sep)[0] in KEEP:
                raise SystemExit("the Hub has a file where the staff Hub keeps its own: " + rel)
            wanted.add(rel)
    # remove what the Hub no longer has
    for base, dirs, names in os.walk(OUT):
        rel_base = os.path.relpath(base, OUT)
        if rel_base.split(os.sep)[0] in KEEP:
            continue
        for n in names:
            rel = os.path.normpath(os.path.join(rel_base, n))
            if rel.split(os.sep)[0] in KEEP:
                continue
            if rel not in wanted:
                os.remove(os.path.join(OUT, rel))
                print("removed", rel)
    for rel in sorted(wanted):
        dst = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if rel == "index.html":
            with open(os.path.join(src, rel), encoding="utf-8") as f:
                html = add_head(f.read())
            with open(dst, "w", encoding="utf-8", newline="") as f:
                f.write(html)
        else:
            shutil.copyfile(os.path.join(src, rel), dst)
    for base, dirs, names in os.walk(OUT, topdown=False):
        if not os.listdir(base) and base != OUT:
            os.rmdir(base)
    with open(os.path.join(OUT, "manifest.webmanifest"), "w", encoding="utf-8") as f:
        f.write(MANIFEST)
    with open(os.path.join(OUT, "HUB-VERSION.txt"), "w", encoding="utf-8") as f:
        f.write("Copied from the Clerk Hub (Claude page) version " + version + "\n")
    print(f"hub/: {len(wanted)} Hub files from version {version}")


if __name__ == "__main__":
    main()
