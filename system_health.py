"""
system_health.py - writes the status report the Clerk Hub's "System status" page reads.

Runs in GitHub Actions right after every portal sync (and on a backup timer).
It checks, as the Winchester Sync app:
  * that it can still sign in to Microsoft (Graph token),
  * that it can read SharePoint (the Town Board site),
  * Microsoft's own service health for Exchange, SharePoint, OneDrive, Teams,
    Entra and the Microsoft 365 suite (needs ServiceHealth.Read.All; until
    that is granted it reports "no_permission" instead of failing),
  * when the Winchester Sync app's client secret expires (read from Entra if the
    app has Application.Read.All, otherwise from the AZURE_SECRET_EXPIRES repo
    variable; if neither is there it reports "not_set_up"),
  * the last 10 runs of the "Sync SharePoint to data.json" workflow, and when
    data.json last changed,
  * the Town Hall records kiosk(s): their Healthchecks.io check (tagged "kiosk")
    and the status the kiosk sent with its latest ping (needs HC_API_KEY; until
    it's set the kiosk shows as "not set up").

It writes everything to ClerkHubStatus/winchester-status-portal.json in the
System Status SharePoint site's Documents library. The Clerk Hub decides red/yellow/green;
this script only reports facts, so thresholds live in one place (the hub).

Then it emails Luke if anything is down or out of sync (portal sync, a window
sign, a Microsoft outage, lost Microsoft permissions, an app secret about to
expire), once when it breaks and once when it's fixed. Microsoft's routine
"degraded" notices are reported but never alarm: Microsoft nearly always has
some posted for its worldwide services.

It never fails the workflow: whatever it can't check is reported as an error
in the file. If it can't sign in at all, it can't write the file either, and
the hub shows the report as overdue, which is the warning.

Env: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, GITHUB_TOKEN,
     GITHUB_REPOSITORY (set by Actions), HC_API_KEY (Healthchecks.io, optional),
     AZURE_SECRET_EXPIRES (optional, the secret's expiry date as YYYY-MM-DD).
"""

import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from github_batch import GitHubBatch
from public_status import build_public_status, needs_commit

GRAPH = "https://graph.microsoft.com/v1.0"
GITHUB_API = "https://api.github.com"
HOST = "townofwinchester54557.sharepoint.com"
READ_CHECK_SITE = "/sites/TownBoard"          # SharePoint read check
STATUS_SITE = "/sites/SystemStatus"           # where the report is written
STATUS_FOLDER = "ClerkHubStatus"                # folder in that site's Documents library
STATUS_FILE = "winchester-status-portal.json"
SYNC_WORKFLOW_FILE = "sync.yml"
WATCH_SERVICES = ("exchange", "sharepoint", "onedrive", "teams", "entra", "microsoft 365 suite")
TIMEOUT = 20
# HTTP answers that mean the app isn't allowed (or can't find what it was set up for),
# as opposed to Microsoft not answering. Only these count as permission problems.
PERMISSION_CODES = (401, 403, 404)
SECRET_WARN_DAYS = 30      # hub turns yellow
SECRET_ALERT_DAYS = 14     # hub turns red and Luke gets an email

# Records kiosk (the Town Hall iMac). It pings a Healthchecks.io check every minute with a short
# status in the ping body; this script reads the check and that body. HC_API_KEY must be a
# read-write key (Healthchecks only hands ping bodies to read-write keys). It stays in GitHub's
# secrets and is never put on the kiosk.
HC_API = "https://healthchecks.io/api/v3"
KIOSK_TAG = "kiosk"

# Email alerts (same rules as the Clerk Hub's red lights)
ALERT_TO = "luke@winchester.wi.gov"
SEND_FROM = "luke@winchester.wi.gov"
ALERT_STATE_FILE = "alert-state.json"
HUB_URL = "https://claude.ai/artifact/WkGzEtzk7daFTES3Q3DQ9y"
CENTRAL = ZoneInfo("America/Chicago")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def short_error(e):
    resp = getattr(e, "response", None)
    if resp is not None:
        detail = ""
        try:
            detail = resp.json().get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            detail = (resp.text or "")[:160]
        return f"HTTP {resp.status_code}" + (f": {detail[:160]}" if detail else "")
    return f"{type(e).__name__}: {str(e)[:200]}"


