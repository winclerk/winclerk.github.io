"""Builds migration/manifest_final.json: the website files still missing from
SharePoint after the 2024 and 2025 batches (checked Dec 20, 2026), where each
one goes and its new name.

How the homes were chosen:
- Monthly financial and Northwoods EMS reports go in the Financial folder of
  the Regular Town Board meeting they were posted for (the next regular
  meeting after the report month, matching the website upload month).
- Notices, resolutions and ordinances go to the Governance and Elections
  libraries the portal already reads, named like the files already there.
- Where a document shows no date, the name uses the year it covers.
Files left out on purpose are listed in SKIPPED below with the reason."""
import json

W = "https://winchesterwi.com/wp-content/uploads/"
TB = ("/sites/TownBoard", "Documents")
GOV = "/sites/Governance"
ELE = ("/sites/Elections", "Election Notices")
BCC = "/sites/BoardsCommitteesCommissions"
ARC = "/sites/RecordsArchive"
REG = "All Town Board Files/Previous Regular Meetings"
SPE = "All Town Board Files/Previous Special Meetings"

entries = []


def add(src, site, library, folder, name, note=""):
    entries.append({"source": W + src, "site": site, "library": library,
                    "folder": folder, "name": name, "note": note})


def fin(src, meeting, name, note="Report month inferred from the file; filed with the next regular meeting"):
    add(src, *TB, f"{REG}/RTBM_{meeting}/Financial", name, note)


# ---------------- 2025 monthly financial reports ----------------
fin("2025/05/April-Balance-Sheet.pdf", "20250505", "Report_Balance-Sheet_202504.pdf")
fin("2025/05/April-Disbursements.pdf", "20250505", "Report_Disbursements_202504.pdf")
fin("2025/05/April-Expense-Revenue-Summary.pdf", "20250505", "Report_Expense-Revenue-Summary_202504.pdf")
fin("2025/06/May-2025-balance-sheet.pdf", "20250602", "Report_Balance-Sheet_202505.pdf")
fin("2025/06/May-2025-disbursements.pdf", "20250602", "Report_Disbursements_202505.pdf")
fin("2025/06/May-2025-expense-revenue.pdf", "20250602", "Report_Expense-Revenue-Summary_202505.pdf")
fin("2025/07/June2025-Disbursements.pdf", "20250714", "Report_Disbursements_202506.pdf")
fin("2025/07/Winchester-PL-vs-Budget-YTD6.30.25.pdf", "20250714", "Report_YTD-Budget-vs-Actual_202506.pdf")
fin("2025/07/Winchester.balance.sheet_.June_.30.2025.pdf", "20250714", "Report_Balance-Sheet_202506.pdf")
fin("2025/07/Winchester.expenserevenueSummary.June_.30.2025.pdf", "20250714", "Report_Expense-Revenue-Summary_202506.pdf")
fin("2025/08/Treasurers-report-July-31-2025.pdf", "20250811", "Report_Treasurer_202507.pdf")
fin("2025/08/Winchester-Budget-vs-Actual-YTD-7.31.25.pdf", "20250811", "Report_YTD-Budget-vs-Actual_202507.pdf")
fin("2025/08/Winchester-Disbursements-July-2025.pdf", "20250811", "Report_Disbursements_202507.pdf")
fin("2025/08/Winchester-Expense-Revenue-July-2025.pdf", "20250811", "Report_Expense-Revenue-Summary_202507.pdf")
fin("2025/09/Winchester-August-2025-Dispersements.pdf", "20250908", "Report_Disbursements_202508.pdf")
fin("2025/09/Winchester-August-2025-Expense-Revenue-Summary.pdf", "20250908", "Report_Expense-Revenue-Summary_202508.pdf")
fin("2025/09/Winchester-YTD-Aug-31.-2025-Budget-vs-Actual.pdf", "20250908", "Report_YTD-Budget-vs-Actual_202508.pdf")
fin("2025/10/Sept-2025-Treasurers-report.pdf", "20251013", "Report_Treasurer_202509.pdf")
fin("2025/10/Winchester-September-2025-Expense-Revenue-Summary.pdf", "20251013", "Report_Expense-Revenue-Summary_202509.pdf")
fin("2025/10/Winchester-YTD-9.30.2025-Profit-Loss-Actual-vs-Budget.pdf", "20251013", "Report_YTD-Budget-vs-Actual_202509.pdf")
fin("2025/11/Oct-2025-Treasurers-report.pdf", "20251110", "Report_Treasurer_202510.pdf")
fin("2025/11/October-2025-Balance-Sheet.pdf", "20251110", "Report_Balance-Sheet_202510.pdf")
fin("2025/11/October-2025-Disbursements.pdf", "20251110", "Report_Disbursements_202510.pdf")
fin("2025/11/October-2025-Expense-Revenue-Summary.pdf", "20251110", "Report_Expense-Revenue-Summary_202510.pdf")
fin("2025/11/October-2025-YTD-Profit.Loss-Actual-vs-Budget.pdf", "20251110", "Report_YTD-Budget-vs-Actual_202510.pdf")
fin("2025/12/Nov-2025-Treasurers-report.pdf", "20251208", "Report_Treasurer_202511.pdf")
fin("2025/12/November-2025-Disbursements.pdf", "20251208", "Report_Disbursements_202511.pdf")
fin("2025/12/November-2025-Expense-Revenue-Summary.pdf", "20251208", "Report_Expense-Revenue-Summary_202511.pdf")
fin("2025/12/November-2025-PL-budget-vs-actual.pdf", "20251208", "Report_YTD-Budget-vs-Actual_202511.pdf")
add("2025/05/2024-Annual-Financial-Report.pdf", *TB, f"{SPE}/Annual-Town-Meeting_20250505",
    "Report_2024-Annual-Financial-Report_20250505.pdf", "Filed with the May 5, 2025 annual meeting (posted May 2025)")

