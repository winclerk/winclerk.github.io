{
/* ======================================================= Agenda tab: agenda item lists
   Two lists of things to put on a Town Board agenda, Priority and Future, kept in SharePoint
   (System Status > Agenda Distribution > "Agenda items.json"). Reorder with the arrow buttons or by
   dragging; tick items and press "Add ticked items to the Word draft".
   - That saves a note items-<time>.json in Agenda Distribution and asks Make to run the "Portal sync"
     scenario, the same way the agenda buttons do. GitHub's "Agenda item lists" run (agenda_items.py)
     starts when the dog license run finishes, puts the items under "Discussion/possible action on:"
     (or "New Business:") in the chosen Agenda_..._DRAFT.docx, and files the note in Processed.
     Items it placed move to "On an agenda" below the lists. No Claude and no credits.
   - The same GitHub run reads the Future Agenda Items of new formatted minutes (the minutes skill's
     Minutes_..._DRAFT.docx) into "Agenda items from minutes.json". This tab adds those to the top of
     Future the next time it opens, skipping any already on a list.
   This file only appends its own section to the Agenda tab; agenda.js is not changed. */
const AI = {
  boardDrive: "b!qXvV2QMVGEeYS0NDz3PzmkYy5_iEuSRIsjjIDvzRaaLmKFkBHUqyQqOs_dyh1AVV",
  internalOnly: "01A4XDPT4POGTGNVCEBNCZLBWQGRUO5VDJ",     // Next Meeting/Internal Only (Word drafts)
  statusDrive: "b!yolpBp9DyUC7pJ44zW8tkhHSq8Fw5TdMvdMW8xGaHx3l3IAJrHWaS61wVKEezrNx",
  work: "01UPAVATEGNWN5E67OWJCYZ2PYVFNJEON7",             // Agenda Distribution
  processed: "01UPAVATHSNMODMID2E5AIAKAUROWPICBZ",        // Agenda Distribution/Processed
  listFile: "Agenda items.json",
  inboxFile: "Agenda items from minutes.json",
  placedFile: "Agenda items placed.json",                 // written by agenda_items.py: scheduled items it put in a draft
  makeScenario: 6840394,
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/agenda_items.yml",
  maxText: 200, keepUsed: 60, keepImported: 600, fastMs: 15000, slowMs: 300000, lateMs: 8 * 60000, forgetMs: 3 * 3600000,
};
const AI_PENDING = "wchItemsPending";
const AI_SERVER = "Microsoft 365", AI_MAKE = "Make";

const q = (s, e=document) => e.querySelector(s);
function mk(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function aiLoad(k, d){ try{ const v = JSON.parse(localStorage.getItem(k) || "null"); return v && typeof v === "object" ? v : d; }catch(e){ return d; } }
function aiSave(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

const ai = { target:"", other:{ date:"", time:"18:00", kind:"regular" }, meetings:[], tab:(aiLoad("wchItemsTab", {}).tab === "priority" ? "priority" : "future"), open:null, busy:false, addText:{}, openUsed:false, mcp:null, data:null, base:-1, fileId:null, drafts:[], draft:"", err:null, loading:false, saving:false, dirty:false,
             saveTimer:null, timer:null, loadedAt:0, msg:null, editing:null, confirm:null, pending:aiLoad(AI_PENDING, {}),
             dragId:null, focus:null };

/* ---------- pure helpers (also used by the tests) ---------- */
function norm(t){ return String(t || "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }
function cleanText(t){ return String(t || "").replace(/\s+/g, " ").trim().slice(0, AI.maxText).trim(); }
function newId(){ return "h" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7); }
function emptyData(){ return { version:1, rev:0, priority:[], future:[], used:[], imported:[] }; }
function cleanData(v){
  const d = emptyData();
  if(!v || typeof v !== "object") return d;
  d.rev = Number.isFinite(+v.rev) ? +v.rev : 0;
  const item = r => r && typeof r === "object" && typeof r.id === "string" && cleanText(r.text)
    ? { id:r.id.slice(0, 40), text:cleanText(r.text), checked:!!r.checked, section:r.section === "new" ? "new" : "discussion",
        from:typeof r.from === "string" ? r.from.slice(0, 60) : "", added:typeof r.added === "string" ? r.added : "", isNew:!!r.isNew,
        meeting:cleanMeeting(r.meeting) } : null;
  for(const k of ["priority", "future"]) d[k] = (Array.isArray(v[k]) ? v[k] : []).map(item).filter(Boolean);
  d.used = (Array.isArray(v.used) ? v.used : []).map(r => { const i = item(r); return i ? Object.assign(i, { list:r.list === "priority" ? "priority" : "future",
    on:typeof r.on === "string" ? r.on.slice(0, 80) : "", at:typeof r.at === "string" ? r.at : "" }) : null; }).filter(Boolean);
  d.imported = (Array.isArray(v.imported) ? v.imported : []).filter(x => typeof x === "string").slice(-AI.keepImported);
  return d;
}
/* A later meeting an item is scheduled for: { date:"2027-01-14", time:"18:00", kind:"regular"|"special" } or null */
function cleanMeeting(m){
  if(!m || typeof m !== "object" || !/^20\d\d-\d\d-\d\d$/.test(m.date || "")) return null;
  const d = new Date(m.date + "T12:00:00"); if(isNaN(d)) return null;
  return { date:m.date, time:/^([01]\d|2[0-3]):[0-5]\d$/.test(m.time || "") ? m.time : "", kind:m.kind === "special" ? "special" : "regular" };
}
function timeLabel(t){
  if(!t) return "";
  const [h, mi] = t.split(":").map(Number);
  return ((h + 11) % 12 + 1) + ":" + String(mi).padStart(2, "0") + " " + (h < 12 ? "AM" : "PM");
}
function meetingText(m, short){
  if(!m) return "";
  const d = new Date(m.date + "T12:00:00");
  const day = d.toLocaleDateString("en-US", short ? { weekday:"short", month:"short", day:"numeric" } : { weekday:"short", month:"short", day:"numeric", year:"numeric" });
  return (short ? "" : (m.kind === "special" ? "Special" : "Regular") + " meeting, ") + day + (m.time ? " at " + timeLabel(m.time) : "");
}
function timeOptions(){ const out = []; for(let h = 6; h <= 21; h++) for(const mi of [0, 30]) out.push(String(h).padStart(2, "0") + ":" + (mi ? "30" : "00")); return out; }
function draftDate(name){ const m = /_(20\d{2})(\d{2})(\d{2})_DRAFT\.docx$/i.exec(name || ""); return m ? m[1] + "-" + m[2] + "-" + m[3] : ""; }
/* Town Board meetings from the calendar search text: [{ date, time, kind }] */
function calendarMeetings(text, today){
  const out = [], seen = new Set();
  const re = /"subject":"((?:[^"\\]|\\.)*)".*?"start":\{"dateTime":"(20\d\d-\d\d-\d\d)T(\d\d:\d\d)/g; let m;
  while((m = re.exec(String(text || "")))){
    if(!/town board/i.test(m[1]) || /cancel/i.test(m[1]) || m[2] < today) continue;
    const k = m[2] + m[3]; if(seen.has(k)) continue; seen.add(k);
    out.push({ date:m[2], time:m[3], kind:/special/i.test(m[1]) ? "special" : "regular" });
  }
  return out.sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
}
/* Items agenda_items.py put in a draft on their own (scheduled ones) leave the lists. */
function applyPlaced(data, placed){
  const rows = placed && typeof placed === "object" && placed.placed && typeof placed.placed === "object" ? placed.placed : {};
  let n = 0;
  for(const [id, r] of Object.entries(rows)){
    const f = findItem(data, id); if(!f || !f.item.meeting) continue;
    data[f.list].splice(f.i, 1);
    data.used.unshift(Object.assign({}, f.item, { checked:false, isNew:false, list:f.list, on:String((r && r.draft) || ""), at:String((r && r.at) || new Date().toISOString()) }));
    n++;
  }
  data.used = data.used.slice(0, AI.keepUsed);
  return n;
}
/* "RTBM_20261214" -> "Dec 14, 2026 regular meeting minutes" */
function meetingLabel(key){
  const m = /^([A-Za-z]{1,4})TBM_(\d{4})(\d{2})(\d{2})$/.exec(key || ""); if(!m) return "minutes";
  const d = new Date(+m[2], +m[3]-1, +m[4]);
  const kind = /^R/i.test(m[1]) ? "regular" : /^S/i.test(m[1]) ? "special" : "";
  return d.toLocaleDateString("en-US", { month:"short", day:"numeric", year:"numeric" }) + (kind ? " " + kind : "") + " meeting minutes";
}
/* Adds new items from the minutes inbox to the top of Future. Returns how many were added. */
function importInbox(data, inbox){
  const meetings = inbox && typeof inbox === "object" && inbox.meetings && typeof inbox.meetings === "object" ? inbox.meetings : {};
  const have = new Set([...data.priority, ...data.future].map(i => norm(i.text)));
  const seen = new Set(data.imported), add = [];
  for(const key of Object.keys(meetings).sort((a, b) => a.slice(-8).localeCompare(b.slice(-8)))){
    const rows = Array.isArray(meetings[key] && meetings[key].items) ? meetings[key].items : [];
    for(const r of rows){
      if(!r || typeof r.id !== "string" || seen.has(r.id)) continue;
      seen.add(r.id); data.imported.push(r.id);
      const t = cleanText(r.text), k = norm(t);
      if(!t || have.has(k)) continue;
      have.add(k);
      add.push({ id:"m" + r.id.slice(0, 30), text:t, checked:false, section:"discussion", from:meetingLabel(key), added:new Date().toISOString(), isNew:true });
    }
  }
  data.imported = data.imported.slice(-AI.keepImported);
  data.future = add.concat(data.future);
  return add.length;
}
function ticked(data, pending){
  const busy = new Set(Object.values(pending || {}).flatMap(p => p.ids || []));
  return [...data.priority, ...data.future].filter(i => i.checked && !busy.has(i.id));
}
function findItem(data, id){
  for(const list of ["priority", "future"]){ const i = data[list].findIndex(x => x.id === id); if(i >= 0) return { list, i, item:data[list][i] }; }
  return null;
}
function move(data, id, list, index){
  const f = findItem(data, id); if(!f) return false;
  data[f.list].splice(f.i, 1);
  const to = data[list]; index = Math.max(0, Math.min(index == null ? to.length : index, to.length));
  to.splice(index, 0, f.item); return true;
}
/* A finished note: items the draft now holds leave the lists and go to "used". */
function applyResult(data, note, result){
  const placed = new Set([...(Array.isArray(result.added) ? result.added : []),
                          ...Object.entries(result.skipped && typeof result.skipped === "object" ? result.skipped : {})
                              .filter(([, why]) => /already on the agenda/.test(why)).map(([id]) => id)]);
  let n = 0;
  for(const id of placed){
    const f = findItem(data, id); if(!f) continue;
    data[f.list].splice(f.i, 1);
    data.used.unshift(Object.assign({}, f.item, { checked:false, isNew:false, list:f.list, on:String(result.draft || note.draft_name || ""), at:new Date().toISOString() }));
    n++;
  }
  data.used = data.used.slice(0, AI.keepUsed);
  return n;
}
function textsOf(r){
  const out = [];
  if(r && Array.isArray(r.content)) for(const b of r.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  return out.join("\n");
}
function listing(text){
  const out = [], re = /^(.+?) \((file|folder), [\d,]+ bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], drive:m[3], id:m[4] });
  return out;
}
function isDraft(name){ return /^Agenda_[A-Za-z]{1,4}TBM_20\d{6}_DRAFT\.docx$/i.test(name || ""); }
function draftLabel(name){
  const m = /^Agenda_([A-Za-z]{1,4})TBM_(\d{4})(\d{2})(\d{2})_DRAFT\.docx$/i.exec(name || ""); if(!m) return name;
  const d = new Date(+m[2], +m[3]-1, +m[4]);
  const kind = /^R/i.test(m[1]) ? "Regular" : /^S/i.test(m[1]) ? "Special" : m[1].toUpperCase();
  return kind + " meeting, " + d.toLocaleDateString("en-US", { weekday:"short", month:"short", day:"numeric", year:"numeric" }) + " (" + name + ")";
}

