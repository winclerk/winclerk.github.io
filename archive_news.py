"""
Moves the website's past news posts into the new news setup (one time, safe to re-run).

Reads every published post in the "News & Announcements" category from
winchesterwi.com's public feed (no sign-in, changes nothing on the website),
saves each one as a Word file (title, posted date, original link, the post),
plus a web-page copy and a list of all posts with their original links, and
puts them in SharePoint: Governance > News > Archive. The News library (and its
Internal Only folder for drafts) is made if it isn't there yet.

The posts stay on the website exactly as they are, with the same links. The
news posting (news_post.py) only reads Word files at the top of the News library,
so nothing in Archive is ever posted again.

Run it from GitHub: Actions > Move old news posts > Run workflow. A file that is
already in Archive is left as it is, so running it twice makes no copies.
Logs show counts only. Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET.
"""
import csv
import html
import os
import re
import subprocess
import sys

import requests

WP_URL = "https://winchesterwi.com"
SP_HOST = "townofwinchester54557.sharepoint.com"
NEWS_SITE = "/sites/Governance"
NEWS_LIBRARY = "News"
ARCHIVE_FOLDER = "Archive"
DRAFT_FOLDER = "Internal Only"
GRAPH = "https://graph.microsoft.com/v1.0"
NEWS_CATEGORY_ID = 14
OUT_DIR = "news-archive"
TIMEOUT = 30


def fetch_posts(base=WP_URL, session=None):
    s = session or requests.Session()
    s.headers["User-Agent"] = "Winchester-Sync/1.0 (news archive)"
    api = base.rstrip("/") + "/wp-json/wp/v2/posts"
    posts, page = [], 1
    while True:
        r = s.get(api, params={"categories": NEWS_CATEGORY_ID, "per_page": 100, "page": page,
                               "orderby": "date", "order": "asc",
                               "_fields": "id,date,link,title,content"}, timeout=TIMEOUT)
        if r.status_code == 400 and page > 1:
            break
        r.raise_for_status()
        batch = r.json()
        posts += batch
        total_pages = int(r.headers.get("X-WP-TotalPages", "1") or 1)
        if page >= total_pages or len(batch) < 100:
            break
        page += 1
    return posts


def _text(rendered):
    return html.unescape(re.sub(r"<[^>]+>", "", rendered or "")).strip()


def file_name(date, title, used):
    base = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")[:70].rstrip("-") or "post"
    name = f"{date[:10]}_{base}"
    n, out = 2, name
    while out.lower() in used:
        out, n = f"{name}-{n}", n + 1
    used.add(out.lower())
    return out


def page_html(title, date, link, body):
    t, l = html.escape(title), html.escape(link, quote=True)
    return (f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"></head><body>\n"
            f"<h1>{t}</h1>\n<p><em>Posted {html.escape(date[:10])} on the Town of Winchester website. "
            f"Original: <a href=\"{l}\">{l}</a></em></p>\n<hr>\n{body}\n</body></html>\n")