# ---------------- Northwoods EMS monthly reports (as filed in 2026: Report_NEMSD_YYYYMM) ----------------
fin("2025/05/NEMSD-March-2025-Report.pdf", "20250505", "Report_NEMSD_202503.pdf")
fin("2025/05/NEMSD-April-2025-Report.pdf", "20250505", "Report_NEMSD_202504.pdf")
fin("2025/06/NEMSD-May-2025-Report.pdf", "20250602", "Report_NEMSD_202505.pdf")
fin("2025/07/NEMSD-June-2025-Report.pdf", "20250714", "Report_NEMSD_202506.pdf")
fin("2025/08/NEMSD-July-2025-Report.pdf", "20250811", "Report_NEMSD_202507.pdf")
fin("2025/09/NEMSD-August-2025-Report.pdf", "20250908", "Report_NEMSD_202508.pdf")
fin("2025/10/NEMSD-September-2025-Report.pdf", "20251013", "Report_NEMSD_202509.pdf")
fin("2025/11/NEMSD-October-2025-Report.pdf", "20251110", "Report_NEMSD_202510.pdf",
    "Chief Joling reviewed the October 2025 report at this meeting (Nov 10, 2025 minutes)")
fin("2025/11/NEMSD-2026-Budget-Explanation.pdf", "20251110", "Report_NEMSD-2026-Budget-Explanation_20251110.pdf")
fin("2025/12/November-2025-Report-NEMSD.pdf", "20251208", "Report_NEMSD_202511.pdf")
fin("2026/01/December-2025-Report-NEMSD.pdf", "20260112", "Report_NEMSD_202512.pdf")

# ---------------- Budget detail reviewed at a special meeting ----------------
add("2025/10/2026-Proposed-Budget-Detail.pdf", *TB, f"{SPE}/STBM_20251030", "Budget_2026-Proposed-Detail_20251030.pdf",
    "Oct 30, 2025 minutes: the 2026 proposed budget detail was reviewed")

# ---------------- Notices tied to a meeting ----------------
add("2025/04/Notice-of-Annual-Meeting-2025.pdf", *TB, f"{SPE}/Annual-Town-Meeting_20250505",
    "Notice_Annual-Town-Meeting_20250505.pdf", "Notice announces the May 5, 2025 annual meeting")
add("2025/07/2025-Open-Book-BOR-notice.pdf", *TB, f"{SPE}/Board-of-Review_20250730",
    "Notice_Open-Book-and-Board-of-Review_20250730.pdf", "Open Book July 23, Board of Review July 30, 2025")
