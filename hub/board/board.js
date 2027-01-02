/* board.js: the Town Board's side of the staff Hub (Luke, Jan 2, 2027).
   - Agenda items: the Clerk's current Priority and Future lists, read only, with no names on who suggested
     what ("yes agenda items (and can they see the current list?)"). A suggestion is emailed from the member's
     own Town account to the Clerk's office only.
   - Draft agenda: the chair can mark it OK ("chair can ok the agenda"); the Clerk sees the OK.
   - Incident reports: view only, "with the exception of me and one other supervisor or the chair (which is
     decided per incident) who can make changes to update the incidents ... they should only update the current
     status". Staff (John, Adeline) can post too (Luke: "They can update") and pick each incident's updater.
   Reads agenda.json and incidents.json (written by GitHub: agenda_items.py, incident_reports.py) in
   Town Board site > All Town Board Files > Board Hub - Internal Only, and saves notes in its Notes folder.
   GitHub checks who saved each note (board_hub.py) before anything changes. No Claude, no credits. */
(function(){
"use strict";
const BOARD_DRIVE = "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV";
const BASE = "All Town Board Files/Board Hub - Internal Only";
const CLERK = "clerk@winchester.wi.gov";
const M365 = "Microsoft 365";
const REFRESH_MS = 120000;
const $ = id => document.getElementById(id);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function uri(name){ return "file:///" + BOARD_DRIVE + "/" + BASE + (name ? "/" + name : ""); }
function textOf(r){ return ((r && r.content) || []).filter(b => b.type === "text").map(b => b.text).join("\n"); }
function day(v){ const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v || "")); if(!m) return String(v || ""); return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString([], { month:"short", day:"numeric", year:"numeric" }); }
function when(v){ const d = new Date(String(v || "").replace(" ", "T")); return isNaN(d) ? String(v || "") : d.toLocaleString([], { month:"short", day:"numeric", hour:"numeric", minute:"2-digit" }); }

const st = { quorum:null, mcp:null, me:null, agenda:null, incidents:null, err:{}, notesId:null, pending:{}, open:{}, sugText:"" };

async function call(tool, input){
  try{ return { result:await st.mcp.callTool(M365, tool, input) }; }
  catch(e){ return { err:(e && e.code) || "error", msg:String(e && e.message || "") }; }
}
function errText(code){
  if(code === "tool_error") return "SharePoint didn't let this account open it. Ask the Clerk to check your access to Board Hub.";
  if(code === "needs_reauth") return "Sign in again to keep going.";
  return "Microsoft 365 didn't answer. Try again in a minute.";
}
async function readJson(name){
  const r = await call("read_resource", { uri:uri(name) });
  if(r.err) return { err:r.err };
  try{ return { value:JSON.parse(textOf(r.result)) }; }catch(e){ return { err:"unreadable" }; }
}
async function notesFolder(){
  if(st.notesId) return st.notesId;
  const r = await call("get_item", { uri:uri("Notes") });
  if(r.err || !r.result.payload || !r.result.payload.id) return null;
  st.notesId = r.result.payload.id; return st.notesId;
}
async function saveNote(name, note){
  const id = await notesFolder();
  if(!id) return { ok:false, why:"The Board Hub's Notes folder isn't there yet, or this account can't open it." };
  const r = await call("sharepoint_upload_file", { driveId:BOARD_DRIVE, parentItemId:id, filename:name, conflictBehavior:"fail",
                                                  content:JSON.stringify(Object.assign({ from:"Board page", saved:new Date().toISOString() }, note), null, 1) });
  return r.err ? { ok:false, why:"Nothing was saved. " + errText(r.err) } : { ok:true };
}

