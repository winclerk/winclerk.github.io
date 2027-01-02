import os
import json
import base64
import io
import requests
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import re
import urllib.parse
from pypdf import PdfReader
from github_batch import GitHubBatch
import search_index
import time
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from link_cache import LinkCache


TENANT_ID     = os.environ["AZURE_TENANT_ID"]
CLIENT_ID     = os.environ["AZURE_CLIENT_ID"]
CLIENT_SECRET = os.environ["AZURE_CLIENT_SECRET"]
GH_PAT        = os.environ["GH_PAT"]

GITHUB_REPO = "winclerk/winclerk.github.io"
GITHUB_FILE = "data.json"

SITE_HOSTNAME = "townofwinchester54557.sharepoint.com"
SITE_PATH     = "/sites/TownBoard"
LIBRARY_NAME  = "Documents"

NEXT_MEETING_PATH = "All Town Board Files/Next Meeting"
PREV_REGULAR_PATH = "All Town Board Files/Previous Regular Meetings"
PREV_SPECIAL_PATH = "All Town Board Files/Previous Special Meetings"

SKIP_FOLDER_NAME = "Internal Only"

# One connection to Microsoft, kept open for the whole run, instead of a new
# connection (and handshake) for each of the ~1,300 calls a sync makes.
# Busy answers (429 Too Many Requests, 503) are retried after the wait
# Microsoft asks for (Retry-After), instead of failing that file.
_http = requests.Session()
_http.mount("https://", HTTPAdapter(max_retries=Retry(
    total=4, backoff_factor=2, status_forcelist=(429, 502, 503, 504),
    allowed_methods=None, respect_retry_after_header=True, raise_on_status=False)))

# Each file's and folder's Anyone link, remembered between runs (see
# link_cache.py). Set up in main(); None means "ask SharePoint every time".
_links = None
_now = time.monotonic


def _took(start):
    return f"{_now() - start:.0f} s"

# Non-meeting sites: flat document libraries, not meeting folders.
# Each library is scanned recursively up to MAX_SCAN_DEPTH subfolder levels.
MAX_SCAN_DEPTH = 1

FLAT_SITES = [
    {
        "key": "boardsCommissions",
        "path": "/sites/BoardsCommitteesCommissions",
        # Committees publish agendas & minutes only. Each entry names the
        # SharePoint library ("name"), the heading shown on the portal
        # ("label"), and what to publish:
        #   "folder": only files inside that one folder (no subfolders)
        #   "folders": only files inside each of these folders (no subfolders)
        #   "max_depth": 0 -> only files at the library root (no subfolders)
        #   "labeled_folders": also publish the files directly inside each of
        #       these folders, tagged with the folder name (doc["folder"]).
        #       The committee's own page lists them (e.g. the Lakes page's
        #       Lake reports & studies and Presentations); the Committees and
        #       All Agendas & Minutes pages leave tagged files out.
        # Anything else in the library (working files, recordings, maps,
        # Internal Only, etc.) is never published.
        "libraries": [
            {"name": "Planning Commission",   "label": "Planning Commission",     "folder": "Agendas & Minutes",
             "labeled_folders": ["Resources"]},
            {"name": "WTLC",                  "label": "Winchester Town Lakes Committee (WTLC)", "folders": ["Agendas", "Minutes"],
             "labeled_folders": ["Presentations", "Resources"]},
            {"name": "NEMSD",                 "label": "Northwoods EMS District", "max_depth": 0},
            {"name": "Fire Department",       "label": "Fire & Rescue",           "max_depth": 0},
            # Outside bodies whose agendas and notices the Town posts as a
            # courtesy (kept out of Governance > Notices, which is only for
            # the Town's own legal notices). One folder per body; only files
            # directly inside it publish, so each body's Internal Only
            # subfolder (meeting packets etc.) never does.
            {"name": "Intermunicipal Committees", "label": "Landfill Venture Group",
             "folder": "Landfill Venture Group"},
            {"name": "School Districts",      "label": "North Lakeland School District",
             "folder": "North Lakeland School District"},
            {"name": "School Districts",      "label": "Lakeland Union High School",
             "folder": "Lakeland Union High School"},
        ],
    },
    {
        "key": "governance",
        "path": "/sites/Governance",
        "libraries": [
            "Ordinances",
            "Resolutions",
            "Notices",
            "Policies",
            "Fee Schedule",
        ],
    },
    {
        "key": "elections",
        "path": "/sites/Elections",
        "libraries": [
            "Election Notices",
            "Canvass Results & Certifications",
            "Voters",
            "Election Inspectors",
        ],
    },
    {
        "key": "recordsArchive",
        "path": "/sites/RecordsArchive",
        # Only these parts of the Records Archive site are public. The
        # Permits library (permit trackers, Dog License Register, dog
        # license and rabies certificates, certificates of insurance) holds
        # residents' personal information and is NEVER published; do not
        # add it here. Taxes and Infrastructure are folders in the site's
        # Documents library ("Shared Documents"); its Internal Only folder
        # is skipped like everywhere else. A "folder" entry with
        # "max_depth": 1 also publishes one level of subfolders inside it
        # (e.g. Taxes/2027), shown as a labeled group.
        "libraries": [
            {"name": "Contracts",                  "label": "Contracts"},
            {"name": "Shared Documents",           "label": "Taxes",          "folder": "Taxes",          "max_depth": 1},
            {"name": "Shared Documents",           "label": "Infrastructure", "folder": "Infrastructure", "max_depth": 1},
            {"name": "Records Retention Schedule", "label": "Records Retention Schedule"},
            # Yearly minutes compilations and closed bodies, one folder per
            # body (Town Board, Planning Commission, Lakes Committee,
            # Broadband Committee). Meeting pages list them under "Older
            # meetings"; the folder name must match ARCHIVE folder names in
            # shared.js archiveDocsFor() callers.
            {"name": "Meeting Minutes Archive",    "label": "Meeting Minutes Archive", "max_depth": 1},
        ],
    },
]

ICAL_URL = "https://winchesterwi.com/?post_type=tribe_events&ical=1&eventDisplay=list"

# Where meeting times and places come from when an agenda doesn't give them
# (the agenda itself always comes first). The window sign and the portal
# both show what this finds.
#   Repository variable MEETING_CALENDAR not set (today): the website's
#   Events Calendar above.
#   MEETING_CALENDAR set to a mailbox, e.g. clerk@winchester.wi.gov: that
#   mailbox's Outlook calendar, read with the Winchester Sync app. Needs
#   Calendars.Read for that one mailbox (Exchange "RBAC for Applications").
#   If the mailbox can't be read, the sync says so in its log and uses the
#   website's calendar instead, so nothing goes blank.
# Only Outlook events whose title has one of MAILBOX_MEETING_WORDS are used;
# private, cancelled and "[TEST]" events never are. The repo and its logs are
# public, so titles from the mailbox are never printed.
MEETING_CALENDAR = os.environ.get("MEETING_CALENDAR", "").strip()
MAILBOX_MEETING_WORDS = ["town board", "planning commission", "lakes committee",
                         "board of review", "hearing", "electors"]
MAILBOX_DAYS_AHEAD = 120
# public/calendar-meetings.json lists meetings on that calendar in the next
# CALENDAR_ONLY_DAYS days that have no posted agenda yet (title, date, time,
# place only), at most CALENDAR_ONLY_MAX. The window sign shows them on its
# "Meetings coming up" page (sign 1.24). Without MEETING_CALENDAR the list is
# empty, so the sign shows no such page. If the mailbox can't be read, the
# file is left as it was until the next sync that can read it.
CALENDAR_ONLY_DAYS = 30
CALENDAR_ONLY_MAX = 6
CALENDAR_ONLY_FILE = "public/calendar-meetings.json"
_meeting_events = {"from_mailbox": False, "events": []}

# Meeting recordings (YouTube links).
# recordings.json in this repo is the permanent list. Each sync adds to it:
#   1. New videos on the town's YouTube channel ("Winchester Meetings",
#      @WinchesterMeetings). The meeting date is read from the video title,
#      e.g. "Regular Town Board Meeting - November 9, 2026". A video whose
#      title has no date is skipped and named in the sync log.
#   2. Until the website cutover, the Video column of the website's Board
#      Agendas & Minutes table. Set READ_WEBSITE_RECORDINGS to False once the
#      website's agendas pages are retired.
# A link is never removed automatically; to correct or remove one, edit
# recordings.json in GitHub.
YOUTUBE_CHANNEL_ID = "UCkK22rMaFDnYY6bWEkrK2Hw"
YOUTUBE_FEED_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}"
RECORDINGS_FILE = "recordings.json"
READ_WEBSITE_RECORDINGS = True
RECORDINGS_PAGE_URL = "https://winchesterwi.com/your-government/board-agendas-minutes/"
WTLC_LABEL = "Winchester Town Lakes Committee (WTLC)"
MEETING_KEYWORDS = ["regular town board meeting", "special town board meeting"]


def get_token():
    url = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
    data = {
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type":    "client_credentials",
        "scope":         "https://graph.microsoft.com/.default",
    }
    r = _http.post(url, data=data, timeout=30)
    if not r.ok:
        print(f"Token error: {r.text}")
    r.raise_for_status()
    return r.json()["access_token"]


def graph_get(token, url):
    r = _http.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def get_site_id(token, site_path=SITE_PATH):
    url = f"https://graph.microsoft.com/v1.0/sites/{SITE_HOSTNAME}:{site_path}"
    return graph_get(token, url)["id"]


def get_drive_id(token, site_id, library_name=LIBRARY_NAME):
    """Find a document library by its display name. Falls back to the
    library's URL segment (e.g. .../sites/X/NEMSD%20Shared%20Services),
    since a library's display name can differ from the name in its URL."""
    url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drives"
    drives = graph_get(token, url)["value"]
    for d in drives:
        if d["name"] == library_name:
            return d["id"]
    want = library_name.strip().lower()
    for d in drives:
        segment = urllib.parse.unquote((d.get("webUrl") or "").rstrip("/").split("/")[-1]).strip().lower()
        if segment == want:
            print(f"    Matched library '{library_name}' by URL (display name is '{d['name']}')")
            return d["id"]
    names = ", ".join(f"'{d['name']}'" for d in drives)
    raise ValueError(f"Drive '{library_name}' not found. Libraries on this site: {names}")


def list_root(token, drive_id):
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root/children"
    items = []
    while url:
        data = graph_get(token, url)
        items.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    return items


def list_children(token, drive_id, folder_path):
    encoded = requests.utils.quote(folder_path)
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root:/{encoded}:/children"
    items = []
    while url:
        data = graph_get(token, url)
        items.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    return items


def get_item(token, drive_id, item_path):
    encoded = requests.utils.quote(item_path)
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root:/{encoded}"
    return graph_get(token, url)


def get_root_item(token, drive_id):
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root"
    return graph_get(token, url)


def is_internal(name):
    """Any folder with "Internal Only" anywhere in its name is sensitive."""
    return SKIP_FOLDER_NAME.lower() in (name or "").lower()


