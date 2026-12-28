"""Offline checks for the Microsoft 365 parts of system_health.py and public_status.py
(no network, no secrets). Run from the repo root:  python tools/test_system_health.py
Needs: requests. Uses made-up reports, never real secrets."""
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import public_status as P  # noqa: E402
import system_health as H  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails += 1


NOW = datetime(2026, 12, 24, 19, 45, tzinfo=timezone.utc)


def report(services, issues, sp=None, secret=None):
    r = {"graph_token": {"ok": True}, "sharepoint_read": sp or {"ok": True},
         "m365_health": {"state": "ok", "services": services, "issues": issues}}
    if secret is not None:
        r["app_secret"] = secret
    return r


# The kind of report that kept the light yellow since the hub was made: Microsoft's routine
# "degraded" notices, one of them an incident, nothing interrupted.
ROUTINE = report(
    [{"name": "Exchange Online", "status": "serviceDegradation"},
     {"name": "Microsoft 365 suite", "status": "serviceDegradation"},
     {"name": "SharePoint Online", "status": "serviceOperational"}],
    [{"service": "Microsoft 365 suite", "classification": "incident", "title": "Users may be asked to sign in"},
     {"service": "Exchange Online", "classification": "advisory", "title": "Some search results"}])
OUTAGE = report(
    [{"name": "Exchange Online", "status": "serviceInterruption"}],
    [{"service": "Exchange Online", "classification": "incident", "title": "Users can't send or receive email"}])

check(H.microsoft_problems(ROUTINE) == {}, "routine degraded notices send no email")
check(P.microsoft(ROUTINE)["level"] == "green", "routine degraded notices keep the website light green")
check("ms:Exchange Online" in H.microsoft_problems(OUTAGE), "a real outage is emailed")
check(P.microsoft(OUTAGE)["level"] == "red", "a real outage turns the website light red")
check(P.microsoft(report([{"name": "Exchange Online", "status": "serviceInterruption"}],
                         [{"service": "Exchange Online", "classification": "advisory"}]))["level"] == "green",
      "an interruption with only advisories doesn't alarm")

# SharePoint read: only a refused or missing site counts
busy = report([], [], sp={"ok": False, "error": "HTTP 503", "http_status": 503})
denied = report([], [], sp={"ok": False, "error": "HTTP 403: Access denied", "http_status": 403})
check("sharepoint" not in H.microsoft_problems(busy), "SharePoint not answering once isn't emailed")
check("sharepoint" in H.microsoft_problems(denied), "SharePoint permission refused is emailed")
check(P.microsoft(busy)["level"] == "green" and P.microsoft(denied)["level"] == "yellow",
      "website: busy SharePoint stays green, refused turns yellow")

