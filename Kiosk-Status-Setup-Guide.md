# Records Kiosk Status: Setup Guide

Town of Winchester · added 2026-11-29

## What it does

The Town Hall records kiosk (the iMac) now reports its status the same way the window sign does:

- **Email alerts (Healthchecks.io), same timing as the window sign.**
  - **iMac off, asleep, logged out or offline:** the kiosk stops checking in, and Healthchecks.io emails you after about 5 minutes.
  - **A problem that lasts 5 minutes:** you're emailed. The problems are: the Winchester Kiosk app isn't running, Chrome isn't open, or the kiosk is stuck on an error page or outside site while nobody is using it.
  - **When it's fixed:** you get a second email.
  - **Ignored:** the first 5 minutes after the iMac or the kiosk app starts.
- **Clerk Hub.** A **Kiosk** light in the status strip, and a **Records kiosk** card with four rows:
  - **Checking in:** whether the kiosk is checking in.
  - **Showing the website:** which page it's on.
  - **Resets working:** when it last wiped itself after a visitor and when it last reloaded.
  - **Use:** visits today and yesterday.
- **winchesterwi.com/status.** A **Records kiosk** line ("Ready for visitors", or a short problem note). It appears by itself after the kiosk's first check-in, and nothing on the page needs to change.

**Timing:** the hub card and the website line update with each hourly health report (about :50 past the hour, 6:50 AM to 11:50 PM). The emails come straight from Healthchecks.io within minutes.

**Self-fix:** if nobody is using the kiosk and it's stuck on an error page or an outside site, the check-in sends Chrome back to the homepage. You're only emailed if that doesn't work for 5 minutes, for example when winchesterwi.com itself is down.

**What it sends:** whether the kiosk app and Chrome are running, the kind of page showing (homepage, website, portal, outside site, error), the outside site's name while a visitor is on one, reset and reload times, and daily counts. It sends nothing typed, no full page addresses and no IP address. The public website line only ever says one of a few plain phrases.

**Visits:** a visit is counted when someone uses the mouse or keyboard after a reset. Two visitors less than 2 minutes apart count as one.

## Files

| File | Where it goes |
|---|---|
| `system_health.py`, `public_status.py`, `PUBLIC_STATUS.md` | Portal repo, root (replace) |
| `.github/workflows/system_health.yml` | Portal repo (replace) |
| `kiosk_checkin.py`, `gov.winchester.kiosk-checkin.plist`, `install_kiosk_checkin.sh`, `uninstall_kiosk_checkin.sh` | iMac, installed by the installer (Part C) |
| Clerk Hub | Already updated |

The kiosk app (`Winchester Kiosk`) and its Chrome profile don't change.

---

## Part A: Healthchecks.io (any computer)

