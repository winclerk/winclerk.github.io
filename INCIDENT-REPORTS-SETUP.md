# Incident reports: setup (Dec 30, 2026)

The incident report form (forms/web/incident-report-module.html), the log job (incident_reports.py, run by
.github/workflows/incident_reports.yml) and the Clerk Hub's Incident reports section. For Town employees,
officials and Fire Department members, not the public. No Claude and no credits.

## How a report travels

1. The form sends each attached file to Make in pieces (form_type `incident_piece`), then the report itself
   (form_type `incident_report`). Make takes at most 5 MB per webhook call; each piece is under 3.6 MB of text.
   Up to 5 files, 10 MB together. Photos are made smaller in the browser first.
2. Make saves each piece and the report in Records Archive > Documents > Internal Only > Incident Reports > Incoming,
   then starts incident_reports.yml.
3. incident_reports.py joins the pieces, checks each file's checksum and type (PDF, JPG, PNG or Word, read from the
   file itself), numbers the report IR-YYYYMMDD-NN, files everything in Reports/<year>/<number>/ (the report as a
   PDF, its answers, the files, a drawn signature), adds a row to Incident Report Log.xlsx, emails the Clerk the full
   report and emails the reporter a receipt if they gave an email address.
4. The Clerk Hub (Incident reports) shows the log from incidents-view.json. Its buttons (Mark reviewed, Close with an
   insurance claim number, Reopen, Add a note) save small notes in Hub notes; the next run applies them.

A report whose pieces haven't all arrived waits up to 30 minutes, then is logged with the missing files named.

## Make: two new routes on the "Permit email workflow" router (module 12)

Not applied yet: add them after the pull request is merged. Both go before the fallback route ("Failed checks",
index 5 has no filter). Module 28 (Graph token) already runs before the router.

### Route A: "Incident file piece"

Filter (all must match):
- `{{2.form_type}}` equals `incident_piece`
- `{{2.upload_key}}` matches pattern `^[A-Za-z0-9]{16}$`
- `{{2.file_no}}` matches `^[1-5]$`
- `{{2.piece_no}}` matches `^[1-8]$`
- `{{2.data}}` exists

Modules:
1. HTTP PUT `https://graph.microsoft.com/v1.0/drives/b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq/root:/Internal Only/Incident Reports/Incoming/{{2.upload_key}}-f{{2.file_no}}-p{{2.piece_no}}.b64:/content`,
   Authorization from module 28 (as module 93 does), body `{{2.data}}`, content type `text/plain`.
2. Webhook response 200, body `{"ok":true}`.
- Error handler on step 1: webhook response 200, body `{"ok":false}`.

### Route B: "Incident report"

Filter:
- `{{2.form_type}}` equals `incident_report`
- `{{2.upload_key}}` matches `^[A-Za-z0-9]{16}$`
- `{{2.report_id}}` matches `^IR-\d{8}-\d{2}$`
- `{{2.payload}}` exists

Modules (copied from the records request route, modules 93, 95, 99, 96, 101):
1. HTTP PUT `.../root:/Internal Only/Incident Reports/Incoming/{{2.upload_key}}.json:/content`, body `{{2.payload}}`,
   content type `application/json`.
2. Webhook response 200, body `{"ok":true,"report_id":"{{2.report_id}}"}`.
3. GitHub "Dispatch a workflow" for `incident_reports.yml` on `main` (as module 99, with the file name changed).
- Error handler on step 1: webhook response 200, body `{"ok":false}`. Error handler on step 3: Ignore.

Every value that goes into a file path is limited by the filter to letters and digits, so nothing can reach
another folder.

### Route C: "Incident chat notice" (added Dec 31, 2026)

Posts each new report, and each Clerk Hub change (reviewed, closed, reopened, a note or claim number), to the
"Incident Reports" group chat in Teams, with the report PDF attached. incident_reports.py builds the message and
only calls this route from 8 AM to 6 PM Central; outside those hours the posts wait in
Internal Only/Incident Reports/chat-queue.json for the first run after 8 AM.

Filter:
- `{{2.form_type}}` equals `incident_chat_notice`
- `{{2.report_id}}` matches `^IR-\d{8}-\d{2,3}$`
- `{{2.message_html}}` exists

Modules:
1. Microsoft Teams "Send a Message" (Clerk Microsoft connection, Chat Message, the Incident Reports chat
   `19:322faddeaf844e4d8bce28923e6e62e4@thread.v2`), HTML `{{2.message_html}}`, attachment `{{2.pdf_url}}`.
2. Webhook response 200, body `{"ok":true}`.
- Error handler on step 1 (the attachment didn't take): the same message without the attachment (it still links
  the PDF), then a webhook response 200 `{"ok":true,"attached":false}`. Its own error handler: webhook response 500
  `{"ok":false}`, so the post stays in the queue and is tried again next run.

## Order of steps

1. Merge the pull request. The first run creates Internal Only/Incident Reports and its folders and the log.
2. Add the two Make routes.
3. Publish the Clerk Hub's Incident reports section.
4. Paste the form into a new winchesterwi.com page with no menu link (Beaver Builder HTML module; the page needs
   the "Town forms CSS" and "Town forms JS" snippets like the license forms). Send one test report with a photo and
   a big PDF, then check the log, the folder and both emails.
5. Share the page's address with staff, the Board and the Fire Department with the Incident Reporting Policy.

## Limits worth knowing

- Each piece is a Make operation (about 2 per piece, 3 for the report), so a report with one 8 MB PDF uses about 9.
- Logs on GitHub show report numbers only (public repo).
- The page has no menu link, but anyone with its address can open it. Every report is checked before it's logged,
  and the hidden box stops simple robots.
