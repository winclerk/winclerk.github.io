# Homepage buttons: the quick links at the top of winchesterwi.com

The homepage's quick-link buttons (Text the Town, Tax Season Hub, View 2027 Budget on Dec 26 2026) are
managed from the Clerk Hub, so changing them no longer means editing Beaver Builder (Luke, Dec 26 2026:
"they change fairly often and it's always a huge pain"). Luke picked layout B: the homepage row on top,
up to 4 spots, and a shelf of saved buttons under it, so a seasonal button goes back up with one press.

How it gets there (no Claude, no credits):

1. The Clerk Hub's **Homepage buttons** screen (Communication > Notices) saves `homepage-buttons.json`
   in `ClerkHubStatus` (System Status SharePoint site), next to the window sign's notes:
   `{"kind": "homepage-buttons", "buttons": [{"title", "line", "link", "icon", "show", "when", "from",
   "until", "yearly"}, ...]}`. `show: true` = on the homepage row (in that order), anything else = on the
   shelf. It then starts Make's Portal sync scenario, so the next step runs right away.
2. `public/public_hours.py` (the "Website hours" workflow, after every portal sync and hourly) publishes
   the homepage row as `public/homepage-buttons.json`
   (https://records.winchesterwi.com/public/homepage-buttons.json): up to 4 buttons, each needing a
   title and a link that starts with `/` (a page on winchesterwi.com) or `https://`. Titles stop at 40
   characters, the line under them at 48. Until the Hub saves its first list, the Dec 26 buttons go out.
3. `public/homepage-buttons.js` (Simple Custom CSS and JS: JavaScript, footer, front end, all pages)
   draws the buttons that are on today. Dated buttons show from their From day through their Until day;
   "every year" repeats on the same days each year, also across New Year. The last list is kept in the
   visitor's browser so it shows at once next time; if the file can't be read, the buttons written in
   the module stay.

Beaver Builder: paste `public/homepage-buttons-module.html` into one HTML module in place of the three
old button modules (set those to Visibility: Never; setting them back is the undo). One gap everywhere:
8px between the buttons and around them on a phone (the row reaches the screen's edges, and the
Beaver Builder row, column and module add no space above or below it; the header's own 8px sits above
it), 16px on a computer. Every button has the same layout (icon column, words, arrow column), so icons and arrows line
up. 2 or 3 buttons share one row on a computer; 4 share one row from 1025px, two rows of two below that.

Tests: `python public/test_public_hours.py` (the publisher); the buttons are tested in a browser with
`website/homepage-buttons/tests/` in the Clerk project files.
