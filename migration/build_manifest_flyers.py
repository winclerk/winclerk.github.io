"""Builds migration/manifest_flyers.json: the community flyers and other
resident information posted on winchesterwi.com, copied into Records Archive >
Documents > "Community Flyers - delete later" (Dec 2026).

Luke's decision, Dec 20 2026: the flyers go to a folder of their own so they
can be deleted in the future; they are not town records to keep. Library board
files stay off SharePoint, since the library keeps its own.

Some files in this website group look like town documents rather than flyers
(tax letters, liquor notices, fee schedules, an invoice, a road-naming map).
They go in a "Check before deleting - town documents" subfolder so they are
looked at before anything in this folder is deleted.

The portal does not publish this folder. File names are kept as they were on
the website; the two files that share a name get the month they were posted."""
import json

W = "https://winchesterwi.com/wp-content/uploads/"
ARC, LIB = "/sites/RecordsArchive", "Shared Documents"
FLY = "Community Flyers - delete later"
CHECK = FLY + "/Check before deleting - town documents"

entries = []


def add(src, folder, name=None, note=""):
    entries.append({"source": W + src, "site": ARC, "library": LIB, "folder": folder,
                    "name": name or src.rsplit("/", 1)[-1], "note": note})


# Flyers, county and outside-agency notices, resident info
for s in [
    "2024/02/Winchester-Area-Businesses.pdf",
    "2024/02/recyclingGuidelines.pdf",
    "2024/06/Welcome-packet.pdf",
    "2024/11/Tree-lighting-flyer-2024.pdf",
    "2024/11/storage-bins-for-sale.pdf",
    "2025/02/Brightspeed-BEAD-Community-Engagemet-Flyer-for-Vilas-and-Iron-Counties.pdf",
    "2025/04/Vilas-CTH-W-Culvert-Replacement-Press-Release.pdf",
    "2025/05/CTH-W-Culvert-Replacement-Update-5-13-2025.pdf",
    "2025/05/Culvert-Replacement-Update-5-6-2025.pdf",
    "2025/05/Culvert-Update-5-20-2025.pdf",
    "2025/05/culverts.Weekly-Update-5-27-25.pdf",
    "2025/06/CTH-W-Construction-Update-6-19-2025.pdf",
    "2025/06/CTH-W-Construction-Update-6-26-2025.pdf",
    "2025/06/Culvert-Update-6-5-2025.pdf",
    "2025/07/CTH-W-Construction-Update-7-2-2025.pdf",
    "2025/09/Vilas-County-Flu-Clinics-2025-2026.pdf",
    "2025/11/Winchester-FlierRd2.pdf",
    "2025/12/NLWWC_SavetheDate.pdf",
    "2026/06/Welcome-to-Winchester-Packet.pdf",
    "2026/09/2-TextMyGov-Press-Release-Town-of-Winchester.pdf",
    "2026/10/VCPHD-Walk-In-Flu-Shot-2026-2.pdf",
    "2026/10/VaxCare-Preregistration-Instructions.pdf",
    "2026/10/Vilas-County-Flu-Clinics-2026.pdf",
    "2026/10/Vilas-County-Flu-Clinics-Press-Release-2026.pdf",
    "2026/11/NastalgiaFlier2026.pdf",
    "2026/11/Nostalgia-Flier-2026.pdf",
    # Linked from a Nov 2024 news post; missed in the Dec 20 list
    "2024/11/givnflyerpdf.pdf",
]:
    add(s, FLY)

# Town documents in the same website group: check before deleting
for s in [
    "2024/02/2023_Winchester_WI_Tax_Letter.pdf",
    "2024/02/ARPA-Well-Grants-2023.pdf",
    "2024/02/Condition_Report-10-1-2023.pdf",
    "2024/02/parkFacilitiesAgreement.pdf",
    "2024/05/transferdoc.pdf",
    "2024/06/Accomodations-tax-draft-20240302.pdf",
    "2025/05/121860_L_TownOfWinchester_Liquor_28.pdf",
    "2025/06/124425_L_TownofWinchester_Liquor_Smokeys.qxp_.pdf",
    "2025/06/2025-publication-invoices_Redacted.pdf",
    "2025/06/fee-comparison.xlsx",
    "2025/06/other-town-meeting-dates.xlsx",
    "2025/08/Bucks-Rd-private-rd-naming-MAP-1.pdf",
    "2025/12/Tax-letter-2025.pdf",
    "2026/06/index.pdf",
    "2026/08/Document_260826_102211.pdf",
    "2026/12/2026-Tax-information-v3.pdf",
    "2026/12/2026-Tax-information-v4.pdf",
]:
    add(s, CHECK)
add("2025/06/liquor-fee-schedule-2025.pdf", CHECK, "liquor-fee-schedule-2025_202506.pdf")
add("2025/10/liquor-fee-schedule-2025.pdf", CHECK, "liquor-fee-schedule-2025_202510.pdf")

SKIPPED = {
    "Probably already on the portal under another name (budget detail)": [
        "2025/10/2026-Proposed-Budget-Detail.pdf",
        "2026/10/Proposal_2027-Detailed-Budget_20261030.pdf",
        "2026/10/Proposal_2027-Detailed-Budget_20261030-1.pdf"],
    "Library board files: stay off SharePoint, the library keeps them (Luke, Dec 20)": ["22 files"],
}

json.dump({"batch": "flyers", "files": entries, "skipped": SKIPPED},
          open("migration/manifest_flyers.json", "w"), indent=1)
print(len(entries), "files")
