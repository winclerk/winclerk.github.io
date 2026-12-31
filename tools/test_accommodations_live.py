"""Accommodations permits going live (Luke, Dec 31 2026): authorization numbers like 2027-01 that start
over each permit year, the check memo line in the confirmation email, and the paper-application copy check
using the property and owner email (the Clerk Hub's new Accommodations section).
Run: python tools/test_accommodations_live.py"""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import licenses as L
from license_types import LICENSE_TYPES

acc = LICENSE_TYPES["accommodations"]
fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

# ── authorization numbers ─────────────────────────────────────────────
fmt = lambda seq, y: acc["number_format"].format(seq=seq, yy=y[-2:], yyyy=y, issued_yyyy=y, start=int(y) - 1)
seq = L.next_number(acc, [], {"license_year": "2027"})
check("first 2027 permit is 2027-01", seq == 1 and fmt(seq, "2027") == "2027-01")
rows = [{"license_year": "2027", "authorization_number": "2027-01"}, {"license_year": "2027", "authorization_number": "2027-02"}]
check("next 2027 permit is 2027-03", fmt(L.next_number(acc, rows, {"license_year": "2027"}), "2027") == "2027-03")
check("2028 starts over at 2028-01", fmt(L.next_number(acc, rows, {"license_year": "2028"}), "2028") == "2028-01")
check("a 2026 permit waits for the Clerk (no starting number)", L.next_number(acc, [], {"license_year": "2026"}) is None)
check("number pattern reads 2027-12", re.match(acc["number_regex"], "2027-12").group(1) == "12")

# ── memo line in the confirmation email ───────────────────────────────
row = {"application_id": "ACC-20261231-07", "license_year": "2027", "property_name": "X", "property_address": "1 Lake Rd",
       "fee": "25", "owner_name": "Pat"}
check("mail: asks for the number in the memo line",
      "ACC-20261231-07, in its memo line" in L.confirmation_email(acc, dict(row, payment_type="Mail (cash or check)")))
check("drop off: asks for the number in the memo line",
      "ACC-20261231-07, in its memo line" in L.confirmation_email(acc, dict(row, payment_type="Drop off (cash or check)")))
check("online: no memo line", "memo line" not in L.confirmation_email(acc, dict(row, payment_type="Online (QuickBooks)")))

# ── paper applications from the Hub ───────────────────────────────────
fields = dict(license_year="2027", application_type="New", property_name="Loon Cottage", property_address="9 Shore Rd",
              owner_name="Ann Owner", owner_mailing="PO Box 2", owner_email="ann@example.com", owner_phone="715-555-0101",
              legal_org="LLC", seller_permit="456-1", trh_permit="TRH-1", trh_license="TRL-1", marketplace="No", marketplaces="",
              agent_name="Ann Owner", agent_address="PO Box 2", agent_phone="715-555-0101", agent_email="ann@example.com",
              pay_plan="Mail", notes="")
probs = L.check_application({"license_type": "accommodations", "application_id": "ACC-20261231-07", "fields": fields}, paper=True)[3]
check("the Hub's paper fields are accepted", not probs)
class Reg:
    def __init__(self, rows): self.rows = {"accommodations": rows}
note = {"kind": "paper-application", "application_id": "ACC-20261231-07", "received": L.today().isoformat(),
        "fields": fields, "scan": "x", "files": {}}
same = [{"source": "Paper", "property_address": "9 Shore Rd", "owner_email": "ann@example.com",
         "submitted": L.today().isoformat(), "application_id": "ACC-20261231-03"}]
res = L.paper_application(None, Reg(same), "accommodations", acc, "ACC-20261231-07", note, [])
check("the same paper application twice is caught", res == "not changed: already in the register as ACC-20261231-03")
other = [dict(same[0], property_address="1 Other Rd", owner_email="z@example.com")]
res = L.paper_application(None, Reg(other), "accommodations", acc, "ACC-20261231-07", note, [])
check("another property that day isn't taken for a copy", "already in the register" not in res)

# ── Short Term Rental License wording and the Treasurer as contact (Luke, Dec 31 2026) ──
check("named Short Term Rental License", acc["name"] == "Short Term Rental License")
c = L.contact(acc)
check("contact is the Treasurer", c["phone"] == "608-772-2671" and c["email"] == "John@winchester.wi.gov")
for label, html in [("confirmation", L.confirmation_email(acc, dict(row, payment_type="Online (QuickBooks)"))),
                    ("approved", L.issued_email(acc, {"license_year": "2027", "property_name": "X", "authorization_number": "2027-01", "expires": "2027-12-31"})),
                    ("renewal", L.renewal_email(acc, {"property_name": "X", "expires": "2027-12-31", "authorization_number": "2027-01"}, 2028))]:
    check(label + " email names the Treasurer's phone and email, not the Clerk's",
          "608-772-2671" in html and "John@winchester.wi.gov" in html and "686-2123" not in html and "clerk@" not in html)
    check(label + " email has no accommodations or room tax wording", not re.search(r"(?i)accommodation|room tax", html))
    check(label + " email says license, not permit or authorization", not re.search(r"(?i)permit\b|authoriz", html))
op = LICENSE_TYPES["operator"]
oh = L.confirmation_email(op, {"application_id": "OPR-261231-07", "license_year": "2027", "name": "Pat", "fee": "20"})
check("operator's emails keep the Clerk's contact", "715-686-2123" in oh and "608-772-2671" not in oh)

