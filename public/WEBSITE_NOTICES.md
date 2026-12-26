# Website notices: Transfer Station banner and the Bulk Dumpster switch

The Transfer Station page on winchesterwi.com shows the electronics recycling banner all year, full
width. When **Bulk Dumpster closed for the season** is ticked in the Clerk Hub, a Bulk Dumpster notice
shows on the left and the electronics banner shrinks to half, on the right. On a phone they stack, the
Bulk Dumpster notice first (Luke, Dec 25 2026).

How it gets there (no Claude, no credits):

1. The Clerk Hub's **Website notices** box (Communication > Notices) saves `website-notices.json` in
   `ClerkHubStatus` (System Status SharePoint site), next to the window sign's notes:
   `{"kind": "website-notices", "bulk_dumpster_closed": true, ...}`. It then starts Make's Portal sync
   scenario, so the next step runs right away.
2. `public/public_hours.py` (the "Website hours" workflow, after every portal sync and hourly) reads it
   and publishes `public/website-notices.json`
   (https://records.winchesterwi.com/public/website-notices.json). Anything but `true` reads as off.
   It commits only when something changes.
3. `public/transfer-box.js` (Simple Custom CSS and JS: JavaScript, footer, front end, all pages) reads
   that file on the Transfer Station page and shows or hides the Bulk Dumpster block. If the file can't
   be read, the page shows the electronics banner alone.

Beaver Builder: paste `public/transfer-module.html` into one HTML module, in place of the old "Now
Accepting Electronics for Recycling" heading. The words are plain text in that module, so change
them there. Look: warm tan electronics block, dark teal Bulk Dumpster block, borders the same all the
way around, no box around any logo (`build.py` in the Clerk project files makes the other two looks).

Tests: `python public/test_public_hours.py` (the switch); the banner is tested in a real browser
(Chromium) with `website/transfer-station/tests/transfer.test.js` in the Clerk project files.