add("2025/07/2025-long-notice.pdf", *TB, f"{SPE}/Board-of-Review_20250730",
    "Notice_Board-of-Review-Two-Hour-Meeting_20250730.pdf", "Posted July 8, 2025")
add("2026/11/Notice_Rescheduled-Budget-Meetings_20261202.pdf", *TB,
    f"{SPE}/Budget-Hearing-Electors-Meeting-Special-Town-Board-Meeting_20261202",
    "Notice_Rescheduled-Budget-Meetings_20261202.pdf")

# ---------------- Governance > Resolutions ----------------
R = (GOV, "Resolutions", "")
add("2024/10/Resolution.2025-01.Norvado.pdf", *R, "Resolution_2025-01_Norvado-BEAD-Grant-Support_20241010.pdf",
    "Adoption date from the document")
add("2024/11/Budget-Resolution-2024-02-Levy-Limit-Posting.pdf", *R, "Resolution_2024-02_Exceed-Levy-Limit_20241113.pdf",
    "Scanned; adopted Nov 13, 2024 per that meeting's minutes. Check it is the resolution, not only its posting")
add("2025/10/Resolution-2025-03-signed.pdf", *R, "Resolution_2025-03_Exceed-Levy-Limits_20251030.pdf",
    "Signed copy; adopted Oct 30, 2025 per that meeting's minutes")
add("2025/11/Resolution-2025-04-Veterans-Day-signed.pdf", *R, "Resolution_2025-04_Veterans-Day_20251110.pdf",
    "Signed copy; adopted Nov 10, 2025 per that meeting's minutes")
add("2025/11/Town-of-Winchester-Resolution-2025-05-signed.pdf", *R,
    "Resolution_2025-05_Electors-Endorse-Exceeding-Levy-Limit_20251117.pdf",
    "Signed copy; electors meeting of Nov 17, 2025 (scheduled for this resolution in the Oct 30 minutes)")
add("2025/11/Town-of-Winchester-Resolution-2025-06-signed.pdf", *R,
    "Resolution_2025-06_Electors-Adopt-Total-Town-Tax-Levy_20251117.pdf",
    "Signed copy; electors meeting of Nov 17, 2025 (scheduled for this resolution in the Oct 30 minutes)")

# ---------------- Governance > Ordinances ----------------
O = (GOV, "Ordinances")
add("2024/02/2018-01-Building.pdf", *O, "Superseded", "SUPERSEDED-Ordinance_2018-01_Building_2018.pdf",
    "Original 2018 version; the amended Oct 6, 2026 version is already on the portal")
add("2024/07/Accommodations-Tax-Ordinance-for-web.pdf", *O, "Superseded",
    "SUPERSEDED-Ordinance_2024-05_Accommodations-Tax_20240701.pdf", "Adopted July 1, 2024 per the document")
add("2024/02/2023-07-AccommodationsTax.pdf", *O, "", "Ordinance_2023-07_Accommodations-Tax_2023.pdf",
    "Scanned, date not readable. Probably superseded by later accommodations tax ordinances: please confirm")
add("2024/02/Draft_Wake_Ordinance2.pdf", *O, "Drafts", "Ordinance_DRAFT_Artificial-Wake_2024.pdf",
    "Unadopted draft (headed Draft Ordinance 2024-X / 2023-09)")
add("2025/09/ATV-20250825.pdf", *O, "Drafts", "Ordinance_DRAFT_ATV-UTV_20250825.pdf", "Unadopted draft, version stamp 20250825")
add("2025/10/DRAFT-Town-of-Winchester-ATV-UTV-Ordinance-DRAFT.pdf", *O, "Drafts", "Ordinance_DRAFT_ATV-UTV_20250922.pdf",
    "Unadopted draft, version stamp 20250922")

