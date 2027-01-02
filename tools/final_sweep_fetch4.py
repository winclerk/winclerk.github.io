"""Read-only (Jan 2 re-run 4): saves the website's pages and posts (rendered content) and the
home page, then prints them (base64) to the log. Changes nothing."""
import base64, io, json, tarfile, time, urllib.request
SITE = "https://winchesterwi.com"
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
def get(url, tries=5):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read(), dict(r.headers)
        except Exception as ex:
            err = ex; time.sleep(8 * (i + 1))
    print("FETCHFAIL", url, str(err)[:150], flush=True); return None, {}

import re as _re
for _u in (SITE + "/?cb=" + str(int(time.time())), SITE + "/permits/?cb=" + str(int(time.time()))):
    _b, _h = get(_u)
    _t = (_b or b"").decode("utf-8", "replace")
    print("CHECK", _u, "bytes", len(_t), "cache", _h.get("X-LiteSpeed-Cache", _h.get("x-litespeed-cache")), flush=True)
    for _m in _re.finditer(r"var NEW_URL[^;]*;", _t): print("NEWURL", _m.group(0), flush=True)
out = {}
for kind in ("pages", "posts"):
    items, page = [], 1
    while True:
        b, h = get(f"{SITE}/wp-json/wp/v2/{kind}?per_page=100&page={page}&_fields=id,link,title,modified,status,content")
        if not b: break
        try: got = json.loads(b)
        except Exception: break
        if not isinstance(got, list) or not got: break
        items += got
        if page >= int(h.get("X-WP-TotalPages", h.get("x-wp-totalpages", 1)) or 1): break
        page += 1
    out[kind] = items; print("LIST", kind, len(items), flush=True)
b, _ = get(SITE + "/")
out["home_html"] = (b or b"").decode("utf-8", "replace")
raw = json.dumps(out).encode()
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as t:
    ti = tarfile.TarInfo("site.json"); ti.size = len(raw); t.addfile(ti, io.BytesIO(raw))
s = base64.b64encode(buf.getvalue()).decode()
for i in range(0, len(s), 1000): print("S64 " + s[i:i + 1000])
