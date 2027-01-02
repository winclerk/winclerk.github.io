/* ======================================================= Incident reports, Dec 30, 2026
   Reports from Town employees, officials and Fire Department members, from the website form (Luke: "incident
   report form and log", for staff and volunteers). GitHub (incident_reports.py) keeps the log ("Incident Report
   Log.xlsx"), files each report with its photos and documents, emails the Clerk and writes incidents-view.json,
   which this section reads. Every button here saves a small note in "Hub notes"; GitHub does it on its next run
   (Make's "Portal sync" scenario starts it right away) and the result shows here in 1 to 3 minutes.
   Dec 31, 2026 (Luke): a report with a missing answer is logged anyway, so it shows here with a red "Something's
   missing" tag and what's missing (GitHub's problems column), instead of only being refused in an email.
   Folder (Records Archive library): Internal Only/Incident Reports. Rows are boxed all the way round, no
   one-sided borders (Luke, Dec 23). No Claude credits. */
{
const IR = {
  drive: "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq",   // Records Archive Documents
  folderName: "Incident Reports",
  folderKey: "wchIncidentsFolder",
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/incident_reports.yml",
  formUrl: "",                 // the winchesterwi.com page with the form, once it's made
  makeScenario: 6840394,
  slowMs: 120000, fastMs: 20000, forgetMs: 30 * 60000, showClosed: 40
};
const SERVER = "Microsoft 365", MAKE = "Make";
const PEND_KEY = "wchIncPending", VIEWK = "wchIncView";
const OPEN = ["New", "Reviewed"];

const $i = (s, el=document) => el.querySelector(s);
function mk(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const store = { get(k, d){ try{ const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; }catch(e){ return d; } },
                set(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} } };
const ir = { mcp:null, view:null, err:null, loading:false, loadedAt:0, msg:null, busy:false, open:{}, panel:{}, drafts:{},
             pending:store.get(PEND_KEY, {}), show:store.get(VIEWK, "open"), search:"", base:null, notesId:null, timer:null };
let panel = null;

function ctToday(now){ return new Intl.DateTimeFormat("en-CA", { timeZone:"America/Chicago", year:"numeric", month:"2-digit", day:"2-digit" }).format(now || new Date()); }
function shortDate(iso){
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || "")); if(!m) return String(iso || "");
  return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString([], { month:"short", day:"numeric", year: +m[1] === new Date().getFullYear() ? undefined : "numeric" });
}
function niceTime(t){ const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || "")); if(!m) return t || ""; const h = +m[1]; return ((h % 12) || 12) + ":" + m[2] + (h < 12 ? " AM" : " PM"); }

