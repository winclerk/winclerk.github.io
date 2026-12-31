"""Two-digit application numbers (Luke, Dec 27 2026): dog and license numbers end in two digits,
old numbers stay valid, and a second application that draws a number already used that day is
renumbered before its confirmation goes out. Run: python tools/test_two_digit_ids.py"""
import contextlib, io, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("DRY_RUN", "0")
import dog_licenses as D
import licenses as L

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

# ── dog numbers ───────────────────────────────────────────────────────
check("dog: new and old numbers are valid", all(D.APP_ID_RE.match(x) for x in ("DOG-20261227-07", "DOG-20261227-AB12")))
check("dog: Hub request and scan names with a two-digit number are read",
      D.REQUEST_NAME_RE.match("request-DOG-20261227-07-1798000000000.json") and D.SCAN_NAME_RE.match("scan-DOG-20261227-07-1798000000000.jpg"))
check("dog: a number with letters in a two-digit spot is refused", not D.APP_ID_RE.match("DOG-20261227-7A"))
rows = [{"application_id": "DOG-20261227-%02d" % n} for n in range(99)]
check("dog: the free number is the one left", D.free_dog_id("DOG-20261227-05", rows) == "DOG-20261227-99")

WRITES, RENAMES = [], []
D.write_cells = lambda token, headers, app_id, upd: WRITES.append((app_id, upd)) or True
D.rename_dog_files = lambda token, row, old, new: RENAMES.append((old, new))
reg = [  # newest first, as the register lists them
    {"application_id": "DOG-20261227-07", "owner_last": "Newer", "confirmation_sent": ""},
    {"application_id": "DOG-20261227-31", "owner_last": "Other", "confirmation_sent": ""},
    {"application_id": "DOG-20261227-07", "owner_last": "Older", "confirmation_sent": "2026-12-27 09:00"}]
with contextlib.redirect_stdout(io.StringIO()):
    D.renumber_duplicates("tok", [], reg)
check("dog: the newer of two matching numbers is renumbered, the older keeps it",
      reg[2]["application_id"] == "DOG-20261227-07" and reg[0]["application_id"] != "DOG-20261227-07"
      and reg[0]["application_id"].startswith("DOG-20261227-") and len(WRITES) == 1 and RENAMES[0][0] == "DOG-20261227-07")
check("dog: the new number is not one already taken", reg[0]["application_id"] not in ("DOG-20261227-31", "DOG-20261227-07"))
html = D.confirmation_email(dict(reg[0], owner_first="Pat", pet_name="Rex"))
check("dog: the confirmation shows the new number and the one the website showed",
      reg[0]["application_id"] in html and "DOG-20261227-07" in html)
items = D.clerk_items([], {}, D.chicago_now())
check("dog: the Clerk is told about the renumbering", any(k.startswith("renumbered:") for k, _, _ in items))
WRITES.clear()
reg2 = [{"application_id": "DOG-20261227-07", "confirmation_sent": "2026-12-27 10:00"},
        {"application_id": "DOG-20261227-07", "confirmation_sent": "2026-12-27 09:00"}]
with contextlib.redirect_stdout(io.StringIO()):
    D.renumber_duplicates("tok", [], reg2)
check("dog: nothing is renumbered once its confirmation went out", not WRITES)

# ── license numbers ───────────────────────────────────────────────────
import re
rid = re.compile(r"^[A-Z]{3}-" + L.ID_TAIL + r"$")
check("license: new two-digit numbers and the older ones are valid",
      all(rid.match(x) for x in ("OPR-261227-07", "ACC-20261227-07", "OPR-261218-KM", "ACC-20261218-AB12", "STR-261231-07")))
new = L.fresh_id("OPR-261227-07", [{"application_id": "OPR-261227-07"}])
check("license: a clashing number gets two free digits", re.match(r"^OPR-261227-\d{2}$", new) and new != "OPR-261227-07")
new = L.fresh_id("ACC-20261227-07", [{"application_id": "ACC-20261227-%02d" % n} for n in range(100)])
check("license: three digits once a day has all 100", re.match(r"^ACC-20261227-\d{3}$", new) is not None)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