1. Sign in at **healthchecks.io** (the same account and project as the window sign's check).
2. Click **Add Check**. Set:
   - **Name:** Records kiosk (this is the name shown in the hub and on the website)
   - **Tags:** kiosk (exactly this; it's how the health report finds it)
   - **Period:** 1 minute, **Grace:** 4 minutes (the same as the window sign)
3. Copy the check's **ping URL** (it starts with `https://hc-ping.com/`). You need it in Part C.
4. Make sure the check's email notification is on, the same as the sign's.
5. Open the project's **Settings**, find **API Access**, and create API keys if there aren't any yet. Copy the **read-write** key (not the read-only one). You need it in Part B.
   - It has to be the read-write key because Healthchecks.io only gives the kiosk's status details to read-write keys. It is stored only in GitHub's secrets and never goes on the iMac.

## Part B: GitHub (portal repo `winclerk/winclerk.github.io`)

1. **Add the key.** Go to **Settings** > **Secrets and variables** > **Actions** > **New repository secret**.
   - **Name:** HC_API_KEY
   - **Secret:** the read-write key from step A5
   - Click **Add secret**.
2. **Upload the files.** Go to **Add file** > **Upload files**, drop in `system_health.py`, `public_status.py` and `PUBLIC_STATUS.md`, and commit.
3. **Update the workflow.** Open `.github/workflows/system_health.yml`, click the **pencil**, select everything and delete it, paste the new file's contents, and commit.
   - The only change is one new line, `HC_API_KEY: ...`.
4. **Run it once.** Go to **Actions** > **System health report** > **Run workflow**.
   - In the log, look for `"kiosks"`.
   - Before Part C it shows `"status": "new"`, which means it's waiting for the first check-in. That's expected.

## Part C: The iMac (in your admin account)

1. Put the `kiosk-checkin` folder from the zip on your admin account's Desktop. A USB stick works best.
2. Open **Terminal**: Finder > **Applications** > **Utilities** > **Terminal**.
3. Type `bash` followed by one space. **Don't press Return yet.**
4. Drag `install_kiosk_checkin.sh` from the folder into the Terminal window. Its location appears after `bash `. Now press **Return**.
5. When it asks, paste the ping URL from step A3 and press **Return**.
6. If it asks for a password, type your admin password and press **Return**. Nothing shows while you type; that's normal.
7. Expect **Test ping reached Healthchecks.io.** and **Done.**
   - On healthchecks.io, the check's log shows a "log" entry from the test.
8. Restart the iMac.
   - Once the Kiosk account logs in, the check turns green on healthchecks.io within about 2 minutes.

If you see **That doesn't look like a Healthchecks.io ping URL**, copy the URL again from the check's page and repeat steps 3–5.

If you see **the test ping didn't get through**, check that the iMac is online and the URL is right, then repeat steps 3–5. If it still fails, send me what Terminal printed.

## Part D: Check it

- **Clerk Hub:** after the next health report, or right away if you run the workflow as in step B4, the **Kiosk** light is green and the card shows "Homepage".
- **winchesterwi.com/status:** after the next health report, **Records kiosk · OK · Ready for visitors** appears. Purge the LiteSpeed cache if it doesn't show.

## Tests to do on the real iMac (then have a second person repeat them)

| # | Test | Expected |
|---|---|---|
| 1 | Restart the iMac, wait 3 minutes | Check is green on healthchecks.io; no email |
| 2 | Use the kiosk for a minute, walk away 3 minutes | Next health report: hub "Use" shows 1 more visit; "Resets working" shows the new wipe time |
| 3 | Command-Q Chrome | Chrome comes back; no email |
| 4 | Command-Option-Esc > Force Quit **Winchester Kiosk** | It restarts within about 10 seconds; no email |
| 5 | Turn off the iMac's Wi-Fi (or unplug its network cable) for 8 minutes | "Down" email within about 6 minutes; "Up" email after you turn it back on |
| 6 | Shut the iMac down for 8 minutes, then turn it on | "Down" email; "Up" email once the Kiosk account is back |
| 7 | In the log (`/Users/Shared/Winchester Kiosk log.txt`) | Lines starting "Check-in:" only when a problem was noticed or cleared |

For planned work on the kiosk, **pause the check on healthchecks.io first**. The hub then shows "Alerts paused", and the website shows "Paused for maintenance".

## If something's off

- **Hub says "Waiting for the kiosk's first check-in" after a restart:**
  - Check that the check on healthchecks.io has pings.
  - If it has none, Parental Controls may be blocking the check-in. Tell me and I'll adjust it.
- **Hub says "Can't see the page":** Chrome's **View > Developer > Allow JavaScript from Apple Events** got turned off in the Kiosk account. That also stops the glow and the portal panel. Turn it back on (kiosk setup guide, step 2.1).
- **Hub says "Not set up yet: add the HC_API_KEY secret":** Part B, step 1.
- **Hub says the health report "couldn't read Healthchecks.io (HTTP 401)":** the HC_API_KEY secret is wrong or is the read-only key.
- **Hub says "No Healthchecks.io check tagged kiosk":** add the tag `kiosk` to the check (step A2).
- **Change the ping URL:** run the installer again (Part C, steps 2–7).

## Remove it

1. In Terminal in your admin account, type `bash `, drag in `uninstall_kiosk_checkin.sh`, and press **Return**.
2. Restart the iMac.
3. Pause or delete the check on healthchecks.io.
4. The hub card goes away once the check is deleted.

The kiosk keeps working throughout.

**Rollback (GitHub):** restore the previous `system_health.py` and `public_status.py` from the repo history, or just delete the HC_API_KEY secret. Without the key, the kiosk shows "Not set up" and nothing else changes.

## Testing record (2026-11-29)

- **iMac check-in script:** 40/40 simulated checks.
  - Normal running; visitor counting; outside site while in use; stuck off the website (sent home, emailed only after 5 minutes); error page; Chrome closed; Chrome with no window; kiosk app stopped.
  - Startup grace after a restart and after the kiosk app starts.
  - Admin account ignored; test ping; offline; garbled settings, state and log; idle unreadable; hostile site names.
  - Compatible with the iMac's built-in Python 2.7 (vermin).
- **Installer:** bad or unsafe URLs refused; the URL is kept on re-run; missing files caught; test ping failure reported; uninstall. Shellcheck clean.
- **Health report and public file:** 43/43 mocked checks.
  - Not set up, normal, wrong key, read-only key, garbled or missing ping details, and "new", "grace", "down", "paused" and "fail" states.
  - The public file holds no site names or counts, kiosk changes trigger a commit, and the emails escape text and say the right things.
- **Clerk Hub:** 155/155 checks × 3 passes.
  - Every state above, two kiosks, an old health report, an old report version without the kiosk, and markup in the name shown as text.
  - Hover overview, light jumps to its card, 320–1440 px with no sideways scroll, and axe WCAG 2.2 AA clean in light and dark.
- **Website block:** rendered with the kiosk line added; no code change needed.
- **Not yet verified (needs the real systems):**
  - The AppleScript commands on the iMac (Chrome page reading, sending it home).
  - Python 2.7 and curl on High Sierra reaching hc-ping.com.
  - Healthchecks.io's real API answers.
  - Real-device tests above and second-person sign-off.
