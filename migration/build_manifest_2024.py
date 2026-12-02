"""Builds migration/manifest_2024.json: every 2024 website agenda/minutes
file (Town Board, Planning Commission, Lakes Committee, NEMSD), where it goes
in SharePoint, and its new Document_Name_YYYYMMDD name.

Source: the Board Agendas & Minutes table on winchesterwi.com, read Dec 1, 2026.

Draft labels: minutes get _DRAFT when the website copy is labeled draft or
the document says it is pending approval. After the copy, every file is
checked against the later minutes that approved it, and names are corrected
then (same check as the 2025 batch).

Left out on purpose (listed for the clerk, not copied):
  - 06/13/2024 "Quorum Notice: Town Board" (pickleball event notice, not a
    meeting; Quorum-Pickleball-6-13-24.pdf)
  - 02/10/2024 Public Hearing (Artificial Wake Ordinance): no documents on
    the website, only the recording (already on the portal)
  - the blank-date duplicate "Planning Commission, June 24, 2024" row
"""
import json

W = "https://winchesterwi.com/wp-content/uploads/"
TB = {"site": "/sites/TownBoard", "library": "Documents"}
REG = "All Town Board Files/Previous Regular Meetings"
SPE = "All Town Board Files/Previous Special Meetings"
BCC = "/sites/BoardsCommitteesCommissions"

entries = []


def add(src, site, library, folder, name, note=""):
    entries.append({"source": W + src, "site": site, "library": library,
                    "folder": folder, "name": name, "note": note})


def tb(kind, folder_prefix, ymd, agenda=None, minutes=None, minutes_status="final", note="",
       agenda_name=None, minutes_name=None, extra=(), agenda_note=""):
    base = REG if kind == "regular" else SPE
    folder = f"{base}/{folder_prefix}_{ymd}"
    code = folder_prefix
    if agenda:
        ext = agenda.rsplit(".", 1)[1]
        add(agenda, TB["site"], TB["library"], folder, agenda_name or f"Agenda_{code}_{ymd}.{ext}", agenda_note)
    if minutes:
        ext = minutes.rsplit(".", 1)[1]
        suffix = "_DRAFT" if minutes_status == "draft" else ""
        add(minutes, TB["site"], TB["library"], folder,
            minutes_name or f"Minutes_{code}_{ymd}{suffix}.{ext}", note)
    for src, nm in extra:
        add(src, TB["site"], TB["library"], folder, nm)


# ---------------- Town Board ----------------
tb("regular", "RTBM", "20240108", None, "2024/02/Minutes-January-8-2024.pdf",
   note="No agenda on the website")
tb("regular", "RTBM", "20240205", None, "2024/04/Minutes-Feb-5-20241.pdf",
   note="No agenda on the website")
tb("special", "STBM", "20240221", "2024/02/Agenda-Special-Meeting-February-21-20241.pdf",
   "2024/02/Minutes-Special-Meeting-February-21-2024.pdf")
tb("regular", "RTBM", "20240304", None, "2024/04/Minutes-March-4-2024.pdf",
   note="No agenda on the website")
tb("special", "STBM", "20240425", "2024/04/Agenda-Special-Meeting-April-25-2024.pdf",
   agenda_note="No minutes on the website")
tb("regular", "RTBM", "20240506", "2024/05/Agenda-May-6-2024.pdf", "2024/05/Minutes-May-6-2024.pdf")
tb("special", "Annual-Town-Meeting", "20240513", None,
   "2025/05/Minutes-2024-Annual-Meeting-May-13-2024.pdf",
   note="Document says 'Pending Approval of the Electorate in 2025'; electors accepted them May 5, 2025")
tb("special", "STBM", "20240513", "2024/05/Agenda-Special-Meeting-May-13-2024.pdf",
   agenda_note="Special Town Board meeting immediately after the 2024 Annual Meeting; no minutes on the website")
tb("regular", "RTBM", "20240603", "2024/06/Amended-Agenda-June-3-2024.pdf", "2024/06/Minutes-June-3-2024.pdf",
   agenda_note="Amended agenda")
tb("special", "STBM", "20240626", "2024/06/Agenda-Special-Meeting-June-26-2024-Liquor.pdf",
   "2024/06/Minutes-Special-Meeting-June-26-2024.pdf")
tb("regular", "RTBM", "20240701", "2024/06/Agenda.7.1.2024.Town-Board.pdf", "2024/06/Minutes-July-1-2024.pdf")
tb("special", "STBM", "20240722", "2024/07/Agenda-Special-Meeting-July-22-2024.pdf",
   "2024/07/Minutes-Special-Meeting-July-22-2024.pdf")
