"""Read-only: saves raw copies of winchesterwi.com records pages, its sitemaps
and its public WordPress listings into out/ for the final migration sweep.
Changes nothing on the website."""
import json, os, re, sys, time, urllib.request

SITE = "https://winchesterwi.com"
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
os.makedirs("out", exist_ok=True)


def get(url, tries=5):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read(), dict(r.headers)
        except Exception as ex:
            err = ex
            time.sleep(8 * (i + 1))
    print("FETCHFAIL", url, str(err)[:150], flush=True)
    return None, {}


def save(name, url):
    body, hdr = get(url)
    if body is not None:
        open(os.path.join("out", name), "wb").write(body)
        print("OK", name, len(body), flush=True)
    return body, hdr


pages = sys.argv[1:] or []
for p in pages:
    save("page_" + re.sub(r"[^a-z0-9]+", "_", p.lower()).strip("_") + ".html", SITE + p)

save("sitemap.xml", SITE + "/sitemap.xml")
save("wp-sitemap.xml", SITE + "/wp-sitemap.xml")
save("sitemap_index.xml", SITE + "/sitemap_index.xml")
save("types.json", SITE + "/wp-json/wp/v2/types")
save("wpjson_root.json", SITE + "/wp-json/")


def listing(kind, fields):
    out, page = [], 1
    while True:
        body, hdr = get(f"{SITE}/wp-json/wp/v2/{kind}?per_page=100&page={page}&_fields={fields}")
        if not body:
            break
        try:
            items = json.loads(body)
        except Exception:
            break
        if not isinstance(items, list) or not items:
            break
        out += items
        tp = int(hdr.get("X-WP-TotalPages", hdr.get("x-wp-totalpages", 1)) or 1)
        if page >= tp:
            break
        page += 1
    json.dump(out, open(f"out/{kind}.json", "w"), indent=1)
    print("LIST", kind, len(out), flush=True)


listing("media", "id,date,modified,slug,title,source_url,mime_type,post,link")
listing("pages", "id,date,modified,link,title,status,parent,content")
listing("posts", "id,date,modified,link,title,content")
