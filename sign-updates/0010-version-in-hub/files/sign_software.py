#!/usr/bin/env python3
"""
Town of Winchester window sign 1.22 - which software version this sign runs, for its check-in.

sign_checkin.py calls info() each time it checks in with the Clerk Hub and puts the answer in
its report (ClerkHubStatus/winchester-status-sign-<name>.json) as "software". The Clerk Hub
shows the version on its Window sign light and card (Luke, Dec 27 2026).

It only reads two files on this Pi and changes nothing:
  - www/sign.js: the version note at its top (window.SIGN_VERSION = "1.22 ...").
  - autoupdate-status.json: the last automatic update installed, written by the updater.
Anything it can't read is left out; it never stops the check-in.

    python3 sign_software.py      print what the check-in would send
"""

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SIGN_JS = os.path.join(HERE, "www", "sign.js")
AUTOUPDATE = os.path.join(HERE, "autoupdate-status.json")
VERSION_LINE = re.compile(r'window\.SIGN_VERSION\s*=\s*"([^"\n]{1,2000})"')
NUMBER = re.compile(r"\s*(\d{1,3}(?:\.\d{1,3}){1,3})\b[\s,:-]*(.*)", re.S)


def _short(text, limit=80):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def info():
    out = {}
    try:
        with open(SIGN_JS, encoding="utf-8", errors="replace") as f:
            head = f.read(20000)          # the version note is in the first lines
        m = VERSION_LINE.search(head)
        if m:
            n = NUMBER.match(m.group(1))
            if n:
                out["version"] = n.group(1)
                about = re.split(r",\s*after\s|\(after\s", n.group(2))[0].strip(" ,;(")
                if about:
                    out["about"] = _short(about)
            else:
                out["version_text"] = _short(m.group(1))
    except OSError:
        pass
    try:
        with open(AUTOUPDATE, encoding="utf-8") as f:
            a = json.load(f)
        if isinstance(a, dict):
            if a.get("installed_latest"):
                out["last_update"] = _short(a["installed_latest"], 60)
            if a.get("updater_version"):
                out["updater"] = _short(a["updater_version"], 20)
    except (OSError, ValueError):
        pass
    return out


if __name__ == "__main__":
    print(json.dumps(info(), indent=1, ensure_ascii=False))
