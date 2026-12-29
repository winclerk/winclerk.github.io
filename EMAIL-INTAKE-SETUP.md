# Logging emailed records requests: one-time setup

`records_requests.py` can read the Clerk's Inbox (luke@winchester.wi.gov; mail to clerk@ is forwarded
there) and log the messages that read like public records requests. Their received email waits until
the Clerk presses **Send received email** (or **Not a request**) in the Clerk Hub.

It needs the Town's Microsoft app (**Winchester Sync**, the one whose ID is in the `AZURE_CLIENT_ID`
secret) to be allowed to read mail. Today it can send mail but not read it. Pick one of the two ways.

## A. Read the Clerk's mailbox only (recommended)

Exchange Online's "RBAC for Applications" lets the app read luke@ and nothing else. Run in PowerShell
as a Global Admin (Exchange Online PowerShell module):

```powershell
Connect-ExchangeOnline
# Entra admin center > Enterprise apps > Winchester Sync: copy its Application ID and Object ID
$AppId    = "<Application ID>"
$ObjectId = "<Object ID from Enterprise apps>"
New-ServicePrincipal -AppId $AppId -ObjectId $ObjectId -DisplayName "Winchester Sync"
New-ManagementScope -Name "Clerk mailbox only" -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'luke@winchester.wi.gov'"
New-ManagementRoleAssignment -App $AppId -Role "Application Mail.Read" -CustomResourceScope "Clerk mailbox only"
# Check: should say InScope True for luke@ and False for anyone else
Test-ServicePrincipalAuthorization -Identity $AppId -Resource luke@winchester.wi.gov
```

Don't also add Mail.Read under App registrations > API permissions: that would let the app read every
mailbox in the Town's Microsoft 365. Microsoft says the new access can take up to 2 hours to start working.

## B. Simpler, but reads every mailbox

Entra admin center > App registrations > Winchester Sync > API permissions > Add a permission >
Microsoft Graph > Application permissions > **Mail.Read** > Add, then **Grant admin consent**.
Anyone holding the app's secret could then read every mailbox in the tenant, board members' too.

## Turning it on

In the Clerk Hub, Records requests > **Log emailed requests** (it writes `"email_intake": true` into
Records Requests/settings.json). The first run looks back 7 days. Until the permission works, the
Clerk gets one email a day saying the Inbox couldn't be read, and nothing else changes.

## What counts as a request

Mail in the Inbox (not Junk, not other folders) from outside winchester.wi.gov whose subject says
public/open records, records request, FOIA or freedom of information, or whose first lines mention the
public records law (or Wis. Stat. 19.31 to 19.39) and ask for something. Skipped: replies and forwards,
automatic replies, mailing lists, no-reply senders, mail that mentions an RR- reference number, and a
second email from an address already logged within 7 days (the Clerk is told instead). The type of
records is guessed from words in the email; the Clerk can fix it before sending the received email.
No AI and no Claude: plain rules on GitHub.
