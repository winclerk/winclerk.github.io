{
/* ======================================================= Agenda tab: Clerk's report
   Luke, Jan 2, 2027: a button to generate the Clerk's report that covers only what happened since the last regular
   meeting, with a licensing/permitting report, website updates, other projects, and nothing the last report already
   said. He picked: a review list before the Word draft; website and project lines from GitHub plus his own lines; his
   calendar's meetings and trainings as a checklist with Skip all; a "Smooth the wording" button that never runs by itself.
   - GitHub's "Clerk's report" run (clerks_report.py) writes "Clerks report view.json" in System Status > Agenda
     Distribution: the meeting being prepped, the window, the lines for each section, and the last report's lines.
     Lines the last report already had come marked and unticked.
   - This section adds the calendar (read here, through the Microsoft 365 connector) and the Clerk's own lines
     ("Clerks report lines.json", this section alone writes it). Ticks and edits are kept in this browser per meeting.
   - "Make the Word draft" saves a note clerks-report-<time>.json in Agenda Distribution and asks Make to run the
     "Portal sync" scenario, like the agenda item lists; GitHub saves Report_Clerk_<date>_DRAFT.docx in Next Meeting >
     Internal Only and files the note in Processed. No Claude and no credits.
   - "Smooth the wording" is the only part that asks Claude: it rewrites the ticked lines as plain sentences, only when
     pressed, and uses the Clerk's Claude usage each time. Nothing is saved until "Make the Word draft".
   This file only appends its own section to the Agenda tab. */
const CR = {
  statusDrive: "b!yolpBp9DyUC7pJ44zW8tkhHSq8Fw5TdMvdMW8xGaHx3l3IAJrHWaS61wVKEezrNx",
  work: "01UPAVATEGNWN5E67OWJCYZ2PYVFNJEON7",             // Agenda Distribution
  processed: "01UPAVATHSNMODMID2E5AIAKAUROWPICBZ",        // Agenda Distribution/Processed
  viewFile: "Clerks report view.json",
  linesFile: "Clerks report lines.json",
  makeScenario: 6840394,
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/clerks_report.yml",
  sections: ["Meetings & Agendas", "Licenses & Permits", "Website Updates", "Projects & Operations", "Coming Up"],
  maxText: 600, comingDays: 45, fastMs: 15000, slowMs: 300000, forgetMs: 3 * 3600000,
};
const CR_SERVER = "Microsoft 365", CR_MAKE = "Make", CR_PENDING = "wchCrPending";
const CR_SKIP_CAL = /town board|\[test\]|cancel|office hours|clerk hours|phone hours|in office|out of office|lunch|focus time|\bhold\b|\bbusy\b|reminder|birthday|holiday/i;

function crMk(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function crLoadLS(k, d){ try{ const v = JSON.parse(localStorage.getItem(k) || "null"); return v && typeof v === "object" ? v : d; }catch(e){ return d; } }
function crSaveLS(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

const cr = { mcp:null, sample:undefined, view:null, err:null, loading:false, loadedAt:0, lines:[], linesId:null, cal:[], calErr:null,
             picks:{ t:{}, e:{}, skipCal:false }, editing:null, msg:null, busy:false, smoothing:false, undo:null, timer:null,
             pending:crLoadLS(CR_PENDING, {}), addSec:"Projects & Operations", addText:"", focus:null };

/* ---------- pure helpers (also used by the tests) ---------- */
function crNorm(t){ return String(t || "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }
function crClean(t){ return String(t || "").replace(/\s+/g, " ").trim().slice(0, CR.maxText).trim(); }
const CR_STOP = new Set("a an and are as at be by for from has have in into is it its of on or our the this to was were will with new now also all any each more than that these those their there up out off per via".split(" "));
function crWords(t){ return new Set(crNorm(t).split(" ").filter(w => w.length > 2 && !CR_STOP.has(w) && !/^\d+$/.test(w))); }
function crDates(t){
  const out = new Set(), re = /\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b/gi; let m;
  while((m = re.exec(String(t || "")))) out.add(m[1].toLowerCase() + " " + (+m[2]));
  return out;
}
/* The same rule as clerks_report.py's similar(): most of the shorter line's words are in the other, and no different dates. */
function crSimilar(a, b){
  const da = crDates(a), db = crDates(b);
  if(da.size && db.size && ![...da].some(x => db.has(x))) return false;
  const wa = crWords(a), wb = crWords(b); if(!wa.size || !wb.size) return false;
  const [small, big] = wa.size <= wb.size ? [wa, wb] : [wb, wa];
  const inter = [...small].filter(w => big.has(w)).length, uni = new Set([...wa, ...wb]).size;
  if(small.size <= 2) return inter === small.size && big.size <= 4;
  return inter / small.size >= 0.7 || inter / uni >= 0.5;
}
function crHash(t){ let h = 0; for(const c of String(t)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h.toString(36); }
function crDay(iso){ return new Date(iso + "T12:00:00"); }
function crLong(iso, weekday){ return crDay(iso).toLocaleDateString("en-US", Object.assign({ month:"long", day:"numeric", year:"numeric" }, weekday ? { weekday:"long" } : {})); }
function crShort(iso){ const d = crDay(iso), m = d.toLocaleDateString("en-US", { month:"short" }); return (m === "May" ? "May" : m + ".") + " " + d.getDate(); }
function crAddDays(iso, n){ const d = crDay(iso); d.setDate(d.getDate() + n); return d.toLocaleDateString("en-CA"); }
function crTexts(r){
  const out = [];
  if(r && Array.isArray(r.content)) for(const b of r.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  return out.join("\n");
}
function crListing(text){
  const out = [], re = /^(.+?) \((file|folder), [\d,]+ bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], drive:m[3], id:m[4] });
  return out;
}
/* Calendar events from the search text -> [{ id, subject, date }], skipping Town Board meetings (they come from the
   portal), tests, cancelled events and routine blocks. */
function crCalendar(text){
  const out = [], seen = new Set();
  const re = /"subject":"((?:[^"\\]|\\.)*)".*?"start":\{"dateTime":"(20\d\d-\d\d-\d\d)T(\d\d:\d\d)/g; let m;
  while((m = re.exec(String(text || "")))){
    let subj; try{ subj = JSON.parse('"' + m[1] + '"'); }catch(e){ subj = m[1]; }
    subj = crClean(subj); if(!subj || CR_SKIP_CAL.test(subj)) continue;
    const k = crNorm(subj) + m[2]; if(seen.has(k)) continue; seen.add(k);
    out.push({ id:"cal-" + crHash(k), subject:subj, date:m[2], time:m[3] });
  }
  return out.sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
}
function crCalLine(ev, meetingDate){
  return ev.date < meetingDate ? ev.subject.replace(/[.\s]+$/, "") + " (" + crShort(ev.date) + ")."
                               : ev.subject.replace(/[.\s]+$/, "") + ": " + crLong(ev.date, true) + ".";
}
function crCleanLines(v){
  const rows = v && Array.isArray(v.lines) ? v.lines : [];
  return rows.filter(r => r && typeof r.id === "string" && crClean(r.text) && /^20\d\d-\d\d-\d\d$/.test(r.meeting || ""))
             .map(r => ({ id:r.id.slice(0, 40), text:crClean(r.text), section:CR.sections.includes(r.section) ? r.section : "Projects & Operations",
                          meeting:r.meeting, added:typeof r.added === "string" ? r.added : "" })).slice(-200);
}
/* Every line on the review list, in section order: [{ id, text, section, kind, source, repeat, ticked, own, cal }] */
function crRows(view, lines, cal, picks){
  if(!view || !view.meeting) return [];
  const md = view.meeting.date, last = (view.last_report && view.last_report.lines) || [];
  const lastLabel = view.since ? crDay(view.since.date).toLocaleDateString("en-US", { month:"long", day:"numeric" }) : "last";
  const rows = [];
  for(const it of Array.isArray(view.items) ? view.items : []){
    if(!it || typeof it.id !== "string" || !crClean(it.text)) continue;
    rows.push({ id:it.id, text:crClean(it.text), section:CR.sections.includes(it.section) ? it.section : "Projects & Operations",
                kind:it.kind || "line", source:String(it.source || ""), repeat:String(it.repeat || ""), def:!!it.default });
  }
  for(const l of lines) if(l.meeting === md) rows.push({ id:"own-" + l.id, text:l.text, section:l.section, kind:"own", source:"Added by you", repeat:"", def:true, own:l.id });
  for(const ev of cal){
    const text = crCalLine(ev, md);
    rows.push({ id:ev.id, text, section:ev.date < md ? "Meetings & Agendas" : "Coming Up", kind:"cal", source:"Your calendar, " + crShort(ev.date),
                repeat:last.some(o => crSimilar(text, o)) ? "Already in the " + lastLabel + " report" : "", def:false, cal:true });
  }
  for(const r of rows){
    if(r.kind === "own" && last.some(o => crSimilar(r.text, o))) r.repeat = "Already in the " + lastLabel + " report";
    if(picks.e[r.id]) r.text = crClean(picks.e[r.id]);
    r.ticked = r.id in picks.t ? !!picks.t[r.id] : r.def;
  }
  const order = s => CR.sections.indexOf(s);
  return rows.map((r, i) => [r, i]).sort((a, b) => order(a[0].section) - order(b[0].section) || a[1] - b[1]).map(x => x[0]);
}
/* The note for GitHub: the ticked lines by section, in the report's order. */
function crNote(view, rows, stamp){
  const sections = [];
  for(const title of CR.sections){
    const lines = rows.filter(r => r.section === title && r.ticked).map(r => r.text);
    if(lines.length) sections.push({ title, lines });
  }
  return { kind:"make", meeting_date:view.meeting.date, meeting_kind:view.meeting.kind || "regular", sections,
           ids:rows.filter(r => r.ticked).map(r => r.id).slice(0, 400), from:"Clerk Hub", requested:new Date(stamp).toISOString(),
           _help:"Saved by the Clerk Hub's Clerk's report. clerks_report.py (GitHub) makes the Word draft in Next Meeting > Internal Only on its next run and files this note in Processed." };
}
function crSmoothPrompt(rows){
  return "You are helping a Wisconsin town clerk word the Clerk's report for a Town Board meeting. Rewrite each line below as one "
    + "plain, complete sentence or two in past tense, the way a clerk reports to the board. Rules: keep every number, date, name, "
    + "permit or license number and ordinance number exactly as given; add no facts, reasons or opinions; drop technical words "
    + "(like pull request, JSON, script, module) in favor of what residents or the board would notice; keep each line about the "
    + "same length or shorter. Return only JSON: {\"lines\":[{\"id\":\"...\",\"text\":\"...\"}]} with the same ids.\n\nLines:\n"
    + JSON.stringify(rows.map(r => ({ id:r.id, section:r.section, text:r.text })));
}

/* ---------- connector calls ---------- */
async function crCall(server, tool, input){
  try{ return { result: await cr.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function crErr(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
async function crReadJson(id){
  const r = await crCall(CR_SERVER, "read_resource", { uri:"file:///" + CR.statusDrive + "/" + id });
  if(r.err) return { err:r.err };
  try{ return { value:JSON.parse(crTexts(r.result)) }; }catch(e){ return { err:"unreadable" }; }
}
function crPicksKey(){ return "wchCrPicks:" + (cr.view && cr.view.meeting ? cr.view.meeting.date : ""); }
function crSavePicks(){ crSaveLS(crPicksKey(), cr.picks); }

async function crLoad(){
  if(!cr.mcp || cr.loading) return;
  cr.loading = true; crRender();
  try{
    const wk = await crCall(CR_SERVER, "read_resource", { uri:"file:///" + CR.statusDrive + "/" + CR.work });
    if(wk.err){ cr.err = wk.err; return; }
    const files = crListing(crTexts(wk.result));
    const vf = files.find(f => f.kind === "file" && f.name === CR.viewFile), lf = files.find(f => f.kind === "file" && f.name === CR.linesFile);
    if(!vf){ cr.err = "noview"; return; }
    const v = await crReadJson(vf.id); if(v.err){ cr.err = v.err; return; }
    const had = cr.view && cr.view.meeting ? cr.view.meeting.date : "";
    cr.view = v.value || {}; cr.err = null; cr.loadedAt = Date.now();
    if(cr.view.meeting && cr.view.meeting.date !== had){
      const p = crLoadLS(crPicksKey(), {}); cr.picks = { t:p.t || {}, e:p.e || {}, skipCal:!!p.skipCal }; cr.undo = null;
    }
    if(lf){ const l = await crReadJson(lf.id); if(!l.err){ cr.lines = crCleanLines(l.value); cr.linesId = lf.id; } }
    else { cr.lines = []; cr.linesId = null; }
    if(cr.view.meeting && cr.view.window) await crLoadCalendar();
    await crSettle();
  } finally { cr.loading = false; crRender(); crSchedule(); }
}
async function crLoadCalendar(){
  const w = cr.view.window, upTo = crAddDays(cr.view.meeting.date, CR.comingDays), out = [];
  for(let offset = 0; offset < 100; offset += 25){
    const r = await crCall(CR_SERVER, "outlook_calendar_search", { query:"*", afterDateTime:w.start, beforeDateTime:upTo, order:"oldest", limit:25, offset });
    if(r.err){ cr.calErr = r.err; return; }
    const text = crTexts(r.result); out.push(text);
    if(!/"nextOffset"\s*:/.test(text)) break;
  }
  cr.calErr = null; cr.cal = crCalendar(out.join("\n"));
}
async function crSaveLines(){
  const content = JSON.stringify({ version:1, lines:cr.lines, _help:"Lines the Clerk added in the Clerk Hub's Clerk's report. Only the Hub writes this file." }, null, 1);
  const r = cr.linesId ? await crCall(CR_SERVER, "sharepoint_update_file", { driveId:CR.statusDrive, itemId:cr.linesId, content })
                       : await crCall(CR_SERVER, "sharepoint_upload_file", { driveId:CR.statusDrive, parentItemId:CR.work, filename:CR.linesFile, conflictBehavior:"fail", content });
  if(r.err) return r.err;
  if(!cr.linesId){ const t = crTexts(r.result), m = /([A-Z0-9]{34})/.exec(t); if(m) cr.linesId = m[1]; }
  return null;
}
async function crSettle(){
  const names = Object.keys(cr.pending); if(!names.length) return;
  const ls = await crCall(CR_SERVER, "read_resource", { uri:"file:///" + CR.statusDrive + "/" + CR.processed });
  const files = ls.err ? [] : crListing(crTexts(ls.result));
  for(const name of names){
    const p = cr.pending[name], f = files.find(x => x.name === name);
    if(f){
      const got = await crReadJson(f.id); if(got.err) continue;
      const res = got.value || {}, result = String(res.result || "filed without a result");
      cr.msg = /^done/.test(result)
        ? { cls:"ok", text:"Your draft is ready: " + (res.draft || "the Word draft") + " in Next Meeting > Internal Only.", link:/^https:\/\//.test(res.link || "") ? res.link : "" }
        : { cls:"bad", text:"The draft wasn't made: " + result.replace(/^(refused|failed): /, "") + "." };
      delete cr.pending[name];
    } else if(Date.now() - p.at > CR.forgetMs) delete cr.pending[name];
  }
  crSaveLS(CR_PENDING, cr.pending);
}
function crSchedule(){
  clearTimeout(cr.timer);
  cr.timer = setTimeout(() => { const pn = document.querySelector("#panel-agenda"); if(!document.hidden && pn && !pn.hidden) crLoad(); else crSchedule(); },
                        Object.keys(cr.pending).length ? CR.fastMs : CR.slowMs);
}

/* ---------- actions ---------- */
function crRowsNow(){ return crRows(cr.view, cr.lines, cr.picks.skipCal ? [] : cr.cal, cr.picks); }
function crTick(id, on){ cr.picks.t[id] = !!on; crSavePicks(); crRender(); }
function crCalAll(on){
  cr.picks.skipCal = !on;
  for(const ev of cr.cal) cr.picks.t[ev.id] = !!on;
  crSavePicks(); crRender();
}
async function crAdd(){
  const text = crClean(cr.addText); if(!text || !cr.view || !cr.view.meeting || cr.busy) return;
  cr.busy = true; crRender();
  const line = { id:"l" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), text, section:cr.addSec, meeting:cr.view.meeting.date, added:new Date().toISOString() };
  cr.lines.push(line);
  const e = await crSaveLines();
  if(e){ cr.lines = cr.lines.filter(l => l.id !== line.id); cr.msg = { cls:"bad", text:"Your line wasn't saved. " + crErr(CR_SERVER, e, "save to SharePoint") }; }
  else { cr.addText = ""; cr.msg = null; cr.focus = "#crAddText"; }
  cr.busy = false; crRender();
}
async function crRemoveOwn(id){
  const keep = cr.lines; cr.lines = cr.lines.filter(l => l.id !== id); crRender();
  const e = await crSaveLines();
  if(e){ cr.lines = keep; cr.msg = { cls:"bad", text:"Your line wasn't removed. " + crErr(CR_SERVER, e, "save to SharePoint") }; crRender(); }
}
async function crSmooth(){
  const rows = crRowsNow().filter(r => r.ticked);
  if(!rows.length || !cr.sample || cr.smoothing) return;
  cr.smoothing = true; cr.msg = { cls:"warn", text:"Claude is rewording " + rows.length + " ticked line" + (rows.length === 1 ? "" : "s") + "…" }; crRender();
  try{
    const ans = await cr.sample(crSmoothPrompt(rows), { modelTier:"default", cache:false });
    const m = String(ans && ans.text || "").match(/\{[\s\S]*\}/); let j = null; try{ j = m ? JSON.parse(m[0]) : null; }catch(e){}
    const got = j && Array.isArray(j.lines) ? j.lines : [];
    const before = Object.assign({}, cr.picks.e); let n = 0;
    for(const g of got){
      if(!g || typeof g.id !== "string" || !rows.some(r => r.id === g.id)) continue;
      const t = crClean(g.text); if(!t) continue;
      cr.picks.e[g.id] = t; n++;
    }
    if(n){ cr.undo = before; crSavePicks(); cr.msg = { cls:"ok", text:"Reworded " + n + " line" + (n === 1 ? "" : "s") + ". Read them over; Undo wording puts your words back." }; }
    else cr.msg = { cls:"bad", text:"Claude's answer couldn't be used, so nothing changed. You can try again." };
  }catch(e){ cr.msg = { cls:"bad", text:"Claude didn't answer (" + ((e && e.code) || "error") + "), so nothing changed." }; }
  cr.smoothing = false; crRender();
}
function crUndo(){ if(!cr.undo) return; cr.picks.e = cr.undo; cr.undo = null; crSavePicks(); cr.msg = { cls:"ok", text:"Your wording is back." }; crRender(); }
async function crMake(){
  const rows = crRowsNow(); if(!rows.some(r => r.ticked) || cr.busy || !cr.view || !cr.view.meeting) return;
  cr.busy = true; cr.msg = null; crRender();
  const stamp = Date.now(), file = "clerks-report-" + stamp + ".json", note = crNote(cr.view, rows, stamp);
  const up = await crCall(CR_SERVER, "sharepoint_upload_file", { driveId:CR.statusDrive, parentItemId:CR.work, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){ cr.busy = false; cr.msg = { cls:"bad", text:"The draft wasn't started. " + crErr(CR_SERVER, up.err, "save to SharePoint") }; crRender(); return; }
  cr.pending[file] = { at:stamp }; crSaveLS(CR_PENDING, cr.pending);
  const run = await crCall(CR_MAKE, "scenario_run", { scenarioId:CR.makeScenario });
  cr.msg = run.err ? { cls:"warn", text:"Saved, but GitHub didn't start right away (" + crErr(CR_MAKE, run.err, "start the run") + ") The hourly backup run on weekdays will make it." }
                   : { cls:"ok", text:"Sent to GitHub. The draft usually shows up in Next Meeting > Internal Only in 1 to 3 minutes." };
  cr.busy = false; crRender(); crSchedule();
}

/* ---------- drawing ---------- */
function crBtn(text, cls, fn, disabled, label){
  const b = crMk("button", cls || "ghost", text); b.type = "button"; b.disabled = !!disabled;
  if(label){ b.setAttribute("aria-label", label); b.title = label; }
  b.addEventListener("click", fn); return b;
}
function crRowEl(r){
  const li = crMk("li", "cr-row" + (r.ticked ? " on" : "")); li.id = "cr-" + r.id.replace(/[^A-Za-z0-9_-]/g, "_");
  const cb = crMk("input"); cb.type = "checkbox"; cb.checked = r.ticked; cb.id = li.id + "-cb";
  cb.setAttribute("aria-label", "Include: " + r.text);
  cb.addEventListener("change", () => crTick(r.id, cb.checked));
  const main = crMk("div", "cr-main");
  if(cr.editing === r.id){
    const inp = crMk("textarea", "cr-edit"); inp.value = r.text; inp.maxLength = CR.maxText; inp.rows = 2; inp.id = li.id + "-ed";
    inp.setAttribute("aria-label", "Wording for this line");
    const save = () => { const t = crClean(inp.value); if(t){ cr.picks.e[r.id] = t; crSavePicks(); } cr.editing = null; cr.focus = "#" + li.id + " .cr-editbtn"; crRender(); };
    inp.addEventListener("keydown", e => { if(e.key === "Enter" && !e.shiftKey){ e.preventDefault(); save(); } if(e.key === "Escape"){ cr.editing = null; crRender(); } });
    const acts = crMk("div", "cr-acts");
    acts.append(crBtn("Save", "", save), crBtn("Cancel", "ghost", () => { cr.editing = null; crRender(); }));
    main.append(inp, acts);
    cr.focus = cr.focus || "#" + inp.id;
  } else {
    const lab = crMk("label", "cr-text", r.text); lab.htmlFor = cb.id;
    const meta = crMk("span", "cr-meta", r.source + (cr.picks.e[r.id] ? " · reworded" : ""));
    main.append(lab, meta);
    if(r.repeat) main.append(crMk("span", "cr-rep", r.repeat));
  }
  const tools = crMk("div", "cr-tools");
  if(cr.editing !== r.id) tools.append(crBtn("Edit", "ghost cr-editbtn", () => { cr.editing = r.id; crRender(); }, false, "Edit the wording of this line"));
  if(r.own) tools.append(crBtn("Remove", "ghost", () => crRemoveOwn(r.own), false, "Remove your line"));
  li.append(cb, main, tools);
  return li;
}
function crGroup(title, rows, extra, noneText){
  const d = crMk("details", "cr-group"); d.open = true;
  const n = rows.filter(r => r.ticked).length;
  d.append(crMk("summary", null, title + " (" + n + " of " + rows.length + " ticked)"));
  if(extra) d.append(extra);
  if(!rows.length){ if(noneText !== "") d.append(crMk("p", "cr-none", noneText || "Nothing for this section in this window.")); }
  else { const ul = crMk("ul", "cr-list"); rows.forEach(r => ul.append(crRowEl(r))); d.append(ul); }
  return d;
}
function crRender(){
  const box = document.querySelector("#crBody"); if(!box) return;
  const st = document.querySelector("#crState"); if(st) st.textContent = cr.loading ? "Checking…" : "";
  const a = document.activeElement;
  if(box.contains(a) && a.matches("textarea, input[type=text]") && !cr.focus) return;
  box.textContent = "";
  if(!cr.mcp){ box.append(crMk("p", "lic-empty", "Open the hub in the Claude app or claude.ai to make the Clerk's report.")); return; }
  if(cr.err === "noview"){ box.append(crMk("p", "lic-empty", "GitHub hasn't written the report's list yet. It runs after the next portal sync, or hourly on weekdays.")); return; }
  if(cr.err && !cr.view){ box.append(crMk("p", "msg bad", cr.err === "unreadable" ? CR.viewFile + " couldn't be read." : "Couldn't read the report's list. " + crErr(CR_SERVER, cr.err, "read SharePoint"))); return; }
  if(!cr.view){ box.append(crMk("p", "lic-empty", "Loading the Clerk's report…")); return; }
  const v = cr.view;
  if(!v.meeting){ box.append(crMk("p", "lic-empty", v.note || "No regular Town Board meeting is coming up on the portal.")); return; }
  const lastName = v.since ? crDay(v.since.date).toLocaleDateString("en-US", { month:"long", day:"numeric" }) : "";
  const intro = crMk("p", "help");
  intro.textContent = "For the " + (v.meeting.title.split(" - ")[0] || "Regular Town Board Meeting") + " on " + crLong(v.meeting.date, true)
    + ". It covers " + crLong(v.window.start) + " through " + crLong(v.window.end) + (lastName ? ", since the " + lastName + " regular meeting" : "") + ". "
    + (v.last_report && v.last_report.name ? "Lines the " + lastName + " report already had start unticked." : "The last report wasn't found, so nothing is marked as already reported.");
  box.append(intro);
  const links = crMk("p", "help cr-links");
  if(v.last_report && /^https:\/\//.test(v.last_report.link || "")){ const l = crMk("a", null, "Open the " + lastName + " report ↗"); l.href = v.last_report.link; l.target = "_blank"; l.rel = "noopener"; links.append(l); }
  for(const d of v.drafts || []) if(/^https:\/\//.test(d.link || "")){ const l = crMk("a", null, "Open " + d.name + " ↗"); l.href = d.link; l.target = "_blank"; l.rel = "noopener"; links.append(" ", l); }
  if(links.childNodes.length) box.append(links);
  if(Array.isArray(v.problems) && v.problems.length) box.append(crMk("p", "msg warn", "Left out this time: " + v.problems.join("; ") + ". The next run tries again."));
  if(cr.msg){
    const m = crMk("p", "msg " + cr.msg.cls, cr.msg.text);
    if(cr.msg.link){ const l = crMk("a", null, " Open it ↗"); l.href = cr.msg.link; l.target = "_blank"; l.rel = "noopener"; m.append(l); }
    box.append(m);
  }
  const rows = crRowsNow();
  for(const title of CR.sections){
    const rs = rows.filter(r => r.section === title && !r.cal);
    box.append(crGroup(title, rs));
  }
  // the calendar checklist
  const calRows = cr.picks.skipCal ? [] : rows.filter(r => r.cal);
  const bar = crMk("div", "cr-calbar");
  bar.append(crMk("p", "help", "From your calendar, " + crLong(v.window.start) + " to " + crLong(crAddDays(v.meeting.date, CR.comingDays))
    + ". Tick the ones to include: past ones go under Meetings & Agendas, later ones under Coming Up."));
  const bb = crMk("div", "cr-acts");
  bb.append(crBtn("Tick all", "ghost", () => crCalAll(true), !cr.cal.length), crBtn(cr.picks.skipCal ? "Show the list" : "Skip all", "ghost", () => cr.picks.skipCal ? (cr.picks.skipCal = false, crSavePicks(), crRender()) : crCalAll(false), !cr.cal.length));
  bar.append(bb);
  if(cr.calErr) bar.append(crMk("p", "msg warn", "Your calendar couldn't be read. " + crErr(CR_SERVER, cr.calErr, "read your calendar")));
  else if(!cr.cal.length) bar.append(crMk("p", "cr-none", "No meetings or trainings on your calendar in that time."));
  else if(cr.picks.skipCal) bar.append(crMk("p", "cr-none", "Skipped: none of your calendar's " + cr.cal.length + " events go in."));
  const cg = crGroup("Your meetings and trainings", calRows, bar, "");
  box.append(cg);
  // the Clerk's own line
  const add = crMk("div", "cr-add");
  const sl = crMk("label", "ai-sr", "Section for your line"); sl.htmlFor = "crAddSec";
  const sel = crMk("select"); sel.id = "crAddSec";
  for(const s of CR.sections){ const o = crMk("option", null, s); o.value = s; o.selected = s === cr.addSec; sel.append(o); }
  sel.addEventListener("change", () => { cr.addSec = sel.value; });
  const il = crMk("label", "ai-sr", "Your line"); il.htmlFor = "crAddText";
  const inp = crMk("input"); inp.type = "text"; inp.id = "crAddText"; inp.maxLength = CR.maxText; inp.placeholder = "Add your own line, like a training you went to"; inp.value = cr.addText; inp.autocomplete = "off";
  inp.addEventListener("input", () => { cr.addText = inp.value; });
  inp.addEventListener("keydown", e => { if(e.key === "Enter"){ e.preventDefault(); crAdd(); } });
  add.append(sl, sel, il, inp, crBtn("Add", "ghost", crAdd, cr.busy, "Add your line to the report"));
  box.append(add);
  // the bar
  const n = rows.filter(r => r.ticked).length;
  const dock = crMk("div", "cr-dock");
  dock.append(crMk("span", "cr-count", n + " line" + (n === 1 ? "" : "s") + " ticked"));
  const acts = crMk("div", "cr-dacts");
  const sm = crBtn(cr.smoothing ? "Rewording…" : "Smooth the wording", "ghost", crSmooth, !n || !cr.sample || cr.smoothing || cr.busy,
                   cr.sample ? "Claude rewrites the ticked lines as plain sentences. Uses your Claude usage each time you press it." : "Asking Claude isn't available in this view");
  acts.append(sm);
  if(cr.undo) acts.append(crBtn("Undo wording", "ghost", crUndo));
  acts.append(crBtn(cr.busy ? "Sending…" : "Make the Word draft", "", crMake, !n || cr.busy || cr.smoothing, "Save the ticked lines as the Word draft in Next Meeting > Internal Only"));
  dock.append(acts);
  box.append(dock);
  if(cr.focus){ const f = document.querySelector(cr.focus); cr.focus = null; if(f) f.focus(); }
}

/* ---------- boot ---------- */
const crPanel = document.querySelector("#panel-agenda");
if(crPanel){
  const sec = crMk("section", "cr-box"); sec.id = "crBox"; sec.setAttribute("aria-labelledby", "crTitle");
  sec.innerHTML = "<div class=\"lic-head\"><h2 id=\"crTitle\">Clerk's report</h2><div class=\"lic-tools\"><span id=\"crState\" aria-live=\"polite\"></span>"
    + "<button class=\"ghost\" id=\"crRefresh\" type=\"button\">Refresh report</button>"
    + "<a id=\"crRuns\" target=\"_blank\" rel=\"noopener\">GitHub runs ↗</a></div></div>"
    + "<p class=\"help\">What happened since the last regular meeting, ready to check over. Untick what shouldn't go in, edit any line, add your own, then make the Word draft. Nothing is asked of Claude unless you press Smooth the wording.</p>"
    + "<div id=\"crBody\" aria-live=\"polite\"></div>";
  crPanel.append(sec);
  document.querySelector("#crRuns").href = CR.runsUrl;
  document.querySelector("#crRefresh").addEventListener("click", () => { cr.msg = null; crLoad(); });
  document.addEventListener("hubtab", e => { if(e.detail === "agenda" && cr.mcp && Date.now() - cr.loadedAt > 30000) crLoad(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden && !crPanel.hidden && cr.mcp && Date.now() - cr.loadedAt > 60000) crLoad(); });
  crRender();
  (async () => {
    const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
    cr.mcp = mcp; crRender();
    if(mcp) crLoad();
  })();
  (async () => {
    let sample = null; try{ sample = window.claude && window.claude.use ? await window.claude.use("sample") : null; }catch(e){ sample = null; }
    cr.sample = sample || null; crRender();
  })();
}

// exposed for automated tests only
window.__crTest = { crSimilar, crDates, crCalendar, crCalLine, crRows, crNote, crCleanLines, crSmoothPrompt, crLong, crShort, crAddDays, cr, CR };
}