tb("regular", "RTBM", "20240805", "2024/08/Agenda-August-5-2024.pdf", "2024/08/Minutes-August-5-2024.pdf")
tb("special", "STBM", "20240819", "2024/08/Agenda-Special-Meeting-August-19-2024.pdf",
   "2024/08/Minutes-Special-Meeting-August-19-2024.pdf")
tb("regular", "RTBM", "20240904", "2024/08/Agenda-September-4-2024.pdf",
   "2024/08/Town-Board.minutes-9-4-24.draft_.pdf",
   note="Website copy labeled draft; approved Oct 7, 2024")
tb("special", "STBM", "20240926", "2024/09/Agenda-Special-Meeting-September.pdf",
   "2024/09/Town-Board.minutes-Special-Meeting-9-26-24.draft_.pdf",
   note="Website copy labeled draft; approved Oct 7, 2024")
tb("regular", "RTBM", "20241007", "2024/10/Town-Board.agenda.10-7-24.pdf", "2024/10/Minutes-October-7-2024.pdf")
tb("special", "STBM", "20241010", "2024/10/Agenda-Special-Meeting-October-10-2024.pdf",
   "2024/10/Minutes-Special-Meeting-October-10-2024.pdf")
tb("special", "STBM", "20241021", "2024/10/Town-Board.agenda.Special-Meeting.10-21-24.pdf",
   "2024/11/Minutes-Special-Meeting-October-21-2024.pdf")
tb("special", "STBM", "20241028", "2024/10/Agenda-Special-Meeting-October-28-2024.pdf",
   "2024/10/Minutes-Special-Meeting-October-28-2024.pdf")
tb("regular", "RTBM", "20241104", "2024/10/Amended-Agenda-November-4-2024.pdf",
   "2025/01/Minutes-November-4-2024.pdf", agenda_note="Amended agenda")
tb("special", "STBM", "20241108", "2024/11/Special-Meeting-November-8-2024.pdf",
   "2024/11/Minutes-Special-Meeting-November-8-2024.pdf")
tb("special", "STBM", "20241113", "2024/11/Agenda-Special-Meeting-November-13-2024.pdf",
   "2024/11/Minutes-Special-Meeting-November-13-2024.pdf")
tb("special", "STBM", "20241125", "2024/11/Agenda-Special-Closed-Session-Meeting-November-25-2024.pdf",
   "2024/11/Minutes-Special-Meeting-November-25-2024.pdf")
tb("regular", "RTBM", "20241202", "2024/11/Agenda-December-2-2024.pdf", "2024/11/Minutes-December-2-2024.pdf")
tb("special", "Special-Town-Meeting-of-Electors", "20241202", None,
   "2025/03/Minutes-Budget-Electors-Meeting-December-2-2024.pdf",
   minutes_name="Minutes_Special-Town-Meeting-of-Electors_20241202.pdf",
   note="Website row: Special Town Meeting of the Electors and Special Town Board Meeting",
   extra=[("2024/11/Notice-Spec-Town-Mtg-of-the-Electors-Spec-Town-Board-Mtg-December-2-2024.pdf",
           "Notice_Special-Town-Meeting-of-Electors_20241202.pdf")])
tb("special", "Budget-Hearing", "20241202", None,
   "2025/03/Minutes-Budget-Meeting-December-2-2024.pdf",
   minutes_name="Minutes_Budget-Hearing_20241202.pdf",
   extra=[("2024/11/Notice-of-Public-Budget-Hearing-2025-111424.pdf",
           "Notice_Budget-Hearing-2025_20241202.pdf")])
tb("special", "STBM", "20241219", "2024/12/Agenda-Special-Meeting-December-19-2024.pdf",
   "2024/12/Minutes-Special-Meeting-December-19-2024.pdf", minutes_status="draft",
   note="No approval found in the Jan 6 or Feb 3, 2025 minutes")

