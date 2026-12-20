"""Builds migration/manifest_forms.json: the forms and applications on
winchesterwi.com, copied into Records Archive > Documents > Town Forms (Dec 2026).

Not "Forms": every SharePoint library already has a hidden system folder by
that name (it holds the library's views), and files can't be saved in it.

Town Forms is not one of the folders sync.py publishes, so these are stored in
SharePoint without appearing on the portal. The website's own links keep
working until the site's files are removed. Names end with the month the file
was posted on the website, since the forms themselves carry no dates."""
import json

W = "https://winchesterwi.com/wp-content/uploads/"
ARC, LIB = "/sites/RecordsArchive", "Shared Documents"
FORMS = "Town Forms"
CHECK = "Town Forms/Check - 2023 uploads, town not confirmed"

entries = []


def add(src, folder, name, note=""):
    entries.append({"source": W + src, "site": ARC, "library": LIB,
                    "folder": folder, "name": name, "note": note})


add("2024/06/RoomTaxPermit_draft8.pdf", FORMS, "Form_Room-Tax-Permit-Application_Draft-8_202406.pdf")
add("2024/06/RoomTaxPermit_draft9.pdf", FORMS, "Form_Room-Tax-Permit-Application_Draft-9_202406.pdf",
    "The version the website's accommodations form links to")
add("2025/07/RoomTaxPermit_draft10.pdf", FORMS, "Form_Room-Tax-Permit-Application_Draft-10_202507.pdf")
add("2024/06/Tax-Return-quarterly.pdf", FORMS, "Form_Accommodations-Tax-Quarterly-Return_202406.pdf")
add("2026/12/Tax-Return-quarterly_rev1.pdf", FORMS, "Form_Accommodations-Tax-Quarterly-Return_Rev-1_202612.pdf")
add("2026/12/Tax-Return-quarterly_rev1-1.pdf", FORMS, "Form_Accommodations-Tax-Quarterly-Return_Rev-1b_202612.pdf",
    "Second upload of rev1 the same day; may be identical")
add("2026/05/Driveway-Permit-Application-2026-Winchester.pdf", FORMS, "Form_Driveway-Permit-Application_202605.pdf")
add("2026/05/Operator-License-Application.pdf", FORMS, "Form_Operator-License-Application_202605.pdf",
    "The version the website's operator form links to")

# Uploaded in Nov 2023 with Town of Presque Isle records; these could not be
# read or name no town, so they are kept apart for a check.
add("2023/11/QuarterlyRoomTaxReport.pdf", CHECK, "QuarterlyRoomTaxReport.pdf", "Scanned; town not shown")
add("2023/11/app-zoningPermit.pdf", CHECK, "app-zoningPermit.pdf", "Scanned; town not shown")
add("2023/11/dogLicenseApp.pdf", CHECK, "dogLicenseApp.pdf", "Scanned; town not shown")
add("2023/11/operatorApp.pdf", CHECK, "operatorApp.pdf", "Names no town")

SKIPPED = {
    "Town of Presque Isle forms (not Winchester's)": [
        "2023/11/Room-Tax-Permit-Application.pdf", "2023/11/sodaLicenseApp.pdf"],
}

json.dump({"batch": "forms", "files": entries, "skipped": SKIPPED},
          open("migration/manifest_forms.json", "w"), indent=1)
print(len(entries), "files;", sum(len(v) for v in SKIPPED.values()), "skipped")
