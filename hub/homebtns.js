{
/* ======================================================= Homepage buttons (winchesterwi.com)
   The quick-link buttons at the top of the winchesterwi.com homepage (Luke, Dec 26 2026, layout "B"):
   the homepage row on top, up to 4 spots in order, and a shelf of saved buttons under it, so a seasonal
   button (Tax Season Hub, the budget) goes back up with one press. Each button has a title, a line under
   it, a link, an icon, and shows always or between two dates (optionally every year).
   Changes stay in the Hub until "Save to the website", which saves homepage-buttons.json in the
   ClerkHubStatus folder of the System Status site, then starts Make's Portal sync scenario. GitHub's
   "Website hours" job (public_hours.py) publishes the homepage row as public/homepage-buttons.json, and
   homepage-buttons.js on the homepage draws it. No Claude, no credits. */
const HB = {
  note: "homepage-buttons.json",
  folderName: "ClerkHubStatus",
  sitePath: "/sites/SystemStatus/",
  folderKey: "winchesterHubStatusFolder",     // the status board's remembered folder (shared with closure.js)
  makeScenario: 6840394,                      // Make: Portal sync (starts GitHub right away)
  spots: 4, titleMax: 40, lineMax: 48,
};
const M365 = "Microsoft 365", MAKE = "Make";
const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const hb = { mcp:null, list:null, saved:null, loaded:false, loading:false, err:null, busy:false, editing:null, isNew:false, confirmDel:false };

// Icons from Lucide (lucide.dev), ISC License. Copyright (c) Lucide Contributors 2022; portions Copyright (c)
// Cole Bemis 2013-2022 (Feather, MIT). "road" and "spark" are the Town's own (website-snippets).
const ICONS = {
  chat:  ["Text message", '<path d="M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/><path d="M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1"/>'],
  house: ["House", '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'],
  dollar:["Dollar sign", '<circle cx="12" cy="12" r="10"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 18V6"/>'],
  road:  ["Road", '<path d="M4 22 L9 2"/><path d="M20 22 L15 2"/><path d="M12 4 v3"/><path d="M12 11 v3"/><path d="M12 18 v3"/>'],
  spark: ["Sparkle", '<path d="M12 3 L13.8 8.2 L19 10 L13.8 11.8 L12 17 L10.2 11.8 L5 10 L10.2 8.2 Z"/><path d="M19 15 v4"/><path d="M17 17 h4"/><path d="M5 17 v3"/><path d="M3.5 18.5 h3"/>'],
  cal:   ["Calendar", '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>'],
  mega:  ["Megaphone", '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>'],
  file:  ["Document", '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>'],
  vote:  ["Ballot box", '<path d="m9 12 2 2 4-4"/><path d="M5 7c0-1.1.9-2 2-2h10a2 2 0 0 1 2 2v12H5V7Z"/><path d="M22 19H2"/>'],
  snow:  ["Snowflake", '<line x1="2" x2="22" y1="12" y2="12"/><line x1="12" x2="12" y1="2" y2="22"/><path d="m20 16-4-4 4-4"/><path d="m4 8 4 4-4 4"/><path d="m16 4-4 4-4-4"/><path d="m8 20 4-4 4 4"/>'],
  hall:  ["Town hall", '<line x1="3" x2="21" y1="22" y2="22"/><line x1="6" x2="6" y1="18" y2="11"/><line x1="10" x2="10" y1="18" y2="11"/><line x1="14" x2="14" y1="18" y2="11"/><line x1="18" x2="18" y1="18" y2="11"/><polygon points="12 2 20 7 4 7"/>'],
  info:  ["Information", '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'],
};
// the homepage on Dec 26 2026, and the permits button used before; used until the first save
const START = [
  { title:"Text the Town of Winchester", line:"Text 'Winchester' to 91896", link:"/textmygov/", icon:"chat", show:true, when:"always" },
  { title:"Tax Season Hub", line:"2026 taxes, payable in 2027", link:"https://winchesterwi.com/tax", icon:"house", show:true, when:"always" },
  { title:"View 2027 Budget", line:"See the full budget details", link:"/27bh", icon:"dollar", show:true, when:"always" },
  { title:"Working in a Town right-of-way?", line:"Apply for a driveway or utility permit", link:"/permits/", icon:"road", show:false, when:"always" },
];

/* ---------- pure helpers (also used by the tests) ---------- */
let seq = 0;
const newId = () => "b" + Date.now().toString(36) + (seq++).toString(36);
function pad(n){ return (n < 10 ? "0" : "") + n; }
function todayStr(d){ d = d || new Date(); return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
function isDate(s){ return typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s); }
function isOn(b, t){   // the same rule as homepage-buttons.js on the website
  if(!b || b.when !== "dates" || !isDate(b.from) || !isDate(b.until)) return true;
  if(!b.yearly) return b.from <= t && t <= b.until;
  const md = t.slice(5), f = b.from.slice(5), u = b.until.slice(5);
  return f <= u ? (f <= md && md <= u) : (md >= f || md <= u);
}
function linkOk(s){
  s = String(s || "").trim();
  if(/^\/(?!\/)[^\s"'<>`\\]*$/.test(s)) return true;
  return /^https:\/\/[^\s"'<>`\\@\/]+(\/[^\s"'<>`\\]*)?$/.test(s);
}
function problems(b){
  const p = {};
  if(!String(b.title || "").trim()) p.title = "Give the button a title.";
  if(!String(b.link || "").trim()) p.link = "Add the page the button opens.";
  else if(!linkOk(b.link)) p.link = "Use a page on the site, like /permits/, or a full address that starts with https://";
  if(b.when === "dates"){
    if(!isDate(b.from) || !isDate(b.until)) p.dates = "Pick both days.";
    else if(!b.yearly && b.until < b.from) p.dates = "The Until day is before the From day.";
  }
  return p;
}
function clean(b){
  const o = { id: typeof b.id === "string" && b.id ? b.id : newId(),
    title: String(b.title || "").replace(/\s+/g, " ").trim().slice(0, HB.titleMax),
    line: String(b.line || "").replace(/\s+/g, " ").trim().slice(0, HB.lineMax),
    link: String(b.link || "").trim(), icon: ICONS[b.icon] ? b.icon : "info", show: b.show === true,
    when: b.when === "dates" ? "dates" : "always" };
  if(o.when === "dates"){ o.from = isDate(b.from) ? b.from : ""; o.until = isDate(b.until) ? b.until : ""; o.yearly = b.yearly === true; }
  return o;
}
function fromNote(note){
  if(!(note && note.kind === "homepage-buttons" && Array.isArray(note.buttons))) return START.map(clean);
  const list = note.buttons.filter(b => b && typeof b === "object").map(clean);
  let shown = 0;
  for(const b of list) if(b.show && ++shown > HB.spots) b.show = false;   // never more than 4 on the row
  return list;
}
function makeNote(prev, list, now){
  const t = now || new Date();
  const base = prev && prev.kind === "homepage-buttons" ? prev : {};
  return Object.assign({}, base, { version: 1, kind: "homepage-buttons", from: "Clerk Hub", changed: t.toISOString(),
    buttons: list.map(clean),
    _help: "Left by the Clerk Hub's Homepage buttons screen. Buttons with show true are the winchesterwi.com homepage row, in order (public_hours.py publishes them); the rest wait on the Hub's shelf. Safe to leave here." });
}
const sameList = (a, b) => JSON.stringify((a || []).map(clean)) === JSON.stringify((b || []).map(clean));
function fmtDay(s){
  if(!isDate(s)) return "";
  const [y, m, d] = s.split("-").map(Number);
  return ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1] + " " + d;
}
function whenText(b, t){
  if(b.when !== "dates" || !isDate(b.from) || !isDate(b.until)) return "Shows all the time";
  const span = b.yearly ? fmtDay(b.from) + " to " + fmtDay(b.until) + " every year"
                        : fmtDay(b.from) + ", " + b.from.slice(0, 4) + " to " + fmtDay(b.until) + ", " + b.until.slice(0, 4);
  return (isOn(b, t) ? "Showing now: " : "Not showing today: ") + span;
}

/* ---------- SharePoint and Make (the same calls as webnotices.js) ---------- */
function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out.join("\n");
}
function jsonOf(result){
  const p = result && result.payload;
  if(p && typeof p === "object" && !Array.isArray(p)) return p;
  const t = textsOf(result), i = t.indexOf("{"), j = t.lastIndexOf("}");
  if(i < 0 || j <= i) return null;
  try{ const v = JSON.parse(t.slice(i, j + 1)); return v && typeof v === "object" ? v : null; }catch(e){ return null; }
}
function splitJSON(text){
  const out = []; let depth = 0, start = -1, inStr = false, esc = false;
  for(let i = 0; i < text.length; i++){
    const ch = text[i];
    if(inStr){ if(esc) esc = false; else if(ch === "\\") esc = true; else if(ch === '"') inStr = false; continue; }
    if(ch === '"'){ inStr = true; continue; }
    if(ch === "{" || ch === "["){ if(depth === 0) start = i; depth++; }
    else if(ch === "}" || ch === "]"){ depth--; if(depth === 0 && start >= 0){ try{ out.push(JSON.parse(text.slice(start, i + 1))); }catch(e){} start = -1; } }
  }
  return out;
}
function objectsOf(result){
  const out = [];
  for(const v of splitJSON(textsOf(result))) Array.isArray(v) ? out.push(...v) : (v && v.results && Array.isArray(v.results) ? out.push(...v.results) : out.push(v));
  if(out.length) return out;
  const p = result && result.payload;
  if(p && typeof p === "object") return Array.isArray(p) ? p : (Array.isArray(p.results) ? p.results : [p]);
  return out;
}
function noteUri(listingText){
  const m = new RegExp("^" + HB.note.replace(/[.]/g, "\\.") + " \\(file, [\\d,]+ bytes\\) (file:\\/\\/\\/[A-Za-z0-9!_-]+\\/[A-Za-z0-9]+)\\s*$", "m").exec(String(listingText || ""));
  return m ? m[1] : null;
}
function errText(code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect Microsoft 365 in claude.ai Settings \u2192 Connectors, then try again.";
  if(code === "server_not_connected") return "Microsoft 365 isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "missing") return "The ClerkHubStatus folder wasn't found in the System Status site.";
  return "Microsoft 365 didn't answer (" + (code || "error") + "). Try again in a minute.";
}
async function call(server, tool, input){
  try{ return { result: await hb.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function cachedFolder(){ try{ const v = localStorage.getItem(HB.folderKey); return v && /^file:\/\/\/[A-Za-z0-9!_-]+\/[A-Za-z0-9]+$/.test(v) ? v : null; }catch(e){ return null; } }
async function folder(fresh){
  const f = fresh ? null : cachedFolder();
  if(f) return { uri:f };
  const r = await call(M365, "sharepoint_folder_search", { name: HB.folderName, limit: 10 });
  if(r.err) return { err:r.err };
  const hit = objectsOf(r.result).find(o => o && o.uri && String(o.name || "").toLowerCase() === HB.folderName.toLowerCase() && String(o.webUrl || "").includes(HB.sitePath));
  if(!hit) return { err:"missing" };
  try{ localStorage.setItem(HB.folderKey, hit.uri); }catch(e){}
  return { uri:hit.uri };
}
async function readNote(){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const r = await call(M365, "read_resource", { uri:f.uri });
    if(r.err){ if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(HB.folderKey); }catch(e){} continue; } return { err:r.err }; }
    const uri = noteUri(textsOf(r.result));
    if(!uri) return { note:null };
    const n = await call(M365, "read_resource", { uri });
    if(n.err) return { err:n.err };
    return { note: jsonOf(n.result) };
  }
  return { err:"error" };
}
async function saveNote(note){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const m = /^file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Za-z0-9]+)$/.exec(f.uri);
    if(!m){ try{ localStorage.removeItem(HB.folderKey); }catch(e){} continue; }
    const r = await call(M365, "sharepoint_upload_file", { driveId:m[1], parentItemId:m[2], filename:HB.note, conflictBehavior:"replace", content: JSON.stringify(note, null, 1) });
    if(!r.err) return { ok:true };
    if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(HB.folderKey); }catch(e){} continue; }
    return { err:r.err };
  }
  return { err:"error" };
}

