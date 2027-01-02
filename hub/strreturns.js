{
/* ======================================================= Licenses tab: Short Term Rental quarterly returns
   Sits inside the Short Term Rental section (acclicenses.js), under the licenses (Luke, Jan 1, 2027: "let's build
   that out"). quarterly_returns.py on GitHub keeps everything in Records Archive > Internal Only > Short Term Rental
   Tax Returns: Quarterly Return Log.xlsx (one row per return) and returns-view.json (each license's quarters, returns
   whose license number isn't on record, and the results of the Hub's notes). The hub never edits the log.
   Each button saves a small note, note-<key>-<time>.json, in Hub notes, then asks Make to run the "Portal sync"
   scenario (6840394). That starts sync.yml, and quarterly_returns.yml starts alongside it (workflow_run, requested).
   quarterly_returns.py applies the note, files it in Hub notes > Processed and lists its result in returns-view.json.
   Notes (apply_note in quarterly_returns.py):
     paid (return_id, date, payment_note)           void (return_id, note)          note (return_id, note)
     paper (tax_year, quarter, license_number, business_name, total, received, note)
     stop_reminders / resume_reminders (license_quarter, note)                      attorney_sent (license_quarter)
   Returns are confidential (Ordinance 2026-08, Section VI.L). No Claude and no credits: reads and saves only. */
const M365 = "Microsoft 365", MAKE = "Make";
const QR = {
  drive: "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvhqPRIDWfviTIJqxqdg3_Hq",   // Records Archive > Shared Documents
  folder: "01UVO6XCUJ2S3LR5DZ5RGIOHRT5FVNOJRF",    // Internal Only > Short Term Rental Tax Returns
  names: { view:"returns-view.json", log:"Quarterly Return Log.xlsx", notes:"Hub notes" },
  ids: { view:"01UVO6XCXLGJAYVMSUQFCJBUMSRE5UIWXL", log:"01UVO6XCUNVSN6THF7QVGLWFNEHRKLDAK5", notes:"01UVO6XCWMJJSHJ566XBFIAQMHGN2DOYH7" },
  sheet: "Returns",
  folderUrl: "https://townofwinchester54557.sharepoint.com/sites/RecordsArchive/Shared%20Documents/Forms/AllItems.aspx?id=%2Fsites%2FRecordsArchive%2FShared%20Documents%2FInternal%20Only%2FShort%20Term%20Rental%20Tax%20Returns",
  makeScenario: 6840394,                           // "Portal sync - hourly at :45"
  tz: "America/Chicago",
  slowRefreshMs: 120000, fastRefreshMs: 15000, lateMs: 6 * 60000, forgetMs: 3 * 3600000,
  recentDays: 90, noteMax: 200,
};
const QID_RE = /^QTR-\d{8}-\d{2,3}$/;
const PEND_KEY = "wchQrPending";
// Paid by: the filer is asked for a check or money order; cash at Town Hall is taken too (Luke, Dec 31, 2026: mail or drop off only)
const PAY = [["Check", "Check"], ["Money order", "Money order"], ["Cash", "Cash"]];
const OPEN = ["Not filed", "Reminder 1 sent", "Reminder 2 sent", "Reminder 3 sent", "Attorney request drafted", "Attorney letter sent", "Reminders stopped"];

const $ = (s, root=document) => root.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const plain = v => String(v == null ? "" : v).replace(/^'/, "").trim();
const low = v => plain(v).toLowerCase();
function https(u){ return /^https:\/\/[^\s"<>]+$/.test(plain(u)) ? plain(u) : ""; }
function todayISO(d){ return new Intl.DateTimeFormat("en-CA", { timeZone:QR.tz, year:"numeric", month:"2-digit", day:"2-digit" }).format(d || new Date()); }
function parseDate(v){
  const t = plain(v); if(!t) return null;
  let m = /^(\d{4})-(\d{2})-(\d{2})/.exec(t); if(m) return new Date(+m[1], +m[2]-1, +m[3]);
  m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(t); if(m) return new Date(+m[3], +m[1]-1, +m[2]);
  if(/^\d{5}(\.\d+)?$/.test(t)){ const d = new Date(Date.UTC(1899, 11, 30) + parseFloat(t) * 86400000); return new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()); }
  return null;
}
function dayText(v){ const d = parseDate(v); return d ? d.toLocaleDateString([], { month:"short", day:"numeric", year:"numeric" }) : plain(v); }
function num(v){ const n = parseFloat(plain(v).replace(/[$,]/g, "")); return isFinite(n) ? n : null; }
function money(v){ const n = num(v); return n == null ? "" : "$" + n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
const ORD = ["", "1st", "2nd", "3rd", "4th"];
function qLabel(year, q){ return (ORD[+q] || q) + " quarter " + year; }
function keyPart(v){ return plain(v).replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 60); }

const st = { mcp:null, view:null, rows:null, err:null, loadedAt:0, loading:false, timer:null,
             pending:loadJSON(PEND_KEY), open:{}, forms:{}, msgs:{}, confirm:{} };
function loadJSON(k){ try{ const v = JSON.parse(localStorage.getItem(k) || "{}"); return v && typeof v === "object" ? v : {}; }catch(e){ return {}; } }
function saveJSON(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

/* ---------- reading ---------- */
function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out.join("\n");
}
function listing(text){
  const out = [], re = /(.+?) \((file|folder), [\d,]+ bytes\) (file:\/\/\/[A-Za-z0-9!_-]+\/([A-Z0-9]{34}))/g; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], uri:m[3], id:m[4] });
  return out;
}
/* returns-view.json as read_resource gives it: the JSON itself, maybe with a line before or after it. */
function viewOf(text){
  const t = String(text || ""), a = t.indexOf("{"), b = t.lastIndexOf("}");
  if(a < 0 || b < a) return null;
  try{ const j = JSON.parse(t.slice(a, b + 1)); return j && typeof j === "object" && Array.isArray(j.licenses) ? j : null; }catch(e){ return null; }
}
/* The Returns sheet of the log: "## Sheet: Returns — ..." then tab-separated rows. A cell with a line break
   (notes) goes on the next line, so a row starts only on a line that begins with a return number. */
