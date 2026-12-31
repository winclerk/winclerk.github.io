# Short Term Rental tax quarterly returns: setup (Dec 31, 2026)

The online quarterly return (forms/web/quarterly-return-module.html), the returns and reminders job
(quarterly_returns.py, run by .github/workflows/quarterly_returns.yml) and the paper return
(forms/paper/Short-Term-Rental-Tax-Quarterly-Return.pdf, built by paper_forms.py). No Claude and no credits.

Plan: Claude Doc "Online quarterly return plan" (Luke's picks, Dec 31 2026). On Dec 31 Luke also renamed
accommodations tax and room tax to Short Term Rental everywhere (Ordinance 2026-08's title too), called permits and
authorizations licenses (so the "authorization number" is the license number), and made the Town
Treasurer the contact for filers: John, John@winchester.wi.gov, 608-772-2671. Switch the contact back to the Clerk
once the Clerk and Treasurer positions are combined: remove the "contact" entry for accommodations in
license_types.py (added by the license pull request #88; the emails and the paper return follow it), change the contact
lines in the website form, and change TREASURER_TO in quarterly_returns.py if someone else should get each return.

## TEST MODE

Built in test mode (Luke, Dec 31). Until Records Archive > Documents > Internal Only > Short Term Rental Tax Returns >
settings.json says `{"test_mode": false}`, every email the job sends (filer receipts, the Treasurer's copy of each
return, reminders 1 to 3) goes to luke@winchester.wi.gov with a yellow "would have gone to" banner, and the attorney
letter request is drafted to Luke alone. The first run writes settings.json with test mode on.

## How a return travels

1. The form works out lines 4 to 7 as the filer types (late fee and interest from today's date), asks for the
   marketplace statement when line 3 is used, and sends everything in one webhook call (form_type
   `quarterly_return`), files up to 3.5 MB together, like the license forms.
2. Make saves the return in Internal Only > Short Term Rental Tax Returns > Incoming as `<return number>.json`, then
   starts quarterly_returns.yml.
3. quarterly_returns.py checks it, numbers it QTR-YYYYMMDD-NN (a clash gets a free number and the receipt says so),
   works out lines 4 to 7 again for the record, files the answers, statements and a drawn signature in
   Returns/<year>/Q<n>/<number>/, adds a row to Quarterly Return Log.xlsx, emails the filer a receipt (return number
   for the check's memo line, the amount, payable to the Town of Winchester, mailed to the Treasurer, and "You filed
   online, so you don't need to mail a paper copy") and emails the Treasurer the return with a link to its folder.
   Replies to filers' emails go to the Treasurer.
4. Reminders: for each issued Short Term Rental license (License Register.xlsx) with no return for a quarter, reminder
   1, 2 and 3 go out 1, 15 and 30 days after the due date (at least 7 days apart if one is caught up late). 15 days
   after the final notice (day 45), a letter request to Gregory Harrold (gharrold@hsdlaw.net, cc gjh.sec@hsdlaw.net)
   is saved in Luke's Outlook Drafts, not sent, and Luke gets an email saying it's waiting.
   Reminders start with the 4th quarter of 2026 (due January 31, 2027), the first under Ordinance 2026-08.
   settings.json `"reminders_from": "YYYY-MM-DD"` moves that start.
5. Paper returns: the Treasurer or Clerk logs each one with a Hub note (kind `paper`), so its license gets no reminder.

## Hub notes (Internal Only > Short Term Rental Tax Returns > Hub notes, note-<key>-<ms>.json)

| kind | fields | does |
|---|---|---|
| `paid` | return_id, date, payment_note | marks the return Paid |
| `note` | return_id, note | adds a dated note |
| `void` | return_id, note | marks it Void (it no longer counts as filed) |
| `paper` | tax_year, quarter, license_number, received, business_name, total, note | logs a paper return |
| `stop_reminders` / `resume_reminders` | license_quarter (`<LICENSE>\|<year>Q<n>`, letters and digits only), note | stops or restarts reminders |
| `attorney_sent` | license_quarter | marks the letter request sent |

returns-view.json is what the Hub shows: each license's quarters (Not due yet, Filed, Paid, Reminder n sent, Attorney
request drafted or sent, Reminders stopped), no amounts. The Hub part comes after the Short Term Rental license
section is in the Hub.

## Make: one new route on the "Permit email workflow" router (module 12)

Not applied yet: add it after the pull request is merged, and only on Luke's yes. Put it before the fallback route
("Failed checks", index 5 has no filter). Module 28 (Graph token) already runs before the router.

### Route: "Quarterly return"

Filter (all must match):
- `{{2.form_type}}` equals `quarterly_return`
- `{{2.return_id}}` matches pattern `^QTR-\d{8}-\d{2}$`
- `{{2.payload}}` exists

Modules (copied from the records request route, modules 93, 95, 99, 96, 101):
1. HTTP PUT `https://graph.microsoft.com/v1.0/drives/b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq/root:/Internal Only/Short Term Rental Tax Returns/Incoming/{{2.return_id}}.json:/content`,
   Authorization from module 28 (as module 93 does), body `{{2.payload}}`, content type `application/json`.
2. Webhook response 200, body `{"ok":true,"return_id":"{{2.return_id}}"}`.
3. GitHub "Dispatch a workflow" for `quarterly_returns.yml` on `main` (as module 99, with the file name changed).
- Error handler on step 1: webhook response 200, body `{"ok":false}`. Error handler on step 3: Ignore.

The filter limits the file name to the return number's pattern, so nothing can reach another folder.

## Order of steps

1. Merge the pull request. The first run creates Internal Only/Short Term Rental Tax Returns, its folders, the log
   and settings.json (test mode on).
2. Add the Make route.
3. Paste the form into a Beaver Builder HTML module on the Short-Term Rental page (the page needs the "Town forms
   CSS" and "Town forms JS" snippets like the license forms). Send test returns: one with line 3 and a statement, one
   for an old quarter (late fee), one with a drawn signature on a phone. Check the log, the folder and the emails
   (all to Luke in test mode).
4. When it all looks right, set settings.json to `{"test_mode": false}`.

## Limits worth knowing

- The late fee is $50.00 plus 1% a month of the line 5 tax for each month or part of a month after the due date.
  The ordinance doesn't say how a part month counts; confirm with the Treasurer.
- Emails go out from the Clerk's mailbox (luke@), the only one the Town's Microsoft app sends from; replies go to the
  Treasurer.
- Logs on GitHub show return numbers and counts only (public repo).
- The old forms/paper/Accommodations-Tax-Quarterly-Return.pdf stays in the repo (nothing deleted). It's no longer
  rebuilt.
