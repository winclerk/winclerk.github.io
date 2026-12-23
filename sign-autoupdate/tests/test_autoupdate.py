#!/usr/bin/env python3
"""Tests for sign_autoupdate.py against a stand-in GitHub and a practice sign folder.

    python3 sign-autoupdate/tests/test_autoupdate.py

No network, no root changes: SIGN_AU_FAKE_SYSTEM=1 skips systemctl, chown and reboot
(a reboot leaves a REBOOT_REQUESTED file instead).
"""
import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
UPDATER = os.path.join(os.path.dirname(HERE), "sign_autoupdate.py")
REPO = "winclerk/winclerk.github.io"
WEEKNIGHT = "2026-12-23T19:30:00-06:00"   # Wednesday 7:30 PM
OFFICE = "2026-12-23T11:00:00-06:00"      # Wednesday 11 AM


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FakeGitHub:
    def __init__(self):
        self.updates = {}      # name -> {"commits": [newest first], "files": {rel: (bytes, mode)}}
        self.commit_prs = {}   # sha -> [pr numbers]
        self.prs = {}          # n -> {"merged_by", "merge_commit_sha", "commits", "merged", "base"}
        self.tamper = set()    # raw paths served wrong
        self.down = False
        self.calls = 0
        self._n = 100
        self._c = 0

    def sha(self):
        self._c += 1
        return hashlib.sha1(b"commit%d" % self._c).hexdigest()

    def pr(self, shas, merged_by="winclerk", style="squash", merged=True, base="main"):
        self._n += 1
        n = self._n
        merge = shas[-1] if style == "squash" else self.sha()
        self.prs[n] = {"merged_by": merged_by, "merge_commit_sha": merge, "commits": list(shas),
                       "merged": merged, "base": base}
        for s in shas:
            self.commit_prs.setdefault(s, []).append(n)
        return n

    def add(self, name, files, how="approved", update_json=None, merged_by="winclerk"):
        """Add (or change) an update folder with one new commit."""
        u = self.updates.setdefault(name, {"commits": [], "files": {}})
        meta = {"title": name, "when": "anytime", "restart": "none"}
        meta.update(update_json or {})
        u["files"]["update.json"] = (json.dumps(meta).encode(), "100644")
        for rel, content in files.items():
            mode = "100755" if rel.endswith(".sh") else "100644"
            u["files"][rel] = (content.encode() if isinstance(content, str) else content, mode)
        s = self.sha()
        u["commits"].insert(0, s)
        if how == "approved":
            self.pr([s], merged_by=merged_by)
        elif how == "merge-commit":
            self.pr([s], merged_by=merged_by, style="merge")
        elif how == "open-pr":
            self.pr([s], merged=False)
        # how == "direct": no pull request at all
        return s

    # ------------------------------------------------------------ http
    def handler(self):
        gh = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                gh.calls += 1
                if gh.down:
                    return self.send(503, {"message": "down"})
                u = urllib.parse.urlparse(self.path)
                q = urllib.parse.parse_qs(u.query)
                p = urllib.parse.unquote(u.path)
                if p.startswith("/raw/"):
                    return self.raw(p[len("/raw/"):])
                pre = "/repos/" + REPO
                if not p.startswith(pre):
                    return self.send(404, {"message": "Not Found"})
                p = p[len(pre):]
                if p == "/contents/sign-updates":
                    if not gh.updates:
                        return self.send(404, {"message": "Not Found"})
                    return self.send(200, [{"name": n, "type": "dir"} for n in gh.updates]
                                     + [{"name": "README.md", "type": "file"}])
                if p == "/commits":
                    name = q["path"][0].split("/", 1)[1]
                    u2 = gh.updates.get(name)
                    return self.send(200, [{"sha": s} for s in (u2["commits"] if u2 else [])])
                if p.startswith("/commits/") and p.endswith("/pulls"):
                    s = p.split("/")[2]
                    out = []
                    for n in gh.commit_prs.get(s, []):
                        pr = gh.prs[n]
                        out.append({"number": n, "merged_at": "2026-12-23T01:00:00Z" if pr["merged"] else None,
                                    "base": {"ref": pr["base"]}})
                    return self.send(200, out)
                if p.startswith("/pulls/"):
                    parts = p.split("/")
                    pr = gh.prs[int(parts[2])]
                    if len(parts) == 4 and parts[3] == "commits":
                        return self.send(200, [{"sha": s} for s in pr["commits"]])
                    return self.send(200, {"merged_by": {"login": pr["merged_by"]} if pr["merged"] else None,
                                           "merge_commit_sha": pr["merge_commit_sha"] if pr["merged"] else None})
                if p.startswith("/git/trees/"):
                    s = p.split("/")[3]
                    tree = []
                    for name, u2 in gh.updates.items():
                        if s in u2["commits"] or True:
                            for rel, (data, mode) in u2["files"].items():
                                tree.append({"path": "sign-updates/%s/%s" % (name, rel), "type": "blob",
                                             "mode": mode, "sha": blob(data), "size": len(data)})
                    return self.send(200, {"tree": tree, "truncated": False})
                return self.send(404, {"message": "Not Found"})

            def raw(self, rest):
                # winclerk/winclerk.github.io/<sha>/sign-updates/<name>/<rel>
                bits = rest.split("/")
                path = "/".join(bits[3:])
                _, name, rel = path.split("/", 2)
                data = gh.updates[name]["files"][rel][0]
                if path in gh.tamper:
                    data = data + b"\necho tampered\n"
                return self.send(200, data, "application/octet-stream")
        return H


