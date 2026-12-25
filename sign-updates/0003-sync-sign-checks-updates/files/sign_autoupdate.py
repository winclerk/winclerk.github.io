#!/usr/bin/env python3
"""Town of Winchester window sign - automatic updates from GitHub.

Runs on the sign (Raspberry Pi) as root, every 30 minutes (winchester-sign-autoupdate.timer).
Nothing on the Pi is reachable from outside: the Pi only asks GitHub for new updates.

Where updates come from:
    github.com/winclerk/winclerk.github.io, branch main, folder sign-updates/
    Each update is a folder named like 0002-bigger-clock with:
        update.json   {"title": "...", "when": "after_hours"|"anytime", "restart": "none"|"reboot",
                       "timeout_minutes": 20, "hosts": ["winchester-sign-1"] (optional)}
        update.sh     run as root; exit 0 = done, exit 10 = already in place, anything else = failed
        check.sh      optional; run after update.sh, exit 0 = the sign is fine
        any other files the update needs

Only approved updates run: every change to the update's folder must come from a pull request
that was merged into main by an approver (the winclerk account). A change made any other way
(for example by an automated job) means the update is refused and nothing runs.

Safety:
    - Before an update, the sign's program files and its system files are copied aside.
    - After it, the sign is checked (services, the page and everything it loads, config.json,
      the Python files, and the update's own check.sh).
    - If anything fails, every file is put back and the Pi is NOT restarted.
    - An update that needs a restart is checked again after the restart. If the sign isn't
      healthy then, the files are put back and the Pi restarts once more onto the old version.
    - Updates go in order; a failed one stops the ones after it until it is fixed.
    - Updates marked "after_hours" wait until outside office hours (Mon-Fri 8 AM - 5 PM).

Commands:
    winchester-sign-autoupdate --status     what's installed, waiting or failed (no sudo needed)
    sudo winchester-sign-autoupdate --check what it would do now, without changing anything
    sudo winchester-sign-autoupdate --now   look now and install, even during office hours
    sudo winchester-sign-autoupdate --retry 0002-name   try a failed update again

The timer starts this every minute, but it only asks GitHub every 30 minutes, or right away
when the Clerk Hub's Sync sign button was pressed (sign_refresh.py touches
cache/autoupdate-request when it sees the hub's note). A Sync sign press counts as --now.
"""
import argparse
import datetime
import fcntl
import fnmatch
import glob
import grp
import hashlib
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

VERSION = "1.1"
CONFIG_FILE = os.environ.get("SIGN_AU_CONFIG", "/etc/winchester-sign-autoupdate.json")
STATE_DIR = os.environ.get("SIGN_AU_STATE", "/var/lib/winchester-sign-autoupdate")
LOG_FILE = os.environ.get("SIGN_AU_LOG", "/var/log/winchester-sign-autoupdate.log")
API = os.environ.get("SIGN_AU_API", "https://api.github.com")
RAW = os.environ.get("SIGN_AU_RAW", "https://raw.githubusercontent.com")
FAKE = bool(os.environ.get("SIGN_AU_FAKE_SYSTEM"))   # testing only: no systemctl, reboot, chown
LOCK_FILE = os.environ.get("SIGN_AU_LOCK", "/run/winchester-sign-autoupdate.lock")
NAME_RE = re.compile(r"^\d{4}-[a-z0-9][a-z0-9-]{0,60}$")
EXIT_ALREADY = 10

DEFAULTS = {
    "enabled": True,
    "repo": "winclerk/winclerk.github.io",
    "branch": "main",
    "folder": "sign-updates",
    "approvers": ["winclerk"],
    "sign_user": "admin",
    "sign_dir": "",                       # default: <sign_user's home>/winchester-sign
    "office_hours": {"days": [0, 1, 2, 3, 4], "start": "08:00", "end": "17:00"},
    "timezone": "America/Chicago",
    "web_url": "http://127.0.0.1:8080/",
    "system_paths": [
        "/etc/systemd/system/winchester-sign*",
        "/usr/local/bin/winchester-sign*",
        "/etc/sudoers.d/090-winchester-sign*",
        "/usr/local/lib/winchester-sign-autoupdate/*",
        "{home}/.config/autostart/winchester-sign.desktop",
    ],
    # Files the sign itself rewrites while it runs (postings, status, logs). Never copied
    # aside or put back, so a rollback never brings back old postings.
    "content_paths": [
        "logs", "cache", "www/pages", "www/lp", "www/live.json", "www/playlist.json",
        "www/status.json", "PAUSED", "autoupdate-status.json", "*.tmp", "*/__pycache__",
        "__pycache__",
    ],
    "max_files": 300,
    "max_bytes": 25 * 1024 * 1024,
    "keep_backups": 3,
    "check_every_minutes": 30,
    "request_file": "{sign_dir}/cache/autoupdate-request",   # touched by Sync sign
}