/* ---------- connector calls ---------- */
async function aiCall(server, tool, input){
  try{ return { result: await ai.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function aiErr(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
async function readJson(id){
  const r = await aiCall(AI_SERVER, "read_resource", { uri:"file:///" + AI.statusDrive + "/" + id });
  if(r.err) return { err:r.err };
  try{ return { value:JSON.parse(textsOf(r.result)) }; }catch(e){ return { err:"unreadable" }; }
}

/* ---------- loading and saving ---------- */
async function aiLoadAll(){
  if(!ai.mcp || ai.loading || ai.saving) return;
  if(ai.dirty){ aiScheduleSave(0); return; }
  ai.loading = true;
  try{
    const today = new Date().toLocaleDateString("en-CA");
    const [wk, io, cal] = await Promise.all([
      aiCall(AI_SERVER, "read_resource", { uri:"file:///" + AI.statusDrive + "/" + AI.work }),
      aiCall(AI_SERVER, "read_resource", { uri:"file:///" + AI.boardDrive + "/" + AI.internalOnly }),
      ai.calAt && Date.now() - ai.calAt < 3600000 ? Promise.resolve({ skip:true })
        : aiCall(AI_SERVER, "outlook_calendar_search", { query:"Town Board Meeting", afterDateTime:today, beforeDateTime:"in 9 months", order:"oldest", limit:25 }),
    ]);
    if(!cal.skip && !cal.err){ ai.meetings = calendarMeetings(textsOf(cal.result), today); ai.calAt = Date.now(); }
    if(!io.err){
      ai.drafts = listing(textsOf(io.result)).filter(f => f.kind === "file" && isDraft(f.name)).sort((a, b) => a.name.slice(-19).localeCompare(b.name.slice(-19)));
      if(!ai.target || (ai.target.startsWith("d:") && !ai.drafts.some(d => "d:" + d.id === ai.target)))
        ai.target = ai.drafts.length ? "d:" + (ai.drafts.find(d => draftDate(d.name) >= today) || ai.drafts[ai.drafts.length - 1]).id : "other";
    }
    if(wk.err){ ai.err = wk.err; return; }
    const files = listing(textsOf(wk.result));
    const lf = files.find(f => f.kind === "file" && f.name === AI.listFile);
    const inf = files.find(f => f.kind === "file" && f.name === AI.inboxFile);
    const plf = files.find(f => f.kind === "file" && f.name === AI.placedFile);
    let data = emptyData();
    if(lf){
      const got = await readJson(lf.id);
      if(got.err){ ai.err = got.err === "unreadable" ? "unreadable" : got.err; return; }
      data = cleanData(got.value); ai.fileId = lf.id;
    } else ai.fileId = null;
    ai.err = null; ai.data = data; ai.base = data.rev; ai.loadedAt = Date.now();
    let save = false;
    if(inf){
      const inbox = await readJson(inf.id);
      if(!inbox.err && importInbox(ai.data, inbox.value)) save = true;
    }
    if(plf){
      const pl = await readJson(plf.id);
      const n = pl.err ? 0 : applyPlaced(ai.data, pl.value);
      if(n){ save = true; ai.msg = { cls:"ok", text:n + " scheduled item" + (n === 1 ? " was" : "s were") + " added to the meeting's Word draft. They moved to On an agenda below." }; }
    }
    if(save) aiScheduleSave(0);
    await aiSettle();
  } finally {
    ai.loading = false; aiRender(); aiSchedule();
  }
}
function aiChanged(){ ai.dirty = true; aiRender(); aiScheduleSave(900); }
function aiScheduleSave(ms){ clearTimeout(ai.saveTimer); ai.saveTimer = setTimeout(aiSaveNow, ms); }
async function aiSaveNow(){
  if(!ai.mcp || !ai.data) return;
  if(ai.saving || ai.loading){ aiScheduleSave(500); return; }
  ai.saving = true; ai.dirty = false; aiRender();
  try{
    // someone else (another device) saved since we loaded? then reload rather than overwrite
    if(ai.fileId){
      const now = await readJson(ai.fileId);
      if(!now.err && cleanData(now.value).rev !== ai.base){
        ai.saving = false; ai.dirty = false;
        ai.msg = { cls:"warn", text:"The lists were changed on another device, so they were reloaded. Make your last change again." };
        await aiLoadAll(); return;
      }
    }
    const out = Object.assign({ _help:"Kept by the Clerk Hub's Agenda tab (agendaitems.js). Edit the lists in the hub. agenda_items.py (GitHub) never writes this file." }, ai.data);
    out.rev = ai.base + 1; out.saved = new Date().toISOString();
    const content = JSON.stringify(out, null, 1);
    const r = ai.fileId
      ? await aiCall(AI_SERVER, "sharepoint_update_file", { driveId:AI.statusDrive, itemId:ai.fileId, content })
      : await aiCall(AI_SERVER, "sharepoint_upload_file", { driveId:AI.statusDrive, parentItemId:AI.work, filename:AI.listFile, conflictBehavior:"fail", content });
    if(r.err){ ai.dirty = true; ai.msg = { cls:"bad", text:"Your change isn't saved yet. " + aiErr(AI_SERVER, r.err, "save to SharePoint") }; return; }
    if(!ai.fileId){
      const m = /file:\/\/\/[A-Za-z0-9!_-]+\/([A-Z0-9]{34})/.exec(textsOf(r.result)) || /"id"\s*:\s*"([A-Z0-9]{34})"/.exec(textsOf(r.result));
      if(m) ai.fileId = m[1];
    }
    ai.data.rev = ai.base = out.rev;
    if(ai.msg && ai.msg.cls === "bad") ai.msg = null;
  } finally {
    ai.saving = false; aiRender();
  }
}

/* A waiting note is finished when it shows up in Processed with a result. */
async function aiSettle(){
  const names = Object.keys(ai.pending); if(!names.length) return;
  const ls = await aiCall(AI_SERVER, "read_resource", { uri:"file:///" + AI.statusDrive + "/" + AI.processed });
  const files = ls.err ? [] : listing(textsOf(ls.result));
  let changed = false;
  for(const name of names){
    const p = ai.pending[name], f = files.find(x => x.name === name);
    if(f){
      const got = await readJson(f.id); if(got.err) continue;
      const res = got.value || {}, result = String(res.result || "filed without a result");
      const n = /^done/.test(result) ? applyResult(ai.data, p, res) : 0;
      if(n) changed = true;
      const fb = Array.isArray(res.fallback) && res.fallback.length ? " The draft has no New Business heading, so " + res.fallback.length + " went under Discussion." : "";
      ai.msg = /^done/.test(result)
        ? { cls:"ok", text:(n ? n + " item" + (n === 1 ? " is" : "s are") + " now in " + (res.draft || "the Word draft") + ". They moved to On an agenda below." : "Nothing new was added; those items were already on the agenda.") + fb }
        : { cls:"bad", text:"The items weren't added: " + result.replace(/^(refused|failed): /, "") + "." };
      delete ai.pending[name];
    } else if(Date.now() - p.at > AI.forgetMs) delete ai.pending[name];
  }
  aiSave(AI_PENDING, ai.pending);
  if(changed){ ai.dirty = true; aiScheduleSave(0); }
}
function aiSchedule(){
  clearTimeout(ai.timer);
  ai.timer = setTimeout(() => { const pn = q("#panel-agenda"); if(!document.hidden && pn && !pn.hidden) aiLoadAll(); else aiSchedule(); },
                        Object.keys(ai.pending).length ? AI.fastMs : AI.slowMs);
}

/* ---------- actions ---------- */
async function sendTicked(){
  const items = ticked(ai.data, ai.pending), d = ai.drafts.find(x => "d:" + x.id === ai.target);
  if(!items.length || !d || ai.busy) return;
  ai.busy = true; ai.msg = null; aiRender();
  if(ai.dirty) await aiSaveNow();
  const stamp = Date.now(), file = "items-" + stamp + ".json";
  const note = { kind:"items", draft_id:d.id, draft_name:d.name, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
                 items:items.map(i => ({ id:i.id, text:i.text, section:i.section })),
                 _help:"Saved by the Clerk Hub's agenda item lists. agenda_items.py (GitHub) adds these to the Word draft on its next run and files this note in Processed." };
  const up = await aiCall(AI_SERVER, "sharepoint_upload_file", { driveId:AI.statusDrive, parentItemId:AI.work, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){ ai.busy = false; ai.msg = { cls:"bad", text:"Nothing was added. " + aiErr(AI_SERVER, up.err, "save to SharePoint") }; aiRender(); return; }
  ai.pending[file] = { at:stamp, draft_name:d.name, ids:items.map(i => i.id) };
  aiSave(AI_PENDING, ai.pending);
  const run = await aiCall(AI_MAKE, "scenario_run", { scenarioId:AI.makeScenario });
  ai.msg = run.err ? { cls:"warn", text:"Saved, but GitHub didn't start right away (" + aiErr(AI_MAKE, run.err, "start the run") + ") The hourly backup run on weekdays will pick it up." }
                   : { cls:"ok", text:"Sent to GitHub. The items usually show up in " + d.name + " in 1 to 3 minutes. Keep the draft closed in Word until then." };
  ai.busy = false; aiRender(); aiSchedule();
}
async function copyTicked(){
  const items = ticked(ai.data, ai.pending); if(!items.length) return;
  const text = items.map(i => i.text).join("\n");
  try{ await navigator.clipboard.writeText(text); ai.msg = { cls:"ok", text:"Copied " + items.length + " ticked item" + (items.length === 1 ? "" : "s") + ", one per line." }; }
  catch(e){ ai.msg = { cls:"warn", text:"Your browser didn't allow copying here. Select the items' text instead." }; }
  aiRender();
}
/* The chosen later meeting, from the dropdown (a calendar meeting) or the date and time picklists. */
function chosenMeeting(){
  if(ai.target.startsWith("c:")){ const [date, time, kind] = ai.target.slice(2).split("|"); return cleanMeeting({ date, time, kind }); }
  if(ai.target === "other") return cleanMeeting(ai.other);
  return null;
}
function scheduleTicked(){
  const items = ticked(ai.data, ai.pending), m = chosenMeeting();
  if(!items.length) return;
  if(!m){ ai.msg = { cls:"warn", text:"Pick the meeting date first." }; ai.focus = "#ai-odate"; aiRender(); return; }
  const today = new Date().toLocaleDateString("en-CA");
  if(m.date < today){ ai.msg = { cls:"warn", text:"That date has passed. Pick a later meeting." }; ai.focus = "#ai-odate"; aiRender(); return; }
  for(const i of items){ i.meeting = Object.assign({}, m); i.checked = false; i.isNew = false; }
  ai.msg = { cls:"ok", text:items.length + " item" + (items.length === 1 ? " is" : "s are") + " scheduled for the " + meetingText(m) + ". They go into that meeting's Word draft on their own once it's in Internal Only." };
  aiChanged();
}
function addItem(list, input){
  const t = cleanText(input.value);
  if(!t){ input.focus(); return; }
  const k = norm(t), dup = [...ai.data.priority, ...ai.data.future].find(i => norm(i.text) === k);
  if(dup){ ai.msg = { cls:"warn", text:"“" + dup.text + "” is already on the " + (ai.data.priority.includes(dup) ? "Priority" : "Future") + " list." }; ai.focus = "#ai-add-" + list; aiRender(); return; }
  ai.data[list].push({ id:newId(), text:t, checked:false, section:"discussion", from:"", added:new Date().toISOString(), isNew:false });
  ai.addText = Object.assign({}, ai.addText, { [list]:"" });
  ai.focus = "#ai-add-" + list; ai.msg = null; aiChanged();
}

/* ---------- drawing: one list at a time, with Priority / Future tabs ---------- */
const LISTS = { priority:"Priority", future:"Future" };
const TAB_KEY = "wchItemsTab";
function aiRender(){
  const box = q("#aiBody"); if(!box) return;
  const state = q("#aiState");
  if(state) state.textContent = ai.saving ? "Saving…" : ai.dirty ? "Not saved yet" : ai.loadedAt ? "Saved" : "";
  const a = document.activeElement;
  if(box.contains(a) && a.matches("input[type=text]") && !ai.focus) return;   // never redraw under the Clerk's typing
  if(box.contains(a) && !ai.focus){                                          // keep focus where it was
    const tr = a.closest("tr[id]"), c = [...a.classList].find(x => /^ai-(up|down|more|move|edit|rm|yes|sd|sn)$/.test(x));
    ai.focus = a.id ? "#" + a.id : tr && c ? "#" + tr.id + " ." + c : tr && a.type === "checkbox" ? "#" + tr.id + " input[type=checkbox]" : null;
  }
  box.textContent = "";
  if(ai.msg) box.append(mk("p", "msg " + ai.msg.cls, ai.msg.text));
  if(!ai.mcp){ box.append(mk("p", "lic-empty", "Open the hub in the Claude app or claude.ai to use the agenda item lists.")); return; }
  if(ai.err && !ai.data){ box.append(mk("p", "msg bad", ai.err === "unreadable" ? "Agenda items.json in Agenda Distribution couldn't be read. Nothing was changed; open it in SharePoint to check it." : "Couldn't read the lists. " + aiErr(AI_SERVER, ai.err, "read SharePoint"))); return; }
  if(!ai.data){ box.append(mk("p", "lic-empty", "Loading the agenda item lists…")); return; }
  box.append(tabs(), panel(), dock(), usedBox());
  if(ai.focus){
    let f = q(ai.focus); ai.focus = null;
    if(f && f.disabled){ const tr = f.closest("tr"); f = tr && ([...tr.querySelectorAll(".ai-up,.ai-down")].find(b => !b.disabled) || tr.querySelector("input[type=checkbox]")); }
    if(f) f.focus();
  }
}
function setTab(list, focus){ ai.tab = list; ai.open = null; ai.confirm = null; ai.editing = null; aiSave(TAB_KEY, { tab:list }); if(focus) ai.focus = "#ai-tab-" + list; aiRender(); }
function tabs(){
  const bar = mk("div", "ai-tabs"); bar.setAttribute("role", "tablist"); bar.setAttribute("aria-label", "Agenda item lists");
  for(const list of ["priority", "future"]){
    const n = ai.data[list].length, nw = ai.data[list].filter(i => i.isNew).length;
    const b = mk("button", null, LISTS[list] + " (" + n + ")"); b.type = "button"; b.id = "ai-tab-" + list;
    b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(ai.tab === list)); b.setAttribute("aria-controls", "ai-panel");
    b.tabIndex = ai.tab === list ? 0 : -1;
    if(nw){ const s = mk("span", "ai-new", nw + " new"); b.append(" ", s); }
    b.addEventListener("click", () => setTab(list, true));
    b.addEventListener("keydown", e => { if(e.key === "ArrowRight" || e.key === "ArrowLeft"){ e.preventDefault(); setTab(list === "priority" ? "future" : "priority", true); } });
    // drop a dragged row on the other tab to move it to that list
    b.addEventListener("dragover", e => { if(ai.dragId){ e.preventDefault(); b.classList.add("ai-over"); } });
    b.addEventListener("dragleave", () => b.classList.remove("ai-over"));
    b.addEventListener("drop", e => { e.preventDefault(); b.classList.remove("ai-over"); if(ai.dragId){ move(ai.data, ai.dragId, list, null); ai.dragId = null; aiChanged(); } });
    bar.append(b);
  }
  return bar;
}
function panel(){
  const list = ai.tab, items = ai.data[list];
  const p = mk("div", "ai-panel"); p.id = "ai-panel"; p.setAttribute("role", "tabpanel"); p.setAttribute("aria-labelledby", "ai-tab-" + list);
  p.append(mk("p", "help", list === "priority" ? "Items for the next meeting." : "Items for a later meeting. New items from the minutes appear at the top."));
  const add = mk("div", "ai-add");
  const lab = mk("label", "ai-sr", "New " + LISTS[list] + " item"); lab.htmlFor = "ai-add-" + list;
  const inp = mk("input"); inp.type = "text"; inp.id = "ai-add-" + list; inp.maxLength = AI.maxText; inp.placeholder = "Add a " + LISTS[list] + " item";
  inp.autocomplete = "off"; inp.value = (ai.addText && ai.addText[list]) || "";
  inp.addEventListener("input", () => { ai.addText = Object.assign({}, ai.addText, { [list]:inp.value }); });
  inp.addEventListener("keydown", e => { if(e.key === "Enter"){ e.preventDefault(); addItem(list, inp); } });
  const b = mk("button", "ghost", "Add"); b.type = "button"; b.setAttribute("aria-label", "Add to " + LISTS[list]);
  b.addEventListener("click", () => addItem(list, inp));
  add.append(lab, inp, b);
  p.append(add);
  if(!items.length) p.append(mk("p", "ai-none", list === "priority" ? "Nothing here. Add an item above, or move one over from Future." : "Nothing here yet."));
  else {
    const t = mk("table", "ai-table"), thead = mk("thead"), hr = mk("tr");
    const th0 = mk("th"); th0.append(mk("span", "ai-sr", "Next agenda"));
    const th4 = mk("th"); th4.append(mk("span", "ai-sr", "More"));
    hr.append(th0, mk("th", null, "Item"), mk("th", "ai-col-sec", "Section"), mk("th", "ai-col-ord", "Order"), th4); thead.append(hr);
    const tb = mk("tbody");
    tb.addEventListener("dragover", e => { if(ai.dragId) e.preventDefault(); });
    tb.addEventListener("drop", e => {
      e.preventDefault(); if(!ai.dragId) return;
      const tr = e.target.closest && e.target.closest("tr[data-id]");
      let idx = tr ? items.findIndex(x => x.id === tr.dataset.id) : items.length;
      const f = findItem(ai.data, ai.dragId);
      if(f && f.list === list && idx > f.i) idx--;
      move(ai.data, ai.dragId, list, idx); ai.dragId = null; aiChanged();
    });
    items.forEach((it, i) => { tb.append(row(list, it, i, items.length)); if(ai.open === it.id || ai.confirm === it.id) tb.append(rowMenu(list, it)); });
    t.append(thead, tb); p.append(t);
  }

  return p;
}
function iconBtn(label, text, fn, disabled, cls){
  const b = mk("button", "ghost ai-ib" + (cls ? " " + cls : ""), text); b.type = "button"; b.setAttribute("aria-label", label); b.title = label;
  b.disabled = !!disabled; b.addEventListener("click", fn); return b;
}
function secSwitch(it, pend){
  const g = mk("span", "ai-seg"); g.setAttribute("role", "group"); g.setAttribute("aria-label", "Agenda section for " + it.text);
  for(const [v, t, full, c] of [["discussion", "D", "Discussion", "ai-sd"], ["new", "NB", "New Business", "ai-sn"]]){
    const b = mk("button", c, t); b.type = "button"; b.title = full; b.append(mk("span", "ai-sr", " (" + full + ")"));
    b.setAttribute("aria-pressed", String(it.section === v)); b.disabled = pend;
    b.addEventListener("click", () => { if(it.section !== v){ it.section = v; ai.focus = "#ai-i-" + it.id + " ." + (b.closest(".ai-sec-s") ? "ai-sec-s ." : "ai-col-sec .") + c; aiChanged(); } });
    g.append(b);
  }
  return g;
}
function row(list, it, i, n){
  const tr = mk("tr", "ai-row" + (it.checked ? " on" : "")); tr.dataset.id = it.id; tr.id = "ai-i-" + it.id;
  const pend = Object.values(ai.pending).some(p => (p.ids || []).includes(it.id));
  tr.draggable = ai.editing !== it.id;
  tr.addEventListener("dragstart", e => { ai.dragId = it.id; e.dataTransfer.effectAllowed = "move"; try{ e.dataTransfer.setData("text/plain", it.text); }catch(x){} tr.classList.add("ai-drag"); });
  tr.addEventListener("dragend", () => { ai.dragId = null; tr.classList.remove("ai-drag"); });
  const c0 = mk("td", "ai-c0"), cb = mk("input"); cb.type = "checkbox"; cb.checked = it.checked; cb.disabled = pend;
  cb.setAttribute("aria-label", "Put on the next agenda: " + it.text);
  cb.addEventListener("change", () => { it.checked = cb.checked; it.isNew = false; aiChanged(); });
  c0.append(cb);
  const c1 = mk("td", "ai-t");
  if(ai.editing === it.id){
    const inp = mk("input"); inp.type = "text"; inp.value = it.text; inp.maxLength = AI.maxText; inp.id = "ai-edit"; inp.setAttribute("aria-label", "Item wording");
    const back = () => { ai.editing = null; ai.focus = "#ai-i-" + it.id + " .ai-more"; };
    const save = () => { const t = cleanText(inp.value); if(t) it.text = t; back(); aiChanged(); };
    inp.addEventListener("keydown", e => { if(e.key === "Enter"){ e.preventDefault(); save(); } if(e.key === "Escape"){ back(); aiRender(); } });
    const ok = mk("button", null, "Save"); ok.type = "button"; ok.addEventListener("click", save);
    const no = mk("button", "ghost", "Cancel"); no.type = "button"; no.addEventListener("click", () => { back(); aiRender(); });
    const ed = mk("div", "ai-editrow"); ed.append(inp, ok, no); c1.append(ed); ai.focus = "#ai-edit";
  } else {
    const txt = mk("span", "ai-text", it.text); c1.append(txt);
    if(it.isNew) c1.append(mk("span", "ai-new", "New"));
    const meta = [];
    if(it.meeting) c1.append(mk("span", "ai-when", "For " + meetingText(it.meeting, true)));
    if(it.from) meta.push("From the " + it.from);
    if(pend) meta.push("Being added to the Word draft…");
    if(meta.length) c1.append(mk("span", "ai-src" + (pend ? " ai-wait" : ""), meta.join(" · ")));
    const small = mk("span", "ai-sec-s"); small.append(secSwitch(it, pend)); c1.append(small);   // shown on narrow screens
  }
  const c2 = mk("td", "ai-col-sec"); c2.append(secSwitch(it, pend));
  const c3 = mk("td", "ai-col-ord");
  c3.append(iconBtn("Move up: " + it.text, "↑", () => { move(ai.data, it.id, list, i - 1); ai.focus = "#ai-i-" + it.id + " .ai-up"; aiChanged(); }, i === 0, "ai-up"),
            iconBtn("Move down: " + it.text, "↓", () => { move(ai.data, it.id, list, i + 1); ai.focus = "#ai-i-" + it.id + " .ai-down"; aiChanged(); }, i === n - 1, "ai-down"));
  const c4 = mk("td", "ai-c4");
  const more = iconBtn("More for: " + it.text, "⋯", () => { ai.open = ai.open === it.id ? null : it.id; ai.confirm = null; ai.focus = "#ai-i-" + it.id + " .ai-more"; aiRender(); }, false, "ai-more");
  more.setAttribute("aria-expanded", String(ai.open === it.id || ai.confirm === it.id));
  c4.append(more);
  tr.append(c0, c1, c2, c3, c4);
  return tr;
}
function rowMenu(list, it){
  const tr = mk("tr", "ai-menu"), td = mk("td"); td.colSpan = 5;
  const pend = Object.values(ai.pending).some(p => (p.ids || []).includes(it.id));
  const other = list === "priority" ? "future" : "priority";
  const box = mk("div", "ai-menurow"); box.setAttribute("role", "group"); box.setAttribute("aria-label", "More for " + it.text);
  if(ai.confirm === it.id){
    box.append(mk("span", "msg warn", "Remove “" + it.text + "” from the lists?"));
    const y = mk("button", "ai-yes", "Remove it"); y.type = "button";
    y.addEventListener("click", () => { const f = findItem(ai.data, it.id); if(f) ai.data[f.list].splice(f.i, 1); ai.confirm = null; ai.open = null; ai.focus = "#ai-add-" + list; aiChanged(); });
    const k = mk("button", "ghost", "Keep it"); k.type = "button";
    k.addEventListener("click", () => { ai.confirm = null; ai.open = it.id; ai.focus = "#ai-i-" + it.id + " .ai-more"; aiRender(); });
    box.append(y, k);
  } else {
    const mv = mk("button", "ghost", "Move to " + LISTS[other]); mv.type = "button";
    mv.addEventListener("click", () => { move(ai.data, it.id, other, other === "priority" ? ai.data.priority.length : 0); ai.open = null; ai.msg = { cls:"ok", text:"Moved “" + it.text + "” to " + LISTS[other] + "." }; ai.focus = "#ai-tab-" + other; aiChanged(); });
    const ed = mk("button", "ghost", "Edit wording"); ed.type = "button";
    ed.addEventListener("click", () => { ai.editing = it.id; ai.open = null; aiRender(); });
    const rm = mk("button", "ghost", "Remove"); rm.type = "button"; rm.disabled = pend;
    rm.addEventListener("click", () => { ai.confirm = it.id; ai.open = null; ai.focus = ".ai-menurow .ai-yes"; aiRender(); });
    box.append(mv, ed);
    if(it.meeting){
      const cl = mk("button", "ghost", "Clear meeting date"); cl.type = "button";
      cl.addEventListener("click", () => { it.meeting = null; ai.open = null; ai.focus = "#ai-i-" + it.id + " .ai-more"; aiChanged(); });
      box.append(cl);
    }
    box.append(rm);
  }
  td.append(box); tr.append(td);
  return tr;
}
function dock(){
  const box = mk("div", "ai-dock");
  const items = ticked(ai.data, ai.pending), n = items.length;
  const pn = ai.data.priority.filter(i => items.includes(i)).length;
  const count = mk("span", "ai-count");
  count.append(mk("strong", null, n + " ticked"), " " + (n ? "(" + pn + " Priority, " + (n - pn) + " Future)" : "across both lists"));
  const acts = mk("span", "ai-dacts");
  const sel = mk("select"); sel.id = "ai-target"; sel.setAttribute("aria-label", "Meeting");
  if(ai.drafts.length){
    const g = mk("optgroup"); g.label = "Word drafts ready now";
    for(const d of ai.drafts){ const o = mk("option", null, draftLabel(d.name)); o.value = "d:" + d.id; g.append(o); }
    sel.append(g);
  }
  const draftDates = new Set(ai.drafts.map(d => draftDate(d.name)));
  const later = ai.meetings.filter(m => !draftDates.has(m.date));
  const g2 = mk("optgroup"); g2.label = "Later meetings";
  for(const m of later){ const o = mk("option", null, meetingText(m)); o.value = "c:" + m.date + "|" + m.time + "|" + m.kind; g2.append(o); }
  const oo = mk("option", null, "Another date and time…"); oo.value = "other"; g2.append(oo);
  sel.append(g2);
  if(![...sel.options].some(o => o.value === ai.target)) ai.target = sel.options[0].value;
  sel.value = ai.target;
  sel.addEventListener("change", () => { ai.target = sel.value; ai.focus = ai.target === "other" ? "#ai-odate" : "#ai-target"; aiRender(); });
  acts.append(sel);
  if(ai.target === "other"){
    const o = ai.other;
    const dl = mk("label", "ai-pick"); dl.append(mk("span", null, "Date"));
    const di = mk("input"); di.type = "date"; di.id = "ai-odate"; di.min = new Date().toLocaleDateString("en-CA"); di.value = o.date;
    di.addEventListener("change", () => { o.date = di.value; });
    dl.append(di);
    const tl = mk("label", "ai-pick"); tl.append(mk("span", null, "Time"));
    const ts = mk("select"); ts.id = "ai-otime";
    for(const t of timeOptions()){ const op = mk("option", null, timeLabel(t)); op.value = t; op.selected = t === o.time; ts.append(op); }
    ts.addEventListener("change", () => { o.time = ts.value; });
    tl.append(ts);
    const kl = mk("label", "ai-pick"); kl.append(mk("span", null, "Meeting"));
    const ks = mk("select"); ks.id = "ai-okind";
    for(const [v, t] of [["regular", "Regular"], ["special", "Special"]]){ const op = mk("option", null, t); op.value = v; op.selected = o.kind === v; ks.append(op); }
    ks.addEventListener("change", () => { o.kind = ks.value; });
    kl.append(ks);
    acts.append(dl, tl, kl);
  }
  const now = ai.target.startsWith("d:");
  const go = mk("button", "ai-go", now ? "Add to the Word draft" : "Schedule for that meeting"); go.type = "button";
  go.disabled = !n || ai.busy || !ai.mcp;
  go.addEventListener("click", now ? sendTicked : scheduleTicked);
  const cp = mk("button", "ghost", "Copy"); cp.type = "button"; cp.disabled = !n; cp.setAttribute("aria-label", "Copy ticked items");
  cp.addEventListener("click", copyTicked);
  const clr = mk("button", "ghost", "Untick all"); clr.type = "button"; clr.disabled = !n;
  clr.addEventListener("click", () => { for(const i of items) i.checked = false; aiChanged(); });
  acts.append(go, cp, clr);
  box.append(count, acts);
  const wrap = mk("div", "ai-dockwrap"); wrap.append(box);
  wrap.append(mk("p", "help", now
    ? "Ticked items go into the chosen Word draft under the section set on each item, filling the template's [Agenda item] lines first. Items already on that agenda are skipped. Close the draft in Word first. No Claude credits are used."
    : "Scheduled items stay on their list with the meeting date, and go into that meeting's Word draft on their own once an Agenda_…_DRAFT.docx with that date is in Internal Only. Later meetings come from your calendar. No Claude credits are used."));
  return wrap;
}
function usedBox(){
  const d = mk("details", "ai-used");
  const s = mk("summary", null, "On an agenda (" + ai.data.used.length + ")"); d.append(s);
  if(ai.openUsed) d.open = true;
  d.addEventListener("toggle", () => { ai.openUsed = d.open; });
  if(!ai.data.used.length){ d.append(mk("p", "help", "Items added to a Word draft show here, newest first.")); return d; }
  const ul = mk("ul", "ai-ul");
  for(const u of ai.data.used){
    const li = mk("li", "ai-done");
    li.append(mk("span", "ai-text", u.text), mk("span", "ai-meta", (u.on ? "In " + u.on : "Added") + (u.at ? ", " + new Date(u.at).toLocaleDateString("en-US", { month:"short", day:"numeric" }) : "")));
    const back = mk("button", "ghost", "Put back"); back.type = "button"; back.setAttribute("aria-label", "Put back on " + LISTS[u.list] + ": " + u.text);
    back.addEventListener("click", () => {
      ai.data.used = ai.data.used.filter(x => x !== u);
      if(!findItem(ai.data, u.id)) ai.data[u.list].push({ id:u.id, text:u.text, checked:false, section:u.section, from:u.from, added:u.added, isNew:false });
      ai.openUsed = true; aiChanged();
    });
    li.append(back); ul.append(li);
  }
  d.append(ul);
  return d;
}

/* ---------- boot ---------- */
const aiPanel = q("#panel-agenda");
if(aiPanel){
  const sec = mk("section", "ai-box"); sec.id = "aiBox"; sec.setAttribute("aria-labelledby", "aiTitle");
  sec.innerHTML = "<div class=\"lic-head\"><h2 id=\"aiTitle\">Agenda items</h2><div class=\"lic-tools\"><span id=\"aiState\" aria-live=\"polite\"></span>"
    + "<button class=\"ghost\" id=\"aiRefresh\" type=\"button\">Refresh lists</button>"
    + "<a id=\"aiRuns\" target=\"_blank\" rel=\"noopener\">GitHub runs ↗</a></div></div>"
    + "<p class=\"help\">Keep what's coming up in two lists. Drag rows, or use the arrows, to put them in order. Tick items, then add them to a meeting's Word draft now, or schedule them for a later meeting. Future Agenda Items from new minutes are added to Future on their own once the minutes are formatted.</p>"
    + "<div id=\"aiBody\" aria-live=\"polite\"></div>";
  const head = aiPanel.querySelector(".lic-head");
  if(head && head.nextSibling) aiPanel.insertBefore(sec, head.nextSibling); else aiPanel.append(sec);
  q("#aiRuns").href = AI.runsUrl;
  q("#aiRefresh").addEventListener("click", () => { ai.msg = null; aiLoadAll(); });
  document.addEventListener("hubtab", e => { if(e.detail === "agenda" && ai.mcp && Date.now() - ai.loadedAt > 30000) aiLoadAll(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden && !aiPanel.hidden && ai.mcp && Date.now() - ai.loadedAt > 60000) aiLoadAll(); });
  window.addEventListener("beforeunload", e => { if(ai.dirty || ai.saving){ e.preventDefault(); e.returnValue = ""; } });
  aiRender();
  (async () => {
    const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
    ai.mcp = mcp; aiRender();
    if(mcp) aiLoadAll();
  })();
}

// exposed for automated tests only
window.__aiTest = { cleanMeeting, meetingText, calendarMeetings, applyPlaced, draftDate, timeLabel, norm, cleanText, cleanData, emptyData, importInbox, applyResult, move, ticked, meetingLabel, isDraft, draftLabel, ai, AI };
}
