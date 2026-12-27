"""Offline check: GitHubBatch builds again on the new head when another job
committed in between (422), and never forces. Run: python tools/test_github_batch.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import github_batch

class R:
    def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
    def json(self): return self._b
    def raise_for_status(self):
        if self.status_code >= 400: raise RuntimeError(self.status_code)

heads = ["h1", "h2"]; patches = []; parents = []
def get(url, **k):
    if "/git/ref/" in url: return R(200, {"object": {"sha": heads[0]}})
    return R(200, {"tree": {"sha": "t-" + url.rsplit("/", 1)[1]}})
def post(url, json=None, **k):
    if url.endswith("/blobs"): return R(201, {"sha": "b1"})
    if url.endswith("/trees"): return R(201, {"sha": "tree"})
    parents.append(json["parents"][0]); return R(201, {"sha": "c%d" % len(parents)})
def patch(url, json=None, **k):
    patches.append(json)
    if len(patches) == 1:      # someone else committed: head moves to h2
        heads.pop(0); return R(422)
    return R(200)

github_batch.requests.get, github_batch.requests.post, github_batch.requests.patch = get, post, patch
github_batch.time.sleep = lambda s: None
b = github_batch.GitHubBatch("o/r", "tok"); b.add("x.json", "{}")
sha = b.flush("msg")
assert parents == ["h1", "h2"], parents
assert all(p["force"] is False for p in patches)
assert sha == "c2"
print("github_batch checks passed")
