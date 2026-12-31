# Window sign updates

Each numbered folder here is one software update for the Town Hall window sign. The sign installs
a folder by itself once it is merged into main through a pull request by winclerk. See
`sign-autoupdate/README.md` for how it works and how to write one.

- `0001-test-automatic-updates`: a test that changes nothing, so the one-time setup can show the
  whole path works.
- `0002-week-hours`: this week's hours page and hours-change banner (sign 1.15).
- `0003-sync-sign-checks-updates`: Sync sign also installs approved updates (updater 1.1).
- `0004-banner-icons`: holiday icons and line limits on the closure and hours banners (sign 1.16).
- `0005-banner-rotation`: two or more notices take turns on the banner, 10 seconds each, rolling up (sign 1.17).
- `0006-hours-line-order`: on a change of hours, the phone number right under the hours and the note last (sign 1.18).
- `0007-hours-page-zoom`: the hours page redrawn to fill the screen (Luke's design A), documents zoomed to their printed part, "Town Hall Hours" in the footer, hours page 15 seconds (sign 1.19).
- `0008-zoom-centered`: zoomed documents centered on the screen; in 1.19 they ran off the right edge (sign 1.20).
- `0009-hours-20-seconds`: the hours page shows 20 seconds each round again (sign 1.21).
- `0010-version-in-hub`: each check-in tells the Clerk Hub which software version the sign runs, for the Window sign light; nothing on the screen changes (sign 1.22).
- `0011-week-hours-in-hub`: each check-in also sends this week's office and phone hours as the sign shows them, for the Clerk Hub's Window sign hover; nothing on the screen changes (sign 1.23).
- `0012-meetings-coming-up`: a "Meetings coming up" page lists meetings on the Clerk's Outlook calendar that have no agenda posted yet (Luke's pick A); no page while the list is empty (sign 1.24).
- `0013-notices-30-days`: notices leave the window 30 days after they were posted, counting the posting day; they stay on the records portal and the news post. Agendas unchanged. `notice_max_days` in config.json changes the 30 (0 = no limit) (sign 1.25).