def is_unpublished_draft(name):
    """True for a draft that the portal must never show. Only minutes drafts
    are published (Luke, Dec 31 2026): a draft agenda, ordinance, resolution,
    worksheet or anything else marked draft stays in SharePoint/OneDrive and
    is left out of data.json and the search index. "Draft" anywhere in the
    file name counts, the same test the pages use for the Draft tag; a file is
    minutes when "minutes" is anywhere in its name."""
    n = (name or "").lower()
    return "draft" in n and "minutes" not in n


_internal_cache = {}


def folder_contains_internal(token, drive_id, folder_path=None):
    """True if this folder is, or has anywhere beneath it, a folder whose
    name contains "Internal Only". An Anyone link on such a folder would let
    the public browse into the internal files, so it must never be linked."""
    key = (drive_id, folder_path or "")
    if key in _internal_cache:
        return _internal_cache[key]
    result = False
    if folder_path and any(is_internal(part) for part in folder_path.split("/")):
        result = True
    else:
        try:
            children = list_children(token, drive_id, folder_path) if folder_path else list_root(token, drive_id)
        except Exception as e:
            # Can't prove it's safe, so treat it as unsafe and don't link it.
            print(f"    Warning: could not check '{folder_path or '(root)'}' for Internal Only folders: {e}")
            result = True
            children = []
        for c in children:
            if "folder" not in c:
                continue
            sub = f"{folder_path}/{c['name']}" if folder_path else c["name"]
            if is_internal(c["name"]) or folder_contains_internal(token, drive_id, sub):
                result = True
                break
    _internal_cache[key] = result
    return result


def remove_anon_links(token, drive_id, item_id, label):
    """Delete any existing Anyone link on an item (used on folders that hold
    Internal Only content, so links made before this rule existed go away)."""
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/items/{item_id}/permissions"
    try:
        perms = graph_get(token, url).get("value", [])
    except Exception as e:
        print(f"    Warning: could not read sharing on '{label}': {e}")
        return
    for perm in perms:
        link = perm.get("link") or {}
        if link.get("scope") == "anonymous" and not perm.get("inheritedFrom"):
            r = _http.delete(f"{url}/{perm['id']}", headers={"Authorization": f"Bearer {token}"}, timeout=60)
            if r.ok:
                print(f"    Removed Anyone link on '{label}' (it contains Internal Only files)")
            else:
                print(f"    Warning: could not remove Anyone link on '{label}' ({r.status_code})")


def make_folder_link(token, drive_id, folder_path=None):
    """Create (or fetch) a public view link for a folder itself, not a file
    inside it. folder_path=None means the library root. Returns None on
    failure (e.g. anonymous sharing blocked for this site) rather than
    raising, so callers can degrade gracefully.

    Never links a folder that is, or contains, an "Internal Only" folder —
    a public link on it would expose the internal files. Any Anyone link
    already on such a folder is removed instead."""
    try:
        item = get_item(token, drive_id, folder_path) if folder_path else get_root_item(token, drive_id)
        if folder_contains_internal(token, drive_id, folder_path):
            remove_anon_links(token, drive_id, item["id"], folder_path or "(root)")
            return None
        return make_link(token, drive_id, item["id"])
    except Exception as e:
        print(f"    Warning: could not create folder link for '{folder_path or '(root)'}': {e}")
        return None


# The tenant requires "Anyone" links to expire (currently 300 days).
# createLink hands back the file's existing Anyone link when there is one,
# so without this a portal link would quietly die when it expires. When the
# existing link is within LINK_REFRESH_DAYS of expiring (or already expired),
# it is deleted and a fresh one is created; data.json is rewritten with the
# new URL on the same run, so the portal never points at a dead link.
LINK_REFRESH_DAYS = 30


def _create_anon_link(token, drive_id, item_id):
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/items/{item_id}/createLink"
    r = _http.post(url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"type": "view", "scope": "anonymous"}, timeout=60)
    r.raise_for_status()
    return r.json()


def _link_expires_soon(perm):
    exp = perm.get("expirationDateTime")
    if not exp:
        return False
    try:
        exp_dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
    except ValueError:
        return False
    days_left = (exp_dt - datetime.now(timezone.utc)).total_seconds() / 86400
    return days_left < LINK_REFRESH_DAYS


def make_link(token, drive_id, item_id):
    if _links is not None:
        remembered = _links.get(drive_id, item_id)
        if remembered and not _link_expires_soon({"expirationDateTime": remembered.get("exp")}):
            _links.keep(drive_id, item_id, remembered)
            return remembered["url"]
    perm = _ask_for_link(token, drive_id, item_id)
    if _links is not None:
        _links.put(drive_id, item_id, perm["link"]["webUrl"], perm.get("expirationDateTime"))
    return perm["link"]["webUrl"]


def _ask_for_link(token, drive_id, item_id):
    """createLink, renewing a link that expires within LINK_REFRESH_DAYS.
    Returns the permission (link + expirationDateTime)."""
    perm = _create_anon_link(token, drive_id, item_id)
    if _link_expires_soon(perm) and perm.get("id"):
        del_url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/items/{item_id}/permissions/{perm['id']}"
        r = _http.delete(del_url, headers={"Authorization": f"Bearer {token}"}, timeout=60)
        if r.ok:
            print(f"    Refreshed expiring link (was set to expire {perm.get('expirationDateTime')})")
            perm = _create_anon_link(token, drive_id, item_id)
        else:
            # Keep the old link rather than fail the sync; it will be retried next run.
            print(f"    Warning: could not refresh expiring link ({r.status_code}); keeping existing link")
    return perm


def download_file(token, drive_id, item_id):
    """Download a file's content from SharePoint via Graph API.
    Returns raw bytes, or None on failure."""
    url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/items/{item_id}/content"
    try:
        r = _http.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=120)
        r.raise_for_status()
        return r.content
    except Exception as e:
        print(f"    Warning: could not download file: {e}")
        return None


def extract_meeting_details_from_pdf(pdf_bytes):
    """Extract meeting time and location from a PDF agenda's header text.

    Looks for patterns like:
      'Wednesday, August 5 at 10:00 AM'
      'Winchester Town Hall - 7228 CTH W, Winchester, WI 54557'

    Returns a dict with 'time' and/or 'location' keys, or empty dict."""
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = reader.pages[0].extract_text() or ""
    except Exception as e:
        print(f"    Warning: could not read PDF: {e}")
        return {}

    result = {}

    time_match = re.search(
        r'(?:at\s+)?(\d{1,2}:\d{2}\s*[AaPp]\.?[Mm]\.?)',
        text
    )
    if time_match:
        raw_time = time_match.group(1).strip()
        raw_time = raw_time.replace(".", "")
        raw_time = re.sub(r'(\d)([AaPp])', r'\1 \2', raw_time)
        raw_time = raw_time.upper()
        result["time"] = raw_time

    loc_match = re.search(
        r'(Winchester\s+Town\s+Hall)',
        text,
        re.IGNORECASE
    )
    if loc_match:
        result["location"] = "Winchester Town Hall"

    return result


def extract_details_from_next_meeting(token, drive_id, docs):
    """Try to extract time/location from the first agenda PDF in the Next Meeting folder.
    Returns a dict with 'time' and/or 'location' keys, or empty dict."""
    for doc in docs:
        fn = doc["filename"]
        if not fn.lower().startswith("agenda") or not fn.lower().endswith(".pdf"):
            continue
        try:
            encoded = requests.utils.quote(f"{NEXT_MEETING_PATH}/{fn}")
            url = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root:/{encoded}"
            item = graph_get(token, url)
            pdf_bytes = download_file(token, drive_id, item["id"])
            if pdf_bytes:
                details = extract_meeting_details_from_pdf(pdf_bytes)
                if details:
                    print(f"    Parsed from PDF: {details}")
                    return details
        except Exception as e:
            print(f"    Warning: could not parse {fn}: {e}")
            continue
    return {}


def _recording_body(title, committees):
    """Which meeting body a recording belongs to. Uses the same names the
    portal uses for documents so recordings line up with their agendas."""
    t = title.lower()
    c = committees.lower()
    if "board of review" in t:
        return "Board of Review"
    if "lakes committee" in t or (c.strip() == "lakes committee"):
        return WTLC_LABEL
    if "planning commission" in t or c.strip() == "planning commission":
        return "Planning Commission"
    if "fire" in t and "rescue" in t:
        return "Fire & Rescue"
    if "ems district" in t or "nemsd" in t or "nwems" in t:
        return "Northwoods EMS District"
    # Town Board meetings, annual/elector meetings, budget and public hearings
    return "Town Board"


def fetch_website_recordings():
    """Read every row with a video link from the website's agendas table.
    Returns [{date, title, url, body}], newest first, one entry per
    recording per date (the same video is sometimes listed under several
    rows for a combined meeting)."""
    try:
        r = requests.get(RECORDINGS_PAGE_URL, timeout=20,
            headers={"User-Agent": "Winchester-Sync/1.0"})
        r.raise_for_status()
    except Exception as e:
        print(f"  Warning: could not fetch recordings page: {e}")
        return []

    import html as _html
    out, seen = [], set()
    for row in re.findall(r"<tr[^>]*data-row_id[^>]*>(.*?)</tr>", r.text, re.S):
        cells = [_html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 5:
            continue
        date_raw, title, video = cells[0], cells[1], cells[4]
        committees = cells[5] if len(cells) > 5 else ""
        if not re.match(r"https?://(www\.)?(youtu\.be|youtube\.com)/", video):
            continue
        m = re.match(r"(\d{2})/(\d{2})/(\d{4})$", date_raw)
        if not m:
            continue
        date = f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
        key = (video, date)
        if key in seen:
            continue
        seen.add(key)
        out.append({"date": date, "title": title, "url": video,
                    "body": _recording_body(title, committees)})
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})
_MONTHS["sept"] = 9


def _video_id(url):
    """YouTube video ID from any common link form, or None."""
    m = re.search(r"(?:youtu\.be/|[?&]v=|youtube\.com/(?:live|shorts|embed)/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def _date_from_title(title):
    """Meeting date written in a video title, as YYYY-MM-DD, or None.
    Reads "November 9, 2026", "Nov 9 2026", "9 November 2026",
    "11/9/2026", "11-9-26" and "11.9.26"."""
    t = (title or "").lower()
    m = re.search(r"\b([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", t)
    if m and m.group(1) in _MONTHS:
        return _ymd(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2)))
    m = re.search(r"\b(\d{1,2})\s+([a-z]{3,9})\.?,?\s+(\d{4})\b", t)
    if m and m.group(2) in _MONTHS:
        return _ymd(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    m = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b", t)
    if m:
        y = int(m.group(3))
        return _ymd(y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2)))
    return None


