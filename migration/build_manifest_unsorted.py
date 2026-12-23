"""Builds migration/manifest_unsorted.json: the last two Winchester files on
winchesterwi.com with no clear home, copied into Records Archive > Documents >
"Check - unsorted website files" (Dec 23, 2026, on Luke's word) so they are in
SharePoint before the Dec 31 deadline. The portal does not publish this folder.
Names are kept as they were on the website."""
import json

W = "https://winchesterwi.com/wp-content/uploads/"
entries = [
    {"source": W + "2023/11/11.20.23m.pdf", "site": "/sites/RecordsArchive", "library": "Shared Documents",
     "folder": "Check - unsorted website files", "name": "11.20.23m.pdf",
     "note": "Scanned; meeting not readable"},
    {"source": W + "2024/02/2203-05-Driveways.pdf", "site": "/sites/RecordsArchive", "library": "Shared Documents",
     "folder": "Check - unsorted website files", "name": "2203-05-Driveways.pdf",
     "note": "Ordinance number on the website matches no ordinance"},
]
json.dump({"batch": "unsorted", "files": entries, "skipped": {}},
          open("migration/manifest_unsorted.json", "w"), indent=1)
print(len(entries), "files")
