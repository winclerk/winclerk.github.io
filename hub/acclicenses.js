{
/* ======================================================= Licenses tab: Short Term Rental licenses
   (called accommodations permits until Dec 31, 2026, then license in place of permit and authorization; the register sheet and the code keys keep that name)
   Shows the Accommodations sheet of License Register.xlsx (Records Archive > Permits > 2026 and Newer),
   which licenses.py on GitHub keeps, the same way oplicenses.js shows operator's licenses (Luke, Dec 31, 2026:
   "yes" to an Accommodations section in line with dog and operator's licenses). The hub never edits the register.
   Each button saves a small note, request-<application>-<time>.json, in 2026 and Newer > License Applications >
   Requests, then asks Make to run the "Portal sync" scenario (6840394). That starts sync.yml, and licenses.yml
   starts alongside it (workflow_run, requested). licenses.py applies the note, issues the permit once it's paid
   and both the Clerk and Treasurer validations are recorded (authorization number like 2027-01), emails the owner
   the approved form, and files the note in Requests/Processed with its result ("done: ...", "refused: ...").
   Notes: mark-paid (payment_type Cash / Check, payment_date, check_number),
          check-done (check clerk_validated or treasurer_validated, date, initials),
          resend (email the approved form again), remake (make the approved form again, from Find an issued permit),
          mailed (date): the formal copy was mailed (Dec 31, 2026: To mail, like the dog section's hand-over).
          paper-application (fields, received, scan, files): a paper form typed in with "Paper application".
          It has no signature or certification: the owner signed the paper, and its scan is kept as the application.
   The Licenses tab's badge adds the count here (event "wch-lic-count" with type "accommodations"). */
const M365 = "Microsoft 365", MAKE = "Make";
const ACC = {
  drive: "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67",   // Records Archive > Permits
  folder: "01UVO6XCVLY4R3PXUMV5GLY374QI4OB437",     // 2026 and Newer
  registerName: "License Register.xlsx",
  appsName: "License Applications", requestsName: "Requests", processedName: "Processed",
  sheet: "Accommodations",                          // sheet in License Register.xlsx (license_types.py "sheet")
  checks: [["clerk_validated", "Clerk validation"], ["treasurer_validated", "Treasurer validation"]],   // license_types.py "checks" for accommodations
  registerUrl: "https://townofwinchester54557.sharepoint.com/sites/RecordsArchive/Permits/2026%20and%20Newer/License%20Register.xlsx",
  makeScenario: 6840394,                            // "Portal sync - hourly at :45"
  tz: "America/Chicago",
  slowRefreshMs: 120000, fastRefreshMs: 15000,
  giveUpMs: 6 * 60000,
  forgetMs: 3 * 3600000,
  recentDays: 60,
  scanMaxBytes: 3145728,
  paperMaxAgeDays: 366,
  orgs: ["Sole proprietorship", "Partnership", "Corporation", "LLC"],   // license_types.py legal_org
  marketplace: ["Yes", "No", "Sometimes"],
  // the three copies the paper form asks for (license_types.py "attachments", all required)
  copies: [["seller_permit_copy", "Copy of the Wisconsin Seller Permit"],
           ["trh_permit_copy", "Copy of the Vilas County Tourist Rooming House Permit (or its application)"],
           ["trh_license_copy", "Copy of the Vilas County Tourist Rooming House License (or its application)"]],
};
const OPL = ACC;   // the reading and saving code below is shared with oplicenses.js
const PENDING_KEY = "wchAccPending", IDS_KEY = "wchAccIds";
// STR-261231-07 from Dec 31, 2026 (Luke: "STR-xxxxxx-xx instead of ACC"); the older ACC-20261227-07 and ACC-20261218-AB12 stay valid
const ID_RE = /^(?:STR-\d{6}-\d{2,3}|ACC-(?:\d{8}-(?:\d{2,3}|[A-Z0-9]{4})|\d{6}-(?:\d{2,3}|[A-Z]{2})))$/;
const ROW_START = /^(?:STR|ACC)-[A-Za-z0-9-]+\t/;
// No online payment for anything Short Term Rental (Luke, Dec 31, 2026): cash or check, mailed or dropped off.
const PAY = [["Cash", "Cash"], ["Check", "Check"]];

const $ = (s, root=document) => root.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const low = v => String(v || "").trim().toLowerCase();
function https(u){ return /^https:\/\/[^\s"<>]+$/.test(String(u || "").trim()) ? String(u).trim() : ""; }
function todayISO(d){ return new Intl.DateTimeFormat("en-CA", { timeZone:ACC.tz, year:"numeric", month:"2-digit", day:"2-digit" }).format(d || new Date()); }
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
function period(r){ const y = parseInt(plain(r.license_year), 10); return y > 2000 ? String(y) : ""; }   // calendar-year permits

const st = { mcp:null, rows:null, ids:loadJSON(IDS_KEY), err:null, setup:false, loadedAt:0, loading:false, timer:null,
             pending:loadJSON(PENDING_KEY), open:{}, forms:{}, msgs:{}, confirm:{}, recentOpen:false };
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
      if(ROW_START.test(line)) rows.push(line.split("\t"));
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
  st.loading = true; const btn = $("#accRefresh"); if(btn){ btn.disabled = true; btn.textContent = "Refreshing…"; }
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
  if(p.kind === "mailed") return !!plain(r.mailed);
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
  for(const [c, label] of ACC.checks) if(!plain(r[c]) && !pendingFor(r, "check-done", c)) out.push(label.toLowerCase());
  return out;
}
const pkey = (id, kind, check) => id + ":" + kind + (kind === "check-done" && check ? ":" + check : "");
function pendingFor(r, kind, check){ const p = st.pending[pkey(r.application_id, kind, check)]; return p && !p.result ? p : null; }
function classify(){
  const out = { waiting:[], issuing:[], mail:[], recent:[] };
  const cutoff = Date.now() - ACC.recentDays * 86400000;
  for(const r of st.rows || []){
    if(closed(r)) continue;
    if(issued(r)){
      const d = parseDate(r.issued_date);
      if(!plain(r.license_sent) || pendingFor(r, "resend")) out.issuing.push(r);
      else if(!plain(r.mailed) && !pendingFor(r, "mailed")) out.mail.push(r);   // the formal copy still to print and mail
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
  add("", r.application_id); add("Applied", dayText(r.submitted)); add("Fee", money(r.fee)); add("License year", period(r));
  if(plain(r.application_type)) add("", plain(r.application_type));
  if(plain(r.authorization_number)) add("No.", plain(r.authorization_number));
  if(low(r.source) === "paper") add("", "Paper");
  return m;
}
function who(r){
  const h = el("p", "lic-who", plain(r.property_name) || "(no property name)"); h.id = "acc-" + r.application_id; h.tabIndex = -1;
  const more = [plain(r.property_address), plain(r.owner_name)].filter(Boolean).join(" · ");
  if(more) h.append(el("span", "dog", " · " + more));
  return h;
}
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
  for(const [c, label] of ACC.checks){
    const pc = pendingFor(r, "check-done", c);
    if(plain(r[c])) chip(label + " done " + plain(r[c]), "ok");
    else chip(pc ? label + " saved, waiting for the run" : label + " not recorded", pc ? null : "warn");
  }
  return f;
}
function pendingLine(r){
  const lines = [];
  const keys = ["mark-paid", "resend", "mailed"].map(k => pkey(r.application_id, k))
    .concat(ACC.checks.map(([c]) => pkey(r.application_id, "check-done", c)));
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
function focusId(id){ setTimeout(() => { const n = document.getElementById(id); if(n) n.focus({ preventScroll:false }); }, 0); }
function linkBtn(url, text){ const a = el("a", "btn ghost", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; }

function payForm(r){
  const id = r.application_id, key = "pay-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Mark paid for " + (plain(r.property_name) || id));
  const fs = el("fieldset"); fs.append(el("legend", null, "Paid by"));
  const name = "accpm-" + id;
  for(const [val, label] of PAY){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = val; rb.id = "accpm-" + id + "-" + val; lab.append(rb, document.createTextNode(label)); fs.append(lab); }
  const row = el("div", "row");
  const ckF = el("label", "field"); ckF.append(el("span", null, "Check number"));
  const ck = el("input"); ck.type = "text"; ck.inputMode = "numeric"; ck.autocomplete = "off"; ck.maxLength = 12; ck.id = "accck-" + id; ckF.append(ck); ckF.hidden = true;
  const dF = el("label", "field"); dF.append(el("span", null, "Payment date"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "accdt-" + id; dF.append(dt);
  row.append(ckF, dF);
  const fee = money(r.fee); if(fee) row.append(el("p", "help", "Fee due: " + fee));
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Mark paid"); go.type = "submit"; go.id = "accgo-" + id;
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(fs, row, err, acts);
  const method = () => (box.querySelector("input[name='" + name + "']:checked") || {}).value || "";
  box.addEventListener("change", () => { ckF.hidden = method() !== "Check"; });
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("accpay-" + id); });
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
    render(); schedule(); focusId("acc-" + id);
  });
  setTimeout(() => { const f = box.querySelector("input"); if(f && box.isConnected) f.focus(); }, 0);
  st.forms[key] = box; return box;
}
function checkForm(r, col){
  const id = r.application_id, key = "chk-" + col + "-" + id, label = (ACC.checks.find(x => x[0] === col) || [col, col])[1];
  const treas = col === "treasurer_validated";
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", label + " for " + (plain(r.property_name) || id));
  box.append(el("p", "help", treas ? "Record the Treasurer's review once they've looked it over. Use the Treasurer's initials."
                                   : "Check that the application is complete and the three copies are attached. This records that you've reviewed it."));
  const row = el("div", "row");
  const dF = el("label", "field"); dF.append(el("span", null, "Date reviewed"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "accdone-" + col + "-" + id; dF.append(dt);
  const iF = el("label", "field"); iF.append(el("span", null, treas ? "Treasurer's initials" : "Your initials"));
  const ini = el("input"); ini.type = "text"; ini.maxLength = 4; ini.autocomplete = "off"; ini.id = "accini-" + col + "-" + id; ini.required = true; ini.setAttribute("aria-required", "true"); ini.style.width = "6em"; iF.append(ini);
  row.append(dF, iF);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const verb = "Record " + label.toLowerCase();
  const go = el("button", null, verb); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(row, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("accchk-" + col + "-" + id); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const d = dt.value, i = ini.value.trim().toUpperCase();
    let problem = "", at = null;
    if(!/^\d{4}-\d{2}-\d{2}$/.test(d)){ problem = "Enter the date it was reviewed."; at = dt; }
    else if(d > todayISO()){ problem = "The date can't be in the future."; at = dt; }
    else if(!i){ problem = "Enter the initials."; at = ini; }
    else if(!/^[A-Z]{1,4}$/.test(i)){ problem = "Initials should be 1 to 4 letters."; at = ini; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("check-done", r, { check:col, date:d, initials:i });
    go.disabled = no.disabled = false; go.textContent = verb;
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    st.msgs[id] = { cls:"ok", text:label + " saved. The register updates within a few minutes." };
    render(); schedule(); focusId("acc-" + id);
  });
  setTimeout(() => { if(box.isConnected) dt.focus(); }, 0);
  st.forms[key] = box; return box;
}

function waitingCard(r){
  const id = r.application_id;
  const c = el("article", "lic-card"); c.id = "acccard-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r), chips(r));
  if(plain(r.notes)) c.append(el("p", "lic-text", "Owner's note: " + plain(r.notes)));
  const openChk = ACC.checks.find(([col]) => st.open["chk-" + col + "-" + id]);
  if(st.open["pay-" + id]) c.append(payForm(r));
  else if(openChk) c.append(checkForm(r, openChk[0]));
  else {
    const acts = el("div", "lic-acts");
    if(!paid(r) && !pendingFor(r, "mark-paid")){
      const b = el("button", null, "Mark paid…"); b.type = "button"; b.id = "accpay-" + id; b.disabled = !st.mcp;
      b.addEventListener("click", () => { st.open["pay-" + id] = true; delete st.msgs[id]; render(); }); acts.append(b);
    }
    for(const [col, label] of ACC.checks) if(!plain(r[col]) && !pendingFor(r, "check-done", col)){
      const b = el("button", paid(r) ? null : "ghost", label + "…");
      b.type = "button"; b.id = "accchk-" + col + "-" + id; b.disabled = !st.mcp;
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
  const c = el("article", "lic-card"); c.id = "acccard-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r), chips(r));
  const bad = pendingLine(r);
  if(!bad.length) c.append(el("p", "msg", issued(r) ? "Approved. The license and the approved form are being emailed to the owner on the license run." : "Paid and both validations recorded. The next license run gives it a license number and emails the owner the approved form."));
  for(const [cls, t] of bad) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}
/* ---------- To mail: the formal copy, like the dog section's hand-over cards (Luke, Dec 31, 2026) ----------
   After the license is emailed, it waits here until the Clerk prints it, stamps the Town seal in the blank space
   at the bottom left, mails it, and records the date ("mailed" note; licenses.py fills the mailed column). */
function licenseUrl(r){ return https(r.license_pdf) || ""; }
function mailCard(r){
  const id = r.application_id, key = "mailed-" + id;
  const c = el("article", "lic-card"); c.id = "accmail-" + id;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r));
  const f = el("div", "lic-flags"); const chip = (t, k) => f.append(el("span", "chip" + (k ? " " + k : ""), t));
  chip("Emailed " + dayText(r.license_sent), "ok");
  const addr = plain(r.owner_mailing);
  chip(addr ? "Mail to " + [plain(r.owner_name), addr].filter(Boolean).join(", ") : "No mailing address on the application", addr ? null : "warn");
  c.append(f);
  if(st.open[key]) c.append(mailedForm(r));
  else {
    const acts = el("div", "lic-acts");
    const u = licenseUrl(r);
    if(u){ const pl = linkBtn(u, "Print license ↗"); pl.id = "accprint-" + id; acts.append(pl); }
    if(window.wchEnvelope && addr) acts.append(window.wchEnvelope.link({ size:"9x13", name:plain(r.owner_name), address:window.wchEnvelope.split(addr) }));   // envelope.js: 9 x 13 clasp
    const b = el("button", null, "Mark as mailed…"); b.type = "button"; b.id = "accmailedbtn-" + id; b.disabled = !st.mcp;
    b.addEventListener("click", () => { st.open[key] = true; delete st.msgs[id]; render(); });
    acts.append(b); c.append(acts);
    if(!u) c.append(el("p", "msg warn", "The license PDF link isn't in the register yet. Use Reprint license to make it again, then Refresh."));
    else c.append(el("p", "lic-text", "Print on letter paper, landscape, and stamp the Town seal in the blank space at the bottom left."));
  }
  for(const [cls, t] of pendingLine(r)) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}
function mailedForm(r){
  const id = r.application_id, key = "mailed-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Mark as mailed for " + (plain(r.property_name) || id));
  const row = el("div", "row");
  const dF = el("label", "field"); dF.append(el("span", null, "Date mailed"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "accmailed-date-" + id; dF.append(dt);
  row.append(dF);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Record mailed"); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(row, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("accmailedbtn-" + id); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const d = dt.value;
    let problem = "";
    if(!/^\d{4}-\d{2}-\d{2}$/.test(d)) problem = "Enter the date.";
    else if(d > todayISO()) problem = "The date can't be in the future.";
    if(problem){ err.textContent = problem; err.hidden = false; dt.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("mailed", r, { date:d });
    go.disabled = no.disabled = false; go.textContent = "Record mailed";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    st.msgs[id] = { cls:"ok", text:"Saved. The register updates within a few minutes." };
    render(); schedule(); focusId("acc-" + id);
  });
  setTimeout(() => { if(box.isConnected) dt.focus(); }, 0);
  st.forms[key] = box; return box;
}
function recentList(rows){
  const d = el("details", "lic-recent"); d.append(el("summary", null, "Recently approved (" + rows.length + ")"));
  const ul = el("ul");
  for(const r of rows){
    const id = r.application_id, key = "resend-" + id;
    const li = el("li");
    li.append(el("span", "grow", [plain(r.authorization_number), plain(r.property_name), plain(r.owner_name)].filter(Boolean).join(" · ")),
              el("span", "help", "Approved " + dayText(r.issued_date) + (plain(r.mailed) ? " · " + plain(r.mailed).replace(/(\d{4}-\d{2}-\d{2})$/, (m) => dayText(m)) : "") + (plain(r.expires) ? " · ends " + dayText(r.expires) : "")));
    const lu = licenseUrl(r); if(lu){ const a = el("a", null, "License ↗"); a.href = lu; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
    const u = https(r.issued_pdf); if(u){ const a = el("a", null, "Approved form ↗"); a.href = u; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
    const to = plain(r.owner_email), canResend = /@/.test(to) && plain(r.license_sent);
    if(canResend && st.confirm[key]){
      const yes = el("button", null, "Email it again to " + to); yes.type = "button"; yes.id = "accyes-" + id; yes.disabled = !st.mcp;
      yes.addEventListener("click", async () => {
        yes.disabled = true; yes.textContent = "Saving…";
        const res = await sendNote("resend", r, {});
        delete st.confirm[key];
        st.msgs["re-" + id] = res.ok ? { cls:"ok", text:"Saved. The approved form is emailed again on the license run." } : { cls:"bad", text:res.why };
        render(); schedule(); focusId(key);
      });
      const no = el("button", "ghost", "Cancel"); no.type = "button";
      no.addEventListener("click", () => { delete st.confirm[key]; render(); focusId(key); });
      li.append(yes, no);
    } else if(canResend){
      const b = el("button", "ghost", "Re-send approved form"); b.type = "button"; b.id = key; b.disabled = !st.mcp;
      b.addEventListener("click", () => { st.confirm[key] = true; delete st.msgs["re-" + id]; render(); focusId("accyes-" + id); });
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
  // STR-YYMMDD-NN, the same shape the website form makes (Luke, Dec 31 2026; two digits at the end, Dec 27 2026)
  const head = "STR-" + received.slice(2, 4) + received.slice(5, 7) + received.slice(8, 10) + "-";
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
    if(file.size > OPL.scanMaxBytes) throw new Error("That PDF is over 3 MB. Scan it as a photo (JPG) or at a lower resolution, or save it in the Accommodations folder yourself.");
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
  const box = el("form", "lic-pay"); box.id = "accPaperForm"; box.noValidate = true; box.setAttribute("aria-label", "Add a paper application");
  box.append(el("p", "help", "Type in what the owner wrote on the paper form. There's no signature or certification here: they signed the paper form, and its scan is kept as the application."));
  const inp = {};
  const text = (n, label, max, opt, type) => {
    const i = el("input"); i.type = type || "text"; i.maxLength = max; i.autocomplete = "off"; i.id = "accp-" + n; i.name = n; inp[n] = i;
    const f = el("label", "field"); const sp = el("span", null, label); if(opt) sp.append(el("em", "opt", " (optional)")); f.append(sp, i); return f;
  };
  const radios = (n, legend, values) => {
    const fs = el("fieldset"); fs.id = "accp-" + n; fs.append(el("legend", null, legend));
    for(const v of values){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = "accp-" + n; rb.value = v; rb.id = "accp-" + n + "-" + v.replace(/\W+/g, ""); lab.append(rb, document.createTextNode(v)); fs.append(lab); }
    return fs;
  };
  const val = n => (box.querySelector("input[name='accp-" + n + "']:checked") || {}).value || "";
  const r1 = el("div", "row");
  const recF = text("received", "Date the office received it", 10, false, "date"); inp.received.value = todayISO(); inp.received.max = todayISO();
  r1.append(recF);
  const kind = radios("application_type", "New license or renewal", ["New", "Renewal"]);
  const r2 = el("div", "row");
  r2.append(text("property_name", "Name of property to be rented", 120), text("property_address", "Physical address of rental property", 200));
  const r3 = el("div", "row");
  r3.append(text("owner_name", "Name of owner", 120), text("owner_mailing", "Mailing address of owner", 200));
  const r4 = el("div", "row");
  r4.append(text("owner_phone", "Phone number of owner", 30, false, "tel"), text("owner_email", "Email address of owner", 120, false, "email"));
  const emHelp = el("p", "help", "The approved form is emailed to this address.");
  const org = radios("legal_org", "Legal organization", ACC.orgs);
  const r5 = el("div", "row");
  r5.append(text("seller_permit", "Wisconsin Seller Permit number", 40), text("trh_permit", "Tourist Rooming House Permit number", 40), text("trh_license", "Tourist Rooming House License number", 40));
  const mkt = radios("marketplace", "Uses a marketplace", ACC.marketplace);
  const mktF = text("marketplaces", "Which companies", 200, true);
  const agentLab = el("label"); const sameAgent = el("input"); sameAgent.type = "checkbox"; sameAgent.id = "accp-same_agent"; agentLab.append(sameAgent, document.createTextNode("The owner is the resident agent"));
  const r6 = el("div", "row");
  r6.append(text("agent_name", "Name of resident agent", 120), text("agent_address", "Address of resident agent", 200));
  const r7 = el("div", "row");
  r7.append(text("agent_phone", "Phone number of resident agent", 30, false, "tel"), text("agent_email", "Email address of resident agent", 120, true, "email"));
  const pay = radios("pay_plan", "How they'll pay", ["Mail", "Drop off"]);
  const notes = el("textarea"); notes.id = "accp-notes"; notes.maxLength = 500; notes.rows = 2; inp.notes = notes;
  const nF = el("label", "field"); const nsp = el("span", null, "Notes for the Clerk"); nsp.append(el("em", "opt", " (optional)")); nF.append(nsp, notes);
  const fileIn = (n, label) => { const i = el("input"); i.type = "file"; i.accept = "image/*,.pdf,application/pdf"; i.id = "accp-" + n; i.required = true; i.setAttribute("aria-required", "true");
    const f = el("label", "field"); f.append(el("span", null, label), i); const w = el("div", "lic-filebox"); w.append(f, chosenFile(i)); return [i, w]; };
  const [scan, sF] = fileIn("scan", "Scan of the signed paper form");
  const copies = ACC.copies.map(([k, label]) => { const [i, w] = fileIn(k, label); return { k, label, i, w }; });
  const sHelp = el("p", "help", "Photos or PDFs, up to 3 MB each. Bigger photos are shrunk to fit. For a bigger PDF, scan it again at a lower resolution or take a photo of it instead.");
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Add application"); go.type = "submit"; go.id = "accp-go";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no);
  box.append(r1, kind, r2, r3, r4, emHelp, org, r5, mkt, mktF, agentLab, r6, r7, pay, nF, sF, ...copies.map(c => c.w), sHelp, err, acts);
  const syncAgent = () => {
    const same = sameAgent.checked;
    r6.hidden = r7.hidden = same;
  };
  const syncMkt = () => { mktF.hidden = val("marketplace") === "No" || !val("marketplace"); };
  box.addEventListener("change", () => { syncAgent(); syncMkt(); });
  syncAgent(); syncMkt();
  const close = () => { delete st.open.paper; delete st.forms.paper; render(); focusId("accPaperOpen"); };
  no.addEventListener("click", close);
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const v = {}; for(const [n, i] of Object.entries(inp)) v[n] = i.value.trim();
    const same = sameAgent.checked;
    if(same){ v.agent_name = v.owner_name; v.agent_address = v.owner_mailing; v.agent_phone = v.owner_phone; v.agent_email = v.owner_email; }
    const today = todayISO(), bad = [];
    const phoneOk = p => /^[0-9()+.\- x]{7,30}$/.test(p), mailOk = m => /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(m);
    if(!/^\d{4}-\d{2}-\d{2}$/.test(v.received)) bad.push([inp.received, "Enter the date the office received it."]);
    else if(v.received > today) bad.push([inp.received, "The received date can't be in the future."]);
    else if(daysBetween(v.received, today) > ACC.paperMaxAgeDays) bad.push([inp.received, "The received date is more than a year ago. Check the year."]);
    if(!val("application_type")) bad.push([kind.querySelector("input"), "Choose New or Renewal."]);
    if(!v.property_name) bad.push([inp.property_name, "Enter the name of the property."]);
    if(!v.property_address) bad.push([inp.property_address, "Enter the property's address."]);
    if(!v.owner_name) bad.push([inp.owner_name, "Enter the owner's name."]);
    if(!v.owner_mailing) bad.push([inp.owner_mailing, "Enter the owner's mailing address."]);
    if(!phoneOk(v.owner_phone)) bad.push([inp.owner_phone, "Enter the owner's phone number, like 715-555-0123."]);
    if(!mailOk(v.owner_email)) bad.push([inp.owner_email, "Enter the owner's email address. The approved form is emailed there."]);
    if(!val("legal_org")) bad.push([org.querySelector("input"), "Choose the legal organization."]);
    if(!v.seller_permit) bad.push([inp.seller_permit, "Enter the Wisconsin Seller Permit number."]);
    if(!v.trh_permit) bad.push([inp.trh_permit, "Enter the Tourist Rooming House Permit number."]);
    if(!v.trh_license) bad.push([inp.trh_license, "Enter the Tourist Rooming House License number."]);
    if(!val("marketplace")) bad.push([mkt.querySelector("input"), "Choose whether they use a marketplace."]);
    if(!same){
      if(!v.agent_name) bad.push([inp.agent_name, "Enter the resident agent's name, or check that the owner is the agent."]);
      if(!v.agent_address) bad.push([inp.agent_address, "Enter the resident agent's address."]);
      if(!phoneOk(v.agent_phone)) bad.push([inp.agent_phone, "Enter the resident agent's phone number."]);
      if(v.agent_email && !mailOk(v.agent_email)) bad.push([inp.agent_email, "Enter just an email address, like name@example.com."]);
    }
    const file = scan.files && scan.files[0];
    if(!file) bad.push([scan, "Add the scan of the signed paper form."]);
    for(const c of copies) if(!(c.i.files && c.i.files[0])) bad.push([c.i, "Add the " + c.label.charAt(0).toLowerCase() + c.label.slice(1) + "."]);
    if(bad.length){ err.textContent = bad.length > 1 ? bad[0][1] + " (" + (bad.length - 1) + " more to fix)" : bad[0][1]; err.hidden = false; bad[0][0].focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true;
    const id = paperId(v.received), stamp = Date.now();
    let scanName = "", at = scan; const files = {};
    try{
      go.textContent = "Uploading the scan…";
      const sc = await shrinkScan(file);
      scanName = "paper-" + id + "-" + stamp + "." + sc.ext;
      let up = await uploadFile(scanName, sc.blob, (i, n) => { go.textContent = "Uploading the scan (" + i + " of " + n + ")…"; });
      if(up.err) throw new Error("Nothing was saved. " + errText(M365, up.err, "save to SharePoint"));
      for(const c of copies){
        at = c.i; go.textContent = "Uploading copies…";
        const cc = await shrinkScan(c.i.files[0]);
        const nm = "paper-" + id + "-" + stamp + "-" + c.k + "." + cc.ext;
        up = await uploadFile(nm, cc.blob, (i, n) => { go.textContent = "Uploading copies (" + i + " of " + n + ")…"; });
        if(up.err) throw new Error("The application wasn't added. " + errText(M365, up.err, "save to SharePoint"));
        files[c.k] = nm;
      }
    }catch(x){ go.disabled = no.disabled = false; go.textContent = "Add application"; err.textContent = x.message || "A file couldn't be uploaded."; err.hidden = false; at.focus(); return; }
    go.textContent = "Saving…";
    const year = String(+v.received.slice(0, 4) + (v.received.slice(5) >= "12-01" ? 1 : 0));   // permits applied for from Dec 1 are for next year (license_types.py next_year_from)
    const fields = { license_year:year, application_type:val("application_type"), property_name:v.property_name, property_address:v.property_address,
                     owner_name:v.owner_name, owner_mailing:v.owner_mailing, owner_email:v.owner_email, owner_phone:v.owner_phone,
                     legal_org:val("legal_org"), seller_permit:v.seller_permit, trh_permit:v.trh_permit, trh_license:v.trh_license,
                     marketplace:val("marketplace"), marketplaces: val("marketplace") === "No" ? "" : v.marketplaces,
                     agent_name:v.agent_name, agent_address:v.agent_address, agent_phone:v.agent_phone, agent_email:v.agent_email,
                     pay_plan:val("pay_plan"), notes:v.notes };
    const res = await sendNote("paper-application", { application_id:id }, { received:v.received, fields, scan:scanName, files });
    go.disabled = no.disabled = false; go.textContent = "Add application";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open.paper; delete st.forms.paper;
    render(); schedule(); focusId("accPaperOpen");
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
      const m = / as ((?:STR|ACC)-[A-Z0-9-]+)$/.exec(p.result), as = m && m[1] !== p.id ? m[1] : "";
      out.push(["ok", as ? "Added as " + as + " (" + p.id + " was already taken). It's under Waiting on you." : p.id + " was added. It's under Waiting on you."]);
    }
    else if(p.runNote) out.push(["warn", p.id + ": " + p.runNote]);
    else if(p.late) out.push(["warn", p.id + " is saved, but the license run hasn't picked it up yet. It will on the next run (the hourly portal sync at :45 is the backup)."]);
    else out.push(["ok", "Paper application " + p.id + " saved. It shows under Waiting on you within a few minutes."]);
  }
  return out;
}
function renderPaper(){
  const box = $("#accPaper"), btn = $("#accPaperOpen"); if(!box) return;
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

/* ---------- Find an issued permit (any date) and make it again: window.wchLicFind in licenses.js ---------- */
/* ---------- Find an issued permit (any date) and make it again: window.wchLicFind in licenses.js ---------- */
/* A remake note isn't kept in st.pending: it changes nothing the register shows, so the find box follows it itself. */
async function saveRemake(r){
  const id = r.application_id, stamp = Date.now(), file = "request-" + id + "-" + stamp + ".json";
  const note = { kind:"remake", application_id:id, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
    _help:"Saved by the Clerk Hub's Find an issued license. licenses.py makes the license and the approved form again (no email, no Teams post) and files this in Processed." };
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
    key:"acc", rows, state: st.find = st.find || {}, what:"license", keeps:"license number and dates", ready: !!st.mcp && ready(),
    help:"Every approved Short Term Rental License, not only recent ones. Search by property, owner, license number or application number.",
    hay: r => [plain(r.authorization_number), plain(r.property_name), plain(r.property_address), plain(r.owner_name), r.application_id, period(r)].join(" "),
    title: r => [plain(r.authorization_number), plain(r.property_name), plain(r.owner_name)].filter(Boolean).join(" · "),
    sub: r => ["Approved " + dayText(r.issued_date), plain(r.expires) ? "ends " + dayText(r.expires) : ""].filter(Boolean).join(" · "),
    link: r => licenseUrl(r) ? { href:licenseUrl(r), label:"License ↗" } : https(r.issued_pdf) ? { href:https(r.issued_pdf), label:"Approved form ↗" } : null,
    why: r => plain(r.license_sent) ? "" : "Still being approved; the form is made on the next run.",
    save: saveRemake, check: remakeResult, rerender: render,
  });
}
function render(){
  const body = $("#accBody"), notice = $("#accNotice"); if(!body) return;
  const act = document.activeElement, actId = act && act.id && (body.contains(act) || ($("#accPaper") || body).contains(act)) ? act.id : null;
  body.textContent = ""; notice.hidden = true; notice.textContent = "";
  renderPaper();
  const say = (t, retry) => { notice.hidden = false; notice.append(el("span", null, t)); if(retry){ const b = el("button", null, "Allow and load"); b.type = "button"; b.addEventListener("click", load); notice.append(b); } };
  if(!st.mcp){ say("Open this hub inside Claude (the app or claude.ai) to see Short Term Rental licenses."); return badge(null); }
  if(st.setup){ body.append(el("p", "lic-empty", "Short Term Rental licenses aren't running yet. The register and its folders are made on the first license run on GitHub (licenses.yml).")); return badge(null); }
  if(st.err && !st.rows){
    say(st.err === "format" ? "License Register.xlsx didn't read as expected (no Accommodations sheet with application_id). Has the sheet or a column been renamed?" : errText(M365, st.err, "read License Register.xlsx"),
        st.err === "approval_required" || st.err === "not_in_manifest");
    return badge(null);
  }
  if(!st.rows){ body.append(el("p", "lic-empty", "Loading License Register.xlsx…")); return badge(null); }
  if(st.err) say("Couldn't refresh just now (" + errText(M365, st.err, "read the register") + ") Showing what was read at " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) + ".");
  $("#accWhen").textContent = "Updated " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" });
  const c = classify();
  body.append(c.waiting.length ? section("Waiting on you", "Mark the payment, and record your validation and the Treasurer's. Once all three are in, the license gets its license number and the owner is emailed the approved form.", c.waiting.map(waitingCard))
                               : section("Waiting on you", null, [el("p", "lic-empty", "No Short Term Rental license applications are waiting.")], 0));
  if(c.issuing.length) body.append(section("Being approved", null, c.issuing.map(issuingCard)));
  body.append(c.mail.length ? section("To mail", "Approved and emailed. Print the license, stamp the Town seal, mail it in a 9×13 envelope, then mark it mailed.", c.mail.map(mailCard))
                            : section("To mail", null, [el("p", "lic-empty", "No Short Term Rental licenses are waiting to be mailed.")], 0));
  if(c.recent.length) body.append(recentList(c.recent));
  if(window.wchLicFind){ body.prepend(findBox()); if(window.wchLicReprintButton) window.wchLicReprintButton("acc", $("#accSection"), st.find = st.find || {}, render); }
  if(actId){ const back = document.getElementById(actId); if(back) back.focus({ preventScroll:true }); }
  badge(c.waiting.length + c.mail.length);
}
function badge(n){ (window.wchLicCounts = window.wchLicCounts || {}).accommodations = n || 0; window.dispatchEvent(new CustomEvent("wch-lic-count", { detail: { type:"accommodations", n: n || 0 } })); }

/* ---------- boot ---------- */
(function inject(){
  const panel = document.getElementById("panel-licenses");
  if(!panel || document.getElementById("accSection")) return;
  const s = el("section", "opl"); s.id = "accSection"; s.setAttribute("aria-labelledby", "accTitle");
  s.dataset.licType = "accommodations"; s.dataset.licLabel = "Short Term Rental";   // licswitch.js makes a switch button from these
  const head = el("div", "lic-head"); const h2 = el("h2", null, "Short Term Rental licenses"); h2.id = "accTitle";
  const tools = el("div", "lic-tools"); const when = el("span"); when.id = "accWhen"; when.setAttribute("aria-live", "polite");
  const rb = el("button", "ghost", "Refresh"); rb.type = "button"; rb.id = "accRefresh"; rb.addEventListener("click", load);
  const a = el("a", null, "Open the register ↗"); a.href = ACC.registerUrl; a.target = "_blank"; a.rel = "noopener";
  const pb = el("button", "ghost", "Paper application…"); pb.type = "button"; pb.id = "accPaperOpen"; pb.disabled = true;
  pb.setAttribute("aria-controls", "accPaper"); pb.setAttribute("aria-expanded", "false");
  pb.addEventListener("click", () => { if(st.open.paper){ delete st.open.paper; delete st.forms.paper; } else st.open.paper = true; render(); });
  tools.append(when, rb, pb, a); head.append(h2, tools);
  const notice = el("div", "notice"); notice.id = "accNotice"; notice.hidden = true;
  const paper = el("div", "opl-paper"); paper.id = "accPaper";
  const body = el("div"); body.id = "accBody";
  const help = el("p", "help", "Reads the Accommodations sheet of License Register.xlsx in SharePoint every 2 minutes while the hub is open. Each button saves a note in License Applications > Requests and asks Make to start the portal sync, which starts the license run on GitHub alongside it. The run updates the register and approves the license once it's paid and both validations are recorded, usually within a few minutes, then emails the owner the license and the approved form. Approved licenses then wait under To mail until you print, mail and mark them. If Make can't be reached, the hourly portal sync (at :45) picks the note up.");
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
window.__accTest = { findBox, listing, sheetRows, classify, needs, parseDate, period, st, load, ACC, paperId };
}
