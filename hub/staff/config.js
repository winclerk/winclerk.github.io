/* Staff Hub settings (see STAFF-HUB-SETUP.md at the top of the repository).
   clientId: the Application (client) ID of the Entra app "Winchester Clerk Hub" (setup step 1).
   It isn't a secret: it only names the app, and only people assigned to the app can sign in. */
window.STAFF_HUB_CONFIG = {
  clientId: "",
  tenant: "winchester.wi.gov",
  // What the Hub may do as the signed-in person, and nothing more than they can already do themselves:
  // read and save SharePoint and OneDrive files they can open, draft mail in their own mailbox,
  // read their own calendar; on the board page, send an agenda suggestion to the Clerk's office only and add or
  // cancel their own rows in the Town Board site's Quorum Notices list (Sites.ReadWrite.All).
  scopes: ["User.Read", "Files.ReadWrite.All", "Sites.ReadWrite.All", "Mail.ReadWrite", "Mail.Send", "Calendars.Read"]
};
