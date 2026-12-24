"""Read-only: saves the website's agenda-minutes and form listings, its
sitemaps and the main menu, for the final migration sweep. Changes nothing."""
import json, os, time, urllib.request, base64, io, tarfile
SITE = "https://winchesterwi.com"
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
os.makedirs("out2", exist_ok=True)
def get(url, tries=5):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read(), dict(r.headers)
        except Exception as ex:
            err = ex; time.sleep(8 * (i + 1))
    print("FETCHFAIL", url, str(err)[:150], flush=True); return None, {}
def save(name, url):
    b, h = get(url)
    if b is not None:
        open("out2/" + name, "wb").write(b); print("OK", name, len(b), flush=True)
    return b, h
def listing(kind):
    out, page = [], 1
    while True:
        b, h = get(f"{SITE}/wp-json/wp/v2/{kind}?per_page=100&page={page}")
        if not b: break
        try: items = json.loads(b)
        except Exception: break
        if not isinstance(items, list) or not items: break
        out += items
        if page >= int(h.get("X-WP-TotalPages", h.get("x-wp-totalpages", 1)) or 1): break
        page += 1
    json.dump(out, open(f"out2/{kind}.json", "w")); print("LIST", kind, len(out), flush=True)
listing("agenda-minutes"); listing("form-license-permit")
for s in ["wp-sitemap-posts-page-1.xml", "wp-sitemap-posts-post-1.xml", "wp-sitemap-posts-agenda-minutes-1.xml",
          "wp-sitemap-posts-form-license-permit-1.xml", "wp-sitemap-taxonomies-committee-department-1.xml"]:
    save(s, SITE + "/" + s)