/* ---------- agenda items ---------- */
function renderLists(){
  const box = $("bhLists"); box.replaceChildren();
  if(st.err.agenda){ box.append(el("p", "bh-msg bad", errText(st.err.agenda))); return; }
  const a = st.agenda; if(!a){ box.append(el("p", "bh-help", "Loading…")); return; }
  for(const [key, label] of [["priority", "Priority"], ["future", "Future"]]){
    box.append(el("h3", null, label + " (" + (a[key] || []).length + ")"));
    const items = a[key] || [];
    if(!items.length){ box.append(el("p", "bh-help", "Nothing on this list.")); continue; }
    const ol = el("ol", "bh-list");
    for(const it of items){
      const li = el("li", null, it.text);
      if(it.section === "new") li.append(el("span", "bh-tag", "New business"));
      if(it.for) li.append(el("span", "bh-tag", "For " + day(it.for)));
      ol.append(li);
    }
    box.append(ol);
  }
}
function wireSuggest(){
  const f = $("bhSuggest"), t = $("bhSugText"), err = $("bhSugErr"), msg = $("bhSugMsg"), go = $("bhSugGo");
  t.addEventListener("input", () => { err.textContent = ""; });
  f.addEventListener("submit", async e => {
    e.preventDefault();
    const text = t.value.replace(/\s+/g, " ").trim();
    if(!text){ err.textContent = "Type the item first."; t.focus(); return; }
    go.disabled = true; go.textContent = "Sending…"; msg.textContent = ""; msg.className = "bh-msg";
    const me = st.me || {};
    const r = await call("send_mail", { to:CLERK, subject:"Agenda item suggestion from " + (me.name || me.email || "a board member"),
      body:"Agenda item suggestion, sent from the Town Board page of the Clerk Hub:\n\n" + text + "\n\n" + (me.name || "") + (me.email ? " (" + me.email + ")" : "") });
    go.disabled = false; go.textContent = "Send to the Clerk";
    if(r.err){ msg.className = "bh-msg bad"; msg.textContent = "It wasn't sent. " + (r.err === "needs_reauth" ? "Sign in again, then send it." : "Try again in a minute."); return; }
    t.value = ""; msg.className = "bh-msg ok"; msg.textContent = "Sent to the Clerk. It shows on the list once the Clerk adds it.";
  });
}

/* ---------- draft agenda ---------- */
function renderDrafts(){
  const box = $("bhDrafts"); box.replaceChildren();
  if(st.err.agenda){ box.append(el("p", "bh-msg bad", errText(st.err.agenda))); return; }
  const a = st.agenda; if(!a){ box.append(el("p", "bh-help", "Loading…")); return; }
  const drafts = a.drafts || [];
  if(!drafts.length){ box.append(el("p", "bh-help", "There's no draft agenda in Next Meeting right now.")); return; }
  for(const d of drafts){
    const row = el("div", "bh-row");
    const top = el("p", null);
    if(/^https:\/\//.test(d.url || "")){ const l = el("a", null, d.name); l.href = d.url; l.target = "_blank"; l.rel = "noopener"; top.append(l); }
    else top.append(d.name);
    top.append(el("span", "bh-meta", "  ·  changed " + when(d.modified)));
    row.append(top);
    const p = st.pending["ok-" + d.id];
    let state;
    if(d.ok_by && !d.changed_since_ok) state = "OK'd by " + d.ok_by + " on " + when(d.ok_at) + ".";
    else if(d.ok_by) state = "OK'd by " + d.ok_by + " on " + when(d.ok_at) + ", but the draft changed since.";
    else state = "Not OK'd yet.";
    row.append(el("p", "bh-meta", state));
    if(p) row.append(el("p", "bh-msg ok", "Your OK is saved. It's recorded at GitHub's next run, usually within an hour on weekdays."));
    else if(st.me && st.me.chair && (!d.ok_by || d.changed_since_ok)){
      const b = el("button", null, "OK this agenda"); b.type = "button";
      const m = el("p", "bh-msg"); m.setAttribute("aria-live", "polite");
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = "Saving…";
        const r = await saveNote("agenda-ok-" + Date.now() + ".json", { kind:"agenda-ok", draft_id:d.id, draft_name:d.name });
        if(!r.ok){ b.disabled = false; b.textContent = "OK this agenda"; m.className = "bh-msg bad"; m.textContent = r.why; return; }
        st.pending["ok-" + d.id] = true; renderDrafts();
      });
      const acts = el("div", "bh-acts"); acts.append(b); row.append(acts, m);
    }
    box.append(row);
  }
  if(st.me && !st.me.chair) box.append(el("p", "bh-help", "Only the chair can mark the agenda OK."));
}

