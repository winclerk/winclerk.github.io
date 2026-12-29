"""
news_post.py - posts Town news to winchesterwi.com from SharePoint.

WHAT IT DOES (once per portal sync, called near the end of sync.py's main())
  1. News items. Every Word file (.docx) directly inside the "News" library
     on the Governance SharePoint site becomes a WordPress post in the
     "News & Announcements" category.
       - The first line of the document is the post title; the rest is the body.
       - Pictures in the document are uploaded to the website's Media Library.
       - Edit the Word file and the post updates at the next sync.
       - Move the file into the library's "Internal Only" folder (drafts) or
         delete it, and the post is switched to Draft on the website (hidden,
         not deleted, so it can come back).
     Anything inside "Internal Only" (or any subfolder) is never posted.
  2. Legal notices. Every NEW PDF in Governance > Notices gets a short post,
     "Notice – <name>", linking to the notice on the Records Portal, the same
     as the hand-made posts. Notices are posted once and never changed again,
     so you can edit or trash the post in WordPress and the sync leaves it alone.
  3. public/news.json. A list of what is currently posted, for the Clerk Hub
     and the portal.

WHAT IT NEEDS (GitHub > Settings > Secrets and variables > Actions)
  WP_USER          the WordPress user name the posts are made by
  WP_APP_PASSWORD  an Application Password for that user (Users > Profile)
  Without both, this step prints a note and does nothing, so the rest of the
  sync is never affected.

ITS MEMORY
  news_state.json (committed with every sync) remembers which SharePoint file
  or notice belongs to which WordPress post. The first run with no
  news_state.json records the notices that already exist and posts none of
  them, so old notices are not posted twice.

SWITCHES (below): AUTO_NOTICE_POSTS, NEWS_SITE_PATH, NEWS_LIBRARY, NEWS_CATEGORY_ID.
"""

import base64
import hashlib
import io
import html
import json
import os
import re
import urllib.parse
from datetime import datetime, timezone

import requests

