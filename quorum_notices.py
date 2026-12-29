"""Temporary check (branch only, never merged): which sign-in headers reach WordPress.
Uses a made-up user name, so it can't sign in; it only shows which error WordPress gives."""
import base64, requests
U = "https://winchesterwi.com/wp-json/wp/v2/users/me"
fake = "Basic " + base64.b64encode(b"no-such-user-check:xxxx xxxx xxxx xxxx").decode()
def show(label, **kw):
    try:
        r = requests.get(U, timeout=30, headers={"User-Agent": "Winchester-Sync/1.0 (check)"}, **kw)
        try: code = r.json().get("code")
        except Exception: code = r.text[:80]
        print(f"{label}: HTTP {r.status_code} {code}")
    except Exception as e:
        print(f"{label}: {type(e).__name__}")
show("no sign-in")
show("Authorization header", headers={"User-Agent": "x", "Authorization": fake})
show("X-WP-Basic header", headers={"User-Agent": "x", "X-WP-Basic": fake})
