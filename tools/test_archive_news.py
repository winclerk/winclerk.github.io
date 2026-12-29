"""Offline checks for archive_news.py (no network, no secrets).
Run from the repo root:  python tools/test_archive_news.py
Needs: requests, pandoc, python-docx. Uses a fake website feed and a fake SharePoint."""
import csv
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import archive_news as A  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails += 1


posts = [{"id": i, "date": f"2025-{(i % 12) + 1:02d}-10T09:00:00", "link": f"https://winchesterwi.com/p{i}/",
          "title": {"rendered": "Quorum Notice &#8211; 8/27/2025" if i in (1, 2) else f"Post {i} &amp; Fees"},
          "content": {"rendered": f"<p>Body {i} <a href='https://example.org/a.pdf'>agenda</a></p>"}}
         for i in range(1, 131)]
posts.append({"id": 999, "date": "2025-06-19T15:53:51", "link": "https://winchesterwi.com/e/",
              "title": {"rendered": ""}, "content": {"rendered": ""}})


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        qs = parse_qs(urlparse(self.path).query)
        page, per = int(qs["page"][0]), int(qs["per_page"][0])
        chunk = posts[(page - 1) * per:page * per]
        if not chunk:
            self.send_response(400)
            self.end_headers()
            return
        b = json.dumps(chunk).encode()
        self.send_response(200)
        self.send_header("X-WP-TotalPages", str((len(posts) + per - 1) // per))
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
got = A.fetch_posts(f"http://127.0.0.1:{srv.server_port}")
check(len(got) == len(posts), "every post fetched across two pages")

out = tempfile.mkdtemp()
check(A.main(out, got) == 0, "archive made")
docx = [f for f in os.listdir(out) if f.endswith(".docx")]
rows = list(csv.DictReader(open(os.path.join(out, "News archive list.csv"), encoding="utf-8-sig")))
check(len(docx) == len(rows) == len(posts), "one Word file and one list row per post")
q = [r["Word file"] for r in rows if r["Title"].startswith("Quorum")]
check(len(set(q)) == 2, "two posts with the same title get two file names")
check(any(r["Title"] == "Post 5 & Fees" for r in rows), "titles decoded")
from docx import Document  # noqa: E402
t = "\n".join(p.text for p in Document(os.path.join(out, q[0])).paragraphs)
check("Original: https://winchesterwi.com/p" in t and t.count("Quorum Notice") == 1, "Word file has its original link, title once")


class Resp:
    def __init__(self, obj=None, status=200):
        self._o, self.status_code = obj, status

    def json(self):
        return self._o


class FakeG:
    def __init__(self, has_library=False):
        self.files, self.made_library, self.has = {}, False, has_library

    def req(self, method, path, ok404=False, **kw):
        from urllib.parse import unquote
        if path.startswith("/sites/") and ":/sites/" in path:
            return Resp({"id": "S"})
        if path == "/sites/S/drives":
            return Resp({"value": [{"id": "ND", "name": "News", "webUrl": "x/News"}] if self.has else
                         [{"id": "DD", "name": "Documents", "webUrl": "x/Shared%20Documents"}]})
        if path == "/sites/S/lists" and method == "POST":
            self.made_library = kw["json"]["list"]["template"] == "documentLibrary"
            self.has = True
            return Resp({"id": "L"})
        if path == "/sites/S/lists/L/drive":
            return Resp({"id": "ND"})
        if path == "/drives/ND/root/children" and method == "POST":
            self.files[kw["json"]["name"]] = "folder"
            return Resp({})
        if path.startswith("/drives/ND/root:/"):
            rest = unquote(path[len("/drives/ND/root:/"):])
            if rest.endswith(":/content"):
                self.files[rest[:-9]] = kw["data"]
                return Resp({})
            if rest in self.files:
                return Resp({"id": "x"})
            if ok404:
                return None
        raise RuntimeError(f"unexpected {method} {path}")


g = FakeG()
added, kept = A.upload_all(out, g)
check(g.made_library and "Archive" in g.files and "Internal Only" in g.files, "News library and its folders made")
check(added == len(posts) and all(f"Archive/{d}" in g.files for d in docx), "every Word file put in News > Archive")
check("Archive/News archive list.csv" in g.files, "list of posts with links put there too")
added2, kept2 = A.upload_all(out, g)
check(added2 == 0 and kept2 == len(posts), "running it again adds no copies")

shutil.rmtree(out, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
