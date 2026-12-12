"""
monthly_gaps.py: email the Clerk a monthly list of records missing from the portal.

Reads the data.json that sync.py already builds (no SharePoint calls), finds:
  - Town Board meetings with no agenda, no minutes, or minutes still marked DRAFT
  - Planning Commission and Lakes Committee meetings with the same gaps
  - months with no regular Town Board meeting on file
  - agendas or minutes posted as Word files instead of PDF
and sends one email through Microsoft Graph (same app login as notify_failure.py).

No Claude or API credits: plain Python in GitHub Actions.

Known gaps that will never be filled (for example 2024 agendas that never
existed) go in gaps_ignore.json so they stop showing up.

Usage:
    python monthly_gaps.py            # build the list and email it
    python monthly_gaps.py --dry-run  # print the list only (no email)

Requires for email: AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET.
"""

import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape

ALERT_TO = "luke@winchester.wi.gov"
SEND_FROM = "luke@winchester.wi.gov"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"

DATA_FILE = "data.json"
IGNORE_FILE = "gaps_ignore.json"

WINDOW_MONTHS = 36          # rolling records window on the portal
EARLIEST = date(2024, 1, 1)  # portal coverage starts here
MINUTES_DUE_DAYS = 30        # no minutes at all after this many days -> missing
DRAFT_STALE_DAYS = 75        # minutes still DRAFT after this many days -> flag

COMMITTEES = {
    "Planning Commission": "Planning Commission",
    "Winchester Town Lakes Committee (WTLC)": "Lakes Committee",
}

DATE_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})")