# ---------------- Planning Commission ----------------
PC = (BCC, "Planning Commission", "Agendas & Minutes")
for src, nm, note in [
    ("2024/02/PC-agenda-1-22-24.pdf", "Agenda_PC_20240122.pdf", ""),
    ("2024/02/PC-1-22-24-Minutes.pdf", "Minutes_PC_20240122.pdf", ""),
    ("2024/08/PC-2-26-24.pdf", "Agenda_PC_20240226.pdf", ""),
    ("2024/08/PC-2-26-24-Minutes.pdf", "Minutes_PC_20240226.pdf", ""),
    ("2024/08/PC-3-25-24-1.pdf", "Agenda_PC_20240325.pdf", ""),
    ("2024/08/PC-3-25-24-Minutes.pdf", "Minutes_PC_20240325.pdf", ""),
    ("2024/05/PC-agenda-5-20-24.pdf", "Agenda_PC_20240520.pdf", ""),
    ("2024/05/PC-5-20-24-Minutes.pdf", "Minutes_PC_20240520.pdf", ""),
    ("2024/06/PC-6-24-24-1.pdf", "Agenda_PC_20240624.pdf", "No minutes on the website"),
    ("2024/07/Planning-Commission-July-22-2024.pdf", "Agenda_PC_20240722.pdf", "No minutes on the website"),
    ("2024/08/PC-8-26-24.pdf", "Agenda_PC_20240826.pdf", ""),
    ("2024/08/PC-8-26-24-minutes.draft_.pdf", "Minutes_PC_20240826.pdf", "Website copy labeled draft; approved Sep 23, 2024"),
    ("2024/09/PC-agenda-9-23-24.pdf", "Agenda_PC_20240923.pdf", ""),
    ("2024/09/Sept-PC-meeting-minutes.pdf", "Minutes_PC_20240923.pdf", ""),
    ("2024/10/PC-agenda.10-28-24.pdf", "Agenda_PC_20241028.pdf", ""),
    ("2024/10/10-24-PC-minutes.pdf", "Minutes_PC_20241028.pdf", ""),
]:
    add(src, *PC, nm, note)

# ---------------- Lakes Committee ----------------
for src, folder, nm, note in [
    ("2024/02/lakes-Agenda-1-31-2024-WTLC1.pdf", "Agendas", "Agenda_WTLC_20240131.pdf", ""),
    ("2024/02/MInutes-1-31-24-WTLCA-final.pdf", "Minutes", "Minutes_WTLC_20240131.pdf", ""),
    ("2024/06/Agenda-4-24-2024-WTLC.pdf", "Agendas", "Agenda_WTLC_20240424.pdf",
     "Website title says 'April 24, 2004'"),
    ("2024/06/Minutes-4-24-24-WTLCA-final.pdf", "Minutes", "Minutes_WTLC_20240424.pdf", ""),
    ("2024/05/Agenda-5-22-24-WTLC.pdf", "Agendas", "Agenda_WTLC_20240522.pdf", ""),
    ("2024/07/Minutes-5-22-2024-WTLC.final_.pdf", "Minutes", "Minutes_WTLC_20240522.pdf", ""),
    ("2024/06/Agenda-6-26-24-WTLC-1.pdf", "Agendas", "Agenda_WTLC_20240626.pdf", ""),
    ("2024/07/Minutes-6-26-24-WTLC-final.pdf", "Minutes", "Minutes_WTLC_20240626.pdf", ""),
    ("2024/07/Agenda-7-24-2024-WTLC.pdf", "Agendas", "Agenda_WTLC_20240724.pdf", ""),
    ("2024/07/WTLC.minutes.7-24-24.pdf", "Minutes", "Minutes_WTLC_20240724.pdf", ""),
    ("2024/08/Agenda-8-28-2024-WTLC.pdf", "Agendas", "Agenda_WTLC_20240828.pdf", ""),
    ("2024/08/WTLC.minutes.8-24-24.pdf", "Minutes", "Minutes_WTLC_20240828.pdf",
     "Website file name says 8-24-24; the meeting was Aug 28"),
    ("2024/09/Agenda-9-25-2024-WTLC.pdf", "Agendas", "Agenda_WTLC_20240925.pdf", ""),
    ("2025/02/WTLC.9-25-24.Minutes-final.pdf", "Minutes", "Minutes_WTLC_20240925.pdf", ""),
]:
    add(src, BCC, "WTLC", folder, nm, note)

# ---------------- NEMSD ----------------
for src, nm, note in [
    ("2024/07/NEMSD-Agenda-July-20-2024.pdf", "Agenda_NEMSD_20240720.pdf", ""),
    ("2024/08/NEMSD-Agenda-8-29-24_.pdf", "Agenda_NEMSD_20240829.pdf", ""),
    ("2024/08/NEMSD-Agenda-9-12-24.pdf", "Agenda_NEMSD-Building-Committee_20240912.pdf",
     "Website lists this under the Aug 29 row as minutes; it is the Sep 12 agenda"),
    ("2024/09/NEMSD-Board-Meeting-9-16-24.pdf", "Agenda_NEMSD_20240916.pdf", ""),
    ("2024/09/NEMSD-Agenda-9-23-24.pdf", "Agenda_NEMSD-Building-Committee_20240923.pdf", ""),
    ("2024/10/NEMSD-Board-Meeting-10-30-24.pdf", "Agenda_NEMSD_20241030.pdf", ""),
]:
    add(src, BCC, "NEMSD", "", nm, note)

json.dump({"batch": "2024", "files": entries}, open("migration/manifest_2024.json", "w"), indent=1)
print(len(entries), "files;", sum(1 for e in entries if "_DRAFT" in e["name"]), "labeled DRAFT")