# ---------------- Governance > Notices ----------------
N = (GOV, "Notices", "")
add("2024/06/Quorum-Pickleball-6-13-24.pdf", *N, "Notice_Quorum_Pickleball_20240613.pdf")
add("2024/06/Notice-Quorum-EMS-District-5-30-241.pdf", *N, "Notice_Quorum_EMS-District_20240530.pdf")
add("2024/08/NOTICE-Quorum-EMS-Workshop-8-2-24.pdf", *N, "Notice_Quorum_EMS-Workshop_20240802.pdf")
add("2024/08/NOTICE-Quorum-NEMSD-Meeting-8-29-24.pdf", *N, "Notice_Quorum_NEMSD-Meeting_20240829.pdf")
add("2024/12/NOTICE-Engage-Winchester-12-7-24.pdf", *N, "Notice_Engage-Winchester_20241207.pdf")
add("2025/01/Quorum-VC-Board-Meeting-January-28-2025.pdf", *N, "Notice_Quorum_VC-Board-Meeting_20250128.pdf")
add("2025/04/NOTICE-Quorum-WTA-Unit-Meeting-4-10-25.pdf", *N, "Notice_Quorum_WTA-Unit-Meeting_20250410.pdf")
add("2025/04/quorum.notice.4-22-25.pdf", *N, "Notice_Quorum_20250422.pdf")
add("2025/06/Quorum-Notice-6.23.25.pdf", *N, "Notice_Quorum_20250623.pdf")
add("2025/07/Quorum-Notice-7.29.25.pdf", *N, "Notice_Quorum_20250729.pdf")
add("2025/08/Town-Board-Quorum-Notice-8.21.25.pdf", *N, "Notice_Quorum_20250821.pdf")
add("2025/08/Town-Board-Quorum-Notice-8.27.25.pdf", *N, "Notice_Quorum_20250827.pdf")
add("2025/11/Quorum-notice-11.11.2025-11.12.2025.pdf", *N, "Notice_Quorum_20251111.pdf", "Covers Nov 11 and 12, 2025")
add("2026/03/Quorum-Notice-3.19-3.20.2026.pdf", *N, "Notice_Quorum_20260319.pdf", "Covers Mar 19 and 20, 2026")
add("2026/08/Notice_Quorum_202620822.docx", *N, "Notice_Quorum_20260822.docx", "Website name has a typo (202620822)")
add("2026/10/Notice_TextMyGov-Launch_20261015.pdf", *N, "Notice_TextMyGov-Launch_20261015.pdf")

# ---------------- Elections > Election Notices ----------------
E = (*ELE, "")
add("2024/03/TYPE-E-Notice-Spring-Election-April-2-2024.pdf", *E, "Notice_Spring-Election-Type-E_20240402.pdf")
add("2024/10/Notice-ICE-Voting-Machine-Public-Test-for-November-5-2024-General-Election.pdf", *E,
    "Notice_Public-Test-Voting-Equipment_20241101.pdf", "Test held Nov 1, 2024")
add("2025/03/NOTICE-Candidate-Forum-March-13-2025.pdf", *E, "Notice_Candidate-Forum_20250313.pdf")
add("2025/03/Notice-ICE-Voting-Machine-Public-Test-for-April-1-2025-Election.pdf", *E,
    "Notice_Public-Test-Voting-Equipment_20250329.pdf", "Test held Mar 29, 2025")
add("2025/03/TYPE-E-Notice-Spring-Election-April-1-2025.pdf", *E, "Notice_Spring-Election-Type-E_20250401.pdf")
add("2026/03/Voting-machine-test-notice.pdf", *E, "Notice_Public-Test-Voting-Equipment_20260402.pdf",
    "Test set for Apr 2, 2026 (later moved, see next)")
add("2026/04/Voting-machine-test-notice-POSTPONED-NOTICE.pdf", *E, "Notice_Public-Test-Voting-Equipment-Postponed_20260404.pdf",
    "Moved from Apr 2 to Apr 4, 2026")
add("2026/04/Type-B-Notice-for-SpringElection.pdf", *E, "Notice_Spring-Election-and-Sample-Ballots_20260407.pdf")
add("2026/04/Notice-of-Election-Fall-2026.pdf", *E, "Notice_Partisan-Primary-and-General-Election_20260811.pdf",
    "Covers Aug 11 and Nov 3, 2026")

# ---------------- Fire & Rescue agendas ----------------
F = (BCC, "Fire Department", "")
add("2024/06/WFD-Agenda-6-11-24.pdf", *F, "Agenda_Fire-Rescue_20240611.pdf")
add("2024/07/WFD.agenda.7-9-24.pdf", *F, "Agenda_Fire-Rescue_20240709.pdf")
add("2024/08/WFD-agenda.8-13-24.pdf", *F, "Agenda_Fire-Rescue_20240813.pdf")
add("2026/11/WFD-Agenda-11-20-26.pdf", *F, "Agenda_Fire-Rescue_20261120.pdf")

