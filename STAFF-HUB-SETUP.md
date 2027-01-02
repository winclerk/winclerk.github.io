# Staff Hub setup

The staff Hub is the Clerk Hub with a Microsoft 365 sign-in in place of Claude, at
**https://records.winchesterwi.com/hub/**. Luke, John and Adeline (and anyone added later) sign in with
their own winchester.wi.gov account and get the same Hub (Luke, Dec 31, 2026: "Everything should be
available to me, and John and Adeline should realistically have the same access as me as well").
Luke's Claude Hub stays as it is.

The Town Board chair and supervisors get their own page, **https://records.winchesterwi.com/hub/board/**
(Luke, Jan 2, 2027), with no board papers:
- **Agenda items:** the current Priority and Future lists, read only, with no names on who suggested what. A
  suggestion is emailed from the member's own account to clerk@winchester.wi.gov only, so only the Clerk sees it.
- **Draft agenda:** the chair can mark the next meeting's draft OK. The Clerk sees who OK'd it and whether the
  draft changed since.
- **Quorum notices:** the chair and supervisors post their own notices (Luke: "the chairman and supervisors
  should also have the ability to post a quorum notice from their logins"). The page adds a row to the Town
  Board site's Quorum Notices list under their name, and the existing quorum notice job posts it as before.
- **Statements:** before a meeting, the chair and supervisors send their statement by pasting it (it's made
  into a document on the newest Communication template in TEMPLATES) or by dropping in their own file (Word,
  PDF, OpenDocument, RTF or text, up to 4 MB). GitHub files it in Next Meeting > Internal Only > Statements as
  `Statement_RTBM_<date>_Supervisor-<Last name>` (.docx and .pdf, or the PDF they sent) and emails the PDF to
  clerk@winchester.wi.gov and the member only (`board_statements.py`, with the quorum notice runs, every 30
  minutes, 6 AM to 10 PM). A second statement for the same meeting replaces the first. You decide when a
  statement goes in the packet.
- **Incident reports:** view only, without the reporter's contact details or the Clerk's notes. For each
  incident, staff pick one supervisor or the chair who can post short status updates, along with staff (Luke,
  John, Adeline). Status updates have no replies or discussion. They also go into the report's notes in the Hub.
Nothing on the page lets one board member see what another sent the Clerk, so the page is no place to
deliberate. Staff see the same page from the "Town Board page" button on the Hub.

How it works: the Hub's own files are copied into `hub/` unchanged. `hub/staff/staff.js` signs the person
in (Microsoft's MSAL library, `hub/staff/msal-browser.min.js`, v5.32.0, MIT licence) and
`hub/staff/graphmcp.js` answers the Hub's Microsoft 365 calls from Microsoft Graph with that person's own
sign-in. The page can only open what SharePoint already lets that person open. No Claude, no credits.

Nobody can sign in until steps 1 to 4 are done, and the Town Board page needs steps 5 and 6 as well. Until then the page only says the sign-in isn't set up.

## 1. Register the app in Microsoft Entra (about 10 minutes, Global Admin)

1. Open **entra.microsoft.com** > **Identity** > **Applications** > **App registrations** > **New registration**.
2. **Name:** `Winchester Clerk Hub`
3. **Supported account types:** *Accounts in this organizational directory only (Town of Winchester only - Single tenant)*.
4. **Redirect URI:** platform **Single-page application (SPA)**, address `https://records.winchesterwi.com/hub/`
   (with the slash at the end). Press **Register**. Then on **Authentication**, under the same platform, **Add URI**
   `https://records.winchesterwi.com/hub/board/` > **Save**.
5. On the app's **Overview**, copy the **Application (client) ID**. It isn't a secret.
6. **API permissions** > **Add a permission** > **Microsoft Graph** > **Delegated permissions**, and tick:
   - `Files.ReadWrite.All` (SharePoint and OneDrive files the person can already open)
   - `Sites.ReadWrite.All` (the Quorum Notices list, which the person can already add to in SharePoint)
   - `Mail.ReadWrite` (drafts in the person's own mailbox, from the Communication tab)
   - `Mail.Send` (the board page's agenda suggestions; the page sends only to clerk@winchester.wi.gov)
   - `Calendars.Read` (the person's own calendar, for the agenda item lists' meeting dates)
   - `User.Read` is already there.
   Press **Add permissions**, then **Grant admin consent for Town of Winchester** > **Yes**.
   Don't add any **Application** permissions and don't make a client secret: the page doesn't need either.
7. **App roles** > **Create app role**, three times. For each: **Allowed member types** *Users/Groups*,
   tick **Do you want to enable this app role?**, then **Apply**.

   | Display name | Value | Description |
   |---|---|---|
   | Staff | `Staff` | The whole Clerk Hub and the Town Board page |
   | Chair | `Chair` | The Town Board page, with the agenda OK |
   | Supervisor | `Supervisor` | The Town Board page |

   The page goes by these to choose what to show. GitHub checks every note again against its own list
   (step 6), so a role here can't change anything on its own.

## 2. Only the people you choose can sign in

1. **Identity** > **Applications** > **Enterprise applications** > **Winchester Clerk Hub** > **Properties**.
2. **Assignment required?** **Yes** > **Save**.
3. **Users and groups** > **Add user/group** > add **Luke Huybrecht**, **John Grimmer** and **Adeline Huybrecht**,
   **Select a role** > **Staff** > **Assign**. (Assigning a whole group here needs Entra ID P1; adding each person
   works on any plan.)
4. **Add user/group** again for the chair with the role **Chair**, and once for each supervisor with the role
   **Supervisor**. A board member who signs in at the Hub's address goes to the Town Board page.

Anyone not on this list gets "Your account isn't set up for the Clerk Hub yet" when they try to sign in.
Someone on it without a role gets "your account doesn't have a Clerk Hub role yet".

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

## 5. The Town Board page's folder

The first GitHub run after this is merged makes **Town Board site > All Town Board Files > Board Hub -
Internal Only** with a **Notes** folder in it. The portal sync never publishes a folder with "Internal Only" in
its name. Then:

1. On **Board Hub - Internal Only** > **Manage access** > **Advanced settings** > **Stop Inheriting Permissions**.
2. Give the `Clerk Hub users` group and Luke **Edit**, and the chair and each supervisor **Read**.
3. On **Notes** inside it, stop inheriting again and give the chair and each supervisor **Edit** too. That's where
   the page saves an agenda OK, a status update or a statement until GitHub picks it up (within 30 minutes).
4. On **Notes > Processed**, stop inheriting and remove the chair and supervisors, so only staff see what was
   sent. (GitHub keeps no statement text there, but it keeps the rest of each note.)
5. For the draft agenda link to open, the chair needs **Read** on Next Meeting > Internal Only. Without it,
   the chair can still press OK but can't open the draft from the page.
6. Board members already add rows to the **Quorum Notices** list in SharePoint; the page needs nothing more.

## 6. Say who the chair and supervisors are, for GitHub

The same first run makes **System Status > ClerkHubStatus > Board Hub roles.json**, with staff filled in. Open it
in SharePoint and type the chair's and supervisors' Town addresses, and the names to show:

    { "staff": ["luke@winchester.wi.gov", "john@winchester.wi.gov", "adeline@winchester.wi.gov"],
      "chair": "chair's address", "supervisors": ["first supervisor", "second supervisor"],
      "names": { "chair's address": "Name", "first supervisor": "Name" } }

GitHub trusts this file and SharePoint's record of who saved each note, never what a note says about itself.
Only staff can open ClerkHubStatus. Until the chair is listed, agenda OKs are refused and filed with the reason.

## 7. Try it

Open https://records.winchesterwi.com/hub/ in a private window and sign in. Edge or Chrome can install it
as its own app from the address bar's install button.

## What's different from Luke's Claude Hub

- **Run tiles, Sync now and Ask Claude** (records requests, fire and street signs) aren't shown: they start Claude.
- **GitHub starts at its next scheduled run** instead of right away (Luke's Hub starts it through his Make
  connection): within 30 minutes on weekdays for licenses, records requests, documents and incident reports,
  and with the hourly portal sync. The Make status light shows gray.
- **Town Board page** button on the account chip at the bottom right.
- **Calendar and mail are the person's own:** the agenda item lists show meetings from their calendar, and
  Communication drafts land in their own Drafts folder.

## Keeping it current

`hub/` is a copy of the Clerk Hub. After the Clerk Hub changes, copy it again, with every file of the live
Hub in one folder, and open a pull request with what changed:

    python3 tools/build_staff_hub.py /path/to/hub-files <Claude Hub version>

`hub/board/` is the staff Hub's own page and isn't copied from the Clerk Hub.

Checks: `node tools/test_staff_hub.js` (no packages needed), `python3 tools/test_board_hub.py` and
`python3 tools/test_board_statements.py`.

## Turning it off

Set **Enabled for users to sign-in?** to **No** on the Enterprise application's Properties page, or delete
the app registration. The page then can't sign anyone in. Removing someone: take them off the app's
**Users and groups** and the security group. For a board member who leaves, also take them off Board Hub -
Internal Only and Notes, and out of Board Hub roles.json.