/* ---------- connector calls (the same ones records.js uses) ---------- */
async function call(server, tool, input){
  try{ return { result: await ir.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function errText(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
function texts(r){ const out = []; if(r && Array.isArray(r.content)) for(const b of r.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text); return out.join("\n"); }
function listing(text){
  const out = [], re = /^(.+?) \((file|folder), ([\d,]+) bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], size:+m[3].replace(/,/g, ""), drive:m[4], id:m[5] });
  return out;
}
async function readJson(id){
  let text = "", page = 1;
  for(let n = 0; n < 20; n++){
    const input = { uri:"file:///" + IR.drive + "/" + id }; if(page > 1) input.startPage = page;
    const r = await call(SERVER, "read_resource", input);
    if(r.err) return { err:r.err };
    let t = texts(r.result);
    const tail = t.slice(-600), m = tail.match(/\n?\[[^\[\]\n]*startPage=(\d+)[^\[\]\n]*\]\s*$/);
    if(m){ t = t.slice(0, t.length - tail.length + m.index); text += t + "\n"; page = +m[1]; continue; }
    const last = tail.match(/\n?\[[^\[\]\n]*last page[^\[\]\n]*\]\s*$/i);
    if(last) t = t.slice(0, t.length - tail.length + last.index);
    text += t; break;
  }
  try{ return { value:JSON.parse(text) }; }catch(e){ return { err:"unreadable" }; }
}
function searchList(r){
  let list = []; const p = r && r.payload;
  if(Array.isArray(p)) list = p; else if(p && Array.isArray(p.results)) list = p.results;
  if(!list.length){ try{ const j = JSON.parse(texts(r)); list = Array.isArray(j) ? j : (j && Array.isArray(j.results) ? j.results : []); }catch(e){} }
  return list.filter(o => o && typeof o.uri === "string");
}
async function baseFolder(fresh){
  let id = fresh ? null : store.get(IR.folderKey, null);
  if(id && /^[A-Z0-9]{34}$/.test(id)) return { id };
  let io = await call(SERVER, "read_resource", { uri:"file:///" + IR.drive + "/root" });
  if(!io.err){
    const internal = listing(texts(io.result)).find(f => f.kind === "folder" && f.name.toLowerCase() === "internal only");
    if(internal) io = await call(SERVER, "read_resource", { uri:"file:///" + IR.drive + "/" + internal.id });
    const hit = internal && !io.err && listing(texts(io.result)).find(f => f.kind === "folder" && f.name.toLowerCase() === IR.folderName.toLowerCase());
    if(hit){ store.set(IR.folderKey, hit.id); return { id:hit.id }; }
  }
  const r = await call(SERVER, "sharepoint_folder_search", { name:IR.folderName, limit:20 });
  if(r.err) return { err:io.err || r.err };
  const hits = searchList(r.result).filter(o => String(o.name || "").toLowerCase() === IR.folderName.toLowerCase() && o.uri.startsWith("file:///" + IR.drive + "/"));
  const one = hits.find(o => /Internal(%20| )Only\/Incident(%20| )Reports\/?$/i.test(String(o.webUrl || ""))) || hits[0];
  const m = one && /\/([A-Z0-9]{34})$/.exec(one.uri);
  if(!m) return { err:"no-folder" };
  store.set(IR.folderKey, m[1]);
  return { id:m[1] };
}

/* ---------- loading ---------- */
async function load(){
  if(!ir.mcp || ir.loading) return;
  ir.loading = true; render();
  try{
    let ls = null;
    for(let attempt = 0; attempt < 2; attempt++){
      const b = await baseFolder(attempt > 0);
      if(b.err){ ir.err = b.err; return; }
      ls = await call(SERVER, "read_resource", { uri:"file:///" + IR.drive + "/" + b.id });
      if(!ls.err){ ir.base = b.id; break; }
      if(attempt === 0){ store.set(IR.folderKey, null); continue; }
      ir.err = ls.err; return;
    }
    const files = listing(texts(ls.result));
    const find = (n, k) => files.find(f => f.name === n && f.kind === k);
    ir.notesId = (find("Hub notes", "folder") || {}).id || null;
    const v = find("incidents-view.json", "file");
    if(!v || !ir.notesId){ ir.err = "not-yet"; return; }
    const got = await readJson(v.id);
    if(got.err){ ir.err = got.err; return; }
    ir.view = got.value || { reports:[] };
    ir.err = null; ir.loadedAt = Date.now();
    settle();
  } finally {
    ir.loading = false; render(); schedule(); count();
  }
}
function settle(){
  const results = (ir.view && ir.view.results) || [], done = [];
  for(const [file, p] of Object.entries(ir.pending)){
    const r = results.find(x => x && x.note === file);
    if(r){ done.push({ p, r }); delete ir.pending[file]; }
    else if(Date.now() - p.at > IR.forgetMs) delete ir.pending[file];
  }
  store.set(PEND_KEY, ir.pending);
  if(done.length) ir.msg = { cls:"ok", text:done.map(d => d.p.id + ": " + String(d.r.result || "")).join(" · ") };
}
function schedule(){
  clearTimeout(ir.timer);
  ir.timer = setTimeout(() => { const pn = $i("#panel-incidents"); if(!document.hidden && pn && !pn.hidden) load(); else schedule(); },
                        Object.keys(ir.pending).length ? IR.fastMs : IR.slowMs);
}
function rows(){ return (ir.view && ir.view.reports) || []; }
function newRows(){ return rows().filter(r => r.status === "New"); }
function count(){
  window.wchIncidentsCount = newRows().length;
  window.dispatchEvent(new CustomEvent("wch-incidents-count", { detail:{ n:window.wchIncidentsCount } }));
}
function pendingFor(id){ return Object.values(ir.pending).some(p => p.id === id); }
/* where a report stands: new reports are due a look within 2 business days of arriving (GitHub works out the date) */
function standing(r, todayIso){
  const today = todayIso || ctToday(), hurt = !!r.injured_who;
  if(r.status !== "New") return { level:"teal", tag:r.status, hurt };
  const by = r.review_by || "";
  if(by && by < today) return { level:"red", tag:"Review was due " + shortDate(by), hurt, by };
  if(hurt) return { level:"amber", tag:"Someone was hurt", hurt, by };
  return { level:"amber", tag:by ? "Review by " + shortDate(by) : "New", hurt, by };
}

/* ---------- notes to GitHub ---------- */
async function saveNote(kind, id, body, label){
  if(ir.busy || !ir.notesId) return false;
  ir.busy = true; ir.msg = null; render();
  const stamp = Date.now(), file = "note-" + id + "-" + stamp + ".json";
  const note = Object.assign({ kind, report_id:id }, body, { from:"Clerk Hub", requested:new Date(stamp).toISOString(),
               _help:"Saved by the Clerk Hub's Incident reports section. incident_reports.py (GitHub) does this on its next run and files the note in Processed." });
  const up = await call(SERVER, "sharepoint_upload_file", { driveId:IR.drive, parentItemId:ir.notesId, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){ ir.busy = false; ir.msg = { cls:"bad", text:"Nothing changed. " + errText(SERVER, up.err, "save to SharePoint") }; render(); return false; }
  ir.pending[file] = { at:stamp, kind, id, label };
  store.set(PEND_KEY, ir.pending);
  const run = await call(MAKE, "scenario_run", { scenarioId:IR.makeScenario });
  ir.msg = run.err ? { cls:"warn", text:"Saved. GitHub didn't start right away (" + errText(MAKE, run.err, "start the run") + ") Its next run, within the hour on weekdays, will do it." }
                   : { cls:"ok", text:"Sent to GitHub. It usually takes 1 to 3 minutes." };
  ir.busy = false; render(); schedule();
  return true;
}

/* ---------- drawing ---------- */
function btn(text, cls, fn, disabled){ const b = mk("button", cls || "", text); b.type = "button"; b.disabled = !!disabled; if(fn) b.addEventListener("click", fn); return b; }
function field(label, ctl, optional){
  const w = mk("label", "rr-f"); const t = mk("span", "rr-l", label); if(optional) t.append(mk("span", "rr-opt", " (optional)"));
  w.append(t, ctl); return w;
}
function render(){
  if(!panel) return;
  const st = $i("#irState"), body = $i("#irBody");
  st.textContent = ir.loading ? "Loading…" : ir.loadedAt ? "Checked " + new Date(ir.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) : "";
  const logA = $i("#irLog"); if(logA){ logA.hidden = !(ir.view && ir.view.log_link); if(ir.view && ir.view.log_link) logA.href = ir.view.log_link; }
  const a = document.activeElement, keep = a && body.contains(a) && a.dataset && a.dataset.k ? a.dataset.k : null;
  body.replaceChildren();
  if(ir.msg){ const m = mk("p", "msg " + ir.msg.cls, ir.msg.text); m.setAttribute("role", "status"); body.append(m); }
  if(!ir.mcp){ body.append(mk("p", "help", "Open the hub in the Claude app or claude.ai to see incident reports.")); return; }
  if(ir.err){
    body.append(mk("p", "help", ir.err === "no-folder" || ir.err === "not-yet"
      ? "The incident report job hasn't run yet. It starts once its GitHub pull request is merged, then sets up Internal Only › Incident Reports and lists reports here."
      : errText(SERVER, ir.err, "read SharePoint")));
    return;
  }
  if(!ir.view){ body.append(mk("p", "help", "Loading incident reports…")); return; }

  const today = ctToday(), all = rows();
  const open = all.filter(r => OPEN.includes(r.status)).sort((x, y) => (x.status === "New" ? 0 : 1) - (y.status === "New" ? 0 : 1) || String(y.received).localeCompare(String(x.received)));
  const closed = all.filter(r => !OPEN.includes(r.status));
  const nNew = open.filter(r => r.status === "New").length, late = open.filter(r => standing(r, today).level === "red").length;
  body.append(mk("p", "rr-sum", open.length
    ? nNew + " new" + (late ? " (" + late + " past the 2-day review)" : "") + ", " + (open.length - nNew) + " reviewed and still open."
    : "No open reports."));
  const sw = mk("div", "rr-views"); sw.setAttribute("role", "group"); sw.setAttribute("aria-label", "Show");
  for(const [k, label] of [["open", "Open (" + open.length + ")"], ["closed", "Closed (" + closed.length + ")"], ["results", "What GitHub did"]]){
    const b = btn(label, "ghost", () => { ir.show = k; store.set(VIEWK, k); render(); }); b.setAttribute("aria-pressed", String(ir.show === k)); sw.append(b);
  }
  body.append(sw);
  const pend = Object.keys(ir.pending).length;
  if(pend) body.append(mk("p", "help", (pend === 1 ? "1 change" : pend + " changes") + " being done on GitHub now…"));

  if(ir.show === "results"){ body.append(resultsList()); restore(keep); return; }
  let list = ir.show === "closed" ? closed : open;
  if(ir.show === "closed"){
    const q = mk("input"); q.type = "search"; q.value = ir.search; q.placeholder = "Name, report number, place or what happened"; q.dataset.k = "search";
    q.addEventListener("input", () => { ir.search = q.value; render(); });
    body.append(field("Search closed reports", q));
    const words = ir.search.trim().toLowerCase().split(/\s+/).filter(Boolean);
    list = closed.filter(r => { const hay = [r.report_id, r.reporter_name, r.location, r.incident_types, r.description, r.claim_number, r.problems].join(" ").toLowerCase(); return words.every(w => hay.includes(w)); })
      .sort((x, y) => String(y.closed || y.received).localeCompare(String(x.closed || x.received)));
  }
  if(!list.length){ body.append(mk("p", "help", ir.show === "closed" ? (ir.search ? "No closed report matches." : "No closed reports yet.") : "Nothing open. New reports from the form show up here after GitHub's next run.")); restore(keep); return; }
  const ul = mk("ul", "rr-list");
  for(const r of list.slice(0, ir.show === "closed" ? IR.showClosed : 300)) ul.append(row(r, standing(r, today)));
  body.append(ul);
  restore(keep);
}
function restore(k){ if(!k) return; const e = panel.querySelector("[data-k=\"" + k + "\"]"); if(e){ e.focus({ preventScroll:true }); if(e.setSelectionRange && /text|search/.test(e.type)) try{ e.setSelectionRange(e.value.length, e.value.length); }catch(x){} } }

function row(r, s){
  const open = !!ir.open[r.report_id], busyHere = pendingFor(r.report_id);
  const li = mk("li", "rr-row" + (open ? " open" : "") + (r.status === "New" ? " lv-" + s.level : ""));
  const head = btn("", "rr-head ghost", () => { ir.open[r.report_id] = !open; if(open) delete ir.panel[r.report_id]; render();
    const h = panel.querySelector("[data-id=\"" + r.report_id + "\"]"); if(h) h.focus({ preventScroll:true }); });
  head.setAttribute("aria-expanded", String(open)); head.dataset.id = r.report_id;
  const line = mk("span", "rr-name"); line.append(r.reporter_name || "No name", mk("span", "rr-id", " · " + r.report_id));
  head.append(line, mk("span", "rr-meta", (r.incident_types || "Incident") + " · " + shortDate(r.incident_date) + (r.location ? " · " + r.location : "")),
              mk("span", "rr-meta", (r.reporter_role || "") + " · received " + shortDate(r.received)));
  li.append(head);
  const side = mk("div", "rr-side");
  side.append(mk("span", "rr-tag" + (r.status === "New" ? " lv-" + s.level : ""), s.tag));
  if(s.hurt && s.tag !== "Someone was hurt") side.append(mk("span", "rr-tag lv-amber", "Someone was hurt"));
  if(r.problems) side.append(mk("span", "rr-tag lv-red", "Something's missing"));
  if(r.missing_files) side.append(mk("span", "rr-tag lv-red", "Files missing"));
  if(busyHere) side.append(mk("span", "rr-tag", "Working…"));
  li.append(side);
  if(r.problems && r.status === "New" && !open) li.append(mk("p", "msg warn rr-why", "Something's missing: " + r.problems + ". It's logged anyway; you may want to ask " + (r.reporter_name || "the person who reported it") + "."));
  if(!open) return li;
  const box = mk("div", "rr-box");
  box.append(details(r));
  if(r.folder_link){ const a = mk("a", "", "Open its folder (report PDF and files) ↗"); a.href = r.folder_link; a.target = "_blank"; a.rel = "noopener"; box.append(a); }
  const mode = ir.panel[r.report_id] || null;
  if(!mode){
    const acts = mk("div", "rr-acts");
    if(r.status === "New") acts.append(btn("Mark reviewed", "", () => openPanel(r, "reviewed"), ir.busy || busyHere));
    if(OPEN.includes(r.status)) acts.append(btn("Close", r.status === "New" ? "ghost" : "", () => openPanel(r, "closed"), ir.busy || busyHere));
    if(r.status === "Closed") acts.append(btn("Reopen", "ghost", () => openPanel(r, "reopen"), ir.busy || busyHere));
    acts.append(btn("Add a note", "ghost", () => openPanel(r, "note"), ir.busy || busyHere));
    box.append(acts);
  } else box.append(actionPanel(r, mode));
  li.append(box);
  return li;
}
function details(r){
  const dl = mk("dl", "rr-dl");
  const add = (k, v) => { if(!v) return; dl.append(mk("dt", "", k), mk("dd", "", v)); };
  add("Something's missing", r.problems);
  add("Reported by", [r.reporter_name, r.reporter_role].filter(Boolean).join(", "));
  add("Phone", r.reporter_phone); add("Email", r.reporter_email); add("Told", r.told);
  add("When", shortDate(r.incident_date) + (r.incident_time ? " at " + niceTime(r.incident_time) : ""));
  add("Where", r.location); add("Kind", r.incident_types); add("What happened", r.description);
  add("Who was hurt", r.injured_who === "Me" ? "The person reporting" : [r.injured_who, r.injured_name].filter(Boolean).join(": "));
  add("Injury", r.injury); add("Treatment", r.treatment); add("Missed work", r.work_missed);
  add("Damage", r.damage); add("Vehicle or unit", r.vehicle_unit); add("Owner", r.property_owner);
  add("Police called", r.police_called ? r.police_called + (r.police_report ? " (" + r.police_report + ")" : "") : "");
  add("Witnesses", r.witnesses); add("Done since", r.actions_taken);
  add("Files", r.files ? r.files.split("; ").join("\n") : "None");
  add("Didn't arrive", r.missing_files);
  add("Signed", r.signed_name ? r.signed_name + " (" + String(r.signed_how || "").toLowerCase() + ")" : "");
  add("Reviewed", r.reviewed); add("Closed", r.closed); add("Insurance claim", r.claim_number); add("Notes", r.notes);
  return dl;
}
function openPanel(r, mode){ ir.panel[r.report_id] = mode; ir.drafts[r.report_id] = ir.drafts[r.report_id] || {}; render();
  const f = panel.querySelector("[data-k=\"note-" + r.report_id + "\"]"); if(f) f.focus(); }
function closePanel(r){ delete ir.panel[r.report_id]; delete ir.drafts[r.report_id]; render(); }
function actionPanel(r, mode){
  const d = ir.drafts[r.report_id], box = mk("div", "rr-act");
  const title = { reviewed:"Mark it reviewed", closed:"Close the report", reopen:"Reopen the report", note:"Add a note" }[mode];
  box.append(mk("h3", "rr-h", title));
  if(mode === "closed" || mode === "note"){
    const c = mk("input"); c.type = "text"; c.maxLength = 60; c.value = d.claim || r.claim_number || ""; c.dataset.k = "claim-" + r.report_id;
    c.addEventListener("input", () => { d.claim = c.value; });
    box.append(field("Insurance claim number", c, true));
  }
  const t = mk("textarea"); t.rows = 3; t.maxLength = 1000; t.value = d.note || ""; t.dataset.k = "note-" + r.report_id;
  t.addEventListener("input", () => { d.note = t.value; });
  box.append(field(mode === "closed" ? "What was done" : "Note", t, mode !== "note"));
  const acts = mk("div", "rr-acts");
  acts.append(btn({ reviewed:"Mark reviewed", closed:"Close it", reopen:"Reopen it", note:"Save the note" }[mode], "", async () => {
    if(mode === "note" && !(d.note || "").trim() && !(d.claim || "").trim()){ ir.msg = { cls:"bad", text:"Type a note or a claim number first." }; render(); return; }
    const body = { note:(d.note || "").trim() }; if(d.claim) body.claim_number = d.claim.trim();
    if(await saveNote(mode, r.report_id, body, title)) closePanel(r);
  }, ir.busy), btn("Cancel", "ghost", () => closePanel(r)));
  box.append(acts);
  return box;
}
function resultsList(){
  const list = (ir.view.results || []).slice(0, 30);
  if(!list.length) return mk("p", "help", "Nothing yet.");
  const ul = mk("ul", "rr-list");
  for(const x of list){
    const li = mk("li", "rr-row rr-res"), p = mk("p", "rr-filed");
    const ok = !/^(No such|Unknown|Nothing)/.test(String(x.result || ""));
    p.append(mk("span", "rr-name", x.report_id || ""), mk("span", "rr-meta", String(x.result || "") + (x.at ? " · " + x.at : "")));
    li.append(p, mk("span", "rr-tag" + (ok ? "" : " lv-red"), ok ? "Done" : "Not done"));
    ul.append(li);
  }
  return ul;
}

/* ---------- the Incident reports tab ---------- */
const tabs = $i(".tabs"), wrapEl = $i("main .wrap");
if(tabs && !$i("#panel-incidents")){
  const tab = mk("button", "tab", "Incident reports"); tab.type = "button"; tab.setAttribute("role", "tab"); tab.id = "tab-incidents"; tab.dataset.tab = "incidents";
  tab.setAttribute("aria-controls", "panel-incidents"); tab.setAttribute("aria-selected", "false"); tab.tabIndex = -1;
  tabs.append(tab);
  panel = mk("div", "tabpanel"); panel.id = "panel-incidents"; panel.setAttribute("role", "tabpanel"); panel.setAttribute("aria-labelledby", "tab-incidents"); panel.tabIndex = -1; panel.hidden = true;
  panel.innerHTML = "<div class=\"lic-head\"><h2>Incident reports</h2><div class=\"lic-tools\"><span id=\"irState\" aria-live=\"polite\"></span>"
    + "<button class=\"ghost\" id=\"irRefresh\" type=\"button\">Refresh</button>"
    + "<a id=\"irLog\" target=\"_blank\" rel=\"noopener\" hidden>Log ↗</a>"
    + "<a id=\"irForm\" target=\"_blank\" rel=\"noopener\" hidden>Form ↗</a>"
    + "<a id=\"irRuns\" target=\"_blank\" rel=\"noopener\">GitHub runs ↗</a></div></div>"
    + "<p class=\"help\">Reports from staff, officials and the Fire Department. Open one to mark it reviewed, close it with an insurance claim number, or add a note. GitHub keeps the log and files each report with its photos and documents.</p>"
    + "<div id=\"irBody\" aria-live=\"polite\"></div>";
  const panels = document.querySelectorAll(".tabpanel"); const last = panels[panels.length - 1];
  (last && last.parentNode ? last.parentNode : wrapEl).insertBefore(panel, last ? last.nextSibling : null);
  $i("#irRuns").href = IR.runsUrl;
  if(IR.formUrl){ const f = $i("#irForm"); f.href = IR.formUrl; f.hidden = false; }
  $i("#irRefresh").addEventListener("click", () => { ir.msg = null; load(); });
  tab.addEventListener("click", () => { if(typeof selectTab === "function") selectTab("incidents"); });
  document.addEventListener("hubtab", e => { if(e.detail === "incidents" && ir.mcp && Date.now() - ir.loadedAt > 30000) load(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden && !panel.hidden && ir.mcp && Date.now() - ir.loadedAt > 60000) load(); });
  render();
  (async () => {
    const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
    ir.mcp = mcp; render();
    if(mcp) load();
  })();
}

// exposed for automated tests (and the Home dashboard)
window.__irTest = { ir, IR, render, load, standing, rows, newRows, ctToday, listing };
}
