"""Checks: every dog certificate fits the Town's double-window #10 envelope (Dec 28, 2026; moved Dec 30).
No network. Run: python tools/test_cert_window.py"""
import io
import os
import sys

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


def lower_window():
    l, t, w, h = D.window_on_page(D.LOWER_WINDOW)
    l -= D.TO_LEFT_IN                     # Luke's Dec 30 test print: address 1/2 in further left
    return (l + D.SLIDE_IN) * IN, t * IN, (l + w - D.SLIDE_IN) * IN, (t + h) * IN   # x0, top, x1, bottom


def in_window(ws, lines):
    x0, top, x1, bottom = lower_window()
    found = [w for w in ws if 1.5 * IN < w["top"] < D.FOLD_IN * IN and any(w["text"].strip() == t for t in lines)]
    ok = len(found) == len(lines) and all(x0 <= w["x0"] and w["x1"] <= x1 and top <= w["top"] and w["bottom"] <= bottom
                                          for w in found)
    return ok, found


def centred_left_aligned(found):
    x0, top, x1, bottom = lower_window()
    lefts = {round(w["x0"], 1) for w in found}
    block_mid = (min(w["x0"] for w in found) + max(w["x1"] for w in found)) / 2
    mid_y = (min(w["top"] for w in found) + max(w["bottom"] for w in found)) / 2
    return len(lefts) == 1 and abs(block_mid - (x0 + x1) / 2) < 2 and abs(mid_y - (top + bottom) / 2) < 4


# 1. mailing address in the lower window
r = dict(base, **mail)
pdf = D.build_certificate(r)
ws = words(pdf)
ok, found = in_window(ws, ["Bea Snow", "PO Box 9", "Naples, FL 34102"])
check(ok, "Mail it to me: name and mailing address sit inside the lower window")
check(ok and centred_left_aligned(found), "the address lines are left-aligned and the block is centered both ways")
l, t, w, h = D.window_on_page(D.UPPER_WINDOW)
t += D.HEADER_DOWN_IN                     # Luke's Dec 30 test print: header 3/4 in further down
B = D.RETURN_BOX
check(l + D.SLIDE_IN <= B["left"] and B["right"] <= l + w - D.SLIDE_IN and t <= B["top"] and B["bottom"] <= t + h
      and B["top"] >= 0.25, "the return address fits the upper window and stays clear of the paper's edge")
ret = [x for x in ws if x["text"] in ("TOWN OF WINCHESTER", "7228 County Hwy W", "Winchester, WI 54557") and x["top"] < 2.0 * IN]
check(len(ret) == 3, "the return address reads Town of Winchester, 7228 County Hwy W, Winchester, WI 54557")
title = [x for x in ws if "Dog License" in x["text"] and x["top"] < D.FOLD_IN * IN]
check(title and title[0]["x0"] > (l + w) * IN, "the title and tag number stay right of the upper window")
panel_top = 11 * IN - (D.LAYOUT["panel"][1] + D.LAYOUT["panel"][3])
check(panel_top > D.FOLD_IN * IN, "the certificate starts below the first fold, so it stays inside the folded page")

check(abs(B["top"] - (0.28 + 0.5)) < 1e-6, "the return address and logo print 1/2 in lower than the Dec 28 layout (Dec 30)")
addr_left = min(x["x0"] for x in found) / IN if found else 0
old_left = D.window_on_page(D.LOWER_WINDOW)[0] + (D.LOWER_WINDOW[2] - (max(x["x1"] for x in found) - min(x["x0"] for x in found)) / IN) / 2
check(abs(addr_left - (old_left - 0.5)) < 0.02, "the owner's address prints 1/2 in further left than before (Dec 30)")
check(B["bottom"] * IN < min(x["top"] for x in found), "the return address stays above the owner's address")
check(min(x["x0"] for x in ws) >= 0.25 * IN and min(x["top"] for x in ws) >= 0.25 * IN, "no text within 1/4 in of the paper's left or top edge")

# 2. no mailing address: home address in the window
pdf = D.build_certificate(dict(base))
ok, _ = in_window(words(pdf), ["Bea Snow", "1234 Lakeshore Dr", "Winchester, WI 54557"])
check(ok, "no mailing address: the home address goes in the window")

# 3. the longest case still fits
pdf = D.build_certificate(worst)
ws = words(pdf)
ok, found = in_window(ws, ["Bea Snow-Wintergreen-Hollingsworth", "12345 North Winchester Lake Shore Road", "Apt 3B", "Naples, FL 34102"])
check(ok and centred_left_aligned(found), "long name, long street and a unit: four lines, all inside the window, still centered")
L = D.LAYOUT
check(L["left_lowest"] > L["signature_top"] and L["right_lowest"] > L["application_top"],
      f"long entries still clear the signature ({(L['left_lowest'] - L['signature_top']) / IN:.2f} in) "
      f"and the application number ({(L['right_lowest'] - L['application_top']) / IN:.2f} in)")
check(max(w["bottom"] for w in ws) < 11 * IN - 0.3 * IN, "nothing runs into the bottom margin")

# 4. counter, pick-up and no-choice certificates use the same layout
for choice in ("Counter", "Pick up", ""):
    ws = words(D.build_certificate(dict(base, **mail, tag_delivery=choice)))
    ok, found = in_window(ws, ["Bea Snow", "PO Box 9", "Naples, FL 34102"])
    check(ok and centred_left_aligned(found), f"{choice or 'no choice'}: same double-window layout")

# 5. fold marks are short ticks at the two folds
check(abs(D.FOLD_MARK_IN - 0.075) < 1e-9, "fold marks are 0.075 in long (a quarter of the first ones)")

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