/* ---------- drawing ---------- */
function svgIcon(k, cls){
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none"); s.setAttribute("stroke-width", "2");
  s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("aria-hidden", "true"); s.setAttribute("focusable", "false");
  if(cls) s.setAttribute("class", cls);
  s.innerHTML = (ICONS[k] || ICONS.info)[1];   // our own fixed icon paths, never typed text
  return s;
}
function siteButton(b){   // the button as the homepage draws it (homepage-buttons-module.html)
  const a = el("div", "hb-b"); a.setAttribute("aria-hidden", "true");
  const i = el("span", "hb-bi"); i.append(svgIcon(b.icon));
  const t = el("span", "hb-bt"); t.append(el("strong", null, b.title || "New button")); if(b.line) t.append(el("span", null, b.line));
  a.append(i, t, el("span", "hb-ba", "\u2192"));
  return a;
}
function setMsg(text, cls){ const m = $("#hbMsg"); if(!m) return; m.className = "msg" + (cls ? " " + cls : ""); m.textContent = text || ""; }
function act(label, fn, opts){
  const b = el("button", (opts && opts.cls) || "ghost", label); b.type = "button";
  if(opts && opts.aria) b.setAttribute("aria-label", opts.aria);
  if(opts && opts.disabled) b.disabled = true;
  b.addEventListener("click", fn);
  return b;
}
const dirty = () => hb.loaded && !sameList(hb.list, hb.saved);
const shown = () => hb.list.filter(b => b.show);
const shelf = () => hb.list.filter(b => !b.show);
function move(b, d){
  const s = shown(), i = s.indexOf(b), j = i + d;
  if(i < 0 || j < 0 || j >= s.length) return;
  const ia = hb.list.indexOf(s[i]), ib = hb.list.indexOf(s[j]);
  [hb.list[ia], hb.list[ib]] = [hb.list[ib], hb.list[ia]];
  draw(); focusLater("[data-hb-move='" + b.id + (d < 0 ? "-l" : "-r") + "']", "[data-hb-edit='" + b.id + "']");
}
function putOnRow(b){
  if(shown().length >= HB.spots) return;
  hb.list.splice(hb.list.indexOf(b), 1);
  const last = hb.list.reduce((k, x, i) => x.show ? i : k, -1);
  b.show = true; hb.list.splice(last + 1, 0, b);
  draw(); focusLater("[data-hb-edit='" + b.id + "']");
}
function takeOff(b){ b.show = false; hb.list.splice(hb.list.indexOf(b), 1); hb.list.push(b); draw(); focusLater("[data-hb-show='" + b.id + "']"); }
function focusLater(...sels){ setTimeout(() => { for(const s of sels){ const e = $(s); if(e && !e.disabled){ e.focus(); return; } } }, 0); }
function openEdit(b, isNew){ hb.editing = clean(b); hb.isNew = !!isNew; hb.confirmDel = false; draw(); focusLater("#hbTitle"); }

