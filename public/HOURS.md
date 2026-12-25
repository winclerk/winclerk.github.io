# Town Hall notice banner on winchesterwi.com

The website shows only the banner that's on the window sign (Luke, Dec 23 2026), with the same
words, on the same days, and nothing else: no schedule.

The Clerk Hub's **This week's hours** (Communication tab) and **Close office** (Home tab) save two
notes in the System Status SharePoint site (`ClerkHubStatus/sign-hours.json` and
`sign-closure.json`). The window sign reads them directly. For the website:

1. `public/public_hours.py` reads both notes and publishes `public/hours.json`
   (https://records.winchesterwi.com/public/hours.json). Its `banners` part is the sign's banner for
   each of the next 14 days, worked out with the newest `sign-updates/*/files/sign_status.py`, the
   same code the sign runs, so the two always match (closures before changed hours, 2 days ahead
   and on the day, the same line limits).
2. `.github/workflows/public_hours.yml` runs it after every portal sync and on an hourly backup
   timer. It commits only when something changes. No Claude, no credits.
3. The banner shows today's entry, or stays hidden:
   - Beaver Builder page (removes scripts): paste `public/hours-module.html` into an HTML module, and
     add `public/hours-box.js` once in Simple Custom CSS and JS (JavaScript, footer, front end).
   - Page not built with Beaver Builder: paste `public/hours-block.html` into a Custom HTML block.

Usual hours instead of nothing (Luke, Dec 24 2026): add `data-usual` to the box
(`<div class="whx" id="whx" data-usual hidden>`) and, on days with no notice, it shows "Town Hall hours" with the
usual office and phone hours from the Clerk Hub's This week's hours (`usual` in hours.json) and the phone
number, in a calm dark-teal box with no dot, sweep or gold edge. Without `data-usual` it stays hidden as before.
The Town Officials & Contacts page uses this in its combined "To contact the Town Board" + banner module.

The banner looks and moves like the sign's: dark red with the gold edge for a closure or holiday,
teal for changed hours, a band of light sweeping across every 5 seconds, the pulsing gold edge, the
beating dot and the large, faded, still holiday icon on the right (Luke's picks, layout B). It holds
still when the visitor's device asks for reduced motion. It is drawn at the sign's proportions
(up to 640 px wide); on narrow phone screens the lines wrap.

Tests: `python public/test_public_hours.py`; the banner is tested with jsdom
(`clerk-hub-hours/tests/block.test.js` in the Clerk project files).