# ---------------------------------------------------------------- small helpers
def now():
    fake = os.environ.get("SIGN_AU_NOW")
    if fake:
        return datetime.datetime.fromisoformat(fake)
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo(CFG.get("timezone", "America/Chicago")))
    except Exception:
        return datetime.datetime.now().astimezone()


def stamp():
    return now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    line = "%s  %s" % (stamp(), msg)
    print(line, flush=True)
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 512 * 1024:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def write_json(path, data, mode=0o644):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    user = read_json(CONFIG_FILE, {})
    if isinstance(user, dict):
        cfg.update(user)
    global API, RAW
    API = cfg.get("api_url") or API     # only for testing against a stand-in GitHub
    RAW = cfg.get("raw_url") or RAW
    if not cfg.get("sign_dir"):
        cfg["sign_dir"] = os.path.join(user_home(cfg["sign_user"]), "winchester-sign")
    return cfg


def user_home(name):
    try:
        return pwd.getpwnam(name).pw_dir
    except KeyError:
        return "/home/" + name


CFG = dict(DEFAULTS)


# ---------------------------------------------------------------- GitHub (read only, no token)
class GitHubError(Exception):
    pass


class GitHub:
    def __init__(self, cfg, budget=45):
        self.repo = cfg["repo"]
        self.branch = cfg["branch"]
        self.budget = budget

    def _get(self, url, raw=False):
        if not raw:
            if self.budget <= 0:
                raise GitHubError("too many GitHub questions this run; trying again next time")
            self.budget -= 1
        req = urllib.request.Request(url, headers={
            "User-Agent": "winchester-sign-autoupdate/" + VERSION,
            "Accept": "application/vnd.github+json" if not raw else "*/*",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise GitHubError("GitHub is limiting requests right now (HTTP %d)" % e.code)
            raise GitHubError("GitHub answered HTTP %d for %s" % (e.code, url))
        except (urllib.error.URLError, socket.timeout, OSError) as e:
            raise GitHubError("couldn't reach GitHub (%s)" % getattr(e, "reason", e))

    def api(self, path):
        data = self._get(API + path)
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:
            raise GitHubError("GitHub sent something that isn't JSON for " + path)

    def raw(self, sha, path):
        return self._get("%s/%s/%s/%s" % (RAW, self.repo, sha, urllib.request.quote(path)), raw=True)

    def list_updates(self, folder):
        try:
            items = self.api("/repos/%s/contents/%s?ref=%s" % (self.repo, folder, self.branch))
        except GitHubError as e:
            if "HTTP 404" in str(e):
                return []
            raise
        names = [i["name"] for i in items if isinstance(i, dict) and i.get("type") == "dir"]
        return sorted(n for n in names if NAME_RE.match(n))


def commit_approved(gh, sha, approvers, cache):
    """True if this commit came in through a pull request merged into main by an approver."""
    if cache.get(sha) is True:
        return True, ""
    prs = gh.api("/repos/%s/commits/%s/pulls" % (gh.repo, sha))
    for pr in prs if isinstance(prs, list) else []:
        if not pr.get("merged_at") or (pr.get("base") or {}).get("ref") != gh.branch:
            continue
        detail = gh.api("/repos/%s/pulls/%d" % (gh.repo, pr["number"]))
        who = (detail.get("merged_by") or {}).get("login", "")
        if who.lower() not in [a.lower() for a in approvers]:
            continue
        if detail.get("merge_commit_sha") == sha:
            cache[sha] = True
            return True, "pull request #%d" % pr["number"]
        commits = gh.api("/repos/%s/pulls/%d/commits?per_page=100" % (gh.repo, pr["number"]))
        if any(c.get("sha") == sha for c in commits if isinstance(c, dict)):
            cache[sha] = True
            return True, "pull request #%d" % pr["number"]
    return False, ""


def verify_update(gh, cfg, name, cache):
    """Returns (sha, None) when every change to the folder is approved, else (sha, reason)."""
    path = "%s/%s" % (cfg["folder"], name)
    commits = gh.api("/repos/%s/commits?path=%s&sha=%s&per_page=100"
                     % (gh.repo, urllib.request.quote(path), gh.branch))
    if not isinstance(commits, list) or not commits:
        return None, "GitHub shows no history for it"
    if len(commits) >= 100:
        return commits[0]["sha"], "it has too many changes to check (100 or more); make a new update folder"
    head = commits[0]["sha"]
    prs = []
    for c in commits:
        ok, how = commit_approved(gh, c["sha"], cfg["approvers"], cache)
        if not ok:
            return head, ("change %s wasn't merged by %s through a pull request"
                          % (c["sha"][:7], " or ".join(cfg["approvers"])))
        prs.append(how)
    return head, None


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def download_update(gh, cfg, name, sha, dest):
    prefix = "%s/%s/" % (cfg["folder"], name)
    tree = gh.api("/repos/%s/git/trees/%s?recursive=1" % (gh.repo, sha))
    if tree.get("truncated"):
        raise GitHubError("GitHub's file list was cut short")
    entries = [e for e in tree.get("tree", []) if e.get("path", "").startswith(prefix)]
    files = [e for e in entries if e.get("type") == "blob"]
    if any(e.get("mode") == "120000" for e in files):
        raise GitHubError("the update contains a link, which isn't allowed")
    if len(files) > cfg["max_files"]:
        raise GitHubError("the update has too many files")
    if sum(int(e.get("size", 0)) for e in files) > cfg["max_bytes"]:
        raise GitHubError("the update is too big")
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest, mode=0o700)
    for e in files:
        rel = e["path"][len(prefix):]
        if rel.startswith("/") or ".." in rel.split("/"):
            raise GitHubError("bad file name in the update: " + rel)
        data = gh.raw(sha, e["path"])
        if blob_sha(data) != e["sha"]:
            raise GitHubError("%s didn't download correctly (it doesn't match GitHub's copy)" % rel)
        out = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as f:
            f.write(data)
        os.chmod(out, 0o755 if e.get("mode") == "100755" else 0o644)
    for need in ("update.json", "update.sh"):
        if not os.path.isfile(os.path.join(dest, need)):
            raise GitHubError("the update has no " + need)


def read_meta(dest):
    meta = read_json(os.path.join(dest, "update.json"), None)
    if not isinstance(meta, dict):
        raise ValueError("update.json isn't valid JSON")
    meta.setdefault("when", "after_hours")
    meta.setdefault("restart", "none")
    meta.setdefault("timeout_minutes", 20)
    if meta["when"] not in ("after_hours", "anytime"):
        raise ValueError("update.json: when must be after_hours or anytime")
    if meta["restart"] not in ("none", "reboot"):
        raise ValueError("update.json: restart must be none or reboot")
    meta["timeout_minutes"] = max(1, min(60, int(meta["timeout_minutes"])))
    r = subprocess.run(["bash", "-n", os.path.join(dest, "update.sh")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("update.sh has a typo: " + (r.stderr.strip().splitlines() or [""])[0])
    return meta


# ---------------------------------------------------------------- office hours
def in_office_hours(cfg):
    oh = cfg.get("office_hours") or {}
    t = now()
    if t.weekday() not in oh.get("days", []):
        return False
    hm = t.strftime("%H:%M")
    return oh.get("start", "08:00") <= hm < oh.get("end", "17:00")


# ---------------------------------------------------------------- snapshot and rollback
def _excluded(rel, patterns):
    for p in patterns:
        if rel == p or rel.startswith(p.rstrip("/") + "/") or fnmatch.fnmatch(rel, p):
            return True
    return False


def system_paths(cfg):
    home = user_home(cfg["sign_user"])
    out = []
    for g in cfg["system_paths"]:
        out.extend(glob.glob(g.replace("{home}", home)))
    return sorted(set(p for p in out if os.path.islink(p) or (os.path.lexists(p) and not os.path.isdir(p))))


def scan(cfg):
    """Map absolute path -> description of every program file (not postings) and system file."""
    found = {}
    top = cfg["sign_dir"]
    if os.path.islink(top) or not os.path.isdir(top):
        raise RuntimeError("the sign folder %s is missing or is a link" % top)
    for root, dirs, files in os.walk(top, followlinks=False):
        rel_root = os.path.relpath(root, top)
        rel_root = "" if rel_root == "." else rel_root
        keep = []
        for d in dirs:
            rel = os.path.join(rel_root, d) if rel_root else d
            full = os.path.join(root, d)
            if _excluded(rel, cfg["content_paths"]):
                continue
            if os.path.islink(full):
                files.append(d)
                continue
            keep.append(d)
            found[full] = describe(full)
        dirs[:] = keep
        for f in files:
            rel = os.path.join(rel_root, f) if rel_root else f
            if _excluded(rel, cfg["content_paths"]):
                continue
            full = os.path.join(root, f)
            found[full] = describe(full)
    for p in system_paths(cfg):
        found[p] = describe(p)
    return found


def describe(path):
    st = os.lstat(path)
    d = {"mode": st.st_mode & 0o7777, "uid": st.st_uid, "gid": st.st_gid}
    if os.path.islink(path):
        d["type"] = "link"
        d["target"] = os.readlink(path)
    elif os.path.isdir(path):
        d["type"] = "dir"
    else:
        d["type"] = "file"
        h = hashlib.sha256()
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        d["sha256"] = h.hexdigest()
    return d


def snapshot(cfg, name):
    base = os.path.join(STATE_DIR, "backups", name)
    if os.path.exists(base):
        shutil.rmtree(base)
    os.makedirs(os.path.join(base, "files"), mode=0o700)
    os.chmod(os.path.join(STATE_DIR, "backups"), 0o700)
    before = scan(cfg)
    for path, d in before.items():
        if d["type"] != "file":
            continue
        copy = os.path.join(base, "files", path.lstrip("/"))
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as src, open(copy, "wb") as dst:
            shutil.copyfileobj(src, dst)
    write_json(os.path.join(base, "manifest.json"), before, mode=0o600)
    return base


def _safe_parent(path, cfg):
    """The folder a file goes back into must be a real folder (no links on the way)."""
    parent = os.path.dirname(path)
    return os.path.realpath(parent) == os.path.normpath(parent)


def rollback(cfg, base):
    before = read_json(os.path.join(base, "manifest.json"), None)
    if before is None:
        log("!! Can't put the files back: the backup list is missing (%s)" % base)
        return False
    after = scan(cfg)
    ok = True
    # remove what the update added (files and links first, then empty folders, deepest first)
    added = [p for p in after if p not in before]
    for p in sorted(added, key=len, reverse=True):
        try:
            if after[p]["type"] == "dir":
                if not os.path.islink(p):
                    os.rmdir(p)
            else:
                os.unlink(p)
        except OSError as e:
            if after[p]["type"] != "dir":
                ok = False
                log("!! Couldn't remove %s: %s" % (p, e))
    # put back folders, then files and links that changed or went missing
    for p, d in sorted(before.items(), key=lambda kv: len(kv[0])):
        cur = after.get(p)
        if cur == d:
            continue
        try:
            if d["type"] == "dir":
                if os.path.islink(p) or (os.path.exists(p) and not os.path.isdir(p)):
                    os.unlink(p)
                os.makedirs(p, exist_ok=True)
            else:
                if not _safe_parent(p, cfg):
                    raise OSError("the folder it lives in has been replaced by a link")
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tmp = os.path.join(os.path.dirname(p), ".autoupdate-restore.tmp")
                if os.path.lexists(tmp):
                    os.unlink(tmp)
                if d["type"] == "link":
                    os.symlink(d["target"], tmp)
                else:
                    shutil.copyfile(os.path.join(base, "files", p.lstrip("/")), tmp,
                                    follow_symlinks=False)
                    os.chmod(tmp, d["mode"])
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                os.replace(tmp, p)
            if not FAKE:
                os.lchown(p, d["uid"], d["gid"])
            if d["type"] == "dir":
                os.chmod(p, d["mode"])
        except OSError as e:
            ok = False
            log("!! Couldn't put back %s: %s" % (p, e))
    left = {p: d for p, d in scan(cfg).items()}
    if left != before:
        diff = sorted(set(left) ^ set(before)) + sorted(p for p in before if p in left and left[p] != before[p])
        log("!! After putting files back, these still differ: " + ", ".join(diff[:10]))
        ok = False
    return ok


def fix_owner(cfg, before):
    """Files the update (running as root) created or changed in the sign folder go to the sign user."""
    if FAKE:
        return
    pw = pwd.getpwnam(cfg["sign_user"])
    top = cfg["sign_dir"].rstrip("/") + "/"
    for p, d in scan(cfg).items():
        if not p.startswith(top):
            continue
        old = before.get(p)
        if old is not None and old.get("uid") == d["uid"] and old.get("sha256") == d.get("sha256"):
            continue
        if d["uid"] == 0:
            os.lchown(p, pw.pw_uid, pw.pw_gid)


# ---------------------------------------------------------------- services and health
SIGN_UNITS = "winchester-sign-*"


def systemctl(*args):
    if FAKE:
        return subprocess.CompletedProcess(args, 0, "", "")
    return subprocess.run(["systemctl"] + list(args), capture_output=True, text=True)


def active_units():
    if FAKE:
        return sorted(json.loads(os.environ.get("SIGN_AU_FAKE_UNITS", "[]")))
    r = systemctl("list-units", "--type=service,timer", "--state=active", "--plain",
                  "--no-legend", "--no-pager", SIGN_UNITS)
    names = [ln.split()[0] for ln in r.stdout.splitlines() if ln.strip()]
    names = [n for n in names if "autoupdate" not in n]
    timers = {n[:-6] for n in names if n.endswith(".timer")}
    return sorted(n for n in names if not (n.endswith(".service") and n[:-8] in timers))


def session_running(cfg):
    if FAKE:
        return os.environ.get("SIGN_AU_FAKE_SESSION", "1") == "1"
    r = subprocess.run(["pgrep", "-u", cfg["sign_user"], "-f", "sign_session.py"],
                       capture_output=True, text=True)
    return r.returncode == 0


def page_check(cfg):
    """The sign's page and every file it loads come back from the sign's own page server."""
    base = cfg["web_url"]
    try:
        with urllib.request.urlopen(base + "index.html", timeout=10) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        return "the sign's page server didn't give out index.html (%s)" % e
    refs = re.findall(r'(?:src|href)\s*=\s*"([^"#?]+)', html)
    for ref in refs:
        if "://" in ref or ref.startswith(("//", "data:", "mailto:")):
            continue
        try:
            with urllib.request.urlopen(base + ref.lstrip("/"), timeout=10) as r:
                r.read(1)
        except Exception as e:
            return "the page loads %s, which the page server didn't give out (%s)" % (ref, e)
    return ""


def health(cfg, units_before, session_before, dest=None, env=None, tries=1):
    problem = ""
    for attempt in range(tries):
        problem = _health_once(cfg, units_before, session_before, dest, env)
        if not problem:
            return ""
        if attempt + 1 < tries:
            time.sleep(float(os.environ.get("SIGN_AU_WAIT", "20")))
    return problem


def _health_once(cfg, units_before, session_before, dest, env):
    d = cfg["sign_dir"]
    if not os.path.isfile(os.path.join(d, "www", "index.html")):
        return "www/index.html is missing"
    try:
        json.load(open(os.path.join(d, "config.json"), encoding="utf-8"))
    except (OSError, ValueError) as e:
        return "config.json can't be read (%s)" % e
    for f in sorted(glob.glob(os.path.join(d, "*.py"))):
        try:
            compile(open(f, encoding="utf-8").read(), f, "exec")
        except (SyntaxError, ValueError, OSError) as e:
            return "%s has a mistake in it (%s)" % (os.path.basename(f), e)
    now_active = set(active_units())
    missing = [u for u in units_before if u not in now_active]
    if missing:
        return "these stopped running: " + ", ".join(missing)
    p = page_check(cfg)
    if p:
        return p
    if session_before and not session_running(cfg):
        return "the sign's screen program (sign_session.py) isn't running"
    if dest and os.path.isfile(os.path.join(dest, "check.sh")):
        r = subprocess.run(["bash", "check.sh"], cwd=dest, env=env, capture_output=True,
                           text=True, timeout=300)
        out = (r.stdout + r.stderr).strip()
        if out:
            for ln in out.splitlines()[-20:]:
                log("   check.sh: " + ln)
        if r.returncode != 0:
            return "the update's own check (check.sh) failed"
    return ""


def restart_units(units):
    if FAKE:
        return
    systemctl("daemon-reload")
    for u in units:
        if systemctl("is-active", u).stdout.strip() != "active":
            systemctl("restart", u)
    time.sleep(5)


def reboot():
    if FAKE:
        log("   (test mode: would restart the Pi now)")
        open(os.path.join(STATE_DIR, "REBOOT_REQUESTED"), "w").close()
        return
    subprocess.run(["systemctl", "reboot"])


def boot_time():
    try:
        with open("/proc/stat") as f:
            for ln in f:
                if ln.startswith("btime"):
                    return int(ln.split()[1])
    except OSError:
        pass
    return 0


# ---------------------------------------------------------------- applying one update
def update_env(cfg, name):
    home = user_home(cfg["sign_user"])
    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": "/root", "LANG": "C.UTF-8",
        "SIGN_USER": cfg["sign_user"], "SIGN_HOME": home, "SIGN_DIR": cfg["sign_dir"],
        "SIGN_AUTO": "1", "SIGN_UPDATE_ID": name,
        "AS_USER": "runuser -u %s --" % cfg["sign_user"],
    }
    if FAKE:
        env["AS_USER"] = ""
        env["SIGN_FAKE_SYSTEM"] = "1"
    return env


def record(state, name, **kw):
    rec = state["updates"].get(name, {})
    rec.update(kw)
    rec["at"] = now().isoformat(timespec="seconds")
    state["updates"][name] = rec


def apply_update(cfg, state, name, sha, dest, meta):
    log("== Installing %s: %s" % (name, meta.get("title", "")))
    units_before = active_units()
    session_before = session_running(cfg)
    base = snapshot(cfg, name)
    before = read_json(os.path.join(base, "manifest.json"), {})
    env = update_env(cfg, name)
    state["in_progress"] = {"name": name, "sha": sha, "backup": base, "units": units_before,
                            "session": session_before, "boot": boot_time()}
    save_state(state)
    out_log = os.path.join(STATE_DIR, "logs", name + ".log")
    os.makedirs(os.path.dirname(out_log), exist_ok=True)
    try:
        with open(out_log, "w", encoding="utf-8") as out:
            r = subprocess.run(["bash", "update.sh"], cwd=dest, env=env, stdout=out,
                               stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               timeout=meta["timeout_minutes"] * 60)
        rc = r.returncode
    except subprocess.TimeoutExpired:
        rc = "timeout"
    state["in_progress"] = None
    tail = open(out_log, encoding="utf-8", errors="replace").read().strip().splitlines()[-25:]
    for ln in tail:
        log("   update.sh: " + ln)
    problem = ""
    if rc == "timeout":
        problem = "update.sh took longer than %d minutes" % meta["timeout_minutes"]
    elif rc not in (0, EXIT_ALREADY):
        problem = "update.sh stopped with error %s" % rc
    if not problem:
        try:
            fix_owner(cfg, before)
        except OSError as e:
            problem = "couldn't give the new files to %s (%s)" % (cfg["sign_user"], e)
    if not problem:
        restart_units(units_before)
        problem = health(cfg, units_before, session_before, dest, env, tries=3)
    if problem:
        log("!! %s failed: %s. Putting every file back. The Pi will NOT be restarted." % (name, problem))
        put_back = rollback(cfg, base)
        restart_units(units_before)
        after = health(cfg, units_before, session_before, tries=2)
        record(state, name, status="failed", sha=sha, problem=problem,
               rolled_back=put_back, healthy_after_rollback=not after)
        if not put_back or after:
            log("!! The sign may not be back to how it was (%s). Send this log to Claude."
                % (after or "some files couldn't be put back"))
        else:
            log("   Everything is back as it was before %s." % name)
        return "failed"
    if rc == EXIT_ALREADY:
        log("   %s was already in place on this sign; nothing changed." % name)
        record(state, name, status="applied", sha=sha, note="already in place")
        return "applied"
    if meta["restart"] == "reboot":
        state["pending"] = {"name": name, "sha": sha, "backup": base, "units": units_before,
                            "session": session_before, "phase": "after_update",
                            "boot_before": boot_time(), "dest": dest}
        record(state, name, status="restarting", sha=sha)
        save_state(state)
        log("   %s is in. Restarting the Pi to finish (window blank about 1-2 minutes)." % name)
        reboot()
        return "rebooting"
    record(state, name, status="applied", sha=sha)
    log("OK - %s is installed." % name)
    return "applied"


def finish_pending(cfg, state):
    """After an update's restart: check the sign, and go back to the old version if it's unwell."""
    p = state.get("pending")
    if not p:
        return True
    if boot_time() and boot_time() == p.get("boot_before") and not FAKE:
        p.setdefault("asked_at", time.time())
        if time.time() - p["asked_at"] < 10 * 60:
            log("   Still waiting for the restart after %s." % p["name"])
            return False
        log("!! The Pi didn't restart after %s; checking it as it is." % p["name"])
    name = p["name"]
    env = update_env(cfg, name)
    dest = p.get("dest") if p.get("phase") == "after_update" else None
    problem = health(cfg, p.get("units", []), p.get("session", False), dest, env, tries=6)
    if not problem:
        if p["phase"] == "after_update":
            record(state, name, status="applied", sha=p["sha"])
            log("OK - %s is installed and the sign is healthy after the restart." % name)
        else:
            log("   The sign is healthy again on the old version, after %s was taken back out." % name)
        state["pending"] = None
        return True
    if p["phase"] == "after_update":
        log("!! After the restart, %s left the sign unwell: %s. Putting every file back and "
            "restarting once more onto the old version." % (name, problem))
        put_back = rollback(cfg, p["backup"])
        record(state, name, status="failed", sha=p["sha"], problem=problem, rolled_back=put_back)
        p["phase"] = "after_rollback"
        p["boot_before"] = boot_time()
        p.pop("asked_at", None)
        save_state(state)
        reboot()
        return False
    log("!! The sign is still unwell after going back to the old version (%s). "
        "Not restarting again. Send this log to Claude." % problem)
    state["pending"] = None
    return True


# ---------------------------------------------------------------- the run
def save_state(state):
    state["updater_version"] = VERSION
    write_json(os.path.join(STATE_DIR, "state.json"), state)
    publish_status(state)


def publish_status(state):
    """A small readable copy in the sign folder (for people and for later check-in reports)."""
    d = CFG.get("sign_dir")
    if not d or not os.path.isdir(d) or os.path.islink(d):
        return
    done = sorted(n for n, r in state["updates"].items() if r.get("status") == "applied")
    out = {
        "updater_version": VERSION,
        "checked": state.get("checked"),
        "installed_latest": done[-1] if done else None,
        "installed": done,
        "waiting": state.get("waiting"),
        "problem": state.get("problem"),
    }
    try:
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".autoupdate-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        os.chmod(tmp, 0o644)
        if not FAKE:
            pw = pwd.getpwnam(CFG["sign_user"])
            os.chown(tmp, pw.pw_uid, pw.pw_gid)
        os.replace(tmp, os.path.join(d, "autoupdate-status.json"))
    except (OSError, KeyError):
        pass


def prune_backups(cfg, state):
    root = os.path.join(STATE_DIR, "backups")
    if not os.path.isdir(root):
        return
    keep = cfg.get("keep_backups", 3)
    pend = (state.get("pending") or {}).get("name")
    names = sorted(os.listdir(root))
    for n in names[:-keep] if keep else names:
        if n != pend:
            shutil.rmtree(os.path.join(root, n), ignore_errors=True)


def run(args):
    global CFG
    CFG = cfg = load_config()
    os.makedirs(STATE_DIR, exist_ok=True)
    state = read_json(os.path.join(STATE_DIR, "state.json"), {})
    state.setdefault("updates", {})
    state.setdefault("approved_commits", {})
    check_only = args.check

    if state.get("in_progress") and not check_only:
        ip = state["in_progress"]
        log("!! %s was cut off part way (the Pi restarted or lost power while it ran). "
            "Putting every file back." % ip["name"])
        put_back = rollback(cfg, ip["backup"])
        record(state, ip["name"], status="failed", sha=ip["sha"], rolled_back=put_back,
               problem="it was cut off part way, so it was taken back out")
        state["in_progress"] = None
        if boot_time() != ip.get("boot") or FAKE:
            # the screen started up on half-updated files: one restart onto the old version
            state["pending"] = {"name": ip["name"], "sha": ip["sha"], "backup": ip["backup"],
                                "units": ip.get("units", []), "session": ip.get("session", False),
                                "phase": "after_rollback", "boot_before": boot_time()}
            save_state(state)
            log("   Restarting once so the window shows the old version again.")
            reboot()
            return 0
        restart_units(ip.get("units", []))
        save_state(state)
    if state.get("pending") and not check_only:
        if not finish_pending(cfg, state):
            save_state(state)
            return 0
        save_state(state)
    if not (args.now or args.check or args.retry or args.wait):
        # called by the 1-minute timer: only look on schedule, or when Sync sign was pressed
        req = cfg["request_file"].replace("{sign_dir}", cfg["sign_dir"])
        try:
            req_t = os.lstat(req).st_mtime
        except OSError:
            req_t = 0
        if req_t and req_t > float(state.get("last_request") or 0):
            state["last_request"] = req_t
            args.now = True
            log("Sync sign was pressed in the Clerk Hub: looking for sign updates now.")
        elif time.time() - float(state.get("last_look") or 0) < cfg["check_every_minutes"] * 60 - 30:
            return 0
    if not check_only:
        state["last_look"] = time.time()
    if not cfg.get("enabled", True) and not args.now:
        log("Automatic updates are switched off (enabled: false in %s)." % CONFIG_FILE)
        return 0
    if args.retry:
        rec = state["updates"].get(args.retry)
        if rec and rec.get("status") in ("failed", "refused", "restarting"):
            log("   %s will be tried again." % args.retry)
            state["updates"].pop(args.retry)

    gh = GitHub(cfg)
    state["checked"] = now().isoformat(timespec="seconds")
    state["waiting"] = None
    state["problem"] = None
    host = socket.gethostname()
    try:
        names = gh.list_updates(cfg["folder"])
        for name in names:
            rec = state["updates"].get(name, {})
            if rec.get("status") in ("applied", "skipped"):
                continue
            sha, reason = verify_update(gh, cfg, name, state["approved_commits"])
            if rec.get("status") in ("failed", "refused") and rec.get("sha") == sha:
                state["problem"] = "%s %s earlier (%s); waiting for a fix to that update" % (
                    name, rec["status"], rec.get("problem", ""))
                log("   %s is on hold: it %s earlier (%s). A fix to it on GitHub, or "
                    "--retry %s, lets it try again." % (name, rec["status"], rec.get("problem", ""), name))
                break
            if reason:
                log("!! %s was NOT installed: %s." % (name, reason))
                state["problem"] = "%s refused: %s" % (name, reason)
                if not check_only:
                    record(state, name, status="refused", sha=sha, problem=reason)
                break
            dest = os.path.join(STATE_DIR, "downloads", name)
            download_update(gh, cfg, name, sha, dest)
            try:
                meta = read_meta(dest)
            except (ValueError, TypeError) as e:
                log("!! %s can't be used: %s." % (name, e))
                state["problem"] = "%s: %s" % (name, e)
                if not check_only:
                    record(state, name, status="failed", sha=sha, problem=str(e))
                break
            hosts = meta.get("hosts")
            if hosts and host not in hosts:
                log("   %s is for %s, not this sign (%s); skipping it." % (name, ", ".join(hosts), host))
                if not check_only:
                    record(state, name, status="skipped", sha=sha, note="not for " + host)
                continue
            if meta["when"] == "after_hours" and in_office_hours(cfg) and not args.now:
                log("   %s is approved and waiting until after office hours." % name)
                state["waiting"] = name
                break
            if check_only:
                log("   %s is approved and would be installed now (%s)." % (name, meta.get("title", "")))
                state["waiting"] = name
                break
            result = apply_update(cfg, state, name, sha, dest, meta)
            save_state(state)
            if result != "applied":
                break
        else:
            log("   Up to date (%d update%s on GitHub)." % (len(names), "" if len(names) == 1 else "s"))
    except GitHubError as e:
        log("   Didn't check for updates: %s. Trying again next time." % e)
        state["problem"] = str(e)
    except RuntimeError as e:
        log("!! %s" % e)
        state["problem"] = str(e)
    if not check_only:
        prune_backups(cfg, state)
        save_state(state)
    return 0


def show_status():
    global CFG
    CFG = cfg = load_config()
    state = read_json(os.path.join(STATE_DIR, "state.json"), {})
    print("Window sign automatic updates (version %s)" % VERSION)
    print("  Watching: github.com/%s, %s, folder %s/" % (cfg["repo"], cfg["branch"], cfg["folder"]))
    print("  Approved by: " + ", ".join(cfg["approvers"]))
    print("  Switched on: " + ("yes" if cfg.get("enabled", True) else "NO"))
    print("  Last look: " + str(state.get("checked") or "never"))
    ups = state.get("updates", {})
    if not ups:
        print("  No updates installed yet.")
    for n in sorted(ups):
        r = ups[n]
        line = "  %-32s %s  %s" % (n, r.get("status", "?"), r.get("at", ""))
        if r.get("problem"):
            line += "  (" + r["problem"] + ")"
        print(line)
    if state.get("waiting"):
        print("  Waiting to install: " + state["waiting"])
    if state.get("pending"):
        print("  Finishing after a restart: " + state["pending"]["name"])
    if state.get("problem"):
        print("  Last problem: " + state["problem"])
    try:
        lines = open(LOG_FILE, encoding="utf-8").read().splitlines()[-8:]
        print("Recent log (%s):" % LOG_FILE)
        for ln in lines:
            print("  " + ln)
    except OSError:
        pass
    return 0


def main():
    ap = argparse.ArgumentParser(description="Window sign automatic updates from GitHub")
    ap.add_argument("--status", action="store_true", help="show what's installed (no sudo needed)")
    ap.add_argument("--check", action="store_true", help="look, but change nothing")
    ap.add_argument("--now", action="store_true", help="install now, even during office hours")
    ap.add_argument("--retry", metavar="NAME", help="try a failed or refused update again")
    ap.add_argument("--wait", action="store_true", help="if a check is already running, wait for it")
    args = ap.parse_args()
    if args.status:
        return show_status()
    if os.geteuid() != 0 and not FAKE:
        print("Please run this with sudo, for example:   sudo winchester-sign-autoupdate --now")
        return 1
    os.makedirs(os.path.dirname(LOCK_FILE) or ".", exist_ok=True)
    with open(LOCK_FILE, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            if not args.wait:
                print("Another update check is already running; try again in a few minutes.")
                return 0
            print("Another update check is running right now; waiting for it to finish "
                  "(this can take a few minutes, and the sign may restart).", flush=True)
            deadline = time.time() + 30 * 60
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() > deadline:
                        print("It's still running after 30 minutes; check again later with "
                              "winchester-sign-autoupdate --status")
                        return 0
                    time.sleep(5)
        return run(args)


if __name__ == "__main__":
    sys.exit(main())