def http_status(e):
    resp = getattr(e, "response", None)
    return resp.status_code if resp is not None else 0


# What a failed Microsoft sign-in means, from the AADSTS code in Microsoft's answer.
SIGNIN_KINDS = {
    "7000222": "secret_expired",     # client secret keys are expired
    "7000215": "secret_invalid",     # wrong secret value
    "7000216": "secret_invalid",
    "700016": "app_missing",         # app not found in the tenant
    "7000112": "app_disabled",       # app is disabled
    "65001": "consent",              # admin consent missing
    "90002": "tenant",               # tenant not found
    "900023": "tenant",
}


class SignInError(Exception):
    def __init__(self, message, kind="", code=""):
        super().__init__(message)
        self.kind, self.code = kind, code


def signin_error(text):
    m = re.search(r"AADSTS(\d+)", text or "")
    code = m.group(1) if m else ""
    return code, SIGNIN_KINDS.get(code, "")


def get_token():
    tenant = os.environ.get("AZURE_TENANT_ID", "")
    client = os.environ.get("AZURE_CLIENT_ID", "")
    secret = os.environ.get("AZURE_CLIENT_SECRET", "")
    if not all([tenant, client, secret]):
        raise SignInError("missing AZURE_* secrets in GitHub", "missing_secrets")
    try:
        r = requests.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={"client_id": client, "client_secret": secret,
                  "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"},
            timeout=TIMEOUT)
    except requests.RequestException as e:
        raise SignInError(short_error(e), "unreachable") from e
    if r.status_code >= 400:
        try:
            desc = r.json().get("error_description", "") or r.text
        except ValueError:
            desc = r.text
        code, kind = signin_error(desc)
        if not kind:
            kind = "unreachable" if r.status_code >= 500 else "other"
        raise SignInError(f"HTTP {r.status_code}: " + (desc or "").split("\r\n")[0][:200], kind, code)
    return r.json()["access_token"]


