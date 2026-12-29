"""Checks for hub_pieces.py (files the Clerk Hub sends in pieces). No network: Graph is faked.
Run: python tools/test_hub_pieces.py"""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import hub_pieces  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails += 1


class Resp:
    def __init__(self, code=200, data=None, content=b""):
        self.status_code, self._data, self.content = code, data, content
        self.ok = 200 <= code < 300

    def json(self):
        return self._data

    def raise_for_status(self):
        if not self.ok:
            raise hub_pieces.requests.HTTPError(str(self.status_code))


class FakeGraph:
    """One folder (id F) holding files by name."""
    def __init__(self, files):
        self.files = dict(files)      # name -> bytes
        self.ids = {}
        self.deleted, self.puts = [], []
        self.fail_get = set()

    def _id(self, name):
        return self.ids.setdefault(name, "ID" + str(len(self.ids)))

    def _name(self, item_id):
        return next(n for n, i in self.ids.items() if i == item_id)

    def get(self, url, headers=None, timeout=None):
        if url.endswith("/children?$select=id,name,file,size&$top=999"):
            return Resp(200, {"value": [{"id": self._id(n), "name": n, "file": {}, "size": len(b)} for n, b in self.files.items()]})
        item_id = url.split("/items/")[1].split("/")[0]
        name = self._name(item_id)
        if name in self.fail_get:
            return Resp(503)
        return Resp(200, content=self.files[name])

    def put(self, url, headers=None, data=None, timeout=None):
        name = urllib.parse.unquote(url.split("/items/F:/")[1].split(":/content")[0])
        if name in self.files:
            if "conflictBehavior=rename" not in url:
                return Resp(409)
            stem, ext = name.rsplit(".", 1)
            name = stem + " 1." + ext
        self.files[name] = data
        self.puts.append(name)
        return Resp(201, {"id": self._id(name)})

    def delete(self, url, headers=None, timeout=None):
        item_id = url.rsplit("/", 1)[1]
        name = self._name(item_id)
        self.files.pop(name, None)
        self.deleted.append(name)
        return Resp(204)


def run(files, **kw):
    g = FakeGraph(files)
    for k, v in kw.items():
        setattr(g, k, v)
    hub_pieces.requests.get, hub_pieces.requests.put, hub_pieces.requests.delete = g.get, g.put, g.delete
    logs = []
    made = hub_pieces.join_pieces({"Authorization": "Bearer x"}, "D", "F", log=logs.append)
    return g, made, logs


real = (hub_pieces.requests.get, hub_pieces.requests.put, hub_pieces.requests.delete)
try:
    base = "scan-DOG-20261228-51-1798480000000.pdf"
    a, b, c = b"A" * 700000, b"B" * 700000, b"C" * 300000

    check(hub_pieces.is_piece(base + ".p1of3") and not hub_pieces.is_piece(base), "a piece is recognized; the whole file is not")
    check(not hub_pieces.is_piece("request-DOG-20261228-51-1798480000000.json"), "a note is not a piece")
    check(hub_pieces.is_piece("Invoice March.pdf.p2of4"), "a Documents upload piece is recognized")
    check(not hub_pieces.is_piece("Scan 2026-12-28.pdf"), "an ordinary scan name is not a piece")

    g, made, logs = run({base + ".p1of3": a, base + ".p2of3": b, base + ".p3of3": c, "request-x.json": b"{}"})
    check(made == [base] and g.files.get(base) == a + b + c, "three pieces join into the whole file, in order")
    check(sorted(g.deleted) == sorted([base + ".p1of3", base + ".p2of3", base + ".p3of3"]), "the pieces are deleted after joining")
    check("request-x.json" in g.files, "other files are left alone")

    g, made, logs = run({base + ".p2of3": b, base + ".p1of3": a, base + ".p3of3": c})
    check(g.files.get(base) == a + b + c, "pieces listed out of order still join in order")

    g, made, logs = run({base + ".p1of3": a, base + ".p3of3": c})
    check(made == [] and base not in g.files and not g.deleted, "a missing piece: nothing joined, nothing deleted")
    check(any("waiting for the rest" in m for m in logs), "a missing piece is logged as waiting")

    g, made, logs = run({base: a + b + c, base + ".p1of3": a, base + ".p2of3": b, base + ".p3of3": c})
    check(made == [] and g.files.get(base) == a + b + c and len(g.deleted) == 3, "already joined (clean-up failed): only the pieces are deleted")

    g, made, logs = run({"Invoice.pdf": b"old", "Invoice.pdf.p1of2": a, "Invoice.pdf.p2of2": b})
    check(g.files["Invoice.pdf"] == b"old" and g.files.get("Invoice 1.pdf") == a + b and len(g.deleted) == 2,
          "a different file with the same name is kept, and the joined one saved beside it")

    big = b"X" * 1100000
    g, made, logs = run({base + ".p1of3": big, base + ".p2of3": big, base + ".p3of3": big})
    check(made == [] and base not in g.files and not g.deleted, "over 3 MB: not joined, pieces kept")

    g, made, logs = run({base + ".p1of3": a, base + ".p2of2": b})
    check(made == [] and not g.deleted and any("don't add up" in m for m in logs), "mismatched piece counts are left alone")

    g, made, logs = run({base + ".p1of2": a, base + ".p2of2": b}, fail_get={base + ".p2of2"})
    check(made == [] and base not in g.files and not g.deleted, "a piece that can't be read: nothing joined, nothing deleted")

    other = "scan-DOG-20261228-52-1798480000001.jpg"
    g, made, logs = run({base + ".p1of2": a, base + ".p2of2": b, other + ".p1of2": c, other + ".p2of2": a})
    check(sorted(made) == sorted([base, other]) and g.files[other] == c + a, "two files in pieces at once both join")

    check(hub_pieces.join_pieces({}, "D", None) == [], "no folder: nothing to do")
finally:
    hub_pieces.requests.get, hub_pieces.requests.put, hub_pieces.requests.delete = real

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