# ── Settings ────────────────────────────────────────────────────────────
WP_URL            = "https://winchesterwi.com"
NEWS_CATEGORY_ID  = 14                  # "News & Announcements"
NEWS_SITE_PATH    = "/sites/Governance"
NEWS_LIBRARY      = "News"
AUTO_NOTICE_POSTS = True                # False = stop making notice posts
PORTAL_URL        = "https://records.winchesterwi.com"
STATE_FILE        = "news_state.json"
PUBLIC_FILE       = "public/news.json"
SKIP_FOLDER_NAME  = "Internal Only"
TIMEOUT           = 30


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── State ───────────────────────────────────────────────────────────────
def load_state(path=STATE_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
        s.setdefault("news", {})
        s.setdefault("notices", {})
        s["_fresh"] = False
        return s
    except FileNotFoundError:
        return {"news": {}, "notices": {}, "_fresh": True}
    except Exception as e:
        # A damaged file must not cause duplicate posts: stop this step.
        raise RuntimeError(f"{path} could not be read ({e}); fix or delete it in GitHub") from e


def _dump_state(state):
    out = {k: v for k, v in state.items() if not k.startswith("_")}
    return json.dumps(out, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


# ── WordPress ───────────────────────────────────────────────────────────
class WordPress:
    def __init__(self, base, user, app_password, session=None):
        self.api = base.rstrip("/") + "/wp-json/wp/v2"
        self.s = session or requests.Session()
        self.s.auth = (user, app_password.replace(" ", ""))
        # The town's web host drops the normal Authorization header before WordPress sees it,
        # so the same sign-in also goes in X-WP-Basic. The website snippet in
        # wordpress/news-signin-snippet.php hands it to WordPress, which checks the
        # Application Password as usual. (Remove both if the host ever passes the header.)
        pair = f"{user}:{app_password.replace(' ', '')}".encode("utf-8")
        self.s.headers["X-WP-Basic"] = "Basic " + base64.b64encode(pair).decode("ascii")
        self.s.headers["User-Agent"] = "Winchester-Sync/1.0 (news)"

    def _check(self, r, what):
        if not r.ok:
            raise RuntimeError(f"WordPress {what} failed ({r.status_code}): {r.text[:300]}")
        return r.json()

    def whoami(self):
        return self._check(self.s.get(f"{self.api}/users/me", params={"context": "edit"}, timeout=TIMEOUT), "sign-in check")

    def get_post(self, post_id):
        r = self.s.get(f"{self.api}/posts/{post_id}", params={"context": "edit"}, timeout=TIMEOUT)
        if r.status_code in (404, 410):
            return None
        return self._check(r, f"read post {post_id}")

    def find_by_title(self, title, author=None):
        """Posts (any status) whose title is exactly this. Guards against
        duplicates if news_state.json is ever lost. With author, only that
        user's posts count, so older hand-made posts are never touched."""
        params = {"search": title, "status": "publish,draft,pending,private,future",
                  "per_page": 20, "context": "edit"}
        if author:
            params["author"] = author
        r = self.s.get(f"{self.api}/posts", params=params, timeout=TIMEOUT)
        posts = self._check(r, "search posts")
        want = _norm_title(title)
        return [p for p in posts if _norm_title((p.get("title") or {}).get("raw", "")) == want]

    def create_post(self, title, html, status="publish"):
        return self._check(self.s.post(f"{self.api}/posts", json={
            "title": title, "content": html, "status": status,
            "categories": [NEWS_CATEGORY_ID]}, timeout=TIMEOUT), "create post")

    def list_news(self):
        """Every published post in the News & Announcements category, old and
        new, with its own WordPress link (read only)."""
        out, page = [], 1
        while True:
            r = self.s.get(f"{self.api}/posts", params={
                "categories": NEWS_CATEGORY_ID, "status": "publish", "per_page": 100,
                "page": page, "orderby": "date", "order": "desc",
                "_fields": "id,date,link,title,author"}, timeout=TIMEOUT)
            if r.status_code == 400 and page > 1:
                break  # past the last page
            batch = self._check(r, "list news posts")
            out += batch
            if len(batch) < 100 or page >= 50:
                break
            page += 1
        return out

    def update_post(self, post_id, **fields):
        return self._check(self.s.post(f"{self.api}/posts/{post_id}", json=fields, timeout=TIMEOUT),
                           f"update post {post_id}")

    def upload_image(self, filename, data, content_type):
        r = self.s.post(f"{self.api}/media", data=data, timeout=60, headers={
            "Content-Type": content_type,
            "Content-Disposition": f'attachment; filename="{filename}"'})
        return self._check(r, f"upload picture {filename}")


def _norm_title(t):
    t = re.sub(r"<[^>]+>", "", t or "")
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip().lower()


# ── Word file -> title + HTML ───────────────────────────────────────────
def docx_to_post(docx_bytes, image_uploader=None, base_name="news"):
    """Returns (title, body_html). The first non-empty block is the title."""
    import mammoth

    counter = {"n": 0}

    def convert_image(image):
        counter["n"] += 1
        ext = (image.content_type or "image/png").split("/")[-1].replace("jpeg", "jpg")
        with image.open() as f:
            data = f.read()
        if image_uploader is None:
            return {}
        src = image_uploader(f"{base_name}-{counter['n']}.{ext}", data, image.content_type or "image/png")
        return {"src": src, "alt": image.alt_text or ""}

    result = mammoth.convert_to_html(io.BytesIO(docx_bytes),
                                     convert_image=mammoth.images.img_element(convert_image))
    html = result.value.strip()
    m = re.match(r"\s*<(h[1-6]|p)\b[^>]*>(.*?)</\1>", html, re.S)
    if not m:
        return "", html
    title = re.sub(r"<[^>]+>", "", m.group(2))
    title = title.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').strip()
    body = html[m.end():].strip()
    if not title:  # first block was empty or only a picture: try again on the rest
        t2, b2 = docx_to_post_from_html(body)
        return t2, b2
    return title, body


def docx_to_post_from_html(html):
    m = re.match(r"\s*<(h[1-6]|p)\b[^>]*>(.*?)</\1>", html, re.S)
    if not m:
        return "", html
    title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
    return title, html[m.end():].strip()


# ── Notices ─────────────────────────────────────────────────────────────
def notice_title(doc):
    label = (doc.get("label") or "").strip()
    label = re.sub(r"\s*Notice$", "", label).strip()
    return f"Notice – {label}" if label else "Notice"


def notice_link(doc):
    return f"{PORTAL_URL}/governance.html?doc={urllib.parse.quote(doc['url'], safe='')}#lib-notices"


def notice_html(doc):
    return f'<p><a href="{notice_link(doc)}">View on Winchester Records Portal</a></p>'


def governance_notices(data):
    for lib in (((data.get("sites") or {}).get("governance") or {}).get("libraries") or []):
        if lib.get("name") == "Notices":
            return [d for d in lib.get("documents", []) if d.get("url") and d.get("filename")]
    return None  # library missing this run: do nothing with notices


# ── SharePoint News library ─────────────────────────────────────────────
def list_news_files(token, sp):
    """Word files directly in the News library (never subfolders)."""
    site_id = sp["get_site_id"](token, NEWS_SITE_PATH)
    drive_id = sp["get_drive_id"](token, site_id, NEWS_LIBRARY)
    items = sp["list_root"](token, drive_id)
    files = [i for i in items if "file" in i and i["name"].lower().endswith(".docx")
             and not i["name"].startswith("~$")]
    return drive_id, files


# ── Main step ───────────────────────────────────────────────────────────
def run(token, data, sp, write_github_file, wp=None, state=None, env=None):
    """sp: dict of sync.py helpers (get_site_id, get_drive_id, list_root, download_file).
    Returns a short summary dict (also stored in news_state.json as last_run)."""
    env = os.environ if env is None else env
    if wp is None:
        user, pw = env.get("WP_USER"), env.get("WP_APP_PASSWORD")
        if not user or not pw:
            print("  News posting is not set up yet (WP_USER / WP_APP_PASSWORD secrets missing). Skipping.")
            return {"skipped": "not set up"}
        wp = WordPress(WP_URL, user, pw)
    state = load_state() if state is None else state
    fresh = state.pop("_fresh", False)
    summary = {"time": _now(), "created": [], "updated": [], "hidden": [], "errors": []}
    changed = False

    try:
        me = (wp.whoami() or {}).get("id")
        if not me:
            raise RuntimeError("WordPress did not say which user this is")
    except Exception as e:
        summary["errors"].append(f"Could not sign in to WordPress: {e}")
        print(f"  {summary['errors'][-1]}")
        state["last_run"] = summary
        write_github_file(STATE_FILE, _dump_state(state))
        return summary

    # 1. News items from Word files
    try:
        drive_id, files = list_news_files(token, sp)
        listing_ok = True
    except Exception as e:
        summary["errors"].append(f"Could not read the SharePoint News library: {e}")
        print(f"  {summary['errors'][-1]}")
        files, listing_ok = [], False

    seen = set()
    for f in files:
        fid = f["id"]
        seen.add(fid)
        entry = state["news"].get(fid)
        stamp = f.get("lastModifiedDateTime", "") + "|" + str(f.get("size", ""))
        if entry and entry.get("stamp") == stamp and entry.get("status") == "publish":
            continue
        try:
            raw = sp["download_file"](token, drive_id, fid)
            if raw is None:
                raise RuntimeError("download failed")
            base = re.sub(r"[^a-z0-9]+", "-", f["name"].rsplit(".", 1)[0].lower()).strip("-") or "news"
            uploader = lambda name, b, ct: wp.upload_image(name, b, ct)["source_url"]
            title, body = docx_to_post(raw, uploader, base)
            if not title:
                raise RuntimeError("the document is empty (the first line becomes the title)")
            if entry and entry.get("post_id") and wp.get_post(entry["post_id"]):
                p = wp.update_post(entry["post_id"], title=title, content=body, status="publish")
                summary["updated"].append(title)
            else:
                existing = wp.find_by_title(title, author=me)
                if existing:
                    p = wp.update_post(existing[0]["id"], title=title, content=body, status="publish")
                    summary["updated"].append(title)
                else:
                    p = wp.create_post(title, body)
                    summary["created"].append(title)
            state["news"][fid] = {"post_id": p["id"], "link": p.get("link", ""), "title": title,
                                  "file": f["name"], "stamp": stamp, "status": "publish",
                                  "posted": (entry or {}).get("posted") or _now()[:10]}
            changed = True
        except Exception as e:
            summary["errors"].append(f"{f['name']}: {e}")
            print(f"  News: {f['name']}: {e}")

    if listing_ok:
        for fid, entry in list(state["news"].items()):
            if fid in seen or entry.get("status") != "publish":
                continue
            try:
                if wp.get_post(entry["post_id"]):
                    wp.update_post(entry["post_id"], status="draft")
                entry["status"] = "draft"
                summary["hidden"].append(entry.get("title", fid))
                changed = True
            except Exception as e:
                summary["errors"].append(f"Hide '{entry.get('title')}': {e}")

    # 2. Notice posts
    notices = governance_notices(data)
    if AUTO_NOTICE_POSTS and notices is not None:
        if fresh or not state.get("notices_seeded"):
            for d in notices:
                state["notices"].setdefault(d["filename"], {"post_id": None, "seeded": True})
            state["notices_seeded"] = _now()[:10]
            changed = True
            print(f"  First run: recorded {len(notices)} existing notice(s); none posted.")
        else:
            for d in notices:
                if d["filename"] in state["notices"]:
                    continue
                title = notice_title(d)
                try:
                    existing = wp.find_by_title(title)
                    p = existing[0] if existing else wp.create_post(title, notice_html(d))
                    (summary["updated"] if existing else summary["created"]).append(title)
                    state["notices"][d["filename"]] = {"post_id": p["id"], "link": p.get("link", ""),
                                                       "title": title, "posted": _now()[:10],
                                                       "made": not existing}
                    changed = True
                except Exception as e:
                    summary["errors"].append(f"{d['filename']}: {e}")
            # A notice taken down (e.g. a cancelled quorum notice) takes down the post this made.
            # Posts made by hand, or adopted by title, are never touched.
            current = {d["filename"] for d in notices}
            for fn, e in state["notices"].items():
                if fn in current or not e.get("made") or not e.get("post_id") or e.get("status") == "draft":
                    continue
                try:
                    if wp.get_post(e["post_id"]):
                        wp.update_post(e["post_id"], status="draft")
                    e["status"] = "draft"
                    summary["hidden"].append(e.get("title", fn))
                    changed = True
                except Exception as ex:
                    summary["errors"].append(f"Hide notice '{e.get('title')}': {ex}")

    # 3. public/news.json: every published news post, including the ones
    # made by hand before this existed, each with its own WordPress link.
    notice_ids = {e.get("post_id") for e in state["notices"].values() if e.get("post_id")}
    try:
        posts = wp.list_news()
        items = []
        for p in posts:
            t = html.unescape(re.sub(r"<[^>]+>", "", (p.get("title") or {}).get("rendered", ""))).strip()
            kind = "notice" if (p.get("id") in notice_ids or t.lower().startswith("notice")) else "news"
            items.append({"title": t, "link": p.get("link", ""), "posted": (p.get("date") or "")[:10],
                          "kind": kind, "auto": p.get("author") == me})
    except Exception as e:
        summary["errors"].append(f"Could not list news posts: {e}")
        items = None
    if items is not None:
        items.sort(key=lambda x: x["posted"], reverse=True)
        try:
            with open(PUBLIC_FILE, encoding="utf-8") as fh:
                old_items = json.load(fh).get("items")
        except Exception:
            old_items = None
        if items != old_items:
            changed = True
        public = json.dumps({"updated": summary["time"], "count": len(items), "items": items},
                            indent=2, ensure_ascii=False) + "\n"
    else:
        public = None

    prev_errors = (state.get("last_run") or {}).get("errors")
    state["last_run"] = summary
    if changed or summary["errors"] or prev_errors:
        write_github_file(STATE_FILE, _dump_state(state))
        if public is not None:
            write_github_file(PUBLIC_FILE, public)
    print(f"  News: {len(summary['created'])} new, {len(summary['updated'])} updated, "
          f"{len(summary['hidden'])} hidden, {len(summary['errors'])} problem(s).")
    return summary