/* ---------- incident reports ---------- */
const LABELS = [["incident_date", "Date"], ["incident_time", "Time"], ["location", "Where"], ["incident_types", "What kind"],
  ["description", "What happened"], ["injured_who", "Who was hurt"], ["injured_name", "Name"], ["injury", "Injury"], ["treatment", "Treatment"],
  ["work_missed", "Work missed"], ["damage", "Damage"], ["vehicle_unit", "Vehicle or unit"], ["property_owner", "Property owner"],
  ["police_called", "Police called"], ["police_report", "Police report"], ["witnesses", "Witnesses"], ["actions_taken", "Actions taken"],
  ["claim_number", "Insurance claim"], ["received", "Received"], ["reviewed", "Reviewed"], ["closed", "Closed"]];
function canPost(r){ const me = st.me || {}; return me.staff || (!!r.updater && r.updater === me.email); }
function renderIncidents(){
  const box = $("bhIncidents"), keep = document.activeElement && document.activeElement.id;
  box.replaceChildren();
  if(st.err.incidents){ box.append(el("p", "bh-msg bad", errText(st.err.incidents))); return; }
  const v = st.incidents; if(!v){ box.append(el("p", "bh-help", "Loading…")); return; }
  const reports = v.reports || [];
  if(!reports.length){ box.append(el("p", "bh-help", "No incident reports yet.")); return; }
  for(const r of reports){
    const d = el("details", "bh-row"); d.id = "bhinc-" + r.report_id;
    if(st.open[r.report_id]) d.open = true;
    d.addEventListener("toggle", () => { st.open[r.report_id] = d.open; });
    const s = el("summary", null, r.report_id);
    s.append(el("span", "bh-pill", r.status || "New"));
    s.append(el("span", "bh-meta", "  " + [day(r.incident_date), r.incident_types, r.location].filter(Boolean).join(" · ")));
    d.append(s);
    const dl = el("dl", "bh-dl");
    for(const [k, label] of LABELS) if(r[k]){ dl.append(el("dt", null, label), el("dd", null, k === "incident_date" ? day(r[k]) : r[k])); }
    d.append(dl);
    d.append(el("p", "bh-meta", r.updater ? "Status updates: " + (r.updater_name || r.updater) + " and the Clerk's office." : "Status updates: the Clerk's office (no board updater picked)."));
    const ups = r.status_updates || [];
    d.append(el("h3", null, "Status"));
    if(ups.length){ const ul = el("ul", "bh-status"); for(const u of ups.slice().reverse()){ const li = el("li"); li.append(el("span", "bh-meta", when(u.at) + " · " + u.by + ": "), u.text); ul.append(li); } d.append(ul); }
    else d.append(el("p", "bh-help", "No status updates yet."));
    const pend = st.pending["st-" + r.report_id];
    if(pend) d.append(el("p", "bh-msg ok", pend));
    if(canPost(r)) d.append(statusForm(r, v.status_max || 300));
    if(st.me && st.me.staff) d.append(updaterForm(r, v.members || []));
    box.append(d);
  }
  if(keep && $(keep)) $(keep).focus();
}
function statusForm(r, max){
  const f = el("form", "bh-form"); f.noValidate = true;
  const id = "bhst-" + r.report_id;
  const lab = el("label", null, "Post a status update"); lab.htmlFor = id;
  const t = el("textarea"); t.id = id; t.maxLength = max; t.rows = 2;
  const help = el("p", "bh-help", "Status only: what has happened since the last update, in up to " + max + " characters. No decisions or discussion; those belong at a noticed meeting.");
  help.id = id + "-help";
  const err = el("p", "bh-err"); err.id = id + "-err"; err.setAttribute("aria-live", "polite");
  t.setAttribute("aria-describedby", help.id + " " + err.id);
  t.addEventListener("input", () => { err.textContent = ""; });
  const go = el("button", null, "Post status"); go.type = "submit";
  const acts = el("div", "bh-acts"); acts.append(go);
  f.append(lab, t, help, err, acts);
  f.addEventListener("submit", async e => {
    e.preventDefault();
    const text = t.value.replace(/\s+/g, " ").trim();
    if(!text){ err.textContent = "Type the status first."; t.focus(); return; }
    go.disabled = true; go.textContent = "Saving…";
    const res = await saveNote("incident-status-" + r.report_id + "-" + Date.now() + ".json", { kind:"incident-status", report_id:r.report_id, text });
    go.disabled = false; go.textContent = "Post status";
    if(!res.ok){ err.textContent = res.why; return; }
    st.pending["st-" + r.report_id] = "Your status update is saved. It shows here after GitHub's next run, usually within an hour on weekdays.";
    renderIncidents();
  });
  return f;
}
function updaterForm(r, members){
  const f = el("form", "bh-form"); f.noValidate = true;
  const id = "bhup-" + r.report_id;
  const lab = el("label", null, "Board member who posts status updates"); lab.htmlFor = id;
  const sel = el("select"); sel.id = id;
  sel.append(new Option("Nobody (the Clerk's office only)", ""));
  for(const m of members) sel.append(new Option((m.name || m.email) + (m.role === "chair" ? " (chair)" : " (supervisor)"), m.email));
  sel.value = r.updater || "";
  const go = el("button", "ghost", "Save"); go.type = "submit";
  const msg = el("p", "bh-msg"); msg.setAttribute("aria-live", "polite");
  const acts = el("div", "bh-acts"); acts.append(sel, go);
  f.append(lab, acts, msg);
  if(!members.length) f.append(el("p", "bh-help", "No chair or supervisors are listed yet in Board Hub roles.json (System Status > ClerkHubStatus)."));
  f.addEventListener("submit", async e => {
    e.preventDefault();
    if(sel.value === (r.updater || "")){ msg.className = "bh-msg"; msg.textContent = "That's already who's picked."; return; }
    go.disabled = true;
    const res = await saveNote("incident-updater-" + r.report_id + "-" + Date.now() + ".json", { kind:"incident-updater", report_id:r.report_id, updater:sel.value });
    go.disabled = false;
    msg.className = res.ok ? "bh-msg ok" : "bh-msg bad";
    msg.textContent = res.ok ? "Saved. It takes effect at GitHub's next run, usually within an hour on weekdays." : res.why;
  });
  return f;
}

