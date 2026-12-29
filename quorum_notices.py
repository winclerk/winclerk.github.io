"""Temporary check (branch only, never merged): why WordPress never sees a sign-in.
Uses a made-up user name, so it can't sign in; it only shows which error WordPress gives."""
import base64, random, requests
fake = "Basic " + base64.b64encode(b"no-such-user-check:xxxx xxxx xxxx xxxx").decode()
H = {"User-Agent": "Winchester-Sync/1.0 (check)"}
keep = ("server", "x-powered-by", "x-cache", "x-cache-status", "cf-cache-status", "x-litespeed-cache",
        "x-proxy-cache", "x-sucuri-cache", "x-sucuri-id", "via", "x-served-by", "x-hcdn-cache-status",
        "x-nginx-cache", "x-varnish", "x-wch-signin", "x-wch-check", "cache-control", "x-kinsta-cache", "x-ac", "x-hosted-by", "platform")
def go(label, url, extra=None):
    h = dict(H); h.update(extra or {})
    r = requests.get(url, timeout=30, headers=h)
    try: code = r.json().get("code")
    except Exception: code = "?"
    hs = {k: v for k, v in r.headers.items() if k.lower() in keep}
    print(f"{label}: HTTP {r.status_code} {code} | {hs}")
n = random.randint(100000, 999999)
go("plain", f"https://winchesterwi.com/wp-json/wp/v2/users/me?nc={n}")
go("Authorization, no cache", f"https://winchesterwi.com/wp-json/wp/v2/users/me?nc={n+1}", {"Authorization": fake})
go("X-WP-Basic, no cache", f"https://winchesterwi.com/wp-json/wp/v2/users/me?nc={n+2}", {"X-WP-Basic": fake})
go("posts list", f"https://winchesterwi.com/wp-json/wp/v2/posts?per_page=1&_fields=id&nc={n+3}")
import re as _re
for u in ("https://winchesterwi.com/", "https://winchesterwi.com/wp-json/wp/v2/posts?per_page=1&_fields=id"):
    r = requests.get(u, timeout=30, headers=H)
    t = _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", r.text))[:240]
    print(f"BODY {u[-30:]}: HTTP {r.status_code} type={r.headers.get('content-type')} | {t}")
import os as _os
_u, _p = _os.environ.get("WP_USER", ""), _os.environ.get("WP_APP_PASSWORD", "").replace(" ", "")
if _u and _p:
    _real = "Basic " + base64.b64encode(f"{_u}:{_p}".encode()).decode()
    print("user name looks like:", "an email address" if "@" in _u else "a login name", "| length", len(_u),
          "| password length", len(_p), "| spaces/edges trimmed:", _u == _u.strip())
    go("REAL sign-in, no cache", f"https://winchesterwi.com/wp-json/wp/v2/users/me?nc={n+9}", {"Authorization": _real, "X-WP-Basic": _real})
