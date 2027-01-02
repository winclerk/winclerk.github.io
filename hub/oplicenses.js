{
/* ======================================================= Licenses tab: Operator's licenses
   Shows the Operators sheet of License Register.xlsx (Records Archive > Permits > 2026 and Newer),
   which licenses.py on GitHub keeps. The hub never edits the register. Each button saves a small note,
   request-<application>-<time>.json, in 2026 and Newer > License Applications > Requests, then asks
   Make to run the "Portal sync" scenario (6840394). That starts sync.yml, and licenses.yml starts
   alongside it (workflow_run, requested). licenses.py applies the note, issues the license once it is
   paid and the Social Security number and background check are recorded, saves it for printing (it
   isn't emailed: Make posts "ready" to the Licenses chat in Teams), and files the note in
   Requests/Processed with its result ("done: ...", "not changed: ...", "refused: ...").
   Notes: mark-paid (payment_type Cash / Check / QuickBooks, payment_date, check_number),
          check-done (check ssn_received or background_check, date, initials),
          after it's issued: contacted (method, date), ready-email, handed-over (method, date).
          paper-application (fields, received, scan): a paper form typed in with "Paper application".
          It has no signature or certification: the applicant signed the paper, and its scan
          (paper-<application>-<time>.pdf/.jpg/.png, saved beside the note) is kept as the application.
   The folders and the register are made by the first licenses.py run; until then this section says so.
   The Licenses tab's badge adds the count here (event "wch-lic-count" with type "operator", read by licenses.js and licswitch.js). */
const M365 = "Microsoft 365", MAKE = "Make";
const OPL = {
  drive: "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67",   // Records Archive > Permits
  folder: "01UVO6XCVLY4R3PXUMV5GLY374QI4OB437",     // 2026 and Newer
  registerName: "License Register.xlsx",            // in 2026 and Newer (made by the first licenses.py run)
  appsName: "License Applications", requestsName: "Requests", processedName: "Processed",
  sheet: "Operators",                               // sheet in License Register.xlsx (license_types.py "sheet")
  checks: [["ssn_received", "Social Security number received"], ["background_check", "Background check"]],   // license_types.py "checks" for operator
  contactMethods: ["Phone", "Email", "Text", "In person"],   // license_types.py "contact_methods"
  handoverMethods: ["Picked up", "Mailed"],                  // license_types.py "handover_methods"
  registerUrl: "https://townofwinchester54557.sharepoint.com/sites/RecordsArchive/Permits/2026%20and%20Newer/License%20Register.xlsx",
  makeScenario: 6840394,                            // "Portal sync - hourly at :45"
  tz: "America/Chicago",
  slowRefreshMs: 120000, fastRefreshMs: 15000,
  giveUpMs: 6 * 60000,           // after this, look in Processed for why nothing changed
  forgetMs: 3 * 3600000,         // a pending note this old is dropped
  recentDays: 60,                // issued this many days ago or less shows under Recently issued
  scanMaxBytes: 3145728,         // largest attachment, 3 MB (Luke, Dec 28 2026); over 1 MB it goes up in pieces
  paperMaxAgeDays: 366,          // licenses.py refuses a received date older than this (a typo)
  operatorsUrl: "https://townofwinchester54557.sharepoint.com/sites/RecordsArchive/Permits/2026%20and%20Newer/License%20Applications/Operators",
  ccapUrl: "https://wcca.wicourts.gov/",           // Wisconsin Circuit Court Access (CCAP). Opening it is required before the background check form unlocks.
  // What the background check is for, from Wis. Stat. 125.04(5), 125.17(6), 125.12(1)(b) and 111.335(3) (read Dec 19 2026).
  statute: [
    ["At least 18.", "Operator's licenses may be issued only to applicants who have attained the age of 18.", "125.04(5)(d)2."],
    ["Responsible Beverage Server training.", "Completed a Responsible Beverage Server course, unless they are renewing an operator's license, or in the past 2 years held a Class A, B or C license or permit or a manager's or operator's license, or completed the course.", "125.17(6)(a)"],
    ["No arrest or conviction record that counts.", "The statute says the applicant must not have an arrest or conviction record, subject to Wisconsin's Fair Employment Law (Ch. 111: ss. 111.321, 111.322 and 111.335).", "125.04(5)(a)1."],
    ["Not a habitual law offender, and no felony conviction unless pardoned.", "Also subject to the Fair Employment Law.", "125.04(5)(b)"],
    ["Fair Employment Law test.", "A conviction is a reason to deny only when its circumstances \u201csubstantially relate to the circumstances of the particular job or licensed activity.\u201d", "111.335(3)(a)1."],
    ["Selling to underage persons.", "One violation of s. 125.07(1)(a) can't be counted unless there was another within the year before it.", "125.12(1)(b)"],
  ],
};
const PENDING_KEY = "wchOplPending", IDS_KEY = "wchOplIds";
const ID_RE = /^OPR-(?:\d{6}-(?:\d{2,3}|[A-Z]{2})|\d{8}-(?:\d{2,3}|[A-Z0-9]{4}))$/;  // OPR-261227-07, or the older OPR-261218-KM and OPR-20261217-QDK8
const PAY = [["Cash", "Cash"], ["Check", "Check"], ["QuickBooks", "QuickBooks (online)"]];

const $ = (s, root=document) => root.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const low = v => String(v || "").trim().toLowerCase();
function https(u){ return /^https:\/\/[^\s"<>]+$/.test(String(u || "").trim()) ? String(u).trim() : ""; }
function todayISO(d){ return new Intl.DateTimeFormat("en-CA", { timeZone:OPL.tz, year:"numeric", month:"2-digit", day:"2-digit" }).format(d || new Date()); }
function parseDate(v){
  const t = String(v || "").replace(/^'/, "").trim(); if(!t) return null;
  let m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?/.exec(t);
  if(m) return new Date(+m[1], +m[2]-1, +m[3], +(m[4]||0), +(m[5]||0));
  m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP]M)?)?/i.exec(t);
  if(m){ let h = +(m[4]||0); if(m[6]) h = h % 12 + (/p/i.test(m[6]) ? 12 : 0); return new Date(+m[3], +m[1]-1, +m[2], h, +(m[5]||0)); }
  if(/^\d{5}(\.\d+)?$/.test(t)){ const d = new Date(Date.UTC(1899, 11, 30) + parseFloat(t) * 86400000); return new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()); }
  return null;
}
function dayText(v){ const d = parseDate(v); return d ? d.toLocaleDateString([], { month:"short", day:"numeric", year:"numeric" }) : String(v || "").replace(/^'/, ""); }
function money(v){ const n = parseFloat(String(v || "").replace(/[$,']/g, "")); return isFinite(n) ? "$" + n.toFixed(2) : ""; }
const plain = v => String(v || "").replace(/^'/, "").trim();
function period(r){ const y = parseInt(plain(r.license_year), 10); return y > 2000 ? (y - 1) + "-" + String(y).slice(2) : ""; }

const st = { mcp:null, rows:null, ids:loadJSON(IDS_KEY), err:null, setup:false, loadedAt:0, loading:false, timer:null,
             pending:loadJSON(PENDING_KEY), open:{}, forms:{}, msgs:{}, confirm:{}, recentOpen:false, ccap:{} };
function loadJSON(k){ try{ const v = JSON.parse(localStorage.getItem(k) || "{}"); return v && typeof v === "object" ? v : {}; }catch(e){ return {}; } }
function saveJSON(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

/* ---------- reading ---------- */
function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out.join("\n");
}
/* A folder listing reads "<name> (folder, 12 bytes) file:///<drive>/<id>" for each item. */
function listing(text){
  const out = [], re = /(.+?) \((file|folder), [\d,]+ bytes\) (file:\/\/\/[A-Za-z0-9!_-]+\/([A-Z0-9]{34}))/g; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], uri:m[3], id:m[4] });
  return out;
}
/* read_resource gives each sheet as "## Sheet: <name> — ..." then tab-separated rows. A cell with a
   line break continues on the next line, so a row starts only on a line that begins with an application number. */
function sheetRows(text, name){
  const parts = String(text || "").split(/^## Sheet: /m).slice(1);
  for(const part of parts){
    const nl = part.indexOf("\n");
    if(part.slice(0, nl).replace(/\s+—.*$/, "").trim() !== name) continue;
    const lines = part.slice(nl + 1).split("\n");
    const end = lines.findIndex(l => /^(Formulas\b|\[(Sheets|truncated)|## )/.test(l));
    const body = end >= 0 ? lines.slice(0, end) : lines;
    while(body.length && !body[0].trim()) body.shift();
    if(!body.length) return null;
    const H = body[0].split("\t").map(h => h.trim());
    if(!H.includes("application_id")) return null;
    const rows = [];
    for(const line of body.slice(1)){
      if(/^\[\d+ empty rows?\]$/.test(line.trim())) continue;
      if(/^OPR-[A-Za-z0-9-]+\t/.test(line)) rows.push(line.split("\t"));
      else if(rows.length && line !== ""){ const r = rows[rows.length-1]; const bits = line.split("\t"); r[r.length-1] += "\n" + bits[0]; r.push(...bits.slice(1)); }
    }
    return rows.map(c => { const o = {}; H.forEach((h, i) => o[h] = (c[i] || "").trim()); return o; }).filter(r => ID_RE.test(r.application_id));
  }
  return null;
}

async function call(server, tool, input){
  try{ return { result: await st.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function errText(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "blocked_by_policy") return "Your organization's settings block this.";
  if(code === "tool_error") return server + " refused the request.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
async function list(id){
  const r = await call(M365, "read_resource", { uri:"file:///" + OPL.drive + "/" + id });
  return r.err ? { err:r.err } : { items:listing(textsOf(r.result)) };
}
/* Finds the register and the Requests folders by name (they're made by the first license run). */
async function findIds(){
  const top = await list(OPL.folder); if(top.err) return top.err;
  const reg = top.items.find(i => i.kind === "file" && i.name === OPL.registerName);
  const apps = top.items.find(i => i.kind === "folder" && i.name === OPL.appsName);
  const ids = {};
  if(reg) ids.register = reg.id;
  if(apps){
    const a = await list(apps.id); if(a.err) return a.err;
    const rq = a.items.find(i => i.kind === "folder" && i.name === OPL.requestsName);
    if(rq){
      ids.requests = rq.id;
      const b = await list(rq.id); if(b.err) return b.err;
      const pr = b.items.find(i => i.kind === "folder" && i.name === OPL.processedName);
      if(pr) ids.processed = pr.id;
    }
  }
  st.ids = ids; saveJSON(IDS_KEY, ids);
  return null;
}
const ready = () => !!(st.ids.register && st.ids.requests && st.ids.processed);

async function load(){
  if(!st.mcp || st.loading) return;
  st.loading = true; const btn = $("#oplRefresh"); if(btn){ btn.disabled = true; btn.textContent = "Refreshing…"; }
  try{
    let e = null;
    if(!ready()) e = await findIds();
    if(e){ st.err = e; }
    else if(!ready()){ st.setup = true; st.err = null; st.rows = null; }
    else {
      st.setup = false;
      let r = await call(M365, "read_resource", { uri:"file:///" + OPL.drive + "/" + st.ids.register });
      if(r.err && r.err === "tool_error"){ e = await findIds(); if(!e && ready()) r = await call(M365, "read_resource", { uri:"file:///" + OPL.drive + "/" + st.ids.register }); }
      if(r.err){ st.err = r.err; }
      else {
        const rows = sheetRows(textsOf(r.result), OPL.sheet);
        if(!rows){ st.err = "format"; }
        else { st.err = null; st.rows = rows; st.loadedAt = Date.now(); await settle(); }
      }
    }
  } finally {
    st.loading = false; if(btn){ btn.disabled = false; btn.textContent = "Refresh"; }
    render(); schedule();
  }
}
function schedule(){
  clearTimeout(st.timer);
  const busy = Object.values(st.pending).some(p => !p.result);
  st.timer = setTimeout(() => { if(!document.hidden) load(); else schedule(); }, busy ? OPL.fastRefreshMs : OPL.slowRefreshMs);
}

/* A pending note is finished when the row shows its change; if nothing changes for a while, read its result in Processed. */
function applied(p, r){
  if(!r) return false;
  if(p.kind === "mark-paid") return low(r.payment_status) === "paid";
  if(p.kind === "check-done") return !!plain(r[p.check]);
  if(p.kind === "resend") return !!plain(r.license_sent) && plain(r.license_sent) !== p.sentBefore;
  if(p.kind === "contacted") return plain(r.contacted).split("; ").includes(p.entry);
  if(p.kind === "ready-email") return !!plain(r.ready_email_sent) && plain(r.ready_email_sent) !== "Queued" && plain(r.ready_email_sent) !== p.sentBefore;
  if(p.kind === "handed-over") return !!plain(r.handed_over);
  if(p.kind === "paper-application") return true;    // the row is there
  return false;
}
async function settle(){
  const now = Date.now();
  let processed = null;
  for(const [key, p] of Object.entries(st.pending)){
    if(now - p.at > OPL.forgetMs){ delete st.pending[key]; continue; }
    const r = st.rows.find(x => x.application_id === p.id);
    if(!p.result && applied(p, r)) p.result = "done";
    if(p.result && p.result.startsWith("done") && !p.doneAt){ p.doneAt = now; delete st.msgs[p.id]; delete st.msgs["re-" + p.id]; }
    if(!p.result && now - p.at > OPL.giveUpMs && !p.checked){
      p.checked = true;
      if(processed == null){ const ls = await list(st.ids.processed); processed = ls.err ? [] : ls.items; }
      const f = processed.find(i => i.name === p.file);
      if(f){
        const fr = await call(M365, "read_resource", { uri:f.uri });
        let note = null; try{ note = JSON.parse(textsOf(fr.result)); }catch(e){}
        p.result = note && typeof note.result === "string" ? note.result : "filed without a result";
      } else p.late = true;
    }
    if(p.doneAt && now - p.doneAt > 10 * 60000) delete st.pending[key];
  }
  saveJSON(PENDING_KEY, st.pending);
}

/* ---------- saving a note ---------- */
async function startRun(){
  const r = await call(MAKE, "scenario_run", { scenarioId:OPL.makeScenario });
  return r.err ? { ok:false, why:errText(MAKE, r.err, "start the license run") } : { ok:true };
}
async function sendNote(kind, r, data){
  const id = r.application_id, stamp = Date.now(), file = "request-" + id + "-" + stamp + ".json";
  const note = Object.assign({ kind, application_id:id }, data, { from:"Clerk Hub", requested:new Date(stamp).toISOString(),
    _help:"Saved by the Clerk Hub's Licenses tab. licenses.py applies it on its next run and files it in Processed." });
  let up = {};
  for(let t = 0; t < 2; t++){   // Microsoft 365 sometimes refuses one save; the second try usually goes through (Dec 28 2026)
    up = await call(M365, "sharepoint_upload_file", { driveId:OPL.drive, parentItemId:st.ids.requests, filename:file,
                                                      conflictBehavior: t ? "replace" : "fail", content:JSON.stringify(note, null, 1) });
    if(!up.err) break;
  }
  if(up.err) return { ok:false, why:"Nothing was saved. " + errText(M365, up.err, "save to SharePoint") };
  const p = { id, kind, file, at:stamp };
  if(kind === "check-done") p.check = data.check;
  if(kind === "resend") p.sentBefore = plain(r.license_sent);
  if(kind === "contacted") p.entry = data.method + " " + data.date;
  if(kind === "ready-email") p.sentBefore = plain(r.ready_email_sent);
  st.pending[pkey(id, kind, data.check)] = p; saveJSON(PENDING_KEY, st.pending);
  const run = await startRun();
  if(!run.ok){ p.runNote = "Saved, but the run didn't start: " + run.why + " The hourly portal sync (at :45) will pick it up."; saveJSON(PENDING_KEY, st.pending); }
  return { ok:true };
}

/* ---------- what needs the clerk ---------- */
const closed = r => ["void", "denied", "withdrawn"].includes(low(r.status));
const issued = r => low(r.status) === "issued";
const paid = r => low(r.payment_status) === "paid";
function needs(r){
  const out = [];
  if(!paid(r) && !pendingFor(r, "mark-paid")) out.push("payment");
  for(const [c, label] of OPL.checks) if(!plain(r[c]) && !pendingFor(r, "check-done", c)) out.push(label.toLowerCase());
  return out;
}
/* each check has its own pending note; other kinds have one each */
const pkey = (id, kind, check) => id + ":" + kind + (kind === "check-done" && check ? ":" + check : "");
function pendingFor(r, kind, check){ const p = st.pending[pkey(r.application_id, kind, check)]; return p && !p.result ? p : null; }   // saved, not applied or refused yet
/* saved for printing by licenses.py ("Saved for pickup ...") and not yet in the holder's hands */
const forPickup = r => /^saved for pickup/i.test(plain(r.license_sent));
const handedOver = r => !!plain(r.handed_over);
function classify(){
  const out = { waiting:[], issuing:[], handover:[], recent:[] };
  const cutoff = Date.now() - OPL.recentDays * 86400000;
  for(const r of st.rows || []){
    if(closed(r)) continue;
    if(issued(r)){
      const d = parseDate(r.issued_date);
      if(!plain(r.license_sent) || pendingFor(r, "resend")) out.issuing.push(r);
      else if(forPickup(r) && !handedOver(r) && !pendingFor(r, "handed-over")) out.handover.push(r);
      else if(!d || d.getTime() >= cutoff) out.recent.push(r);
      continue;
    }
    if(needs(r).length) out.waiting.push(r); else out.issuing.push(r);
  }
  return out;
}

/* ---------- drawing ---------- */
function meta(r){
  const m = el("p", "lic-meta");
  const add = (label, val) => { if(!val) return; const s = el("span"); s.append(label ? label + " " : "", el("b", null, val)); m.append(s); };
  add("", r.application_id); add("Applied", dayText(r.submitted)); add("Fee", money(r.fee)); add("License period", period(r));
  if(plain(r.license_number)) add("No.", plain(r.license_number));
  if(plain(r.current_license_number)) add("Current license", plain(r.current_license_number));   // renewals (Dec 19, 2026)
  return m;
}
function who(r){
  const h = el("p", "lic-who", plain(r.name) || "(no name)"); h.id = "opl-" + r.application_id; h.tabIndex = -1;
  const biz = [plain(r.employment), plain(r.premises_street)].filter(Boolean).join(", ");
  if(biz) h.append(el("span", "dog", " · " + biz));
  return h;
}
// What the applicant said on the website form about paying ("How will you pay?", Dec 19, 2026).
// Until it's marked paid, payment_type holds that choice.
function expectText(pt){
  pt = String(pt || "");
  return /quickbooks/i.test(pt) ? "they'll pay online with QuickBooks" : /^mail/i.test(pt) ? "they'll mail cash or a check"
    : /^drop off/i.test(pt) ? "they'll drop off cash or a check" : "";
}
function chips(r){
  const f = el("div", "lic-flags"); const chip = (t, k) => f.append(el("span", "chip" + (k ? " " + k : ""), t));
  const pp = pendingFor(r, "mark-paid");
  if(paid(r)) chip("Paid" + (plain(r.payment_type) ? " · " + plain(r.payment_type) : "") + (plain(r.payment_date) ? " " + dayText(r.payment_date) : ""), "ok");
  else chip(pp ? "Payment saved, waiting for the run" : "Not paid yet" + (expectText(r.payment_type) ? ": " + expectText(r.payment_type) : ""), pp ? null : "warn");
  for(const [c, label] of OPL.checks){
    const pc = pendingFor(r, "check-done", c);
    if(plain(r[c])) chip(label + " done " + plain(r[c]), "ok");
    else chip(pc ? label + " saved, waiting for the run" : label + " not recorded", pc ? null : "warn");
  }
  return f;
}
function pendingLine(r){
  const lines = [];
  const keys = ["mark-paid", "resend", "contacted", "ready-email", "handed-over"].map(k => pkey(r.application_id, k))
    .concat(OPL.checks.map(([c]) => pkey(r.application_id, "check-done", c)));
  for(const k of keys){
    const p = st.pending[k]; if(!p) continue;
    if(p.result && !p.result.startsWith("done")) lines.push(["bad", "Not applied: " + p.result.replace(/^(refused|not changed): /, "") + "."]);
    else if(p.runNote) lines.push(["warn", p.runNote]);
    else if(p.late && !p.result) lines.push(["warn", "The license run hasn't picked this up yet. It will on the next run (the hourly portal sync at :45 is the backup)."]);
  }
  return lines;
}
function msgEl(key){
  const box = el("div"); box.setAttribute("role", "status");
  const m = st.msgs[key]; if(m) box.append(el("p", "msg " + m.cls, m.text));
  return box;
}

function payForm(r){
  const id = r.application_id, key = "pay-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Mark paid for " + (plain(r.name) || id));
  const fs = el("fieldset"); fs.append(el("legend", null, "Paid by"));
  const name = "oplpm-" + id;
  for(const [val, label] of PAY){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = val; rb.id = "oplpm-" + id + "-" + val; lab.append(rb, document.createTextNode(label)); fs.append(lab); }
  const row = el("div", "row");
  const ckF = el("label", "field"); ckF.append(el("span", null, "Check number"));
  const ck = el("input"); ck.type = "text"; ck.inputMode = "numeric"; ck.autocomplete = "off"; ck.maxLength = 12; ck.id = "oplck-" + id; ckF.append(ck); ckF.hidden = true;
  const dF = el("label", "field"); dF.append(el("span", null, "Payment date"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "opldt-" + id; dF.append(dt);
  row.append(ckF, dF);
  const fee = money(r.fee); if(fee) row.append(el("p", "help", "Fee due: " + fee));
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Mark paid"); go.type = "submit"; go.id = "oplgo-" + id;
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(fs, row, err, acts);
  const method = () => (box.querySelector("input[name='" + name + "']:checked") || {}).value || "";
  box.addEventListener("change", () => { ckF.hidden = method() !== "Check"; });
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("oplpay-" + id); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const m = method(), c = ck.value.trim(), d = dt.value;
    let problem = "", at = null;
    if(!m){ problem = "Choose how it was paid."; at = fs.querySelector("input"); }
    else if(m === "Check" && !/^\d{1,12}$/.test(c)){ problem = "Enter the check number (digits only)."; at = ck; }
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d)){ problem = "Enter the payment date."; at = dt; }
    else if(d > todayISO()){ problem = "The payment date can't be in the future."; at = dt; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("mark-paid", r, { payment_type:m, check_number: m === "Check" ? c : "", payment_date:d });
    go.disabled = no.disabled = false; go.textContent = "Mark paid";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    st.msgs[id] = { cls:"ok", text:"Payment saved. The register updates within a few minutes." };
    render(); schedule(); focusId("opl-" + id);
  });
  setTimeout(() => { const f = box.querySelector("input"); if(f && box.isConnected) f.focus(); }, 0);
  st.forms[key] = box; return box;
}
function checkForm(r, col){
  const id = r.application_id, key = "chk-" + col + "-" + id, label = (OPL.checks.find(x => x[0] === col) || [col, col])[1];
  const ssn = col === "ssn_received";
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", label + " for " + (plain(r.name) || id));
  box.append(el("p", "help", ssn ? "This records only the date you got it. Write the number on the printed application, never here."
                                  : "You run the check yourself. This only records that it's done and passed."));
  const ccap = ssn ? null : ccapStep(r);
  if(ccap) box.append(ccap.wrap);
  const row = el("div", "row");
  const dF = el("label", "field"); dF.append(el("span", null, ssn ? "Date received" : "Date done"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "opldone-" + col + "-" + id; dF.append(dt);
  const iF = el("label", "field"); const sp = el("span", null, "Your initials"); iF.append(sp);
  const ini = el("input"); ini.type = "text"; ini.maxLength = 4; ini.autocomplete = "off"; ini.id = "oplini-" + col + "-" + id; ini.required = true; ini.setAttribute("aria-required", "true"); ini.style.width = "6em"; iF.append(ini);
  row.append(dF, iF);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const verb = "Record " + (ssn ? "it" : label.toLowerCase());
  const go = el("button", null, verb); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no);
  if(ccap){
    // The date and initials stay locked until CCAP has been opened from this form.
    const fs = el("fieldset", "opl-ccap-fields"); fs.append(row); fs.disabled = !st.ccap[id];
    fs.setAttribute("aria-describedby", ccap.lockNote.id);
    ccap.onOpen = () => { fs.disabled = false; };
    box.append(fs, err, acts);
  } else box.append(row, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("oplchk-" + col + "-" + id); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const d = dt.value, i = ini.value.trim().toUpperCase();
    let problem = "", at = null;
    if(ccap && !st.ccap[id]){ problem = "Open CCAP and search for the applicant before you record the check."; at = ccap.link; }
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d)){ problem = ssn ? "Enter the date you got it." : "Enter the date the check was done."; at = dt; }
    else if(d > todayISO()){ problem = "The date can't be in the future."; at = dt; }
    else if(!i){ problem = "Enter your initials."; at = ini; }
    else if(!/^[A-Z]{1,4}$/.test(i)){ problem = "Initials should be 1 to 4 letters."; at = ini; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("check-done", r, { check:col, date:d, initials:i });
    go.disabled = no.disabled = false; go.textContent = verb;
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    st.msgs[id] = { cls:"ok", text:(ssn ? "Date saved" : label + " saved") + ". The register updates within a few minutes." };
    render(); schedule(); focusId("opl-" + id);
  });
  setTimeout(() => { if(box.isConnected) (ccap && !st.ccap[id] ? ccap.link : dt).focus(); }, 0);
  st.forms[key] = box; return box;
}
/* Background check: who to search for, the CCAP link (must be opened first) and what the statute asks the check to find. */
function ccapStep(r){
  const id = r.application_id, out = { onOpen:null };
  const wrap = el("div", "opl-ccap");
  const name = plain(r.name), dob = plain(r.dob), dobISO = isoOf(dob);
  const who = el("p", "opl-ccap-who"); who.append("Search for ", el("b", null, name || "(no name)"));
  if(dob) who.append(", born ", el("b", null, dayText(dob)));
  if(dobISO) who.append(" (age " + ageOn(dobISO, todayISO()) + " today)");
  who.append(".");
  const a = el("a", "btn opl-ccap-link", "Open CCAP (Wisconsin Circuit Court Access) \u2197");
  a.href = OPL.ccapUrl; a.target = "_blank"; a.rel = "noopener"; a.id = "oplccap-" + id;
  const done = el("p", "opl-ccap-done"); done.setAttribute("aria-live", "polite");
  const lock = el("p", "help"); lock.id = "oplccap-lock-" + id;
  const show = () => {
    const opened = !!st.ccap[id];
    done.textContent = opened ? "\u2713 CCAP opened. Record the result below when you're done." : "";
    lock.textContent = opened ? "" : "Open CCAP first. The date and initials unlock once it opens.";
    lock.hidden = opened;
  };
  a.addEventListener("click", () => { st.ccap[id] = Date.now(); show(); if(out.onOpen) out.onOpen(); });
  // middle-click / "open in new tab" also counts
  a.addEventListener("auxclick", e => { if(e.button === 1){ st.ccap[id] = Date.now(); show(); if(out.onOpen) out.onOpen(); } });
  const box = el("aside", "opl-statute"); box.setAttribute("aria-labelledby", "oplstat-" + id);
  const h = el("p", "opl-statute-h", "What the statute requires"); h.id = "oplstat-" + id;
  const ul = el("ul");
  for(const [lead, text, cite] of OPL.statute){
    const li = el("li"); li.append(el("b", null, lead), " " + text + " ", el("span", "opl-cite", "(Wis. Stat. \u00a7 " + cite + ")")); ul.append(li);
  }
  box.append(h, ul);
  wrap.append(who, a, done, box, lock);
  show();
  out.wrap = wrap; out.link = a; out.lockNote = lock;
  return out;
}
/* "2026-12-18", "12/18/2026" or an Excel serial -> "YYYY-MM-DD", or "" */
function isoOf(v){
  const d = parseDate(v); if(!d || isNaN(d)) return "";
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}
/* Styles for the CCAP step, kept here so licenses.css doesn't change. */
(function oplCcapCss(){
  if(document.getElementById("opl-ccap-css")) return;
  const css = el("style"); css.id = "opl-ccap-css";
  css.textContent = ".opl-ccap{display:flex;flex-direction:column;gap:10px}"
    + ".opl-ccap-who{margin:0}"
    + ".opl-ccap-link{align-self:flex-start}"
    + ".opl-ccap-done{margin:0;color:var(--ok, var(--teal));font-weight:600}.opl-ccap-done:empty{display:none}"
    + ".opl-statute{border:1px solid var(--line);border-radius:6px;background:var(--tint, var(--surface));padding:10px 14px;margin:0}"
    + ".opl-statute-h{margin:0 0 6px;font-weight:600}"
    + ".opl-statute ul{margin:0;padding-left:1.2em;display:flex;flex-direction:column;gap:6px}"
    + ".opl-statute .opl-cite{color:var(--muted);white-space:nowrap}"
    + ".lic-pay fieldset.opl-ccap-fields{display:block}.opl-ccap-fields[disabled] .field{opacity:.55}";
  document.head.append(css);
})();
function focusId(id){ setTimeout(() => { const n = document.getElementById(id); if(n) n.focus({ preventScroll:false }); }, 0); }
function linkBtn(url, text){ const a = el("a", "btn ghost", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; }

function waitingCard(r){
  const id = r.application_id;
  const c = el("article", "lic-card"); c.id = "oplcard-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r), chips(r));
  if(plain(r.notes)) c.append(el("p", "lic-text", "Applicant's note: " + plain(r.notes)));
  const openChk = OPL.checks.find(([col]) => st.open["chk-" + col + "-" + id]);
  if(st.open["pay-" + id]) c.append(payForm(r));
  else if(openChk) c.append(checkForm(r, openChk[0]));
  else {
    const acts = el("div", "lic-acts");
    if(!paid(r) && !pendingFor(r, "mark-paid")){
      const b = el("button", null, "Mark paid…"); b.type = "button"; b.id = "oplpay-" + id; b.disabled = !st.mcp;
      b.addEventListener("click", () => { st.open["pay-" + id] = true; delete st.msgs[id]; render(); }); acts.append(b);
    }
    for(const [col, label] of OPL.checks) if(!plain(r[col]) && !pendingFor(r, "check-done", col)){
      const b = el("button", paid(r) ? null : "ghost", (col === "ssn_received" ? "Social Security number received" : label + " done") + "…");
      b.type = "button"; b.id = "oplchk-" + col + "-" + id; b.disabled = !st.mcp;
      b.addEventListener("click", () => { st.open["chk-" + col + "-" + id] = true; delete st.msgs[id]; render(); }); acts.append(b);
    }
    const app = https(r.application_pdf); if(app) acts.append(linkBtn(app, "Application ↗"));
    c.append(acts);
  }
  for(const [cls, t] of pendingLine(r)) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}
function issuingCard(r){
  const id = r.application_id;
  const c = el("article", "lic-card"); c.id = "oplcard-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r), chips(r));
  const bad = pendingLine(r);
  if(!bad.length) c.append(el("p", "msg", issued(r) ? "Issued. The license is being saved on the license run." : "Paid and checked. The next license run gives it a number and saves the license for you to print."));
  for(const [cls, t] of bad) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}
/* a small form: pick one method and a date, then save a note (contacted / handed-over) */
function methodForm(r, kind, legend, methods, button, done){
  const id = r.application_id, key = kind + "-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", legend + " for " + (plain(r.name) || id));
  const fs = el("fieldset"); fs.append(el("legend", null, legend));
  const name = "opl" + kind + "-" + id;
  for(const m of methods){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = m; rb.id = name + "-" + m.replace(/\W+/g, ""); lab.append(rb, document.createTextNode(m)); fs.append(lab); }
  const row = el("div", "row");
  const dF = el("label", "field"); dF.append(el("span", null, "Date"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = name + "-date"; dF.append(dt);
  row.append(dF);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, button); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(fs, row, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("opl" + kind + "btn-" + id); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const m = (box.querySelector("input[name='" + name + "']:checked") || {}).value || "", d = dt.value;
    let problem = "", at = null;
    if(!m){ problem = "Choose one."; at = fs.querySelector("input"); }
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d)){ problem = "Enter the date."; at = dt; }
    else if(d > todayISO()){ problem = "The date can't be in the future."; at = dt; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote(kind, r, { method:m, date:d });
    go.disabled = no.disabled = false; go.textContent = button;
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    st.msgs[id] = { cls:"ok", text:done + " The register updates within a few minutes." };
    render(); schedule(); focusId("opl-" + id);
  });
  setTimeout(() => { const f = box.querySelector("input"); if(f && box.isConnected) f.focus(); }, 0);
  st.forms[key] = box; return box;
}
function handoverCard(r){
  const id = r.application_id;
  const c = el("article", "lic-card"); c.id = "oplcard-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r));
  const f = el("div", "lic-flags"); const chip = (t, k) => f.append(el("span", "chip" + (k ? " " + k : ""), t));
  const ph = plain(r.phone), em = plain(r.email);
  if(ph) chip("Phone " + ph); if(em) chip("Email " + em);
  const contacted = plain(r.contacted);
  if(contacted) chip("Contacted: " + contacted.split("; ").map(x => { const m = /^(.*) (\d{4}-\d{2}-\d{2})$/.exec(x); return m ? m[1] + " " + dayText(m[2]) : x; }).join(", "), "ok");
  else chip(pendingFor(r, "contacted") ? "Contact saved, waiting for the run" : "Not contacted yet", pendingFor(r, "contacted") ? null : "warn");
  const re = plain(r.ready_email_sent);
  if(re === "Queued" || pendingFor(r, "ready-email")) chip("Pickup email on its way");
  else if(re) chip("Pickup email sent " + dayText(re), "ok");
  c.append(f);
  const key = "confirm-ready-" + id;
  if(st.open["contacted-" + id]) c.append(methodForm(r, "contacted", "How you contacted them", OPL.contactMethods, "Record contact", "Contact saved."));
  else if(st.open["handed-over-" + id]) c.append(methodForm(r, "handed-over", "How they got it", OPL.handoverMethods, "Record it", "Saved."));
  else if(st.confirm[key]){
    const acts = el("div", "lic-acts");
    const yes = el("button", null, "Email " + em + " that it's ready"); yes.type = "button"; yes.id = "oplyes-ready-" + id; yes.disabled = !st.mcp;
    yes.addEventListener("click", async () => {
      yes.disabled = true; yes.textContent = "Saving…";
      const res = await sendNote("ready-email", r, {});
      delete st.confirm[key];
      st.msgs[id] = res.ok ? { cls:"ok", text:"Saved. The pickup email goes out on the license run, usually within a few minutes." } : { cls:"bad", text:res.why };
      render(); schedule(); focusId("opl-" + id);
    });
    const no = el("button", "ghost", "Cancel"); no.type = "button";
    no.addEventListener("click", () => { delete st.confirm[key]; render(); focusId("oplreadybtn-" + id); });
    acts.append(yes, no); c.append(acts);
  } else {
    const acts = el("div", "lic-acts");
    const u = https(r.issued_pdf);
    if(u){ const pl = linkBtn(u, "Print license ↗"); pl.setAttribute("aria-describedby", "oplprint-" + id); acts.append(pl); }
    if(window.wchEnvelope && plain(r.residence)) acts.append(window.wchEnvelope.link({ size:"9x13", name:plain(r.name), address:window.wchEnvelope.split(plain(r.residence)) }));   // envelope.js: for mailing it
    const b1 = el("button", contacted ? "ghost" : null, "Record contact…"); b1.type = "button"; b1.id = "oplcontactedbtn-" + id; b1.disabled = !st.mcp;
    b1.addEventListener("click", () => { st.open["contacted-" + id] = true; delete st.msgs[id]; render(); }); acts.append(b1);
    if(/@/.test(em) && re !== "Queued" && !pendingFor(r, "ready-email")){
      const b2 = el("button", "ghost", re ? "Send the pickup email again…" : "Send ready-for-pickup email…"); b2.type = "button"; b2.id = "oplreadybtn-" + id; b2.disabled = !st.mcp;
      b2.addEventListener("click", () => { st.confirm[key] = true; delete st.msgs[id]; render(); focusId("oplyes-ready-" + id); }); acts.append(b2);
    }
    const b3 = el("button", contacted ? null : "ghost", "Picked up or mailed…"); b3.type = "button"; b3.id = "oplhanded-overbtn-" + id; b3.disabled = !st.mcp;
    b3.addEventListener("click", () => { st.open["handed-over-" + id] = true; delete st.msgs[id]; render(); }); acts.append(b3);
    c.append(acts);
    if(u){ const pn = el("p", "lic-text", "To print the license: print back to back and select “Flip on short edge.”"); pn.id = "oplprint-" + id; c.append(pn); }
  }
  for(const [cls, t] of pendingLine(r)) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}
function recentList(rows){
  const d = el("details", "lic-recent"); d.append(el("summary", null, "Recently issued (" + rows.length + ")"));
  const ul = el("ul");
  for(const r of rows){
    const id = r.application_id, key = "resend-" + id;
    const li = el("li");
    li.append(el("span", "grow", [plain(r.license_number), plain(r.name), plain(r.employment)].filter(Boolean).join(" · ")),
              el("span", "help", "Issued " + dayText(r.issued_date) + (plain(r.expires) ? " · ends " + dayText(r.expires) : "")
                 + (handedOver(r) ? " · " + plain(r.handed_over).replace(/ (\d{4}-\d{2}-\d{2})$/, (_, d) => " " + dayText(d)) : "")));
    const u = https(r.issued_pdf); if(u){ const a = el("a", null, "License ↗"); a.href = u; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
    const canResend = /@/.test(r.email || "") && plain(r.license_sent) && !forPickup(r);   // handed-over licenses aren't emailed
    if(canResend && st.confirm[key]){
      const yes = el("button", null, "Email it again to " + plain(r.email)); yes.type = "button"; yes.id = "oplyes-" + id; yes.disabled = !st.mcp;
      yes.addEventListener("click", async () => {
        yes.disabled = true; yes.textContent = "Saving…";
        const res = await sendNote("resend", r, {});
        delete st.confirm[key];
        st.msgs["re-" + id] = res.ok ? { cls:"ok", text:"Saved. The license is emailed again on the license run." } : { cls:"bad", text:res.why };
        render(); schedule(); focusId(key);
      });
      const no = el("button", "ghost", "Cancel"); no.type = "button";
      no.addEventListener("click", () => { delete st.confirm[key]; render(); focusId(key); });
      li.append(yes, no);
    } else if(canResend){
      const b = el("button", "ghost", "Re-send license"); b.type = "button"; b.id = key; b.disabled = !st.mcp;
      b.addEventListener("click", () => { st.confirm[key] = true; delete st.msgs["re-" + id]; render(); focusId("oplyes-" + id); });
      li.append(b);
    }
    li.append(msgEl("re-" + id));
    ul.append(li);
  }
  d.append(ul); d.open = st.recentOpen; d.addEventListener("toggle", () => { st.recentOpen = d.open; });
  return d;
}
/* ---------- paper applications ---------- */
function paperId(received){
  // OPR-YYMMDD-NN: two digits at the end (Luke, Dec 27 2026)
  const head = "OPR-" + received.slice(2, 4) + received.slice(5, 7) + received.slice(8, 10) + "-";
  const taken = new Set((st.rows || []).map(r => r.application_id).concat(Object.values(st.pending).map(p => p.id)));
  const free = [];
  for(let n = 0; n < 100; n++){ const id = head + String(n).padStart(2, "0"); if(!taken.has(id)) free.push(id); }
  if(!free.length) return head + "99";     // licenses.py gives it a free number if this is taken
  return free[Math.floor(Math.random() * free.length)];
}
function ageOn(born, today){
  const [by, bm, bd] = born.split("-").map(Number), [ty, tm, td] = today.split("-").map(Number);
  return ty - by - ((tm < bm || (tm === bm && td < bd)) ? 1 : 0);
}
function daysBetween(a, b){ return Math.round((Date.UTC(...b.split("-").map((n, i) => i === 1 ? n - 1 : +n)) - Date.UTC(...a.split("-").map((n, i) => i === 1 ? n - 1 : +n))) / 86400000); }
async function shrinkScan(file){
  if(file.type === "application/pdf" || /\.pdf$/i.test(file.name)){
    if(file.size > OPL.scanMaxBytes) throw new Error("That PDF is over 3 MB. Scan it as a photo (JPG) or at a lower resolution, or save it in the Operators folder yourself.");
    return { blob:file, ext:"pdf" };
  }
  if(!/^image\//.test(file.type)) throw new Error("Choose a photo (JPG or PNG) or a PDF.");
  if(file.size <= OPL.scanMaxBytes && (file.type === "image/jpeg" || file.type === "image/png")) return { blob:file, ext: file.type === "image/png" ? "png" : "jpg" };
  let bmp; try{ bmp = await createImageBitmap(file); }catch(e){ throw new Error("That picture couldn't be opened. Save it as a JPG and try again."); }
  for(const [side, q] of [[2200, .85], [1800, .8], [1400, .75], [1100, .7]]){
    const k = Math.min(1, side / Math.max(bmp.width, bmp.height));
    const cv = document.createElement("canvas"); cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
    const g = cv.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(bmp, 0, 0, cv.width, cv.height);
    const blob = await new Promise(res => cv.toBlob(res, "image/jpeg", q));
    if(blob && blob.size <= OPL.scanMaxBytes) return { blob, ext:"jpg" };
  }
  throw new Error("That picture is too large even after shrinking. Take it again a little farther away.");
}
/* Attachments up to 3 MB (Luke, Dec 28 2026). The Microsoft 365 connector takes 1 MB per file, so a bigger
   file goes up in pieces (name.p1of3, name.p2of3, ...) and the GitHub run (hub_pieces.py in licenses.py) joins
   them before it reads the note. Each upload is tried twice. Returns {} or { err }. */
const PIECE_BYTES = 700000, ONE_SHOT_BYTES = 1000000;
function readBytes(blob){ return new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(new Uint8Array(fr.result)); fr.onerror = rej; fr.readAsArrayBuffer(blob); }); }
async function uploadFile(filename, blob, onStep){
  const bytes = await readBytes(blob);
  const send = async (name, part) => {
    const content = await toBase64(new Blob([part])); let up = {};
    for(let t = 0; t < 2; t++){
      up = await call(M365, "sharepoint_upload_file", { driveId:OPL.drive, parentItemId:st.ids.requests, filename:name, conflictBehavior:"replace", contentBase64:content, expectedBytes:part.length });
      if(!up.err) break;
    }
    return up;
  };
  if(bytes.length <= ONE_SHOT_BYTES) return send(filename, bytes);
  const n = Math.ceil(bytes.length / PIECE_BYTES);
  for(let i = 0; i < n; i++){
    if(onStep) onStep(i + 1, n);
    const up = await send(filename + ".p" + (i + 1) + "of" + n, bytes.subarray(i * PIECE_BYTES, (i + 1) * PIECE_BYTES));
    if(up.err) return up;
  }
  return {};
}
function sizeText(b){ return b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1024)) + " KB"; }
/* The chosen file's name and size with a Remove button (Luke, Dec 28 2026), under a file box. */
function chosenFile(input){
  const row = el("div", "lic-chosen"); row.hidden = true; row.setAttribute("aria-live", "polite");
  const name = el("span", "lic-chosen-name"); const rm = el("button", "ghost", "Remove"); rm.type = "button";
  const show = () => {
    const f = input.files && input.files[0]; row.hidden = !f;
    if(f){ name.textContent = f.name + " (" + sizeText(f.size) + ")"; rm.setAttribute("aria-label", "Remove " + f.name); }
  };
  input.addEventListener("change", show);
  rm.addEventListener("click", () => { input.value = ""; show(); input.dispatchEvent(new Event("change", { bubbles:true })); input.focus(); });
  row.append(name, rm);
  return row;
}
function toBase64(blob){
  return new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1] || ""); fr.onerror = rej; fr.readAsDataURL(blob); });
}
function paperForm(){
  if(st.forms.paper) return st.forms.paper;
  const box = el("form", "lic-pay"); box.id = "oplPaperForm"; box.noValidate = true; box.setAttribute("aria-label", "Add a paper application");
  box.append(el("p", "help", "Type in what the applicant wrote on the paper form. There's no signature or certification here: they signed the paper form, and its scan is kept as the application."));
  const inp = {};
  const text = (n, label, max, opt, type) => {
    const i = el("input"); i.type = type || "text"; i.maxLength = max; i.autocomplete = "off"; i.id = "oplp-" + n; i.name = n; inp[n] = i;
    const f = el("label", "field"); const sp = el("span", null, label); if(opt) sp.append(el("em", "opt", " (optional)")); f.append(sp, i); return f;
  };
  const radios = (n, legend, values) => {
    const fs = el("fieldset"); fs.id = "oplp-" + n; fs.append(el("legend", null, legend));
    for(const v of values){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = "oplp-" + n; rb.value = v; rb.id = "oplp-" + n + "-" + v; lab.append(rb, document.createTextNode(v)); fs.append(lab); }
    return fs;
  };
  const val = n => (box.querySelector("input[name='oplp-" + n + "']:checked") || {}).value || "";
  const r1 = el("div", "row");
  const recF = text("received", "Date the office received it", 10, false, "date"); inp.received.value = todayISO(); inp.received.max = todayISO();
  r1.append(recF);
  const kind = radios("application_kind", "New application or renewal", ["New", "Renewal"]);
  // A renewal is someone who holds an active license now; a lapsed license is a new application (Luke, Dec 19, 2026)
  const kindHelp = el("p", "help", "Renewal means they hold an active license now. If their license has lapsed, it's a new application.");
  const curF = text("current_license_number", "Current license number", 20, true); curF.hidden = true;
  const r2 = el("div", "row");
  r2.append(text("name", "Full name", 120), text("residence", "Home address", 200), text("dob", "Date of birth", 10, false, "date"));
  inp.dob.max = todayISO();
  const nbLab = el("label"); const nb = el("input"); nb.type = "checkbox"; nb.id = "oplp-no_business"; nbLab.append(nb, document.createTextNode("Doesn't work with a specific business"));
  const r3 = el("div", "row");
  r3.append(text("employment", "Business where they'll serve", 120), text("premises_street", "Business street address", 120));
  const r4 = el("div", "row");
  r4.append(text("phone", "Phone number", 30, true, "tel"), text("email", "Email", 120, true, "email"));
  const notes = el("textarea"); notes.id = "oplp-notes"; notes.maxLength = 500; notes.rows = 2; inp.notes = notes;
  const nF = el("label", "field"); const nsp = el("span", null, "Notes"); nsp.append(el("em", "opt", " (optional)")); nF.append(nsp, notes);
  const fileIn = (n, label) => { const i = el("input"); i.type = "file"; i.accept = "image/*,.pdf,application/pdf"; i.id = "oplp-" + n; i.required = true; i.setAttribute("aria-required", "true");
    const f = el("label", "field"); f.append(el("span", null, label), i); const w = el("div", "lic-filebox"); w.append(f, chosenFile(i)); return [i, w]; };
  const [scan, sF] = fileIn("scan", "Scan of the signed paper form");
  const [train, tF] = fileIn("training", "Proof of training");
  const tNote = el("p", "help", "Proof of training isn't needed for a renewal."); tNote.id = "oplp-training-note"; tNote.hidden = true;
  const sHelp = el("p", "help", "Photos or PDFs, up to 3 MB each. Bigger photos are shrunk to fit. For a bigger PDF, scan it again at a lower resolution or take a photo of it instead.");
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Add application"); go.type = "submit"; go.id = "oplp-go";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no);
  box.append(r1, kind, kindHelp, curF, r2, nbLab, r3, r4, nF, sF, tF, tNote, sHelp, err, acts);
  box.addEventListener("change", () => { const ren = val("application_kind") === "Renewal"; curF.hidden = !ren; r3.hidden = nb.checked; tF.hidden = ren; tNote.hidden = !ren; train.required = !ren; train.setAttribute("aria-required", ren ? "false" : "true"); });
  const close = () => { delete st.open.paper; delete st.forms.paper; render(); focusId("oplPaperOpen"); };
  no.addEventListener("click", close);
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const v = {}; for(const [n, i] of Object.entries(inp)) v[n] = i.value.trim();
    const k = val("application_kind"), today = todayISO();
    const bad = [];
    if(!/^\d{4}-\d{2}-\d{2}$/.test(v.received)) bad.push([inp.received, "Enter the date the office received it."]);
    else if(v.received > today) bad.push([inp.received, "The received date can't be in the future."]);
    else if(daysBetween(v.received, today) > OPL.paperMaxAgeDays) bad.push([inp.received, "The received date is more than a year ago. Check the year."]);
    if(!k) bad.push([kind.querySelector("input"), "Choose New or Renewal."]);
    if(!v.name) bad.push([inp.name, "Enter their full name."]);
    if(!v.residence) bad.push([inp.residence, "Enter their home address."]);
    if(!/^\d{4}-\d{2}-\d{2}$/.test(v.dob)) bad.push([inp.dob, "Enter their date of birth."]);
    else if(v.dob < "1900-01-01" || v.dob > today) bad.push([inp.dob, "Check the date of birth."]);
    else if(ageOn(v.dob, today) < 18) bad.push([inp.dob, "Applicants must be at least 18."]);
    if(!nb.checked && !v.employment) bad.push([inp.employment, "Enter the business, or check that they don't work with a specific business."]);
    if(!nb.checked && !v.premises_street) bad.push([inp.premises_street, "Enter the business street address."]);
    if(v.phone && !/^[0-9()+.\- x]{7,30}$/.test(v.phone)) bad.push([inp.phone, "Enter just the phone number, like 715-555-0123."]);
    if(v.email && !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(v.email)) bad.push([inp.email, "Enter just an email address, like name@example.com."]);
    const file = scan.files && scan.files[0], tfile = k !== "Renewal" && train.files && train.files[0];
    if(!file) bad.push([scan, "Add the scan of the signed paper form."]);
    if(k !== "Renewal" && !tfile) bad.push([train, "Add the proof of training (needed for a new application)."]);
    if(bad.length){ err.textContent = bad.length > 1 ? bad[0][1] + " (" + (bad.length - 1) + " more to fix)" : bad[0][1]; err.hidden = false; bad[0][0].focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true;
    const id = paperId(v.received), stamp = Date.now();
    let scanName = "", trainName = "", at = scan;
    try{
      go.textContent = "Uploading the scan…";
      const sc = await shrinkScan(file);
      scanName = "paper-" + id + "-" + stamp + "." + sc.ext;
      let up = await uploadFile(scanName, sc.blob, (i, n) => { go.textContent = "Uploading the scan (" + i + " of " + n + ")…"; });
      if(up.err) throw new Error("Nothing was saved. " + errText(M365, up.err, "save to SharePoint"));
      if(tfile){
        at = train; go.textContent = "Uploading the proof of training…";
        const tc = await shrinkScan(tfile);
        trainName = "paper-" + id + "-" + stamp + "-training_proof." + tc.ext;
        up = await uploadFile(trainName, tc.blob, (i, n) => { go.textContent = "Uploading the proof of training (" + i + " of " + n + ")…"; });
        if(up.err) throw new Error("The application wasn't added. " + errText(M365, up.err, "save to SharePoint"));
      }
    }catch(x){ go.disabled = no.disabled = false; go.textContent = "Add application"; err.textContent = x.message || "A file couldn't be uploaded."; err.hidden = false; at.focus(); return; }
    go.textContent = "Saving…";
    // active_license "Yes" keeps a renewal on the next license year with the scripts from before Dec 19 too
    const fields = { application_kind:k, active_license: k === "Renewal" ? "Yes" : "", current_license_number: k === "Renewal" ? v.current_license_number : "", name:v.name, residence:v.residence, dob:v.dob,
                     no_business: nb.checked ? "Yes" : "", employment: nb.checked ? "" : v.employment, premises_street: nb.checked ? "" : v.premises_street,
                     phone:v.phone, email:v.email, notes:v.notes };
    const res = await sendNote("paper-application", { application_id:id }, { received:v.received, fields, scan:scanName, files: trainName ? { training_proof:trainName } : {} });
    go.disabled = no.disabled = false; go.textContent = "Add application";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open.paper; delete st.forms.paper;
    render(); schedule(); focusId("oplPaperOpen");
  });
  setTimeout(() => { if(box.isConnected) inp.received.focus(); }, 0);
  st.forms.paper = box; return box;
}
function paperLines(){
  const out = [];
  for(const p of Object.values(st.pending)){
    if(p.kind !== "paper-application") continue;
    if(p.result && !p.result.startsWith("done")) out.push(["bad", p.id + " wasn't added: " + p.result.replace(/^(refused|not changed): /, "") + "."]);
    else if(p.result){
      const m = / as (OPR-[A-Z0-9-]+)$/.exec(p.result), as = m && m[1] !== p.id ? m[1] : "";
      out.push(["ok", as ? "Added as " + as + " (" + p.id + " was already taken). It's under Waiting on you." : p.id + " was added. It's under Waiting on you."]);
    }
    else if(p.runNote) out.push(["warn", p.id + ": " + p.runNote]);
    else if(p.late) out.push(["warn", p.id + " is saved, but the license run hasn't picked it up yet. It will on the next run (the hourly portal sync at :45 is the backup)."]);
    else out.push(["ok", "Paper application " + p.id + " saved. It shows under Waiting on you within a few minutes."]);
  }
  return out;
}
function renderPaper(){
  const box = $("#oplPaper"), btn = $("#oplPaperOpen"); if(!box) return;
  box.textContent = "";
  if(btn){ btn.disabled = !st.mcp || !st.rows || !ready(); btn.setAttribute("aria-expanded", st.open.paper ? "true" : "false"); }
  const live = el("div"); live.setAttribute("role", "status");
  for(const [cls, t] of paperLines()) live.append(el("p", "msg " + cls, t));
  box.append(live);
  if(st.open.paper && st.rows) box.append(paperForm());
}

