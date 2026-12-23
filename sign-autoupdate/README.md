# Window sign automatic updates

The Town Hall window sign (Raspberry Pi) installs its own software updates from this repository.
Nothing on the Pi is reachable from the internet, and no Claude or credits are used: the Pi asks
GitHub every 30 minutes whether there is something new, and right away when you press
**Sync sign** in the Clerk Hub.

## How it works

1. A sign update is a folder in `sign-updates/`, named with a number, like `0002-bigger-clock`.
2. It arrives as a pull request. Nothing reaches the sign until you merge it.
3. Within 30 minutes the Pi sees the new folder, or within about 2 minutes of a Sync sign press. It checks that **every** change to that folder
   came in through a pull request merged by the `winclerk` account. A change made any other way,
   for example by one of the automated jobs that save portal data, means the update is refused
   and nothing runs.
4. It downloads the folder at that exact version and checks each file against GitHub's copy.
5. Updates marked "after hours" wait until outside Monday-Friday 8 AM - 5 PM. "Anytime" ones go
   in at the next check. A Sync sign press installs whatever is approved right away, even during
   office hours (an update that needs a restart blanks the window for 1-2 minutes).
6. Before installing, it copies the sign's program files and its system files aside. Postings,
   the office banner status and logs are left alone, so a rollback never brings back old postings.
7. After installing, it checks the sign: its services are running, the page and every file the
   page loads come back from the sign's page server, `config.json` reads, the Python files have no
   typos, and the update's own `check.sh` passes.
8. **If anything fails, every file is put back and the Pi is not restarted.** The window keeps
   showing what it showed before.
9. An update that needs a restart is checked again a few minutes after the restart. If the sign
   isn't healthy then, the files are put back and the Pi restarts once more onto the old version.
   It never restarts more than that.
10. Updates go in number order. A failed one holds the ones after it until it is fixed (a new
    merged change to that folder) or tried again by hand.

## One-time setup at the sign

After this pull request is merged, wait 5 minutes, then in PowerShell on your laptop (one line):

```
ssh -t admin@192.168.66.21 "curl -fsSL -o ~/install_autoupdate.sh https://raw.githubusercontent.com/winclerk/winclerk.github.io/main/sign-autoupdate/install.sh && bash ~/install_autoupdate.sh"
```

Enter the sign's password when asked (twice at most; nothing shows while you type). The window
doesn't go blank. A good result ends with:

```
OK - automatic updates are on. The test update came through from GitHub.
```

If it says Problem instead, the sign is unchanged; send that screen to Claude.
If `192.168.66.21` doesn't answer, use `winchester-sign-1.local` instead.

## Sync sign

When the Clerk Hub's Sync sign note reaches the sign, `sign_refresh.py` (which already reloads
the postings) also touches `~/winchester-sign/cache/autoupdate-request`. The updater's timer
ticks every minute but only asks GitHub every 30 minutes, or when that file has changed. Signs
that got automatic updates before version 1.1 receive this through update 0003.

## Everyday commands (on the sign)

| What | Command |
|---|---|
| What's installed, waiting or failed | `winchester-sign-autoupdate --status` |
| Install a merged update right now, even in office hours | `sudo winchester-sign-autoupdate --now` |
| See what it would do, changing nothing | `sudo winchester-sign-autoupdate --check` |
| Try a failed update again | `sudo winchester-sign-autoupdate --retry 0002-name` |
| Pause automatic updates | `sudo systemctl disable --now winchester-sign-autoupdate.timer` |
| Turn them back on | `sudo systemctl enable --now winchester-sign-autoupdate.timer` |
| Full log | `cat /var/log/winchester-sign-autoupdate.log` |

From PowerShell, put `ssh -t admin@192.168.66.21 "` in front and `"` at the end of a command.
The sign also keeps a short summary in `~/winchester-sign/autoupdate-status.json`.

## Writing an update (for whoever builds the next one)

A folder `sign-updates/NNNN-short-name/` with:

- `update.json`
  ```json
  {"title": "What it does, in plain words", "when": "after_hours", "restart": "none", "timeout_minutes": 20}
  ```
  `when`: `after_hours` (default) or `anytime`. `restart`: `none` or `reboot`.
  Optional `"hosts": ["winchester-sign-1"]` limits it to some signs.
- `update.sh`: runs **as root** (not the sign user), from inside the folder, with no password
  prompts available. It gets these settings:
  `SIGN_USER` (admin), `SIGN_HOME`, `SIGN_DIR` (~/winchester-sign), `SIGN_UPDATE_ID`, and
  `AS_USER` (`runuser -u admin --`, for commands that should run as the sign's user).
  Exit 0 when done, 10 when it was already in place, anything else for failed.
  It must check the sign is the version it expects first, and change nothing if not.
  Don't restart the Pi from it; set `"restart": "reboot"` instead.
- `check.sh` (optional): runs after `update.sh`; exit 0 means the sign is fine.
- Any other files it needs.

Files `update.sh` creates or changes in the sign folder are given to the sign's user afterwards.
Software installed with apt is not taken back out by a rollback.

The older update scripts (`update_*.sh` that you copy over and run) ask for the password with
`sudo`, so they can't run unattended as they are. New updates are written in this format; the
manual way still works whenever you want it.

Don't change a folder after it has been installed: the sign won't run it again. Make a new number.
Merge with "Squash and merge" or "Create a merge commit". "Rebase and merge" can make a
multi-change pull request look unapproved to the sign, which then refuses it (safe, but you'd
have to make a new number).

## Files

- `sign_autoupdate.py`: the updater (on the sign in `/usr/local/lib/winchester-sign-autoupdate/`).
- `install.sh`: the one-time setup above. Its first lines also hold the commands to switch it off
  or remove it.
- `tests/test_autoupdate.py`: 35 tests against a stand-in GitHub and a practice sign folder
  (`python3 sign-autoupdate/tests/test_autoupdate.py`).
