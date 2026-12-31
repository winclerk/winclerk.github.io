"""
license_types.py: the settings for each Town license that licenses.py handles.

Each entry describes one license: the questions the website form asks, the files
it needs, the fee and pay link, when it expires, what the Town must check before
it is issued, and how its number looks. licenses.py does the rest the same way
for every license, the way dog_licenses.py does it for dogs.

To add a license later: copy a block, change it, set "enabled": True, and add its
website form. Nothing here is secret (this repository is public).

Sources for the accommodations settings:
  - Ordinance 2026-08, Short Term Rental Tax (adopted Nov 9, 2026 as "Accommodations Tax"; effective Dec 9, 2026;
    Luke, Dec 31, 2026: the ordinance's name is being updated to Short Term Rental Tax):
    $25 initial and annual renewal fee, one license per place of business, calendar
    year licenses that end Dec 31, renew before Dec 15.
  - Application for Accommodation Tax Authorization, Revision 2 July 2025
    (forms/RoomTaxPermit_rev2-2025.pdf): the questions, the three copies to attach,
    and "The Clerk and Treasurer will review the form for completeness, assign an
    authorization number and return a copy of the form to the owner."
"""

LICENSE_TYPES = {
    "accommodations": {
        "enabled": True,
        # Application numbers STR-YYMMDD-NN (Luke, Dec 31, 2026: "STR-xxxxxx-xx instead of ACC").
        # Numbers already given out (ACC-20261227-07, ACC-20261218-AB12) stay valid.
        "prefix": "STR",
        "old_prefixes": ["ACC"],
        # Short Term Rental wording in place of "accommodations tax" and "room tax", and "license" in place
        # of "permit" and "authorization" (Luke, Dec 31, 2026). The register sheet, table, folder and its
        # authorization_number column keep their old names so nothing already saved moves.
        "name": "Short Term Rental License",
        "short": "Short Term Rental license",
        "year_label": "License year",
        "number_label": "License number",
        "issued_headline": "Your Short Term Rental License is approved",
        "review_text": "The Town Clerk and Treasurer will review your application and attachments. Once it's "
                       "approved, you'll get an email with your license number and a copy of the approved form.",
        # Who owners contact about it: the Town Treasurer, in emails, the email reply address and the
        # paper form (Luke, Dec 31, 2026). FOLLOW UP: switch back to the Clerk's details once the Clerk
        # and Treasurer positions are combined (delete this "contact" entry to use the Clerk's again).
        "contact": {"title": "the Town Treasurer", "phone": "608-772-2671", "email": "John@winchester.wi.gov"},
        # The license itself (str_license.py, the gold version of the liquor license, signed by the
        # Treasurer) is emailed with the approved application; the Clerk mails a formal copy with the
        # Town seal (Luke, Dec 31, 2026). Delete "license_doc" to send only the approved application.
        "license_doc": "str_license",
        # The Clerk also mails a formal copy (Luke, Dec 31, 2026): the Clerk Hub lists approved licenses
        # to print and mail, like dog licenses, and records the mailing ("mailed" note). Adds the
        # register columns license_pdf (link to the license PDF) and mailed.
        "mail_copy": True,
        "issued_attached": ("Your Short Term Rental License and your approved application are attached. "
                            "You'll also receive a formal, complete copy of your license in the mail."),
        "issued_note": "Please put your license number on each quarterly Short Term Rental return. "
                       "Returns and payment go to the Town Treasurer.",
        "sheet": "Accommodations",                # sheet and table in License Register.xlsx
        "table": "AccommodationsPermits",
        "folder": "Accommodations",               # License Applications/<folder>/<year>/
        "apply_url": "https://winchesterwi.com/your-government/short-term-rental/",
        "fee": 25.00,
        # No online payment for anything Short Term Rental (Luke, Dec 31, 2026): mail or drop off only.
        # No "pay_link"; the Clerk Hub marks these paid by cash or check only ("pay_methods").
        "pay_methods": ["Cash", "Check"],
        "pay_offline": {"methods": "cash or check, mailed or dropped off", "payee": "the Town of Winchester",
                        "address": "the Town Treasurer, 7228 County Hwy W, Winchester, WI 54557"},
        # License year = calendar year. Applications from this date on are for next year.
        "term": {"kind": "calendar", "next_year_from": (12, 1)},
        # Renewal reminder: emailed to every holder of an issued permit that ends
        # this year who has not applied for next year yet.
        "renewal_notice": (11, 15),                 # Nov 15
        "renewal_deadline_text": "December 15",
        # Who must sign off before the permit is issued (a date or initials in each
        # column). payment_status = Paid is always required too.
        "checks": [
            ("clerk_validated", "Clerk validation"),
            ("treasurer_validated", "Treasurer validation"),
        ],
        # Authorization numbers like 2027-01: the permit year, then a count in the order
        # permits are issued, starting over each permit year (Luke, Dec 31, 2026: "2027-01").
        # first_number = {year: first count} for the year this system started in; later
        # years start at 01 by themselves.
        "number_column": "authorization_number",
        "number_format": "{yyyy}-{seq:02d}",
        "number_regex": r"^\d{4}-(\d+)$",
        "number_per_year": True,
        "first_number": {"2027": 1},
        # What the owner gets when it's issued: a copy of the form with the Town's
        # section filled in (the form's own instructions).
        "issue_docs": ["form"],
        # Same property and owner = a renewal of the same permit
        "renewal_key": ["property_address", "owner_email"],
        "email_field": "owner_email",
        "greeting_field": "owner_name",
        "title_field": "property_name",
        "fields": [
            # key, label, kind, required, max length / options
            ("license_year",      "License year",                          "year",   True,  None),
            ("application_type",  "New or renewal",                       "choice", True,  ["New", "Renewal"]),
            ("property_name",     "Name of property to be rented",        "text",   True,  120),
            ("property_address",  "Physical address of rental property",  "text",   True,  200),
            ("owner_name",        "Name of owner",                        "text",   True,  120),
            ("owner_mailing",     "Mailing address of owner",             "text",   True,  200),
            ("owner_email",       "E-mail address of owner",              "email",  True,  120),
            ("owner_phone",       "Phone number of owner",                "phone",  True,  30),
            ("legal_org",         "Legal organization",                   "choice", True,  ["Sole proprietorship", "Partnership", "Corporation", "LLC"]),
            ("seller_permit",     "Wisconsin Seller Permit #",            "text",   True,  40),
            ("trh_permit",        "Vilas County Tourist Rooming House Permit # (Planning and Zoning)", "text", True, 40),
            ("trh_license",       "Vilas County Tourist Rooming House License # (Health Department)",  "text", True, 40),
            ("marketplace",       "Do you use a marketplace",             "choice", True,  ["Yes", "No", "Sometimes"]),
            ("marketplaces",      "If so, which companies",               "text",   False, 200),
            ("agent_name",        "Name of resident agent",               "text",   True,  120),
            ("agent_address",     "Address of resident agent",            "text",   True,  200),
            ("agent_email",       "E-mail address of resident agent",     "email",  False, 120),
            ("agent_phone",       "Phone number of resident agent",       "phone",  True,  30),
            ("certify",           "Certification",                        "check",  True,  None),
            ("signed_name",       "Signature of owner (typed name)",      "text",   True,  120),
            ("signature_method",  "How the owner signed",                 "choice", False, ["Typed", "Drawn"]),
            # "How will you pay?" on the website form; saved as the expected payment_type (Luke, Dec 19, 2026)
            ("pay_plan",          "How the owner will pay",               "choice", False, ["Mail", "Drop off"]),
            ("notes",             "Notes for the Clerk",                  "text",   False, 500),
        ],
        "attachments": [
            # key, label, required
            ("seller_permit_copy", "Copy of Wisconsin Seller Permit", True),
            ("trh_permit_copy",    "Copy of Vilas County Tourist Rooming House Permit or application", True),
            ("trh_license_copy",   "Copy of Vilas County Tourist Rooming House License or application", True),
            # A signature drawn with a finger on a phone or tablet (website version 2): printed on the form
            ("signature",          "Signature", False),
        ],
        # The application of record (Luke, Dec 20, 2026: "update them all"): the paper form from
        # paper_forms.py with the answers printed in its boxes. licenses.fill_paper reads the box
        # names from the PDF itself, so a rebuilt paper form needs no new positions here.
        # To go back to the older form below, delete this "paper_pdf" entry.
        "paper_pdf": {
            "file": "forms/paper/Accommodations-Permit-Application.pdf",
            # box name in the PDF -> register column
            "text": {"property_name": "property_name", "property_address": "property_address",
                     "owner_name": "owner_name", "owner_mailing": "owner_mailing", "owner_email": "owner_email",
                     "seller_permit": "seller_permit", "trh_permit": "trh_permit", "trh_license": "trh_license",
                     "marketplaces": "marketplaces", "agent_name": "agent_name", "agent_address": "agent_address",
                     "agent_email": "agent_email", "notes": "notes", "printed_name": "signed_name", "total": "fee"},
            # boxes split in parts (phone 715 / 555 / 0100, date MM / DD / YYYY)
            "comb": {"owner_phone": ("owner_phone", "phone"), "agent_phone": ("agent_phone", "phone"),
                     "date": ("submitted", "date")},
            # check boxes: box name -> (column, {answer: words after the colon in the box's name})
            "choice": {"kind": ("application_type", {"New": "New", "Renewal": "Renewal"}),
                       "legal_org": ("legal_org", None), "marketplace": ("marketplace", None),
                       "pay": ("pay_plan", {"Mail": "Mail cash or check", "Drop off": "Drop off cash or check"})},
            # boxes checked on every online application (the website requires all three copies)
            "always": ["seller_permit_copy", "trh_permit_copy", "trh_license_copy", "fee"],
        },
        # The older form of record: the Town's 2025 PDF with the answers printed on it.
        "form_pdf": {
            "file": "forms/RoomTaxPermit_rev2-2025.pdf",
            "page": 0,
            # field -> (x, y_top_of_line) in PDF points from the top-left; text sits on the line
            "text": {
                "property_name":    (250, 226),
                "property_address": (250, 251),
                "owner_name":       (250, 263),
                "owner_mailing":    (250, 276),
                "owner_email":      (250, 288),
                "owner_phone":      (250, 301),
                "seller_permit":    (250, 362),
                "trh_permit":       (250, 424),
                "trh_license":      (250, 485),
                "marketplaces":     (250, 510),
                "agent_name":       (250, 547),
                "agent_address":    (250, 560),
                "agent_email":      (250, 573),
                "agent_phone":      (250, 585),
                "_signature":       (250, 659),
                "_signed_date":     (250, 684),
                "_clerk":           (287, 731),
                "_treasurer":       (287, 743),
                "_number":          (287, 755),
            },
            # choice field -> {option: (x0, x1, y_top, y_bottom)} ovals drawn around the answer
            "circle": {
                "legal_org": {
                    "Sole proprietorship": (251.3, 345.5, 315.1, 326.1),
                    "Partnership":         (357.7, 414.7, 315.1, 326.1),
                    "Corporation":         (426.8, 486.6, 315.1, 326.1),
                    "LLC":                 (496.0, 517.3, 315.1, 326.1),
                },
                "marketplace": {
                    "Yes":       (251.3, 268.6, 486.2, 497.2),
                    "No":        (280.7, 295.9, 486.2, 497.2),
                    "Sometimes": (305.3, 358.5, 486.2, 497.2),
                },
            },
        },
    },

    # Operator's (bartender) license. Sources:
    #   - Ordinance 2022-02: the Clerk issues it on a complete application and the fee,
    #     once the applicant meets s. 125.04(5); licenses end June 30.
    #   - Town Fee Schedule (effective July 15, 2026): Operator's License $20.00
    #     (prorated to June 30 of upcoming year).
    #   - forms/OperatorLicenseApplication_2022.pdf: the Town's application (the online
    #     form asks the same questions; Social Security numbers are called in and written on by hand).
    #   - forms/OperatorsLicense_blank.pdf: the Town's license design, filled in at issue.
    "operator": {
        "enabled": True,
        "prefix": "OPR",                          # application numbers: OPR-261218-KM
        "name": "Operator's License",
        "short": "operator's license",
        "sheet": "Operators",
        "table": "OperatorLicenses",
        "folder": "Operators",
        "apply_url": "https://winchesterwi.com/operators-license/",
        "fee": 20.00,                             # a full year; see fee_proration
        # Prorated by month (Fee Schedule: "prorated to June 30"): $20 x the months from the
        # month applied in through June, / 12. December = 7 months = $11.67.
        "fee_proration": "monthly",
        # A full $20 fee can be paid online; prorated fees are check or cash only (Luke, Dec 17,
        # 2026). Put the Town's $20 QuickBooks link here and it shows only when the fee is $20.
        "pay_link": "https://connect.intuit.com/pay/Winchester/scs-v1-550e4acef91041d599b9cfe8fc8d99538318453c2aef421a8c29f2f06bc7c53a6dd88def06d146f89ae404ce727d1123-0?locale=EN_US&cta=copylistmultilink",
        "pay_link_full_fee_only": True,
        "pay_offline": {"methods": "check or cash", "payee": "the Town of Winchester",
                        "address": "7228 County Hwy W, Winchester, WI 54557"},
        # Social Security numbers aren't collected online; applicants call it in (Luke, Dec 17, 2026)
        "confirm_note": ("One more step: we don't collect Social Security numbers online. Please call the "
                         "Clerk's office at 715-686-2123 to provide yours so the Clerk can run the "
                         "background check."),
        # Licenses end June 30. license_year is the year it ends (2027 = July 1, 2026 to
        # June 30, 2027). Applications from July 1 on are for the next license year, so a
        # June application is for the license ending that June 30 (one month, $1.67; Luke).
        "term": {"kind": "june30", "next_year_from": (7, 1)},
        # Renewals from people who already hold a license for the current year are for the
        # next license year, at the full fee (Luke, Dec 17, 2026)
        # A renewal is someone who holds an active license now, so it's for the next license year;
        # a lapsed license is a new application (Luke, Dec 19, 2026)
        "next_year_if": {"application_kind": "Renewal"},
        "renewal_notice": None,                   # no reminder emails; set (month, day) to turn on
        "renewal_deadline_text": "June 30",
        # Issued when payment_status is Paid and the Clerk has typed a date or initials here.
        # The Social Security number is only recorded as received (a date), never stored (Luke).
        "checks": [("ssn_received", "Social Security number received"),
                   ("background_check", "Background check")],
        # Handed over in person or by mail, not emailed (Luke, Dec 17, 2026): on issue the license
        # PDF is saved for printing, the Licenses chat in Teams gets a "ready" post, and the Clerk
        # Hub records how the holder was contacted and when it was picked up or mailed.
        "handover": True,
        "contact_methods": ["Phone", "Email", "Text", "In person"],
        "handover_methods": ["Picked up", "Mailed"],
        # Where the ready-for-pickup email says to come (successor-editable)
        "pickup_place": "the Town Clerk's office at 7228 County Hwy W, Winchester, WI",
        # License numbers like 2026-17: the year it's issued, then a count in the order
        # licenses are issued, starting over on January 1. first_number = {year: next count}
        # for the year this system started in; later years start at 01 by themselves.
        "number_column": "license_number",
        "number_format": "{issued_yyyy}-{seq:02d}",
        "number_regex": r"^\d{4}-(\d+)$",
        "number_per_year": True,
        "number_series": "issue_year",
        "first_number": {"2026": 17},
        "renewal_key": ["name", "dob"],
        "email_field": "email",
        "greeting_field": "name",
        "greet_first_name": True,                    # "Hello Pat," (Luke, Dec 18, 2026)
        "title_field": "name",
        # Email wording
        "year_label": "License period",
        "email_rows": [("Application", "application_kind"), ("Name", "name"), ("Business", "employment"), ("Business address", "premises_street")],
        "premises_city": "Winchester, WI 54557",      # second address line on the license
        "no_business": ("no_business", "employment", "Not specified"),   # flag, field it fills, wording (Luke)
        "review_text": ("Once the office has received your Social Security number, the Clerk will review your "
                        "application, run a background check, and contact you to let you know how to obtain "
                        "your license."),
        "number_label": "License number",
        "issued_word": "issued",
        "issued_attached": "Your license is attached.",
        "issued_note": "",
        "issued_headline": "Your license is issued",
        "issued_subject": "Issued",
        # required can be True, False, or (field, value): required only when that answer is chosen
        "fields": [
            ("application_kind", "New application or renewal", "choice", True, ("New", "Renewal")),
            # No longer asked (renewal now means an active license); kept for older register rows,
            # and the Clerk Hub's paper entry still sends Yes for a renewal
            ("active_license", "Active license for the current license year", "choice", False, ("Yes", "No")),
            # renewals give their current license number (Luke, Dec 19, 2026); optional on the form
            ("current_license_number", "Current license number", "text", False, 20),
            ("name",        "Full name",                    "text",  True,  120),
            ("residence",   "Home address (residing at)",   "text",  True,  200),
            ("dob",         "Date of birth",                "date",  True,  18),   # 18 = youngest age
            # Someone who doesn't work at one business checks this box; the two business
            # answers are then skipped and "no_business_value" goes in the register and license.
            ("no_business", "I don't work with a specific business", "flag", False, None),
            ("employment",  "Business where you'll serve",  "text",  ("no_business", ""),  120),
            ("premises_street", "Business street address",  "text",  ("no_business", ""),  120),   # town line is fixed
            ("email",       "E-mail address",               "email", True,  120),
            ("phone",       "Phone number",                 "phone", True,  30),
            ("certify",     "Certification",                "check", True,  None),
            ("signed_name", "Signature (typed name)",       "text",  True,  120),
            ("signature_method", "How the applicant signed", "choice", False, ["Typed", "Drawn"]),
            # "How will you pay?" on the website form; saved as the expected payment_type (Luke, Dec 19, 2026)
            ("pay_plan",    "How the applicant will pay",   "choice", False, ["Online", "Mail", "Drop off"]),
            ("notes",       "Notes for the Clerk",          "text",  False, 500),
        ],
        "attachments": [
            # key, label, required: proof of training is required for new applications, optional for renewals
            ("training_proof", "Proof of training", ("application_kind", "New")),
            # A signature drawn with a finger on a phone or tablet (website version 2): printed on the form
            ("signature", "Signature", False),
        ],
        # The application of record (Luke, Dec 20, 2026: "update them all"): the paper form from
        # paper_forms.py with the answers printed in its boxes. The Social Security number boxes stay
        # blank: the Clerk writes it in when the applicant calls. To go back to the 2022 form below,
        # delete this "paper_pdf" entry.
        "paper_pdf": {
            "file": "forms/paper/Operator-License-Application.pdf",
            "text": {"current_number": "current_license_number", "name": "name", "residence": "residence",
                     "email": "email", "employment": "employment", "premises_street": "premises_street",
                     "notes": "notes", "printed_name": "signed_name", "total": "fee"},
            "comb": {"dob": ("dob", "date"), "phone": ("phone", "phone"), "date": ("submitted", "date")},
            "choice": {"kind": ("application_kind", {"New": "New application", "Renewal": "Renewal"}),
                       "pay": ("pay_plan", {"Online": "Pay online", "Mail": "Mail cash or check",
                                            "Drop off": "Drop off cash or check"})},
            "flags": {"no_business": "no_business"},
            # the month table: the month applied in, or July for a full-year fee (renewals)
            "month": "month",
        },
        # The older application of record: the Town's 2022 form (top copy) with the answers on it
        "form_pdf": {
            "file": "forms/OperatorLicenseApplication_2022.pdf",
            "page": 0,
            "crop": (0, 36, 612, 392),            # the page prints the form twice; keep the top copy
            "text": {
                "name":          (84, 114, 200),
                "residence":     (381, 114, 165),
                "_signed_day":   (387, 240, 37),
                "_signed_month": (457, 240, 52),
                "_signed_yy":    (527, 240, 13),
                "_ssn":          (344, 272, 205),
                "_location":     (72, 295, 220),
                "dob":           (350, 318, 205),
                "_signature":    (350, 352.5, 205),
                "_footer":       (72, 384, 470),
            },
            # the Social Security number line stays blank: the Clerk writes it in when the applicant calls
            "joined": {"_location": (["employment", "premises_street"], ", ", ", Winchester, WI 54557")},
            "footer_fields": [("application_id", "Online application"), ("application_kind", "Type"), ("email", "Email"), ("phone", "Phone")],
        },
        # The license sheet Luke approved Dec 17, 2026 (license_card.py, art in forms/operator/):
        # an employer copy plus two wallet cards; the card backs carry a QR code to apply_url.
        # It replaces the older design below, which is kept only for reference.
        "license_sheet": "operator",
        # The older license: the Town's design with its dotted blanks filled in (not used
        # while license_sheet is set).
        # field -> (x, y of the bottom of the line, font size, widest it can be) in points from the top-left
        "license_pdf": {
            "file": "forms/OperatorsLicense_blank.pdf",
            "text": {
                "_number":       (603, 136.3, 12, 60),
                "_issued_md":    (204, 183.3, 10, 50),
                "_issued_yy":    (272, 183.5, 11, 16),
                "name":          (143, 227.6, 11, 500),
                "_fee":          (436, 260.1, 11, 32),
                "_ends_md":      (386, 357.5, 11, 50),
                "_ends_yy":      (456, 358.3, 11, 30),
                "_issued_day":   (588, 412.9, 11, 24),
                "_issued_month": (390, 428.5, 11, 40),
                "_given_yy":     (449, 428.5, 11, 24),
            },
            # The Clerk's saved signature (same file as dog certificates) over the Clerk line:
            # (left, right, y of the line, tallest it can be). Left blank if there's no file.
            "signature": (466, 612, 452, 30),
        },
    },

    # Next, once their forms are built (see the plan on the license flows task):
    #   "picnic"    PIC  temporary Class B beer / wine (Ordinance 2026-09, state form AB-220)
    #   "liquor"    LIQ  Class B combination (Ordinance 2018-05, state forms AB-200/AB-100/AB-101)
    #   "tobacco"   TOB  cigarette, tobacco and nicotine (Ordinance 2018-04)
}