# ── the license document emailed with the approved application (Luke, Dec 31 2026) ──
check("license_doc is the Short-Term Rental License", acc.get("license_doc") == "str_license")
check("approved email says a formal copy comes in the mail",
      "formal, complete copy of your license in the mail" in L.issued_email(acc, {"license_year": "2027", "property_name": "X",
                                                                                  "authorization_number": "2027-01", "expires": "2027-12-31"}))
sig = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "forms", "operator", "winchester-logo.png"), "rb").read()
L.SIGNATURE["treasurer_png"] = sig
lrow = {"authorization_number": "2027-01", "owner_name": "Ann Owner", "property_name": "Loon Cottage",
        "property_address": "9 Shore Rd, Winchester, WI 54557", "issued_date": "2027-01-04", "expires": "2027-12-31",
        "license_year": "2027", "fee": "25"}
pdf = L.license_doc(acc, lrow)
check("license PDF is made", bool(pdf) and pdf[:5] == b"%PDF-")
try:
    from pypdf import PdfReader
    import io as _io
    txt = PdfReader(_io.BytesIO(pdf)).pages[0].extract_text()
    for want in ("SHORT-TERM RENTAL LICENSE", "2027-01", "Ann Owner", "Loon Cottage", "9 Shore Rd", "Winchester, WI 54557",
                 "January 4, 2027", "$25", "66.0615", "Ordinance 2026-08", "TOWN TREASURER", "608-772-2671"):
        check("license shows " + want, want in txt)
    check("license has no liquor statutes", "125." not in txt)
except ImportError:
    print("SKIP pypdf not installed")
check("operator licenses get no extra document", L.license_doc(op, {}) is None)

# ── no online payment for anything Short Term Rental (Luke, Dec 31 2026) ──
check("no QuickBooks pay link", not acc.get("pay_link"))
for plan in ("Mail (cash or check)", "Drop off (cash or check)", "", "Online (QuickBooks)"):
    h = L.confirmation_email(acc, dict(row, payment_type=plan))
    check(f"confirmation ({plan or 'no plan'}) has no online payment", not re.search(r"(?i)quickbooks|pay the .* online|intuit", h))
check("mail: goes to the Town Treasurer", "the Town Treasurer, 7228 County Hwy W" in L.confirmation_email(acc, dict(row, payment_type="Mail (cash or check)")))
check("no plan: asks for cash or check", "cash or check" in L.confirmation_email(acc, dict(row, payment_type="")))
check("an application can't choose Online", "Online" not in dict((k, o) for k, _, _, _, o in acc["fields"])["pay_plan"])
check("expected payment is never QuickBooks", L.expected_payment(acc, "Online", 25) == "")
check("Hub can't mark it paid with QuickBooks",
      L.check_request({"kind": "mark-paid", "application_id": "ACC-20261231-07", "payment_type": "QuickBooks"}, "ACC-20261231-07", acc)[0] is None)
check("Hub can mark it paid with cash",
      L.check_request({"kind": "mark-paid", "application_id": "ACC-20261231-07", "payment_type": "Cash"}, "ACC-20261231-07", acc)[0] is not None)
check("operator still takes QuickBooks",
      L.check_request({"kind": "mark-paid", "application_id": "OPR-261231-07", "payment_type": "QuickBooks"}, "OPR-261231-07", op)[0] is not None)

# ── STR- application numbers and the mailed copy (Luke, Dec 31 2026) ──
check("prefix is STR", acc["prefix"] == "STR" and "ACC" in acc.get("old_prefixes", []))
def probs_for(app_id):
    return L.check_application({"license_type": "accommodations", "application_id": app_id, "fields": fields}, paper=True)[3]
check("STR-261231-07 is accepted", not probs_for("STR-261231-07"))
check("old ACC-20261231-07 is still accepted", not probs_for("ACC-20261231-07"))
check("OPR number is refused for this license", bool(probs_for("OPR-261231-07")))
check("register gets license_pdf and mailed", {"license_pdf", "mailed"} <= set(L.columns_for(acc)))
check("operator register doesn't", not ({"license_pdf", "mailed"} & set(L.columns_for(op))))
req, why = L.check_request({"kind": "mailed", "application_id": "STR-261231-07", "date": L.today().isoformat()}, "STR-261231-07", acc)
check("mailed note is accepted", req is not None and why is None)
check("mailed note refused for operator", L.check_request({"kind": "mailed", "application_id": "OPR-261231-07"}, "OPR-261231-07", op)[0] is None)
upd, res = L.apply_request({"status": "Issued", "clerk_notes": ""}, req, acc)
check("mailed is recorded", upd and upd["mailed"].startswith("Mailed ") and res == "done: mailed recorded")
check("mailed twice isn't", L.apply_request({"status": "Issued", "mailed": "Mailed 2027-01-05"}, req, acc)[0] is None)
check("mailed before approval isn't", L.apply_request({"status": "Received"}, req, acc)[0] is None)
class R2:
    def __init__(self, rows): self.rows = {"accommodations": rows}
w = L.waiting_items(R2([{"application_id": "STR-261231-07", "status": "Issued", "license_sent": "x"}]))
check("approved and not mailed shows as ready to mail", w and "Ready to mail" in w[0][2])
check("mailed doesn't", not L.waiting_items(R2([{"application_id": "STR-261231-07", "status": "Issued", "license_sent": "x", "mailed": "Mailed 2027-01-05"}])))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
