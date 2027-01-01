# Fire and street signs: setup (Jan 1, 2027)

The Clerk Hub's **Fire and street signs** section, the job that keeps it up to date (`fire_signs.py`, run by
`.github/workflows/fire_signs.yml`) and the reading of Kyle Larson's emails. No Claude and no credits on GitHub.

## Where things are

- **The record: Fire Numbers.xlsx** in the Clerk's OneDrive, Attachments folder (the workbook sent to the county).
  GitHub writes single cells in its ten columns through Excel's own API, so the checkboxes, colors and notes stay.
  It never uploads a new copy. To move the workbook, change `workbook_path` in settings.json (below).
- **Records Archive > Documents > Internal Only > Fire and Street Signs** (made on the first run):
  - `settings.json`: `{"workbook_path": "Attachments/Fire Numbers.xlsx", "kyle_mail": true}`
  - `signs-data.json`: reference numbers, fee, paid date, when the county was told, holds, who asked and how to reach
    them. These stay out of the workbook, so they don't go to the county with it.
  - `signs-view.json`: what the Hub shows. `Crew install list.pdf`: the signs to install, to print for the crew.
  - `Hub notes/`: the Hub's buttons save small notes here; each run does them and files them in `Processed`.

## How the workbook is read

On each sheet with the usual header row (Ordered, Installed, Date, New address number, …):
- a number in **New address number** is a fire number sign
- **NEW SIGN** there is another road sign (what it says and where in the next column)
- **ROAD NAME SIGN** there is a road name sign (the road in the next column)
- the **Need to order** list under the notes: road name signs still to order. They stay where they are; when one is
  marked ordered it gets its own row on this year's sheet.
- "Not built" in the Date column puts a sign on hold (off Needs attention and the crew list).

New signs (from the Hub or Kyle's emails) go in the first empty row of this year's sheet (2027). **One-time, optional:**
in the 2027 sheet, select A5:B300 and choose Insert > Checkbox, so new rows show checkboxes instead of TRUE/FALSE.

First run: every sign already in the workbook gets a reference number; signs installed by Dec 22, 2026 count as
reported to the county (the full workbook went to Kyle that day); fees for signs already ordered show "Before the Hub".

## Kyle Larson's emails

Each run reads the Clerk's mailbox (the Mail.Read permission set up Dec 30, 2026, which reaches luke@ only) for new
mail from kylars@vilascountywi.gov, starting with mail after Dec 22, 2026. Plain rules:
- "new address assignment for 14265 Harris Creek Ln, Winchester" (or several numbers on one road): each address not in
  the workbook is added as a fire number sign. An address already there under another spelling ("CTH O" and
  "Old County O") isn't added twice.
- an attached Excel list of pending sign installations: each address not in the workbook is added; the County update
  list names the ones he still shows as pending that the workbook has as installed.
- monthly county-wide memos and short replies are skipped.
- anything else (a new road name, a readdressing letter) is listed in the Hub under **From Kyle Larson: to look at**,
  with Open in Outlook, **Ask Claude** (reads that one email with the Clerk's own Claude usage, only when pressed, and
  suggests signs; nothing is added until he saves), Add a sign, and Nothing to add.

Turn the email reading off with `"kyle_mail": false` in settings.json.

## The Hub section

Files `signs.js` and `signs.css`, plus small changes to `index.html`, `sidemenu.js` (a Roads heading with Fire and
street signs) and `dashboard.js` (Home rows: emails from Kyle, signs to tell the county, fees not paid, signs to order).
Reference numbers: FS- (fire number), RS- (road name), OS- (other road sign), the date and two digits.
Steps per sign: Requested, Paid, Ordered, Installed, County notified. No 90-day clock (Luke, Dec 31, 2026: "we only
order twice a year"). The Lange and County lists can make an Outlook draft (never sent from the Hub) and mark every
sign on the list at once.
