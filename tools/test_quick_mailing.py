"""Checks: a Clerk Hub quick issue can carry an optional separate mailing address (Dec 28, 2026).
No network. Run: python tools/test_quick_mailing.py"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dog_licenses as D  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails += 1


def no_net(*a, **k):
    raise AssertionError("network call in test")


for m in ("get", "post", "patch", "put", "delete"):
    setattr(D.requests, m, no_net)

year = int(D.today_iso()[:4])
base = {"kind": "quick-issue", "application_id": "DOG-20261228-51", "license_year": str(year + 1), "tag_number": "2058",
        "timing": "ontime", "owner_first": "Test", "owner_last": "Person", "phone": "715-555-1212", "pet_name": "Rex",
        "spayed_neutered": "Yes", "payment_type": "Check", "check_number": "1261", "rabies_seen": True,
        "submitted": "2026-12-28 11:13"}

q, why = D.check_request(dict(base))
check(q and why is None and "mail" not in q, "no mailing address: accepted, nothing extra")

mail = {"mail_address1": "PO Box 9", "mail_address2": "", "mail_city": "Naples", "mail_state": "fl", "mail_zip": "34102"}
q, why = D.check_request(dict(base, **mail))
check(q and q.get("mail") == dict(mail, mail_state="FL"), "a full mailing address is kept, state in capitals")

for bad, words in ((dict(mail, mail_city=""), "street and a city"), (dict(mail, mail_state="F1"), "2 letters"),
                   (dict(mail, mail_zip="341"), "5 digits"), (dict(mail, mail_address1=""), "street and a city")):
    q, why = D.check_request(dict(base, **bad))
    check(q is None and words in (why or ""), f"refused: {why}")

# the register row gets the mailing columns
added, filed, posted = [], [], []
D.add_register_row = lambda token, headers, values: added.append(values) or True
D.file_request = lambda token, item, note, result: filed.append(result)
D.post_counter_notice = lambda values: posted.append(values)
D.note_stamp = lambda item: "2026-12-28 11:13"
req, _ = D.check_request(dict(base, **mail))
rows = []
D.quick_issue("tok", [], rows, req, {"name": "request-x.json"}, {})
v = added[0] if added else {}
check(v.get("mail_address1") == "PO Box 9" and v.get("mail_city") == "Naples" and v.get("mail_state") == "FL" and v.get("mail_zip") == "'34102",
      "the new register row has the mailing address (ZIP kept as text)")
check(rows and rows[0].get("mail_zip") == "34102" and D.has_mailing(rows[0]) and "PO Box 9" in D.mailing_address(rows[0]),
      "the run's own copy of the row mails to the PO box")
added.clear(); rows.clear()
req, _ = D.check_request(dict(base, application_id="DOG-20261228-52"))
D.quick_issue("tok", [], rows, req, {"name": "request-y.json"}, {})
check(added and not added[0].get("mail_address1") and not D.has_mailing(rows[0]), "without one, the mailing columns stay blank")

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
