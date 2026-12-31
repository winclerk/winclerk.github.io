{
/* ======================================================= Tabs (Home | Licenses | Agenda) + Dog licenses
   The Licenses tab reads the Dog License Register (Microsoft 365 read_resource) and shows what
   needs the clerk. "Mark paid & issue" saves a small note (request-<application>-<time>.json) in
   Records Archive > Permits > 2026 and Newer > Dog License Requests, then asks Make to run the
   "Portal sync" scenario with workflow = dog_licenses.yml, which starts the GitHub dog license
   run. dog_licenses.py applies the note (Paid, how, date, check number), issues the license,
   emails the certificate, and files the note in Requests/Processed with its result.
   Printing marks the license in Requests/Printed (printed-<application>.json).
   After issuing, "Hand over the tag" follows the owner's choice (tag_delivery: Mail / Pick up / Counter):
   Mark as mailed / picked up saves a tag-given note; for older applications without a choice the
   clerk records it (set-delivery note). Recently issued can re-send a certificate (reissue note).
   The script applies every note kind the same way as mark-paid.
   Quick issue (top of the tab): the next unused tag from Tag Stock is shown at once; the register is
   read again right before saving so a tag isn't given out twice. A quick-issue note adds the row
   (Issued, Paid, handed over at the counter, source "Counter (quick issue)"); Finish application
   uploads an optional rabies scan (scan-<application>-<time>.jpg/pdf) and a finish note with the rest
   of the form, and the certificate is made then. The rabies certificate copy is optional (Luke, Dec 21,
   2026): the owner certifies the vaccination, and the Clerk checks it before issuing. */
const M365 = "Microsoft 365", MAKE = "Make";
const LIC = {
  drive: "b!c95LT9gy6kqiItDGFto7RFnHF7mxITJGsCZJt01CCvi1TQvoZoFtT7YMKBgrUG67",   // Records Archive > Permits
  register: "01UVO6XCVWJUVXVDDT6RDLT4IJZSLYJXH5",   // Dog License Register.xlsx
  requests: "01UVO6XCQSZUTPKQTUA5G3QXNCVGU3HKZU",   // 2026 and Newer/Dog License Requests
  processed: "01UVO6XCUATZCEJXQY2BBJQSBKMX5Q2XIN",  // .../Dog License Requests/Processed
  printed: "01UVO6XCXMRV2EH3DE2ZA2OUQ7DA67FR3V",    // .../Dog License Requests/Printed
  makeScenario: 6840394,                            // "Portal sync - hourly at :45" (input workflow)
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/dog_licenses.yml",
  tz: "America/Chicago",
  slowRefreshMs: 120000, fastRefreshMs: 15000,
  giveUpMs: 6 * 60000,           // after this, look in Processed for why nothing changed
  forgetMs: 3 * 3600000,         // a pending entry this old is dropped
  waitLongDays: 14,
  noTagAfterMin: 10, confirmAfterMin: 15,
  lowStock: 5,
  reminderDays: 0,               // payment reminder to the owner, this many days after Send reminder email (0 = right away; same as dog_licenses.py)
  unpaidAlertDays: 3,            // an online application unpaid this many days is flagged (dog_licenses.py emails you too)
  fees: { fixed:5, intact:10, late:5 },   // same as data-fee-* on the website form and FEES in dog_licenses.py
  nextYearFrom: "11-01",                  // next year's licenses can be sold from this date (same as the website form)
  scanMaxBytes: 3145728,                  // largest rabies scan, 3 MB (Luke, Dec 28 2026); over 1 MB it goes up in pieces
};
const QUICK_SOURCE = "Counter (quick issue)";   // source while a quick issue still needs Finish application
const PENDING_KEY = "wchDogPending";
const LOCAL_KEY = "wchDogLocal";   // hand-overs and tag choices saved here until the register shows them
const TAB_KEY = "wchHubTab";
const ID_RE = /^DOG-\d{8}-(?:\d{2,3}|[A-Z0-9]{4})$/;   // DOG-20261227-07, or the older DOG-20261201-AB12

/* ---------- build the tabs around the hub's existing content ---------- */
const TABS_HTML = "<div class=\"tabs\" role=\"tablist\" aria-label=\"Hub sections\">\n      <button class=\"tab\" type=\"button\" role=\"tab\" id=\"tab-hub\" data-tab=\"hub\" aria-controls=\"panel-hub\" aria-selected=\"true\">Home</button>\n      <button class=\"tab\" type=\"button\" role=\"tab\" id=\"tab-licenses\" data-tab=\"licenses\" aria-controls=\"panel-licenses\" aria-selected=\"false\" tabindex=\"-1\">Licenses <span class=\"badge\" id=\"licBadge\" aria-hidden=\"true\" hidden></span></button>\n      <button class=\"tab\" type=\"button\" role=\"tab\" id=\"tab-agenda\" data-tab=\"agenda\" aria-controls=\"panel-agenda\" aria-selected=\"false\" tabindex=\"-1\">Agenda</button>\n      <button class=\"tab\" type=\"button\" role=\"tab\" id=\"tab-communication\" data-tab=\"communication\" aria-controls=\"panel-communication\" aria-selected=\"false\" tabindex=\"-1\">Communication</button>\n    </div>";
// The Agenda tab's panel is filled by agenda.js.
const AGENDA_PANEL_HTML = "<div class=\"tabpanel\" id=\"panel-agenda\" role=\"tabpanel\" aria-labelledby=\"tab-agenda\" tabindex=\"-1\" hidden></div>";
// The Communication tab's panel is filled by comm.js.
const COMM_PANEL_HTML = "<div class=\"tabpanel\" id=\"panel-communication\" role=\"tabpanel\" aria-labelledby=\"tab-communication\" tabindex=\"-1\" hidden></div>";
const PANEL_HTML = "<div class=\"tabpanel\" id=\"panel-licenses\" role=\"tabpanel\" aria-labelledby=\"tab-licenses\" tabindex=\"-1\" hidden>\n      <div class=\"lic-head\">\n        <h2>Dog licenses</h2>\n        <div class=\"lic-tools\"><span id=\"licWhen\" aria-live=\"polite\"></span><button class=\"ghost\" id=\"licRefresh\" type=\"button\">Refresh</button><a href=\"https://townofwinchester54557.sharepoint.com/sites/RecordsArchive/Permits/2026%20and%20Newer/Dog%20License%20Register.xlsx\" target=\"_blank\" rel=\"noopener\">Open the register \u2197</a></div>\n      </div>\n      <p class=\"lic-stock\" id=\"licStock\"></p>\n      <div class=\"notice\" id=\"licNotice\" hidden></div>\n      <div id=\"licBody\"><p class=\"lic-empty\">Loading the Dog License Register\u2026</p></div>\n      <p class=\"help\">Reads the Dog License Register in SharePoint every 2 minutes while the hub is open (every 15 seconds while a license is being issued). <strong>Mark paid &amp; issue</strong> saves a note in Dog License Requests and asks Make to start the portal sync, which starts the dog license run on GitHub alongside it; the run marks the row Paid, issues it, and emails the certificate, usually within 2 minutes. If Make can't be reached, the hourly portal sync (at :45, 6:45 AM to 11:45 PM) picks the note up.</p>\n    </div>";
(function inject(){
  const wrap = document.querySelector("main .wrap");
  if(!wrap || document.getElementById("panel-licenses")) return;
  const hub = document.createElement("div");
  hub.className = "tabpanel"; hub.id = "panel-hub"; hub.setAttribute("role", "tabpanel"); hub.setAttribute("aria-labelledby", "tab-hub"); hub.tabIndex = -1;
  while(wrap.firstChild) hub.appendChild(wrap.firstChild);
  const t = document.createElement("template"); t.innerHTML = TABS_HTML + PANEL_HTML + AGENDA_PANEL_HTML + COMM_PANEL_HTML;   // fixed markup, no data
  const [tabsEl, panelEl, agendaEl, commEl] = [...t.content.children];
  wrap.append(tabsEl, hub, panelEl, agendaEl, commEl);
})();

const $ = (s, el=document) => el.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const st = { mcp:null, rows:null, stock:{}, printed:new Set(), printedLocal:new Set(), loadedAt:0, err:null, loading:false, truncated:false,
             pending:loadPending(), open:{}, forms:{}, busy:{}, msgs:{}, timer:null, local:loadLocal(), confirm:{}, certWins:{} };

/* ---------- Find an issued license (Luke, Dec 22, 2026) ----------
   For a license that's no longer under Recently issued: search every issued license in the register
   by name, dog's name, tag or license number, or application number; open its PDF, or "Make it again".
   Make it again saves a remake note; the license run (dog_licenses.py / licenses.py) rebuilds the PDF
   from the register row and saves it over the old one. It emails no one and leaves the register alone
   (same tag or number, same dates). Shared with oplicenses.js as window.wchLicFind (no Claude, no credits).
   opts: { key, rows, state, hay(r), title(r), sub(r), link(r) -> {href, label} | null, why(r) -> reason it
           can't be made again | "", what ("certificate" / "license"), save(r) -> {ok, why, file, ran},
           check(file) -> result text | null, rerender() } */
window.wchLicFind = function(o){
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; };
  const S = o.state; S.q = S.q || ""; S.confirm = S.confirm || {}; S.jobs = S.jobs || {};
  // Opened from the "Reprint license" button in the section's link row, beside Register (Luke, Dec 22, 2026)
  const d = mk("section", "lic-recent lic-find"); d.id = "find-" + o.key;
  const h = mk("h3", "lic-find-title", "Reprint license"); h.id = "find-h-" + o.key; d.setAttribute("aria-labelledby", h.id);
  const close = mk("button", "ghost", "Close"); close.type = "button";
  close.addEventListener("click", () => { S.open = false; o.rerender(); setTimeout(() => { const b = document.getElementById("reprint-" + o.key); if(b) b.focus(); }, 0); });
  const top = mk("div", "lic-find-top"); top.append(h, close); d.append(top);
  const inputId = "find-q-" + o.key, helpId = inputId + "-help";
  const lab = mk("label", "lic-find-label", "Search"); lab.htmlFor = inputId;
  const q = mk("input"); q.type = "search"; q.id = inputId; q.value = S.q; q.autocomplete = "off"; q.maxLength = 80; q.spellcheck = false;
  q.setAttribute("aria-describedby", helpId);
  const help = mk("p", "help", o.help); help.id = helpId;
  const count = mk("p", "lic-find-count"); count.setAttribute("role", "status");
  const ul = mk("ul");
  const words = t => String(t || "").toLowerCase().replace(/[^a-z0-9@.\- ]+/g, " ").split(/\s+/).filter(Boolean);
  function matches(){
    const w = words(S.q); if(!w.length || S.q.trim().length < 2) return null;
    return o.rows.filter(r => { const h = " " + words(o.hay(r)).join(" ") + " "; return w.every(x => h.includes(x)); });
  }
  function jobLine(r){
    const j = S.jobs[r.application_id]; if(!j) return null;
    const p = mk("p", "msg"); p.setAttribute("role", "status");
    if(!j.result){ p.className = "msg warn"; p.textContent = j.late ? "Saved, but the license run hasn't picked it up yet. The hourly portal sync (at :45) will." + (j.runNote ? " " + j.runNote : "")
                                                      : "Saved. The " + o.what + " is being made again, usually within 2 minutes. No email goes out." + (j.runNote ? " " + j.runNote : ""); }
    else if(/^done/.test(j.result)){ p.className = "msg ok"; p.textContent = "Made again " + new Date(j.doneAt || Date.now()).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) + ". The " + o.what + " link opens the new copy."; }
    else { p.className = "msg bad"; p.textContent = "Not made again: " + j.result.replace(/^(refused|not changed): /, "") + "."; }
    return p;
  }
  async function follow(id){
    const j = S.jobs[id]; if(!j || j.result) return;
    if(Date.now() - j.at > 8 * 60000){ j.late = true; o.rerender(); return; }
    const res = await o.check(j.file);
    if(res){ j.result = res; j.doneAt = Date.now(); o.rerender(); return; }
    setTimeout(() => follow(id), 30000);
  }
  function fill(){
    ul.textContent = "";
    const found = matches();
    if(found == null){ count.textContent = o.rows.length + " issued licenses. Type at least 2 letters or numbers."; return; }
    found.sort((a, b) => String(b._sortDate || "").localeCompare(String(a._sortDate || "")));
    count.textContent = found.length ? found.length + (found.length === 1 ? " license found" : " licenses found") + (found.length > 20 ? ". Showing the 20 newest; add a word to narrow it." : ".")
                                     : "No issued license matches. Try a last name, the dog's name or a tag number.";
    for(const r of found.slice(0, 20)){
      const id = r.application_id, li = mk("li");
      li.append(mk("span", "grow", o.title(r)), mk("span", "help", o.sub(r)));
      const l = o.link(r); if(l){ const a = mk("a", null, l.label); a.href = l.href; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
      const why = o.why(r), job = S.jobs[id], busy = job && !job.result && !job.late;
      if(why) li.append(mk("span", "help", why));
      else if(S.confirm[id]){
        const box = mk("div", "lic-find-confirm"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", "fq-" + id);
        const t = mk("p", "lic-text", "Make this " + o.what + " again from the register? It's saved over the old PDF. No email goes out, and the " + o.keeps + " stay the same."); t.id = "fq-" + id;
        const yes = mk("button", null, "Make it again"); yes.type = "button"; yes.id = "fyes-" + o.key + "-" + id; yes.disabled = !o.ready;
        const no = mk("button", "ghost", "Cancel"); no.type = "button";
        yes.addEventListener("click", async () => {
          yes.disabled = no.disabled = true; yes.textContent = "Saving…";
          const res = await o.save(r);
          delete S.confirm[id];
          if(!res.ok){ S.jobs[id] = { at:Date.now(), result:"refused: " + res.why.replace(/\.$/, "") }; }
          else { S.jobs[id] = { at:Date.now(), file:res.file, runNote: res.ran === false ? res.why : "" }; setTimeout(() => follow(id), 60000); }
          o.rerender(); setTimeout(() => { const b = document.getElementById("fmk-" + o.key + "-" + id); if(b) b.focus(); }, 0);
        });
        no.addEventListener("click", () => { delete S.confirm[id]; o.rerender(); setTimeout(() => { const b = document.getElementById("fmk-" + o.key + "-" + id); if(b) b.focus(); }, 0); });
        const acts = mk("div", "lic-acts"); acts.append(yes, no); box.append(t, acts); li.append(box);
      } else {
        const b = mk("button", "ghost", busy ? "Making it again…" : "Make it again"); b.type = "button"; b.id = "fmk-" + o.key + "-" + id; b.disabled = !o.ready || busy;
        b.addEventListener("click", () => { S.confirm[id] = true; o.rerender(); setTimeout(() => { const y = document.getElementById("fyes-" + o.key + "-" + id); if(y) y.focus(); }, 0); });
        li.append(b);
      }
      const jl = jobLine(r); if(jl) li.append(jl);
      ul.append(li);
    }
  }
  q.addEventListener("input", () => { S.q = q.value; S.confirm = {}; fill(); });
  q.addEventListener("focus", () => { const n = q.value.length; try{ q.setSelectionRange(n, n); }catch(e){} });
  const row = mk("div", "lic-find-row"); row.append(lab, q);
  d.append(row, help, count, ul);
  fill();
  d.hidden = !S.open;
  return d;
};
/* The "Reprint license" button in a section's link row (tablinks.js makes the row from the heading's links;
   without the row it sits with the heading's buttons). It shows or hides that section's find panel. */
window.wchLicReprintButton = function(key, sectionEl, state, rerender){
  if(!sectionEl) return;
  let b = document.getElementById("reprint-" + key);
  if(!b){
    b = document.createElement("button"); b.type = "button"; b.id = "reprint-" + key; b.className = "tl-link lic-reprint"; b.textContent = "Reprint license";
    b.setAttribute("aria-controls", "find-" + key);
    b.addEventListener("click", () => { state.open = !state.open; rerender(); if(state.open) setTimeout(() => { const q = document.getElementById("find-q-" + key); if(q) q.focus(); }, 0); });
  }
  const head = sectionEl.querySelector(".lic-head"), tools = head && head.querySelector(":scope > .lic-tools");
  const bar = head && head.nextElementSibling && head.nextElementSibling.matches(".tl-bar") ? head.nextElementSibling : null;
  const row = bar && bar.querySelector(".tl-chips");
  if(row){ if(b.parentNode?.parentNode !== row){ const li = document.createElement("li"); li.append(b); row.append(li); } }
  else if(tools && b.parentNode !== tools) tools.append(b);
  b.setAttribute("aria-expanded", state.open ? "true" : "false");
};

/* "Print envelope" (Luke, Dec 28 2026): one button in the dog section's link row that opens the #10
   envelope (envelope.js) for the most recently printed "Mail it to me" license whose tag isn't marked mailed
   yet, with the mailing address when the owner gave one. Print times are kept on this computer; a
   certificate printed elsewhere counts by its issue date. */
const PRINTED_AT_KEY = "wchDogPrintedAt";
function printedAt(){ try{ return JSON.parse(localStorage.getItem(PRINTED_AT_KEY) || "{}") || {}; }catch(e){ return {}; } }
function notePrintedAt(id){
  const m = printedAt(), now = Date.now(); m[id] = now;
  for(const k of Object.keys(m)) if(now - m[k] > 30 * 86400000) delete m[k];
  try{ localStorage.setItem(PRINTED_AT_KEY, JSON.stringify(m)); }catch(e){}
}
function envelopeTarget(c){
  const at = printedAt();
  const list = c.handover.filter(r => tagChoice(r) === "Mail" && isPrinted(r.application_id));
  list.sort((a, b) => (at[b.application_id] || 0) - (at[a.application_id] || 0) || (parseDate(b.issued_date) || 0) - (parseDate(a.issued_date) || 0));
  return list[0] || null;
}
function envelopeButton(c){
  const panel = document.getElementById("panel-licenses"); if(!panel || !window.wchEnvelope) return;
  const head = panel.querySelector(".lic-head"), tools = head && head.querySelector(":scope > .lic-tools");
  const bar = head && head.nextElementSibling && head.nextElementSibling.matches(".tl-bar") ? head.nextElementSibling : null;
  const row = bar && bar.querySelector(".tl-chips");
  const r = envelopeTarget(c), old = document.getElementById("licEnvLast");
  let b;
  if(r){
    const name = ((r.owner_first || "") + " " + (r.owner_last || "")).trim();
    b = window.wchEnvelope.link({ size:"10", name, address:mailingAddress(r) }, "Print envelope ↗");
    b.className = "tl-link lic-envlast"; b.id = "licEnvLast";
    b.title = "Tag " + (tagOf(r.tag_number) || "") + " for " + name;
    b.setAttribute("aria-label", "Print envelope for tag " + (tagOf(r.tag_number) || "") + ", " + name);
  } else {
    b = el("button", "lic-reprint lic-envlast", "Print envelope"); b.type = "button"; b.id = "licEnvLast"; b.disabled = true;
    b.title = "No printed Mail it to me license is waiting to be mailed";
  }
  if(old && old.outerHTML === b.outerHTML) return;
  if(old){ old.replaceWith(b); return; }
  if(row){ const li = document.createElement("li"); li.append(b); row.append(li); }
  else if(tools) tools.append(b);
}

/* ---------- small helpers ---------- */
// printed here but maybe not in SharePoint's listing yet (a refresh can land in between)
function isPrinted(id){ return st.printed.has(id) || st.printedLocal.has(id); }
function todayISO(d){
  const p = new Intl.DateTimeFormat("en-CA", { timeZone:LIC.tz, year:"numeric", month:"2-digit", day:"2-digit" }).format(d || new Date());
  return p; // en-CA gives YYYY-MM-DD
}
/* Register cells come back as Excel shows them: 12/09/2026, 2026-12-09, 2026-12-09 10:14, 12/9/2026 10:14 AM */
function parseDate(v){
  const t = String(v || "").trim(); if(!t) return null;
  let m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?/.exec(t);
  if(m) return new Date(+m[1], +m[2]-1, +m[3], +(m[4]||0), +(m[5]||0));
  m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP]M)?)?/i.exec(t);
  if(m){ let h = +(m[4]||0); if(m[6]){ h = h % 12 + (/p/i.test(m[6]) ? 12 : 0); } return new Date(+m[3], +m[1]-1, +m[2], h, +(m[5]||0)); }
  return null;
}
function dayText(v){ const d = parseDate(v); return d ? d.toLocaleDateString([], { month:"short", day:"numeric", year:"numeric" }) : String(v || ""); }
function money(v){ const n = parseFloat(String(v || "").replace(/[$,]/g, "")); return isFinite(n) ? "$" + n.toFixed(2) : ""; }
function tagOf(v){ const t = String(v || "").replace(/^'/, "").trim(); return t; }
function tagNum(v){ const t = tagOf(v); return /^\d+$/.test(t) ? +t : null; }
const low = v => String(v || "").trim().toLowerCase();
function https(u){ return /^https:\/\//.test(String(u || "")) ? String(u) : ""; }

function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out.join("\n");
}

/* ---------- reading the workbook text ---------- */
/* read_resource gives each sheet as "## Sheet: <name> — N rows × M columns (A1:..)" then tab-separated
   rows. A cell holding a line break continues on the next line, so a register row starts only on a
   line that begins with an application number. */
function parseWorkbook(text){
  const sheets = {};
  const parts = String(text || "").split(/^## Sheet: /m).slice(1);
  for(const part of parts){
    const nl = part.indexOf("\n");
    const name = part.slice(0, nl).replace(/\s+—.*$/, "").trim();
    const lines = part.slice(nl + 1).split("\n");
    const end = lines.findIndex(l => /^(Formulas\b|\[(Sheets|truncated)|## )/.test(l));
    const body = end >= 0 ? lines.slice(0, end) : lines;
    while(body.length && !body[0].trim()) body.shift();
    if(!body.length){ sheets[name] = { headers:[], lines:[] }; continue; }
    sheets[name] = { headers: body[0].split("\t").map(h => h.trim()), lines: body.slice(1) };
  }
  return sheets;
}
function registerRows(sheet){
  if(!sheet || !sheet.headers.includes("application_id")) return null;
  const H = sheet.headers, rows = [];
  for(const line of sheet.lines){
    if(/^\[\d+ empty rows?\]$/.test(line.trim())) continue;
    if(/^[A-Z]{2,4}-[A-Za-z0-9-]+\t/.test(line)) rows.push(line.split("\t"));
    else if(rows.length && line !== "") { const r = rows[rows.length-1]; const bits = line.split("\t"); r[r.length-1] += "\n" + bits[0]; r.push(...bits.slice(1)); }
  }
  return rows.map(cells => { const o = {}; H.forEach((h, i) => o[h] = (cells[i] || "").trim()); return o; });
}
function stockOf(sheet){
  const out = {};
  if(!sheet || !sheet.headers.includes("license_year")) return out;
  const H = sheet.headers;
  for(const line of sheet.lines){
    const c = line.split("\t"), o = {}; H.forEach((h, i) => o[h] = (c[i] || "").trim());
    const y = parseInt(o.license_year, 10), a = parseInt(o.first_tag, 10), b = parseInt(o.last_tag, 10);
    if(y > 2000 && a > 0 && b >= a && String(y) === o.license_year) out[y] = { first:a, last:b };
  }
  return out;
}
function printedNames(text){
  const set = new Set(), re = /printed-(DOG-\d{8}-(?:\d{2,3}|[A-Z0-9]{4}))\.json \(file/g; let m;
  while((m = re.exec(text))) set.add(m[1]);
  return set;
}
function processedUri(text, name){
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const m = new RegExp(esc + " \\(file, [\\d,]+ bytes\\) (file:\\/\\/\\/[A-Za-z0-9!_-]+\\/[A-Z0-9]{34})").exec(text);
  return m ? m[1] : null;
}

/* ---------- pending (survives a reload; shared by nothing else) ---------- */
function loadPending(){ try{ const v = JSON.parse(localStorage.getItem(PENDING_KEY) || "{}"); return v && typeof v === "object" ? v : {}; }catch(e){ return {}; } }
function savePending(){ try{ localStorage.setItem(PENDING_KEY, JSON.stringify(st.pending)); }catch(e){} }
function loadLocal(){
  try{ const v = JSON.parse(localStorage.getItem(LOCAL_KEY) || "{}"); return { given:v.given || {}, choice:v.choice || {}, nr:v.nr || {}, quick:v.quick || {}, fin:v.fin || {}, cert:v.cert || {} }; }
  catch(e){ return { given:{}, choice:{}, nr:{}, quick:{}, fin:{} }; }
}
function saveLocal(){ try{ localStorage.setItem(LOCAL_KEY, JSON.stringify(st.local)); }catch(e){} }
// the register's value, or what the clerk just recorded here (until the register catches up)
function tagGiven(r){ return r.tag_given || ((st.local.given[r.application_id] || {}).text) || ""; }
function tagChoice(r){ return r.tag_delivery || ((st.local.choice[r.application_id] || {}).choice) || ""; }
function settleLocal(){
  const now = Date.now();
  for(const kind of ["given", "choice"]) for(const [id, v] of Object.entries(st.local[kind])){
    const r = st.rows && st.rows.find(x => x.application_id === id);
    const shown = r && (kind === "given" ? r.tag_given : r.tag_delivery);
    if(shown || now - v.at > LIC.forgetMs) delete st.local[kind][id];
  }
  for(const [id, v] of Object.entries(st.local.nr)){
    const r = st.rows && st.rows.find(x => x.application_id === id);
    const shown = r && (v.undo ? r.payment_status !== NOT_RECEIVED : r.payment_status === NOT_RECEIVED);
    if(shown || (r && low(r.payment_status) === "paid") || now - v.at > LIC.forgetMs) delete st.local.nr[id];
  }
  // a quick issue stays here (reserving its tag) until the register shows the row; kept up to a day
  for(const [id, v] of Object.entries(st.local.quick)){
    if((st.rows && st.rows.some(x => x.application_id === id)) || now - v.at > 24 * 3600000) delete st.local.quick[id];
  }
  for(const [id, v] of Object.entries(st.local.fin)){
    const r = st.rows && st.rows.find(x => x.application_id === id);
    if((r && r.source !== QUICK_SOURCE) || now - v.at > LIC.forgetMs) delete st.local.fin[id];
  }
  // a finished application's "Hand over this tag" card stays until Done, or a day
  for(const [id, v] of Object.entries(st.local.cert)) if(now - v.at > 24 * 3600000) delete st.local.cert[id];
  saveLocal();
}
/* Where to mail the tag: the separate mailing address (mail_* columns) when the owner gave one,
   otherwise the home address. Same rule as has_mailing() in dog_licenses.py. */
function mailingAddress(r){
  const pre = String(r.mail_address1 || "").trim() && String(r.mail_city || "").trim() ? "mail_" : "";
  const g = k => String(r[pre + k] || "").replace(/^'/, "").trim();
  const cityLine = [g("city"), [g("state"), g("zip")].filter(Boolean).join(" ")].filter(Boolean).join(", ");
  return [g("address1"), g("address2"), cityLine].filter(Boolean);
}

/* ---------- payment not received (dog_licenses.py emails the owner once, LIC.reminderDays later) ---------- */
const NOT_RECEIVED = "Not received";
function lastNoteDate(r, words){
  const re = new RegExp(words.replace(/[()]/g, "\\$&") + " (\\d{4}-\\d{2}-\\d{2})", "g"); let m, last = "";
  while((m = re.exec(r.clerk_notes || ""))) last = m[1];
  return last;
}
function addDays(iso, n){ const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }
// { since, due, sent } when payment is marked not received (register, or just marked here), else null
function notReceived(r){
  const loc = st.local.nr[r.application_id];
  if(loc && loc.undo) return null;
  if(r.payment_status !== NOT_RECEIVED && !loc) return null;
  const since = (r.payment_status === NOT_RECEIVED && lastNoteDate(r, "Payment not received (marked in Clerk Hub)")) || (loc && loc.day) || todayISO();
  const sentDay = lastNoteDate(r, "Payment reminder emailed");
  return { since, due:addDays(since, LIC.reminderDays), sent: sentDay && sentDay >= since ? sentDay : "" };
}

/* ---------- what needs the clerk ---------- */
const ours = r => r.application_id && ID_RE.test(r.application_id) && low(r.imported_from) !== "ascent";
function classify(now){
  const out = { waiting:[], problems:[], handover:[], pickup:[], progress:[], recent:[], finish:[], used:{}, holders:{} };
  if(!st.rows) return out;
  const today = parseDate(todayISO());
  for(const r of allRows()){
    if(low(r.status) === "void") continue;
    const y = parseInt(r.license_year, 10), n = tagNum(r.tag_number);
    if(n != null){ const k = y + ":" + n; (out.holders[k] = out.holders[k] || []).push(r); }
    if(st.stock[y] && n != null && n >= st.stock[y].first && n <= st.stock[y].last) (out.used[y] = out.used[y] || new Set()).add(n);
  }
  for(const [k, list] of Object.entries(out.holders)){
    const [y, n] = k.split(":");
    if(list.length > 1 && st.stock[y]) out.problems.push({ kind:"dup", year:+y, tag:+n, list });
  }
  for(const r of allRows()){
    if(!ours(r) || low(r.status) === "void") continue;
    const id = r.application_id, status = low(r.status), paid = low(r.payment_status) === "paid";
    const sub = parseDate(r.submitted), ageMin = sub ? (now - sub) / 60000 : 0;
    if(r.source === QUICK_SOURCE){ out.finish.push(r); continue; }
    const p = st.pending[id];
    if(p){ out.progress.push(r); continue; }
    if(status === "received" && !paid){ out.waiting.push(r); }
    else if(status === "received" && paid){ out.problems.push({ r, kind:"paid-not-issued" }); }
    if(status === "issued" && paid && tagOf(r.tag_number) && !r.license_cert_sent) out.problems.push({ r, kind:"no-cert" });
    if(status === "received" && !tagOf(r.tag_number) && ageMin > LIC.noTagAfterMin) out.problems.push({ r, kind:"no-tag" });
    if(!r.confirmation_sent && /@/.test(r.email || "") && ageMin > LIC.confirmAfterMin && status !== "issued") out.problems.push({ r, kind:"no-confirm" });
    if(status === "issued" && paid && !tagGiven(r)) (tagChoice(r) === "Pick up" ? out.pickup : out.handover).push(r);
    if(status === "issued" && parseDate(r.issued_date)) out.recent.push(r);
  }
  for(const [y, s] of Object.entries(st.stock)){
    const left = (s.last - s.first + 1) - ((out.used[y] && out.used[y].size) || 0);
    if(left <= LIC.lowStock) out.problems.push({ kind:"stock", year:+y, left, s });
  }
  out.recent.sort((a, b) => (parseDate(b.issued_date) || 0) - (parseDate(a.issued_date) || 0));
  out.recent = out.recent.slice(0, 12);
  out.waiting.sort((a, b) => (parseDate(a.submitted) || 0) - (parseDate(b.submitted) || 0));
  const byIssued = (a, b) => (parseDate(a.issued_date) || 0) - (parseDate(b.issued_date) || 0);
  out.handover.sort(byIssued); out.pickup.sort(byIssued);
  out.finish.sort((a, b) => (parseDate(a.submitted) || 0) - (parseDate(b.submitted) || 0));
  return out;
}
function badgeCount(c){ return c.waiting.length + c.problems.length + c.handover.length + c.finish.length; }

/* ---------- quick issue: the tag goes out at the counter now, the rest of the form later ---------- */
// register rows plus quick issues saved here that the register doesn't show yet (they hold their tag)
function allRows(){
  const rows = st.rows ? st.rows.slice() : [];
  for(const [id, q] of Object.entries(st.local.quick)) if(!rows.some(r => r.application_id === id)) rows.push(Object.assign({ _local:true }, q.row));
  return rows;
}
function salesYears(d){
  const now = d || new Date(), y = +todayISO(now).slice(0, 4);
  const [m, day] = LIC.nextYearFrom.split("-").map(Number);
  return todayISO(now).slice(5) >= String(m).padStart(2, "0") + "-" + String(day).padStart(2, "0") ? [y, y + 1] : [y];
}
function usedTags(year){
  const set = new Set();
  for(const r of allRows()) if(low(r.status) !== "void" && parseInt(r.license_year, 10) === year && tagNum(r.tag_number) != null) set.add(tagNum(r.tag_number));
  return set;
}
// the lowest unused tag for that year on the Tag Stock sheet, or null (year not set up, or none left)
function nextTag(year){
  const s = st.stock[year]; if(!s) return null;
  const used = usedTags(year);
  for(let n = s.first; n <= s.last; n++) if(!used.has(n)) return n;
  return null;
}
function tagHolder(year, n){ return allRows().find(r => low(r.status) !== "void" && parseInt(r.license_year, 10) === year && tagNum(r.tag_number) === n) || null; }
function newAppId(){
  // DOG-YYYYMMDD-NN: two digits at the end (Luke, Dec 27 2026), never one already in the register
  const head = "DOG-" + todayISO().replace(/-/g, "") + "-", taken = new Set(allRows().map(r => r.application_id));
  let free = [];
  for(let n = 0; n < 100; n++){ const id = head + String(n).padStart(2, "0"); if(!taken.has(id)) free.push(id); }
  if(!free.length) for(let n = 100; n < 1000; n++){ const id = head + n; if(!taken.has(id)) free.push(id); }
  const b = crypto.getRandomValues(new Uint32Array(1));
  return free[b[0] % free.length];
}
function nowLocal(){
  const p = new Intl.DateTimeFormat("en-GB", { timeZone:LIC.tz, hour:"2-digit", minute:"2-digit", hour12:false }).format(new Date());
  return todayISO() + " " + p;
}
function quickFee(fixed, late){ const base = fixed === "Yes" ? LIC.fees.fixed : LIC.fees.intact, l = late ? LIC.fees.late : 0; return { base, late:l, total:base + l }; }
const phoneOk = t => /^[0-9()+.\- ]{7,20}$/.test(t) && t.replace(/\D/g, "").length >= 10;

function field(label, input, opt){
  const f = el("label", "field"); const sp = el("span", null, label); if(opt) sp.append(el("em", "opt", " (optional)")); f.append(sp, input); return f;
}
function textInput(name, max, attrs){
  const i = el("input"); i.type = (attrs && attrs.type) || "text"; i.name = name; i.maxLength = max; i.autocomplete = "off";
  if(attrs) for(const [k, v] of Object.entries(attrs)) if(k !== "type") i.setAttribute(k, v);
  return i;
}
function radios(legend, name, opts, idBase){
  const fs = el("fieldset"); fs.append(el("legend", null, legend));
  for(const [val, label] of opts){ const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = val; rb.id = idBase + "-" + val.replace(/\W/g, ""); lab.append(rb, document.createTextNode(label)); fs.append(lab); }
  return fs;
}
const picked = (form, name) => (form.querySelector("input[name='" + name + "']:checked") || {}).value || "";

/* Optional separate mailing address (Luke, Dec 28 2026), on Quick issue and Finish application. Ticking
   "Mailing address is different" shows the boxes; it's never required. When ticked, street, city, state and
   ZIP are needed so the address is usable. It's saved in the register's mail_* columns (the same ones the
   website form fills), which the Mail card and Print envelope use. */
function mailingBox(idBase, cur){
  const has = !!String(cur.mail_address1 || "").trim();
  const wrap = el("div", "lic-mailbox");
  const tl = el("label", "lic-check"); const tick = el("input"); tick.type = "checkbox"; tick.id = idBase + "-maildiff"; tick.checked = has;
  tl.append(tick, document.createTextNode("Mailing address is different (optional), for example a PO box or a winter address"));
  const fs = el("fieldset", "lic-group"); fs.append(el("legend", null, "Mailing address"));
  const row = el("div", "row"), inp = {};
  for(const [n, label, max] of [["mail_address1", "Street or PO box", 100], ["mail_address2", "Address line 2", 100], ["mail_city", "City", 60], ["mail_state", "State", 2], ["mail_zip", "ZIP", 10]]){
    const i = textInput(n, max, { id:idBase + "-" + n }); i.value = String(cur[n] || "").replace(/^'/, "");
    if(n === "mail_state") i.classList.add("short");
    if(n === "mail_zip") i.inputMode = "numeric";
    inp[n] = i; row.append(field(label, i, n === "mail_address2"));
  }
  fs.append(row); fs.hidden = !has;
  tick.addEventListener("change", () => { fs.hidden = !tick.checked; if(tick.checked) inp.mail_address1.focus(); });
  wrap.append(tl, fs);
  const read = () => {
    const o = {}; for(const [n, i] of Object.entries(inp)) o[n] = tick.checked ? i.value.trim() : "";
    if(o.mail_state) o.mail_state = o.mail_state.toUpperCase();
    return o;
  };
  const problems = () => {
    if(!tick.checked) return [];
    const o = read(), out = [];
    if(!o.mail_address1) out.push([inp.mail_address1, "Enter the mailing street or PO box, or untick Mailing address is different."]);
    if(!o.mail_city) out.push([inp.mail_city, "Enter the mailing city."]);
    if(!/^[A-Z]{2}$/.test(o.mail_state)) out.push([inp.mail_state, "Use the 2-letter state for the mailing address, like WI."]);
    if(!/^\d{5}(-\d{4})?$/.test(o.mail_zip)) out.push([inp.mail_zip, "Enter a 5-digit ZIP code for the mailing address."]);
    return out;
  };
  return { el:wrap, read, problems, tick };
}

function quickForm(){
  if(st.quickForm) return st.quickForm;
  const box = el("form", "lic-pay lic-quick"); box.noValidate = true; box.setAttribute("aria-label", "Quick issue a tag");
  const years = salesYears();
  const yearSel = el("select"); yearSel.name = "year"; yearSel.id = "qi-year";
  if(years.length > 1){ const o = el("option", null, "Choose…"); o.value = ""; yearSel.append(o); }
  for(const y of years){ const o = el("option", null, String(y)); o.value = String(y); yearSel.append(o); }
  const tag = textInput("tag", 8, { inputmode:"numeric", id:"qi-tag" });
  const tagHelp = el("p", "help"); tagHelp.id = "qi-taghelp";
  tag.setAttribute("aria-describedby", "qi-taghelp");
  const row1 = el("div", "row"); row1.append(field("License year", yearSel), field("Tag to hand over", tag));
  const timing = radios("On time or late?", "timing", [["ontime", "On time"], ["late", "Late (+$" + LIC.fees.late + ")"]], "qi-timing");
  const first = textInput("owner_first", 60, { id:"qi-first", autocomplete:"given-name" }), last = textInput("owner_last", 60, { id:"qi-last" });
  const phone = textInput("phone", 20, { type:"tel", id:"qi-phone" }), pet = textInput("pet_name", 40, { id:"qi-pet" });
  const row2 = el("div", "row"); row2.append(field("Owner first name", first), field("Owner last name", last), field("Phone", phone), field("Dog's name", pet));
  const fixed = radios("Spayed or neutered?", "fixed", [["Yes", "Yes ($" + LIC.fees.fixed + ")"], ["No", "No ($" + LIC.fees.intact + ")"]], "qi-fixed");
  const pay = radios("Paid by", "method", [["Cash", "Cash"], ["Check", "Check"], ["QuickBooks", "QuickBooks"]], "qi-pay");
  const ck = textInput("check", 12, { inputmode:"numeric", id:"qi-check" }); const ckF = field("Check number", ck);
  const rabL = el("label"); const rab = el("input"); rab.type = "checkbox"; rab.name = "rabies"; rab.id = "qi-rabies";
  rabL.append(rab, document.createTextNode("I checked the rabies vaccination"));
  const total = el("p", "lic-total"); total.id = "qi-total"; total.setAttribute("aria-live", "polite");
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Issue tag"); go.type = "submit"; go.id = "qi-go";
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no);
  const mail = mailingBox("qi", {});
  box.append(row1, tagHelp, timing, row2, mail.el, fixed, pay, ckF, rabL, total, err, acts);
  let tagTyped = false;   // the clerk typed a different tag; don't overwrite it
  tag.addEventListener("input", () => { tagTyped = tag.value.trim() !== ""; });
  const sync = () => {
    const y = parseInt(yearSel.value, 10), thisYear = +todayISO().slice(0, 4);
    timing.hidden = !(y === thisYear);
    if(timing.hidden) for(const r of timing.querySelectorAll("input")) r.checked = false;
    ckF.hidden = picked(box, "method") !== "Check";
    const nt = y ? nextTag(y) : null;
    if(!tagTyped) tag.value = nt != null ? String(nt) : "";
    tagHelp.textContent = !y ? "Choose the license year to see the next tag."
      : !st.stock[y] ? y + " isn't on the Tag Stock sheet: type the number of the tag you hand over."
      : nt == null && !tagTyped ? "No " + y + " tags left on the Tag Stock sheet: type the number of the tag you hand over."
      : tagTyped && String(nt) !== tag.value.trim() ? "You typed a different tag than the next one (" + (nt == null ? "none left" : nt) + "). That's fine if that's the tag you hand over."
      : "The next unused " + y + " tag. Change it only if you hand over a different one.";
    const f = picked(box, "fixed");
    const fee = f ? quickFee(f, picked(box, "timing") === "late") : null;
    total.textContent = fee ? "Total " + money(fee.total) + (fee.late ? " (" + money(fee.base) + " + " + money(fee.late) + " late fee)" : "") : "";
    go.textContent = tag.value.trim() ? "Issue tag " + tag.value.trim() : "Issue tag";
  };
  box.addEventListener("input", sync); box.addEventListener("change", sync);
  box.__sync = () => { sync(); };
  box.__resetTag = () => { tagTyped = false; sync(); };
  no.addEventListener("click", () => { st.quickOpen = false; st.quickForm = null; render(); const b = document.getElementById("qi-open"); if(b) b.focus(); });
  box.addEventListener("submit", e => {
    e.preventDefault();
    const y = parseInt(yearSel.value, 10), t = tag.value.trim().replace(/^'/, ""), thisYear = +todayISO().slice(0, 4);
    const v = { year:y, tag:t, timing: y === thisYear ? picked(box, "timing") : "ontime", first:first.value.trim(), last:last.value.trim(),
                phone:phone.value.trim(), pet:pet.value.trim(), fixed:picked(box, "fixed"), method:picked(box, "method"), check:ck.value.trim(), rabies:rab.checked, mail:mail.read() };
    const holder = y && /^\d{1,8}$/.test(t) ? tagHolder(y, +t) : null;
    const problems = [
      [!y, "Choose the license year.", yearSel],
      [!/^\d{1,8}$/.test(t), "Enter the tag number (digits only).", tag],
      [!!holder, holder ? "Tag " + t + " is already on " + holder.application_id + " (" + [holder.owner_first, holder.owner_last].join(" ").trim() + "). Hand over a different tag." : "", tag],
      [y === thisYear && !v.timing, "Choose on time or late.", timing.querySelector("input")],
      [!v.first, "Enter the owner's first name.", first], [!v.last, "Enter the owner's last name.", last],
      [!phoneOk(v.phone), "Enter a 10-digit phone number.", phone], [!v.pet, "Enter the dog's name.", pet],
      ...mail.problems().map(([i, t]) => [true, t, i]),
      [!v.fixed, "Choose whether the dog is spayed or neutered.", fixed.querySelector("input")],
      [!v.method, "Choose how it was paid.", pay.querySelector("input")],
      [v.method === "Check" && !/^\d{1,12}$/.test(v.check), "Enter the check number (digits only).", ck],
      [!v.rabies, "Check “I checked the rabies vaccination” first.", rab],
    ].filter(p => p[0]);
    if(problems.length){ err.textContent = problems[0][1]; err.hidden = false; problems[0][2].focus(); return; }
    err.hidden = true;
    quickIssue(v, box, go, no, err);
  });
  setTimeout(() => { if(box.isConnected) (years.length > 1 ? yearSel : first).focus(); sync(); }, 0);
  st.quickForm = box;
  return box;
}

async function quickIssue(v, box, go, no, err){
  go.disabled = true; no.disabled = true; go.textContent = "Checking the register…";
  // read the register again right before issuing, so a tag given out a moment ago isn't reused
  await load(true);
  const holder = tagHolder(v.year, +v.tag);
  if(holder){
    go.disabled = false; no.disabled = false;
    box.__resetTag();
    err.textContent = "Tag " + v.tag + " was just given to " + holder.application_id + ". " + (nextTag(v.year) != null ? "Hand over tag " + nextTag(v.year) + " instead (filled in above)." : "Type the tag you hand over.");
    err.hidden = false; box.querySelector("#qi-tag").focus(); return;
  }
  go.textContent = "Saving…";
  const id = newAppId(), fee = quickFee(v.fixed, v.timing === "late");
  const res = await sendNote("quick-issue", id, { license_year:String(v.year), tag_number:v.tag, timing:v.timing, owner_first:v.first, owner_last:v.last,
    phone:v.phone, pet_name:v.pet, spayed_neutered:v.fixed, payment_type:v.method, check_number: v.method === "Check" ? v.check : "",
    ...(v.mail && v.mail.mail_address1 ? v.mail : {}),
    rabies_seen:true, submitted:nowLocal(), _help:"Quick issue at the counter. dog_licenses.py adds the register row and holds the certificate until Finish application." });
  if(!res.ok){ go.disabled = false; no.disabled = false; go.textContent = "Issue tag " + v.tag; err.textContent = res.why; err.hidden = false; return; }
  const day = todayISO();
  st.local.quick[id] = { at:Date.now(), row:{ application_id:id, submitted:nowLocal(), source:QUICK_SOURCE, status:"Issued", license_year:String(v.year), tag_number:v.tag,
    issued_date:day, payment_status:"Paid", payment_type:v.method, total_due:String(fee.total), owner_first:v.first, owner_last:v.last, phone:v.phone,
    pet_name:v.pet, spayed_neutered:v.fixed, tag_delivery:"Counter", tag_given:"Handed over at the counter " + day, ...(v.mail && v.mail.mail_address1 ? v.mail : {}) } };
  saveLocal();
  st.quickOpen = false; st.quickForm = null;
  st.quickDone = { id, tag:v.tag, pet:v.pet, owner:v.first + " " + v.last, total:fee.total, method:v.method, ran:res.ran, why:res.why };
  render(); schedule();
  setTimeout(() => { const h = document.getElementById("qi-done"); if(h) h.focus(); }, 0);
}

/* ---------- "Hand over this tag" with the certificate (Luke, Dec 28 2026) ----------
   After Finish application, the license shows here with a Print certificate button that loads until the
   GitHub run has made the PDF. "Open the certificate for printing as soon as it's ready" opens it in a new
   tab by itself; the tab is opened when you press Finish (browsers only allow new tabs from a press) and
   shows the certificate once it's made. The choice is remembered on this computer. */
const AUTO_KEY = "wchDogAutoPrint";
function autoPrintOn(){ try{ return localStorage.getItem(AUTO_KEY) === "1"; }catch(e){ return false; } }
function setAutoPrint(on){ try{ if(on) localStorage.setItem(AUTO_KEY, "1"); else localStorage.removeItem(AUTO_KEY); }catch(e){} }
function certOf(id){ const r = st.rows && st.rows.find(x => x.application_id === id); return r ? https(r.license_cert_file) : ""; }
function openWaitTab(r){
  let w = null; try{ w = window.open("", "_blank"); }catch(e){ w = null; }
  if(!w) return null;
  try{
    w.document.title = "Making the certificate";
    w.document.body.style.cssText = "font:16px system-ui,sans-serif;margin:40px;color:#1d3b3f";
    w.document.body.textContent = "Making the certificate for tag " + (tagOf(r.tag_number) || "") + ". It opens here by itself when it's ready, usually within 2 minutes. Then print it.";
  }catch(e){}
  return w;
}
function certCard(id){
  const d = st.local.cert[id], cert = certOf(id), r = st.rows && st.rows.find(x => x.application_id === id);
  const c = el("article", "lic-card lic-handed"); c.id = "cert-" + id;
  const h = el("p", "lic-text", "Hand over this tag"); c.append(h, el("p", "lic-bigtag", "Tag " + (d.tag || tagOf(r && r.tag_number) || "")));
  c.append(el("p", "lic-text", [d.pet, d.owner].filter(Boolean).join(" · ") + ". The application is finished; " + (cert ? "the certificate is ready." : "the certificate is being made" + (d.email ? " and emailed" : "") + ".")));
  const acts = el("div", "lic-acts"); const msg = el("p", "msg"); msg.setAttribute("role", "status");
  if(cert){
    const a = el("a", "btn", isPrinted(id) ? "Print again ↗" : "Print certificate ↗"); a.href = cert; a.target = "_blank"; a.rel = "noopener";
    a.addEventListener("click", () => markPrinted(id, msg)); acts.append(a);
    const w = st.certWins[id];
    if(w && !d.opened){ d.opened = true; saveLocal(); try{ if(!w.closed){ w.location.href = cert; markPrinted(id, msg); } }catch(e){} delete st.certWins[id]; }
  } else {
    const b = el("button", "lic-loading", "Making the certificate…"); b.type = "button"; b.disabled = true; b.setAttribute("aria-busy", "true");
    b.prepend(el("span", "lic-spin")); acts.append(b);
    if(Date.now() - d.at > LIC.giveUpMs) { msg.className = "msg warn"; msg.textContent = "It's taking longer than usual. If it doesn't come, check Problems below or the run history."; }
  }
  const autoL = el("label", "lic-check"); const auto = el("input"); auto.type = "checkbox"; auto.checked = autoPrintOn(); auto.id = "cert-auto-" + id;
  autoL.append(auto, document.createTextNode("Open it for printing as soon as it's ready"));
  auto.addEventListener("change", () => {
    setAutoPrint(auto.checked);
    // ticked while waiting: open the tab now (from this press), it shows the certificate when it's made
    if(auto.checked && !cert && !st.certWins[id]){ const w = openWaitTab(r || { tag_number:d.tag }); if(w){ st.certWins[id] = w; d.opened = false; saveLocal(); } }
  });
  const ok = el("button", "ghost", "Done"); ok.type = "button";
  ok.addEventListener("click", () => { delete st.local.cert[id]; delete st.certWins[id]; saveLocal(); render(); const b = document.getElementById("qi-open"); if(b) b.focus(); });
  acts.append(ok);
  if(!cert) c.append(autoL);
  if(st.msgs[id]){ msg.className = "msg " + st.msgs[id].cls; msg.textContent = st.msgs[id].text; }
  acts.append(msg); c.append(acts);
  return c;
}

function quickSection(){
  const s = el("section", "lic-sec lic-quicksec"); s.append(el("h3", null, "Quick issue at the counter"));
  for(const id of Object.keys(st.local.cert).sort((a, b) => st.local.cert[b].at - st.local.cert[a].at)) s.append(certCard(id));
  if(st.quickDone){
    const d = st.quickDone, c = el("article", "lic-card lic-handed");
    const h = el("p", "lic-text", "Hand over this tag"); h.id = "qi-done"; h.tabIndex = -1;
    c.append(h, el("p", "lic-bigtag", "Tag " + d.tag));
    c.append(el("p", "lic-text", d.pet + " · " + d.owner + " · " + money(d.total) + " " + (d.method === "QuickBooks" ? "QuickBooks" : d.method.toLowerCase()) + ". It's recorded as handed over at the counter; finish the application below when you have the paperwork."));
    if(!d.ran){ const m = el("p", "msg warn", d.why); m.setAttribute("role", "status"); c.append(m); }
    const acts = el("div", "lic-acts");
    const again = el("button", null, "Quick issue another"); again.type = "button"; again.disabled = !st.mcp;
    again.addEventListener("click", () => { st.quickDone = null; st.quickOpen = true; render(); });
    const ok = el("button", "ghost", "Done"); ok.type = "button";
    ok.addEventListener("click", () => { st.quickDone = null; render(); const b = document.getElementById("qi-open"); if(b) b.focus(); });
    acts.append(again, ok); c.append(acts); s.append(c);
  } else if(st.quickOpen){
    s.append(quickForm()); st.quickForm.__sync();
  } else {
    const p = el("p", "help", "Hand the tag over right away with just the basics. The rest of the form goes in later, under Finish the application; the certificate is made then.");
    const b = el("button", null, "Quick issue a tag…"); b.type = "button"; b.id = "qi-open"; b.disabled = !st.mcp;
    b.addEventListener("click", () => { st.quickOpen = true; render(); });
    const acts = el("div", "lic-acts"); acts.append(b); s.append(p, acts);
  }
  return s;
}

/* ---------- finish the application (the rest of a quick issue) ---------- */
const VETS = ["Northwoods Animal Hospital", "Schuff Veterinary Hospital", "All Creatures Veterinary Clinic", "Hurley Area Animal Hospital"];
const MFRS = ["Boehringer Ingelheim", "Zoetis", "Merck", "Imrab", "Nobivac", "Vanguard"];
function datalist(id, items){ const d = el("datalist"); d.id = id; for(const v of items){ const o = el("option"); o.value = v; d.append(o); } return d; }

async function shrinkScan(file){
  if(file.type === "application/pdf" || /\.pdf$/i.test(file.name)){
    if(file.size > LIC.scanMaxBytes) throw new Error("That PDF is over 3 MB. Scan it as a photo (JPG) or at a lower resolution.");
    return { blob:file, ext:"pdf" };
  }
  if(!/^image\//.test(file.type)) throw new Error("Choose a photo (JPG or PNG) or a PDF.");
  if(file.size <= LIC.scanMaxBytes && (file.type === "image/jpeg" || file.type === "image/png")) return { blob:file, ext: file.type === "image/png" ? "png" : "jpg" };
  let bmp; try{ bmp = await createImageBitmap(file); }catch(e){ throw new Error("That picture couldn't be opened. Save it as a JPG and try again."); }
  for(const [side, q] of [[2200, .85], [1800, .8], [1400, .75], [1100, .7]]){
    const k = Math.min(1, side / Math.max(bmp.width, bmp.height));
    const cv = document.createElement("canvas"); cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
    const g = cv.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(bmp, 0, 0, cv.width, cv.height);
    const blob = await new Promise(res => cv.toBlob(res, "image/jpeg", q));
    if(blob && blob.size <= LIC.scanMaxBytes) return { blob, ext:"jpg" };
  }
  throw new Error("That picture is too large even after shrinking. Take it again a little farther away.");
}
function toBase64(blob){
  return new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1] || ""); fr.onerror = rej; fr.readAsDataURL(blob); });
}
/* Attachments up to 3 MB (Luke, Dec 28 2026). The Microsoft 365 connector takes 1 MB per file, so a bigger
   file goes up in pieces (name.p1of3, name.p2of3, ...) and the GitHub run (hub_pieces.py) joins them before
   it reads the note. Each upload is tried twice. Returns {} or { err }. */
const PIECE_BYTES = 700000, ONE_SHOT_BYTES = 1000000;
function readBytes(blob){ return new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(new Uint8Array(fr.result)); fr.onerror = rej; fr.readAsArrayBuffer(blob); }); }
async function uploadFile(parent, filename, blob, onStep){
  const bytes = await readBytes(blob);
  const send = async (name, part) => {
    const content = await toBase64(new Blob([part])); let up = {};
    for(let t = 0; t < 2; t++){
      up = await call(M365, "sharepoint_upload_file", { driveId:LIC.drive, parentItemId:parent, filename:name, conflictBehavior:"replace", contentBase64:content, expectedBytes:part.length });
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
  row.append(name, rm); input.__chosen = show;
  return row;
}

const FIN_FIELDS = [   // [name, label, max, required, type]
  ["owner_first", "Owner first name", 60, true], ["owner_last", "Owner last name", 60, true], ["phone", "Phone", 20, true, "tel"],
  ["email", "Email", 120, false, "email"], ["address1", "Street address", 100, true], ["address2", "Apartment, unit, PO box", 100, false],
  ["city", "City", 60, true], ["state", "State", 2, true], ["zip", "ZIP", 10, true],
  ["pet_name", "Dog's name", 40, true], ["breed", "Breed", 60, true], ["color", "Color", 40, true], ["sex", "Sex", 6, true, "select"],
  ["chip_number", "Microchip number", 30, false], ["veterinarian", "Veterinarian / clinic", 80, true], ["rabies_expiration", "Rabies vaccination expires", 10, true, "date"],
  ["vaccine_mfr", "Vaccine manufacturer", 40, true], ["vaccine_serial", "Vaccine serial / lot", 40, false], ["comments", "Comments", 500, false],
];
function finishForm(r){
  const id = r.application_id, key = "fin-" + id;
  if(st.forms[key]) return st.forms[key];
  const box = el("form", "lic-pay lic-finish"); box.noValidate = true; box.setAttribute("aria-label", "Finish the application for " + id);
  const inputs = {};
  const groups = [["Owner", ["owner_first", "owner_last", "phone", "email", "address1", "address2", "city", "state", "zip"]],
                  ["Dog", ["pet_name", "breed", "color", "sex", "chip_number"]],
                  ["Rabies vaccination", ["veterinarian", "rabies_expiration", "vaccine_mfr", "vaccine_serial"]]];
  for(const [title, names] of groups){
    const fs = el("fieldset", "lic-group"); fs.append(el("legend", null, title)); const row = el("div", "row");
    for(const n of names){
      const [, label, max, req, type] = FIN_FIELDS.find(f => f[0] === n);
      let inp;
      if(type === "select"){ inp = el("select"); inp.name = n; for(const [v, t] of [["", "Choose…"], ["Male", "Male"], ["Female", "Female"]]){ const o = el("option", null, t); o.value = v; inp.append(o); } }
      else inp = textInput(n, max, { type: type || "text", id:"fin-" + n + "-" + id });
      inp.id = "fin-" + n + "-" + id;
      const cur = String(r[n] || "").replace(/^'/, "");
      inp.value = cur || (n === "state" ? "WI" : n === "city" ? "Winchester" : n === "zip" ? "54557" : "");   // Winchester, WI 54557 by default (Luke, Dec 28 2026)
      if(n === "veterinarian"){ inp.setAttribute("list", "fin-vets"); }
      if(n === "vaccine_mfr"){ inp.setAttribute("list", "fin-mfrs"); }
      if(n === "state") inp.classList.add("short");
      if(n === "zip") inp.inputMode = "numeric";
      inputs[n] = inp; row.append(field(label, inp, !req));
    }
    fs.append(row); box.append(fs);
  }
  const mail = mailingBox("fin-" + id, r);
  const ownerFs = box.querySelector("fieldset.lic-group"); if(ownerFs) ownerFs.after(mail.el); else box.append(mail.el);
  box.append(datalist("fin-vets", VETS), datalist("fin-mfrs", MFRS));
  const com = el("textarea"); com.name = "comments"; com.maxLength = 500; com.rows = 2; com.id = "fin-comments-" + id; com.value = r.comments || ""; inputs.comments = com;
  box.append(field("Comments", com, true));
  const hasScan = !!https(r.rabies_cert_file);
  const scan = el("input"); scan.type = "file"; scan.accept = "image/*,.pdf,application/pdf"; scan.id = "fin-scan-" + id;
  const scanF = field(hasScan ? "Replace the rabies certificate scan" : "Rabies certificate scan", scan, true);
  const scanHelp = el("p", "help", "A photo or PDF of the whole certificate, up to 3 MB. Bigger photos are shrunk to fit.");
  const scanChosen = chosenFile(scan);
  const autoL = el("label", "lic-check"); const auto = el("input"); auto.type = "checkbox"; auto.id = "fin-auto-" + id; auto.checked = autoPrintOn();
  auto.addEventListener("change", () => setAutoPrint(auto.checked));
  autoL.append(auto, document.createTextNode("Open the certificate for printing as soon as it's ready"));
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Finish and make the certificate"); go.type = "submit"; go.id = "fin-go-" + id;
  const no = el("button", "ghost", "Cancel"); no.type = "button";
  acts.append(go, no);
  box.append(scanF, scanChosen, scanHelp, autoL, err, acts);
  no.addEventListener("click", () => { delete st.open[key]; delete st.forms[key]; render(); const b = document.getElementById("fin-open-" + id); if(b) b.focus(); });
  box.addEventListener("submit", async e => {
    e.preventDefault();
    const v = {}; for(const [n, inp] of Object.entries(inputs)) v[n] = inp.value.trim();
    if(v.state) v.state = v.state.toUpperCase();
    const bad = [];
    for(const [n, label, , req] of FIN_FIELDS) if(req && !v[n]) bad.push([n, label + " is required."]);
    if(v.email && !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(v.email)) bad.push(["email", "Enter just an email address, like name@example.com."]);
    if(v.state && !/^[A-Z]{2}$/.test(v.state)) bad.push(["state", "Use the 2-letter state, like WI."]);
    if(v.zip && !/^\d{5}(-\d{4})?$/.test(v.zip)) bad.push(["zip", "Enter a 5-digit ZIP code."]);
    if(v.phone && !phoneOk(v.phone)) bad.push(["phone", "Enter a 10-digit phone number."]);
    if(v.rabies_expiration && !/^\d{4}-\d{2}-\d{2}$/.test(v.rabies_expiration)) bad.push(["rabies_expiration", "Enter the expiration date."]);
    for(const [i, t] of mail.problems()) bad.push([i, t]);
    Object.assign(v, mail.read());   // empty when unticked, which clears a mailing address saved before
    const file = scan.files && scan.files[0];
    if(bad.length){ err.textContent = bad.length > 1 ? bad[0][1] + " (" + (bad.length - 1) + " more to fix)" : bad[0][1]; err.hidden = false; (typeof bad[0][0] === "string" ? (bad[0][0] === "scan" ? scan : inputs[bad[0][0]]) : bad[0][0]).focus(); return; }
    err.hidden = true; go.disabled = true; no.disabled = true;
    // the tab opens right at the press, before anything is sent: browsers block tabs opened later
    const win = auto.checked ? openWaitTab(r) : null;
    let scanName = "";
    if(file){
      go.textContent = "Uploading the scan…";
      try{
        const sc = await shrinkScan(file);
        scanName = "scan-" + id + "-" + Date.now() + "." + sc.ext;
        const up = await uploadFile(LIC.requests, scanName, sc.blob, (i, n) => { go.textContent = "Uploading the scan (" + i + " of " + n + ")…"; });
        if(up.err) throw new Error("Nothing was saved. " + errText(M365, up.err, "save to SharePoint"));
      }catch(x){ go.disabled = false; no.disabled = false; go.textContent = "Finish and make the certificate"; err.textContent = x.message || "The scan couldn't be uploaded."; err.hidden = false; if(win) try{ win.close(); }catch(e){} scan.focus(); return; }
    }
    go.textContent = "Saving…";
    const res = await sendNote("finish", id, { fields:v, scan:scanName });
    if(!res.ok && win) try{ win.close(); }catch(e){}
    if(!res.ok){ go.disabled = false; no.disabled = false; go.textContent = "Finish and make the certificate"; err.textContent = res.why; err.hidden = false; return; }
    st.local.fin[id] = { at:Date.now() };
    st.local.cert[id] = { at:Date.now(), tag:tagOf(r.tag_number) || "", pet:v.pet_name, owner:(v.owner_first + " " + v.owner_last).trim(), email:!!v.email, auto:!!win };
    if(win) st.certWins[id] = win;
    saveLocal();
    delete st.open[key]; delete st.forms[key];
    st.msgs[key] = { cls: res.ran ? "ok" : "warn", text: res.ran ? "Saved. The certificate is made" + (v.email ? " and emailed" : "") + " within about 2 minutes; Print certificate is at the top under Hand over this tag." : res.why };
    render(); schedule();
  });
  setTimeout(() => { const first = FIN_FIELDS.filter(f => f[3]).map(f => inputs[f[0]]).find(i => i && !i.value); if(box.isConnected && first) first.focus(); }, 0);
  st.forms[key] = box;
  return box;
}

function finishCard(r){
  const id = r.application_id, key = "fin-" + id;
  const c = el("article", "lic-card"); c.id = "card-" + id;
  const top = el("div", "lic-top"); const h = who(r); h.id = "fin-h-" + id; h.tabIndex = -1; top.append(h); c.append(top, meta(r));
  const missing = FIN_FIELDS.filter(f => f[3] && !r[f[0]]).map(f => f[1].toLowerCase());
  const f = el("div", "lic-flags");
  f.append(el("span", "chip", "Tag handed over at the counter " + dayText(r.issued_date)));
  if(st.local.fin[id]) f.append(el("span", "chip", "Finished; making the certificate"));
  else if(missing.length) f.append(el("span", "chip warn", "Still needed: " + missing.join(", ")));
  if(r._local) f.append(el("span", "chip", Date.now() - ((st.local.quick[id] || {}).at || 0) > LIC.giveUpMs ? "Not in the register yet: check Run history" : "Being added to the register"));
  c.append(f);
  if(st.open[key]) c.append(finishForm(r));
  else if(!st.local.fin[id]){
    const acts = el("div", "lic-acts");
    const b = el("button", null, "Finish application…"); b.type = "button"; b.id = "fin-open-" + id; b.disabled = !st.mcp;
    b.addEventListener("click", () => { st.open[key] = true; delete st.msgs[key]; render(); });
    acts.append(b); c.append(acts);
  }
  if(st.msgs[key]){ const m = el("p", "msg " + st.msgs[key].cls, st.msgs[key].text); m.setAttribute("role", "status"); c.append(m); }
  return c;
}

/* ---------- connector calls ---------- */
async function call(server, tool, input){
  try{ return { result: await st.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error", message:(err && err.message) || "" }; }
}
function errText(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "blocked_by_policy") return "Your organization's settings block this.";
  if(code === "tool_error") return server + " refused the request.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}

/* load(true) waits for a read already under way and then reads again (used right before a quick issue) */
async function load(fresh){
  if(!st.mcp) return;
  if(st.loading){ if(!fresh) return; await st.loadP; }
  st.loadP = loadNow(); return st.loadP;
}
async function loadNow(){
  st.loading = true; const btn = $("#licRefresh"); if(btn){ btn.disabled = true; btn.textContent = "Refreshing…"; }
  try{
    const [reg, pr] = await Promise.all([
      call(M365, "read_resource", { uri:"file:///" + LIC.drive + "/" + LIC.register, startPage:1, endPage:6 }),
      call(M365, "read_resource", { uri:"file:///" + LIC.drive + "/" + LIC.printed }),
    ]);
    if(reg.err){ st.err = reg.err; }
    else {
      const text = textsOf(reg.result);
      const sheets = parseWorkbook(text);
      const rows = registerRows(sheets["Register"]);
      if(!rows){ st.err = "format"; }
      else {
        st.err = null; st.rows = rows; st.stock = stockOf(sheets["Tag Stock"]);
        st.truncated = /\[truncated|were not read/.test(text) && !sheets["Tag Stock"];
        st.loadedAt = Date.now();
      }
    }
    if(!pr.err) st.printed = printedNames(textsOf(pr.result));
    await settlePending();
    if(st.rows) settleLocal();
  } finally {
    st.loading = false; if(btn){ btn.disabled = false; btn.textContent = "Refresh"; }
    render(); schedule();
  }
}

/* A pending request is finished when its row shows Issued with a certificate; if nothing has changed
   after a while, look for the note in Processed to learn why. */
async function settlePending(){
  const now = Date.now();
  for(const [id, p] of Object.entries(st.pending)){
    const r = st.rows && st.rows.find(x => x.application_id === id);
    if(now - p.at > LIC.forgetMs){ delete st.pending[id]; continue; }
    if(!r) continue;
    const paid = low(r.payment_status) === "paid";
    if(low(r.status) === "issued" && paid && https(r.license_cert_file) && r.license_cert_sent){ p.stage = 3; p.doneAt = p.doneAt || now; }
    else if(paid) p.stage = Math.max(p.stage || 1, 2);
    if(!paid && !p.result && now - p.at > LIC.giveUpMs && !p.checked){
      p.checked = true;
      const ls = await call(M365, "read_resource", { uri:"file:///" + LIC.drive + "/" + LIC.processed });
      const uri = ls.err ? null : processedUri(textsOf(ls.result), p.file);
      if(uri){
        const f = await call(M365, "read_resource", { uri });
        let note = null; try{ note = JSON.parse(textsOf(f.result)); }catch(e){}
        p.result = note && typeof note.result === "string" ? note.result : "filed without a result";
      }
    }
  }
  savePending();
}

function schedule(){
  clearTimeout(st.timer);
  const busy = Object.values(st.pending).some(p => (p.stage || 1) < 3 && !(p.result && !p.result.startsWith("done")))
            || Object.entries(st.local.cert).some(([id, d]) => !certOf(id) && Date.now() - d.at < 20 * 60000);
  st.timer = setTimeout(() => { if(!document.hidden) load(); else schedule(); }, busy ? LIC.fastRefreshMs : LIC.slowRefreshMs);
}

/* ---------- actions ---------- */
async function startRun(){
  // Make's connector (updated Dec 2026) runs a scheduled scenario once with no inputs. Portal sync starts
  // sync.yml, and dog_licenses.yml starts alongside it (workflow_run, requested).
  const r = await call(MAKE, "scenario_run", { scenarioId: LIC.makeScenario });
  return r.err ? { ok:false, why: errText(MAKE, r.err, "start the dog license run") } : { ok:true };
}

async function markPaid(r, form){
  const id = r.application_id;
  if(st.busy[id]) return;
  st.busy[id] = true; renderCard(id);
  const stamp = Date.now();
  const file = "request-" + id + "-" + stamp + ".json";
  const note = { kind:"mark-paid", application_id:id, payment_type:form.method, check_number: form.method === "Check" ? form.check : "",
                 payment_date:form.date, rabies_checked:true, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
                 _help:"Saved by the Clerk Hub's Licenses tab. dog_licenses.py applies it on its next run and files it in Processed." };
  const up = await call(M365, "sharepoint_upload_file", { driveId:LIC.drive, parentItemId:LIC.requests, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){
    st.busy[id] = false;
    const f = st.forms[id];
    if(f){ const g = f.querySelector("#go-" + id), n = f.querySelector("#no-" + id); if(g){ g.disabled = false; g.textContent = "Mark paid & issue"; } if(n) n.disabled = false; }
    st.msgs[id] = { cls:"bad", text:"Nothing was saved. " + errText(M365, up.err, "save to SharePoint") };
    renderCard(id); return;
  }
  st.pending[id] = { file, at:stamp, stage:1, method:form.method };
  delete st.open[id]; delete st.forms[id]; delete st.msgs[id];
  savePending();
  const run = await startRun();
  if(!run.ok) st.pending[id].runNote = "Saved, but the run didn't start: " + run.why + " The hourly portal sync (at :45) will pick it up.";
  savePending();
  st.busy[id] = false;
  render(); schedule();
  setTimeout(() => { const h = document.getElementById("lic-" + id); if(h) h.focus({ preventScroll:false }); }, 0);
}

/* Save a note for dog_licenses.py and start the run. Returns { ok, why, ran }. */
async function sendNote(kind, id, data){
  const stamp = Date.now();
  const note = Object.assign({ kind, application_id:id }, data, { from:"Clerk Hub", requested:new Date(stamp).toISOString() });
  let up = {};
  for(let t = 0; t < 2; t++){   // Microsoft 365 sometimes refuses one save; the second try usually goes through (Dec 28 2026)
    up = await call(M365, "sharepoint_upload_file", { driveId:LIC.drive, parentItemId:LIC.requests, filename:"request-" + id + "-" + stamp + ".json",
                                                     conflictBehavior: t ? "replace" : "fail", content:JSON.stringify(note, null, 1) });
    if(!up.err) break;
  }
  if(up.err) return { ok:false, why:"Nothing was saved. " + errText(M365, up.err, "save to SharePoint") };
  const run = await startRun();
  return { ok:true, ran:run.ok, file:"request-" + id + "-" + stamp + ".json", why: run.ok ? "" : "Saved; the register updates on the next run (" + run.why + ")" };
}

async function recordGiven(r, how, btn){
  const id = r.application_id;
  btn.disabled = true; const label = btn.textContent; btn.textContent = "Saving…";
  const day = todayISO();
  const res = await sendNote("tag-given", id, { how, date:day });
  if(!res.ok){ btn.disabled = false; btn.textContent = label; st.msgs[id] = { cls:"bad", text:res.why }; render(); return; }
  const words = { Mailed:"Mailed", "Picked up":"Picked up", Counter:"Handed over at the counter" }[how];
  st.local.given[id] = { text: words + " " + day, at:Date.now() }; saveLocal();
  st.msgs[id] = res.ran ? null : { cls:"warn", text:res.why };
  render(); schedule();
}

async function recordChoice(r, choice, btn){
  const id = r.application_id;
  btn.disabled = true; const label = btn.textContent; btn.textContent = "Saving…";
  const res = await sendNote("set-delivery", id, { choice });
  if(!res.ok){ btn.disabled = false; btn.textContent = label; st.msgs[id] = { cls:"bad", text:res.why }; render(); return; }
  st.local.choice[id] = { choice, at:Date.now() }; saveLocal();
  st.msgs[id] = res.ran ? null : { cls:"warn", text:res.why };
  render(); schedule();
  setTimeout(() => { const h = document.getElementById("hand-" + id); if(h) h.focus(); }, 0);
}

async function resend(r, btn, msg){
  btn.disabled = true; const label = btn.textContent; btn.textContent = "Sending…";
  const res = await sendNote("reissue", r.application_id, {});
  btn.disabled = false; btn.textContent = label;
  delete st.confirm["resend-" + r.application_id];
  st.msgs["re-" + r.application_id] = res.ok ? { cls: res.ran ? "ok" : "warn", text: res.ran ? "Re-sending now. It arrives within about 2 minutes." : res.why } : { cls:"bad", text:res.why };
  render();
}

async function runNow(btn, msg, key){
  btn.disabled = true; const t = btn.textContent; btn.textContent = "Starting…";
  const r = await startRun();
  btn.disabled = false; btn.textContent = t;
  const m = { cls: r.ok ? "ok" : "bad", text: r.ok ? "Started. Check back in about 2 minutes." : r.why };
  msg.className = "msg " + m.cls; msg.textContent = m.text;
  if(key){ st.msgs[key] = m; setTimeout(() => { if(st.msgs[key] === m){ delete st.msgs[key]; render(); } }, 120000); }   // survives refreshes
  if(r.ok) setTimeout(load, 90000);
}

async function markPrinted(id, msg){
  notePrintedAt(id);
  st.printedLocal.add(id); render();
  const up = await call(M365, "sharepoint_upload_file", { driveId:LIC.drive, parentItemId:LIC.printed, filename:"printed-" + id + ".json", conflictBehavior:"replace",
                                                         content:JSON.stringify({ application_id:id, printed:new Date().toISOString(), from:"Clerk Hub" }) });
  if(up.err){ st.printedLocal.delete(id); st.msgs[id] = { cls:"warn", text:"Couldn't save that it was printed, so it stays in this list. " + errText(M365, up.err, "save to SharePoint") }; render(); }
}

/* ---------- rendering ---------- */
function meta(r){
  const m = el("p", "lic-meta");
  const add = (label, val) => { if(!val) return; const s = el("span"); s.append(label ? label + " " : "", el("b", null, val)); m.append(s); };
  add("", r.application_id);
  add("", r.source || "");
  add("Applied", dayText(r.submitted));
  add("Total", money(r.total_due));
  add("Tag", tagOf(r.tag_number) || "Pending");
  return m;
}
function who(r){
  const h = el("p", "lic-who", ((r.owner_first || "") + " " + (r.owner_last || "")).trim() || "(no name)");
  const dog = [r.pet_name, r.breed].filter(Boolean).join(", ");
  if(dog) h.append(el("span", "dog", " · " + dog));
  return h;
}
// What the applicant said on the website form about paying ("How will you pay?", Dec 19, 2026).
// Until it's marked paid, payment_type holds that choice.
function expectText(pt){
  pt = String(pt || "");
  return /quickbooks/i.test(pt) ? "they'll pay online with QuickBooks" : /^mail/i.test(pt) ? "they'll mail cash or a check"
    : /^drop off/i.test(pt) ? "they'll drop off cash or a check" : "";
}
function flagsFor(r, now){
  const f = el("div", "lic-flags"); const chip = (t, k) => f.append(el("span", "chip" + (k ? " " + k : ""), t));
  const end = new Date((parseInt(r.license_year, 10) || new Date().getFullYear()), 11, 31);
  const rab = parseDate(r.rabies_expiration);
  if(rab && rab < parseDate(todayISO())) chip("Rabies shot expired " + dayText(r.rabies_expiration), "bad");
  else if(rab && rab < end) chip("Rabies shot expires " + dayText(r.rabies_expiration) + ", before the license ends", "warn");
  else if(!rab) chip("No rabies expiration date entered", "warn");
  const sub = parseDate(r.submitted);
  if(sub){ const days = Math.floor((now - sub) / 86400000); if(days >= LIC.waitLongDays) chip("Waiting " + days + " days", "warn"); }
  if(!/@/.test(r.email || "")) chip("No email: print or mail the certificate", "");
  const ch = tagChoice(r);
  chip(ch === "Mail" ? "Tag: mail it" : ch === "Pick up" ? "Tag: pick up at Town Hall" : ch === "Counter" ? "Tag: handed over at the counter" : "Tag: owner hasn't said (mail or pick up)", ch ? "" : "warn");
  const expect = low(r.payment_status) === "paid" ? "" : expectText(r.payment_type);
  if(/^(mail|drop off)/i.test(r.payment_type || "") && expect) chip("Payment: " + expect, "");
  else if(/quickbooks/i.test(r.payment_type || "") || (low(r.source) === "online" && !r.payment_type)) chip("Look for " + (money(r.total_due) || "the payment") + " in QuickBooks", "");
  const nr = notReceived(r);
  if(nr) chip(!/@/.test(r.email || "") ? "Payment not received since " + dayText(nr.since) + ": no email, call the owner"
              : nr.sent ? "Payment reminder emailed " + dayText(nr.sent) : "Payment reminder being sent", "warn");
  else if(sub && low(r.source) === "online" && low(r.payment_status) === "pending"){
    const d = Math.floor((now - sub) / 86400000);
    if(d >= LIC.unpaidAlertDays) chip("Not paid after " + d + " days: send a reminder email, or mark it paid", "warn");
  }
  return f.childNodes.length ? f : null;
}

function payForm(r, card){
  if(st.forms[r.application_id]) return st.forms[r.application_id];   // keep what's typed through refreshes
  const id = r.application_id, online = /quickbooks/i.test(r.payment_type || "") || (low(r.source) === "online" && !r.payment_type);
  const box = el("form", "lic-pay"); box.noValidate = true; box.setAttribute("aria-label", "Mark paid for " + id);
  const fs = el("fieldset"); fs.append(el("legend", null, "Paid by"));
  const name = "pay-" + id;
  for(const [val, label] of [["QuickBooks","QuickBooks (online)"],["Cash","Cash"],["Check","Check"]]){
    const lab = el("label"); const rb = el("input"); rb.type = "radio"; rb.name = name; rb.value = val; rb.id = "pm-" + id + "-" + val;
    if(online && val === "QuickBooks") rb.checked = true;
    lab.append(rb, document.createTextNode(label)); fs.append(lab);
  }
  const row = el("div", "row");
  const ckF = el("label", "field"); ckF.append(el("span", null, "Check number"));
  const ck = el("input"); ck.type = "text"; ck.inputMode = "numeric"; ck.autocomplete = "off"; ck.maxLength = 12; ck.name = "check"; ck.id = "ck-" + id; ckF.append(ck); ckF.hidden = true;
  const dF = el("label", "field"); dF.append(el("span", null, "Payment date"));
  const dt = el("input"); dt.type = "date"; dt.value = todayISO(); dt.max = todayISO(); dt.name = "date"; dt.id = "dt-" + id; dF.append(dt);
  row.append(ckF, dF);
  const rabL = el("label"); const rab = el("input"); rab.type = "checkbox"; rab.name = "rabies"; rab.id = "rb-" + id;
  rabL.append(rab, document.createTextNode("I checked the rabies vaccination"));
  const rabRow = el("div", "row"); rabRow.append(rabL);
  const certUrl = https(r.rabies_cert_file);
  if(certUrl){ const a = el("a", null, "View rabies certificate ↗"); a.href = certUrl; a.target = "_blank"; a.rel = "noopener"; rabRow.append(a); }
  else rabRow.append(el("span", "help", "No certificate photo was sent. Check the expiration date and the vet on the application."));
  const err = el("p", "err"); err.setAttribute("role", "alert"); err.hidden = true;
  const acts = el("div", "lic-acts");
  const go = el("button", null, "Mark paid & issue"); go.type = "submit"; go.id = "go-" + id;
  const no = el("button", "ghost", "Cancel"); no.type = "button"; no.id = "no-" + id;
  acts.append(go, no);
  box.append(fs, row, rabRow, err, acts);
  const method = () => (box.querySelector("input[name='" + name + "']:checked") || {}).value || "";
  const sync = () => { ckF.hidden = method() !== "Check"; };
  box.addEventListener("change", sync); sync();
  no.addEventListener("click", () => { delete st.open[id]; delete st.forms[id]; renderCard(id); const b = document.getElementById("pay-" + id); if(b) b.focus(); });
  box.addEventListener("submit", e => {
    e.preventDefault();
    const m = method(), c = ck.value.trim(), d = dt.value;
    let problem = "";
    if(!m) problem = "Choose how it was paid.";
    else if(m === "Check" && !/^\d{1,12}$/.test(c)) problem = "Enter the check number (digits only).";
    else if(!/^\d{4}-\d{2}-\d{2}$/.test(d)) problem = "Enter the payment date.";
    else if(d > todayISO()) problem = "The payment date can't be in the future.";
    else if(!rab.checked) problem = "Check “I checked the rabies vaccination” first.";
    if(problem){ err.textContent = problem; err.hidden = false; (problem.startsWith("Choose") ? fs.querySelector("input") : problem.startsWith("Enter the check") ? ck : problem.includes("date") ? dt : rab).focus(); return; }
    err.hidden = true;
    go.disabled = true; no.disabled = true; go.textContent = "Saving…";
    markPaid(r, { method:m, check:c, date:d });
  });
  setTimeout(() => { const first = box.querySelector("input[name='" + name + "']:checked") || box.querySelector("input"); if(first && box.isConnected) first.focus(); }, 0);
  st.forms[id] = box;
  return box;
}

function waitingCard(r, now){
  const id = r.application_id;
  const c = el("article", "lic-card"); c.id = "card-" + id;
  const top = el("div", "lic-top"); const h = who(r); h.id = "lic-" + id; h.tabIndex = -1; top.append(h); c.append(top, meta(r));
  const f = flagsFor(r, now); if(f) c.append(f);
  if(st.open[id]) c.append(payForm(r, c));
  else {
    const acts = el("div", "lic-acts");
    const b = el("button", null, "Mark paid & issue…"); b.type = "button"; b.id = "pay-" + id; b.disabled = !st.mcp;
    b.addEventListener("click", () => { st.open[id] = true; delete st.msgs[id]; renderCard(id); });
    acts.append(b);
    const cert = https(r.rabies_cert_file);
    if(cert){ const a = el("a", "btn ghost", "Rabies certificate ↗"); a.href = cert; a.target = "_blank"; a.rel = "noopener"; acts.append(a); }
    c.append(acts);
    c.append(notReceivedRow(r));
  }
  if(st.msgs[id]){ const m = el("p", "msg " + st.msgs[id].cls, st.msgs[id].text); m.setAttribute("role", "status"); c.append(m); }
  return c;
}

function notReceivedRow(r){
  const id = r.application_id, key = "nr-" + id, nr = notReceived(r), hasEmail = /@/.test(r.email || "");
  const row = el("div", "lic-acts lic-nr");
  const msg = el("p", "msg"); msg.setAttribute("role", "status");
  if(st.confirm[key]){
    const due = addDays(todayISO(), LIC.reminderDays);
    row.append(el("p", "lic-text", hasEmail ? (LIC.reminderDays ? "Email " + (r.owner_first || "the owner") + " (" + r.email + ") a payment reminder on " + dayText(due) + " if it's still unpaid?"
                                                              : "Email " + (r.owner_first || "the owner") + " (" + r.email + ") a payment reminder now? It goes out within a few minutes.")
                                            : "There's no email on file, so no reminder can be sent. Mark payment not received so the morning email reminds you to call?"));
    const yes = el("button", null, hasEmail ? "Yes, send the reminder" : "Yes, payment not received"); yes.type = "button"; yes.id = "yes-" + key; yes.disabled = !st.mcp;
    yes.addEventListener("click", () => markNotReceived(r, false, yes));
    const no = el("button", "ghost", "Cancel"); no.type = "button";
    no.addEventListener("click", () => { delete st.confirm[key]; render(); const b = document.getElementById(key); if(b) b.focus(); });
    row.append(yes, no);
  } else if(nr && !nr.sent){
    const b = el("button", "ghost", hasEmail ? "Cancel the reminder" : "Undo payment not received"); b.type = "button"; b.id = key; b.disabled = !st.mcp;
    b.addEventListener("click", () => markNotReceived(r, true, b));
    row.append(b);
  } else if(!nr){
    const b = el("button", "ghost", hasEmail ? "Send reminder email…" : "Payment not received…"); b.type = "button"; b.id = key; b.disabled = !st.mcp;
    b.addEventListener("click", () => { st.confirm[key] = true; delete st.msgs[key]; render(); const y = document.getElementById("yes-" + key); if(y) y.focus(); });
    row.append(b);
  }
  const m = st.msgs[key]; if(m){ msg.className = "msg " + m.cls; msg.textContent = m.text; }
  row.append(msg);
  return row;
}
async function markNotReceived(r, undo, btn){
  const id = r.application_id, key = "nr-" + id;
  btn.disabled = true; const label = btn.textContent; btn.textContent = "Saving…";
  const res = await sendNote(undo ? "not-received-undo" : "not-received", id, {});
  delete st.confirm[key];
  if(!res.ok){ btn.disabled = false; btn.textContent = label; st.msgs[key] = { cls:"bad", text:res.why }; render(); return; }
  st.local.nr[id] = { at:Date.now(), undo, day:todayISO() }; saveLocal();
  st.msgs[key] = res.ran ? { cls:"ok", text: undo ? "Reminder cancelled." : (/@/.test(r.email || "") ? (LIC.reminderDays ? "Marked. The owner gets a reminder on " + dayText(addDays(todayISO(), LIC.reminderDays)) + " unless you mark it paid first." : "Sending. The owner gets the reminder within a few minutes.") : "Marked. No email on file, so call the owner.") }
                         : { cls:"warn", text:res.why };
  render(); schedule();
  setTimeout(() => { const b = document.getElementById(key); if(b) b.focus(); }, 0);
}

function progressCard(r){
  const id = r.application_id, p = st.pending[id] || {};
  const c = el("article", "lic-card"); c.id = "card-" + id;
  const top = el("div", "lic-top"); const h = who(r); h.id = "lic-" + id; h.tabIndex = -1; top.append(h); c.append(top, meta(r));
  const refused = p.result && !p.result.startsWith("done");
  const stage = p.stage || 1;
  const ol = el("ol", "lic-steps"); ol.setAttribute("aria-label", "Progress");
  const step = (n, text, cls) => { const li = el("li", cls); const mk = el("span", "mark", cls === "done" ? "✓" : cls === "bad" ? "!" : ""); mk.setAttribute("aria-hidden", "true"); li.append(mk, el("span", null, text + (cls === "done" ? " (done)" : cls === "now" ? " (working)" : cls === "bad" ? " (stopped)" : ""))); ol.append(li); };
  step(1, "Payment note saved (" + (p.method === "QuickBooks" ? "QuickBooks" : p.method || "paid") + ")", "done");
  if(refused){ step(2, "Not applied: " + p.result.replace(/^refused: |^not changed: /, ""), "bad"); }
  else {
    step(2, "Marked Paid in the register", stage >= 2 ? "done" : "now");
    step(3, "Issued, certificate saved" + (/@/.test(r.email || "") ? " and emailed" : ""), stage >= 3 ? "done" : stage >= 2 ? "now" : "");
  }
  c.append(ol);
  const acts = el("div", "lic-acts");
  const msg = el("p", "msg"); msg.setAttribute("role", "status");
  if(stage >= 3){
    const cert = https(r.license_cert_file);
    if(cert && !isPrinted(id)){
      const a = el("a", "btn", "Print certificate ↗"); a.href = cert; a.target = "_blank"; a.rel = "noopener";
      a.addEventListener("click", () => markPrinted(id, msg)); acts.append(a);
    } else if(isPrinted(id)) acts.append(el("span", "msg ok", "Printed."));
    const done = el("button", "ghost", "Done"); done.type = "button";
    done.addEventListener("click", () => { delete st.pending[id]; savePending(); render(); });
    acts.append(done);
    const tag = tagOf(r.tag_number);
    const ch = tagChoice(r);
    const next = ch === "Mail" ? " Next: mail the tag (Hand over the tag, below)." : ch === "Pick up" ? " Next: the owner picks up the tag at Town Hall." : ch === "Counter" ? "" : " Next: find out whether the owner wants the tag mailed or will pick it up.";
    msg.className = "msg ok"; msg.textContent = "Issued" + (tag ? " with tag " + tag : "") + ". " + (low(r.license_cert_sent).includes("no email") ? "No email on file, so print or mail the certificate." : "The certificate was emailed to the owner.") + next;
  } else if(refused){
    const again = el("button", null, "Try again"); again.type = "button";
    again.addEventListener("click", () => { delete st.pending[id]; delete st.forms[id]; savePending(); st.open[id] = true; render(); });
    acts.append(again);
    msg.className = "msg bad"; msg.textContent = "The dog license run didn't apply this payment (" + p.result + ").";
  } else {
    if(p.runNote){ msg.className = "msg warn"; msg.textContent = p.runNote; }
    else if(Date.now() - p.at > LIC.giveUpMs){ msg.className = "msg warn"; msg.textContent = "Taking longer than usual. GitHub may be slow; it still finishes on its own, at the latest on the next scheduled run."; }
    else { msg.textContent = "Usually takes 1 to 2 minutes. You can leave this tab; it keeps checking."; }
    const run = el("button", "ghost", "Start the run again"); run.type = "button";
    run.addEventListener("click", () => runNow(run, msg));
    if(p.runNote || Date.now() - p.at > LIC.giveUpMs) acts.append(run);
    const gh = el("a", null, "Run history ↗"); gh.href = LIC.runsUrl; gh.target = "_blank"; gh.rel = "noopener"; acts.append(gh);
  }
  acts.append(msg);
  c.append(acts);
  return c;
}

const PROBLEM_TEXT = {
  "paid-not-issued": "Marked Paid but not issued yet. The hourly run (at :45) issues it; start it now to skip the wait.",
  "no-cert": "Issued and paid, but the certificate hasn't been made or emailed yet.",
  "no-confirm": "The “application received” email hasn't gone out yet.",
};
function problemCard(p, now){
  const c = el("article", "lic-card prob");
  const acts = el("div", "lic-acts"); const msg = el("p", "msg"); msg.setAttribute("role", "status");
  if(p.kind === "stock"){
    c.append(el("p", "lic-who", (p.left <= 0 ? "No " + p.year + " tags left" : "Only " + p.left + " " + p.year + " tag" + (p.left === 1 ? "" : "s") + " left")));
    c.append(el("p", "lic-text", "Tags " + p.s.first + " to " + p.s.last + ". When more arrive, raise last_tag for " + p.year + " on the register's Tag Stock sheet." + (p.left <= 0 ? " New applications wait without a tag until then." : "")));
    return c;
  }
  if(p.kind === "dup"){
    c.append(el("p", "lic-who", p.year + " tag " + p.tag + " is on " + p.list.length + " licenses"));
    const ul = el("ul", "lic-dups");
    for(const r of p.list) ul.append(el("li", null, r.application_id + " · " + [r.owner_first, r.owner_last].filter(Boolean).join(" ") + (r.pet_name ? " · " + r.pet_name : "") + " · " + (r.status || "")));
    c.append(ul, el("p", "lic-text", "Check which owner has tag " + p.tag + ", then type the right tag number for the other one in the register (tag_number)."));
    return c;
  }
  const r = p.r;
  const top = el("div", "lic-top"); top.append(who(r)); c.append(top, meta(r));
  let text = PROBLEM_TEXT[p.kind];
  if(p.kind === "no-tag"){
    const y = parseInt(r.license_year, 10), s = st.stock[y];
    text = !s ? "No tag yet: " + (r.license_year || "this year") + " isn't on the Tag Stock sheet, so type its tag in the register (tag_number)."
              : "No tag yet. If 2027 tags have run out, raise last_tag on the Tag Stock sheet; otherwise start the run.";
  }
  c.append(el("p", "lic-text", text));
  const key = "run-" + r.application_id + "-" + p.kind;
  if(p.kind !== "no-tag" || st.stock[parseInt(r.license_year, 10)]){
    const b = el("button", null, "Start the dog license run"); b.type = "button"; b.disabled = !st.mcp;
    b.addEventListener("click", () => runNow(b, msg, key)); acts.append(b);
  }
  if(st.msgs[key]){ msg.className = "msg " + st.msgs[key].cls; msg.textContent = st.msgs[key].text; }
  acts.append(msg); c.append(acts);
  return c;
}

function printLink(r, acts, msg, ghost){
  const cert = https(r.license_cert_file);
  if(!cert){
    // issued but the PDF isn't made yet: a loading button until it is (Luke, Dec 28 2026)
    if(!r.license_cert_sent && (st.pending[r.application_id] || (parseDate(r.issued_date) && todayISO(parseDate(r.issued_date)) === todayISO()))){ const b = el("button", "lic-loading" + (ghost ? " ghost" : ""), "Making the certificate…"); b.type = "button"; b.disabled = true; b.setAttribute("aria-busy", "true"); b.prepend(el("span", "lic-spin")); acts.append(b); }
    return;
  }
  const id = r.application_id, done = isPrinted(id);
  const a = el("a", "btn" + (ghost || done ? " ghost" : ""), done ? "Print again ↗" : "Print certificate ↗");
  a.href = cert; a.target = "_blank"; a.rel = "noopener";
  a.addEventListener("click", () => markPrinted(id, msg));
  acts.append(a);
}
function handoverCard(r){
  const id = r.application_id, ch = tagChoice(r), tag = tagOf(r.tag_number) || "(no tag)";
  const c = el("article", "lic-card"); c.id = "card-" + id;
  const top = el("div", "lic-top"); const h = who(r); h.id = "hand-" + id; h.tabIndex = -1; top.append(h); c.append(top, meta(r));
  const acts = el("div", "lic-acts"); const msg = el("p", "msg"); msg.setAttribute("role", "status");
  const btn = (label, cls, fn) => { const b = el("button", cls, label); b.type = "button"; b.disabled = !st.mcp; b.addEventListener("click", () => fn(b)); acts.append(b); return b; };
  if(ch === "Mail"){
    c.append(el("p", "lic-text", "Mail tag " + tag + " to:"));
    const addr = el("p", "lic-addr"); mailingAddress(r).forEach((line, i) => { if(i) addr.append(el("br")); addr.append(document.createTextNode(line)); });
    addr.insertBefore(document.createTextNode(((r.owner_first || "") + " " + (r.owner_last || "")).trim()), addr.firstChild); addr.insertBefore(el("br"), addr.childNodes[1]);
    c.append(addr);
    printLink(r, acts, msg, true);
    if(window.wchEnvelope) acts.append(window.wchEnvelope.link({ size:"10", name:((r.owner_first || "") + " " + (r.owner_last || "")).trim(), address:mailingAddress(r) }));   // envelope.js
    btn("Mark as mailed", "", b => recordGiven(r, "Mailed", b));
  } else if(ch === "Pick up"){
    c.append(el("p", "lic-text", "Tag " + tag + " is waiting for the owner at Town Hall. Hand it over with a printed certificate if they'd like one."));
    printLink(r, acts, msg, true);
    btn("Mark as picked up", "", b => recordGiven(r, "Picked up", b));
  } else if(ch === "Counter"){
    c.append(el("p", "lic-text", "Counter sale: tag " + tag + " should have been handed over at the counter."));
    printLink(r, acts, msg, true);
    btn("Mark as handed over", "", b => recordGiven(r, "Counter", b));
  } else {
    c.append(el("p", "lic-text", "This application came in before the form asked how to get the tag. Ask the owner, then record their answer."));
    const contact = [r.phone ? "Phone " + String(r.phone).replace(/^'/, "") : "", /@/.test(r.email || "") ? "Email " + r.email : ""].filter(Boolean).join(" · ");
    if(contact) c.append(el("p", "lic-meta", contact));
    btn("Owner wants it mailed", "", b => recordChoice(r, "Mail", b));
    btn("Owner will pick it up", "ghost", b => recordChoice(r, "Pick up", b));
  }
  if(st.msgs[id]){ msg.className = "msg " + st.msgs[id].cls; msg.textContent = st.msgs[id].text; }
  acts.append(msg); c.append(acts);
  return c;
}

function section(title, help, items, count){
  const s = el("section", "lic-sec"); const h = el("h3", null, title); h.append(el("span", "n", "(" + (count == null ? items.length : count) + ")")); s.append(h);
  if(help) s.append(el("p", "help", help));
  for(const it of items) s.append(it);
  return s;
}

let lastCount = null;
function render(){
  const body = $("#licBody"); if(!body) return;
  const now = Date.now();
  const notice = $("#licNotice");
  if(!st.mcp){ notice.hidden = false; notice.textContent = "Open this hub inside Claude (the app or claude.ai) to see dog licenses."; body.textContent = ""; setBadge(null); return; }
  if(st.err && !st.rows){
    notice.hidden = false; notice.textContent = "";
    notice.append(el("span", null, st.err === "format" ? "The register didn't read as expected (no Register sheet with application_id). Has a column or the sheet been renamed?" : errText(M365, st.err, "read the Dog License Register")));
    if(st.err === "approval_required" || st.err === "not_in_manifest"){ const b = el("button", null, "Allow and load"); b.type = "button"; b.addEventListener("click", load); notice.append(b); }
    body.textContent = ""; setBadge(null); return;
  }
  if(st.err){ notice.hidden = false; notice.textContent = "Couldn't refresh just now (" + errText(M365, st.err, "read the register") + ") Showing what was read at " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) + "."; }
  else if(st.truncated){ notice.hidden = false; notice.textContent = "The register is too large to read in one go; the newest rows (at the top) are shown, but the tag count may be off."; }
  else notice.hidden = true;
  if(!st.rows){ setBadge(null); return; }
  const c = classify(now);
  for(const id of Object.keys(st.forms)){
    const fin = id.startsWith("fin-");
    if(!(fin ? c.finish.some(r => "fin-" + r.application_id === id) : c.waiting.some(r => r.application_id === id))){ delete st.forms[id]; delete st.open[id]; }
  }
  $("#licWhen").textContent = "Updated " + new Date(st.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" });
  const stockLine = Object.entries(st.stock).map(([y, s]) => { const left = (s.last - s.first + 1) - ((c.used[y] && c.used[y].size) || 0); return y + " tags: " + left + " of " + (s.last - s.first + 1) + " left (" + s.first + "–" + s.last + ")"; }).join(" · ");
  $("#licStock").textContent = stockLine || "Tag Stock sheet not set up yet (it's created on the next dog license run).";
  // keep keyboard focus across re-renders
  const act = document.activeElement, actId = act && act.id && body.contains(act) ? act.id : null;
  body.textContent = "";
  body.append(quickSection());
  if(c.problems.length) body.append(section("Problems", null, c.problems.map(p => problemCard(p, now))));
  if(c.progress.length) body.append(section("Being issued", null, c.progress.map(progressCard)));
  body.append(c.waiting.length ? section("Waiting on you", "Check the payment (QuickBooks for online applications) and the rabies vaccination, then mark it paid. That issues the license and emails the certificate.", c.waiting.map(r => waitingCard(r, now)))
                               : section("Waiting on you", null, [el("p", "lic-empty", "No applications are waiting.")], 0));
  if(c.finish.length) body.append(section("Finish the application", "Tags handed over with a quick issue. Add the rest of the paper form (a rabies scan is optional); the certificate is made and emailed (if there's an email) when you finish.", c.finish.map(finishCard)));
  if(c.handover.length) body.append(section("Hand over the tag", "Issued licenses whose tag hasn't left the office yet. Mark each one when it's mailed or handed over.", c.handover.map(handoverCard)));
  if(c.pickup.length) body.append(section("Waiting for pickup", "The owner chose to pick up the tag at Town Hall. These don't count in the badge.", c.pickup.map(handoverCard)));
  if(c.recent.length){
    const d = el("details", "lic-recent"); d.append(el("summary", null, "Recently issued (" + c.recent.length + ")"));
    const ul = el("ul");
    for(const r of c.recent){
      const li = el("li"); li.append(el("span", "grow", (tagOf(r.tag_number) ? "Tag " + tagOf(r.tag_number) + " · " : "") + [r.pet_name, ((r.owner_first || "") + " " + (r.owner_last || "")).trim()].filter(Boolean).join(" · ")),
        el("span", "help", "Issued " + dayText(r.issued_date) + " · " + (tagGiven(r) || "tag not handed over yet")));
      const u = https(r.license_cert_file); if(u){ const a = el("a", null, "Certificate ↗"); a.href = u; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
      const key = "resend-" + r.application_id, canResend = /@/.test(r.email || "") && r.license_cert_sent && !low(r.license_cert_sent).includes("no email");
      const rmsg = el("span", "msg"); rmsg.setAttribute("role", "status");
      if(canResend && st.confirm[key]){
        const yes = el("button", null, "Email it again to " + r.email); yes.type = "button"; yes.id = "yes-" + key; yes.disabled = !st.mcp;
        yes.addEventListener("click", () => resend(r, yes, rmsg));
        const no = el("button", "ghost", "Cancel"); no.type = "button";
        no.addEventListener("click", () => { delete st.confirm[key]; render(); const b = document.getElementById(key); if(b) b.focus(); });
        li.append(yes, no);
      } else if(canResend){
        const b = el("button", "ghost", "Re-send certificate"); b.type = "button"; b.id = key; b.disabled = !st.mcp;
        b.addEventListener("click", () => { st.confirm[key] = true; delete st.msgs["re-" + r.application_id]; render(); const y = document.getElementById("yes-" + key); if(y) y.focus(); });
        li.append(b);
      }
      const m = st.msgs["re-" + r.application_id]; if(m){ rmsg.className = "msg " + m.cls; rmsg.textContent = m.text; }
      li.append(rmsg);
      ul.append(li);
    }
    d.append(ul); d.open = !!st.recentOpen; d.addEventListener("toggle", () => st.recentOpen = d.open); body.append(d);
  }
  body.prepend(findBox());
  window.wchLicReprintButton("dog", $("#panel-licenses"), st.find = st.find || {}, render);
  envelopeButton(c);
  if(actId){ const back = document.getElementById(actId); if(back) back.focus({ preventScroll:true }); }
  setBadge(badgeCount(c));
}
/* Find an issued license (any date) and make its certificate again: see window.wchLicFind above. */
function findBox(){
  const rows = allRows().filter(r => !r._local && low(r.status) === "issued" && r.application_id)
    .map(r => Object.assign(r, { _sortDate: (parseDate(r.issued_date) ? todayISO(parseDate(r.issued_date)) : "") }));
  return window.wchLicFind({
    key:"dog", rows, state: st.find = st.find || {}, what:"certificate", keeps:"tag and dates", ready: !!st.mcp,
    help:"Every issued dog license, not only recent ones. Search by owner, dog's name, tag number or application number.",
    hay: r => [tagOf(r.tag_number), r.owner_first, r.owner_last, r.pet_name, r.breed, r.application_id, r.license_year].join(" "),
    title: r => (tagOf(r.tag_number) ? "Tag " + tagOf(r.tag_number) + " · " : "") + [r.pet_name, ((r.owner_first || "") + " " + (r.owner_last || "")).trim()].filter(Boolean).join(" · "),
    sub: r => [r.license_year ? r.license_year + " license" : "", "Issued " + dayText(r.issued_date), ours(r) ? (tagGiven(r) || "tag not handed over yet") : ""].filter(Boolean).join(" · "),
    link: r => https(r.license_cert_file) ? { href:https(r.license_cert_file), label:"Certificate ↗" } : null,
    why: r => !ours(r) ? "Imported from Ascent, so there's no certificate here to make again."
            : r.source === QUICK_SOURCE ? "Finish the application first; the certificate is made then."
            : low(r.payment_status) !== "paid" || !tagOf(r.tag_number) ? "Not paid and tagged yet, so there's no certificate to make again."
            : "",
    save: r => sendNote("remake", r.application_id, {}),
    check: async file => {
      const ls = await call(M365, "read_resource", { uri:"file:///" + LIC.drive + "/" + LIC.processed });
      const uri = ls.err ? null : processedUri(textsOf(ls.result), file);
      if(!uri) return null;
      const f = await call(M365, "read_resource", { uri });
      let note = null; try{ note = JSON.parse(textsOf(f.result)); }catch(e){}
      return note && typeof note.result === "string" ? note.result : "filed without a result";
    },
    rerender: render,
  });
}
function renderCard(){ render(); }

// Each license type sends its own waiting count as "wch-lic-count" {type, n}; the badge shows them all added up,
// and licswitch.js shows each type's count on its switch button. Dog licenses (this file) send type "dog".
const extraCounts = {}; let baseCount = null;
window.addEventListener("wch-lic-count", e => {
  const d = e.detail || {}; if(!d.type || d.type === "dog") return;
  extraCounts[d.type] = Math.max(0, (d.n | 0)); setBadge(baseCount, true);
});
function setBadge(n, again){
  if(!again){ baseCount = n; (window.wchLicCounts = window.wchLicCounts || {}).dog = n || 0; window.dispatchEvent(new CustomEvent("wch-lic-count", { detail: { type:"dog", n: n || 0 } })); }
  const extra = Object.values(extraCounts).reduce((a, b) => a + b, 0);
  if(extra) n = (n || 0) + extra;
  const b = $("#licBadge"), t = $("#tab-licenses");
  if(!b || !t) return;
  if(n == null || n === 0){ b.hidden = true; t.setAttribute("aria-label", n === 0 ? "Licenses, nothing needs attention" : "Licenses"); }
  else { b.hidden = false; b.textContent = n > 99 ? "99+" : String(n); t.setAttribute("aria-label", "Licenses, " + n + (n === 1 ? " item needs" : " items need") + " attention"); }
  const base = document.title.replace(/^\(\d+\+?\) /, "");
  document.title = n ? "(" + (n > 99 ? "99+" : n) + ") " + base : base;
  lastCount = n;
}

/* ---------- tabs ---------- */
function selectTab(name, focus){
  const tabs = [...document.querySelectorAll(".tabs .tab")];
  for(const t of tabs){
    const on = t.dataset.tab === name;
    t.setAttribute("aria-selected", on ? "true" : "false"); t.tabIndex = on ? 0 : -1;
    const panel = document.getElementById(t.getAttribute("aria-controls")); if(panel) panel.hidden = !on;
    if(on && focus) t.focus();
  }
  try{ localStorage.setItem(TAB_KEY, name); }catch(e){}
  if(location.hash !== "#" + name) history.replaceState(null, "", name === "hub" ? location.pathname + location.search : "#" + name);
  if(name === "licenses" && st.mcp && Date.now() - st.loadedAt > 30000) load();
  document.dispatchEvent(new CustomEvent("hubtab", { detail:name }));   // agenda.js listens
}
function initTabs(){
  const tabs = [...document.querySelectorAll(".tabs .tab")];
  for(const t of tabs){
    t.addEventListener("click", () => selectTab(t.dataset.tab));
    t.addEventListener("keydown", e => {
      const i = tabs.indexOf(t);
      let j = null;
      if(e.key === "ArrowRight") j = (i + 1) % tabs.length; else if(e.key === "ArrowLeft") j = (i - 1 + tabs.length) % tabs.length;
      else if(e.key === "Home") j = 0; else if(e.key === "End") j = tabs.length - 1;
      if(j != null){ e.preventDefault(); selectTab(tabs[j].dataset.tab, true); }
    });
  }
  let start = (location.hash || "").replace("#", "");
  if(!tabs.some(t => t.dataset.tab === start)){ try{ start = localStorage.getItem(TAB_KEY) || "hub"; }catch(e){ start = "hub"; } }
  if(!tabs.some(t => t.dataset.tab === start)) start = "hub";
  selectTab(start);
  window.addEventListener("hashchange", () => { const h = location.hash.replace("#", ""); if(tabs.some(t => t.dataset.tab === h)) selectTab(h); });
}

/* ---------- boot ---------- */
// a status light in the header jumps to its card on Home, so switch there first
document.addEventListener("click", e => {
  if(e.target.closest && e.target.closest(".spill") && $("#panel-hub") && $("#panel-hub").hidden) selectTab("hub");
}, true);
$("#licRefresh").addEventListener("click", load);
document.addEventListener("visibilitychange", () => { if(!document.hidden && st.mcp && Date.now() - st.loadedAt > 60000) load(); });
initTabs(); render();
(async () => {
  const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
  st.mcp = mcp; render();
  if(mcp) load();
})();

// exposed for automated tests only
window.__licTest = { nextTag, salesYears, quickFee, allRows, shrinkScan, parseWorkbook, registerRows, stockOf, printedNames, processedUri, parseDate, classify, findBox, badgeCount, todayISO, st, load, LIC };
}