def _ymd(y, mo, d):
    try:
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def fetch_youtube_recordings():
    """Videos on the town's YouTube channel feed (the newest 15 public
    videos). Returns [{date, title, url, body}] for every video whose title
    has a meeting date; names the others in the log."""
    import xml.etree.ElementTree as ET
    try:
        r = requests.get(YOUTUBE_FEED_URL, timeout=20,
            headers={"User-Agent": "Winchester-Sync/1.0"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as e:
        print(f"  Warning: could not read the YouTube channel feed: {e}")
        return []
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    out = []
    for entry in root.findall("a:entry", ns):
        vid = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        if not vid:
            continue
        date = _date_from_title(title)
        if not date:
            print(f"  Note: YouTube video skipped, no meeting date in its title: \"{title}\" (https://youtu.be/{vid})")
            continue
        out.append({"date": date, "title": title, "url": f"https://youtu.be/{vid}",
                    "body": _recording_body(title, "")})
    return out


def load_saved_recordings():
    """The permanent list in recordings.json (empty if the file is missing
    or unreadable, so a bad edit can never stop the sync)."""
    try:
        with open(RECORDINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        return [r for r in saved if isinstance(r, dict) and r.get("url") and r.get("date")]
    except FileNotFoundError:
        return []
    except Exception as e:
        print(f"  Warning: could not read {RECORDINGS_FILE}: {e}")
        return None


def collect_recordings():
    """recordings.json plus anything new from the website table (until the
    cutover) and the YouTube channel. New links are saved back to
    recordings.json. Returns the full list, newest first."""
    saved = load_saved_recordings()
    if saved is None:
        # The file exists but could not be read. Publish what the live
        # sources give this run and leave the file alone for Luke to fix.
        live = (fetch_website_recordings() if READ_WEBSITE_RECORDINGS else []) + fetch_youtube_recordings()
        live.sort(key=lambda x: x["date"], reverse=True)
        return live

    merged = list(saved)
    have = {(_video_id(r["url"]) or r["url"], r["date"]) for r in merged}
    known_ids = {k[0] for k in have}
    added = []

    if READ_WEBSITE_RECORDINGS:
        # The website lists the same video under each meeting it covers
        # (e.g. an annual meeting and a regular meeting on one recording),
        # so new website rows are matched on video and date together.
        for r in fetch_website_recordings():
            key = (_video_id(r["url"]) or r["url"], r["date"])
            if key not in have:
                have.add(key)
                known_ids.add(key[0])
                merged.append(r)
                added.append(r)

    # A channel video is new only if its video is not listed at all yet.
    for r in fetch_youtube_recordings():
        vid = _video_id(r["url"])
        if vid in known_ids:
            continue
        known_ids.add(vid)
        merged.append(r)
        added.append(r)

    merged.sort(key=lambda x: (x["date"], x.get("title", "")), reverse=True)
    for r in added:
        print(f"  New recording: {r['date']} {r['body']}: {r['title']} ({r['url']})")
    if added or not os.path.exists(RECORDINGS_FILE):
        write_github_file(RECORDINGS_FILE, json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return merged


def _fetch_ical_events():
    """Fetch and parse all events from the WordPress iCal feed.
    Returns a list of dicts with summary, dtstart_raw, location."""
    try:
        r = requests.get(ICAL_URL, timeout=10,
            headers={"User-Agent": "Winchester-Sync/1.0"})
        r.raise_for_status()
    except Exception as e:
        print(f"  Warning: could not fetch iCal feed: {e}")
        return []

    events = []
    current = {}
    in_event = False

    for line in r.text.splitlines():
        line = line.strip()
        if line == "BEGIN:VEVENT":
            in_event = True
            current = {}
        elif line == "END:VEVENT":
            if current:
                events.append(current)
            in_event = False
            current = {}
        elif in_event:
            if line.startswith("SUMMARY:"):
                current["summary"] = line[8:].strip()
            elif line.startswith("DTSTART"):
                current["dtstart_raw"] = line.split(":", 1)[-1].strip()
            elif line.startswith("LOCATION:"):
                current["location"] = line[9:].strip()

    return events


def _fetch_mailbox_events(token, mailbox, now=None, get=None):
    """Meeting events from one mailbox's Outlook calendar (Graph calendarView,
    times in Central, the same shape _fetch_ical_events returns). Returns
    None when the calendar can't be read, so the caller can fall back."""
    get = get or requests.get
    now = now or datetime.now(CENTRAL)
    start = (now - timedelta(days=1)).strftime("%Y-%m-%dT00:00:00")
    end = (now + timedelta(days=MAILBOX_DAYS_AHEAD)).strftime("%Y-%m-%dT00:00:00")
    url = (f"https://graph.microsoft.com/v1.0/users/{urllib.parse.quote(mailbox)}/calendarView"
           f"?startDateTime={start}&endDateTime={end}&$top=200"
           "&$select=subject,start,isAllDay,location,isCancelled,sensitivity")
    headers = {"Authorization": f"Bearer {token}",
               "Prefer": 'outlook.timezone="America/Chicago"'}
    events, seen, skipped = [], 0, 0
    while url:
        try:
            r = get(url, headers=headers, timeout=30)
        except Exception as e:
            print(f"  Warning: could not read the {mailbox} calendar ({type(e).__name__}).")
            return None
        if r.status_code != 200:
            why = {401: "sign-in refused", 403: "the app isn't allowed to read it yet (Calendars.Read)",
                   404: "no such mailbox yet"}.get(r.status_code, f"error {r.status_code}")
            print(f"  Warning: could not read the {mailbox} calendar: {why}.")
            return None
        body = r.json()
        for ev in body.get("value", []):
            seen += 1
            subject = (ev.get("subject") or "").strip()
            low = subject.lower()
            if (ev.get("isCancelled") or (ev.get("sensitivity") or "normal").lower() != "normal"
                    or "[test]" in low or not any(w in low for w in MAILBOX_MEETING_WORDS)):
                skipped += 1
                continue
            raw = ((ev.get("start") or {}).get("dateTime") or "")[:19]
            if len(raw) < 16:
                skipped += 1
                continue
            day = raw[:10].replace("-", "")
            dtstart = day if ev.get("isAllDay") else day + "T" + raw[11:19].replace(":", "")
            place = ((ev.get("location") or {}).get("displayName") or "").strip()
            if "teams" in place.lower():
                place = ""          # Teams-only: shown at Winchester Town Hall
            events.append({"summary": subject, "dtstart_raw": dtstart, "location": place,
                           "from_mailbox": True})
        url = body.get("@odata.nextLink")
    print(f"  Read the {mailbox} calendar: {len(events)} meeting event(s) used, {skipped} other event(s) left out.")
    return events


def _log_title(title, ev):
    """An event's title for the public log; a mailbox event's title stays out."""
    return "a meeting on the Outlook calendar" if ev.get("from_mailbox") else title


def fetch_meeting_events(token):
    """Calendar events for meeting times and places: the mailbox named in
    MEETING_CALENDAR when set and readable, else the website's calendar."""
    if MEETING_CALENDAR:
        print(f"Fetching meeting calendar ({MEETING_CALENDAR})...")
        events = _fetch_mailbox_events(token, MEETING_CALENDAR)
        if events is not None:
            _meeting_events.update(from_mailbox=True, events=events)
            return events
        print("  Using the website's Events Calendar instead.")
    print("Fetching Events Calendar...")
    return _fetch_ical_events()


def _posted_agenda(doc):
    """Same rule as the window sign: a posted file whose name starts with Agenda, not a draft."""
    return str(doc.get("filename", "")).lower().startswith("agenda") and not doc.get("draft")


def _walk_docs(lib):
    for d in lib.get("documents", []) or []:
        yield d
    for sub in lib.get("subfolders", []) or []:
        yield from _walk_docs(sub)


def calendar_only_meetings(events, data, today=None):
    """Meetings on the Outlook calendar in the next CALENDAR_ONLY_DAYS days with
    no posted agenda yet: [{title, date, time, location}], soonest first.
    A Town Board event counts as posted when a Town Board meeting that day has
    an agenda; another body's when that body's library has an agenda dated that
    day (any body's agenda that day if no library name matches)."""
    today = today or today_central()
    last = (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=CALENDAR_ONLY_DAYS)).strftime("%Y-%m-%d")
    board_days = {m.get("date") for m in data.get("meetings", [])
                  if any(_posted_agenda(d) for d in m.get("documents") or [])}
    body_days, any_days = {}, set(board_days)
    site = (data.get("sites") or {}).get("boardsCommissions") or {}
    for lib in site.get("libraries", []) or []:
        name = str(lib.get("name") or "").lower()
        for d in _walk_docs(lib):
            if _posted_agenda(d) and d.get("date"):
                body_days.setdefault(name, set()).add(d["date"])
                any_days.add(d["date"])
    out, seen = [], set()
    for ev in events or []:
        dt = _parse_event_dt(ev.get("dtstart_raw", ""))
        if not dt:
            continue
        r = _event_to_result(dt, ev)
        if not (today <= r["date"] <= last):
            continue
        low = r["title"].lower()
        if "town board" in low:
            posted = r["date"] in board_days
        else:
            libs = [n for n in body_days if any(w in low and w in n for w in MAILBOX_MEETING_WORDS)]
            posted = any(r["date"] in body_days[n] for n in libs) if libs else r["date"] in any_days
        key = (r["title"].lower(), r["date"], r["time"])
        if posted or key in seen:
            continue
        seen.add(key)
        out.append({"title": r["title"], "date": r["date"], "time": r["time"], "location": r["location"]})
    out.sort(key=lambda m: (m["date"], _time_minutes(m["time"])))
    return out[:CALENDAR_ONLY_MAX]


def _parse_event_dt(raw):
    """Parse an iCal DTSTART value into a datetime. Returns None on failure."""
    try:
        if "T" in raw:
            raw_clean = re.sub(r"[:-]", "", raw.replace("Z", ""))
            dt = datetime.strptime(raw_clean[:15], "%Y%m%dT%H%M%S")
            if raw.strip().endswith("Z"):
                # A UTC time: show it in Winchester's time, so a 6 PM
                # meeting doesn't read as midnight on the next day.
                return dt.replace(tzinfo=timezone.utc).astimezone(CENTRAL)
            return dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.strptime(raw[:8], "%Y%m%d")
            return dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _event_to_result(dt, ev):
    """Convert a parsed event into a result dict with title, date, time, location."""
    raw_location = ev.get("location", "") or ""
    location = raw_location.split("\\,")[0].split(",")[0].strip()
    if not location:
        location = "Winchester Town Hall"
    if dt.hour or dt.minute:
        time_str = dt.strftime("%-I:%M %p")
    else:
        time_str = "6:00 PM"
    return {
        "from_mailbox": bool(ev.get("from_mailbox")),
        "title":    ev.get("summary", ""),
        "date":     dt.strftime("%Y-%m-%d"),
        "time":     time_str,
        "location": location,
    }


def get_next_meeting_from_ical(ical_events=None, match_date=None):
    """Find the next meeting from the iCal feed.

    Strategy:
    1. Try keyword match (MEETING_KEYWORDS) — finds standard regular/special meetings.
    2. If that fails and match_date is provided, find any event on that date.
    This handles non-standard meetings like budget meetings that aren't named
    with the standard keywords but are still in the Events Calendar."""
    if ical_events is None:
        ical_events = _fetch_ical_events()

    now = datetime.now(timezone.utc)

    # Pass 1: keyword match (standard meeting names)
    candidates = []
    for ev in ical_events:
        summary = ev.get("summary", "")
        if not any(kw in summary.lower() for kw in MEETING_KEYWORDS):
            continue
        dt = _parse_event_dt(ev.get("dtstart_raw", ""))
        if dt and dt >= now:
            candidates.append((dt, ev))

    if candidates:
        candidates.sort(key=lambda x: x[0])
        dt, ev = candidates[0]
        return _event_to_result(dt, ev)

    # Pass 2: date match (any event on the meeting date from SharePoint)
    if match_date:
        for ev in ical_events:
            dt = _parse_event_dt(ev.get("dtstart_raw", ""))
            if dt and dt.strftime("%Y-%m-%d") == match_date:
                print(f"  Found calendar event by date match: {_log_title(ev.get('summary', ''), ev)}")
                return _event_to_result(dt, ev)

    print("  Warning: no matching town board meetings found in iCal feed.")
    return None


def _dash_to_space(s):
    """Replace a hyphen used as a filename-safe stand-in for a space (e.g.
    "Fee-Schedule" -> "Fee Schedule") but leave a hyphen that already has
    spaces on both sides (e.g. "Guidelines - DOR") alone — that one is a
    real word-separator, and blindly stripping it just glues two clauses
    together with no visible break."""
    return re.sub(r"(?<!\s)-(?!\s)", " ", s)


def clean_name(s):
    s = re.sub(r"_\d{8}$", "", s)
    s = re.sub(r"_\d{6}$", "", s)
    s = _dash_to_space(s).replace("_", " ").strip()
    s = re.sub(r"(\d{4}) (\d{2})\b", r"\1-\2", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


# Abbreviations that show up often enough in filenames to be worth spelling
# out on the public portal, confirmed with Luke on 2026-09-20. Deliberately
# NOT included: WMRS, PR, PRB, YTD — no confirmed full form (PRB/PR are
# record-series codes, not spelled-out phrases), so they're left as-is
# rather than guessed at.
ABBREVIATION_EXPANSIONS = {
    "AB": "Associated Bank",
    "MM": "Money Market",
    "CC": "Credit Card",
    "USB": "US Bank",
    "ELAN": "Elan",  # brand name — normalizes casing, doesn't spell out further
    "GRS": "General Records Schedule",
    "UCA": "Uniform Chart of Accounts",
    "DOR": "Department of Revenue",
    "STBM": "Special Town Board Meeting",
    "BOR": "Board of Review",
    "ROW": "Right-of-Way",
    "DW": "Driveway",
    "ATV": "All-Terrain Vehicle",
    "UTV": "Utility Terrain Vehicle",
    "PC": "Planning Commission",
    "MW": "Manitowish Waters",
    "TOW": "Town of Winchester",
}
_ABBREV_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in ABBREVIATION_EXPANSIONS) + r")\b"
)


def _expand_abbreviations(label):
    """Spell out known abbreviations wherever they show up as a whole word
    in a finished label — including ones embedded inside a longer
    auto-generated label (e.g. "...BOR Alternate Appointment..." inside an
    ordinance title), not just ones a specific regex already targets."""
    return _ABBREV_PATTERN.sub(lambda m: ABBREVIATION_EXPANSIONS[m.group(0)], label)


def infer_label(filename):
    label = _infer_label_raw(filename)
    # Collapse any double/triple spaces left behind when a separator
    # character (e.g. " - ") is replaced with a single space, or when a
    # "Copy" suffix is stripped out from between two other tokens.
    label = re.sub(r"\s{2,}", " ", label).strip()
    label = _expand_abbreviations(label)
    return label


def _infer_label_raw(filename):
    name = filename
    # Anything not on this list leaks its extension straight into the label
    # (e.g. a .csv statement or an .mp4 meeting recording used to show up as
    # "Statement Elan CC YTD2026.csv" / "video1984926649.mp4"). Cover the
    # other file types that actually show up in these libraries.
    for ext in [".pdf", ".docx", ".xlsx", ".doc", ".xls", ".pptx",
                ".csv", ".mp4", ".mov", ".mp3", ".wav", ".m4a",
                ".png", ".jpg", ".jpeg", ".heic", ".txt"]:
        if name.lower().endswith(ext):
            name = name[:-len(ext)]
            break

    # A "SUPERSEDED-" prefix marks a document that's been replaced by a
    # newer one but kept on file for the record — strip it before matching
    # so the rest of the filename still parses normally, then flag it back
    # on at the end so it doesn't just look identical to the live document.
    is_superseded = False
    m = re.match(r"SUPERSEDED[-_]+(.+)$", name, re.IGNORECASE)
    if m:
        is_superseded = True
        name = m.group(1)

    # Strip a Windows-style "Copy" suffix left over from someone saving a
    # duplicate file (e.g. "...20260914 Copy.pdf", "...report - Copy.pdf",
    # "...report_Copy (2).pdf"). Requires a separator before "Copy" so real
    # words that merely end in "copy" aren't touched.
    name = re.sub(r"[\s_-]+\(?[Cc]opy\)?(?:\s*\(\d+\))?$", "", name).strip()

    label = _infer_label_core(name)
    return f"{label} (Superseded)" if is_superseded else label


def _infer_label_core(name):
    if re.search(r"NEMSD.{0,5}[Ii]ntermunicipal", name):
        return "NEMSD Intermunicipal Agreement - Current Signed Agreement"

    # A same-day second agenda is sometimes numbered (e.g. "Agenda_STBM-1_...",
    # "Agenda_STBM-2_...") — without this, the number is all that's left after
    # the type code, so it fell through to the generic fallback and showed the
    # raw code ("STBM 1 Agenda") instead of the spelled-out meeting type.
    m = re.match(r"Agenda_(RTBM|STBM|TBSM|BOR)(?:-(\d+))?_\d{8}", name)
    if m:
        type_map = {"RTBM": "Regular Meeting Agenda", "STBM": "Special Meeting Agenda",
                    "TBSM": "Special Meeting Agenda", "BOR": "Board of Review Agenda"}
        label = type_map[m.group(1)]
        return f"{label} (Part {m.group(2)})" if m.group(2) else label

    m = re.match(r"Agenda_\d{8}", name)
    if m:
        return "Agenda"

    # Agenda with descriptive slug: Agenda_Some-Description_YYYYMMDD
    # e.g. Agenda_2027-Initial-Budget-Meeting_20260805 -> "2027 Initial Budget Meeting Agenda"
    m = re.match(r"Agenda_(.+?)_(\d{8})$", name)
    if m:
        slug = m.group(1).replace("-", " ").replace("_", " ").strip()
        return f"{slug} Agenda"

    # Minutes for a standard-format meeting: include the meeting date so
    # multiple prior meetings' minutes don't all collapse to plain "Minutes".
    m = re.match(r"Minutes_(BOR_)?(\d{8})(_DRAFT)?", name)
    if m:
        is_bor = bool(m.group(1))
        is_draft = bool(m.group(3))
        try:
            date_str = datetime.strptime(m.group(2), "%Y%m%d").strftime("%B %-d, %Y")
        except ValueError:
            date_str = None
        base = "Board of Review Minutes" if is_bor else "Minutes"
        label = f"{base} (Draft)" if is_draft else base
        return f"{label} - {date_str}" if date_str else label

    # Same-day numbered meetings ("Minutes_STBM-1_...", "Minutes_STBM-2_...")
    # get "(Part N)" to match the numbered agenda labels above; without the
    # optional "-N" they fell through to the generic fallback.
    m = re.match(r"Minutes_(?:RTBM|STBM|TBSM)(?:-(\d+))?_(\d{8})(_DRAFT)?", name)
    if m:
        part = m.group(1)
        is_draft = bool(m.group(3))
        try:
            date_str = datetime.strptime(m.group(2), "%Y%m%d").strftime("%B %-d, %Y")
        except ValueError:
            date_str = None
        label = "Minutes (Draft)" if is_draft else "Minutes"
        if date_str:
            label = f"{label} - {date_str}"
        return f"{label} (Part {part})" if part else label

    m = re.match(r"Report_Clerk_\d{8}", name)
    if m:
        return "Clerk's Report"

    m = re.match(r"Clerks?_Report_\d{8}", name, re.IGNORECASE)
    if m:
        return "Clerk's Report"

    # Clerk's Report using the month-only (YYYYMM) date format — previously
    # missed this specific rule and fell through to the generic "Report_X_"
    # pattern below, which dropped the apostrophe ("Clerk Report").
    m = re.match(r"Report_Clerk_\d{6}$", name)
    if m:
        return "Clerk's Report"

    m = re.match(r"Report_Treasurer_\d{6}", name)
    if m:
        return "Treasurer's Report"

    m = re.match(r"Report_NEMSD_\d{6}", name)
    if m:
        return "NEMSD Report"

    m = re.match(r"Report_Pedalers_\d{6}", name)
    if m:
        return "Pedalers Report"

    m = re.match(r"(?:Report_)?Disbursements_(\d{6})$", name)
    if m:
        dt = datetime.strptime(m.group(1), "%Y%m")
        return f"{dt.strftime('%B')} Disbursements"

    m = re.match(r"Report_(.+?)_\d{6}$", name)
    if m:
        return f"{m.group(1).replace('-', ' ').replace('_', ' ')} Report"

    m = re.match(r"Report_(.+?)_\d{8}$", name)
    if m:
        return f"{m.group(1).replace('-', ' ').replace('_', ' ')} Report"

    # Policy/Resolution/Ordinance numbers: accept both "2026-01" and
    # "2026_01" separators (both show up in practice) so filenames that use
    # underscores throughout don't fall through to the unstructured fallback.
    m = re.match(r"Policy_(\d{4})[-_](\d{2})_(.+)", name)
    if m:
        return f"{m.group(1)}-{m.group(2)} {clean_name(m.group(3))} Policy"

    m = re.match(r"Resolution_(\d{4})[-_](\d{2})_(.+)", name)
    if m:
        return f"{m.group(1)}-{m.group(2)} {clean_name(m.group(3))} Resolution"

    m = re.match(r"Ordinance_(\d{4})[-_](\d{2})_(.+)", name)
    if m:
        return f"{m.group(1)}-{m.group(2)} {clean_name(m.group(3))} Ordinance"

    m = re.match(r"Permit_(.+?)(?:_\d{8})?$", name)
    if m:
        return f"{m.group(1).replace('-', ' ').replace('_', ' ').strip()} Permit"

    # Number may carry a lowercase suffix (e.g. "EL-128up"), and the trailing
    # date isn't always a clean 8 digits (a stray extra digit from a typo'd
    # filename shouldn't make the whole pattern fail to match) — so accept
    # any trailing run of digits, not exactly 8.
    m = re.match(r"Form_([A-Za-z0-9\-]+)_(.+?)(?:_\d+)?$", name)
    if m:
        num = m.group(1).replace("-", " ")
        desc = m.group(2).replace("-", " ").replace("_", " ").strip()
        return f"{desc} Form {num}"

    m = re.match(r"Notice_(.+?)_\d{6,8}$", name)
    if m:
        desc = m.group(1).replace("-", " ").replace("_", " ").strip()
        return f"{desc} Notice"

    m = re.match(r"Memo_(.+?)_\d{6,8}$", name)
    if m:
        desc = m.group(1).replace("-", " ").replace("_", " ").strip()
        return f"{desc} Memo"

    m = re.match(r"Handbook_(.+?)(?:_\d{8})?$", name)
    if m:
        rest = re.sub(r"^TOW-?", "", m.group(1))
        rest = rest.replace("-", " ").replace("_", " ").strip()
        has_date = bool(re.search(r"_\d{8}$", name))
        return f"{rest} Handbook" + (" (revised)" if has_date else "")

    m = re.match(r"Comm_(.+?)_\d{6,8}$", name)
    if m:
        desc = m.group(1).replace("-", " ").replace("_", " ").strip()
        return f"{desc} Communication"

    # Nothing matched a specific pattern — fall back to a generic cleanup.
    # Strip a trailing date first (mirrors clean_name()) so a plain filename
    # like "Fee-Schedule_20260717.pdf" reads as "Fee Schedule" instead of
    # dragging the raw date digits into the label.
    fallback = re.sub(r"_\d{8}$", "", name)
    fallback = re.sub(r"_\d{6}$", "", fallback)
    return _dash_to_space(fallback).replace("_", " ").strip()


def _valid_ymd(y, mo, d):
    try:
        yy, mm, dd = int(y), int(mo), int(d)
    except ValueError:
        return False
    # Anchor the year to a plausible range so a random digit run — a phone
    # photo's timestamp filename, a typo that inserts or drops a digit —
    # doesn't get accepted as a real date just because it happens to be the
    # right length.
    return 2000 <= yy <= 2099 and 1 <= mm <= 12 and 1 <= dd <= 31


def parse_date(filename):
    # Try every non-overlapping 8-digit run in the filename (not just the
    # first) and take the first one that's a plausible calendar date. A
    # filename with a typo'd extra digit (e.g. "...200260724.pdf", meant to
    # be "...20260724.pdf") used to have its first 8 digits blindly accepted
    # as YYYYMMDD, producing nonsense like "2002-60-72"; now it's rejected
    # and the caller falls back to the file's actual SharePoint date instead.
    #
    # When a name holds more than one valid date, the LAST one wins: files
    # end with their date stamp (..._YYYYMMDD.pdf), and an earlier date is
    # part of the description, e.g. the expiration in
    # "Contract_ToW-Republic-Services-Exp-20271231_20230101.pdf" -> 2023-01-01.
    # (Taking the first one dated that contract 2027-12-31, which put it at
    # the top of the homepage's Most recent documents.)
    found = None
    for m in re.finditer(r"(\d{8})", filename):
        d = m.group(1)
        if _valid_ymd(d[:4], d[4:6], d[6:]):
            found = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    if found:
        return found
    # Try YYMMDD format (e.g. 260715 = 2026-07-15)
    m = re.search(r"_(\d{6})(?:\.|$)", filename)
    if m:
        d = m.group(1)
        yy, mm, dd = d[:2], d[2:4], d[4:6]
        if _valid_ymd(f"20{yy}", mm, dd):
            return f"20{yy}-{mm}-{dd}"
    return None


def extract_meeting_slug(filename):
    """Extract a descriptive meeting title from a non-standard filename.
    e.g. Agenda_2027-Initial-Budget-Meeting_20260805.pdf -> '2027 Initial Budget Meeting'
    Returns None if the filename matches standard RTBM/STBM/TBSM patterns."""
    name = filename
    for ext in [".pdf", ".docx", ".xlsx", ".doc", ".xls", ".pptx"]:
        if name.lower().endswith(ext):
            name = name[:-len(ext)]
            break
    if not name.startswith("Agenda_"):
        return None
    if re.match(r"Agenda_(RTBM|STBM|TBSM|BOR)_", name):
        return None
    if re.match(r"Agenda_\d{8}$", name):
        return None
    slug = re.sub(r"^Agenda_", "", name)
    slug = re.sub(r"_?\d{8}$", "", slug)
    slug = re.sub(r"_?DRAFT$", "", slug, flags=re.IGNORECASE)
    slug = slug.replace("_", " ").replace("-", " ").strip()
    return slug if slug else None


def is_template(filename):
    """True for blank template files (e.g. Template_Agenda_RTBM_20261007.docx).
    Their 8-digit stamp is the template's version date, not a meeting date,
    so they must never set the next meeting's date/title or be published."""
    return "template" in (filename or "").lower()


# ── Which date is the next meeting? ────────────────────────────────────────
# In this order:
#   1. An agenda posted at the top level of Next Meeting (final or DRAFT).
#   2. An agenda still being worked on in Next Meeting/Internal Only
#      (e.g. Agenda_RTBM_20261214_DRAFT.docx). Only its date and meeting type
#      are used; the file itself is never published.
#   3. No agenda yet: the Town Board's regular schedule, the 2nd Monday of the
#      month (the next month's once this month's regular meeting was held).
# Only agendas count. Minutes, ordinances and other dated files never set the
# date, and neither does an agenda whose date has passed.
CENTRAL = ZoneInfo("America/Chicago")


def today_central():
    """Today's date in Winchester (GitHub's computers run on UTC), YYYY-MM-DD."""
    return datetime.now(CENTRAL).strftime("%Y-%m-%d")


def second_monday(year, month):
    first = date(year, month, 1)
    return date(year, month, 8 + (7 - first.weekday()) % 7)


def next_regular_date(today, held_dates=()):
    """The next 2nd Monday, today included, skipping any month whose regular
    meeting was already held (held_dates: YYYY-MM-DD)."""
    held_months = {d[:7] for d in held_dates if d}
    year, month = int(today[:4]), int(today[5:7])
    while True:
        d = second_monday(year, month).isoformat()
        if d >= today and d[:7] not in held_months:
            return d
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def agenda_date(filename):
    """The meeting date in an agenda's filename, or None if it has no real date."""
    d = parse_date(filename or "")
    try:
        datetime.strptime(d or "", "%Y-%m-%d")
        return d
    except ValueError:
        return None


def collect_unposted_agendas(token, drive_id):
    """Agenda filenames in Next Meeting's subfolders, plus draft agendas at
    its top level (never published): [(rank, filename)].
    Internal Only and top-level drafts come first (rank 0). In the public
    subfolders (rank 1) only Town Board codes count, since another board's
    agenda can be in the packet.
    Used only for the meeting's date and type, never for publishing."""
    found = []
    try:
        children = list_children(token, drive_id, NEXT_MEETING_PATH)
    except Exception as e:
        print(f"  Warning: could not list Next Meeting folder: {e}")
        return found
    for item in children:
        if "folder" not in item:
            # A draft agenda at the top level of Next Meeting isn't published
            # (only minutes drafts are), but it still sets the date and type,
            # as it did when it was posted.
            fn = item["name"]
            if _is_agenda_filename(fn) and is_unpublished_draft(fn):
                found.append((0, fn))
            continue
        internal = is_internal(item["name"])
        try:
            files = list_children(token, drive_id, f"{NEXT_MEETING_PATH}/{item['name']}")
        except Exception as e:
            print(f"  Warning: could not list {item['name']}: {e}")
            continue
        for f in files:
            fn = f["name"]
            if "folder" in f or not _is_agenda_filename(fn):
                continue
            if internal or _key_code(_agenda_key(fn)):
                found.append((0 if internal else 1, fn))
    return found


def pick_unposted_agenda(unposted, today, done_ids=()):
    """The soonest agenda dated today or later whose meeting isn't already in
    Previous Meetings, or None."""
    options = []
    for rank, fn in unposted:
        d = agenda_date(fn)
        if d and d >= today and _identity_for_key(_agenda_key(fn), d)[0] not in done_ids:
            options.append((rank, d, fn))
    return min(options)[2] if options else None


def newest_first(docs):
    """Sort documents newest first by their date. On the same date: agenda,
    then minutes, then everything else alphabetically. Undated files last."""
    def rank(d):
        l = (d.get("label") or d.get("filename") or "").lower()
        if "agenda" in l: return 0
        if "minutes" in l: return 1
        return 2
    docs.sort(key=lambda d: ((d.get("label") or "").lower()))
    docs.sort(key=rank)
    docs.sort(key=lambda d: d.get("date") or "", reverse=True)
    return docs


def scan_folder(token, drive_id, folder_path):
    """Scan a meeting folder for documents and subfolders.
    Returns (docs, subfolders) where subfolders is a list of
    {"name": ..., "url": ..., "documents": [...]} dicts.
    Skips any subfolder named 'Internal Only'."""
    try:
        children = list_children(token, drive_id, folder_path)
    except Exception as e:
        print(f"  Warning: could not read {folder_path}: {e}")
        return [], []

    docs = []
    subfolders = []
    folder_url = None
    folder_url_fetched = False

    for item in children:
        name = item["name"]

        if "folder" in item:
            if is_internal(name):
                continue
            sub_path = f"{folder_path}/{name}"
            print(f"    Scanning subfolder: {name}...")
            sub_docs, sub_groups = scan_subfolder(token, drive_id, sub_path, include_nested=True)
            if sub_docs:
                sub_folder_url = make_folder_link(token, drive_id, sub_path)
                subfolder_entry = {
                    "name": name,
                    "documents": sub_docs,
                }
                if sub_folder_url:
                    subfolder_entry["url"] = sub_folder_url
                if sub_groups:
                    subfolder_entry["groups"] = sub_groups
                subfolders.append(subfolder_entry)
            continue

        if is_template(name):
            print(f"    Skipping template file: {name}")
            continue

        if is_unpublished_draft(name):
            print(f"    Skipping draft (only minutes drafts are published): {name}")
            continue

        try:
            link = make_link(token, drive_id, item["id"])
        except Exception as e:
            print(f"  Warning: skipping {name}: {e}")
            continue

        if not folder_url_fetched:
            folder_url = make_folder_link(token, drive_id, folder_path)
            folder_url_fetched = True

        date = parse_date(name) or item.get("lastModifiedDateTime", "")[:10]
        posted = item.get("createdDateTime", item.get("lastModifiedDateTime", ""))[:10]
        doc = {"label": infer_label(name), "filename": name, "url": link, "date": date, "posted": posted}
        if "DRAFT" in name.upper():
            doc["draft"] = True
        if folder_url:
            doc["folderUrl"] = folder_url
        search_index.register(doc, drive_id, item)
        docs.append(doc)

    newest_first(docs)
    return docs, subfolders


def scan_subfolder(token, drive_id, folder_path, include_nested=False):
    """Scan a subfolder inside a meeting folder.

    With include_nested=False: returns a list of document dicts for the
    files directly in the folder (nested folders are ignored).

    With include_nested=True: returns (docs, groups). Files one folder
    deeper (e.g. "Financial/October Regular Meeting - Financial Documents")
    are published too. They are added to the same flat `docs` list, each
    tagged with "group": <inner folder name>, so every page that counts or
    searches a meeting's documents keeps working unchanged. `groups` lists
    the inner folders that had files, in SharePoint order, as
    {"name": ..., "url": ...}, so the meeting pages can show them as labeled
    sub-groups. Only one extra level is read, and "Internal Only" folders
    are always skipped."""
    try:
        children = list_children(token, drive_id, folder_path)
    except Exception as e:
        print(f"    Warning: could not read subfolder {folder_path}: {e}")
        return ([], []) if include_nested else []

    docs = []
    groups = []
    for item in children:
        name = item["name"]
        if "folder" in item:
            if not include_nested or is_internal(name):
                continue
            inner_path = f"{folder_path}/{name}"
            print(f"      Scanning inner folder: {name}...")
            inner_docs = scan_subfolder(token, drive_id, inner_path)
            if inner_docs:
                for d in inner_docs:
                    d["group"] = name
                docs.extend(inner_docs)
                group = {"name": name}
                inner_url = make_folder_link(token, drive_id, inner_path)
                if inner_url:
                    group["url"] = inner_url
                groups.append(group)
            continue

        if is_unpublished_draft(name):
            print(f"      Skipping draft (only minutes drafts are published): {name}")
            continue

        try:
            link = make_link(token, drive_id, item["id"])
        except Exception as e:
            print(f"    Warning: skipping {name}: {e}")
            continue

        date = parse_date(name) or item.get("lastModifiedDateTime", "")[:10]
        posted = item.get("createdDateTime", item.get("lastModifiedDateTime", ""))[:10]
        doc = {"label": infer_label(name), "filename": name, "url": link, "date": date, "posted": posted}
        if "DRAFT" in name.upper():
            doc["draft"] = True
        search_index.register(doc, drive_id, item)
        docs.append(doc)

    newest_first(docs)
    return (docs, groups) if include_nested else docs


def scan_library(token, drive_id, folder_path=None, folder_label=None, depth=0, max_depth=None):
    """Recursively scan a document library (not meeting-folder-shaped).
    Skips any folder named SKIP_FOLDER_NAME at any depth. Recurses into
    other subfolders up to MAX_SCAN_DEPTH levels below the library root.
    Each doc gets a folderUrl pointing at its own parent folder (fetched
    once per folder, not once per file)."""
    try:
        items = list_children(token, drive_id, folder_path) if folder_path else list_root(token, drive_id)
    except Exception as e:
        print(f"  Warning: could not read {folder_path or '(root)'}: {e}")
        return []

    docs = []
    folder_url = None
    folder_url_fetched = False

    for item in items:
        name = item["name"]

        if "folder" in item:
            if is_internal(name):
                continue
            limit = MAX_SCAN_DEPTH if max_depth is None else max_depth
            if depth < limit:
                sub_path = f"{folder_path}/{name}" if folder_path else name
                docs.extend(scan_library(token, drive_id, sub_path, name, depth + 1, max_depth))
            continue

        if is_unpublished_draft(name):
            print(f"      Skipping draft (only minutes drafts are published): {name}")
            continue

        try:
            link = make_link(token, drive_id, item["id"])
        except Exception as e:
            print(f"    Warning: skipping {name}: {e}")
            continue

        if not folder_url_fetched:
            folder_url = make_folder_link(token, drive_id, folder_path)
            folder_url_fetched = True

        date = parse_date(name) or item.get("lastModifiedDateTime", "")[:10]
        posted = item.get("createdDateTime", item.get("lastModifiedDateTime", ""))[:10]
        # Flat-site libraries (Governance, Elections, Boards & Commissions)
        # previously got only the plain clean_name() cleanup, so a filename
        # like "Form_EL-128_..." showed up less polished than the same
        # naming convention would in a meeting folder. infer_label() covers
        # the same ground and falls back to the same generic cleanup for
        # anything it doesn't recognize, so this is a strict improvement.
        doc = {"label": infer_label(name), "filename": name, "url": link, "date": date, "posted": posted}
        if folder_label:
            doc["folder"] = folder_label
        if folder_url:
            doc["folderUrl"] = folder_url
        search_index.register(doc, drive_id, item)
        docs.append(doc)

    return docs


def _lib_cfg(lib):
    """Normalize a FLAT_SITES library entry. Plain strings (Governance,
    Elections) keep the original behavior: whole library, MAX_SCAN_DEPTH."""
    if isinstance(lib, str):
        return {"name": lib, "label": lib, "folder": None, "folders": None, "labeled_folders": None, "max_depth": None}
    return {
        "name": lib["name"],
        "label": lib.get("label", lib["name"]),
        "folder": lib.get("folder"),
        "folders": lib.get("folders"),
        "labeled_folders": lib.get("labeled_folders"),
        "max_depth": lib.get("max_depth"),
    }


def build_flat_site_data(token, site_config):
    print(f"Locating site: {site_config['key']} ({site_config['path']})...")
    try:
        site_id = get_site_id(token, site_config["path"])
    except Exception as e:
        print(f"  Warning: could not find site {site_config['path']}: {e}")
        return {"libraries": [{"name": _lib_cfg(lib)["label"], "documents": []} for lib in site_config["libraries"]]}

    libraries_out = []
    for lib in site_config["libraries"]:
        cfg = _lib_cfg(lib)
        lib_name, label = cfg["name"], cfg["label"]
        print(f"  Scanning library: {lib_name}...")
        try:
            drive_id = get_drive_id(token, site_id, lib_name)
        except Exception as e:
            print(f"    Warning: {e}")
            libraries_out.append({"name": label, "documents": []})
            continue
        if cfg["folders"]:
            # Publish only the files directly inside each named folder
            # (e.g. WTLC's "Agendas" and "Minutes"), never their subfolders
            # or the library's other folders (Presentations, Resources,
            # Internal Only).
            docs = []
            for folder in cfg["folders"]:
                docs.extend(scan_library(token, drive_id, folder, None, depth=0, max_depth=0))
        elif cfg["folder"]:
            # Publish only this folder's files. folder_label stays None so the
            # docs read as the library's own documents, not a sub-group.
            # max_depth (if given) lets subfolders inside that folder publish too.
            docs = scan_library(token, drive_id, cfg["folder"], None, depth=0,
                                max_depth=cfg["max_depth"] if cfg["max_depth"] is not None else 0)
        else:
            docs = scan_library(token, drive_id, max_depth=cfg["max_depth"])
        for folder in cfg["labeled_folders"] or []:
            # Tagged with the folder name so pages can tell these apart
            # from the library's agendas and minutes.
            docs.extend(scan_library(token, drive_id, folder, folder, depth=0, max_depth=0))
        newest_first(docs)
        print(f"    Found {len(docs)} document(s).")
        if not docs:
            print(f"    Note: 0 documents published from '{lib_name}'. If it has files, look above for "
                  f"'skipping' warnings (sharing links could not be created for them).")
        libraries_out.append({"name": label, "documents": docs})

    return {"libraries": libraries_out}


def parse_folder_name(name, mtype):
    m = re.search(r"(\d{8})$", name)
    if not m:
        return None
    raw = m.group(1)
    date_str = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    if mtype == "regular":
        return {"id": f"regular-{date_str}",
                "title": f"Regular Town Board Meeting - {dt.strftime('%B %-d, %Y')}",
                "date": date_str}
    else:
        # Folders in Previous Special Meetings are usually STBM_YYYYMMDD, but
        # other meetings live there too (Annual-Town-Meeting_20260421,
        # Board-of-Review_20260928). Name those after their folder so they
        # don't show up as a second "Special Town Board Meeting" with the
        # same id as a real special meeting on that date.
        prefix = name[:m.start()].rstrip("_- ").strip()
        if not prefix or re.fullmatch(r"(?i)(STBM|TBSM)(-\d+)?", prefix):
            return {"id": f"special-{date_str}",
                    "title": f"Special Town Board Meeting - {dt.strftime('%B %-d, %Y')}",
                    "date": date_str}
        words = re.sub(r"[_\-]+", " ", prefix).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-")
        return {"id": f"{slug}-{date_str}",
                "title": f"{words} - {dt.strftime('%B %-d, %Y')}",
                "date": date_str}


# ── Next Meeting folder with more than one agenda ──────────────────────────
# Example (December 2, 2026): Agenda_STBM_20261202.pdf (8:00 AM) and
# Agenda_2027-Budget-Meeting_20261202.pdf (6:00 PM, covering the budget
# hearing, the electors meeting and the special board meeting after it).
# Each posted agenda becomes its own upcoming meeting. Every other file and
# subfolder is placed by, in order:
#   1. its "Meeting" column in SharePoint (STBM, Budget, ...), matched to the
#      agenda with the same Meeting value, or to the agenda's code/name;
#   2. its name: the agenda whose meeting code or name it shares
#      (STBM files with the STBM, Budget files with the budget meeting);
#   3. otherwise the latest meeting of the day.
# A folder goes as a whole, by the folder's own Meeting value or name.

# Words too common to tell two meetings apart when matching files by name.
_MATCH_STOPWORDS = {"agenda", "meeting", "meetings", "special", "regular", "town",
                    "board", "the", "and", "of", "for", "draft", "revised", "final"}
_MEETING_CODES = ("RTBM", "STBM", "TBSM", "BOR")


def _is_agenda_filename(fn):
    return (fn or "").lower().startswith("agenda") and not is_template(fn)


def _agenda_key(fn):
    """The part of an agenda filename that names its meeting:
    Agenda_STBM_20261202.pdf -> 'STBM', Agenda_STBM-2_20261202.pdf -> 'STBM-2',
    Agenda_2027-Budget-Meeting_20261202_DRAFT.pdf -> '2027-Budget-Meeting'."""
    name = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", fn or "")
    name = re.sub(r"^Agenda[_\-\s]*", "", name, flags=re.IGNORECASE)
    name = re.sub(r"[_\-\s]*DRAFT$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"[_\-\s]*\d{8}$", "", name)
    return name.strip("_- ")


def _key_code(key):
    """('STBM', '2') for 'STBM-2', ('STBM', None) for 'STBM', None for a named meeting."""
    m = re.fullmatch(r"(?i)(RTBM|STBM|TBSM|BOR)(?:[-_](\d+))?", key or "")
    return (m.group(1).upper(), m.group(2)) if m else None


def _name_tokens(s):
    return [t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t]


def _match_words(key):
    """Words that tie a file to this meeting: its code (stbm) or the
    distinctive words of its name (budget), never years or common words."""
    code = _key_code(key)
    if code:
        return {code[0].lower()}
    return {t for t in _name_tokens(key)
            if t not in _MATCH_STOPWORDS and not t.isdigit() and len(t) > 2}


def _time_minutes(t):
    """'8:00 AM' -> 480, for putting same-day meetings in order. Unknown -> end of day."""
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([AaPp])", t or "")
    if not m:
        return 24 * 60
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    return h * 60 + int(m.group(2))


def _details_for_agenda(token, drive_id, fn):
    """Time and location read from one agenda PDF in Next Meeting."""
    if not fn.lower().endswith(".pdf"):
        return {}
    try:
        encoded = requests.utils.quote(f"{NEXT_MEETING_PATH}/{fn}")
        item = graph_get(token, f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root:/{encoded}")
        pdf_bytes = download_file(token, drive_id, item["id"])
        return extract_meeting_details_from_pdf(pdf_bytes) if pdf_bytes else {}
    except Exception as e:
        print(f"    Warning: could not parse {fn}: {e}")
        return {}


def _identity_for_key(key, date_str):
    """id, title and type for one agenda's meeting. The id matches what the
    meeting gets once its folder moves to Previous Special/Regular Meetings
    (see parse_folder_name), so links keep working after it is archived:
    STBM -> special-2026-12-02, 2027-Budget-Meeting -> 2027-budget-meeting-2026-12-02."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    pretty = dt.strftime("%B %-d, %Y")
    code = _key_code(key)
    if code and code[0] == "RTBM":
        return f"regular-{date_str}", f"Regular Town Board Meeting - {pretty}", "regular"
    if code and code[0] in ("STBM", "TBSM"):
        part = f" (Part {code[1]})" if code[1] else ""
        mid = f"special-{date_str}" + (f"-{code[1]}" if code[1] else "")
        return mid, f"Special Town Board Meeting{part} - {pretty}", "special"
    if code and code[0] == "BOR":
        return f"board-of-review-{date_str}", f"Board of Review - {pretty}", "special"
    words = re.sub(r"[_\-]+", " ", key).strip()
    if not words:
        return f"special-{date_str}", f"Town Board Meeting - {pretty}", "special"
    slug = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-")
    return f"{slug}-{date_str}", words, "special"


def _assign(name, meetings):
    """Index of the meeting a file or folder belongs with: the one whose
    match words appear most in its name; ties and no match -> the latest."""
    tokens = set(_name_tokens(name))
    best, best_score = len(meetings) - 1, 0
    for i, m in enumerate(meetings):
        score = len(m["_words"] & tokens)
        if score > best_score:
            best, best_score = i, score
    return best


# The "Meeting" choice column on the Town Board library (added 2026-12-01).
# On a day with more than one agenda in Next Meeting, it says which meeting a
# file or folder belongs with. Set it on each agenda too (e.g. STBM, Budget);
# a file whose Meeting value matches an agenda's goes with that agenda's
# meeting. Blank = use the file name rules below. Options are edited in
# SharePoint (column header > Column settings > Edit); nothing here needs
# changing when a choice is added.
MEETING_COLUMN = "Meeting"


def _meeting_values(token, drive_id, folder_path=NEXT_MEETING_PATH):
    """{file or folder name: Meeting value} for the items directly in
    Next Meeting. Any problem reading the column -> {} (name rules only)."""
    try:
        encoded = requests.utils.quote(folder_path)
        url = (f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root:/{encoded}:/children"
               f"?$expand=listItem($expand=fields($select={MEETING_COLUMN}))")
        values = {}
        while url:
            data = graph_get(token, url)
            for it in data.get("value", []):
                v = ((it.get("listItem") or {}).get("fields") or {}).get(MEETING_COLUMN)
                if isinstance(v, str) and v.strip():
                    values[it["name"]] = v.strip()
            url = data.get("@odata.nextLink")
        print(f"    {MEETING_COLUMN} column: {len(values)} item(s) tagged in Next Meeting")
        return values
    except Exception as e:
        print(f"    Note: could not read the {MEETING_COLUMN} column ({e}); using file names only.")
        return {}


def _by_meeting_value(value, meetings):
    """Index of the one meeting a Meeting value points to, else None.
    First the agenda's own Meeting value, then the agenda's code or name
    (so STBM works even if the agenda itself was left blank)."""
    if not value:
        return None
    v = value.strip().lower()
    hits = [i for i, m in enumerate(meetings) if (m.get("_tag") or "").lower() == v]
    if not hits:
        hits = [i for i, m in enumerate(meetings)
                if v == m["_key"].lower() or v in m["_words"]
                or (_key_code(m["_key"]) or ("",))[0].lower() == v]
    return hits[0] if len(hits) == 1 else None


def posted_agenda_groups(next_docs):
    """Agendas posted at the top level of Next Meeting, one group per meeting.
    A draft and a final of one agenda share a group; the same kind of meeting
    on two dates (November's and December's RTBM) is two groups."""
    groups = {}
    for d in next_docs:
        fn = d.get("filename", "")
        when = agenda_date(fn) if _is_agenda_filename(fn) else None
        if not when:
            continue
        key = _agenda_key(fn)
        groups.setdefault((key.lower(), when), {"key": key, "date": when, "agendas": []})["agendas"].append(d)
    return list(groups.values())


def build_split_upcoming(token, drive_id, next_docs, next_subfolders, ical_events,
                         today=None, done_ids=(), following=None):
    """One meeting per posted agenda when Next Meeting holds agendas for two or
    more meetings. Returns None when there are fewer than two, so the folder is
    handled as one meeting. Only published agendas count (nothing in Internal
    Only can create a second public meeting).

    A meeting whose date has passed is listed as a past meeting with its files
    until they are moved to Previous Meetings. `following` is the next meeting
    when its agenda isn't posted yet; it gets only the files whose Meeting
    column points to it."""
    today = today or today_central()
    groups = posted_agenda_groups(next_docs)
    if len(groups) + (1 if following else 0) < 2:
        return None

    print(f"  Next Meeting has {len(groups)} posted agenda(s); listing each as its own meeting.")
    tags = _meeting_values(token, drive_id)
    meetings = []
    used_ids = set()
    for g in groups:
        # Prefer the final agenda over a draft when both are posted.
        g["agendas"].sort(key=lambda d: bool(d.get("draft")))
        date_str = g["date"]
        mid, title, mtype = _identity_for_key(g["key"], date_str)
        is_over = date_str < today or mid in done_ids
        pretty = datetime.strptime(date_str, "%Y-%m-%d").strftime("%B %-d, %Y")
        if is_over and not title.endswith(pretty):
            title = f"{title} - {pretty}"   # same style as Previous Meetings
        base_id, n = mid, 2
        while mid in used_ids:
            mid, n = f"{base_id}-{n}", n + 1
        used_ids.add(mid)

        time_str, location = "", ""
        for a in g["agendas"]:
            details = _details_for_agenda(token, drive_id, a["filename"])
            if details:
                time_str = details.get("time", "")
                location = details.get("location", "")
                print(f"    {a['filename']}: {details}")
                break
        if not time_str:
            ev = get_next_meeting_from_ical(ical_events, match_date=date_str)
            if ev and ev.get("date") == date_str:
                time_str = ev["time"]
                location = location or ev["location"]
        meetings.append({
            "id": mid, "title": title, "type": mtype,
            "status": "complete" if is_over else "upcoming",
            "date": date_str, "time": time_str or "6:00 PM",
            "location": location or "Winchester Town Hall",
            "documents": list(g["agendas"]),
            "_words": _match_words(g["key"]),
            "_key": g["key"],
            "_tag": next((tags[a["filename"]] for a in g["agendas"] if a["filename"] in tags), ""),
        })

    # Soonest first: by date, then by time on the same day.
    meetings.sort(key=lambda m: (m["date"], _time_minutes(m["time"])))

    posted = list(meetings)
    if following:
        meetings.append(following)

    def place(name):
        i = _by_meeting_value(tags.get(name), meetings)
        return meetings[i] if i is not None else posted[_assign(name, posted)]

    agenda_names = {d["filename"] for g in groups for d in g["agendas"]}
    for d in next_docs:
        if d["filename"] not in agenda_names:
            place(d["filename"])["documents"].append(d)
    for sf in next_subfolders or []:
        place(sf.get("name", "")).setdefault("subfolders", []).append(sf)

    for m in meetings:
        for k in ("_words", "_key", "_tag"):
            m.pop(k, None)
        newest_first(m["documents"])
        print(f"    {m['id']}: {m['title']} at {m['time']} - "
              f"{len(m['documents'])} file(s), {len(m.get('subfolders', []))} folder(s)")
    return meetings


def _build_single_upcoming(token, drive_id, next_docs, next_subfolders, agenda_fn, regular_date, ical_events):
    """One upcoming meeting (the usual case: one agenda, or none posted yet).
    Its date and title come from agenda_fn, the agenda chosen by the rules at
    today_central() above, or from the regular schedule when there is none."""
    next_date = regular_date
    next_type = "regular"
    next_time = "6:00 PM"
    next_location = "Winchester Town Hall"

    if agenda_fn:
        next_date = agenda_date(agenda_fn)
    pretty = datetime.strptime(next_date, "%Y-%m-%d").strftime("%B %-d, %Y")
    if not agenda_fn or "RTBM" in agenda_fn:
        next_title = f"Regular Town Board Meeting - {pretty}"
    else:
        next_type = "special"
        if "STBM" in agenda_fn or "TBSM" in agenda_fn:
            next_title = f"Special Town Board Meeting - {pretty}"
        else:
            next_title = extract_meeting_slug(agenda_fn) or f"Town Board Meeting - {pretty}"
    print(f"  Next meeting from {agenda_fn or 'the regular schedule (2nd Monday)'}:")
    print(f"    Date: {next_date}, Title: {next_title}, Type: {next_type}")

    # Resolve time & location: PDF content is most reliable, iCal is fallback.
    print("  Extracting meeting details from agenda PDF...")
    pdf_details = extract_details_from_next_meeting(token, drive_id, next_docs)
    if pdf_details.get("time"):
        next_time = pdf_details["time"]
    if pdf_details.get("location"):
        next_location = pdf_details["location"]

    # If PDF didn't yield time, try iCal: only events on the meeting's own
    # date, and for a regular meeting only a Town Board meeting event.
    if not pdf_details.get("time"):
        same_day = []
        for ev in ical_events or []:
            dt = _parse_event_dt(ev.get("dtstart_raw", ""))
            if not dt or dt.strftime("%Y-%m-%d") != next_date:
                continue
            if next_type == "regular" and not any(k in ev.get("summary", "").lower() for k in MEETING_KEYWORDS):
                continue
            same_day.append(ev)
        ical_event = get_next_meeting_from_ical(same_day, match_date=next_date)
        if ical_event:
            next_time = ical_event["time"]
            if not pdf_details.get("location"):
                next_location = ical_event["location"]
            print(f"  iCal fallback: {_log_title(ical_event['title'], ical_event)} at {ical_event['time']} @ {ical_event['location']}")

    next_meeting = {
        "id": f"{next_type}-{next_date}", "title": next_title,
        "type": next_type, "status": "upcoming", "date": next_date,
        "time": next_time, "location": next_location,
        "documents": next_docs,
    }
    if next_subfolders:
        next_meeting["subfolders"] = next_subfolders
    return next_meeting


def build_next_meeting(token, drive_id, next_docs, next_subfolders, unposted, ical_events, past, today=None):
    """Everything in the Next Meeting folder as a list of meetings. `past` is
    the list of meetings already in Previous Meetings."""
    today = today or today_central()
    done = [m for m in past if m["date"] <= today and (m.get("documents") or m.get("subfolders"))]
    done_ids = {m["id"] for m in done}

    groups = posted_agenda_groups(next_docs)
    over = [g for g in groups
            if g["date"] < today or _identity_for_key(g["key"], g["date"])[0] in done_ids]
    ahead = [g for g in groups if g not in over]

    if len(ahead) > 1 or (ahead and over):
        return build_split_upcoming(token, drive_id, next_docs, next_subfolders, ical_events,
                                    today=today, done_ids=done_ids)
    if ahead:
        return [_build_single_upcoming(token, drive_id, next_docs, next_subfolders,
                                       ahead[0]["agendas"][0]["filename"], None, ical_events)]

    # No agenda posted for a coming meeting: a draft agenda, else the 2nd Monday.
    agenda_fn = pick_unposted_agenda(unposted, today, done_ids)
    held = [m["date"] for m in done if m["type"] == "regular"]
    held += [g["date"] for g in over if (_key_code(g["key"]) or ("",))[0] == "RTBM"]
    regular_date = next_regular_date(today, held)
    if not over:
        return [_build_single_upcoming(token, drive_id, next_docs, next_subfolders,
                                       agenda_fn, regular_date, ical_events)]

    # The last meeting's agenda is still in the folder. Its files stay with it.
    following = _build_single_upcoming(token, drive_id, [], [], agenda_fn, regular_date, ical_events)
    key = _agenda_key(agenda_fn) if agenda_fn else "RTBM"
    following.update({"_key": key, "_words": _match_words(key), "_tag": ""})
    return build_split_upcoming(token, drive_id, next_docs, next_subfolders, ical_events,
                                today=today, done_ids=done_ids, following=following)


def merge_leftovers(entries, past):
    """Entries from Next Meeting, minus any past meeting that also has a folder
    in Previous Meetings (files half moved): its remaining files join that one,
    so a meeting is never listed twice."""
    by_id = {m["id"]: m for m in past}
    keep = []
    for e in entries:
        home = by_id.get(e["id"]) if e["status"] == "complete" else None
        if not home:
            keep.append(e)
            continue
        have = {d["filename"] for d in home["documents"]}
        home["documents"].extend(d for d in e["documents"] if d["filename"] not in have)
        newest_first(home["documents"])
        names = {sf["name"] for sf in home.get("subfolders", [])}
        extra = [sf for sf in e.get("subfolders", []) if sf["name"] not in names]
        if extra:
            home.setdefault("subfolders", []).extend(extra)
    return keep


def build_data(token, drive_id):

    ical_events = fetch_meeting_events(token)

    print("Scanning Next Meeting...")
    next_docs, next_subfolders = scan_folder(token, drive_id, NEXT_MEETING_PATH)

    # Draft agendas (including Internal Only) can set the meeting's date and
    # type. scan_folder never publishes Internal Only.
    unposted = collect_unposted_agendas(token, drive_id)
    print(f"  Found {len(unposted)} agenda(s) not posted yet")

    print("Scanning Previous Regular Meetings...")
    try:
        reg_folders = list_children(token, drive_id, PREV_REGULAR_PATH)
    except Exception as e:
        print(f"  Warning: {e}")
        reg_folders = []
    reg = []
    for item in reg_folders:
        if "folder" not in item:
            continue
        p = parse_folder_name(item["name"], "regular")
        if not p:
            continue
        print(f"  Scanning {item['name']}...")
        docs, subfolders = scan_folder(token, drive_id, f"{PREV_REGULAR_PATH}/{item['name']}")
        entry = {"id": p["id"], "title": p["title"], "type": "regular",
                 "status": "complete", "date": p["date"], "documents": docs}
        if subfolders:
            entry["subfolders"] = subfolders
        reg.append(entry)

    print("Scanning Previous Special Meetings...")
    try:
        spec_folders = list_children(token, drive_id, PREV_SPECIAL_PATH)
    except Exception as e:
        print(f"  Warning: {e}")
        spec_folders = []
    spec = []
    for item in spec_folders:
        if "folder" not in item:
            continue
        p = parse_folder_name(item["name"], "special")
        if not p:
            continue
        print(f"  Scanning {item['name']}...")
        docs, subfolders = scan_folder(token, drive_id, f"{PREV_SPECIAL_PATH}/{item['name']}")
        entry = {"id": p["id"], "title": p["title"], "type": "special",
                 "status": "complete", "date": p["date"], "documents": docs}
        if subfolders:
            entry["subfolders"] = subfolders
        spec.append(entry)
    past = reg + spec
    entries = merge_leftovers(
        build_next_meeting(token, drive_id, next_docs, next_subfolders, unposted, ical_events, past), past)

    # One list, newest first: the upcoming meeting stays on top, then every
    # past meeting (regular and special together) by date.
    upcoming = [m for m in entries if m["status"] == "upcoming"]
    past += [m for m in entries if m["status"] != "upcoming"]
    past.sort(key=lambda x: x.get("date") or "", reverse=True)
    meetings = upcoming + past

    return {"meetings": meetings}


# One GitHubBatch per sync.py run. Every write_github()/write_github_file()
# call below now just QUEUES a file; nothing is pushed until flush_github()
# runs once at the end of main(). This collapses what used to be 5-10+
# separate commits (and 5-10+ GitHub Pages rebuilds) per run into exactly one.
_batch = GitHubBatch(GITHUB_REPO, GH_PAT)


def write_github(data):
    """Queue data.json for the batched commit (previously: an immediate PUT)."""
    content = json.dumps(data, indent=2, ensure_ascii=False)
    _batch.add(GITHUB_FILE, content)
    print("data.json queued for commit.")

def write_github_file(path, content):
    """Queue any file — text (str) or binary (bytes, e.g. a PDF) — for the
       batched commit. Path is repo-relative, e.g. 'permits.json' or
       'public/permits/2026-DW-01.pdf'. Previously: an immediate PUT per call."""
    _batch.add(path, content)
    print(f"{path} queued for commit.")

def flush_github():
    """Push every file queued above in ONE commit. Call exactly once, at the
       very end of main(), after every sync/notify/PDF step has run."""
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    sha = _batch.flush(f"Auto-sync from SharePoint [{ts}]")
    if sha is None:
        print("No files changed this run — nothing committed, no Pages rebuild triggered.")

def main():
    global _links
    started = _now()
    _links = LinkCache(today=today_central(),
                       force_full=os.environ.get("SYNC_FULL_LINKS", "").lower() in ("1", "true", "yes"))
    if _links.full:
        print("Link cache: asking SharePoint for every link this run (first sync of the day, or none remembered).")
    else:
        print(f"Link cache: {len(_links.old)} link(s) remembered from earlier today.")
    print("Authenticating with Microsoft Graph...")
    token = get_token()
    print("Locating SharePoint site and drive...")
    site_id = get_site_id(token)
    drive_id = get_drive_id(token, site_id)
    print("Building data.json from SharePoint...")
    data = build_data(token, drive_id)
    total = sum(len(m["documents"]) for m in data["meetings"])
    sub_total = sum(
        sum(len(sf["documents"]) for sf in m.get("subfolders", []))
        for m in data["meetings"]
    )
    print(f"Found {len(data['meetings'])} meetings, {total} documents + {sub_total} subfolder documents.")
    print(f"  (Town Board done after {_took(started)})")

    print("Scanning additional sites...")
    sites_data = {}
    for site_config in FLAT_SITES:
        sites_data[site_config["key"]] = build_flat_site_data(token, site_config)
    data["sites"] = sites_data

    print("Collecting meeting recordings (recordings.json, YouTube channel"
          + (", website" if READ_WEBSITE_RECORDINGS else "") + ")...")
    data["recordings"] = collect_recordings()
    print(f"Found {len(data['recordings'])} recording(s).")
    sites_total = sum(
        len(lib["documents"])
        for site in sites_data.values()
        for lib in site["libraries"]
    )
    print(f"Found {sites_total} document(s) across {len(FLAT_SITES)} additional site(s).")

    print(f"  (additional sites and recordings done after {_took(started)})")
    print(_links.summary())
    try:
        _links.save()
    except Exception as e:
        print(f"  Link cache: could not save ({e}); the next run asks SharePoint for every link.")

    if _meeting_events["from_mailbox"] or not MEETING_CALENDAR:
        coming = calendar_only_meetings(_meeting_events["events"], data) if MEETING_CALENDAR else []
        write_github_file(CALENDAR_ONLY_FILE, json.dumps({"meetings": coming}, indent=2, ensure_ascii=False) + "\n")
        print(f"Calendar meetings with no agenda posted yet: {len(coming)}.")

    print("Writing to GitHub...")
    write_github(data)
    print("Done.")

    # ── Internal Only sharing check ──
    # Removes any Anyone link that reaches a folder with "Internal Only" in
    # its name and emails Luke if anything was found. Logged and skipped on
    # error so it can never block the sync.
    print("Checking Internal Only folders for public links...")
    try:
        import internal_only_audit
        targets = [(drive_id, "Town Board", "All Town Board Files")]
        for site_config in FLAT_SITES:
            try:
                fs_site_id = get_site_id(token, site_config["path"])
            except Exception as e:
                print(f"  Warning: could not find site {site_config['path']}: {e}")
                continue
            for lib in site_config["libraries"]:
                name = _lib_cfg(lib)["name"]
                try:
                    did = get_drive_id(token, fs_site_id, name)
                    if any(t[0] == did for t in targets):
                        continue   # same library listed twice (Records Archive Taxes/Infrastructure)
                    targets.append((did, f"{site_config['key']}/{name}", None))
                except Exception as e:
                    print(f"  Warning: {e}")
        internal_only_audit.run(token, targets)
    except Exception as e:
        print(f"  Warning: Internal Only check failed: {e}")
    print(f"  (Internal Only check done after {_took(started)})")
    # ── Full-text search index (search-index.json) ──
    # Only re-reads files that changed since the last run. A failure here is
    # logged and skipped so it can never block data.json or the permit sync.
    try:
        search_index.build(token, download_file, write_github_file)
    except Exception as e:
        import traceback
        print(f"Search index build failed: {e}")
        traceback.print_exc()
    print(f"  (search index done after {_took(started)})")
    # ── Website news (news_post.py) ──
    # Word files in Governance > News become posts in the website's News & Announcements,
    # and each new Governance > Notices PDF gets its own post. Skips itself until the
    # WP_USER / WP_APP_PASSWORD secrets exist. A problem here never stops the sync.
    print("Posting website news...")
    try:
        import news_post
        news_post.run(token, data, {
            "get_site_id": get_site_id, "get_drive_id": get_drive_id,
            "list_root": list_root, "download_file": download_file,
        }, write_github_file)
    except Exception as e:
        import traceback
        print(f"  Website news step failed: {e}")
        traceback.print_exc()

    # ── Permits (three-tracker sync) ──
    try:
        import sync_permits
        all_rows = sync_permits.sync_permits(token, write_github_file)
        import permit_notify
        permit_notify.notify_status_changes(token, all_rows, write_github_file)
        # PDF generation — brief delay so permit_number PATCHes propagate before generating
        import time
        time.sleep(3)
        import permit_pdf
        flat_rows = [row for _, rows in all_rows for row in rows]
        permit_pdf.generate_for_rows(flat_rows, token=token, write_github_fn=write_github_file)
    except Exception as e:
        import traceback
        print(f"Permit sync/notify/pdf failed: {e}")
        traceback.print_exc()

    # Single commit / single push / single Pages rebuild for everything queued
    # above (data.json, permits.json, notify state, permit PDFs, PDF state).
    print(f"  (permits done after {_took(started)})")
    flush_github()
    print(f"Sync finished in {_took(started)}.")

if __name__ == "__main__":
    main()
