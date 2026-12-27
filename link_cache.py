"""
link_cache.py: remembers each published file's and folder's "Anyone" link
between portal syncs, so sync.py doesn't ask SharePoint for every link again
on every run.

Why: asking SharePoint for a link (createLink) is a "permission" call, which
Microsoft counts as 5 resource units, and an app may use about 1,250 units a
minute. With about 1,000 links that alone took most of a sync's 7-12 minutes.

How it stays safe:
  - A remembered link is only reused while it is more than LINK_REFRESH_DAYS
    (sync.py, 30 days) from expiring. Closer than that, sync.py asks
    SharePoint again, which renews it exactly as before.
  - The first sync of each day (Central time) asks SharePoint for every link
    again and starts a fresh cache, so a link someone removed by hand is
    back within a day. "Run workflow" with "Ask SharePoint for every link"
    ticked does the same at any time.
  - Folder links still go through the Internal Only check on every run;
    only the final createLink call is skipped.
  - The cache only holds links that are already public in data.json. It is
    kept in GitHub's Actions cache (see sync.yml), not committed.

The file is plain JSON:
  {"version": 1, "full_refresh": "YYYY-MM-DD",
   "links": {"<drive id>|<item id>": {"url": "...", "exp": "<ISO time or null>"}}}
"""

import json
import os

VERSION = 1
DEFAULT_PATH = os.path.join(".cache", "sync-links.json")


class LinkCache:
    def __init__(self, path=None, today=None, force_full=False):
        self.path = path or os.environ.get("SYNC_LINK_CACHE") or DEFAULT_PATH
        self.today = today
        self.old = {}
        self.new = {}
        self.hits = 0
        self.asked = 0
        old_day = None
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == VERSION and isinstance(data.get("links"), dict):
                self.old = data["links"]
                old_day = data.get("full_refresh")
        except FileNotFoundError:
            pass
        except Exception as e:
            print(f"  Link cache: could not read {self.path} ({e}); asking SharePoint for every link.")
        # Reuse links only when today's full refresh has already happened.
        self.full = bool(force_full or not self.old or not today or old_day != today)
        self.full_refresh_day = today if self.full else old_day

    @staticmethod
    def key(drive_id, item_id):
        return f"{drive_id}|{item_id}"

    def get(self, drive_id, item_id):
        """The remembered {"url", "exp"} for this item, or None. Always None
        on a full-refresh run."""
        if self.full:
            return None
        entry = self.old.get(self.key(drive_id, item_id))
        if not entry or not entry.get("url"):
            return None
        return entry

    def keep(self, drive_id, item_id, entry):
        """A remembered link was reused this run."""
        self.hits += 1
        self.new[self.key(drive_id, item_id)] = entry

    def put(self, drive_id, item_id, url, exp):
        """SharePoint gave this link this run."""
        self.asked += 1
        self.new[self.key(drive_id, item_id)] = {"url": url, "exp": exp}

    def summary(self):
        kind = "full refresh (asked SharePoint for every link)" if self.full else "reused remembered links"
        return f"Link cache: {kind}; {self.hits} reused, {self.asked} asked of SharePoint."

    def save(self):
        """Write only the links used this run, so removed files drop out."""
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "full_refresh": self.full_refresh_day, "links": self.new}, f)
        os.replace(tmp, self.path)
