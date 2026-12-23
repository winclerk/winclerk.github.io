# Town Hall hours on winchesterwi.com

The Clerk Hub's **This week's hours** (Communication tab) and **Close office** (Home tab) save two
notes in the System Status SharePoint site (`ClerkHubStatus/sign-hours.json` and
`sign-closure.json`). The window sign reads them directly. For the website:

1. `public/public_hours.py` reads both notes and publishes `public/hours.json`
   (https://records.winchesterwi.com/public/hours.json): the usual hours, the days that differ,
   Close office days and the federal holidays. Only what the window sign shows goes in.
2. `.github/workflows/public_hours.yml` runs it after every portal sync and on an hourly backup
   timer. It commits only when the hours change. No Claude, no credits.
3. The hours box works out any week from that file, so it never goes out of date:
   - WordPress Custom HTML block: paste `public/hours-block.html`.
   - Beaver Builder HTML module (removes scripts): paste `public/hours-module.html`, and add
     `public/hours-box.js` once in Simple Custom CSS and JS (JavaScript, footer, all pages).

The box stays hidden unless a closure, holiday or change of hours falls within the next 7 days
(`NOTICE_DAYS` in the script). Then it shows the week that has it (this week, or next week) with a This week / Next week switch,
today marked, holidays and closed days in red, changed days marked "Different hours", the next
three changes under "Coming up", the usual hours and the office phone.

Tests: `python public/test_public_hours.py`; the box is tested with jsdom
(`clerk-hub-hours/tests/block.test.js` in the Clerk project files).
