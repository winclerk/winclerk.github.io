# -*- coding: utf-8 -*-
"""
Winchester records kiosk - status check-in.

Runs once a minute on the Town Hall iMac (a LaunchAgent starts it in the Kiosk account) and
pings the kiosk's Healthchecks.io check with a short status:
  * whether the Winchester Kiosk app and Chrome are running,
  * which kind of page is showing (homepage, website, records portal, outside site, error page),
  * when the kiosk last wiped itself after a visitor and last reloaded (from the kiosk's own log),
  * how many visits, resets and reloads there were today and yesterday.

The Clerk Hub and winchesterwi.com/status read that status through the portal's hourly health
check. Healthchecks.io emails the clerk when:
  * the pings stop (the iMac is off, asleep, logged out or offline), after about 5 minutes, or
  * this script reports the same problem for 5 minutes in a row ("/fail" ping): the kiosk app
    isn't running, Chrome isn't open, or the kiosk is stuck off winchesterwi.com while nobody
    is using it.

It never changes the kiosk except for one thing: if nobody is using the kiosk and it is stuck on
an error page or an outside site, it sends Chrome back to the homepage.

Nothing personal is sent: no page addresses beyond the site's name, nothing typed, no IP address.

Works with the iMac's built-in Python 2.7 (macOS 10.13) and with Python 3.
Settings: /Library/Application Support/Winchester Kiosk/checkin.json  {"ping_url": "https://hc-ping.com/..."}
"""
from __future__ import print_function

import getpass
import json
import os
import subprocess
import sys
import time

VERSION = "2026-11-29"
KIOSK_USER = "kiosk"
SITE = "https://winchesterwi.com/"
CONFIG = os.environ.get("WK_CONFIG") or "/Library/Application Support/Winchester Kiosk/checkin.json"
STATE = "/Users/Shared/Winchester Kiosk check-in state.json"
LOG = "/Users/Shared/Winchester Kiosk log.txt"
PROBLEM_SECONDS = 300      # a problem must last this long before it's reported (and emailed)
STARTUP_GRACE = 300        # ignore problems for this long after the iMac or the kiosk app starts
IDLE_RESET = 120           # the kiosk app wipes itself this long after the last mouse/keyboard use
IDLE_CHECK = 180           # by now an unused kiosk should be back on the homepage

PAGE_JS = ("(function(){var e=!!(document.getElementById('main-frame-error')||"
           "(document.body&&/neterror/.test(document.body.className)));"
           "return (e?'error':'ok')+'|'+location.hostname+'|'+location.pathname;})()")


# ------------------------------------------------------------------ small helpers
def run(cmd, data=None):
    """Run a command; return (exit code, output text). Never raises."""
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE if data is not None else None,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = p.communicate(data.encode("utf-8") if data is not None else None)
        return p.returncode, (out or b"").decode("utf-8", "replace").strip()
    except Exception:  # noqa: BLE001
        return 1, ""


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch)) if epoch else ""


def load_json(path, default):
    try:
        with open(path) as f:
            v = json.load(f)
        return v if isinstance(v, dict) else default
    except Exception:  # noqa: BLE001
        return default


def save_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.rename(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def log_line(msg, now):
    """Add a line to the kiosk's own log, in its format."""
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + "  Check-in: " + msg + "\n")
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ what's running
def processes():
    code, out = run(["/bin/ps", "-axo", "command"])
    return out if code == 0 else ""


def idle_seconds():
    code, out = run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"])
    for line in out.splitlines():
        if "HIDIdleTime" in line:
            try:
                return int(int(line.split("=")[-1].strip()) / 1000000000)
            except ValueError:
                break
    return None


def boot_time():
    code, out = run(["/usr/sbin/sysctl", "-n", "kern.boottime"])
    # "{ sec = 1764400000, usec = 0 } Sat Nov 29 ..."
    try:
        return int(out.split("sec =")[1].split(",")[0])
    except (IndexError, ValueError):
        return 0