/* ---------- reports before a meeting (Luke, Jan 2 2027: "submit their statements prior to the meeting; should
   offer the option to drag and drop their own file or copy and paste into a block that'll format it into a
   document", then "not a statement--it's a report"). Saved in Notes; board_reports.py files it for the Clerk and makes the document. ---------- */
const S_EXT = /\.(docx|doc|pdf|odt|rtf|txt)$/i, S_MAX = 4 * 1024 * 1024;
function draftMeeting(name){ const m = /^Agenda_([A-Za-z]{1,4})TBM_(\d{4})(\d{2})(\d{2})_DRAFT/i.exec(name || ""); return m ? { date:m[2] + "-" + m[3] + "-" + m[4], kind:/^S/i.test(m[1]) ? "S" : "R" } : null; }
function meetingLabel(m){ const [y, mo, d] = m.date.split("-").map(Number); return (m.kind === "S" ? "Special" : "Regular") + " meeting, " + new Date(y, mo - 1, d).toLocaleDateString([], { month:"long", day:"numeric", year:"numeric" }); }
function fillMeetings(){
  const sel = $("bhSMeeting"), keep = sel.value;
  const seen = new Set(), opts = [];
  for(const d of (st.agenda && st.agenda.drafts) || []){ const m = draftMeeting(d.name); if(m && !seen.has(m.date + m.kind)){ seen.add(m.date + m.kind); opts.push(m); } }
  sel.replaceChildren();
  for(const m of opts) sel.append(new Option(meetingLabel(m), m.date + "|" + m.kind));
  sel.append(new Option("Another meeting", "other"));
  if(sel.dataset.chosen && [...sel.options].some(o => o.value === keep)) sel.value = keep;   // keep the member's own pick
  $("bhSOther").hidden = sel.value !== "other";
}
function sHow(){ return (document.querySelector('input[name="bhSHow"]:checked') || {}).value || "paste"; }
function b64(buf){ let s = ""; const a = new Uint8Array(buf); for(let i = 0; i < a.length; i += 0x8000) s += String.fromCharCode.apply(null, a.subarray(i, i + 0x8000)); return btoa(s); }
function wireReports(){
  const f = $("bhSForm"), err = $("bhSErr"), msg = $("bhSMsg"), go = $("bhSGo"), drop = $("bhSDrop"), input = $("bhSFile");
  let file = null;
  const showHow = () => { $("bhSPasteBox").hidden = sHow() !== "paste"; $("bhSFileBox").hidden = sHow() !== "file"; err.textContent = ""; };
  f.querySelectorAll('input[name="bhSHow"]').forEach(r => r.addEventListener("change", showHow));
  $("bhSMeeting").addEventListener("change", () => { $("bhSMeeting").dataset.chosen = "1"; $("bhSOther").hidden = $("bhSMeeting").value !== "other"; });
  const take = fl => {
    file = null; err.textContent = "";
    if(!fl) return;
    if(!S_EXT.test(fl.name)){ err.textContent = "That kind of file can't be used. Use Word, PDF, OpenDocument, RTF or text."; $("bhSFileName").textContent = "No file chosen."; return; }
    if(fl.size > S_MAX){ err.textContent = "That file is over 4 MB. Save a smaller copy, or paste the text instead."; $("bhSFileName").textContent = "No file chosen."; return; }
    file = fl; $("bhSFileName").textContent = "Ready to send: " + fl.name;
  };
  input.addEventListener("change", () => take(input.files && input.files[0]));
  ["dragenter", "dragover"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => take(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]));
  f.addEventListener("input", e => { if(e.target.id !== "bhSFile") err.textContent = ""; });
  f.addEventListener("submit", async e => {
    e.preventDefault();
    let meeting = null;
    if($("bhSMeeting").value === "other"){
      if(!/^\d{4}-\d{2}-\d{2}$/.test($("bhSDate").value)){ err.textContent = "Pick the meeting date."; $("bhSDate").focus(); return; }
      meeting = { date:$("bhSDate").value, kind:$("bhSKind").value };
    } else { const [d, k] = $("bhSMeeting").value.split("|"); meeting = { date:d, kind:k }; }
    const text = $("bhSText").value.trim();
    if(sHow() === "paste" && !text){ err.textContent = "Paste or type your report first."; $("bhSText").focus(); return; }
    if(sHow() === "file" && !file){ err.textContent = "Choose or drop your file first."; $("bhSFile").focus(); return; }
    go.disabled = true; go.textContent = "Sending…"; msg.textContent = ""; msg.className = "bh-msg";
    const ms = Date.now(), note = { kind:"report", meeting_date:meeting.date, meeting_kind:meeting.kind, title:$("bhSTitle").value.trim().slice(0, 100) };
    let res;
    if(sHow() === "file"){
      const id = await notesFolder(), ext = file.name.split(".").pop().toLowerCase(), name = "report-" + ms + "-upload." + ext;
      let buf = null;
      try{ buf = file.arrayBuffer ? await file.arrayBuffer() : await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsArrayBuffer(file); }); }catch(x){}
      if(!id || !buf){ res = { ok:false, why:!id ? "The Board Hub's Notes folder isn't there yet, or this account can't open it." : "The file couldn't be read." }; }
      else{
        const up = await call("sharepoint_upload_file", { driveId:BOARD_DRIVE, parentItemId:id, filename:name, conflictBehavior:"fail", contentBase64:b64(buf), expectedBytes:buf.byteLength });
        res = up.err ? { ok:false, why:"Nothing was sent. " + errText(up.err) } : await saveNote("report-" + ms + ".json", Object.assign(note, { file:name, file_name:file.name.slice(0, 120) }));
      }
    } else res = await saveNote("report-" + ms + ".json", Object.assign(note, { text }));
    go.disabled = false; go.textContent = "Send to the Clerk";
    if(!res.ok){ msg.className = "bh-msg bad"; msg.textContent = res.why; return; }
    f.reset(); file = null; delete $("bhSMeeting").dataset.chosen; $("bhSFileName").textContent = "Word, PDF, OpenDocument, RTF or text, up to 4 MB."; showHow(); fillMeetings();
    msg.className = "bh-msg ok"; msg.textContent = "Sent. The Clerk's office gets it, and you get the PDF by email, usually within 30 minutes. Sending another for the same meeting replaces this one.";
  });
}

