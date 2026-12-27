"""Offline checks for the remembered sharing links (link_cache.py + sync.make_link).
Run from the repo root:  python tools/test_link_cache.py
No Microsoft or GitHub calls: Graph is replaced by a fake."""
import os, sys, json, tempfile, unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET", "GH_PAT"):
    os.environ.setdefault(k, "x")
import sync
from link_cache import LinkCache


def iso(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace("+00:00", "Z")


class FakeGraph:
    def __init__(self, exp_days=200):
        self.calls, self.exp_days = [], exp_days
    def create(self, token, drive_id, item_id):
        self.calls.append(item_id)
        return {"id": "p-" + item_id, "link": {"webUrl": f"https://x/{item_id}/{len(self.calls)}"},
                "expirationDateTime": iso(self.exp_days)}


class LinkCacheTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "c", "links.json")
        self.fake = FakeGraph()
        self._orig = sync._create_anon_link
        sync._create_anon_link = self.fake.create

    def tearDown(self):
        sync._create_anon_link = self._orig
        sync._links = None

    def run_sync(self, day, items=("a", "b", "c"), force=False):
        sync._links = LinkCache(self.path, today=day, force_full=force)
        urls = [sync.make_link("t", "d1", i) for i in items]
        sync._links.save()
        return urls, sync._links

    def test_first_run_asks_for_everything(self):
        urls, c = self.run_sync("2026-12-27")
        self.assertTrue(c.full)
        self.assertEqual(self.fake.calls, ["a", "b", "c"])
        self.assertEqual((c.hits, c.asked), (0, 3))

    def test_same_day_reuses_links(self):
        first, _ = self.run_sync("2026-12-27")
        self.fake.calls.clear()
        second, c = self.run_sync("2026-12-27")
        self.assertFalse(c.full)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(first, second)

    def test_new_file_asked_old_files_reused(self):
        self.run_sync("2026-12-27")
        self.fake.calls.clear()
        _, c = self.run_sync("2026-12-27", items=("a", "b", "c", "new"))
        self.assertEqual(self.fake.calls, ["new"])
        self.assertEqual((c.hits, c.asked), (3, 1))

    def test_removed_file_drops_out(self):
        self.run_sync("2026-12-27")
        self.run_sync("2026-12-27", items=("a",))
        with open(self.path) as f:
            self.assertEqual(list(json.load(f)["links"]), ["d1|a"])

    def test_next_day_is_full_refresh(self):
        self.run_sync("2026-12-27")
        self.fake.calls.clear()
        _, c = self.run_sync("2026-12-28")
        self.assertTrue(c.full)
        self.assertEqual(self.fake.calls, ["a", "b", "c"])
        # ...and later runs that day reuse again.
        self.assertFalse(LinkCache(self.path, today="2026-12-28").full)

    def test_force_full(self):
        self.run_sync("2026-12-27")
        self.fake.calls.clear()
        _, c = self.run_sync("2026-12-27", force=True)
        self.assertEqual(self.fake.calls, ["a", "b", "c"])

    def test_expiring_link_is_asked_again(self):
        self.fake.exp_days = 10           # inside LINK_REFRESH_DAYS
        sync._links = LinkCache(self.path, today="2026-12-27")
        # SharePoint keeps returning a near-expiry link; refresh path deletes + recreates.
        orig_delete = sync._http.delete
        self.addCleanup(setattr, sync._http, "delete", orig_delete)
        sync._http.delete = lambda *a, **k: type("R", (), {"ok": True, "status_code": 204})()
        sync.make_link("t", "d1", "a"); sync._links.save()
        self.fake.calls.clear()
        sync._links = LinkCache(self.path, today="2026-12-27")
        sync.make_link("t", "d1", "a")
        self.assertTrue(self.fake.calls, "a link close to expiring must not be reused")

    def test_broken_cache_file_means_full_run(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write("{not json")
        _, c = self.run_sync("2026-12-27")
        self.assertTrue(c.full)

    def test_no_cache_object_behaves_as_before(self):
        sync._links = None
        sync.make_link("t", "d1", "a"); sync.make_link("t", "d1", "a")
        self.assertEqual(self.fake.calls, ["a", "a"])

    def test_folder_link_still_checks_internal_only(self):
        self.run_sync("2026-12-27", items=("folder1",))
        sync._links = LinkCache(self.path, today="2026-12-27")
        orig_get, orig_check, orig_remove = sync.get_item, sync.folder_contains_internal, sync.remove_anon_links
        seen = []
        try:
            sync.get_item = lambda t, d, p: {"id": "folder1"}
            sync.folder_contains_internal = lambda t, d, p=None: (seen.append(p) or True)
            sync.remove_anon_links = lambda *a: seen.append("removed")
            self.assertIsNone(sync.make_folder_link("t", "d1", "Some/Folder"))
            self.assertEqual(seen, ["Some/Folder", "removed"])
        finally:
            sync.get_item, sync.folder_contains_internal, sync.remove_anon_links = orig_get, orig_check, orig_remove


if __name__ == "__main__":
    unittest.main(verbosity=2)