def _file_date(fn):
    m = DATE_RE.search(fn or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _kind(fn):
    low = (fn or "").lower()
    if low.startswith(("agenda", "notice")):
        return "agenda"
    if low.startswith("minutes"):
        return "minutes"
    return None


def _is_draft(fn):
    return "draft" in (fn or "").lower()


def _tb_code(fn):
    m = re.match(r"(?:agenda|minutes)_(RTBM|STBM|TBSM)_", fn or "", re.I)
    return m.group(1).upper().replace("TBSM", "STBM") if m else None


def _meeting_files(m):
    out = [d.get("filename") for d in m.get("documents", [])]
    for s in m.get("subfolders", []) or []:
        out += [d.get("filename") for d in s.get("documents", [])]
    return [f for f in out if f]


def _window_start(today):
    y, mo = today.year, today.month - WINDOW_MONTHS
    while mo <= 0:
        mo += 12
        y -= 1
    return max(EARLIEST, date(y, mo, 1))


def _nice(d):
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def _minutes_status(files_for_date, meeting_day, today):
    """Return None when fine, else (problem_key, text)."""
    minutes = [f for f in files_for_date if _kind(f) == "minutes"]
    age = (today - meeting_day).days
    if not minutes:
        if age > MINUTES_DUE_DAYS:
            return "minutes", "no minutes"
        return None
    if all(_is_draft(f) for f in minutes) and age > DRAFT_STALE_DAYS:
        return "draft", "minutes still marked DRAFT"
    return None


def find_gaps(data, today, ignore):
    start = _window_start(today)
    sections = {}

    def add(section, key, text):
        if key in ignore:
            return
        sections.setdefault(section, []).append((key, text))

    # Town Board: minutes are often filed in a later meeting's folder,
    # so look across every Town Board file, not only the meeting's own.
    tb_files = []
    for m in data.get("meetings", []):
        tb_files += _meeting_files(m)
    tb_by_date = {}
    for f in tb_files:
        d = _file_date(f)
        if d:
            tb_by_date.setdefault(d, set()).add(f)

    regular_months = set()
    for m in sorted(data.get("meetings", []), key=lambda m: m.get("date", "")):
        if m.get("status") == "upcoming":
            continue
        try:
            day = datetime.strptime(m["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        if day < start or day > today:
            continue
        if m.get("type") == "regular":
            regular_months.add((day.year, day.month))
        title = re.sub(r"\s*-\s*[A-Z][a-z]+ \d{1,2}, \d{4}$", "", m.get("title", "Meeting"))
        own = _meeting_files(m)
        same_day = tb_by_date.get(day, set())
        problems = []
        if not any(_kind(f) == "agenda" and _file_date(f) == day for f in own + list(same_day)):
            problems.append(("agenda", "no agenda"))
        st = _minutes_status(same_day, day, today)
        if st:
            problems.append(st)
        elif (today - day).days > MINUTES_DUE_DAYS:
            # Two meetings on one day (for example a special meeting right
            # after the annual meeting): each RTBM/STBM agenda needs its own
            # minutes, not just any minutes from that date.
            for f in own:
                code = _tb_code(f)
                if _kind(f) == "agenda" and _file_date(f) == day and code:
                    if not any(_kind(x) == "minutes" and _tb_code(x) == code for x in same_day):
                        problems.append(("minutes", f"no {code} minutes"))
        for p_key, p_text in problems:
            add("Town Board", f"TB|{day.isoformat()}|{p_key}", f"{_nice(day)} {title}: {p_text}")

    # Months with no regular Town Board meeting on file (whole months only).
    y, mo = start.year, start.month
    while (y, mo) < (today.year, today.month):
        if (y, mo) not in regular_months:
            key = f"TB|{y}-{mo:02d}|no-regular"
            add("Town Board", key,
                f"{date(y, mo, 1).strftime('%B %Y')}: no regular meeting on file (check whether it met)")
        mo += 1
        if mo == 13:
            y, mo = y + 1, 1

    # Committees
    libs = (data.get("sites", {}).get("boardsCommissions", {}) or {}).get("libraries", [])
    for lib in libs:
        label = COMMITTEES.get(lib.get("name"))
        if not label:
            continue
        by_date = {}
        for doc in lib.get("documents", []):
            fn = doc.get("filename") or ""
            if not _kind(fn):
                continue
            d = _file_date(fn)
            if d:
                by_date.setdefault(d, set()).add(fn)
        code = "PC" if label.startswith("Planning") else "WTLC"
        for day in sorted(by_date):
            if day < start or day > today:
                continue
            files = by_date[day]
            if not any(_kind(f) == "agenda" for f in files):
                add(label, f"{code}|{day.isoformat()}|agenda", f"{_nice(day)}: no agenda")
            st = _minutes_status(files, day, today)
            if st:
                add(label, f"{code}|{day.isoformat()}|{st[0]}", f"{_nice(day)}: {st[1]}")

    # Word files posted where a PDF belongs
    word = []
    for f in tb_files + [d.get("filename") or "" for lib in libs for d in lib.get("documents", [])]:
        if _kind(f) and f.lower().endswith((".docx", ".doc")):
            d = _file_date(f)
            if d and d >= start:
                word.append(f)
    for f in sorted(set(word)):
        add("Posted as Word, not PDF", f"WORD|{f}", f)

    return sections


def load_ignore():
    if not os.path.exists(IGNORE_FILE):
        return set()
    with open(IGNORE_FILE) as fh:
        raw = json.load(fh)
    return {item["key"] for item in raw.get("ignore", []) if item.get("key")}


def build_email(sections, today):
    total = sum(len(v) for v in sections.values())
    subject = f"[Winchester Records] {total} gap{'s' if total != 1 else ''} on the portal, {today.strftime('%B %Y')}"
    parts = [
        '<!DOCTYPE html><html><body style="font-family:Helvetica,Arial,sans-serif;font-size:14px;color:#222;">',
        '<div style="max-width:640px;margin:0 auto;padding:20px;">',
        '<h2 style="color:#193C3C;margin-top:0;">Records portal: monthly gap list</h2>',
    ]
    if not total:
        parts.append("<p>Nothing missing this month.</p>")
    order = ["Town Board", "Planning Commission", "Lakes Committee", "Posted as Word, not PDF"]
    for name in order + [k for k in sections if k not in order]:
        items = sections.get(name)
        if not items:
            continue
        parts.append(f'<h3 style="color:#193C3C;margin-bottom:4px;">{escape(name)} ({len(items)})</h3><ul>')
        for key, text in items:
            parts.append(f'<li>{escape(text)} <span style="color:#999;font-size:11px;">{escape(key)}</span></li>')
        parts.append("</ul>")
    parts.append(
        '<p style="color:#666;font-size:12px;margin-top:20px;">Built from the portal data on the 1st of each month. '
        "To stop listing a gap that will never be filled, add its grey key to gaps_ignore.json in the portal repo.</p>"
        "</div></body></html>"
    )
    return subject, "".join(parts)


def print_text(sections):
    if not sections:
        print("No gaps.")
    for name, items in sections.items():
        print(f"\n{name} ({len(items)})")
        for key, text in items:
            print(f"  - {text}   [{key}]")


def send(subject, body_html):
    import requests
    tenant = os.environ.get("AZURE_TENANT_ID", "")
    client = os.environ.get("AZURE_CLIENT_ID", "")
    secret = os.environ.get("AZURE_CLIENT_SECRET", "")
    if not all([tenant, client, secret]):
        raise RuntimeError("missing AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET")
    tok = requests.post(
        f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        data={"client_id": client, "client_secret": secret,
              "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"},
        timeout=15,
    )
    tok.raise_for_status()
    payload = {
        "message": {
            "subject": subject,
            "body": {"contentType": "HTML", "content": body_html},
            "toRecipients": [{"emailAddress": {"address": ALERT_TO}}],
        },
        "saveToSentItems": False,
    }
    r = requests.post(
        f"{GRAPH_BASE}/users/{SEND_FROM}/sendMail",
        headers={"Authorization": f"Bearer {tok.json()['access_token']}", "Content-Type": "application/json"},
        json=payload, timeout=15,
    )
    r.raise_for_status()
    print(f"Gap list emailed to {ALERT_TO}")


def main():
    with open(DATA_FILE) as fh:
        data = json.load(fh)
    today = datetime.now(timezone.utc).astimezone().date()
    sections = find_gaps(data, today, load_ignore())
    print_text(sections)
    if "--dry-run" in sys.argv:
        return
    subject, body = build_email(sections, today)
    send(subject, body)


if __name__ == "__main__":
    main()