/* ---------- quorum notices (Luke, Jan 2 2027: "the chairman and supervisors should also have the ability to
   post a quorum notice from their logins"). Adds a row to the Town Board site's Quorum Notices list with the
   member's own sign-in; quorum_notices.py checks it again, makes the notice and posts it. ---------- */
const Q_SHORT_H = 24, Q_MIN_H = 2;          // quorum_notices.py: SHORT_NOTICE_H, MIN_NOTICE_H (Wis. Stat. 19.84(3))
function qVal(id){ return $(id).value.replace(/[ \t]+/g, " ").trim(); }
function qStart(){ const v = $("bhQStart").value; const d = v ? new Date(v) : null; return d && !isNaN(d) ? d : null; }
function qHours(){ const d = qStart(); return d ? (d - Date.now()) / 3600000 : null; }
function qProblems(){
  const out = [], h = qHours(), end = $("bhQEnd").value ? new Date($("bhQEnd").value) : null;
  if(!qVal("bhQTitle")) out.push(["bhQTitle", "Add the meeting or event name."]);
  if(h == null) out.push(["bhQStart", "Add when it starts."]);
  else if(h < 0) out.push(["bhQStart", "The start time has already passed."]);
  else if(h < Q_MIN_H) out.push(["bhQStart", "It starts in less than 2 hours, and the law needs at least 2 hours' notice even with good cause."]);
  else if(h < Q_SHORT_H && !qVal("bhQCause")) out.push(["bhQCause", "It's less than 24 hours away, so add the good cause for the short notice."]);
  if(end && qStart() && end <= qStart()) out.push(["bhQEnd", "The end time is before the start."]);
  if(!qVal("bhQPlace")) out.push(["bhQPlace", "Add the place."]);
  if(!qVal("bhQPurpose")) out.push(["bhQPurpose", "Add what the meeting is about."]);
  return out;
}
function qStatus(r){
  if(r.NoticeStatus) return r.NoticeStatus;
  if(String(r.NoticeAction).startsWith("Cancel")) return "Cancel asked; it comes down at GitHub's next run.";
  if(String(r.NoticeAction).startsWith("Not yet")) return "Draft, not posted.";
  return "Waiting for GitHub's next run, usually within 30 minutes.";
}
function renderQuorum(){
  const box = $("bhQRows"); box.replaceChildren();
  if(st.err.quorum){ box.append(el("p", "bh-msg bad", errText(st.err.quorum))); return; }
  if(!st.quorum){ box.append(el("p", "bh-help", "Loading…")); return; }
  const rows = st.quorum.filter(r => { const d = new Date(r.StartTime); return isNaN(d) || d > Date.now() - 2 * 86400000; });
  if(!rows.length){ box.append(el("p", "bh-help", "None coming up.")); return; }
  for(const r of rows){
    const row = el("div", "bh-row");
    row.append(el("p", null, (r.Title || "Untitled") + "  ·  " + when(r.StartTime) + (r.Place ? "  ·  " + r.Place : "")));
    row.append(el("p", "bh-meta", qStatus(r)));
    const cancelled = /^Cancel/.test(r.NoticeAction) || /taken down/i.test(r.NoticeStatus);
    if(!cancelled){
      const b = el("button", "ghost", "Cancel this notice"); b.type = "button";
      const m = el("p", "bh-msg"); m.setAttribute("aria-live", "polite");
      b.addEventListener("click", async () => {
        if(b.dataset.sure !== "1"){ b.dataset.sure = "1"; b.textContent = "Yes, take it down"; m.className = "bh-msg"; m.textContent = "Press again to take the notice down. It's kept in the Clerk's records."; return; }
        b.disabled = true;
        const res = await call("quorum_cancel", { id:r.id });
        if(res.err){ b.disabled = false; m.className = "bh-msg bad"; m.textContent = "It wasn't cancelled. " + errText(res.err); return; }
        r.NoticeAction = "Cancel it"; renderQuorum();
      });
      const acts = el("div", "bh-acts"); acts.append(b); row.append(acts, m);
    }
    box.append(row);
  }
}
function wireQuorum(){
  const f = $("bhQForm"), err = $("bhQErr"), msg = $("bhQMsg"), go = $("bhQGo");
  const cause = () => { const h = qHours(); $("bhQCauseBox").hidden = !(h != null && h >= 0 && h < Q_SHORT_H); };
  $("bhQStart").addEventListener("input", cause); $("bhQStart").addEventListener("change", cause);
  f.addEventListener("input", () => { err.textContent = ""; });
  f.addEventListener("submit", async e => {
    e.preventDefault(); cause();
    const probs = qProblems();
    f.querySelectorAll("[aria-invalid]").forEach(x => x.removeAttribute("aria-invalid"));
    if(probs.length){ probs.forEach(([id]) => $(id).setAttribute("aria-invalid", "true")); err.textContent = probs.map(p => p[1]).join(" "); $(probs[0][0]).focus(); return; }
    go.disabled = true; go.textContent = "Posting…"; msg.textContent = ""; msg.className = "bh-msg";
    const end = $("bhQEnd").value ? new Date($("bhQEnd").value).toISOString() : "";
    const res = await call("quorum_add", { Title:qVal("bhQTitle"), Host:qVal("bhQHost"), StartTime:qStart().toISOString(), EndTime:end, Place:qVal("bhQPlace"),
      Address:qVal("bhQAddr"), Purpose:$("bhQPurpose").value.trim(), GoodCause:$("bhQCauseBox").hidden ? "" : $("bhQCause").value.trim(),
      SignerTitle:$("bhQSigner").value, NoticeAction:"Post it" });
    go.disabled = false; go.textContent = "Post the notice";
    if(res.err){ msg.className = "bh-msg bad"; msg.textContent = "It wasn't posted. " + errText(res.err); return; }
    f.reset(); if(st.me) $("bhQSigner").value = st.me.chair ? "Town Chair" : st.me.staff ? "Town Clerk" : "Town Supervisor"; cause();
    msg.className = "bh-msg ok"; msg.textContent = "Saved. GitHub makes and posts the notice at its next run, usually within 30 minutes, and emails you the PDF.";
    loadQuorum();
  });
}
async function loadQuorum(){
  const r = await call("quorum_rows", {});
  st.err.quorum = r.err || null;
  if(!r.err) st.quorum = r.result.payload || [];
  renderQuorum();
}