function section(title, help, items, count){
  const s = el("section", "lic-sec"); const h = el("h3", null, title); h.append(el("span", "n", "(" + (count == null ? items.length : count) + ")")); s.append(h);
  if(help) s.append(el("p", "help", help));
  for(const it of items) s.append(it);
  return s;
}

/* ---------- Find an issued license (any date) and make it again: window.wchLicFind in licenses.js ---------- */
/* A remake note isn't kept in st.pending: it changes nothing the register shows, so the find box follows it itself. */
async function saveRemake(r){
  const id = r.application_id, stamp = Date.now(), file = "request-" + id + "-" + stamp + ".json";
  const note = { kind:"remake", application_id:id, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
    _help:"Saved by the Clerk Hub's Find an issued license. licenses.py makes the license PDF again (no email, no Teams post) and files this in Processed." };
  const up = await call(M365, "sharepoint_upload_file", { driveId:OPL.drive, parentItemId:st.ids.requests, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err) return { ok:false, why:"Nothing was saved. " + errText(M365, up.err, "save to SharePoint") };
  const run = await startRun();
  return { ok:true, file, ran:run.ok, why: run.ok ? "" : "The run didn't start: " + run.why };
}
async function remakeResult(file){
  if(!st.ids.processed) return null;
  const ls = await list(st.ids.processed); if(ls.err) return null;
  const f = ls.items.find(i => i.name === file); if(!f) return null;
  const fr = await call(M365, "read_resource", { uri:f.uri });
  let note = null; try{ note = JSON.parse(textsOf(fr.result)); }catch(e){}
  return note && typeof note.result === "string" ? note.result : "filed without a result";
}
function findBox(){
  const rows = (st.rows || []).filter(r => issued(r) && !closed(r))
    .map(r => Object.assign(r, { _sortDate: parseDate(r.issued_date) ? todayISO(parseDate(r.issued_date)) : "" }));
  return window.wchLicFind({
    key:"opl", rows, state: st.find = st.find || {}, what:"license", keeps:"license number and dates", ready: !!st.mcp && ready(),
    help:"Every issued operator's license, not only recent ones. Search by name, business, license number or application number.",
    hay: r => [plain(r.license_number), plain(r.name), plain(r.employment), r.application_id, period(r)].join(" "),
    title: r => [plain(r.license_number), plain(r.name), plain(r.employment)].filter(Boolean).join(" · "),
    sub: r => ["Issued " + dayText(r.issued_date), plain(r.expires) ? "ends " + dayText(r.expires) : "",
               handedOver(r) ? plain(r.handed_over).replace(/ (\d{4}-\d{2}-\d{2})$/, (_, d) => " " + dayText(d)) : ""].filter(Boolean).join(" · "),
    link: r => https(r.issued_pdf) ? { href:https(r.issued_pdf), label:"License ↗" } : null,
    why: r => plain(r.license_sent) ? "" : "Still being issued; the license is made on the next run.",
    save: saveRemake, check: remakeResult, rerender: render,
  });
}
function render(){
  const body = $("#oplBody"), notice = $("#oplNotice"); if(!body) return;
  const act = document.activeElement, actId = act && act.id && (body.contains(act) || ($("#oplPaper") || body).contains(act)) ? act.id : null;
  body.textContent = ""; notice.hidden = true; notice.textContent = "";
  renderPaper();
  const say = (t, retry) => { notice.hidden = false; notice.append(el("span", null, t)); if(retry){ const b = el("button", null, "Allow and load"); b.type = "button"; b.addEventListener("click", load); notice.append(b); } };
  if(!st.mcp){ say("Open this hub inside Claude (the app or claude.ai) to see operator's licenses."); return badge(null); }
  if(st.setup){ body.append(el("p", "lic-empty", "Operator's licenses aren't running yet. The register and its folders are made on the first license run on GitHub (licenses.yml).")); return badge(null); }
  if(st.err && !st.rows){
    say(st.err === "format" ? "License Register.xlsx didn't read as expected (no Operators sheet with application_id). Has the sheet or a column been renamed?" : errText(M365, st.err, "read License Register.xlsx"),
        st.err === "approval_required" || st.err === "not_in_manifest");
    return badge(null);
  }
  if(!st.rows){ body.append(el("p", "lic-empty", "Loading License Register.xlsx…")); return badge(null); }
  if(st.err) say("Couldn't refresh just now (" + errText(M365, st.err, "read the register") + ") Showing what was read at " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) + ".");
  $("#oplWhen").textContent = "Updated " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" });
  const c = classify();
  body.append(c.waiting.length ? section("Waiting on you", "Mark the payment, and record the Social Security number and the background check. Once all three are in, the license is numbered and saved for you to print, and the Licenses chat in Teams gets a post.", c.waiting.map(waitingCard))
                               : section("Waiting on you", null, [el("p", "lic-empty", "No operator's license applications are waiting.")], 0));
  if(c.issuing.length) body.append(section("Being issued", null, c.issuing.map(issuingCard)));
  if(c.handover.length) body.append(section("Ready to hand over", "Print the license, let the holder know, and record how you reached them. Mark it picked up or mailed once it's in their hands.", c.handover.map(handoverCard)));
  if(c.recent.length) body.append(recentList(c.recent));
  if(window.wchLicFind){ body.prepend(findBox()); window.wchLicReprintButton("opl", $("#oplSection"), st.find = st.find || {}, render); }
  if(actId){ const back = document.getElementById(actId); if(back) back.focus({ preventScroll:true }); }
  badge(c.waiting.length + c.handover.length);
}
function badge(n){ (window.wchLicCounts = window.wchLicCounts || {}).operator = n || 0; window.dispatchEvent(new CustomEvent("wch-lic-count", { detail: { type:"operator", n: n || 0 } })); }

