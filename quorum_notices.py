"""Temporary check (branch only, never merged): which sign-in headers reach WordPress.
Uses a made-up user name, so it can't sign in; it only shows which error WordPress gives."""
import base64, requests
U = "https://winchesterwi.com/wp-json/wp/v2/users/me"
fake = "Basic " + base64.b64encode(b"no-such-user-check:xxxx xxxx xxxx xxxx").decode()
def show(label, headers=None):
    h = {"User-Agent": "Winchester-Sync/1.0 (check)"}
    h.update(headers or {})
    try:
        r = requests.get(U, timeout=30, headers=h)
        try: code = r.json().get("code")
        except Exception: code = r.text[:80]
        print(f"{label}: HTTP {r.status_code} {code}")
    except Exception as e:
        print(f"{label}: {type(e).__name__}")
show("no sign-in")
show("Authorization header", headers={"Authorization": fake})
show("X-WP-Basic header", headers={"X-WP-Basic": fake})
show("X-WP-Basic via rest_route", headers={"X-WP-Basic": fake}) if False else None
r = requests.get("https://winchesterwi.com/?rest_route=/wp/v2/users/me", timeout=30,
                 headers={"User-Agent": "Winchester-Sync/1.0 (check)", "X-WP-Basic": fake})
try: print("X-WP-Basic on ?rest_route:", r.status_code, r.json().get("code"))
except Exception: print("X-WP-Basic on ?rest_route:", r.status_code)