/* ---------- loading ---------- */
async function load(){
  const [a, i] = await Promise.all([readJson("agenda.json"), readJson("incidents.json")]);
  st.err.agenda = a.err || null; st.agenda = a.err ? st.agenda : a.value;
  st.err.incidents = i.err || null; st.incidents = i.err ? st.incidents : i.value;
  renderLists(); renderDrafts(); renderIncidents(); fillMeetings(); loadQuorum();
  const gen = [st.agenda && st.agenda.generated, st.incidents && st.incidents.generated].filter(Boolean).sort()[0];
  $("bhFoot").textContent = gen ? "GitHub last brought these up to date " + when(gen) + "." : "";
}
async function start(){
  wireSuggest(); wireQuorum(); wireReports(); fillMeetings();
  const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
  if(!mcp) return;
  st.mcp = mcp; st.me = window.STAFF_HUB_USER || null;
  if(st.me){
    $("bhWho").textContent = (st.me.name || st.me.email) + (st.me.chair ? " · Chair" : st.me.supervisor ? " · Supervisor" : st.me.staff ? " · Clerk's office" : "");
    if(st.me.staff) $("bhHub").hidden = false;
    $("bhQSigner").value = st.me.chair ? "Town Chair" : st.me.staff ? "Town Clerk" : "Town Supervisor";
  }
  await load();
  setInterval(() => { if(!document.hidden) load(); }, REFRESH_MS);
}
start();
window.__boardTest = { st, load, qProblems, renderQuorum, renderIncidents, renderDrafts, renderLists, canPost };
})();