/* ---------- boot ---------- */
(function inject(){
  const panel = document.getElementById("panel-licenses");
  if(!panel || document.getElementById("oplSection")) return;
  const s = el("section", "opl"); s.id = "oplSection"; s.setAttribute("aria-labelledby", "oplTitle");
  s.dataset.licType = "operator"; s.dataset.licLabel = "Operator's";   // licswitch.js makes a switch button from these
  const head = el("div", "lic-head"); const h2 = el("h2", null, "Operator's licenses"); h2.id = "oplTitle";
  const tools = el("div", "lic-tools"); const when = el("span"); when.id = "oplWhen"; when.setAttribute("aria-live", "polite");
  const rb = el("button", "ghost", "Refresh"); rb.type = "button"; rb.id = "oplRefresh"; rb.addEventListener("click", load);
  const a = el("a", null, "Open the register ↗"); a.href = OPL.registerUrl; a.target = "_blank"; a.rel = "noopener";
  const pb = el("button", "ghost", "Paper application…"); pb.type = "button"; pb.id = "oplPaperOpen"; pb.disabled = true;
  pb.setAttribute("aria-controls", "oplPaper"); pb.setAttribute("aria-expanded", "false");
  pb.addEventListener("click", () => { if(st.open.paper){ delete st.open.paper; delete st.forms.paper; } else st.open.paper = true; render(); });
  tools.append(when, rb, pb, a); head.append(h2, tools);
  const notice = el("div", "notice"); notice.id = "oplNotice"; notice.hidden = true;
  const paper = el("div", "opl-paper"); paper.id = "oplPaper";
  const body = el("div"); body.id = "oplBody";
  const help = el("p", "help", "Reads the Operators sheet of License Register.xlsx in SharePoint every 2 minutes while the hub is open. Each button saves a note in License Applications > Requests and asks Make to start the portal sync, which starts the license run on GitHub alongside it. The run updates the register and issues the license once it's paid and the Social Security number and background check are recorded, usually within a few minutes. The license is saved for you to print, not emailed. If Make can't be reached, the hourly portal sync (at :45) picks the note up.");
  s.append(head, notice, paper, body, help);
  panel.append(s);
})();
document.addEventListener("visibilitychange", () => { if(!document.hidden && st.mcp && Date.now() - st.loadedAt > 60000) load(); });
render();
(async () => {
  const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
  st.mcp = mcp; render();
  if(mcp) load();
})();

// exposed for automated tests only
window.__oplTest = { findBox, listing, sheetRows, classify, needs, parseDate, period, st, load, OPL, paperId, ageOn };
}