# ---------------- Lakes Committee and Planning Commission resources ----------------
add("2024/02/TAISP-AnnualReport.pdf", BCC, "WTLC", "Resources", "Report_TAISP-Annual-Report-2022.pdf",
    "2022 Town Aquatic Invasive Species Partnership report; no date on it")
add("2025/03/WTLC.Committee.Members.3-17-2025.pdf", BCC, "WTLC", "Resources", "Roster_WTLC-Committee-Members_20250317.pdf")
add("2025/09/WTLC-Committee-Members-8-27-2025.pdf", BCC, "WTLC", "Resources", "Roster_WTLC-Committee-Members_20250827.pdf")
add("2025/12/WTLC-Committee-Members-12-10-2025.pdf", BCC, "WTLC", "Resources", "Roster_WTLC-Committee-Members_20251210.pdf")
add("2025/05/PC.StewardshipPlan_Winchester.pdf", BCC, "Planning Commission", "Resources",
    "Plan_Forest-Stewardship-Plan-64-S04-2025_20250226.pdf", "Wisconsin DNR plan, printed Feb 26, 2025")

# ---------------- Records Archive ----------------
add("2025/05/Xcel-Boot-lake.pdf", ARC, "Shared Documents", "Infrastructure",
    "Letter_Xcel-Boot-Lake-Transmission-Line-Easement-Offer_20250502.pdf", "Cover letter dated May 2, 2025")
MA = (ARC, "Meeting Minutes Archive", "Broadband Committee")
add("2024/02/BBC-Minutes-Archive-2021.pdf", *MA, "Minutes-Archive_BBC_2021.pdf", "Covers 2011 and 2021 per the document")
add("2024/02/Broadband-Committee-Meeting-Archives-2022.pdf", *MA, "Minutes-Archive_BBC_2022.pdf")
add("2024/02/BBC-2-28-23.pdf", *MA, "Broadband-Committee_20230228.pdf",
    "Could not be read; agenda or minutes not confirmed")
add("2024/02/Broad-Band-C-12-5-23.pdf", *MA, "Minutes_BBC_20231205.pdf")
add("2025/01/BBC-Agenda-1-16-25.pdf", *MA, "Agenda_BBC_20250116.pdf")

SKIPPED = {
    "Town of Presque Isle records (not Winchester's)": [
        "2023/11/zoning.1.10.23.pdf", "2023/11/fire.1.5.21.pdf", "2023/11/parks-rec.1.24.23.pdf",
        "2023/11/pipke-ponds.03.21.23.pdf", "2023/11/ordinance.1.18.23.pdf", "2023/11/edc.2.8.23.pdf",
        "2023/11/11.27.23-PPRC-Agenda-.pdf", "2023/11/AnnualMeetingMinues.4.18.23.pdf",
        "2023/11/Broadband9.25.23m.pdf"],
    "Could not be read; no name or home chosen": ["2023/11/11.20.23m.pdf"],
    "Ordinance number unclear (website name 2203-05)": ["2024/02/2203-05-Driveways.pdf"],
    "Duplicate or older copy of a file already moved": [
        "2025/11/Resolution-2025-04-Veterans-Day.pdf", "2024/12/NOTICE-Engage-Winchester-12-7-24-1.pdf",
        "2026/10/Notice_Rescheduled-Budget-Meetings_20261202.pdf", "2025/10/Winchester-August-2025-disbursements.pdf",
        "2025/01/Winchester.Town_.Board_.Agenda.Jan-6-2025.pdf", "2026/07/Agenda_RTBM_20260713.pdf",
        "2026/10/Notice_Budget-Hearing-2027_20261023.pdf", "2025/07/Town.Board_.minutes.special-meeting-6-18.DRAFT_.pdf",
        "2025/11/Town-Board-special-meeting-minutes-12.02.26.DRAFT_.pdf", "2025/11/dec-2-special-meeting-notes.pdf"],
}

json.dump({"batch": "final", "files": entries, "skipped": SKIPPED},
          open("migration/manifest_final.json", "w"), indent=1)
print(len(entries), "files;", sum(len(v) for v in SKIPPED.values()), "skipped")