def graph_get(token, path, params=None):
    r = requests.get(GRAPH + path, headers={"Authorization": f"Bearer {token}"}, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def check_sharepoint_read(token):
    site = graph_get(token, f"/sites/{HOST}:{READ_CHECK_SITE}", {"$select": "id"})
    graph_get(token, f"/sites/{site['id']}/drive/root", {"$select": "id"})
    return {"ok": True, "checked": now_iso()}


def watched(name):
    n = (name or "").lower()
    return any(w in n for w in WATCH_SERVICES)


def check_service_health(token):
    try:
        overview = graph_get(token, "/admin/serviceAnnouncement/healthOverviews", {"$select": "service,status"})
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else 0
        if code in (401, 403):
            return {"state": "no_permission", "checked": now_iso(),
                    "message": "Winchester Sync needs ServiceHealth.Read.All (admin consent)"}
        raise
    services = [{"name": s.get("service", ""), "status": s.get("status", "")}
                for s in overview.get("value", []) if watched(s.get("service"))]
    # Every open issue for the watched services, so the hub can tell a real incident from
    # Microsoft's minor "advisory" notices. Microsoft pages the list; follow every page.
    issues, complete = [], True
    try:
        data = graph_get(token, "/admin/serviceAnnouncement/issues", {
            "$filter": "isResolved eq false",
            "$select": "id,title,service,status,classification,lastModifiedDateTime",
            "$top": "100"})
        for _ in range(20):
            for i in data.get("value", []):
                if watched(i.get("service")):
                    issues.append({k: i.get(k, "") for k in
                                   ("id", "title", "service", "status", "classification", "lastModifiedDateTime")})
            nxt = data.get("@odata.nextLink")
            if not nxt:
                break
            r = requests.get(nxt, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
            r.raise_for_status()
            data = r.json()
        else:
            complete = False
        # incidents first, then newest
        issues.sort(key=lambda i: i.get("lastModifiedDateTime", ""), reverse=True)
        issues.sort(key=lambda i: 0 if str(i.get("classification", "")).lower() == "incident" else 1)
    except Exception as e:  # noqa: BLE001 - the overview alone is still useful
        complete = False
        print(f"issues list unavailable: {short_error(e)}", file=sys.stderr)
    return {"state": "ok", "checked": now_iso(), "services": services,
            "issues": issues[:40], "issues_complete": complete and len(issues) <= 40}


def _secret_from_variable():
    raw = (os.environ.get("AZURE_SECRET_EXPIRES") or "").strip()
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return {"state": "bad_variable", "checked": now_iso(),
                "message": "AZURE_SECRET_EXPIRES isn't a date like 2027-06-30"}
    if d.tzinfo is None:
        d = d.replace(tzinfo=CENTRAL)       # a plain date means the start of that day in Winchester
    return {"state": "ok", "checked": now_iso(), "source": "variable",
            "expires": d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def check_app_secret(token):
    """When the client secret this workflow uses stops working. Entra gives it to the app only
    with Application.Read.All; without that, the AZURE_SECRET_EXPIRES repo variable is used.
    Only the date goes in the report, never anything about the secret itself."""
    client = os.environ.get("AZURE_CLIENT_ID", "")
    secret = os.environ.get("AZURE_CLIENT_SECRET", "")
    entra_error = None
    try:
        app = graph_get(token, f"/applications(appId='{client}')", {"$select": "passwordCredentials"})
        creds = [c for c in app.get("passwordCredentials") or [] if c.get("endDateTime")]
        # Entra keeps the first 3 characters of each secret as its "hint"; use it to find ours.
        mine = [c for c in creds if secret and c.get("hint") and secret.startswith(c["hint"])]
        pick = mine or creds
        if pick:
            end = max(c["endDateTime"] for c in pick)
            return {"state": "ok", "checked": now_iso(), "source": "entra",
                    "expires": str(end)[:19] + "Z", "matched": bool(mine)}
        entra_error = "no secrets listed"
    except requests.HTTPError as e:
        entra_error = "no_permission" if http_status(e) in (401, 403) else short_error(e)
    except Exception as e:  # noqa: BLE001
        entra_error = short_error(e)
    v = _secret_from_variable()
    if v:
        return v
    if entra_error == "no_permission":
        return {"state": "not_set_up", "checked": now_iso()}
    return {"state": "error", "checked": now_iso(), "message": entra_error}


def github_get(path, params=None):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    tok = os.environ.get("GITHUB_TOKEN", "")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    r = requests.get(GITHUB_API + path, headers=headers, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def check_sync(repo):
    data = github_get(f"/repos/{repo}/actions/workflows/{SYNC_WORKFLOW_FILE}/runs", {"per_page": "10"})
    runs = [{
        "id": r.get("id"),
        "status": r.get("status"),            # queued / in_progress / completed
        "conclusion": r.get("conclusion"),    # success / failure / cancelled / ... (None while running)
        "event": r.get("event"),
        "started": r.get("run_started_at") or r.get("created_at"),
        "updated": r.get("updated_at"),
        "url": r.get("html_url"),
    } for r in data.get("workflow_runs", [])]
    out = {"ok": True, "checked": now_iso(), "runs": runs}
    try:
        commits = github_get(f"/repos/{repo}/commits", {"path": "data.json", "per_page": "1"})
        if commits:
            out["data_json_changed"] = commits[0]["commit"]["committer"]["date"]
    except Exception as e:  # noqa: BLE001
        out["data_json_error"] = short_error(e)
    return out


# The newest window sign update and when it was committed (merged into main). The Clerk Hub shows
# the sign's software version on its Window sign light for 24 hours after that, then only in the
# light's hover summary (Luke, Dec 27 2026). Update folders are numbered: sign-updates/NNNN-name.
SIGN_UPDATES_DIR = "sign-updates"


def check_sign_updates(repo):
    items = github_get(f"/repos/{repo}/contents/{SIGN_UPDATES_DIR}")
    names = sorted(i["name"] for i in items if isinstance(i, dict) and i.get("type") == "dir"
                   and re.match(r"^\d{4}-[A-Za-z0-9._-]+$", i.get("name", "")))
    if not names:
        return {"ok": True, "checked": now_iso(), "latest": None}
    latest = names[-1]
    commits = github_get(f"/repos/{repo}/commits", {"path": f"{SIGN_UPDATES_DIR}/{latest}", "per_page": "1"})
    committed = commits[0]["commit"]["committer"]["date"] if commits else None
    return {"ok": True, "checked": now_iso(), "latest": latest, "committed": committed}


# Only these fields of the kiosk's ping body are kept (it sends nothing personal: no pages
# beyond the site name, no typing, no IP addresses).
KIOSK_TEXT = ("app", "problem", "problem_text", "page", "host", "started", "last_reset", "last_reload", "sent")
KIOSK_BOOL = ("ok", "kiosk_app", "chrome", "in_use", "js", "attract")
KIOSK_INT = ("v", "idle_s")
KIOSK_DAY = ("date", "visits", "resets", "reloads")


def _clean_kiosk_body(raw):
    try:
        b = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(b, dict):
        return None
    out = {}
    for k in KIOSK_TEXT:
        if isinstance(b.get(k), str):
            out[k] = b[k][:200]
    for k in KIOSK_BOOL:
        if isinstance(b.get(k), bool):
            out[k] = b[k]
    for k in KIOSK_INT:
        if isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool):
            out[k] = int(b[k])
    for day in ("today", "yesterday"):
        d = b.get(day)
        if isinstance(d, dict):
            out[day] = {k: (str(d[k])[:10] if k == "date" else int(d[k]))
                        for k in KIOSK_DAY if k in d and (k == "date" or isinstance(d[k], (int, float)))}
    return out


def check_kiosks():
    key = os.environ.get("HC_API_KEY", "")
    if not key:
        return {"state": "not_set_up", "checked": now_iso()}
    headers = {"X-Api-Key": key}
    r = requests.get(f"{HC_API}/checks/", headers=headers, params={"tag": KIOSK_TAG}, timeout=TIMEOUT)
    r.raise_for_status()
    kiosks = []
    for c in r.json().get("checks", []):
        k = {"name": str(c.get("name") or "Records kiosk")[:80], "status": c.get("status"),
             "last_ping": c.get("last_ping"), "n_pings": c.get("n_pings")}
        uuid = c.get("uuid")
        if not uuid:
            k["body_error"] = "read-only API key (ping details need a read-write key)"
            kiosks.append(k)
            continue
        try:
            pr = requests.get(f"{HC_API}/checks/{uuid}/pings/", headers=headers, timeout=TIMEOUT)
            pr.raise_for_status()
            latest = next((p for p in pr.json().get("pings", []) if p.get("type") in ("success", "fail")), None)
            if latest:
                k["last_ping_type"] = latest.get("type")
                k["last_ping_at"] = latest.get("date")
                url = latest.get("body_url") or f"{HC_API}/checks/{uuid}/pings/{latest.get('n')}/body"
                br = requests.get(url, headers=headers, timeout=TIMEOUT)
                if br.status_code == 404:
                    k["body_error"] = "no status sent with the last ping"
                else:
                    br.raise_for_status()
                    body = _clean_kiosk_body(br.text)
                    if body is None:
                        k["body_error"] = "the last ping's status couldn't be read"
                    else:
                        k["body"] = body
        except Exception as e:  # noqa: BLE001 - the check's own status is still useful
            k["body_error"] = short_error(e)
        kiosks.append(k)
    return {"state": "ok", "checked": now_iso(), "kiosks": kiosks}


def write_report(token, report):
    drive = graph_get(token, f"/sites/{HOST}:{STATUS_SITE}:/drive", {"$select": "id"})
    body = json.dumps(report, indent=1).encode("utf-8")
    r = requests.put(f"{GRAPH}/drives/{drive['id']}/root:/{STATUS_FOLDER}/{STATUS_FILE}:/content",
                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                     data=body, timeout=TIMEOUT)
    r.raise_for_status()


# ---------------------------------------------------------------- email alerts
# Runs after the report is saved. Emails Luke when something turns red (down or out
# of sync) and again when it's fixed. It remembers what it already reported in
# ClerkHubStatus/alert-state.json, so a problem is emailed once, not every hour.

def _parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _clock(ts):
    d = _parse(ts)
    if not d:
        return "an unknown time"
    d = d.astimezone(CENTRAL)
    today = datetime.now(CENTRAL).date()
    t = d.strftime("%I:%M %p").lstrip("0")
    return t if d.date() == today else d.strftime("%b %d, ").replace(" 0", " ") + t


def sync_allowance(now):
    """Same as the hub: syncs run at :45 from 6:45 AM to 11:45 PM Central."""
    c = now.astimezone(CENTRAL)
    t = c.hour + c.minute / 60
    if t >= 7.5 or t < 0.75:
        return timedelta(hours=2)
    return timedelta(hours=t + (24 - 23.83) + 2)


def sync_problem(sync, now):
    if not sync or not sync.get("ok"):
        return None                     # can't tell; the hub shows this as "needs a look"
    runs = sorted(sync.get("runs") or [], key=lambda r: r.get("started") or r.get("updated") or "", reverse=True)
    done = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in ("cancelled", "skipped")]
    ok = next((r for r in done if r.get("conclusion") == "success"), None)
    fails = 0
    for r in done:
        if r.get("conclusion") == "success":
            break
        fails += 1
    if not ok:
        return "None of the last portal syncs succeeded, so new SharePoint files aren't reaching the portal or the window sign."
    last = _parse(ok.get("updated") or ok.get("started"))
    if fails >= 2:
        return f"The last {fails} portal syncs failed. The last good one was at {_clock(ok.get('updated'))}."
    if last and now - last > sync_allowance(now) + timedelta(hours=2):
        return f"The portal is out of sync: the last good sync was at {_clock(ok.get('updated'))}."
    return None


def sign_problem(sign, now):
    checked = _parse(sign.get("checked"))
    if not checked or now - checked > timedelta(minutes=25):
        return (f"It hasn't checked in since {_clock(sign.get('checked'))}. "
                "The Pi may be off, unplugged, or off the Wi-Fi.")
    if sign.get("paused"):
        return None                     # stopped on purpose
    if sign.get("session_running") is False or sign.get("browser_running") is False:
        return "The sign page isn't open on the screen. Restart the Pi or double-click Start Window Sign."
    c = sign.get("content") or {}
    ok = _parse(c.get("last_success"))
    if not ok:
        return "It hasn't loaded any postings from the records portal."
    if now - ok > timedelta(minutes=60):
        return f"It's out of sync: it last got postings from the records portal at {_clock(c.get('last_success'))}."
    return None


def kiosk_problem(k):
    """Same rule as the hub's red kiosk light. Healthchecks.io also emails these within minutes."""
    if k.get("status") != "down":
        return None
    b = k.get("body") or {}
    if k.get("last_ping_type") == "fail" and b.get("problem_text"):
        return b["problem_text"] + " (reported " + _clock(k.get("last_ping_at") or k.get("last_ping")) + ")"
    return (f"It hasn't checked in since {_clock(k.get('last_ping'))}. "
            "The iMac may be off, asleep, logged out, or off the internet, or the kiosk app isn't running.")


def microsoft_problems(report):
    out = {}
    sp = report.get("sharepoint_read") or {}
    # Only a refused or missing site counts; Microsoft not answering for a minute is not a
    # permission problem (and a sync that keeps failing is already its own alert).
    if sp and not sp.get("ok") and sp.get("http_status") in PERMISSION_CODES:
        out["sharepoint"] = ("Microsoft 365", "The Winchester Sync app is no longer allowed to read SharePoint ("
                             + str(sp.get("error", "unknown error")) + "). Portal syncs will fail until "
                             "its SharePoint permission is granted again in Entra.")
    sec = secret_problem(report.get("app_secret"))
    if sec:
        out["secret"] = ("Microsoft 365", sec)
    mh = report.get("m365_health") or {}
    if mh.get("state") == "ok":
        for sv in mh.get("services") or []:
            if sv.get("status") != "serviceInterruption":
                continue
            incidents = [i for i in mh.get("issues") or [] if i.get("service") == sv.get("name")
                         and str(i.get("classification", "")).lower() == "incident"]
            if incidents:
                out["ms:" + sv.get("name", "")] = ("Microsoft 365", f"Microsoft reports an outage in {sv.get('name')}: "
                                                    + incidents[0].get("title", "") + ".")
    return out


def secret_days_left(sec, now=None):
    if not sec or sec.get("state") != "ok":
        return None
    end = _parse(sec.get("expires"))
    if not end:
        return None
    now = now or datetime.now(timezone.utc)
    return (end - now).total_seconds() / 86400


def secret_problem(sec, now=None):
    days = secret_days_left(sec, now)
    if days is None or days > SECRET_ALERT_DAYS:
        return None
    end = _parse(sec.get("expires")).astimezone(CENTRAL).strftime("%B %d, %Y").replace(" 0", " ")
    if days <= 0:
        return (f"The Winchester Sync app's client secret expired on {end}. Make a new secret in Entra "
                "(App registrations > Winchester Sync > Certificates & secrets) and paste it into the "
                "AZURE_CLIENT_SECRET secret in GitHub.")
    return (f"The Winchester Sync app's client secret expires on {end}. Before then, make a new secret in "
            "Entra (App registrations > Winchester Sync > Certificates & secrets) and paste it into the "
            "AZURE_CLIENT_SECRET secret in GitHub" + (", then update the AZURE_SECRET_EXPIRES variable"
                                                     if sec.get("source") == "variable" else "") + ".")


def _drive_id(token):
    return graph_get(token, f"/sites/{HOST}:{STATUS_SITE}:/drive", {"$select": "id"})["id"]


def read_status_files(token, drive):
    """Every sign check-in in the folder, plus the saved alert state."""
    kids = graph_get(token, f"/drives/{drive}/root:/{STATUS_FOLDER}:/children", {"$select": "name,id", "$top": "200"})
    signs, state = {}, {}
    for k in kids.get("value", []):
        name = k.get("name", "")
        if not (name.startswith("winchester-status-sign-") or name == ALERT_STATE_FILE):
            continue
        r = requests.get(f"{GRAPH}/drives/{drive}/items/{k['id']}/content",
                         headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
        r.raise_for_status()
        try:
            data = r.json()
        except ValueError:
            continue
        if name == ALERT_STATE_FILE:
            state = data if isinstance(data, dict) else {}
        else:
            signs[name] = data
    return signs, state


def current_problems(report, signs, now):
    probs = {}
    p = sync_problem(report.get("sync"), now)
    if p:
        probs["sync"] = ("Portal sync", p)
    probs.update(microsoft_problems(report))
    names = sorted(signs)
    for n in names:
        sg = signs[n] or {}
        label = sg.get("sign") or n.replace("winchester-status-sign-", "").replace(".json", "")
        p = sign_problem(sg, now)
        if p:
            title = "Window sign" if len(names) == 1 else f"Window sign ({label})"
            probs["sign:" + label] = (title, p)
    ks = (report.get("kiosks") or {}).get("kiosks") or []
    for k in ks:
        p = kiosk_problem(k)
        if p:
            probs["kiosk:" + k.get("name", "")] = (k.get("name") or "Records kiosk", p)
    return probs


def alert_email(new, still, fixed):
    def items(d):
        return "".join(f"<li><b>{html.escape(t)}:</b> {html.escape(msg)}</li>" for t, msg in d.values())
    if new:
        subject = "Town systems: " + ", ".join(sorted({t for t, _ in new.values()})) + " needs attention"
    else:
        subject = "Town systems: " + ", ".join(sorted({t for t, _ in fixed.values()})) + " back to normal"
    parts = []
    if new:
        parts.append("<p>Something stopped working:</p><ul>" + items(new) + "</ul>")
    if still:
        parts.append("<p>Still not fixed from before:</p><ul>" + items(still) + "</ul>")
    if fixed:
        parts.append("<p>Working again:</p><ul>" + items(fixed) + "</ul>")
    body = ("<html><body style=\"font-family:Segoe UI,Arial,sans-serif;font-size:15px;color:#1E2B2B\">"
            + "".join(parts)
            + f"<p>Details are in the <a href=\"{HUB_URL}\">Clerk Hub</a> (System status).</p>"
            + "<p style=\"color:#5C6B6A;font-size:13px\">Sent by the system health check that runs after each portal sync. "
            + "You get one email when something breaks and one when it's fixed.</p></body></html>")
    return subject, body


def send_mail(token, subject, body):
    payload = {"message": {"subject": subject, "body": {"contentType": "HTML", "content": body},
                           "toRecipients": [{"emailAddress": {"address": ALERT_TO}}]},
               "saveToSentItems": True}
    r = requests.post(f"{GRAPH}/users/{SEND_FROM}/sendMail", json=payload,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, timeout=TIMEOUT)
    r.raise_for_status()


def check_alerts(token, report, now=None):
    """Compare what's red now with what was already emailed; email the difference."""
    now = now or datetime.now(timezone.utc)
    drive = _drive_id(token)
    signs, state = read_status_files(token, drive)
    probs = current_problems(report, signs, now)
    before = (state.get("active") or {}) if isinstance(state, dict) else {}
    new = {k: v for k, v in probs.items() if k not in before}
    still = {k: v for k, v in probs.items() if k in before}
    fixed = {k: (v.get("title", k), "Back to normal.") for k, v in before.items() if k not in probs}
    if not new and not fixed:
        print(f"Alerts: nothing new ({len(probs)} known problem(s))")
        return "none"
    subject, body = alert_email(new, still, fixed)
    send_mail(token, subject, body)          # only remember it once the email went out
    report["alert_mail"] = {"ok": True, "checked": now_iso()}
    active = {k: {"title": t, "message": m, "since": (before.get(k) or {}).get("since") or now.strftime("%Y-%m-%dT%H:%M:%SZ")}
              for k, (t, m) in probs.items()}
    new_state = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "active": active}
    r = requests.put(f"{GRAPH}/drives/{drive}/root:/{STATUS_FOLDER}/{ALERT_STATE_FILE}:/content",
                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                     data=json.dumps(new_state, indent=1).encode("utf-8"), timeout=TIMEOUT)
    r.raise_for_status()
    print(f"Alerts: emailed '{subject}'")
    return subject


def build_report(token, token_error, repo):
    report = {"version": 1, "generated": now_iso(), "reporter": "system_health.py (GitHub Actions)",
              "run_url": os.environ.get("RUN_URL", "")}
    report["graph_token"] = {"ok": token is not None, "checked": now_iso()}
    if token_error:
        report["graph_token"]["error"] = str(token_error)
        report["graph_token"]["kind"] = getattr(token_error, "kind", "") or "other"
        if getattr(token_error, "code", ""):
            report["graph_token"]["aadsts"] = token_error.code

    if token:
        try:
            report["sharepoint_read"] = check_sharepoint_read(token)
        except Exception as e:  # noqa: BLE001
            report["sharepoint_read"] = {"ok": False, "checked": now_iso(), "error": short_error(e),
                                         "http_status": http_status(e)}
        try:
            report["m365_health"] = check_service_health(token)
        except Exception as e:  # noqa: BLE001
            report["m365_health"] = {"state": "error", "checked": now_iso(), "message": short_error(e),
                                     "http_status": http_status(e)}
        try:
            report["app_secret"] = check_app_secret(token)
        except Exception as e:  # noqa: BLE001
            report["app_secret"] = {"state": "error", "checked": now_iso(), "message": short_error(e)}

    try:
        report["sync"] = check_sync(repo)
    except Exception as e:  # noqa: BLE001
        report["sync"] = {"ok": False, "checked": now_iso(), "error": short_error(e), "runs": []}

    try:
        report["sign_updates"] = check_sign_updates(repo)
    except Exception as e:  # noqa: BLE001
        report["sign_updates"] = {"ok": False, "checked": now_iso(), "error": short_error(e)}

    try:
        report["kiosks"] = check_kiosks()
    except Exception as e:  # noqa: BLE001
        report["kiosks"] = {"state": "error", "checked": now_iso(), "message": short_error(e)}
    return report


def main():
    repo = os.environ.get("GITHUB_REPOSITORY", "winclerk/winclerk.github.io")
    token, token_error = None, None
    try:
        token = get_token()
    except SignInError as e:
        token_error = e
    except Exception as e:  # noqa: BLE001
        token_error = SignInError(short_error(e), "other")

    report = build_report(token, token_error, repo)
    print(json.dumps(report, indent=1))

    if token is None:
        print(f"Can't sign in to Microsoft ({token_error}), so the report can't be saved. "
              "The hub will show the report as overdue.", file=sys.stderr)
        return 0
    # Alerts first, so a failed alert email (say, a lost Mail.Send permission) is in this report.
    try:
        check_alerts(token, report)
    except Exception as e:  # noqa: BLE001 - alerts must never break the report
        report["alert_mail"] = {"ok": False, "checked": now_iso(), "error": short_error(e),
                                "http_status": http_status(e)}
        print(f"Alerts not checked: {short_error(e)}", file=sys.stderr)
    try:
        write_report(token, report)
        print(f"Saved {STATUS_FILE} to {STATUS_SITE}")
    except Exception as e:  # noqa: BLE001
        print(f"Couldn't save {STATUS_FILE} to {STATUS_SITE}: {short_error(e)}", file=sys.stderr)
    try:
        publish_public_status(token, report)
    except Exception as e:  # noqa: BLE001 - the public file must never break the report
        print(f"Public status not updated: {short_error(e)}", file=sys.stderr)
    return 0


# ---------------------------------------------------------------- public status
# The plain lights for winchesterwi.com (see public_status.py and PUBLIC_STATUS.md).
PUBLIC_STATUS_PATH = "public/status.json"


def publish_public_status(token, report, now=None):
    now = now or datetime.now(timezone.utc)
    signs, _ = read_status_files(token, _drive_id(token))
    new = build_public_status(report, signs, now)
    try:
        with open(PUBLIC_STATUS_PATH, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if not needs_commit(new, old, now):
        print("Public status: unchanged, not committed")
        return False
    pat = os.environ.get("GH_PAT", "")
    if not pat:
        print("Public status: GH_PAT not set, not committed", file=sys.stderr)
        return False
    repo = os.environ.get("GITHUB_REPOSITORY", "winclerk/winclerk.github.io")
    batch = GitHubBatch(repo, pat)
    batch.add(PUBLIC_STATUS_PATH, json.dumps(new, indent=1) + "\n")
    batch.flush(f"Public status update [{new['generated']}]")
    print("Public status: " + ", ".join(f"{s['name']} {s['level']}" for s in new["systems"]))
    return True


if __name__ == "__main__":
    sys.exit(main())