def to_docx(html_path, docx_path):
    """Word copy through pandoc. Returns an error string, or None."""
    try:
        r = subprocess.run(["pandoc", html_path, "-f", "html", "-t", "docx", "-o", docx_path],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            return (r.stderr or "pandoc failed").strip()[:300]
        return None
    except Exception as e:
        return str(e)


def main(out_dir=OUT_DIR, posts=None):
    posts = fetch_posts() if posts is None else posts
    os.makedirs(os.path.join(out_dir, "web-copies"), exist_ok=True)
    used, rows, problems = set(), [], []
    for p in posts:
        title = _text((p.get("title") or {}).get("rendered")) or f"Post {p.get('id')}"
        date = p.get("date") or ""
        link = p.get("link") or ""
        body = (p.get("content") or {}).get("rendered") or ""
        name = file_name(date, title, used)
        hp = os.path.join(out_dir, "web-copies", name + ".html")
        with open(hp, "w", encoding="utf-8") as f:
            f.write(page_html(title, date, link, body))
        err = to_docx(hp, os.path.join(out_dir, name + ".docx"))
        if err:
            problems.append(f"{name}: no Word copy ({err}); the web copy is saved")
        rows.append({"Posted": date[:10], "Title": title, "Original link": link,
                     "Word file": "" if err else name + ".docx",
                     "Web copy": "web-copies/" + name + ".html"})
    rows.sort(key=lambda r: r["Posted"])
    with open(os.path.join(out_dir, "News archive list.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["Posted", "Title", "Original link", "Word file", "Web copy"])
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} post(s) to {out_dir}.")
    for x in problems:
        print("  " + x)
    if not rows:
        print("No posts found; nothing to archive.")
        return 1
    return 0


# ── SharePoint (Governance > News > Archive) ──────────────────────────
class Graph:
    def __init__(self, session=None):
        self.s = session or requests.Session()
        t, c, sec = (os.environ.get(k, "") for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"))
        if not all([t, c, sec]):
            raise RuntimeError("missing AZURE_* secrets")
        r = self.s.post(f"https://login.microsoftonline.com/{t}/oauth2/v2.0/token", timeout=TIMEOUT,
                        data={"client_id": c, "client_secret": sec, "grant_type": "client_credentials",
                              "scope": "https://graph.microsoft.com/.default"})
        r.raise_for_status()
        self.s.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    def req(self, method, path, ok404=False, **kw):
        r = self.s.request(method, path if path.startswith("http") else GRAPH + path, timeout=120, **kw)
        if ok404 and r.status_code == 404:
            return None
        r.raise_for_status()
        return r


def q(path):
    return requests.utils.quote(path)


def news_drive(g):
    """The Governance > News library's drive id, making the library if it isn't there."""
    sid = g.req("GET", f"/sites/{SP_HOST}:{NEWS_SITE}", params={"$select": "id"}).json()["id"]
    for d in g.req("GET", f"/sites/{sid}/drives").json()["value"]:
        seg = requests.utils.unquote((d.get("webUrl") or "").rstrip("/").split("/")[-1])
        if d.get("name") == NEWS_LIBRARY or seg.lower() == NEWS_LIBRARY.lower():
            return d["id"]
    lst = g.req("POST", f"/sites/{sid}/lists", json={
        "displayName": NEWS_LIBRARY, "list": {"template": "documentLibrary"},
        "description": "Town news. A Word file at the top of this library becomes a post on the website; "
                       "Internal Only is for drafts; Archive holds the website's earlier posts."}).json()
    print("Made the News library.")
    return g.req("GET", f"/sites/{sid}/lists/{lst['id']}/drive", params={"$select": "id"}).json()["id"]


def ensure_folder(g, drive, name):
    if not g.req("GET", f"/drives/{drive}/root:/{q(name)}", ok404=True, params={"$select": "id"}):
        g.req("POST", f"/drives/{drive}/root/children",
              json={"name": name, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})


def upload_all(out_dir=OUT_DIR, g=None):
    """Put the Word files and the list in News > Archive. Leaves files already there alone."""
    g = g or Graph()
    drive = news_drive(g)
    ensure_folder(g, drive, DRAFT_FOLDER)
    ensure_folder(g, drive, ARCHIVE_FOLDER)
    added = kept = 0
    names = sorted(f for f in os.listdir(out_dir) if f.endswith(".docx")) + ["News archive list.csv"]
    for name in names:
        path = f"{ARCHIVE_FOLDER}/{name}"
        if name.endswith(".docx") and g.req("GET", f"/drives/{drive}/root:/{q(path)}", ok404=True,
                                             params={"$select": "id"}):
            kept += 1
            continue
        with open(os.path.join(out_dir, name), "rb") as f:
            g.req("PUT", f"/drives/{drive}/root:/{q(path)}:/content", data=f.read(),
                  headers={"Content-Type": "application/octet-stream"})
        added += 1 if name.endswith(".docx") else 0
    print(f"SharePoint News > Archive: {added} added, {kept} already there.")
    return added, kept


if __name__ == "__main__":
    rc = main()
    if rc == 0 and "--upload" in sys.argv:
        upload_all()
    sys.exit(rc)
