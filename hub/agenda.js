{
/* ======================================================= Agenda tab
   Emails the Town Board agenda and makes a print set, with no Claude and no credits.
   The tab lists agenda PDFs in Town Board > All Town Board Files > Next Meeting. Sending saves a
   small note (agenda-<test|send|print>-<time>.json) in System Status > Agenda Distribution, then
   asks Make to run the "Portal sync" scenario with workflow = dog_licenses.yml; GitHub's
   "Agenda emails and print sets" run (agenda_distribute.py) starts when that run finishes, emails
   the agenda from the Clerk mailbox, makes the print set, and files the note in Processed with its
   result. Recipients come only from "Agenda email settings.txt" in that folder (the script never
   takes them from a note). A test goes only to the Clerk mailbox.
   Word drafts: the tab also lists agenda Word files in Next Meeting > Internal Only (named like
   Agenda_RTBM_20261214_DRAFT.docx), and takes a pasted SharePoint link to one. "Publish and send"
   saves a note with draft_id (or draft_link); the script renames the Word file to drop _DRAFT,
   saves its PDF in Next Meeting, then emails and prints it. A test from a draft changes nothing.
   Teams meeting: "Set up Teams meeting" on a Word draft saves an agenda-meeting note. The script reads
   the meeting time from the draft, uses a Teams meeting or town hall already on the Clerk's calendar at
   that time, or else makes one and invites the "Invite:" people in the settings file, then puts the join
   link, Meeting ID and passcode in the draft (agenda_meeting.py). "Try it on a test copy" (meetingtest)
   invites nobody and saves a filled-in copy in Agenda Distribution/Test copies instead. */
const M365 = "Microsoft 365", MAKE = "Make";
const AG = {
  boardDrive: "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV",
  nextMeeting: "01A4XDPT4LD5O5D4INGBGJGVLESNJQ4JMC",      // All Town Board Files/Next Meeting
  nextMeetingUrl: "https://townofwinchester54557.sharepoint.com/Shared%20Documents/All%20Town%20Board%20Files/Next%20Meeting",
  internalOnly: "01A4XDPT4POGTGNVCEBNCZLBWQGRUO5VDJ",     // Next Meeting/Internal Only (Word drafts)
  internalOnlyUrl: "https://townofwinchester54557.sharepoint.com/Shared%20Documents/All%20Town%20Board%20Files/Next%20Meeting/Internal%20Only",
  host: "townofwinchester54557.sharepoint.com",
  statusDrive: "b!yolpBp9DyUC7pJ44zW8tkhHSq8Fw5TdMvdMW8xGaHx3l3IAJrHWaS61wVKEezrNx",
  work: "01UPAVATEGNWN5E67OWJCYZ2PYVFNJEON7",             // Agenda Distribution
  processed: "01UPAVATHSNMODMID2E5AIAKAUROWPICBZ",        // Agenda Distribution/Processed
  settings: "01UPAVATD7NIZGOC5XERB2O3CKJ7W4BZCZ",         // Agenda email settings.txt
  settingsUrl: "https://townofwinchester54557.sharepoint.com/sites/SystemStatus/Shared%20Documents/Agenda%20Distribution/Agenda%20email%20settings.txt",
  printUrl: "https://townofwinchester54557.sharepoint.com/sites/SystemStatus/Shared%20Documents/Agenda%20Distribution/Print%20sets",
  makeScenario: 6840394,
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/agenda_distribute.yml",
  fastMs: 15000, slowMs: 300000, lateMs: 6 * 60000, forgetMs: 3 * 3600000, keepResultsMs: 7 * 86400000,
};
const PENDING_KEY = "wchAgendaPending", DONE_KEY = "wchAgendaDone";
const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/;

const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function load_(k, d){ try{ const v = JSON.parse(localStorage.getItem(k) || "null"); return v && typeof v === "object" ? v : d; }catch(e){ return d; } }
function save_(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }
const ag = { mcp:null, agendas:null, drafts:[], nextFiles:null, internalFiles:null, linked:null, settings:null, log:{}, err:null, loading:false, loadedAt:0, timer:null,
             pending:load_(PENDING_KEY, {}), done:load_(DONE_KEY, {}), open:null, busy:false, msg:null };

function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out.join("\n");
}
async function call(server, tool, input){
  try{ return { result: await ag.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function errText(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
function https(u){ return /^https:\/\/[^\s"'<>]+$/.test(String(u || "")) ? String(u) : ""; }

/* ---------- pure helpers (also used by the tests) ---------- */
/* read_resource lists a folder as "name (file, 1,234 bytes) file:///<drive>/<id>" lines */
function listing(text){
  const out = [], re = /^(.+?) \((file|folder), [\d,]+ bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], drive:m[3], id:m[4] });
  return out;
}
function isAgenda(name){ return /^agenda[ _-].*\.pdf$/i.test(name || "") && !/template/i.test(name || ""); }
function meetingDate(name){
  const m = /(20\d{2})(\d{2})(\d{2})/.exec(name || ""); if(!m) return null;
  const d = new Date(+m[1], +m[2]-1, +m[3]); return d.getMonth() === +m[2]-1 ? d : null;
}
function defaultSubject(name){
  const d = meetingDate(name), kind = /STBM|special/i.test(name || "") ? "Special Meeting Agenda" : "Agenda";
  return d ? "Winchester " + kind + " - " + (d.getMonth()+1) + "/" + d.getDate() + "/" + String(d.getFullYear() % 100).padStart(2, "0") : "Winchester " + kind;
}
function defaultMessage(now){
  const h = +new Intl.DateTimeFormat("en-US", { timeZone:"America/Chicago", hour:"numeric", hourCycle:"h23" }).format(now || new Date());
  return (h < 12 ? "Good morning," : h < 17 ? "Good afternoon," : "Good evening,") + "\n\nPlease see attached.\n\nThanks,";
}
function parseSettings(text){
  const s = { to:[], cc:[], invite:[], cohosts:[], copies:12, problems:[], inviteProblems:[] };
  for(const raw of String(text || "").split(/\r?\n/)){
    const line = raw.trim(); if(!line || line[0] === "#" || line.indexOf(":") < 0) continue;
    const i = line.indexOf(":"), key = line.slice(0, i).trim().toLowerCase(), val = line.slice(i + 1).trim();
    if(key === "to" || key === "cc"){ s[key].push(val); if(!EMAIL_RE.test(val)) s.problems.push(key.toUpperCase() + " line “" + val + "” is not a complete email address"); }
    else if(key === "invite"){ if(EMAIL_RE.test(val)){ if(!s.invite.some(x => x.toLowerCase() === val.toLowerCase())) s.invite.push(val); } else s.inviteProblems.push("Invite line “" + val + "” is not a complete email address"); }
    else if(key === "co-organizer"){ if(EMAIL_RE.test(val)){ if(!s.cohosts.some(x => x.toLowerCase() === val.toLowerCase())) s.cohosts.push(val); } else s.inviteProblems.push("Co-organizer line “" + val + "” is not a complete email address"); }
    else if(key === "copies to print"){ const n = /^\d{1,3}$/.test(val) ? +val : 0; if(n >= 1 && n <= 50) s.copies = n; else s.problems.push("Copies to print must be a number from 1 to 50"); }
  }
  const seen = new Set(); const dedupe = a => a.filter(x => { const k = x.toLowerCase(); if(seen.has(k)) return false; seen.add(k); return true; });
  s.to = dedupe(s.to); s.cc = dedupe(s.cc);
  if(!s.to.length) s.problems.push("there is no To address");
  return s;
}
function lastSend(log, itemId){
  const all = ((log && log.sends) || []).filter(e => e && e.kind === "send" && e.item_id === itemId);
  return all.length ? all[all.length - 1] : null;
}
/* Agenda_RTBM_20261214_DRAFT.docx -> "Agenda_RTBM_20261214" (null if not an agenda Word draft) */
function draftFinal(name){
  const m = /^(Agenda_[A-Za-z]{1,4}TBM_20\d{6})(_DRAFT)?\.docx$/i.exec(name || "");
  return m ? m[1] : null;
}
function lastDraftSend(log, draftId){
  const all = ((log && log.sends) || []).filter(e => e && e.kind === "send" && e.draft_id === draftId);
  return all.length ? all[all.length - 1] : null;
}
/* Teams meeting length: Regular meetings run 6 to 9 PM; others about an hour. */
const LENGTHS = [30, 45, 60, 90, 120, 150, 180, 240];
function defaultLength(name){ const m = /^Agenda_([A-Za-z]{1,4})TBM_/i.exec(name || ""); return m && m[1].toUpperCase() === "R" ? 180 : 60; }
function lengthWords(n){ return n < 60 ? n + " minutes" : (n % 60 ? (n / 60).toFixed(1).replace(".0", "") : n / 60) + (n === 60 ? " hour" : " hours"); }
function lastMeeting(log, draftId){
  const all = ((log && log.meetings) || []).filter(e => e && e.draft_id === draftId && !e.test);
  return all.length ? all[all.length - 1] : null;
}
/* A pasted SharePoint link: { url, name } (name is "" for a sharing link), or null if it isn't a Town https link. */
function readLink(text){
  const t = String(text || "").trim(); let u;
  if(!t || t.length > 2000 || /[\s"'<>]/.test(t)) return null;
  try{ u = new URL(t); }catch(e){ return null; }
  if(u.protocol !== "https:" || u.hostname !== AG.host) return null;
  let name = u.searchParams.get("file") || "";
  if(!name){ const last = decodeURIComponent(u.pathname.split("/").pop() || ""); if(/\.docx$/i.test(last)) name = last; }
  return { url:t, name };
}

/* ---------- loading ---------- */
async function load(){
  if(!ag.mcp || ag.loading) return;
  ag.loading = true; const btn = $("#agRefresh"); if(btn){ btn.disabled = true; btn.textContent = "Refreshing…"; }
  try{
    const [nm, st, wk, io] = await Promise.all([
      call(M365, "read_resource", { uri:"file:///" + AG.boardDrive + "/" + AG.nextMeeting }),
      call(M365, "read_resource", { uri:"file:///" + AG.statusDrive + "/" + AG.settings }),
      call(M365, "read_resource", { uri:"file:///" + AG.statusDrive + "/" + AG.work }),
      call(M365, "read_resource", { uri:"file:///" + AG.boardDrive + "/" + AG.internalOnly }),
    ]);
    // every file (not folder) in Next Meeting and in Internal Only, for Home's "Left in Next Meeting" tile (same reads, nothing new)
    if(!io.err) ag.internalFiles = listing(textsOf(io.result)).filter(f => f.kind === "file");
    if(!nm.err) ag.nextFiles = listing(textsOf(nm.result)).filter(f => f.kind === "file");
    if(!io.err) ag.drafts = listing(textsOf(io.result)).filter(f => f.kind === "file" && draftFinal(f.name))
                              .map(f => Object.assign(f, { draft:true, final:draftFinal(f.name) }))
                              .sort((a, b) => (meetingDate(a.name) || 0) - (meetingDate(b.name) || 0));
    if(nm.err){ ag.err = nm.err; }
    else {
      ag.err = null; ag.loadedAt = Date.now();
      ag.agendas = listing(textsOf(nm.result)).filter(f => f.kind === "file" && isAgenda(f.name))
                     .sort((a, b) => (meetingDate(a.name) || 0) - (meetingDate(b.name) || 0));
    }
    ag.settings = st.err ? null : parseSettings(textsOf(st.result));
    if(!wk.err){
      const logItem = listing(textsOf(wk.result)).find(f => f.name === "sent-log.json");
      if(logItem){
        const lr = await call(M365, "read_resource", { uri:"file:///" + logItem.drive + "/" + logItem.id });
        try{ const v = JSON.parse(textsOf(lr.result)); if(v && typeof v === "object") ag.log = v; }catch(e){}
      }
    }
    await settle();
  } finally {
    ag.loading = false; if(btn){ btn.disabled = false; btn.textContent = "Refresh"; }
    const typing = document.activeElement && document.activeElement.id === "agLink";
    if(!ag.open && !typing) render();   // never redraw a form or the link box under the Clerk's typing
    schedule();
  }
}

/* A waiting note is finished when it shows up in Processed with a result. */
async function settle(){
  const now = Date.now(), names = Object.keys(ag.pending);
  for(const [k, d] of Object.entries(ag.done)) if(now - d.at > AG.keepResultsMs) delete ag.done[k];
  if(names.length){
    const ls = await call(M365, "read_resource", { uri:"file:///" + AG.statusDrive + "/" + AG.processed });
    const files = ls.err ? [] : listing(textsOf(ls.result));
    for(const name of names){
      const p = ag.pending[name], f = files.find(x => x.name === name);
      if(f){
        const r = await call(M365, "read_resource", { uri:"file:///" + f.drive + "/" + f.id });
        let note = null; try{ note = JSON.parse(textsOf(r.result)); }catch(e){}
        if(!note) continue;
        ag.done[p.item] = Object.assign({}, p, { at:now, result:String(note.result || "filed without a result"),
          print_url:https(note.print_url), copies:note.copies, sent:note.sent_central || "", to_count:note.to_count, cc_count:note.cc_count,
          print_error:note.print_error || "", published:note.published || "",
          meeting:note.meeting || "", meeting_start:note.meeting_start || "", invited:note.invited, meeting_url:https(note.meeting_url),
          test_copy_url:https(note.test_copy_url), meeting_id_found:note.meeting_id_found, draft_url:https(note.draft_url),
          cohosts:note.cohosts || "" });
        delete ag.pending[name];
      } else if(now - p.at > AG.forgetMs){ delete ag.pending[name]; }
    }
  }
  save_(PENDING_KEY, ag.pending); save_(DONE_KEY, ag.done);
}
function schedule(){
  clearTimeout(ag.timer);
  ag.timer = setTimeout(() => { if(!document.hidden && !$("#panel-agenda").hidden) load(); else schedule(); },
                        Object.keys(ag.pending).length ? AG.fastMs : AG.slowMs);
}

/* ---------- actions ---------- */
async function submit(kind, a, subject, message, resend){
  if(ag.busy) return;
  ag.busy = true; ag.msg = null; render();
  const stamp = Date.now(), file = "agenda-" + kind + "-" + stamp + ".json";
  const note = { kind, file_name:a.name, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
                 _help:"Saved by the Clerk Hub's Agenda tab. agenda_distribute.py (GitHub) does it on its next run and files it in Processed." };
  if(a.link) note.draft_link = a.link; else if(a.draft) note.draft_id = a.id; else note.item_id = a.id;
  if(kind === "meeting" || kind === "meetingtest") note.length_minutes = subject;
  else if(kind !== "print"){ note.subject = subject; note.message = message; }
  if(resend) note.resend = true;
  const up = await call(M365, "sharepoint_upload_file", { driveId:AG.statusDrive, parentItemId:AG.work, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){ ag.busy = false; ag.msg = { cls:"bad", text:"Nothing was sent. " + errText(M365, up.err, "save to SharePoint") }; render(); return; }
  ag.pending[file] = { kind, item:a.id, name:a.name, at:stamp };
  delete ag.done[a.id];
  save_(PENDING_KEY, ag.pending); save_(DONE_KEY, ag.done);
  ag.open = null;
  // Make's connector (Dec 2026): run the Portal sync scenario with no inputs. The sync starts the dog
  // license run alongside it, and this agenda workflow starts when that run finishes.
  const run = await call(MAKE, "scenario_run", { scenarioId:AG.makeScenario });
  if(run.err) ag.pending[file].runNote = "Saved, but GitHub didn't start right away (" + errText(MAKE, run.err, "start the run") + ") The hourly backup run on weekdays will pick it up, or start it from GitHub.";
  save_(PENDING_KEY, ag.pending);
  ag.busy = false; render(); schedule(); focusCard(a.id);
}

/* ---------- drawing ---------- */
function kindWord(k){ return k === "test" ? "Test email to you" : k === "send" ? "Email to the board" : k === "meeting" ? "Teams meeting"
                            : k === "meetingtest" ? "Teams meeting test" : "Print set"; }
function linkBtn(text, url){ const a = el("a", "btn", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; }
function resultBox(d){
  const box = el("div", "ag-result");
  const ok = /^done/.test(d.result);
  const head = el("p", "msg " + (ok ? "ok" : "bad"));
  if(ok && (d.kind === "meeting" || d.kind === "meetingtest")){
    head.textContent = d.kind === "meetingtest"
      ? "Test meeting made on your calendar for " + (d.meeting_start || "the meeting time") + ", with nobody invited, and a filled-in test copy saved. The Word draft wasn't changed."
      : d.meeting === "made"
        ? "Teams meeting set for " + (d.meeting_start || "the meeting time") + ", invites sent to " + (d.invited || 0) + (d.invited === 1 ? " address" : " addresses") + ", and the join link, Meeting ID and passcode are in the Word draft."
        : "Used the Teams meeting already on your calendar for " + (d.meeting_start || "that time") + " (no invites sent), and put its join link, Meeting ID and passcode in the Word draft.";
    box.append(head);
    if(d.cohosts === "not_allowed" || d.cohosts === "failed")
      box.append(el("p", "msg warn", "The co-organizer wasn't set" + (d.cohosts === "not_allowed" ? " (the Town's app isn't allowed to change meeting roles yet)" : "") + ". In Teams, open the meeting, choose Meeting options, and add them under Choose co-organizers."));
    else if(d.cohosts === "presenter") box.append(el("p", "msg warn", "Teams wouldn't take a co-organizer, so they were made a presenter instead."));
    if(d.meeting_id_found === false) box.append(el("p", "msg warn", "Teams didn't give a Meeting ID, so that line says to use the link. Check it in the draft."));
    const acts = el("div", "lic-acts");
    if(d.test_copy_url) acts.append(linkBtn("Open the test copy ↗", d.test_copy_url));
    if(d.kind === "meeting" && d.draft_url) acts.append(linkBtn("Open the Word draft ↗", d.draft_url));
    if(d.meeting_url) acts.append(linkBtn("Open the meeting in Outlook ↗", d.meeting_url));
    if(acts.childNodes.length) box.append(acts);
    if(d.kind === "meetingtest") box.append(el("p", "help", "The test meeting has [TEST] in its name and is never used as the real one. Delete it from your calendar when you're done looking."));
    return box;
  }
  if(ok){
    head.textContent = d.kind === "test" ? "Test sent to you" + (d.sent ? " at " + d.sent : "") + ". Check your inbox, then send it to the board."
                     : d.kind === "send" ? (d.published ? d.published + " is in Next Meeting, and it was sent to " : "Sent to ") + d.to_count + " To and " + d.cc_count + " CC" + (d.sent ? " at " + d.sent : "") + "."
                     : "Print set ready.";
  } else head.textContent = kindWord(d.kind) + " didn't go: " + d.result.replace(/^(refused|failed): /, "") + ".";
  box.append(head);
  if(d.print_url){
    const acts = el("div", "lic-acts");
    const a = el("a", "btn", "Print " + (d.copies || "") + " copies ↗"); a.href = d.print_url; a.target = "_blank"; a.rel = "noopener";
    acts.append(a, el("span", "help", "Opens the print set in SharePoint. It already holds every copy, so print it once with Copies at 1."));
    box.append(acts);
  } else if(d.print_error) box.append(el("p", "msg warn", "The print set wasn't made (" + d.print_error + "). Use Make print set to try again."));
  return box;
}

function meetingForm(a){
  const s = ag.settings, f = el("div", "lic-pay ag-form");
  const prior = a.link ? null : lastMeeting(ag.log, a.id);
  f.append(el("p", null, "Reads the meeting's day and time from the draft (the line under the heading). If a Teams meeting or town hall is already on your calendar at that time, it uses that one and sends no invites. If not, it makes a Teams meeting on your calendar at the Town Hall and Outlook sends the invites from you. Then it puts the join link, Meeting ID and passcode in the draft, in place of the placeholder lines."));
  if(prior) f.append(el("p", "msg warn", "A Teams meeting was already made for this draft " + (prior.made ? new Date(prior.made).toLocaleString([], { month:"short", day:"numeric", hour:"numeric", minute:"2-digit" }) : "") + ". If it's still on your calendar at the same time, it's used again and no new invites go."));
  if(!s) f.append(el("p", "err", "The hub couldn't read Agenda email settings.txt, so it can't show who gets the invite. Refresh and try again."));
  else if(!s.invite.length) {
    const p = el("p", "msg warn", "Nobody is set to get the Teams invite yet. Add lines like “Invite: townboard@winchester.wi.gov” to the settings file. Until then this only works when the meeting is already on your calendar. ");
    const l = el("a", null, "Open the settings file ↗"); l.href = AG.settingsUrl; l.target = "_blank"; l.rel = "noopener"; p.append(l); f.append(p);
  } else {
    const who = el("div", "ag-who"); who.append(el("p", null, "Invite: " + s.invite.join(", ")));
    if(s.cohosts.length) who.append(el("p", null, "Co-organizer: " + s.cohosts.join(", ")));
    f.append(who);
  }
  if(s && s.inviteProblems.length) f.append(el("p", "err", "Fix the settings file first: " + s.inviteProblems.join("; ") + "."));
  const lab = el("label", "field"); lab.append(el("span", null, "Meeting length (only used if it makes a new meeting)"));
  const sel = el("select"); sel.id = "ag-len";
  const def = ag.open.length || defaultLength(a.name);
  for(const n of LENGTHS){ const o = el("option", null, lengthWords(n)); o.value = String(n); if(n === def) o.selected = true; sel.append(o); }
  sel.addEventListener("change", () => { ag.open.length = +sel.value; });
  lab.append(sel); f.append(lab);
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Set up meeting and fill in the draft"); go.type = "button";
  const t = el("button", "ghost", "Try it on a test copy"); t.type = "button";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  go.disabled = ag.busy || !s || s.inviteProblems.length > 0;
  t.disabled = ag.busy;
  go.addEventListener("click", () => submit("meeting", a, +sel.value, "", false));
  t.addEventListener("click", () => submit("meetingtest", a, +sel.value, "", false));
  no.addEventListener("click", () => { ag.open = null; render(); focusCard(a.id); });
  acts.append(go, t, no); f.append(acts);
  f.append(el("p", "help", "Try it on a test copy makes a [TEST] meeting on your calendar with nobody invited, and saves a filled-in copy in Agenda Distribution > Test copies. The draft isn't changed."));
  return f;
}

function form(kind, a){
  if(kind === "meeting") return meetingForm(a);
  const s = ag.settings, f = el("div", "lic-pay ag-form");
  const prior = a.draft ? (a.link ? null : lastDraftSend(ag.log, a.id)) : lastSend(ag.log, a.id);
  if(a.draft && kind === "send"){
    const fin = a.final || "the agenda";
    f.append(el("p", null, a.final ? "Renames the Word file to " + fin + ".docx (it stays in Internal Only), saves " + fin + ".pdf in Next Meeting, then emails that PDF and makes the print set."
                                   : "Finds the Word file from your link (it must be in Next Meeting > Internal Only), renames it to drop _DRAFT, saves its PDF in Next Meeting, then emails that PDF and makes the print set."));
    const old = a.final && (ag.agendas || []).find(x => x.name.toLowerCase() === (fin + ".pdf").toLowerCase());
    if(old){ const ps = lastSend(ag.log, old.id); f.append(el("p", "msg warn", "This replaces the " + old.name + " already in Next Meeting" + (ps ? ", which was emailed " + (ps.sent_central || "") : "") + ".")); }
  }
  if(kind === "send"){
    if(!s){ f.append(el("p", "err", "The hub couldn't read Agenda email settings.txt, so it can't show who gets the agenda. Refresh and try again.")); }
    else {
      const who = el("div", "ag-who");
      who.append(el("p", null, "To: " + s.to.join(", ")), el("p", null, "CC: " + (s.cc.length ? s.cc.join(", ") : "nobody")));
      f.append(who);
      if(s.problems.length){
        const p = el("p", "err", "Fix the settings file before sending: " + s.problems.join("; ") + ". ");
        const l = el("a", null, "Open the settings file ↗"); l.href = AG.settingsUrl; l.target = "_blank"; l.rel = "noopener"; p.append(l);
        f.append(p);
      }
    }
  } else f.append(el("p", null, "Goes only to your own mailbox, with [TEST] in the subject. Nobody else gets it." + (a.draft ? " The Word file isn't renamed and nothing is saved in Next Meeting." : "")));
  const subj = el("label", "field"); subj.append(el("span", null, "Subject"));
  const si = el("input"); si.type = "text"; si.maxLength = 150; si.value = ag.open.subject != null ? ag.open.subject : defaultSubject(a.final || a.name); si.id = "ag-subj"; subj.append(si);
  si.addEventListener("input", () => { ag.open.subject = si.value; });
  const msg = el("label", "field"); msg.append(el("span", null, "Message"));
  const mi = el("textarea"); mi.rows = 6; mi.maxLength = 3000; mi.value = ag.open.message != null ? ag.open.message : defaultMessage(); mi.id = "ag-msg"; msg.append(mi);
  mi.addEventListener("input", () => { ag.open.message = mi.value; });
  f.append(subj, msg, el("p", "help", "Your signature from the settings file is added below the message, and the agenda PDF is attached."));
  let again = null;
  if(kind === "send" && prior){
    const lab = el("label", "ag-check"); again = el("input"); again.type = "checkbox";
    lab.append(again, el("span", null, (a.draft ? "This version of the draft was already sent " : "This agenda was already sent ") + (prior.sent_central || "") + ". Send it again anyway."));
    f.append(lab);
  }
  const acts = el("div", "lic-acts");
  const n = s ? s.to.length + s.cc.length : 0;
  const go = el("button", null, kind === "test" ? "Send test to me" : (a.draft ? "Publish and send to " : "Send to ") + n + " people"); go.type = "button";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  const blocked = () => kind === "send" && (!s || s.problems.length || (again && !again.checked));
  go.disabled = blocked() || ag.busy;
  if(again) again.addEventListener("change", () => { go.disabled = blocked() || ag.busy; });
  go.addEventListener("click", () => { if(!blocked()) submit(kind, a, si.value.trim(), mi.value, !!(again && again.checked)); });
  no.addEventListener("click", () => { ag.open = null; render(); focusCard(a.id); });
  acts.append(go, no); f.append(acts);
  return f;
}

function card(a){
  const c = el("article", "lic-card ag-card" + (a.draft ? " ag-draft" : "")); c.id = "ag-" + a.id;
  const top = el("div", "lic-top");
  const h = el("h3", "lic-who", a.name); h.tabIndex = -1;
  const d = meetingDate(a.name);
  top.append(h, el("p", "lic-meta", d ? "Meeting " + d.toLocaleDateString([], { weekday:"long", month:"long", day:"numeric", year:"numeric" }) : ""));
  c.append(top);
  if(a.draft){
    const prior = a.link ? null : lastDraftSend(ag.log, a.id);
    c.append(el("p", "lic-text", (a.final ? "Word draft. Publishing saves " + a.final + ".pdf in Next Meeting. " : "Word draft from your link. ")
                                 + (prior ? "This draft was published and emailed " + (prior.sent_central || "") + "." : "")));
  } else {
    const prior = lastSend(ag.log, a.id);
    c.append(el("p", "lic-text", prior ? "Emailed to the board " + (prior.sent_central || "") + "." : "Not emailed to the board yet."));
  }
  const pend = Object.entries(ag.pending).filter(([, p]) => p.item === a.id);
  for(const [, p] of pend){
    const late = Date.now() - p.at > AG.lateMs;
    const m = el("p", "msg " + (late ? "warn" : ""), kindWord(p.kind) + ": " + (late ? "still waiting for GitHub. " : "waiting for GitHub, usually 1 to 3 minutes…"));
    if(late){ const l = el("a", null, "Check the GitHub run ↗"); l.href = AG.runsUrl; l.target = "_blank"; l.rel = "noopener"; m.append(l); }
    c.append(m);
    if(p.runNote) c.append(el("p", "msg warn", p.runNote));
  }
  if(ag.done[a.id] && !pend.length) c.append(resultBox(ag.done[a.id]));
  if(ag.open && ag.open.id === a.id){ c.append(form(ag.open.kind, a)); }
  else if(!pend.length){
    const acts = el("div", "lic-acts");
    const t = el("button", "ghost", "Send test to me"); t.type = "button";
    const s = el("button", null, a.draft ? "Publish and send to the board" : "Send to the board"); s.type = "button";
    const p = el("button", "ghost", "Make print set"); p.type = "button";
    for(const b of [t, s, p]) b.disabled = !ag.mcp || ag.busy;
    if(a.link){ const x = el("button", "ghost", "Clear link"); x.type = "button"; x.addEventListener("click", () => { ag.linked = null; render(); const i = $("#agLink"); if(i) i.focus(); }); acts.append(x); }
    if(a.draft){
      const m = el("button", "ghost", "Set up Teams meeting"); m.type = "button"; m.disabled = !ag.mcp || ag.busy;
      m.addEventListener("click", () => { ag.open = { id:a.id, kind:"meeting" }; render(); setTimeout(() => { const i = document.getElementById("ag-len"); if(i) i.focus(); }, 0); });
      acts.append(m);
    }
    t.addEventListener("click", () => { ag.open = { id:a.id, kind:"test" }; render(); focusForm(); });
    s.addEventListener("click", () => { ag.open = { id:a.id, kind:"send" }; render(); focusForm(); });
    p.addEventListener("click", () => submit("print", a, "", "", false));
    acts.prepend(t, s, p);
    c.append(acts);
  }
  return c;
}
function focusCard(id){ setTimeout(() => { const h = document.querySelector("#ag-" + id + " h3"); if(h) h.focus(); }, 0); }
function focusForm(){ setTimeout(() => { const i = document.getElementById("ag-subj"); if(i) i.focus(); }, 0); }

function render(){
  const body = $("#agBody"); if(!body) return;
  body.textContent = "";
  const when = $("#agWhen");
  if(when) when.textContent = ag.loadedAt ? "Checked " + new Date(ag.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) : "";
  if(ag.msg) body.append(el("p", "msg " + ag.msg.cls, ag.msg.text));
  if(!ag.mcp){ body.append(el("p", "lic-empty", "Open the hub in the Claude app or claude.ai to send agendas.")); return; }
  if(ag.err && !ag.agendas){ body.append(el("p", "msg bad", "Couldn't read Next Meeting. " + errText(M365, ag.err, "read SharePoint"))); return; }
  if(!ag.agendas){ body.append(el("p", "lic-empty", "Looking in Next Meeting…")); return; }
  const s = ag.settings;
  if(s && s.problems.length){
    const n = el("p", "msg warn", "Agenda email settings.txt needs a fix before a real send: " + s.problems.join("; ") + ". Tests still work. ");
    const l = el("a", null, "Open it ↗"); l.href = AG.settingsUrl; l.target = "_blank"; l.rel = "noopener"; n.append(l);
    body.append(n);
  }
  body.append(el("h3", "ag-sub", "Word drafts in Internal Only"));
  body.append(linkBox());
  if(ag.linked) body.append(card(ag.linked));
  if(ag.drafts.length) for(const a of ag.drafts) body.append(card(a));
  else if(!ag.linked) body.append(el("p", "lic-empty", "No agenda Word draft in Next Meeting > Internal Only. Name it like Agenda_RTBM_20261214_DRAFT.docx."));
  body.append(el("h3", "ag-sub", "Agenda PDFs in Next Meeting"));
  if(!ag.agendas.length) body.append(el("p", "lic-empty", "No agenda PDF in Next Meeting yet. Publish a Word draft above, or save the PDF there (named like Agenda_RTBM_20261214.pdf)."));
  for(const a of ag.agendas) body.append(card(a));
}

function linkBox(){
  const box = el("div", "ag-link");
  const lab = el("label", "field"); lab.append(el("span", null, "Or paste the Word draft's SharePoint link"));
  const inp = el("input"); inp.type = "url"; inp.id = "agLink"; inp.autocomplete = "off"; inp.placeholder = "https://" + AG.host + "/…";
  if(ag.linkText) inp.value = ag.linkText;
  inp.addEventListener("input", () => { ag.linkText = inp.value; });
  lab.append(inp);
  const go = el("button", "ghost", "Use this link"); go.type = "button"; go.disabled = !ag.mcp || ag.busy;
  const out = el("p", "help"); out.id = "agLinkMsg";
  const use = () => {
    const l = readLink(inp.value);
    if(!l){ ag.linkMsg = { cls:"bad", text:"That isn't a Town SharePoint link. In Word or SharePoint, use Copy link, or copy the address bar." }; render(); const i = $("#agLink"); if(i) i.focus(); return; }
    const hit = l.name && ag.drafts.find(d => d.name.toLowerCase() === l.name.toLowerCase());
    ag.linkText = ""; ag.linkMsg = null;
    if(hit){ ag.linked = null; ag.open = null; render(); focusCard(hit.id); return; }
    const fin = draftFinal(l.name);
    if(l.name && !fin){ ag.linkMsg = { cls:"bad", text:"That link is to " + l.name + ". The agenda draft needs a name like Agenda_RTBM_20261214_DRAFT.docx." }; render(); return; }
    ag.linked = { id:"link", name:l.name || "Word draft from your link", draft:true, link:l.url, final:fin };
    ag.open = null; render(); focusCard("link");
  };
  go.addEventListener("click", use);
  inp.addEventListener("keydown", e => { if(e.key === "Enter"){ e.preventDefault(); use(); } });
  if(ag.linkMsg){ out.className = "msg " + ag.linkMsg.cls; out.textContent = ag.linkMsg.text; }
  else out.textContent = "If the file is listed below, you can use its buttons instead.";
  const row = el("div", "lic-acts"); row.append(go);
  box.append(lab, row, out);
  return box;
}

/* ---------- boot ---------- */
const panel = $("#panel-agenda");
if(panel){
  panel.innerHTML = "<div class=\"lic-head\"><h2>Meeting agenda</h2><div class=\"lic-tools\"><span id=\"agWhen\" aria-live=\"polite\"></span>"
    + "<button class=\"ghost\" id=\"agRefresh\" type=\"button\">Refresh</button>"
    + "<a id=\"agNext\" target=\"_blank\" rel=\"noopener\">Open Next Meeting ↗</a>"
    + "<a id=\"agDrafts\" target=\"_blank\" rel=\"noopener\">Internal Only ↗</a>"
    + "<a id=\"agSet\" target=\"_blank\" rel=\"noopener\">Recipients and signature ↗</a>"
    + "<a id=\"agPrints\" target=\"_blank\" rel=\"noopener\">Print sets ↗</a></div></div>"
    + "<div id=\"agBody\" aria-live=\"polite\"></div>"
    + "<p class=\"help\"><strong>Set up Teams meeting</strong> on a Word draft uses the Teams meeting already on your calendar at the agenda's time, or makes one and sends the invites, then puts the join link, Meeting ID and passcode in the draft. Do this before you publish. "
    + "<strong>Publish and send to the board</strong> on a Word draft renames it to drop _DRAFT, saves its PDF in Next Meeting, then does everything Send to the board does. <strong>Send test to me</strong> emails the agenda only to you. <strong>Send to the board</strong> emails it to the To and CC people in the settings file, then makes a print set: one PDF holding every copy, so one Print gives you them all. Both go out from your mailbox and are saved in your Sent Items. GitHub does the sending, usually 1 to 3 minutes after you press the button; no Claude credits are used.</p>";
  $("#agNext").href = AG.nextMeetingUrl; $("#agDrafts").href = AG.internalOnlyUrl; $("#agSet").href = AG.settingsUrl; $("#agPrints").href = AG.printUrl;
  $("#agRefresh").addEventListener("click", load);
  document.addEventListener("hubtab", e => { if(e.detail === "agenda" && ag.mcp && Date.now() - ag.loadedAt > 30000) load(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden && !panel.hidden && ag.mcp && Date.now() - ag.loadedAt > 60000) load(); });
  render();
  (async () => {
    const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
    ag.mcp = mcp; render();
    if(mcp) load();
  })();
}

// exposed for automated tests only
window.__agTest = { defaultLength, lengthWords, lastMeeting, meetingForm, listing, isAgenda, meetingDate, defaultSubject, defaultMessage, parseSettings, lastSend, draftFinal, lastDraftSend, readLink, ag, AG };
}
