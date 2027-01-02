# Staff Hub setup

The staff Hub is the Clerk Hub with a Microsoft 365 sign-in in place of Claude, at
**https://records.winchesterwi.com/hub/**. Luke, John and Adeline (and anyone added later) sign in with
their own winchester.wi.gov account and get the same Hub (Luke, Dec 31, 2026: "Everything should be
available to me, and John and Adeline should realistically have the same access as me as well").
Luke's Claude Hub stays as it is.

How it works: the Hub's own files are copied into `hub/` unchanged. `hub/staff/staff.js` signs the person
in (Microsoft's MSAL library, `hub/staff/msal-browser.min.js`, v5.32.0, MIT licence) and
`hub/staff/graphmcp.js` answers the Hub's Microsoft 365 calls from Microsoft Graph with that person's own
sign-in. The page can only open what SharePoint already lets that person open. No Claude, no credits.

Nobody can sign in until steps 1 to 4 are done. Until then the page only says the sign-in isn't set up.

## 1. Register the app in Microsoft Entra (about 10 minutes, Global Admin)

1. Open **entra.microsoft.com** > **Identity** > **Applications** > **App registrations** > **New registration**.
2. **Name:** `Winchester Clerk Hub`
3. **Supported account types:** *Accounts in this organizational directory only (Town of Winchester only - Single tenant)*.
4. **Redirect URI:** platform **Single-page application (SPA)**, address `https://records.winchesterwi.com/hub/`
   (with the slash at the end). Press **Register**.
5. On the app's **Overview**, copy the **Application (client) ID**. It isn't a secret.
6. **API permissions** > **Add a permission** > **Microsoft Graph** > **Delegated permissions**, and tick:
   - `Files.ReadWrite.All` (SharePoint and OneDrive files the person can already open)
   - `Mail.ReadWrite` (drafts in the person's own mailbox, from the Communication tab)
   - `Calendars.Read` (the person's own calendar, for the agenda item lists' meeting dates)
   - `User.Read` is already there.
   Press **Add permissions**, then **Grant admin consent for Town of Winchester** > **Yes**.
   Don't add any **Application** permissions and don't make a client secret: the page doesn't need either.

## 2. Only the people you choose can sign in

1. **Identity** > **Applications** > **Enterprise applications** > **Winchester Clerk Hub** > **Properties**.
2. **Assignment required?** **Yes** > **Save**.
3. **Users and groups** > **Add user/group** > add **Luke Huybrecht**, **John Grimmer** and **Adeline Huybrecht**
   > **Assign**. (Assigning a whole group here needs Entra ID P1; adding each person works on any plan.)

Anyone not on this list gets "Your account isn't set up for the Clerk Hub yet" when they try to sign in.

## 3. Put the client ID in the page

Edit `hub/staff/config.js` in GitHub and paste the Application (client) ID between the quotes of
`clientId: ""`, then **Commit changes**. (Or send the ID to Claude, who opens a small pull request for it.)

## 4. Share the Hub's SharePoint and OneDrive places

The staff Hub reads and saves the same files as Luke's Hub, as the signed-in person. Each person needs
**Edit** on these places. The simplest way: make one security group in the Microsoft 365 admin center
(**Teams & groups** > **Active teams & groups** > **Security groups** > **Add a security group**, for example
`Clerk Hub users`), add John and Adeline to it, and share each place below with the group once. Adding
someone later is then: add them to the group, and assign them to the app (step 2).

| Place | What the Hub uses it for |
|---|---|
| Records Archive site | License Register, license applications and notes (Permits), records requests and incident reports (Internal Only) |
| System Status site | ClerkHubStatus (status lights, hours, notices, homepage buttons, agenda work files) |
| Town Board site | Next Meeting, Internal Only agendas and minutes |
| Governance site | News drafts (Internal Only) |
| Luke's OneDrive: INBOUND-SCANS and INBOUND-SCANS-REVIEW | Documents (scan intake) |

Folders that have their own permissions (the Internal Only folders) need the group added on the folder too.
Whatever someone can open here, they can open in SharePoint itself, with or without the Hub.

### Keep the Short Term Rental tax returns folder to the Treasurer and the Clerk

Ordinance 2026-08 (Section VI.L) keeps quarterly returns confidential to the Treasurer, and Luke chose to keep
them closed to Adeline (Jan 2, 2027: "Close it to Adeline"). Do this before sharing Records Archive with the group:

1. In Records Archive > Documents > Internal Only, select **Short Term Rental Tax Returns** > **Manage access**
   (or **⋯** > **Manage access**) > **Advanced settings**.
2. **Stop Inheriting Permissions** > **OK**. The folder keeps the people who can open it today, and the
   `Clerk Hub users` group you add to Internal Only afterwards won't reach it.
3. Check that John Grimmer can open it, and don't add the `Clerk Hub users` group or Adeline here.

GitHub's returns job keeps working: it uses its own app permission, not these. In the staff Hub, the returns
section then tells anyone else that returns are open only to the Treasurer and the Clerk.

## 5. Try it

Open https://records.winchesterwi.com/hub/ in a private window and sign in. Edge or Chrome can install it
as its own app from the address bar's install button.

## What's different from Luke's Claude Hub

- **Run tiles, Sync now and Ask Claude** (records requests, fire and street signs) aren't shown: they start Claude.
- **GitHub starts at its next scheduled run** instead of right away (Luke's Hub starts it through his Make
  connection): within 30 minutes on weekdays for licenses, records requests, documents and incident reports,
  and with the hourly portal sync. The Make status light shows gray.
- **Calendar and mail are the person's own:** the agenda item lists show meetings from their calendar, and
  Communication drafts land in their own Drafts folder.

## Keeping it current

`hub/` is a copy of the Clerk Hub. After the Clerk Hub changes, copy it again, with every file of the live
Hub in one folder, and open a pull request with what changed:

    python3 tools/build_staff_hub.py /path/to/hub-files <Claude Hub version>

Checks: `node tools/test_staff_hub.js` (no packages needed).

## Turning it off

Set **Enabled for users to sign-in?** to **No** on the Enterprise application's Properties page, or delete
the app registration. The page then can't sign anyone in. Removing someone: take them off the app's
**Users and groups** and the security group.
