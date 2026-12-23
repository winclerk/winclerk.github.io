"""Read-only scan of winchesterwi.com: every page and news post, and every
link in its main content that points to a document (website uploads,
SharePoint, the records portal, or any .pdf/.docx/.xlsx). Prints one
tab-separated line per link, starting with LINK, for the migration review.
Changes nothing."""
import json, re, sys, time, urllib.request
from html.parser import HTMLParser

SITE = "https://winchesterwi.com"
UA = {"User-Agent": "Mozilla/5.0 (Winchester records review)"}
DOC = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|csv)(\?|#|$)", re.I)


def get(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read().decode("utf-8", "replace"), dict(r.headers)
        except Exception as ex:
            err = ex
            time.sleep(10 * (i + 1))
    print("FETCHFAIL\t" + url + "\t" + str(err)[:120], flush=True)
    return None, {}


def listing(kind):
    out, page = [], 1
    while True:
        body, hdr = get(f"{SITE}/wp-json/wp/v2/{kind}?per_page=100&page={page}&_fields=id,link,title,modified,date")
        if not body:
            break
        items = json.loads(body)
        if not isinstance(items, list) or not items:
            break
        out += items
        if page >= int(hdr.get("X-WP-TotalPages", hdr.get("x-wp-totalpages", 1))):
            break
        page += 1
    return out


class Links(HTMLParser):
    """Links inside <main> (or the whole body if the page has no <main>),
    skipping header, footer and nav."""
    def __init__(self):
        super().__init__()
        self.links, self.depth_skip, self.in_main, self.has_main = [], 0, 0, False
        self.cur, self.text = None, ""
        self.scripts = 0

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "main":
            self.in_main += 1; self.has_main = True
        if tag in ("header", "footer", "nav"):
            self.depth_skip += 1
        if tag == "script":
            self.scripts += 1
        if tag == "a" and a.get("href"):
            self.cur, self.text = a["href"], ""
            self.cur_ok = self.depth_skip == 0
            self.cur_main = self.in_main > 0

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main -= 1
        if tag in ("header", "footer", "nav") and self.depth_skip:
            self.depth_skip -= 1
        if tag == "a" and self.cur:
            self.links.append((self.cur, " ".join(self.text.split())[:80], self.cur_ok, self.cur_main))
            self.cur = None

    def handle_data(self, d):
        if self.cur:
            self.text += d


def kind_of(href):
    h = href.lower()
    if "wp-content/uploads" in h:
        return "website-upload"
    if "sharepoint.com" in h:
        return "sharepoint"
    if "records.winchesterwi.com" in h or "winclerk.github.io" in h:
        return "records-portal"
    if DOC.search(h):
        return "other-document"
    return None


def main():
    items = [("page", p) for p in listing("pages")] + [("post", p) for p in listing("posts")]
    print(f"Pages and posts: {len(items)}", flush=True)
    for kind, p in items:
        url = p["link"]
        title = re.sub(r"<[^>]+>", "", p["title"]["rendered"])
        if not url.startswith(SITE):
            print(f"PAGE\t{kind}\t{title}\t{url}\t{p['modified'][:10]}\tredirects off site", flush=True)
            continue
        html, _ = get(url)
        if html is None:
            continue
        lp = Links(); lp.feed(html)
        docs = [(h, t) for h, t, ok, m in lp.links if ok and (m or not lp.has_main) and kind_of(h)]
        dyn = "datatables" if "dataTables" in html or "Showing 1 to" in html else ""
        print(f"PAGE\t{kind}\t{title}\t{url}\t{p['modified'][:10]}\t{len(docs)} doc links\t{dyn}", flush=True)
        for h, t in docs:
            print(f"LINK\t{kind}\t{title}\t{url}\t{p['modified'][:10]}\t{p.get('date','')[:10]}\t{kind_of(h)}\t{t}\t{h}", flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
