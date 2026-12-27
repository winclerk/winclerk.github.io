"""
github_batch.py — collect every file a sync run wants to write, then commit
them all in ONE commit at the very end, instead of one Contents-API PUT per
file.

Why this exists: each PUT to /repos/{repo}/contents/{path} creates its own
commit, and every push to `main` triggers GitHub's own "pages build and
deployment" workflow. A single `python sync.py` run that touches data.json,
permits.json, permit_notify_state.json, permit_pdf_state.json and a handful
of permit PDFs was therefore creating 5-10+ commits — and 5-10+ Pages
rebuilds — per run. Batching those into one commit (via the Git Data API:
blobs -> tree -> commit -> ref update) means one push and one Pages deploy
per sync run, no matter how many files changed.

Usage (see sync.py):
    batch = GitHubBatch(GITHUB_REPO, GH_PAT)
    batch.add("data.json", json_text)                      # text
    batch.add("public/permits/2026-DW-01.pdf", pdf_bytes)  # binary (bytes -> binary automatically)
    ...
    batch.flush("Auto-sync from SharePoint [...]")          # call ONCE, at the end
"""

import base64
import time
import requests


class GitHubBatch:
    def __init__(self, repo, token, branch="main"):
        self.repo = repo
        self.branch = branch
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        }
        self._files = {}  # path -> bytes

    def add(self, path, content):
        """Queue a file write for the next flush(). content may be str (utf-8
           text) or bytes (binary, e.g. a PDF). Last write for a given path
           wins if add() is called twice for the same path before flush()."""
        if isinstance(content, str):
            content = content.encode("utf-8")
        self._files[path] = content

    def has_changes(self):
        return bool(self._files)

    def flush(self, message):
        """Commit every queued file in a single commit + single push.
           Returns the new commit sha, or None if nothing was queued.
           Safe to call even with zero queued files (no-op)."""
        if not self._files:
            print("GitHubBatch: nothing queued, skipping commit.")
            return None

        api = f"https://api.github.com/repos/{self.repo}"

        # 1. One blob per queued file (these don't depend on the branch head).
        tree_entries = []
        for path, content in self._files.items():
            blob = requests.post(
                f"{api}/git/blobs",
                headers=self.headers,
                json={"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"},
                timeout=60,
            )
            blob.raise_for_status()
            tree_entries.append({
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": blob.json()["sha"],
            })

        # 2-4. Build a commit on the current head and fast-forward the branch.
        #      force=False, so nothing that landed meanwhile is ever overwritten.
        #      If another job (for example the website hours, which now runs
        #      alongside the portal sync) committed in between, the update is
        #      refused (422): build again on the new head, which keeps that
        #      job's files and adds these. Up to 4 tries.
        for attempt in range(1, 5):
            new_commit_sha = self._commit_on_head(api, tree_entries, message)
            update = requests.patch(
                f"{api}/git/refs/heads/{self.branch}",
                headers=self.headers,
                json={"sha": new_commit_sha, "force": False},
                timeout=30,
            )
            if update.status_code != 422 or attempt == 4:
                break
            print(f"GitHubBatch: {self.branch} moved while committing; trying again on the new head ({attempt}).")
            time.sleep(2 * attempt)
        update.raise_for_status()

        print(f"GitHubBatch: committed {len(self._files)} file(s) in one commit ({new_commit_sha[:7]}).")
        self._files.clear()
        return new_commit_sha

    def _commit_on_head(self, api, tree_entries, message):
        """A new commit with tree_entries layered on the branch's current head."""
        ref = requests.get(f"{api}/git/ref/heads/{self.branch}", headers=self.headers, timeout=30)
        ref.raise_for_status()
        base_commit_sha = ref.json()["object"]["sha"]

        base_commit = requests.get(f"{api}/git/commits/{base_commit_sha}", headers=self.headers, timeout=30)
        base_commit.raise_for_status()
        base_tree_sha = base_commit.json()["tree"]["sha"]

        # New tree layered on the current tree (untouched files are kept as-is).
        tree = requests.post(
            f"{api}/git/trees",
            headers=self.headers,
            json={"base_tree": base_tree_sha, "tree": tree_entries},
            timeout=60,
        )
        tree.raise_for_status()

        new_commit = requests.post(
            f"{api}/git/commits",
            headers=self.headers,
            json={"message": message, "tree": tree.json()["sha"], "parents": [base_commit_sha]},
            timeout=30,
        )
        new_commit.raise_for_status()
        return new_commit.json()["sha"]
