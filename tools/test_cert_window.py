"""Checks: a "Mail it to me" dog certificate fits a standard window #10 envelope (Dec 28, 2026).
No network. Run: python tools/test_cert_window.py"""
import importlib.util
import io
import os
import subprocess
import sys
import tempfile

import pdfplumber

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import dog_licenses as D  # noqa: E402

fails = 0
IN = 72


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails += 1


def words(pdf):
    with pdfplumber.open(io.BytesIO(pdf)) as p:
        return p.pages[0].extract_words(keep_blank_chars=True, x_tolerance=2)


D.SIGNATURE["name"] = "Luke Huybrecht"
base = dict(application_id="DOG-20261228-51", license_year="2027", tag_number="2058", owner_first="Bea", owner_last="Snow",
            address1="1234 Lakeshore Dr", city="Winchester", state="WI", zip="54557", phone="715-555-1212", pet_name="Rex",
            breed="Labrador Retriever", color="Black", sex="Male", spayed_neutered="Yes", chip_number="985112003456789",
            rabies_expiration="2028-01-01", veterinarian="Northwoods Vet", vaccine_mfr="Zoetis", vaccine_serial="A123",
            license_fee="5", total_due="5", issued_date="2026-12-28", tag_delivery="Mail")
mail = dict(mail_address1="PO Box 9", mail_city="Naples", mail_state="FL", mail_zip="'34102")
worst = dict(base, **dict(mail, mail_address1="12345 North Winchester Lake Shore Road"), address2="Unit 12", mail_address2="Apt 3B",
             breed="Labrador Retriever and German Shorthaired Pointer mix", late_fee="10", total_due="15",
             veterinarian="Northwoods Veterinary Clinic of Vilas County", owner_last="Snow-Wintergreen-Hollingsworth")


def in_window(ws, lines):
    found = [w for w in ws if w["top"] < D.FOLD_IN * IN and any(w["text"].strip() == t for t in lines)]
    ok = len(found) == len(lines) and all(
        D.WINDOW_LEFT_IN * IN <= w["x0"] and w["x1"] <= D.WINDOW_RIGHT_IN * IN and
        D.WINDOW_TOP_IN * IN <= w["top"] and w["bottom"] <= D.WINDOW_BOTTOM_IN * IN for w in found)
    return ok, found


# 1. mailing address in the window
r = dict(base, **mail)
pdf = D.build_certificate(r)
ws = words(pdf)
ok, _ = in_window(ws, ["Bea Snow", "PO Box 9", "Naples, FL 34102"])
check(D.LAYOUT["windowed"] and ok, "Mail it to me: name and mailing address sit inside the window")
ret = [w for w in ws if w["text"].startswith("Town of Winchester") and w["top"] > 1.5 * IN and w["bottom"] < 3.5 * IN]
check(ret and D.WINDOW_TOP_IN * IN <= ret[0]["top"] and ret[0]["bottom"] <= D.WINDOW_BOTTOM_IN * IN,
      "the return address line shows in the window too")
check(all(abs((w["x0"] + w["x1"]) / 2 - D.WINDOW_CENTER_X_IN * IN) < 2 for w in ws
          if w["top"] < D.FOLD_IN * IN and w["text"] in ("Bea Snow", "PO Box 9", "Naples, FL 34102")), "every address line is centered")
panel_top = 11 * IN - (D.LAYOUT["panel"][1] + D.LAYOUT["panel"][3])
check(panel_top > D.FOLD_IN * IN, "the certificate starts below the first fold, so it stays inside the folded page")

# 2. no mailing address: home address in the window
pdf = D.build_certificate(dict(base))
ok, _ = in_window(words(pdf), ["Bea Snow", "1234 Lakeshore Dr", "Winchester, WI 54557"])
check(ok, "no mailing address: the home address goes in the window")

# 3. the longest case still fits
pdf = D.build_certificate(worst)
ws = words(pdf)
ok, found = in_window(ws, ["Bea Snow-Wintergreen-Hollingsworth", "12345 North Winchester Lake Shore Road", "Apt 3B", "Naples, FL 34102"])
check(ok, "long name, long street and a unit: four lines, all inside the window")
L = D.LAYOUT
check(L["left_lowest"] > L["signature_top"] and L["right_lowest"] > L["application_top"],
      f"long entries still clear the signature ({(L['left_lowest'] - L['signature_top']) / IN:.2f} in) "
      f"and the application number ({(L['right_lowest'] - L['application_top']) / IN:.2f} in)")
check(min(w["bottom"] for w in ws) and max(w["bottom"] for w in ws) < 11 * IN - 0.3 * IN, "nothing runs into the bottom margin")

# 4. counter and pick-up certificates are unchanged
src = subprocess.run(["git", "-C", ROOT, "show", "origin/main:dog_licenses.py"], capture_output=True, text=True).stdout
if src:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "dog_licenses_main.py")
        open(path, "w").write(src)
        spec = importlib.util.spec_from_file_location("dog_licenses_main", path)
        M = importlib.util.module_from_spec(spec)
        cwd = os.getcwd()
        os.chdir(ROOT)
        spec.loader.exec_module(M)
        M.SIGNATURE["name"] = "Luke Huybrecht"
        for choice in ("Counter", "Pick up", ""):
            rr = dict(base, **mail, tag_delivery=choice)
            a = [(w["text"], round(w["x0"]), round(w["top"])) for w in words(D.build_certificate(rr))]
            b = [(w["text"], round(w["x0"]), round(w["top"])) for w in words(M.build_certificate(rr))]
            check(a == b and not D.LAYOUT["windowed"], f"{choice or 'no choice'}: same certificate as before")
        os.chdir(cwd)
else:
    print("skip: origin/main not available")

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