def page_info():
    """('home'|'site'|'portal'|'outside'|'error'|'unknown', host). Only asks Chrome if it's open."""
    script = ('if application "Google Chrome" is running then\n'
              ' with timeout of 10 seconds\n'
              '  tell application "Google Chrome"\n'
              '   if (count of windows) is 0 then return "nowindow"\n'
              '   return (execute active tab of window 1 javascript ' + json.dumps(PAGE_JS) + ')\n'
              '  end tell\n'
              ' end timeout\n'
              'end if\n'
              'return "notrunning"')
    code, out = run(["/usr/bin/osascript", "-e", script])
    if code != 0 or not out or out == "missing value":
        return "unknown", ""
    if out in ("nowindow", "notrunning"):
        return out, ""
    parts = out.split("|")
    if len(parts) < 3:
        return "unknown", ""
    state, host, path = parts[0], parts[1], "|".join(parts[2:])
    host = "".join(c for c in host.lower() if c.isalnum() or c in ".-")[:80]
    if state == "error" or host == "chromewebdata":
        return "error", host
    if host in ("winchesterwi.com", "www.winchesterwi.com"):
        return ("home" if path in ("", "/") else "site"), host
    if host in ("records.winchesterwi.com", "winclerk.github.io"):
        return "portal", host
    return "outside", host


def go_home():
    run(["/usr/bin/osascript", "-e",
         'if application "Google Chrome" is running then\n'
         ' with timeout of 10 seconds\n'
         '  tell application "Google Chrome"\n'
         '   if (count of windows) > 0 then set URL of active tab of window 1 to "' + SITE + '"\n'
         '  end tell\n'
         ' end timeout\n'
         'end if'])


# ------------------------------------------------------------------ the kiosk's log
def read_log(now):
    """Times and daily counts from the kiosk app's log (it keeps its last 2,000 lines)."""
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    yday = time.strftime("%Y-%m-%d", time.localtime(now - 86400))
    out = {"started": 0, "last_reset": 0, "last_reload": 0,
           "today": {"date": today, "visits": 0, "resets": 0, "reloads": 0},
           "yesterday": {"date": yday, "visits": 0, "resets": 0, "reloads": 0}}
    try:
        with open(LOG) as f:
            lines = f.read().splitlines()
    except Exception:  # noqa: BLE001
        return out
    for line in lines:
        if len(line) < 21:
            continue
        try:
            t = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        msg, day = line[19:].strip(), line[:10]
        bucket = out["today"] if day == today else out["yesterday"] if day == yday else None
        if msg.startswith("Kiosk app started"):
            out["started"] = t
        elif msg.startswith("Reset:"):
            out["last_reset"] = t
            if bucket is not None:
                bucket["resets"] += 1
                bucket["visits"] += 1      # each visit ends with a reset
        elif msg.startswith("Routine reload"):
            out["last_reload"] = t
            if bucket is not None:
                bucket["reloads"] += 1
    return out


# ------------------------------------------------------------------ one check-in
def assess(facts, state, now):
    """Decide whether there's a problem and whether it has lasted long enough to report.
    facts: app, chrome, page, idle, started, boot. Returns (kind, text, failing, new_state)."""
    kind, text = "", ""
    if not facts["app"]:
        kind, text = "app", "The Winchester Kiosk app isn't running on the iMac."
    elif not facts["chrome"]:
        kind, text = "chrome", "Chrome isn't open on the kiosk and hasn't reopened."
    elif facts["idle"] is not None and facts["idle"] >= IDLE_CHECK and (
            facts["page"] in ("error", "outside") or (facts["page"] == "unknown" and state.get("js_worked"))):
        kind = "page"
        text = ("The kiosk is showing an error page instead of winchesterwi.com."
                if facts["page"] in ("error", "unknown") else "The kiosk isn't showing winchesterwi.com.")
    new = dict(state)
    if facts["page"] not in ("unknown", "nowindow", "notrunning"):
        new["js_worked"] = True
    if not kind:
        new["problem"], new["since"], new["reported"] = "", 0, False
        return "", "", False, new
    if kind != state.get("problem"):
        new["problem"], new["since"], new["reported"] = kind, now, False
    since = new.get("since") or now
    settled = now - max(facts.get("boot") or 0, facts.get("started") or 0) >= STARTUP_GRACE
    failing = now - since >= PROBLEM_SECONDS and settled
    return kind, text, failing, new