# Client secret expiry
far = {"state": "ok", "source": "entra", "expires": "2027-06-30T00:00:00Z"}
soon = {"state": "ok", "source": "variable", "expires": (NOW + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")}
gone = {"state": "ok", "source": "entra", "expires": (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
check(H.secret_problem(far, NOW) is None, "a secret good for months is fine")
check("expires on" in (H.secret_problem(soon, NOW) or "") and "AZURE_SECRET_EXPIRES" in H.secret_problem(soon, NOW),
      "a secret 10 days out is flagged, with the variable to update")
check("expired on" in (H.secret_problem(gone, NOW) or ""), "an expired secret is flagged")
check(H.secret_problem({"state": "not_set_up"}, NOW) is None, "no expiry date known: no alarm")
check("Winchester Sync app" not in str(P.microsoft(report([], [], secret=soon))), "secret details stay off the website")


class Resp:
    def __init__(self, code, body):
        self.status_code, self._b = code, body
        self.text = str(body)

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


env = {"AZURE_TENANT_ID": "t", "AZURE_CLIENT_ID": "c", "AZURE_CLIENT_SECRET": "abcSECRET"}
with mock.patch.dict(os.environ, env, clear=False):
    os.environ.pop("AZURE_SECRET_EXPIRES", None)
    creds = {"passwordCredentials": [{"hint": "xyz", "endDateTime": "2028-01-01T00:00:00Z"},
                                     {"hint": "abc", "endDateTime": "2027-03-01T00:00:00Z"}]}
    with mock.patch.object(H, "graph_get", return_value=creds):
        s = H.check_app_secret("tok")
    check(s.get("expires") == "2027-03-01T00:00:00Z" and s.get("matched"), "Entra: picks the secret in use by its hint")
    check("abc" not in str(s), "the report never holds the secret's hint")
    with mock.patch.object(H, "graph_get", side_effect=requests.HTTPError(response=Resp(403, {}))):
        check(H.check_app_secret("tok")["state"] == "not_set_up", "no Application.Read.All and no variable: not set up")
        with mock.patch.dict(os.environ, {"AZURE_SECRET_EXPIRES": "2027-06-30"}):
            s = H.check_app_secret("tok")
        check(s.get("source") == "variable" and s.get("expires") == "2027-06-30T05:00:00Z", "falls back to the repo variable")
        with mock.patch.dict(os.environ, {"AZURE_SECRET_EXPIRES": "June 30"}):
            check(H.check_app_secret("tok")["state"] == "bad_variable", "a mistyped variable is reported")

    # Sign-in errors get a plain meaning
    expired = Resp(401, {"error": "invalid_client", "error_description": "AADSTS7000222: The provided client secret keys for app 'c' are expired."})
    with mock.patch.object(H.requests, "post", return_value=expired):
        try:
            H.get_token()
            check(False, "expired secret raises")
        except H.SignInError as e:
            check(e.kind == "secret_expired" and e.code == "7000222", "expired secret is named as such")
    with mock.patch.object(H.requests, "post", return_value=Resp(503, {})):
        try:
            H.get_token()
        except H.SignInError as e:
            check(e.kind == "unreachable", "Microsoft down at sign-in is 'unreachable', not a secret problem")
    gt = {"ok": False}
    err = H.SignInError("HTTP 401", "secret_expired", "7000222")
    with mock.patch.object(H, "check_sync", return_value={"ok": True, "runs": []}), \
         mock.patch.object(H, "check_sign_updates", return_value={"ok": True, "latest": None}), \
         mock.patch.object(H, "check_kiosks", return_value={"state": "not_set_up"}):
        gt = H.build_report(None, err, "x/y")["graph_token"]
    check(gt.get("kind") == "secret_expired" and gt.get("aadsts") == "7000222", "report keeps the sign-in error's meaning")

# Newest window sign update and when it was committed (the Hub's Window sign light shows the
# version for 24 hours after that).
def fake_github(path, params=None):
    if path.endswith("/contents/sign-updates"):
        return [{"name": "README.md", "type": "file"}, {"name": "0009-hours-20-seconds", "type": "dir"},
                {"name": "0011-week-hours-in-hub", "type": "dir"}, {"name": "0010-version-in-hub", "type": "dir"},
                {"name": "notes", "type": "dir"}]
    if path.endswith("/commits"):
        check(params == {"path": "sign-updates/0011-week-hours-in-hub", "per_page": "1"}, "asks for the newest update folder's commit")
        return [{"commit": {"committer": {"date": "2026-12-28T04:30:00Z"}}}]
    raise AssertionError(path)


with mock.patch.object(H, "github_get", side_effect=fake_github):
    su = H.check_sign_updates("x/y")
check(su.get("latest") == "0011-week-hours-in-hub" and su.get("committed") == "2026-12-28T04:30:00Z",
      "newest sign update and its commit time are reported")
with mock.patch.object(H, "github_get", return_value=[{"name": "README.md", "type": "file"}]):
    check(H.check_sign_updates("x/y").get("latest") is None, "no update folders reports none")
with mock.patch.object(H, "check_sync", return_value={"ok": True, "runs": []}), \
     mock.patch.object(H, "check_sign_updates", side_effect=requests.HTTPError("HTTP 403")), \
     mock.patch.object(H, "check_kiosks", return_value={"state": "not_set_up"}):
    rep = H.build_report(None, H.SignInError("x", "other"), "x/y")
check(rep["sign_updates"].get("ok") is False and rep.get("kiosks"), "a failed sign update check doesn't stop the report")

print("\n" + ("All checks passed" if not fails else f"{fails} check(s) failed"))
sys.exit(1 if fails else 0)