def serve(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class QuietFiles(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


INDEX = """<!doctype html><html><head><link rel="stylesheet" href="sign.css">
<script src="sign.js"></script><script src="status.js"></script></head><body></body></html>"""


class Sign(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="au-")
        self.home = os.path.join(self.tmp, "home")
        self.sign = os.path.join(self.home, "winchester-sign")
        www = os.path.join(self.sign, "www")
        os.makedirs(os.path.join(www, "pages"))
        os.makedirs(os.path.join(self.sign, "logs"))
        os.makedirs(os.path.join(self.sign, "cache"))
        self.w("www/index.html", INDEX)
        self.w("www/sign.js", 'window.SIGN_VERSION = "1.14 office banner";\n')
        self.w("www/sign.css", "body{}\n")
        self.w("www/status.js", "// status\n")
        self.w("www/playlist.json", '{"items": [1]}\n')
        self.w("www/pages/p1.webp", "img")
        self.w("config.json", '{"live_view": {"enabled": true}}\n')
        self.w("sign_update.py", "print('sync')\n")
        self.w("checkin.json", '{"name": "winchester-sign-1"}\n')
        os.chmod(os.path.join(self.sign, "checkin.json"), 0o600)
        self.etc = os.path.join(self.tmp, "etc", "systemd", "system")
        os.makedirs(self.etc)
        with open(os.path.join(self.etc, "winchester-sign-web.service"), "w") as f:
            f.write("[Service]\nExecStart=web\n")
        self.state = os.path.join(self.tmp, "state")
        self.gh = FakeGitHub()
        self.ghsrv = serve(self.gh.handler())
        self.web = serve(functools.partial(QuietFiles, directory=www))
        gport, wport = self.ghsrv.server_address[1], self.web.server_address[1]
        self.conf = os.path.join(self.tmp, "autoupdate.json")
        with open(self.conf, "w") as f:
            json.dump({"sign_user": "root", "sign_dir": self.sign,
                       "api_url": "http://127.0.0.1:%d" % gport,
                       "raw_url": "http://127.0.0.1:%d/raw" % gport,
                       "web_url": "http://127.0.0.1:%d/" % wport,
                       "system_paths": [os.path.join(self.etc, "winchester-sign*")],
                       "check_every_minutes": 0}, f)
        self.before = self.snapshot()

    def tearDown(self):
        for srv in (self.ghsrv, self.web):
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------ helpers
    def w(self, rel, text):
        p = os.path.join(self.sign, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def r(self, rel):
        with open(os.path.join(self.sign, rel)) as f:
            return f.read()

    def snapshot(self, root=None):
        out = {}
        for top in (self.sign, os.path.join(self.tmp, "etc")):
            for dp, dn, fn in os.walk(top):
                for f in fn:
                    p = os.path.join(dp, f)
                    rel = os.path.relpath(p, self.tmp)
                    if "/logs/" in p or "/cache/" in p or f == "autoupdate-status.json":
                        continue
                    st = os.lstat(p)
                    if os.path.islink(p):
                        data = os.readlink(p).encode()
                    else:
                        with open(p, "rb") as fh:
                            data = fh.read()
                    out[rel] = (hashlib.sha256(data).hexdigest(), st.st_mode & 0o7777)
        return out

    def run_au(self, *args, now=WEEKNIGHT, session="1", expect=0):
        env = dict(os.environ, SIGN_AU_CONFIG=self.conf, SIGN_AU_STATE=self.state,
                   SIGN_AU_LOG=os.path.join(self.tmp, "au.log"), SIGN_AU_FAKE_SYSTEM="1",
                   SIGN_AU_LOCK=os.path.join(self.tmp, "lock"), SIGN_AU_NOW=now, SIGN_AU_WAIT="0",
                   SIGN_AU_FAKE_SESSION=session,
                   SIGN_AU_FAKE_UNITS='["winchester-sign-web.service","winchester-sign-update.timer"]')
        p = subprocess.run([sys.executable, "-I", UPDATER] + list(args), env=env,
                           capture_output=True, text=True, timeout=120)
        self.out = p.stdout + p.stderr
        self.assertEqual(p.returncode, expect, self.out)
        return self.out

    def st(self, name=None):
        s = json.load(open(os.path.join(self.state, "state.json")))
        return s["updates"].get(name, {}) if name else s

    def rebooted(self):
        f = os.path.join(self.state, "REBOOT_REQUESTED")
        hit = os.path.exists(f)
        if hit:
            os.unlink(f)
        return hit

    MARK = 'touch "$SIGN_DIR/RAN_$SIGN_UPDATE_ID"\n'

    # ------------------------------------------------------------ approval
    def test_01_approved_test_update_installs_and_changes_nothing(self):
        here = os.path.dirname(os.path.dirname(HERE))
        src = os.path.join(here, "sign-updates", "0001-test-automatic-updates")
        files = {f: open(os.path.join(src, f)).read() for f in os.listdir(src) if f != "update.json"}
        self.gh.add("0001-test-automatic-updates", files,
                    update_json=json.load(open(os.path.join(src, "update.json"))))
        out = self.run_au()
        self.assertIn("Automatic updates work", out)
        self.assertIn("1.14 office banner", out)
        self.assertEqual(self.st("0001-test-automatic-updates")["status"], "applied")
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse(self.rebooted())
        # second run: nothing new, nothing run again
        out = self.run_au()
        self.assertIn("Up to date", out)
        self.assertNotIn("Automatic updates work", out)
        status = json.load(open(os.path.join(self.sign, "autoupdate-status.json")))
        self.assertEqual(status["installed_latest"], "0001-test-automatic-updates")

    def test_02_direct_push_without_pull_request_is_refused(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, how="direct")
        out = self.run_au()
        self.assertIn("NOT installed", out)
        self.assertEqual(self.st("0002-x")["status"], "refused")
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        # stays refused on the next look, still not run
        out = self.run_au()
        self.assertIn("on hold", out)
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_03_merged_by_someone_else_is_refused(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, merged_by="github-actions[bot]")
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "refused")
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_04_open_unmerged_pull_request_is_refused(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, how="open-pr")
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "refused")

    def test_05_later_bot_change_to_an_approved_update_is_refused(self):
        self.gh.add("0002-x", {"update.sh": "exit 0\n"})
        self.gh.add("0002-x", {"update.sh": self.MARK}, how="direct")
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "refused")
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_06_merge_commit_style_pull_request_is_approved(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, how="merge-commit")
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "applied")
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_07_tampered_download_runs_nothing(self):
        self.gh.add("0002-x", {"update.sh": self.MARK})
        self.gh.tamper.add("sign-updates/0002-x/update.sh")
        out = self.run_au()
        self.assertIn("didn't download correctly", out)
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        self.assertNotIn("0002-x", self.st()["updates"])  # tries again next time

    def test_08_github_down_changes_nothing(self):
        self.gh.add("0002-x", {"update.sh": self.MARK})
        self.gh.down = True
        out = self.run_au()
        self.assertIn("Didn't check for updates", out)
        self.assertEqual(self.snapshot(), self.before)
        self.gh.down = False
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "applied")

    # ------------------------------------------------------------ rollback
    def test_10_failed_update_puts_every_file_back_and_no_restart(self):
        sh = ('echo "broken" > "$SIGN_DIR/www/sign.js"\n'
              'echo new > "$SIGN_DIR/www/extra.js"\n'
              'mkdir -p "$SIGN_DIR/newdir" && echo x > "$SIGN_DIR/newdir/f"\n'
              'rm "$SIGN_DIR/sign_update.py"\n'
              'chmod 644 "$SIGN_DIR/checkin.json"\n'
              'echo unit > "%s/winchester-sign-new.service"\n'
              'echo fresh > "$SIGN_DIR/www/playlist.json"\n'
              'exit 1\n' % self.etc)
        self.gh.add("0002-bad", {"update.sh": sh}, update_json={"restart": "reboot"})
        out = self.run_au()
        self.assertIn("failed", out)
        self.assertIn("NOT be restarted", out)
        self.assertIn("Everything is back", out)
        self.assertFalse(self.rebooted())
        self.assertEqual(self.st("0002-bad")["status"], "failed")
        # postings the sign wrote meanwhile stay; everything else is exactly as before
        self.assertEqual(self.r("www/playlist.json"), "fresh\n")
        now = self.snapshot()
        now.pop("home/winchester-sign/www/playlist.json")
        before = dict(self.before)
        before.pop("home/winchester-sign/www/playlist.json")
        self.assertEqual(now, before)
        # not tried again until it's fixed
        out = self.run_au()
        self.assertIn("on hold", out)

    def test_11_exit_zero_but_broken_config_is_caught(self):
        self.gh.add("0002-bad", {"update.sh": 'echo "{oops" > "$SIGN_DIR/config.json"\n'})
        out = self.run_au()
        self.assertIn("config.json can't be read", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_12_page_loading_a_missing_file_is_caught(self):
        sh = 'sed -i \'s#status.js#missing.js#\' "$SIGN_DIR/www/index.html"\n'
        self.gh.add("0002-bad", {"update.sh": sh})
        out = self.run_au()
        self.assertIn("missing.js", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_13_python_typo_is_caught(self):
        self.gh.add("0002-bad", {"update.sh": 'echo "def (" > "$SIGN_DIR/sign_update.py"\n'})
        out = self.run_au()
        self.assertIn("sign_update.py has a mistake", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_14_check_sh_failure_rolls_back(self):
        self.gh.add("0002-bad", {"update.sh": 'echo v2 > "$SIGN_DIR/www/sign.css"\n',
                                 "check.sh": 'grep -q v3 "$SIGN_DIR/www/sign.css"\n'})
        out = self.run_au()
        self.assertIn("check.sh) failed", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_15_link_planted_in_sign_folder_isnt_followed(self):
        outside = os.path.join(self.tmp, "outside.txt")
        with open(outside, "w") as f:
            f.write("keep me\n")
        sh = ('rm -rf "$SIGN_DIR/www/sign.css"; ln -s "%s" "$SIGN_DIR/www/sign.css"\nexit 1\n' % outside)
        self.gh.add("0002-bad", {"update.sh": sh})
        self.run_au()
        self.assertEqual(open(outside).read(), "keep me\n")
        self.assertFalse(os.path.islink(os.path.join(self.sign, "www/sign.css")))
        self.assertEqual(self.snapshot(), self.before)

    def test_16_fix_to_a_failed_update_is_tried_again(self):
        self.gh.add("0002-x", {"update.sh": "exit 3\n"})
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "failed")
        self.gh.add("0002-x", {"update.sh": 'echo ok > "$SIGN_DIR/www/new.txt"\n'})
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "applied")
        self.assertEqual(self.r("www/new.txt"), "ok\n")

    def test_17_retry_command(self):
        self.gh.add("0002-x", {"update.sh": '[ -f "$SIGN_DIR/OK" ] || exit 4\n'})
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "failed")
        self.w("OK", "")
        self.run_au("--retry", "0002-x")
        self.assertEqual(self.st("0002-x")["status"], "applied")

    def test_18_order_failed_one_holds_the_next(self):
        self.gh.add("0002-a", {"update.sh": "exit 1\n"})
        self.gh.add("0003-b", {"update.sh": self.MARK})
        self.run_au()
        self.run_au()
        self.assertEqual(self.st("0002-a")["status"], "failed")
        self.assertEqual(self.st("0003-b"), {})
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0003-b")))

    def test_19_two_good_updates_go_in_order(self):
        self.gh.add("0003-b", {"update.sh": 'cat "$SIGN_DIR/A" > "$SIGN_DIR/B"\n'})
        self.gh.add("0002-a", {"update.sh": 'echo a > "$SIGN_DIR/A"\n'})
        self.run_au()
        self.assertEqual(self.r("B"), "a\n")

    def test_20_already_in_place(self):
        self.gh.add("0002-x", {"update.sh": "exit 10\n"})
        out = self.run_au()
        self.assertIn("already in place", out)
        self.assertEqual(self.st("0002-x")["status"], "applied")

    def test_21_not_for_this_sign(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, update_json={"hosts": ["winchester-sign-9"]})
        self.gh.add("0003-y", {"update.sh": self.MARK})
        self.run_au()
        self.assertEqual(self.st("0002-x")["status"], "skipped")
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0003-y")))

    def test_22_bad_update_json_and_typo_in_update_sh(self):
        self.gh.add("0002-x", {"update.sh": "if then fi\n"})
        out = self.run_au()
        self.assertIn("update.sh has a typo", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_23_timeout(self):
        self.gh.add("0002-x", {"update.sh": 'echo v > "$SIGN_DIR/www/sign.css"; sleep 90\n'},
                    update_json={"timeout_minutes": 1})
        out = self.run_au()
        self.assertIn("longer than 1 minutes", out)
        self.assertEqual(self.snapshot(), self.before)

    # ------------------------------------------------------------ office hours
    def test_30_after_hours_update_waits_during_office_hours(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, update_json={"when": "after_hours"})
        out = self.run_au(now=OFFICE)
        self.assertIn("waiting until after office hours", out)
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        self.run_au(now="2026-12-26T11:00:00-06:00")   # Saturday
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_31_now_installs_during_office_hours(self):
        self.gh.add("0002-x", {"update.sh": self.MARK}, update_json={"when": "after_hours"})
        self.run_au("--now", now=OFFICE)
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def test_32_check_changes_nothing(self):
        self.gh.add("0002-x", {"update.sh": self.MARK})
        out = self.run_au("--check")
        self.assertIn("would be installed now", out)
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    # ------------------------------------------------------------ restarts
    def test_40_reboot_update_checked_after_restart(self):
        self.gh.add("0002-r", {"update.sh": 'echo "v2" > "$SIGN_DIR/www/sign.css"\n'},
                    update_json={"restart": "reboot"})
        out = self.run_au()
        self.assertIn("Restarting the Pi to finish", out)
        self.assertTrue(self.rebooted())
        self.assertEqual(self.st("0002-r")["status"], "restarting")
        out = self.run_au()                      # first look after the restart
        self.assertIn("healthy after the restart", out)
        self.assertEqual(self.st("0002-r")["status"], "applied")
        self.assertFalse(self.rebooted())
        self.assertEqual(self.r("www/sign.css"), "v2\n")

    def test_41_unwell_after_restart_goes_back_with_one_more_restart(self):
        self.gh.add("0002-r", {"update.sh": 'echo "v2" > "$SIGN_DIR/www/sign.css"\n'},
                    update_json={"restart": "reboot"})
        self.run_au()
        self.assertTrue(self.rebooted())
        out = self.run_au(session="0")           # screen program didn't come back
        self.assertIn("Putting every file back and restarting once more", out)
        self.assertTrue(self.rebooted())
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.st("0002-r")["status"], "failed")
        out = self.run_au()                      # back on the old version, healthy
        self.assertIn("healthy again on the old version", out)
        self.assertFalse(self.rebooted())
        self.assertIsNone(self.st()["pending"])

    def test_42_still_unwell_after_going_back_doesnt_loop(self):
        self.gh.add("0002-r", {"update.sh": 'echo "v2" > "$SIGN_DIR/www/sign.css"\n'},
                    update_json={"restart": "reboot"})
        self.run_au()
        self.rebooted()
        self.run_au(session="0")
        self.assertTrue(self.rebooted())
        out = self.run_au(session="0")
        self.assertIn("Not restarting again", out)
        self.assertFalse(self.rebooted())
        out = self.run_au(session="0")
        self.assertNotIn("Restarting", out)
        self.assertFalse(self.rebooted())

    def test_43_cut_off_part_way_is_taken_back_out(self):
        # simulate a power cut while update.sh ran: mark in progress, change a file
        self.gh.add("0002-x", {"update.sh": "exit 0\n"})
        self.run_au("--check")
        sys.path.insert(0, os.path.dirname(UPDATER))
        env = dict(os.environ, SIGN_AU_CONFIG=self.conf, SIGN_AU_STATE=self.state, SIGN_AU_FAKE_SYSTEM="1",
                   SIGN_AU_LOG=os.path.join(self.tmp, "au.log"))
        code = ("import sign_autoupdate as a, json, os; a.CFG=a.load_config(); "
                "b=a.snapshot(a.CFG,'0002-x'); "
                "s={'updates':{},'approved_commits':{},'in_progress':{'name':'0002-x','sha':'abc','backup':b,'units':[],'session':True,'boot':0}}; "
                "a.write_json(os.path.join(a.STATE_DIR,'state.json'), s)")
        subprocess.run([sys.executable, "-c", code], env=env, cwd=os.path.dirname(UPDATER), check=True)
        self.w("www/sign.js", "half written")
        out = self.run_au()
        self.assertIn("cut off part way", out)
        self.assertTrue(self.rebooted())
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.st("0002-x")["status"], "failed")

    def test_44_status_command_reads_without_changing(self):
        self.gh.add("0002-x", {"update.sh": "exit 0\n"})
        self.run_au()
        out = self.run_au("--status")
        self.assertIn("0002-x", out)
        self.assertIn("applied", out)

    def test_45_no_updates_folder_yet(self):
        out = self.run_au()
        self.assertIn("Up to date (0 updates", out)

    def test_47_wait_for_a_check_already_running(self):
        import fcntl, time
        self.gh.add("0002-x", {"update.sh": self.MARK})
        lock = open(os.path.join(self.tmp, "lock"), "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
        out = self.run_au("--now")                       # without --wait: gives up
        self.assertIn("already running", out)
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        threading.Timer(3, lambda: (fcntl.flock(lock, fcntl.LOCK_UN), lock.close())).start()
        t0 = time.time()
        out = self.run_au("--now", "--wait")             # with --wait: runs once the other ends
        self.assertIn("waiting for it to finish", out)
        self.assertGreaterEqual(time.time() - t0, 2.5)
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))

    def set_conf(self, **kw):
        c = json.load(open(self.conf))
        c.update(kw)
        json.dump(c, open(self.conf, "w"))

    def test_48_timer_ticks_quietly_between_looks(self):
        self.set_conf(check_every_minutes=30)
        self.gh.add("0002-x", {"update.sh": "exit 0\n"})
        self.run_au()
        self.gh.calls = 0
        out = self.run_au()
        self.assertEqual(self.gh.calls, 0)
        self.assertEqual(out.strip(), "")
        self.gh.add("0003-y", {"update.sh": self.MARK})
        self.run_au()
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0003-y")))

    def test_49_sync_sign_press_looks_now_even_in_office_hours(self):
        self.set_conf(check_every_minutes=30)
        self.run_au()                                    # a normal look; nothing there yet
        self.gh.add("0002-x", {"update.sh": self.MARK}, update_json={"when": "after_hours"})
        self.run_au(now=OFFICE)                          # not due, no press: nothing
        self.assertFalse(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        self.w("cache/autoupdate-request", "2026-12-23T17:00:00Z")   # what sign_refresh.py leaves
        out = self.run_au(now=OFFICE)
        self.assertIn("Sync sign was pressed", out)
        self.assertTrue(os.path.exists(os.path.join(self.sign, "RAN_0002-x")))
        self.gh.calls = 0
        self.run_au(now=OFFICE)                          # same press isn't handled twice
        self.assertEqual(self.gh.calls, 0)

    def test_46_few_github_questions_per_look(self):
        self.gh.add("0002-x", {"update.sh": "exit 0\n"})
        self.run_au()
        self.gh.calls = 0
        self.run_au()
        self.assertLessEqual(self.gh.calls, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