def build_body(facts, logd, kind, text, failing, now):
    in_use = facts["idle"] is not None and facts["idle"] < IDLE_RESET
    today = dict(logd["today"])
    if in_use:
        today["visits"] += 1          # the current visitor hasn't been counted by a reset yet
    return {
        "v": 1, "app": VERSION, "ok": not failing,
        "problem": kind if failing else "", "problem_text": text if failing else "",
        "kiosk_app": facts["app"], "chrome": facts["chrome"], "page": facts["page"] if facts["chrome"] else "unknown",
        "host": facts["host"], "in_use": in_use, "idle_s": facts["idle"] if facts["idle"] is not None else -1,
        "js": bool(facts.get("js_worked")), "started": iso(logd["started"]),
        "last_reset": iso(logd["last_reset"]), "last_reload": iso(logd["last_reload"]),
        "sent": iso(now), "today": today, "yesterday": logd["yesterday"],
    }


def ping(url, body, failing):
    url = url.rstrip("/") + ("/fail" if failing else "")
    code, _ = run(["/usr/bin/curl", "-fsS", "-m", "20", "--retry", "2", "-o", "/dev/null",
                   "-H", "Content-Type: application/json", "--data-binary", "@-", url], json.dumps(body))
    return code == 0


def main(argv):
    now = time.time()
    test = "--test" in argv
    if getpass.getuser() != KIOSK_USER and not test:
        return 0                                   # only the Kiosk account checks in
    url = str(load_json(CONFIG, {}).get("ping_url") or "").strip()
    if not url.startswith("https://"):
        print("No ping_url in " + CONFIG + "; not checking in.")
        return 1 if test else 0
    if test:
        ok = ping(url + "/log" if not url.endswith("/") else url + "log",
                  {"test": "Install test from the admin account. The kiosk itself checks in from the Kiosk account."}, False)
        print("Test ping " + ("reached Healthchecks.io." if ok else "FAILED: check the ping URL and the internet connection."))
        return 0 if ok else 1

    procs = processes()
    state = load_json(STATE, {})
    page, host = page_info()
    facts = {
        "app": "Winchester Kiosk.app/Contents/MacOS/" in procs,
        "chrome": "Google Chrome.app/Contents/MacOS/Google Chrome" in procs and page not in ("nowindow", "notrunning"),
        "page": page, "host": host if page == "outside" else "", "idle": idle_seconds(), "boot": boot_time(),
    }
    logd = read_log(now)
    facts["started"] = logd["started"]
    kind, text, failing, new_state = assess(facts, state, now)
    facts["js_worked"] = new_state.get("js_worked")

    if kind and kind != state.get("problem"):
        log_line("problem noticed (" + kind + "): " + text, now)
    if not kind and state.get("problem"):
        log_line("problem cleared (" + state.get("problem") + ")", now)
    if kind == "page":
        go_home()                                  # nobody is using it: send it back to the homepage
    if failing and not state.get("reported"):
        log_line("reporting the problem to Healthchecks.io (email alert)", now)
        new_state["reported"] = True

    ok = ping(url, build_body(facts, logd, kind, text, failing, now), failing)
    new_state["last_ping"] = iso(now)
    new_state["last_ping_ok"] = ok
    save_json(STATE, new_state)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