function slotCard(b, i, n, t){
  const c = el("div", "hb-slot" + (isOn(b, t) ? "" : " hb-wait"));
  c.append(siteButton(b));
  c.append(el("p", "hb-when", whenText(b, t)));
  const tools = el("div", "hb-acts");
  const ed = act("Edit", () => openEdit(b), { aria:"Edit " + b.title }); ed.dataset.hbEdit = b.id;
  const l = act("\u2190", () => move(b, -1), { aria:"Move " + b.title + " left", disabled: i === 0 }); l.dataset.hbMove = b.id + "-l";
  const r = act("\u2192", () => move(b, 1), { aria:"Move " + b.title + " right", disabled: i === n - 1 }); r.dataset.hbMove = b.id + "-r";
  const off = act("Take off", () => takeOff(b), { aria:"Take " + b.title + " off the homepage" });
  tools.append(ed, l, r, off); c.append(tools);
  return c;
}
function shelfCard(b, full){
  const c = el("div", "hb-item");
  const i = el("span", "hb-bi"); i.append(svgIcon(b.icon));
  const tx = el("div", "hb-itxt"); tx.append(el("strong", null, b.title || "New button"), el("span", null, b.line || ""));
  const tools = el("div", "hb-acts");
  const sh = act("Show", () => putOnRow(b), { cls:"", aria:"Show " + b.title + " on the homepage", disabled: full }); sh.dataset.hbShow = b.id;
  const ed = act("Edit", () => openEdit(b), { aria:"Edit " + b.title }); ed.dataset.hbEdit = b.id;
  tools.append(sh, ed);
  c.append(i, tx, tools);
  return c;
}
function form(){
  const b = hb.editing, p = problems(b);
  const f = el("form", "hb-form"); f.id = "hbForm"; f.noValidate = true; f.setAttribute("aria-labelledby", "hbFormH");
  const h = el("h3", "hb-sub", hb.isNew ? "New button" : "Edit button"); h.id = "hbFormH"; f.append(h);
  const grid = el("div", "hb-fgrid");
  const fields = el("div", "hb-fields");
  function field(id, label, value, max, hint, key){
    const w = el("div", "hb-field");
    const lab = el("label", null, label); lab.htmlFor = id;
    const inp = el("input"); inp.type = "text"; inp.id = id; inp.value = value || ""; if(max) inp.maxLength = max;
    if(hint) inp.placeholder = hint;
    const help = el("p", "hb-count"); help.id = id + "Help";
    const bad = el("p", "hb-bad"); bad.id = id + "Bad";
    inp.setAttribute("aria-describedby", help.id + " " + bad.id);
    const sync = () => { if(max) help.textContent = (max - inp.value.length) + " characters left"; };
    inp.addEventListener("input", () => { b[key] = inp.value; sync(); live(); });
    sync(); w.append(lab, inp, help, bad); return w;
  }
  fields.append(field("hbTitle", "Title", b.title, HB.titleMax, "", "title"));
  fields.append(field("hbLine", "Line under the title", b.line, HB.lineMax, "", "line"));
  const lf = field("hbLink", "Page it opens", b.link, 500, "/permits/ or https://\u2026", "link");
  lf.querySelector(".hb-count").textContent = "A page on the site, like /permits/, or a full address";
  fields.append(lf);
  // icon picker
  const ig = el("fieldset", "hb-icons"); ig.append(el("legend", null, "Icon"));
  const row = el("div", "hb-iconrow");
  for(const k of Object.keys(ICONS)){
    const x = el("button", "hb-ic"); x.type = "button"; x.setAttribute("aria-label", ICONS[k][0]); x.setAttribute("aria-pressed", String(b.icon === k)); x.title = ICONS[k][0];
    x.append(svgIcon(k)); x.addEventListener("click", () => { b.icon = k; for(const y of row.children) y.setAttribute("aria-pressed", String(y === x)); live(); });
    row.append(x);
  }
  ig.append(row); fields.append(ig);
  // when
  const wf = el("fieldset", "hb-whenf"); wf.append(el("legend", null, "When it shows"));
  const opts = el("div", "hb-opts");
  for(const [v, t] of [["always", "All the time"], ["dates", "Between two days"]]){
    const lab = el("label", "hb-opt"); const r = el("input"); r.type = "radio"; r.name = "hbWhen"; r.value = v; r.checked = b.when === v;
    r.addEventListener("change", () => { b.when = v; if(v === "dates" && b.yearly === undefined) b.yearly = false; dates.hidden = v !== "dates"; live(); });
    lab.append(r, el("span", null, t)); opts.append(lab);
  }
  const dates = el("div", "hb-dates"); dates.hidden = b.when !== "dates";
  for(const [id, key, t] of [["hbFrom", "from", "From"], ["hbUntil", "until", "Until (the last day it shows)"]]){
    const w = el("div", "hb-field"); const lab = el("label", null, t); lab.htmlFor = id;
    const inp = el("input"); inp.type = "date"; inp.id = id; inp.value = b[key] || ""; inp.setAttribute("aria-describedby", "hbDatesBad");
    inp.addEventListener("input", () => { b[key] = inp.value; live(); }); inp.addEventListener("change", () => { b[key] = inp.value; live(); });
    w.append(lab, inp); dates.append(w);
  }
  const yl = el("label", "hb-opt hb-year"); const yb = el("input"); yb.type = "checkbox"; yb.id = "hbYearly"; yb.checked = b.yearly === true;
  yb.addEventListener("change", () => { b.yearly = yb.checked; live(); });
  yl.append(yb, el("span", null, "Show again every year on the same days"));
  const db = el("p", "hb-bad"); db.id = "hbDatesBad";
  dates.append(yl, db);
  wf.append(opts, dates); fields.append(wf);
  // preview of this one button
  const pv = el("div", "hb-onepv"); pv.append(el("p", "hb-pvlabel", "How it looks")); const pvb = el("div", "hb-onebtn"); pvb.id = "hbOnePv"; pv.append(pvb);
  grid.append(fields, pv); f.append(grid);
  const tools = el("div", "hb-acts hb-formacts");
  const done = el("button", "", "Done"); done.type = "submit";
  tools.append(done, act("Cancel", () => { hb.editing = null; draw(); focusLater("#hbAdd"); }));
  if(!hb.isNew){
    if(!hb.confirmDel) tools.append(act("Delete button", () => { hb.confirmDel = true; draw(); focusLater("#hbDelYes"); }, { cls:"ghost hb-del" }));
    else {
      const q = el("span", "hb-delq", "Delete this button for good?");
      const yes = act("Yes, delete it", () => { hb.list = hb.list.filter(x => x.id !== b.id); hb.editing = null; draw(); setMsg("Deleted. It leaves the website when you save.", "warn"); focusLater("#hbAdd"); }, { cls:"hb-delyes" }); yes.id = "hbDelYes";
      tools.append(q, yes, act("Keep it", () => { hb.confirmDel = false; draw(); }));
    }
  }
  f.append(tools);
  f.addEventListener("submit", e => {
    e.preventDefault();
    const pr = problems(b);
    showProblems(pr, true);
    if(Object.keys(pr).length) return;
    const c = clean(b), i = hb.list.findIndex(x => x.id === c.id);
    if(i >= 0) hb.list[i] = Object.assign(c, { show: hb.list[i].show });
    else {   // a new button goes on the row if there's a free spot, otherwise on the shelf
      c.show = shown().length < HB.spots;
      if(c.show){ const last = hb.list.reduce((k, x, j) => x.show ? j : k, -1); hb.list.splice(last + 1, 0, c); } else hb.list.push(c);
    }
    hb.editing = null; draw(); setMsg("Changed here. Press Save to the website to send it.", ""); focusLater("[data-hb-edit='" + c.id + "']", "#hbSave");
  });
  function live(){ pvb.textContent = ""; pvb.append(siteButton(b)); showProblems(problems(b), false); }
  setTimeout(live, 0);
  return f;
}
function showProblems(p, all){
  const set = (id, inputId, text) => { const e = document.getElementById(id); if(!e) return; const show = text && (all || e.dataset.shown === "1"); e.textContent = show ? text : ""; if(show) e.dataset.shown = "1"; const i = document.getElementById(inputId); if(i) i.setAttribute("aria-invalid", show ? "true" : "false"); };
  set("hbTitleBad", "hbTitle", p.title); set("hbLinkBad", "hbLink", p.link); set("hbDatesBad", "hbFrom", p.dates);
  if(all){ const first = p.title ? "#hbTitle" : p.link ? "#hbLink" : p.dates ? "#hbFrom" : null; if(first) $(first).focus(); }
}
function draw(){
  const body = $("#hbBody"); if(!body) return;
  const st = $("#hbState"), save = $("#hbSave"), undo = $("#hbUndo"), rf = $("#hbRefresh");
  body.textContent = "";
  const can = !!hb.mcp && hb.loaded && !hb.busy;
  rf.disabled = !hb.mcp || hb.busy || hb.loading;
  if(!hb.mcp){ st.textContent = "Open the hub inside Claude (the app or claude.ai) to change the homepage buttons."; save.disabled = undo.disabled = true; return; }
  if(!hb.loaded){ st.textContent = hb.err ? "Couldn\u2019t read the homepage buttons: " + errText(hb.err, "read the homepage buttons through Microsoft 365") : "Checking the homepage buttons\u2026"; save.disabled = undo.disabled = true; return; }
  const t = todayStr(), s = shown(), sh = shelf(), full = s.length >= HB.spots;
  const live = s.filter(b => isOn(b, t)).length;
  st.textContent = dirty() ? "You have changes that aren\u2019t on the website yet." : (live === 1 ? "1 button" : live + " buttons") + " on the homepage today.";
  st.classList.toggle("hb-dirty", dirty());
  save.disabled = !can || !dirty() || !!hb.editing; undo.disabled = !can || !dirty();
  // homepage row
  const rowH = el("h3", "hb-sub", "On the homepage, in order"); rowH.id = "hbRowH";
  const slots = el("div", "hb-slots"); slots.setAttribute("role", "list"); slots.setAttribute("aria-labelledby", "hbRowH");
  s.forEach((b, i) => { const c = slotCard(b, i, s.length, t); c.setAttribute("role", "listitem"); slots.append(c); });
  for(let i = s.length; i < HB.spots; i++){ const e = el("div", "hb-slot hb-empty", "Empty spot. Press Show on a saved button, or add a new one."); e.setAttribute("role", "listitem"); slots.append(e); }
  body.append(rowH, slots);
  // shelf
  const shH = el("h3", "hb-sub", "Saved for later"); shH.id = "hbShelfH";
  const shelfEl = el("div", "hb-shelf"); shelfEl.setAttribute("role", "list"); shelfEl.setAttribute("aria-labelledby", "hbShelfH");
  sh.forEach(b => { const c = shelfCard(b, full); c.setAttribute("role", "listitem"); shelfEl.append(c); });
  if(!sh.length) shelfEl.append(el("p", "help", "Nothing saved. A button you take off the homepage waits here."));
  body.append(shH);
  if(full && sh.length) body.append(el("p", "help", "All 4 spots are used. Take a button off the homepage to show a saved one."));
  body.append(shelfEl);
  const add = act("Add a button", () => openEdit({ id:newId(), title:"", line:"", link:"", icon:"info", when:"always", show:false }, true), { cls:"" }); add.id = "hbAdd"; add.disabled = !can || !!hb.editing;
  const addRow = el("div", "hb-acts"); addRow.append(add); body.append(addRow);
  if(hb.editing) body.append(form());
  // the homepage today, on a phone
  const pv = el("div", "hb-today"); pv.append(el("h3", "hb-sub", "On a phone today"));
  const ph = el("div", "hb-phone"); ph.setAttribute("aria-label", "How the homepage buttons look on a phone today"); ph.setAttribute("role", "img");
  const on = s.filter(b => isOn(b, t));
  if(on.length) on.forEach(b => ph.append(siteButton(b))); else ph.append(el("p", "help", "No buttons show today, so the homepage starts with its title."));
  pv.append(ph); body.append(pv);
}
async function load(manual){
  if(!hb.mcp || hb.loading || hb.busy) return;
  if(dirty() && !manual) return;   // don't overwrite changes that aren't saved yet
  hb.loading = true; draw();
  const r = await readNote();
  hb.loading = false;
  if(r.err){ hb.err = r.err; if(manual) setMsg(errText(r.err, "read the homepage buttons through Microsoft 365"), "bad"); }
  else { hb.err = null; hb.note = r.note; hb.list = fromNote(r.note); hb.saved = hb.list.map(clean); hb.loaded = true; hb.editing = null; if(manual) setMsg(""); }
  draw();
}
async function onSave(){
  if(hb.busy || !dirty() || hb.editing) return;
  hb.busy = true; setMsg("Saving\u2026"); draw();
  const note = makeNote(hb.note, hb.list);
  const r = await saveNote(note);
  if(!r.ok){ hb.busy = false; draw(); setMsg("Not saved, the website hasn\u2019t changed. " + errText(r.err, "save the homepage buttons through Microsoft 365"), "bad"); $("#hbSave").focus(); return; }
  hb.note = note; hb.saved = hb.list.map(clean);
  const run = await call(MAKE, "scenario_run", { scenarioId:HB.makeScenario });
  hb.busy = false; draw(); $("#hbSave").focus();
  if(run.err) setMsg("Saved. The homepage changes at GitHub\u2019s next hourly run (the quick start didn\u2019t go: " + errText(run.err, "start Make's Portal sync") + ")", "warn");
  else setMsg("Saved. The homepage changes in a few minutes.", "ok");
}
function section(){
  const s = el("section", "hb-section"); s.id = "homeButtons"; s.setAttribute("aria-labelledby", "hbHeading");
  const h = el("h2", null, "Homepage buttons"); h.id = "hbHeading"; s.append(h);
  const card = el("div", "hb-card");
  const st = el("p", "hb-state"); st.id = "hbState"; st.setAttribute("aria-live", "polite");
  const body = el("div", "hb-body"); body.id = "hbBody";
  const msg = el("p", "msg"); msg.id = "hbMsg"; msg.setAttribute("role", "status");
  const tools = el("div", "hb-acts hb-savebar");
  const sv = el("button", "", "Save to the website"); sv.type = "button"; sv.id = "hbSave"; sv.addEventListener("click", onSave);
  const un = act("Undo my changes", () => { hb.list = hb.saved.map(clean); hb.editing = null; draw(); setMsg(""); }); un.id = "hbUndo";
  const rf = act("Check again", () => load(true)); rf.id = "hbRefresh";
  tools.append(sv, un, rf);
  card.append(st, body, tools, msg); s.append(card);
  s.append(el("p", "help", "The homepage shows up to 4 buttons, in this order. A dated button shows from its From day through its Until day. Changes stay here until you press Save to the website; the homepage then changes within a few minutes. A year in a title, like 2027 Budget, doesn\u2019t change by itself."));
  return s;
}

/* ---------- start ---------- */
(async () => {
  const panel = document.getElementById("panel-communication");
  if(!panel) return;
  const s = section();
  const after = document.getElementById("webNotices");
  if(after && after.parentNode === panel) after.after(s);
  else { const pick = document.getElementById("cmPick"); if(pick && pick.parentNode === panel) panel.insertBefore(s, pick); else panel.append(s); }
  draw();
  try{ hb.mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null; }catch(e){ hb.mcp = null; }
  draw();
  if(hb.mcp){
    await load(false);
    setInterval(() => { if(!document.hidden && !hb.busy && !hb.editing) load(false); }, 5 * 60000);
  }
  window.addEventListener("beforeunload", e => { if(dirty()){ e.preventDefault(); e.returnValue = ""; } });
})();

window.__hbTest = { isOn, linkOk, problems, clean, fromNote, makeNote, whenText, noteUri, hb, HB, START };
}