function logRows(text){
  const parts = String(text || "").split(/^## Sheet: /m).slice(1);
  for(const part of parts){
    const nl = part.indexOf("\n");
    if(part.slice(0, nl).replace(/\s+—.*$/, "").trim() !== QR.sheet) continue;
    const lines = part.slice(nl + 1).split("\n");
    const end = lines.findIndex(l => /^(Formulas\b|\[(Sheets|truncated)|## )/.test(l));
    const body = end >= 0 ? lines.slice(0, end) : lines;
    while(body.length && !body[0].trim()) body.shift();
    if(!body.length) return null;
    const H = body[0].split("\t").map(h => h.trim());
    if(!H.includes("return_id")) return null;
    const rows = [];
    for(const line of body.slice(1)){
      if(/^\[\d+ empty rows?\]$/.test(line.trim())) continue;
      if(/^QTR-[0-9-]+\t/.test(line)) rows.push(line.split("\t"));
      else if(rows.length && line !== ""){ const r = rows[rows.length-1]; const bits = line.split("\t"); r[r.length-1] += "\n" + bits[0]; r.push(...bits.slice(1)); }
    }
    return rows.map(c => { const o = {}; H.forEach((h, i) => o[h] = (c[i] || "").trim()); return o; }).filter(r => QID_RE.test(r.return_id));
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
const read = id => call(M365, "read_resource", { uri:"file:///" + QR.drive + "/" + id });
/* If a saved id stops working (a file made again), find the three by name. */
async function findIds(){
  const r = await read(QR.folder); if(r.err) return r.err;
  const items = listing(textsOf(r.result));
  for(const [k, name] of Object.entries(QR.names)){ const it = items.find(i => i.name === name); if(it) QR.ids[k] = it.id; }
  return null;
}
async function readBoth(){
  const [v, l] = await Promise.all([read(QR.ids.view), read(QR.ids.log)]);
  return { v, l };
}
async function load(){
  if(!st.mcp || st.loading) return;
  st.loading = true; const btn = $("#qrRefresh"); if(btn){ btn.disabled = true; btn.textContent = "Refreshing…"; }
  try{
    let { v, l } = await readBoth();
    if((v.err === "tool_error" || l.err === "tool_error") && !(await findIds())) ({ v, l } = await readBoth());
    if(v.err || l.err){ st.err = v.err || l.err; }
    else {
      const view = viewOf(textsOf(v.result)), rows = logRows(textsOf(l.result));
      if(!view || !rows){ st.err = !view ? "view" : "log"; }
      else { st.err = null; st.view = view; st.rows = rows; st.loadedAt = Date.now(); settle(); }
    }
  } finally {
    st.loading = false; if(btn){ btn.disabled = false; btn.textContent = "Refresh"; }
    render(); schedule();
  }
}
function schedule(){
  clearTimeout(st.timer);
  const busy = Object.values(st.pending).some(p => !p.result);
  st.timer = setTimeout(() => { if(!document.hidden) load(); else schedule(); }, busy ? QR.fastRefreshMs : QR.slowRefreshMs);
}
/* A note is finished once returns-view.json lists its result (quarterly_returns.py adds one for every note). */
function settle(){
  const now = Date.now(), results = (st.view && st.view.results) || [];
  for(const [file, p] of Object.entries(st.pending)){
    if(now - p.at > QR.forgetMs){ delete st.pending[file]; continue; }
    const r = results.find(x => x && x.note === file);
    if(r && !p.result){ p.result = plain(r.result) || "Done."; p.doneAt = now; }
    if(!p.result && now - p.at > QR.lateMs) p.late = true;
    if(p.doneAt && now - p.doneAt > 10 * 60000) delete st.pending[file];
  }
  saveJSON(PEND_KEY, st.pending);
}
const okResult = t => !/nothing changed|no such|unknown|unexpected/i.test(t || "");

/* ---------- saving a note ---------- */
async function sendNote(kind, key, data, about){
  const stamp = Date.now(), file = "note-" + keyPart(key) + "-" + stamp + ".json";
  const note = Object.assign({ kind }, data, { from:"Clerk Hub", requested:new Date(stamp).toISOString(),
    _help:"Saved by the Clerk Hub's Short Term Rental returns. quarterly_returns.py applies it on its next run and files it in Processed." });
  let up = {};
  for(let t = 0; t < 2; t++){   // Microsoft 365 sometimes refuses one save; the second try usually goes through
    up = await call(M365, "sharepoint_upload_file", { driveId:QR.drive, parentItemId:QR.ids.notes, filename:file,
                                                      conflictBehavior: t ? "replace" : "fail", content:JSON.stringify(note, null, 1) });
    if(!up.err) break;
  }
  if(up.err && up.err === "tool_error" && !(await findIds()))
    up = await call(M365, "sharepoint_upload_file", { driveId:QR.drive, parentItemId:QR.ids.notes, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err) return { ok:false, why:"Nothing was saved. " + errText(M365, up.err, "save to SharePoint") };
  const p = { kind, key, about, at:stamp };
  st.pending[file] = p; saveJSON(PEND_KEY, st.pending);
  const run = await call(MAKE, "scenario_run", { scenarioId:QR.makeScenario });
  if(run.err){ p.runNote = "Saved, but the run didn't start: " + errText(MAKE, run.err, "start the returns run") + " The hourly portal sync (at :45) will pick it up."; saveJSON(PEND_KEY, st.pending); }
  return { ok:true };
}
function pendingOf(key, kinds){ return Object.entries(st.pending).filter(([, p]) => p.key === key && (!kinds || kinds.includes(p.kind))); }
function busy(key, kinds){ return pendingOf(key, kinds).some(([, p]) => !p.result); }
function pendingLines(key){
  const out = [];
  for(const [, p] of pendingOf(key)){
    if(p.result) out.push([okResult(p.result) ? "ok" : "bad", (okResult(p.result) ? "" : "Not applied: ") + p.result]);
    else if(p.runNote) out.push(["warn", p.runNote]);
    else if(p.late) out.push(["warn", "The returns run hasn't picked this up yet. It will on the next run (the hourly portal sync at :45 is the backup)."]);
    else out.push(["", (p.about || "Saved") + ", waiting for the returns run."]);
  }
  return out;
}

/* ---------- what needs the clerk ---------- */
const voided = r => low(r.status) === "void";
const isPaid = r => low(r.status) === "paid";
function toPay(r){ if(voided(r) || isPaid(r)) return false; const t = num(r.line7_total); return t == null || t > 0; }
function classify(){
  const out = { pay:[], open:[], recent:[] };
  const cutoff = Date.now() - QR.recentDays * 86400000;
  for(const r of st.rows || []){
    if(voided(r)) continue;
    if(toPay(r)) out.pay.push(r);
    else { const d = parseDate(r.received); if(!d || d.getTime() >= cutoff) out.recent.push(r); }
  }
  for(const lic of (st.view && st.view.licenses) || [])
    for(const q of lic.quarters || []) if(OPEN.includes(q.status)) out.open.push({ lic, q });
  out.pay.sort((a, b) => plain(a.received).localeCompare(plain(b.received)));
  out.open.sort((a, b) => plain(a.q.due).localeCompare(plain(b.q.due)));
  return out;
}

/* ---------- drawing ---------- */
function focusId(id){ setTimeout(() => { const n = document.getElementById(id); if(n) n.focus({ preventScroll:false }); }, 0); }
function linkBtn(url, text){ const a = el("a", "btn ghost", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; }
function section(title, help, items, count){
  const s = el("section", "lic-sec"); const h = el("h3", null, title); h.append(el("span", "n", "(" + (count == null ? items.length : count) + ")")); s.append(h);
  if(help) s.append(el("p", "help", help));
  for(const it of items) s.append(it);
  return s;
}
function msgEl(key){ const box = el("div"); box.setAttribute("role", "status"); const m = st.msgs[key]; if(m) box.append(el("p", "msg " + m.cls, m.text)); return box; }
function button(text, id, ghost, onClick){ const b = el("button", ghost ? "ghost" : null, text); b.type = "button"; if(id) b.id = id; b.disabled = !st.mcp; b.addEventListener("click", onClick); return b; }

function returnWho(r){
  const h = el("p", "lic-who", plain(r.business_name) || "(no business name)"); h.id = "qr-" + r.return_id; h.tabIndex = -1;
  const more = [plain(r.business_address), plain(r.owner_name)].filter(Boolean).join(" · ");
  if(more) h.append(el("span", "dog", " · " + more));
  return h;
}
function returnMeta(r){
  const m = el("p", "lic-meta");
  const add = (label, val) => { if(!val) return; const s = el("span"); s.append(label ? label + " " : "", el("b", null, val)); m.append(s); };
  add("", r.return_id); add("", qLabel(plain(r.tax_year), plain(r.quarter))); add("Filed", dayText(r.received));
  add("License", plain(r.license_number)); add("Due", money(r.line7_total) || (low(r.source) === "paper" ? "not entered" : ""));
  if(low(r.source) === "paper") add("", "Paper");
  return m;
}
function returnFlags(r){
  const f = el("div", "lic-flags"); const chip = (t, k) => f.append(el("span", "chip" + (k ? " " + k : ""), t));
  const late = +plain(r.days_late) || 0;
  if(isPaid(r)) chip("Paid" + (plain(r.paid) ? " " + dayText(r.paid) : "") + (plain(r.payment_note) ? " · " + plain(r.payment_note) : ""), "ok");
  else if(toPay(r)) chip(busy(r.return_id, ["paid"]) ? "Payment saved, waiting for the run" : "Not paid yet", busy(r.return_id, ["paid"]) ? null : "warn");
  else chip("No tax due", "ok");
  if(late > 0) chip(late + " day" + (late === 1 ? "" : "s") + " late; late fee and interest included", "warn");
  if(low(r.license_matched) === "no") chip("License number not on record", "warn");
  if(num(r.line3_marketplace) > 0) chip("Marketplace statement" + (plain(r.marketplace_files) ? " attached" : " missing"), plain(r.marketplace_files) ? "ok" : "warn");
  return f;
}
function textForm(r, kind){
  const id = r.return_id, key = kind + "-" + id, isVoid = kind === "void";
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", (isVoid ? "Void " : "Note on ") + id);
  box.append(el("p", "help", isVoid ? "A void return stays in the log and its folder, but it no longer counts as filed, so reminders for that quarter start again if it's past due."
                                    : "Adds a dated note to this return's row in the log. The filer isn't emailed."));
  const f = el("label", "field"); f.append(el("span", null, isVoid ? "Why it's void" : "Note"));
  const ta = el("textarea"); ta.rows = 2; ta.maxLength = QR.noteMax; ta.id = "qrtext-" + key; f.append(ta);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const verb = isVoid ? "Void this return" : "Add note";
  const go = el("button", null, verb); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(f, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("qrbtn-" + key); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const t = ta.value.trim();
    if(!t){ err.textContent = isVoid ? "Say why it's void, like \"filed twice\"." : "Type the note."; err.hidden = false; ta.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote(kind, id, { return_id:id, note:t }, isVoid ? "Void saved" : "Note saved");
    go.disabled = no.disabled = false; go.textContent = verb;
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    render(); schedule(); focusId("qr-" + id);
  });
  setTimeout(() => { if(box.isConnected) ta.focus(); }, 0);
  st.forms[key] = box; return box;
}
function payForm(r){
  const id = r.return_id, key = "paid-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Mark paid for " + id);
  const fs = el("fieldset"); fs.append(el("legend", null, "Paid by"));
  const name = "qrpm-" + id;
  for(const [val, label] of PAY){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = val; rb.id = "qrpm-" + id + "-" + val.replace(/\s/g, ""); lab.append(rb, document.createTextNode(label)); fs.append(lab); }
  const row = el("div", "row");
  const nF = el("label", "field"); nF.append(el("span", null, "Check or money order number"));
  const nb = el("input"); nb.type = "text"; nb.autocomplete = "off"; nb.maxLength = 20; nb.id = "qrno-" + id; nF.append(nb); nF.hidden = true;
  const dF = el("label", "field"); dF.append(el("span", null, "Date received"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.id = "qrdt-" + id; dF.append(dt);
  row.append(nF, dF);
  if(money(r.line7_total)) row.append(el("p", "help", "Total due on the return: " + money(r.line7_total)));
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Mark paid"); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(fs, row, err, acts);
  const method = () => (box.querySelector("input[name='" + name + "']:checked") || {}).value || "";
  box.addEventListener("change", () => { nF.hidden = !method() || method() === "Cash"; });
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); focusId("qrbtn-" + key); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const m = method(), n = nb.value.trim(), d = dt.value;
    let problem = "", at = null;
    if(!m){ problem = "Choose how it was paid."; at = fs.querySelector("input"); }
    else if(m !== "Cash" && !/^[A-Za-z0-9-]{1,20}$/.test(n)){ problem = "Enter the " + m.toLowerCase() + " number."; at = nb; }
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d)){ problem = "Enter the date it was received."; at = dt; }
    else if(d > todayISO()){ problem = "The date can't be in the future."; at = dt; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    err.hidden = true; go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("paid", id, { return_id:id, date:d, payment_note: m === "Cash" ? "Cash" : m + " " + n }, "Payment saved");
    go.disabled = no.disabled = false; go.textContent = "Mark paid";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[key]; delete st.forms[key];
    render(); schedule(); focusId("qr-" + id);
  });
  setTimeout(() => { const f = box.querySelector("input"); if(f && box.isConnected) f.focus(); }, 0);
  st.forms[key] = box; return box;
}
function returnCard(r, withPay){
  const id = r.return_id;
  const c = el("article", "lic-card"); c.id = "qrcard-" + id;
  const top = el("div", "lic-top"); top.append(returnWho(r)); c.append(top, returnMeta(r), returnFlags(r));
  const openKind = ["paid", "note", "void"].find(k => st.open[k + "-" + id]);
  if(openKind === "paid") c.append(payForm(r));
  else if(openKind) c.append(textForm(r, openKind));
  else {
    const acts = el("div", "lic-acts");
    const waiting = busy(id);
    if(withPay && !waiting) acts.append(button("Mark paid…", "qrbtn-paid-" + id, false, () => { st.open["paid-" + id] = true; render(); }));
    const link = https(r.folder_link); if(link) acts.append(linkBtn(link, "Open its folder ↗"));
    if(!waiting){
      acts.append(button("Add note…", "qrbtn-note-" + id, true, () => { st.open["note-" + id] = true; render(); }));
      acts.append(button("Void…", "qrbtn-void-" + id, true, () => { st.open["void-" + id] = true; render(); }));
    }
    c.append(acts);
  }
  for(const [cls, t] of pendingLines(id)) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(id));
  return c;
}

/* A license's quarter with no return past its due date: stop or start reminders, record the attorney letter,
   or type in a paper return that came by mail. */
function quarterCard(item){
  const { lic, q } = item, key = q.key, kid = keyPart(key);
  const c = el("article", "lic-card"); c.id = "qrq-" + kid;
  const h = el("p", "lic-who", plain(lic.property_name) || "(no property name)"); h.id = "qrqh-" + kid; h.tabIndex = -1;
  if(plain(lic.owner_name)) h.append(el("span", "dog", " · " + plain(lic.owner_name)));
  c.append(h);
  const m = el("p", "lic-meta");
  const add = (label, val) => { if(!val) return; const s = el("span"); s.append(label ? label + " " : "", el("b", null, val)); m.append(s); };
  add("", qLabel(lic.year, q.quarter)); add("License", plain(lic.license_number)); add("Was due", dayText(q.due));
  c.append(m);
  const f = el("div", "lic-flags");
  const stopped = q.status === "Reminders stopped", lawyer = /^Attorney/.test(q.status);
  f.append(el("span", "chip" + (stopped ? "" : " warn"), q.status));
  c.append(f);
  if(q.status === "Attorney request drafted") c.append(el("p", "lic-text", "The request to the town attorney is waiting in your Outlook drafts. Send it yourself, then mark it sent here."));
  if(st.open["stop-" + kid]) c.append(stopForm(item));
  else if(st.open["paper-" + kid]) c.append(paperForm({ year:lic.year, quarter:q.quarter, license:lic.license_number, business:lic.property_name, key }, "paper-" + kid));
  else if(!busy(key)){
    const acts = el("div", "lic-acts");
    acts.append(button("Paper return came in…", "qrbtn-paper-" + kid, false, () => { st.open["paper-" + kid] = true; render(); }));
    if(stopped) acts.append(button("Start reminders again", "qrbtn-resume-" + kid, true, async () => {
      const res = await sendNote("resume_reminders", key, { license_quarter:key }, "Saved");
      st.msgs[key] = res.ok ? null : { cls:"bad", text:res.why }; render(); schedule(); focusId("qrqh-" + kid);
    }));
    else if(!lawyer) acts.append(button("Stop reminders…", "qrbtn-stop-" + kid, true, () => { st.open["stop-" + kid] = true; render(); }));
    if(q.status === "Attorney request drafted") acts.append(button("Attorney letter sent", "qrbtn-att-" + kid, true, async () => {
      const res = await sendNote("attorney_sent", key, { license_quarter:key }, "Saved");
      st.msgs[key] = res.ok ? null : { cls:"bad", text:res.why }; render(); schedule(); focusId("qrqh-" + kid);
    }));
    c.append(acts);
  }
  for(const [cls, t] of pendingLines(key)) c.append(el("p", "msg " + cls, t));
  c.append(msgEl(key));
  return c;
}
function stopForm(item){
  const key = item.q.key, kid = keyPart(key), fkey = "stop-" + kid;
  if(st.forms[fkey]) return st.forms[fkey];
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Stop reminders");
  box.append(el("p", "help", "No more reminders or attorney request for this license and quarter until you start them again."));
  const f = el("label", "field"); f.append(el("span", null, "Why"));
  const ta = el("input"); ta.type = "text"; ta.maxLength = QR.noteMax; ta.id = "qrstop-" + kid; ta.placeholder = "For example: sold the property in March"; f.append(ta);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Stop reminders"); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(f, err, acts);
  no.addEventListener("click", () => { delete st.open[fkey]; delete st.forms[fkey]; render(); focusId("qrbtn-stop-" + kid); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const t = ta.value.trim();
    if(!t){ err.textContent = "Say why, so the note makes sense later."; err.hidden = false; ta.focus(); return; }
    go.disabled = no.disabled = true; go.textContent = "Saving…";
    const res = await sendNote("stop_reminders", key, { license_quarter:key, note:t }, "Saved");
    go.disabled = no.disabled = false; go.textContent = "Stop reminders";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[fkey]; delete st.forms[fkey]; render(); schedule(); focusId("qrqh-" + kid);
  });
  setTimeout(() => { if(box.isConnected) ta.focus(); }, 0);
  st.forms[fkey] = box; return box;
}
/* A paper return that came by mail or was dropped off: logged so the reminders know it came in. */
function paperForm(pre, fkey){
  if(st.forms[fkey]) return st.forms[fkey];
  pre = pre || {};
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Paper return");
  const y0 = +todayISO().slice(0, 4);
  const row1 = el("div", "row");
  const yF = el("label", "field"); yF.append(el("span", null, "Tax year"));
  const ys = el("select"); ys.id = "qrpy-" + fkey; for(const y of [y0, y0 - 1]){ const o = el("option", null, String(y)); o.value = String(y); ys.append(o); }
  ys.value = String(pre.year || (new Date().getMonth() === 0 ? y0 - 1 : y0)); yF.append(ys);
  const qF = el("label", "field"); qF.append(el("span", null, "Quarter"));
  const qs = el("select"); qs.id = "qrpq-" + fkey; for(let q = 1; q <= 4; q++){ const o = el("option", null, ORD[q]); o.value = String(q); qs.append(o); }
  qs.value = String(pre.quarter || 1); qF.append(qs);
  const lF = el("label", "field"); lF.append(el("span", null, "License number"));
  const li = el("input"); li.type = "text"; li.maxLength = 40; li.value = plain(pre.license); li.id = "qrpl-" + fkey; li.className = "short"; lF.append(li);
  row1.append(yF, qF, lF);
  const row2 = el("div", "row");
  const bF = el("label", "field"); bF.append(el("span", null, "Business or property name"));
  const bi = el("input"); bi.type = "text"; bi.maxLength = 120; bi.value = plain(pre.business); bi.id = "qrpb-" + fkey; bF.append(bi);
  const tF = el("label", "field"); tF.append(el("span", null, "Total due (line 7)"));
  const ti = el("input"); ti.type = "text"; ti.inputMode = "decimal"; ti.maxLength = 14; ti.id = "qrpt-" + fkey; ti.className = "short"; tF.append(ti);
  const dF = el("label", "field"); dF.append(el("span", null, "Received"));
  const di = el("input"); di.type = "date"; di.value = todayISO(); di.max = todayISO(); di.id = "qrpd-" + fkey; dF.append(di);
  row2.append(bF, tF, dF);
  const nF = el("label", "field"); nF.append(el("span", null, "Note (optional)"));
  const ni = el("input"); ni.type = "text"; ni.maxLength = QR.noteMax; ni.id = "qrpn-" + fkey; nF.append(ni);
  box.append(el("p", "help", "Logs the paper return so it counts as filed and its reminders stop. Keep the paper itself with the Treasurer's records. Mark it paid here once the payment is in."), row1, row2, nF);
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Log paper return"); go.type = "submit";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no); box.append(err, acts);
  no.addEventListener("click", () => { delete st.open[fkey]; delete st.forms[fkey]; render(); focusId(fkey === "paper" ? "qrPaperOpen" : "qrbtn-" + fkey); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const lic = li.value.trim(), tot = ti.value.trim().replace(/[$,\s]/g, ""), d = di.value;
    let problem = "", at = null;
    if(!lic){ problem = "Enter the license number from the return."; at = li; }
    else if(tot && !/^\d{1,9}(\.\d{1,2})?$/.test(tot)){ problem = "Enter the total as a dollar amount, like 95.13, or leave it blank."; at = ti; }
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d) || d > todayISO()){ problem = "Enter the date it was received (not in the future)."; at = di; }
    if(problem){ err.textContent = problem; err.hidden = false; at.focus(); return; }
    go.disabled = no.disabled = true; go.textContent = "Saving…";
    const key = pre.key || ("paper-" + keyPart(lic) + "-" + ys.value + "Q" + qs.value);
    const res = await sendNote("paper", key, { tax_year:ys.value, quarter:qs.value, license_number:lic, business_name:bi.value.trim(),
                                               total:tot, received:d, note:ni.value.trim() }, "Paper return saved");
    go.disabled = no.disabled = false; go.textContent = "Log paper return";
    if(!res.ok){ err.textContent = res.why; err.hidden = false; return; }
    delete st.open[fkey]; delete st.forms[fkey];
    st.msgs.paper = { cls:"ok", text:"Paper return saved. It shows in the list once the returns run logs it, usually within a few minutes." };
    render(); schedule(); focusId(fkey === "paper" ? "qrPaperOpen" : "qrqh-" + fkey.replace(/^paper-/, ""));
  });
  setTimeout(() => { if(box.isConnected) li.focus(); }, 0);
  st.forms[fkey] = box; return box;
}
function recentList(rows){
  const d = el("details", "lic-recent"); d.append(el("summary", null, "Other returns from the last " + QR.recentDays + " days (" + rows.length + ")"));
  const ul = el("ul");
  for(const r of rows){
    const li = el("li");
    li.append(el("span", "grow", [r.return_id, plain(r.business_name), qLabel(plain(r.tax_year), plain(r.quarter))].filter(Boolean).join(" · ")),
              el("span", "help", (isPaid(r) ? "Paid " + dayText(r.paid) : "No tax due") + " · filed " + dayText(r.received)));
    const link = https(r.folder_link); if(link){ const a = el("a", null, "Folder ↗"); a.href = link; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
    ul.append(li);
  }
  d.append(ul); return d;
}
function gridTable(){
  const lics = (st.view && st.view.licenses) || [];
  const d = el("details", "lic-recent qr-grid"); d.append(el("summary", null, "Every license by quarter (" + lics.length + ")"));
  if(!lics.length){ d.append(el("p", "lic-empty", "No Short Term Rental licenses issued for this year or last year yet.")); return d; }
  const wrap = el("div", "qr-scroll"); const t = el("table"); const cap = el("caption", "sr", "Return status for each license and quarter"); t.append(cap);
  const hr = el("tr"); for(const h of ["License", "Year", "1st", "2nd", "3rd", "4th"]){ const th = el("th", null, h); th.scope = "col"; hr.append(th); }
  const thead = el("thead"); thead.append(hr); t.append(thead);
  const tb = el("tbody");
  for(const lic of lics){
    const tr = el("tr"); const th = el("th", null, [plain(lic.license_number), plain(lic.property_name)].filter(Boolean).join(" · ")); th.scope = "row"; tr.append(th, el("td", null, String(lic.year)));
    for(const q of lic.quarters || []){
      const td = el("td"); const s = el("span", "chip" + (q.status === "Filed" || q.status === "Paid" ? " ok" : OPEN.includes(q.status) && q.status !== "Reminders stopped" ? " warn" : ""), q.status + (q.late ? " (late)" : ""));
      td.append(s); tr.append(td);
    }
    tb.append(tr);
  }
  t.append(tb); wrap.append(t); d.append(wrap); return d;
}
function renderPaper(){
  const box = $("#qrPaper"), btn = $("#qrPaperOpen"); if(!box) return;
  box.textContent = "";
  if(btn){ btn.disabled = !st.mcp || !st.view; btn.setAttribute("aria-expanded", st.open.paper ? "true" : "false"); }
  if(st.open.paper) box.append(paperForm({}, "paper"));
  box.append(msgEl("paper"));
  for(const [cls, t] of Object.values(st.pending).filter(p => p.kind === "paper" && /^paper-/.test(p.key)).map(p => p.result ? [okResult(p.result) ? "ok" : "bad", p.result] : p.runNote ? ["warn", p.runNote] : ["", "Paper return saved, waiting for the returns run."])) box.append(el("p", "msg " + cls, t));
}
function render(){
  const body = $("#qrBody"), notice = $("#qrNotice"); if(!body) return;
  const act = document.activeElement, actId = act && act.id && ($("#qrSection") || body).contains(act) ? act.id : null;
  body.textContent = ""; notice.hidden = true; notice.textContent = "";
  renderPaper();
  const say = (t, retry) => { notice.hidden = false; notice.append(el("span", null, t)); if(retry){ const b = el("button", null, "Allow and load"); b.type = "button"; b.addEventListener("click", load); notice.append(b); } };
  if(!st.mcp){ say("Open this hub inside Claude (the app or claude.ai) to see quarterly returns."); return badge(null); }
  if(st.err && !st.view){
    say(st.err === "view" ? "returns-view.json didn't read as expected. The returns run on GitHub writes it each time it runs."
        : st.err === "log" ? "Quarterly Return Log.xlsx didn't read as expected (no Returns sheet with return_id). Has the sheet or a column been renamed?"
        : errText(M365, st.err, "read the quarterly returns"), st.err === "approval_required" || st.err === "not_in_manifest");
    return badge(null);
  }
  if(!st.view){ body.append(el("p", "lic-empty", "Loading quarterly returns…")); return badge(null); }
  if(st.err) say("Couldn't refresh just now (" + errText(M365, st.err, "read the quarterly returns") + ") Showing what was read at " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) + ".");
  if(st.view.test_mode) say("Test mode is on (settings.json): every email from the returns run goes to you instead of filers and the Treasurer.");
  $("#qrWhen").textContent = "Updated " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" });
  const c = classify();
  body.append(c.pay.length ? section("Returns to mark paid", "Filed and waiting on a check, money order or cash. Mark each one paid when the payment comes in.", c.pay.map(r => returnCard(r, true)))
                           : section("Returns to mark paid", null, [el("p", "lic-empty", "No filed returns are waiting on a payment.")], 0));
  body.append(c.open.length ? section("Past due, not filed", "Reminders go out 1, 15 and 30 days after the due date, and the attorney request is drafted in your Outlook at 45 days.", c.open.map(quarterCard))
                            : section("Past due, not filed", null, [el("p", "lic-empty", "Every license has filed for each quarter that's past due.")], 0));
  if(c.recent.length) body.append(recentList(c.recent));
  body.append(gridTable());
  if(actId){ const back = document.getElementById(actId); if(back) back.focus({ preventScroll:true }); }
  badge(c.pay.length + c.open.filter(x => x.q.status === "Attorney request drafted").length);
}
/* The Short Term Rental badge in the side menu adds this count to the licenses' count (sidemenu.js). */
function badge(n){ (window.wchLicCounts = window.wchLicCounts || {}).strReturns = n || 0; window.dispatchEvent(new CustomEvent("wch-lic-count", { detail: { type:"strReturns", n: n || 0 } })); }

/* ---------- boot ---------- */
(function inject(){
  const host = document.getElementById("accSection");
  if(!host || document.getElementById("qrSection")) return;
  if(!document.getElementById("qrStyle")){
    const css = el("style"); css.id = "qrStyle";
    css.textContent = "#qrSection{margin-top:28px;padding-top:20px;border-top:1px solid var(--line,rgba(127,127,127,.35))}"
      + "#qrSection .qr-scroll{overflow-x:auto}#qrSection table{border-collapse:collapse;width:100%;font-size:.9rem}"
      + "#qrSection th,#qrSection td{padding:6px 8px;text-align:left;vertical-align:top;border:1px solid var(--line,rgba(127,127,127,.35))}"
      + "#qrSection thead th{font-weight:600}#qrSection td .chip{white-space:nowrap}"
      + "#qrSection .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}";
    document.head.append(css);
  }
  const s = el("section"); s.id = "qrSection"; s.setAttribute("aria-labelledby", "qrTitle");
  const head = el("div", "lic-head"); const h2 = el("h2", null, "Quarterly returns"); h2.id = "qrTitle";
  const tools = el("div", "lic-tools"); const when = el("span"); when.id = "qrWhen"; when.setAttribute("aria-live", "polite");
  const rb = el("button", "ghost", "Refresh"); rb.type = "button"; rb.id = "qrRefresh"; rb.addEventListener("click", load);
  const pb = el("button", "ghost", "Paper return…"); pb.type = "button"; pb.id = "qrPaperOpen"; pb.disabled = true;
  pb.setAttribute("aria-controls", "qrPaper"); pb.setAttribute("aria-expanded", "false");
  pb.addEventListener("click", () => { if(st.open.paper){ delete st.open.paper; delete st.forms.paper; } else { st.open.paper = true; delete st.msgs.paper; } render(); });
  const a = el("a", null, "Open the returns folder ↗"); a.href = QR.folderUrl; a.target = "_blank"; a.rel = "noopener";
  tools.append(when, rb, pb, a); head.append(h2, tools);
  const notice = el("div", "notice"); notice.id = "qrNotice"; notice.hidden = true;
  const paper = el("div", "opl-paper"); paper.id = "qrPaper";
  const body = el("div"); body.id = "qrBody";
  const help = el("p", "help", "Reads Quarterly Return Log.xlsx and returns-view.json in Internal Only > Short Term Rental Tax Returns every 2 minutes while the hub is open. Each button saves a note in Hub notes and asks Make to start the portal sync, which starts the returns run on GitHub alongside it, usually within a few minutes. Returns are confidential (Ordinance 2026-08, Section VI.L).");
  s.append(head, notice, paper, body, help);
  const last = host.querySelector(":scope > p.help");
  if(last) host.insertBefore(s, last); else host.append(s);
})();
document.addEventListener("visibilitychange", () => { if(!document.hidden && st.mcp && Date.now() - st.loadedAt > 60000) load(); });
render();
(async () => {
  const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
  st.mcp = mcp; render();
  if(mcp) load();
})();

// exposed for automated tests only
window.__qrTest = { listing, viewOf, logRows, classify, toPay, keyPart, st, load, QR, render };
}
