{
/* ======================================================= This week's hours (window sign)
   Communication tab: the week as seven day tiles (Luke's pick, Dec 22 2026). Pick a day to open
   it below: Usual hours, Closed all day, or Different hours (office and phone times), with an
   optional note for the sign. "Save to the window sign" saves one small note, sign-hours.json, in
   the ClerkHubStatus folder of the System Status site (next to sign-closure.json from Close office).
   Each window sign reads it with its own Winchester Sign app (sign_status.py 1.15), on the same
   schedule as the closure note: every 5 minutes from 7 to 9 AM, once an hour otherwise. The sign
   then shows a "This week's hours" page in its rotation, and a banner 2 days ahead of and on any
   day that's closed (dark red) or has different hours (teal).
   The note holds the usual hours (editable under "Usual hours") and only the days that differ
   from them. Federal holidays fill in by themselves, worked out the same way as on the sign; a
   holiday can be set to open. A closure set with Close office (Home tab) shows on its days here
   and wins on the sign. Nothing here uses Claude or credits: Microsoft 365 reads and saves only. */
const M365 = "Microsoft 365";
const WH = {
  note: "sign-hours.json",
  folderName: "ClerkHubStatus",
  sitePath: "/sites/SystemStatus/",
  folderKey: "winchesterHubStatusFolder",     // the status board's remembered folder (shared)
  closureNote: "sign-closure.json",
  historyNote: "sign-hours-history.json",   // every past changed day, for "last year's hours" (Luke, Dec 25)
  matchDays: 3,                    // a day this close to a holiday lines up with that holiday next year
  phone: "(715) 686-2123",          // the office phone the sign adds to its banners
  noteMax: 34, keepPastDays: 14,   // 34 fits beside the holiday icon on the sign (Luke, Dec 23)
  fastFrom: 7, fastUntil: 9,
  usual: { office: { days: ["Monday"], from: "10:00", to: "13:00" },
           phone: { days: ["Monday", "Wednesday", "Thursday", "Friday"], from: "09:00", to: "15:00" } },
};
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const wh = { mcp:null, note:null, usual:null, days:{}, closure:null, loaded:false, loading:false, err:null, busy:false,
  dirty:false, weekStart:null, sel:null, forced:{}, savedAt:null,
  history:{}, historyFile:null, historyErr:null, lyStash:{} };

/* ---------- dates and times (pure; also used by the tests) ---------- */
function pad(n){ return String(n).padStart(2, "0"); }
function isoDay(d){ return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
function fromIso(s){ const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || "")); if(!m) return null; const d = new Date(+m[1], +m[2] - 1, +m[3]); return isoDay(d) === s ? d : null; }
function addDays(d, n){ const x = new Date(d); x.setDate(x.getDate() + n); return x; }
function weekdayName(d){ return DAYS[(d.getDay() + 6) % 7]; }
function mondayOf(d){ return addDays(new Date(d.getFullYear(), d.getMonth(), d.getDate()), -((d.getDay() + 6) % 7)); }
function hhmm(v){ const m = /^(\d{1,2}):(\d{2})$/.exec(String(v || "")); if(!m) return null; const h = +m[1], mi = +m[2]; return h < 24 && mi < 60 ? pad(h) + ":" + pad(mi) : null; }
function clock(v){   // "13:30" -> "1:30 PM", "12:00" -> "noon": the same words the sign uses
  const t = hhmm(v); if(!t) return "";
  const h = +t.slice(0, 2), m = +t.slice(3);
  if(h === 12 && m === 0) return "noon";
  return (h % 12 || 12) + (m ? ":" + pad(m) : "") + (h < 12 ? " AM" : " PM");
}
function spanText(s){ return s ? clock(s.from) + " \u2013 " + clock(s.to) : ""; }
function cleanSpan(v){ if(!v || typeof v !== "object") return null; const a = hhmm(v.from), b = hhmm(v.to); return a && b && a < b ? { from:a, to:b } : null; }
function sameSpan(a, b){ return (!a && !b) || (!!a && !!b && a.from === b.from && a.to === b.to); }
const TIMES = []; for(let m = 6 * 60; m <= 20 * 60; m += 30) TIMES.push(pad(Math.floor(m / 60)) + ":" + pad(m % 60));

/* federal holidays with the observed rule (Saturday -> Friday, Sunday -> Monday): the same list as the sign */
function nthWeekday(y, month, wd, n){   // wd 0 = Monday; n = -1 for the last one
  if(n > 0){ const d = new Date(y, month - 1, 1); const off = (wd - ((d.getDay() + 6) % 7) + 7) % 7; return addDays(d, off + 7 * (n - 1)); }
  const d = new Date(y, month, 0); const off = (((d.getDay() + 6) % 7) - wd + 7) % 7; return addDays(d, -off);
}
function observed(d){ const w = d.getDay(); return w === 6 ? addDays(d, -1) : w === 0 ? addDays(d, 1) : d; }
function holidays(year){
  const out = {};
  for(const y of [year, year + 1]){
    for(const [m, day, name] of [[1, 1, "New Year's Day"], [6, 19, "Juneteenth"], [7, 4, "Independence Day"], [11, 11, "Veterans Day"], [12, 25, "Christmas Day"]]){
      const o = observed(new Date(y, m - 1, day)); if(o.getFullYear() === year) out[isoDay(o)] = name;
    }
  }
  out[isoDay(nthWeekday(year, 1, 0, 3))] = "Martin Luther King Jr. Day";
  out[isoDay(nthWeekday(year, 2, 0, 3))] = "Presidents' Day";
  out[isoDay(nthWeekday(year, 5, 0, -1))] = "Memorial Day";
  out[isoDay(nthWeekday(year, 9, 0, 1))] = "Labor Day";
  out[isoDay(nthWeekday(year, 10, 0, 2))] = "Columbus Day";
  out[isoDay(nthWeekday(year, 11, 3, 4))] = "Thanksgiving Day";
  return out;
}
function holidayOn(iso){ const d = fromIso(iso); return d ? holidays(d.getFullYear())[iso] || "" : ""; }

/* ---------- the week model ---------- */
function cleanUsual(u){
  const out = { office:{ days:[], from:"10:00", to:"13:00" }, phone:{ days:[], from:"09:00", to:"15:00" } };
  if(!u || typeof u !== "object") return JSON.parse(JSON.stringify(WH.usual));
  for(const k of ["office", "phone"]){
    const x = u[k] && typeof u[k] === "object" ? u[k] : {};
    const days = Array.isArray(x.days) ? x.days.map(String).filter(d => DAYS.includes(d)) : [];
    const s = cleanSpan(x);
    out[k] = { days: DAYS.filter(d => days.includes(d)), from: s ? s.from : out[k].from, to: s ? s.to : out[k].to };
  }
  return out;
}
/* what a day is with no change: closed on a holiday, otherwise the usual hours */
function usualDay(iso, usual){
  const d = fromIso(iso), name = d ? weekdayName(d) : "";
  if(holidayOn(iso)) return { office:null, phone:null, note:"" };
  const o = usual.office.days.includes(name) ? { from:usual.office.from, to:usual.office.to } : null;
  const p = usual.phone.days.includes(name) ? { from:usual.phone.from, to:usual.phone.to } : null;
  return { office:o, phone:p, note:"" };
}
function cleanDay(v){
  if(!v || typeof v !== "object") return null;
  return { office: cleanSpan(v.office), phone: cleanSpan(v.phone), note: cleanNote(v.note) };
}
function cleanNote(s){ return String(s || "").replace(/\s+/g, " ").trim().slice(0, WH.noteMax); }
function dayOf(iso){ return wh.days[iso] ? wh.days[iso] : usualDay(iso, wh.usual); }
function isChanged(iso, day, usual){ const u = usualDay(iso, usual); return !sameSpan(day.office, u.office) || !sameSpan(day.phone, u.phone) || !!day.note; }
function closureDays(note, now){   // the Close office note's days (still to come), as a set of ISO dates
  if(!note || note.active !== true || !Array.isArray(note.dates)) return new Set();
  return new Set(note.dates.map(String).filter(fromIso));
}
function summary(iso, day){
  if(wh.closure && wh.closure.has(iso)) return "Closed (Close office on Home)";
  if(!day.office && !day.phone){ const h = holidayOn(iso); return "Closed" + (day.note ? ": " + day.note : h ? ": " + h : ""); }
  const parts = [], u = wh.usual ? usualDay(iso, wh.usual) : { office:null, phone:null };   // name a closed part only if it's usually open
  if(day.office || u.office) parts.push(day.office ? "Office " + spanText(day.office) : "Office closed");
  if(day.phone || u.phone) parts.push(day.phone ? "Phone " + spanText(day.phone) : "Phone not answered");
  return parts.join(" \u00b7 ") + (day.note ? " (" + day.note + ")" : "");
}
function modeOf(iso){
  if(wh.forced[iso]) return "custom";
  const day = dayOf(iso);
  if(!isChanged(iso, day, wh.usual)) return "usual";
  if(!day.office && !day.phone) return "closed";
  return "custom";
}
/* ---------- last year's hours (Luke, Dec 25 2026) ----------
   The hours note only keeps days for 14 days after they pass, so the hub also keeps every past day
   that had changed hours in sign-hours-history.json (same folder; the signs don't read it). A day
   from last year lines up with this year by the nearest holiday when one is within 3 days (the day
   before Christmas Day stays the day before Christmas Day), otherwise by the same date. */
function holidaysNear(y){ return Object.assign({}, holidays(y - 1), holidays(y), holidays(y + 1)); }
function anchorOf(iso){   // the nearest holiday within WH.matchDays, as { name, off } (off = days after it)
  const d = fromIso(iso); if(!d) return null;
  const hs = holidaysNear(d.getFullYear()); let best = null;
  for(const h of Object.keys(hs)){
    const off = Math.round((d - fromIso(h)) / 86400000);
    if(Math.abs(off) <= WH.matchDays && (!best || Math.abs(off) < Math.abs(best.off))) best = { name:hs[h], off, h };
  }
  return best;
}
function holidayDate(name, near){   // that holiday's (observed) date closest to the given date
  const hs = holidaysNear(near.getFullYear()); let best = null;
  for(const h of Object.keys(hs)) if(hs[h] === name){ const gap = Math.abs(fromIso(h) - near); if(!best || gap < best.gap) best = { h, gap }; }
  return best ? fromIso(best.h) : null;
}
function nextYearOf(iso){   // where a day lines up a year later: { iso, why }
  const d = fromIso(iso); if(!d) return null;
  const a = anchorOf(iso), a1 = new Date(d.getFullYear() + 1, d.getMonth(), d.getDate());
  if(a){
    const h = holidayDate(a.name, new Date(fromIso(a.h).getFullYear() + 1, fromIso(a.h).getMonth(), fromIso(a.h).getDate()));
    if(h){
      const n = Math.abs(a.off), why = a.off === 0 ? "on " + a.name : (n === 1 ? "the day" : n + " days") + (a.off < 0 ? " before " : " after ") + a.name;
      return { iso: isoDay(addDays(h, a.off)), why };
    }
  }
  if(a1.getMonth() !== d.getMonth()) return null;   // Feb 29
  return { iso: isoDay(a1), why: "" };
}
function lastYearFor(isos, hist){   // last year's changed days that line up with any of these days
  const want = new Set(isos), out = [];
  for(const h of Object.keys(hist || {}).sort()){
    const n = nextYearOf(h); if(!n || !want.has(n.iso)) continue;
    if(fromIso(h).getFullYear() !== fromIso(n.iso).getFullYear() - 1) continue;
    out.push({ from:h, to:n.iso, why:n.why, day:hist[h] });
  }
  return out;
}
function cleanHistory(note){
  const out = {}, raw = note && note.days && typeof note.days === "object" ? note.days : {};
  for(const iso of Object.keys(raw)){ const d = cleanDay(raw[iso]); if(fromIso(iso) && d) out[iso] = d; }
  return out;
}
function mergeHistory(hist, days, usual, today){   // add every past day that had changed hours
  const out = Object.assign({}, hist || {});
  for(const iso of Object.keys(days || {})){
    const d = days[iso]; if(!fromIso(iso) || iso >= today || !d || !isChanged(iso, d, usual)) continue;
    out[iso] = { office: d.office ? { from:d.office.from, to:d.office.to } : null, phone: d.phone ? { from:d.phone.from, to:d.phone.to } : null, note: cleanNote(d.note) };
  }
  return out;
}
function makeHistory(hist, now){
  const t = now || new Date(), days = {};
  for(const iso of Object.keys(hist).sort()) days[iso] = hist[iso];
  return { version:1, kind:"office-hours-history", from:"Clerk Hub", saved:t.toISOString(), days,
    _help: "Kept by the Clerk Hub's This week's hours so it can offer last year's hours. Every past day that had different hours or a closure set there. The window signs don't read this file." };
}

/* the note saved for the signs: the usual hours, and only the days that differ (recent and coming) */
function makeNote(usual, days, now){
  const t = now || new Date(), cut = isoDay(addDays(t, -WH.keepPastDays)), out = {};
  for(const iso of Object.keys(days).sort()){
    const d = days[iso]; if(!fromIso(iso) || iso < cut || !d || !isChanged(iso, d, usual)) continue;
    out[iso] = { office: d.office ? { from:d.office.from, to:d.office.to } : null, phone: d.phone ? { from:d.phone.from, to:d.phone.to } : null, note: cleanNote(d.note) };
  }
  return { version:1, kind:"office-hours", from:"Clerk Hub", saved:t.toISOString(),
    id: t.getTime().toString(36) + Math.random().toString(36).slice(2, 8),
    usual: { office:{ days:usual.office.days.slice(), from:usual.office.from, to:usual.office.to },
             phone:{ days:usual.phone.days.slice(), from:usual.phone.from, to:usual.phone.to } },
    days: out,
    _help: "Left by the Clerk Hub's This week's hours (Communication tab). The window signs show these hours: the usual ones, and the days listed here instead of the usual. Federal holidays are closed unless a day here opens them. Safe to leave here; the next save replaces it." };
}
function validateDay(day){
  if(day.office && !(day.office.from < day.office.to)) return "The office closing time is before it opens.";
  if(day.phone && !(day.phone.from < day.phone.to)) return "The phone end time is before it starts.";
  return "";
}
function signBy(now){
  const n = new Date(now || Date.now()), h = n.getHours();
  if(h >= WH.fastFrom && h < WH.fastUntil) return "within about 5 minutes";
  const t = new Date(n); t.setMinutes(5, 0, 0); if(t <= n) t.setHours(t.getHours() + 1);
  return "by about " + t.toLocaleTimeString("en-US", { hour:"numeric", minute:"2-digit" });
}

/* ---------- SharePoint (the same calls as Close office) ---------- */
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
function uriIn(listingText, name){
  const m = new RegExp("^" + name.replace(/[.]/g, "\\.") + " \\(file, [\\d,]+ bytes\\) (file:\\/\\/\\/[A-Za-z0-9!_-]+\\/[A-Za-z0-9]+)\\s*$", "m").exec(String(listingText || ""));
  return m ? m[1] : null;
}
function errText(code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through Microsoft 365. Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect Microsoft 365 in claude.ai Settings \u2192 Connectors, then try again.";
  if(code === "server_not_connected") return "Microsoft 365 isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "missing") return "The ClerkHubStatus folder wasn't found in the System Status site.";
  return "Microsoft 365 didn't answer (" + (code || "error") + "). Try again in a minute.";
}
async function call(tool, input){
  try{ return { result: await wh.mcp.callTool(M365, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function cachedFolder(){ try{ const v = localStorage.getItem(WH.folderKey); return v && /^file:\/\/\/[A-Za-z0-9!_-]+\/[A-Za-z0-9]+$/.test(v) ? v : null; }catch(e){ return null; } }
async function folder(fresh){
  let f = fresh ? null : cachedFolder();
  if(f) return { uri:f };
  const r = await call("sharepoint_folder_search", { name: WH.folderName, limit: 10 });
  if(r.err) return { err:r.err };
  let list = [];
  const p = r.result && r.result.payload;
  if(Array.isArray(p)) list = p; else if(p && Array.isArray(p.results)) list = p.results;
  if(!list.length){ try{ const j = JSON.parse(textsOf(r.result)); list = Array.isArray(j) ? j : (j && Array.isArray(j.results) ? j.results : []); }catch(e){} }
  const hit = list.find(o => o && o.uri && String(o.name || "").toLowerCase() === WH.folderName.toLowerCase() && String(o.webUrl || "").includes(WH.sitePath));
  if(!hit) return { err:"missing" };
  try{ localStorage.setItem(WH.folderKey, hit.uri); }catch(e){}
  return { uri:hit.uri };
}
async function readNotes(){   // both notes from one folder listing
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const r = await call("read_resource", { uri:f.uri });
    if(r.err){ if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(WH.folderKey); }catch(e){} continue; } return { err:r.err }; }
    const listing = textsOf(r.result), out = { hours:null, closure:null, history:null, historyErr:null };
    for(const [key, name] of [["hours", WH.note], ["closure", WH.closureNote], ["history", WH.historyNote]]){
      const uri = uriIn(listing, name); if(!uri) continue;
      const n = await call("read_resource", { uri });
      if(n.err){ if(key === "hours") return { err:n.err }; if(key === "history") out.historyErr = n.err; continue; }
      out[key] = jsonOf(n.result);
      if(key === "history" && !out.history) out.historyErr = "unreadable";
    }
    return out;
  }
  return { err:"error" };
}
async function saveNote(note, name){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const m = /^file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Za-z0-9]+)$/.exec(f.uri);
    if(!m){ try{ localStorage.removeItem(WH.folderKey); }catch(e){} continue; }
    const r = await call("sharepoint_upload_file", { driveId:m[1], parentItemId:m[2], filename:name || WH.note, conflictBehavior:"replace", content: JSON.stringify(note, null, 1) });
    if(!r.err) return { ok:true };
    if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(WH.folderKey); }catch(e){} continue; }
    return { err:r.err };
  }
  return { err:"error" };
}
function applyNote(note){
  wh.note = note && typeof note === "object" ? note : null;
  wh.usual = cleanUsual(wh.note && wh.note.usual);
  wh.days = {};
  const raw = wh.note && wh.note.days && typeof wh.note.days === "object" ? wh.note.days : {};
  for(const iso of Object.keys(raw)){ const d = cleanDay(raw[iso]); if(fromIso(iso) && d) wh.days[iso] = d; }
  wh.forced = {}; wh.lyStash = {};
  wh.savedAt = wh.note && wh.note.saved ? new Date(wh.note.saved) : null;
  wh.history = mergeHistory(wh.historyFile || {}, wh.days, wh.usual, isoDay(new Date()));   // past days still in the note count too
}

/* ---------- page ---------- */
function weekIsos(){ return [0, 1, 2, 3, 4, 5, 6].map(n => isoDay(addDays(wh.weekStart, n))); }
function longDay(iso){ const d = fromIso(iso); return d ? d.toLocaleDateString("en-US", { weekday:"long", month:"long", day:"numeric" }) : iso; }
function shortDate(iso){ const d = fromIso(iso); return d ? d.toLocaleDateString("en-US", { month:"short", day:"numeric" }) : iso; }
function setMsg(text, cls){ const m = $("#whMsg"); if(!m) return; m.className = "msg" + (cls ? " " + cls : ""); m.textContent = text || ""; }
function markDirty(){ wh.dirty = true; setMsg("Not saved yet. Press Save to the window sign when you're done.", "warn"); syncButtons(); }
function syncButtons(){
  const s = $("#whSave"), u = $("#whUndo"), r = $("#whRefresh"); if(!s) return;
  s.disabled = !wh.mcp || !wh.loaded || wh.busy || !wh.dirty;
  u.disabled = !wh.dirty || wh.busy;
  r.disabled = !wh.mcp || wh.loading || wh.busy;
  const w = $("#whWait");
  if(w){   // say why Save is off when the hub hasn't read the saved hours (Luke, Dec 25)
    let t = "";
    if(wh.mcp && !wh.loaded) t = wh.loading ? "Save waits while the hub reads the saved hours\u2026"
      : wh.err ? "Save is off because the hub couldn\u2019t read the saved hours, so it can\u2019t write over them. " + errText(wh.err, "read the hours note").replace(/try again\.?$/i, "press Check again.")
      : "Save waits until the hub has read the saved hours.";
    w.textContent = t; w.hidden = !t;
  }
}

function section(){
  const s = el("section", "lic-sec wh-sec"); s.id = "weekHours"; s.setAttribute("aria-labelledby", "whHeading");
  const top = el("div", "wh-top");
  const h = el("h3", null, "This week's hours"); h.id = "whHeading";
  const nav = el("div", "wh-nav");
  const prev = el("button", "ghost wh-prev", "\u2039 Previous week"); prev.type = "button"; prev.id = "whPrev";
  // Luke, Dec 27 2026: Previous week and Next week never move as the weeks change. The week's dates
  // sit in a box as wide as the longest dates can be (an invisible copy of them sets the width), and
  // This week keeps its place to the left of Previous week, only hidden while this week is shown.
  const label = el("span", "wh-range");
  const range = el("span", "wh-range-text"); range.id = "whRange"; range.setAttribute("aria-live", "polite");
  const sizer = el("span", "wh-range-size", "Monday, September 28 to Sunday, September 28"); sizer.setAttribute("aria-hidden", "true");
  label.append(range, sizer);
  const next = el("button", "ghost wh-next", "Next week \u203a"); next.type = "button"; next.id = "whNext";
  const now = el("button", "ghost wh-this", "This week"); now.type = "button"; now.id = "whThis";
  prev.addEventListener("click", () => { wh.weekStart = addDays(wh.weekStart, -7); wh.sel = weekIsos()[0]; draw(); });
  next.addEventListener("click", () => { wh.weekStart = addDays(wh.weekStart, 7); wh.sel = weekIsos()[0]; draw(); });
  now.addEventListener("click", () => { wh.weekStart = mondayOf(new Date()); wh.sel = isoDay(new Date()); draw(); });
  nav.append(now, prev, next);
  top.append(h, label, nav);   // Luke, Dec 27: the dates on the heading's line, in the top right corner
  const state = el("p", "wh-state"); state.id = "whState"; state.setAttribute("aria-live", "polite");
  const tiles = el("div", "wh-tiles"); tiles.id = "whTiles"; tiles.setAttribute("role", "group"); tiles.setAttribute("aria-label", "Days of the week");
  const sw = signWeekBox();
  const ed = el("div", "wh-editor"); ed.id = "whEditor";
  const acts = el("div", "wh-actions");
  const save = el("button", null, "Save to the window sign"); save.type = "button"; save.id = "whSave";
  const undo = el("button", "ghost", "Undo unsaved changes"); undo.type = "button"; undo.id = "whUndo";
  const check = el("button", "ghost", "Check again"); check.type = "button"; check.id = "whRefresh";
  save.addEventListener("click", onSave);
  undo.addEventListener("click", () => { applyNote(wh.note); wh.dirty = false; setMsg(""); draw(); });
  check.addEventListener("click", () => load(true));
  acts.append(save, undo, check);
  const msg = el("p", "msg"); msg.id = "whMsg"; msg.setAttribute("role", "status");
  const wait = el("p", "msg bad wh-wait"); wait.id = "whWait"; wait.hidden = true;
  const ly = el("div", "wh-lylist"); ly.id = "whLy";
  const usual = el("details", "wh-usual"); usual.id = "whUsual";
  const srow = el("div", "wh-staterow"); srow.append(state, sw);   // Luke, Dec 28: Preview sits at the end of this line
  s.append(top, srow, tiles, ly, ed, acts, wait, msg, usual,
    el("p", "help", "The window sign shows a \u201cThis week\u2019s hours\u201d page in its rotation, and a banner 2 days ahead of and on any day that\u2019s closed (dark red) or has different hours (teal). It reads this every 5 minutes from 7 to 9 AM, and once an hour the rest of the time. Federal holidays fill in by themselves. A closure set with Close office on the Home tab wins on its days."));
  return s;
}

/* ---------- the sign's weekly hours page (Luke, Dec 27 2026: "a preview of this week's hours as it
   shows on the sign, similar to the live sign view, but without the agendas/documents"; "it should
   show and hide when a button is clicked, not be persistent"; "a pop up window that fades the
   background and can be closed"). Preview (Luke, Dec 28: one word, on the "Last saved" line) opens it in a pop-up window over the faded
   hub; Close, Esc or a click outside closes it, and nothing is kept or drawn once it's closed. The page is
   sign/week.html: the sign's own header, footer and style sheets at its real 1080 x 1920 size, with
   the sign's own code for the hours page (copied from status.js 1.22), scaled down to fit. It shows
   the week picked above, worked out here exactly as sign_status.py 1.21 week_rows() does, from the
   hours on this page, so changes show before they're saved. No reads, no saves, no credits. ---------- */
function signWeekBox(){   // Luke, Dec 27: a pop-up window over a faded page, closed with Close, Esc or a click outside it
  const box = el("div", "wh-sw");
  const btn = el("button", "ghost wh-sw-btn", "Preview"); btn.type = "button"; btn.id = "whSwBtn";
  btn.setAttribute("aria-label", "Preview the window sign's hours page"); btn.title = "See this week's hours as the window sign shows them";
  btn.setAttribute("aria-haspopup", "dialog");
  btn.addEventListener("click", () => openSignWeek(btn));
  box.append(btn);
  return box;
}
function openSignWeek(opener){
  let dlg = $("#whSwDlg");
  if(!dlg){
    dlg = el("dialog", "wh-sw-dlg"); dlg.id = "whSwDlg"; dlg.setAttribute("aria-labelledby", "whSwTitle");
    dlg.addEventListener("close", () => { const p = $("#whSwPanel"); if(p) p.textContent = ""; wh.swFrame = null; if(wh.swOpener) wh.swOpener.focus(); });
    dlg.addEventListener("click", e => { if(e.target === dlg) dlg.close(); });   // a click on the faded page outside the window
    document.body.append(dlg);
  }
  dlg.textContent = "";
  const head = el("div", "wh-sw-head");
  const t = el("h3", null, "Window sign preview"); t.id = "whSwTitle";
  const x = el("button", "ghost wh-sw-close", "Close"); x.type = "button"; x.addEventListener("click", () => dlg.close());
  head.append(t, x);
  const panel = el("div", "wh-sw-panel"); panel.id = "whSwPanel";
  dlg.append(head, panel);
  wh.swOpener = opener || null;
  if(dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  buildSignWeek(panel);
  x.focus();
}
function buildSignWeek(panel){
  panel.textContent = "";
  const cap = el("p", "wh-sw-cap"); cap.id = "whSwCap"; cap.setAttribute("aria-live", "polite");
  const fr = el("div", "wh-sw-frame");
  const f = el("iframe"); f.src = "sign/week.html"; f.title = "Window sign preview: the weekly hours page"; f.tabIndex = -1;
  f.addEventListener("load", () => sendSignWeek(true));
  fr.append(f); panel.append(cap, fr);
  wh.swFrame = f;
  // as large as the window allows, keeping the sign's shape (1080 x 1920)
  const size = () => { const w = Math.max(160, Math.min(window.innerWidth - 60, (window.innerHeight - 200) * 1080 / 1920, 506)); fr.style.width = Math.round(w) + "px"; };
  const fit = () => { if(fr.clientWidth) f.style.transform = "scale(" + (fr.clientWidth / 1080) + ")"; };
  size();
  if(window.ResizeObserver) new ResizeObserver(fit).observe(fr);
  if(!wh.swResize){ wh.swResize = true; window.addEventListener("resize", () => { const r = $("#whSwPanel .wh-sw-frame"); if(r){ const w = Math.max(160, Math.min(window.innerWidth - 60, (window.innerHeight - 200) * 1080 / 1920, 506)); r.style.width = Math.round(w) + "px"; } }); }
  fit(); sendSignWeek();
}
window.addEventListener("message", e => {   // the preview page says it's ready for the week
  if(wh.swFrame && e.source === wh.swFrame.contentWindow && e.data && e.data.type === "wh-sign-ready") sendSignWeek(true);
});
function sendSignWeek(){
  const f = wh.swFrame; if(!f || !f.isConnected) return;
  const w = signWeek(wh.weekStart, new Date());
  const cap = $("#whSwCap");
  if(cap) cap.textContent = "The week of " + shortDate(w.days[0].date) + " to " + shortDate(w.days[6].date) + " as the window sign shows it, with any changes you haven\u2019t saved. Postings, documents and banners are left out. On a day with a banner, the sign shows this page a little smaller to make room.";
  try { if(f.contentWindow) f.contentWindow.postMessage({ type:"wh-sign-week", week:w, today:isoDay(new Date()) }, "*"); } catch(e){ /* the preview just stays as it was */ }
}
/* sign_status.py 1.21 week_rows() for the week starting on this Monday, from the hours on this page:
   the Close office days first, then a day changed here, then federal holidays, then the usual hours */
function signWeek(monday, now){
  const u = wh.usual || cleanUsual(null), today = isoDay(now || new Date());
  const start = mondayOf(monday), isos = [0, 1, 2, 3, 4, 5, 6].map(n => isoDay(addDays(start, n)));
  const closed = wh.closure || new Set();
  const over = {};
  for(const iso of isos){ const d = wh.days[iso]; if(d && isChanged(iso, d, u)) over[iso] = d; }
  const fmt = sp => sp ? spanText(sp) : null;
  const usualOf = iso => {
    const name = weekdayName(fromIso(iso));
    return [u.office.days.includes(name) ? spanText(u.office) : null, u.phone.days.includes(name) ? spanText(u.phone) : null];
  };
  const changed = iso => {
    if(!over[iso] || closed.has(iso)) return false;
    const v = over[iso], base = holidayOn(iso) ? [null, null] : usualOf(iso);
    return fmt(v.office) !== base[0] || fmt(v.phone) !== base[1];
  };
  const hours = iso => {
    if(closed.has(iso)) return [null, null];
    if(changed(iso)) return [fmt(over[iso].office), fmt(over[iso].phone)];
    if(holidayOn(iso)) return [null, null];
    return usualOf(iso);
  };
  const days = isos.map(iso => {
    const [o, p] = hours(iso), hol = holidayOn(iso), ch = changed(iso);
    const isHol = !!hol && !closed.has(iso) && !(ch && (o || p));
    let why = "";
    if(closed.has(iso)) why = "Closed";
    else if(isHol) why = hol;
    else if(ch && !o && !p && !hol) why = over[iso].note || "";
    let oc = false, pc = false;
    if(ch){ const base = hol ? [null, null] : usualOf(iso); oc = (o || null) !== base[0]; pc = (p || null) !== base[1]; }
    const d = fromIso(iso);
    return { date:iso, day:weekdayName(d), label:d.toLocaleDateString("en-US", { month:"long" }) + " " + d.getDate(),
      office:o || "", phone:p || "", why, holiday:isHol, changed:ch || closed.has(iso), office_changed:oc, phone_changed:pc };
  });
  // the sign shows next week on Saturday and Sunday: that week is "Next Week's Hours" then
  const t = fromIso(today), nextUp = (t.getDay() === 6 || t.getDay() === 0) && isos[0] === isoDay(addDays(mondayOf(t), 7));
  const usual = [];
  if(u.office.days.length) usual.push("Office " + u.office.days.join(", ") + " " + spanText(u.office));
  if(u.phone.days.length) usual.push("Phone " + u.phone.days.join(", ") + " " + spanText(u.phone));
  return { title: nextUp ? "Next Week's Hours" : "This Week's Hours", range: longDay(isos[0]) + " to " + longDay(isos[6]),
           days, usual, phone: WH.phone };
}

function timeSelect(id, value, label, disabled, onChange){
  const s = el("select"); s.id = id; s.setAttribute("aria-label", label); s.disabled = !!disabled;
  for(const t of TIMES){ const o = el("option", null, clock(t)); o.value = t; s.append(o); }
  if(value && !TIMES.includes(value)){ const o = el("option", null, clock(value)); o.value = value; s.prepend(o); }
  s.value = value || "";
  s.addEventListener("change", () => onChange(s.value));
  return s;
}
function spanRow(prefix, word, span, fallback, onSet){
  const row = el("div", "wh-span");
  const lab = el("label", "wh-check"); const cb = el("input"); cb.type = "checkbox"; cb.id = prefix + "On"; cb.checked = !!span;
  lab.append(cb, document.createTextNode(" " + word));
  const cur = span || fallback;
  const a = timeSelect(prefix + "From", cur.from, word + " from", !span, v => onSet({ from:v, to:(span || cur).to }));
  const b = timeSelect(prefix + "To", cur.to, word + " until", !span, v => onSet({ from:(span || cur).from, to:v }));
  cb.addEventListener("change", () => onSet(cb.checked ? { from:cur.from, to:cur.to } : null));
  row.append(lab, a, el("span", null, "to"), b);
  return row;
}

function drawTiles(){
  const box = $("#whTiles"); box.textContent = "";
  const today = isoDay(new Date());
  for(const iso of weekIsos()){
    const d = fromIso(iso), day = dayOf(iso), changed = isChanged(iso, day, wh.usual) || !!wh.forced[iso];
    const b = el("button", "wh-tile"); b.type = "button"; b.dataset.iso = iso;
    b.setAttribute("aria-pressed", iso === wh.sel ? "true" : "false");
    if(iso === today) b.classList.add("today");
    b.append(el("span", "wh-t-day", weekdayName(d).slice(0, 3) + (iso === today ? " (today)" : "")), el("span", "wh-t-date", shortDate(iso)));
    const closedByNote = wh.closure && wh.closure.has(iso);
    let text;
    if(closedByNote) text = "Closed (Close office)";
    else if(!day.office && !day.phone) text = "Closed";
    else text = [day.office ? "Office " + spanText(day.office) : "", day.phone ? "Phone " + spanText(day.phone) : ""].filter(Boolean).join(", ");
    b.append(el("span", "wh-t-text", text));
    const chips = el("span", "wh-chips");
    if(holidayOn(iso)) chips.append(el("span", "wh-chip hol", holidayOn(iso)));
    if(closedByNote) chips.append(el("span", "wh-chip cls", "Close office"));
    if(changed) chips.append(el("span", "wh-chip chg", "Changed"));
    b.append(chips);
    b.setAttribute("aria-label", longDay(iso) + ": " + summary(iso, day) + (changed ? ", changed" : ""));
    b.addEventListener("click", () => { wh.sel = iso; draw(); const t = $('#whTiles [data-iso="' + iso + '"]'); if(t) t.focus(); });
    box.append(b);
  }
  sendSignWeek();
}

function drawEditor(){
  const ed = $("#whEditor"); ed.textContent = "";
  const iso = wh.sel; if(!iso) return;
  const day = dayOf(iso), hol = holidayOn(iso), mode = modeOf(iso), u = usualDay(iso, wh.usual);
  ed.append(el("h4", null, longDay(iso)));
  if(wh.mcp && !wh.loaded) ed.append(el("p", "msg warn", "Showing the usual hours: the saved hours haven\u2019t been read yet."));
  const ly = iso >= isoDay(new Date()) ? lastYearFor([iso], wh.history)[0] : null;
  if(ly) ed.append(lastYearBox(ly));
  if(wh.closure && wh.closure.has(iso)) ed.append(el("p", "msg warn", "Close office (Home tab) has the office closed this day, and that wins on the sign. Change it there."));
  const fs = el("fieldset", "wh-mode"); fs.append(el("legend", null, "This day"));
  const usualLabel = hol ? "Holiday: closed (" + hol + ")" : "Usual hours" + (u.office || u.phone ? " (" + summary(iso, u) + ")" : " (closed)");
  for(const [v, label] of [["usual", usualLabel], ["closed", "Closed all day"], ["custom", hol ? "Open on this holiday, or different hours" : "Different hours"]]){
    if(v === "closed" && hol) continue;     // a holiday is already closed
    const l = el("label", "wh-radio"); const r = el("input"); r.type = "radio"; r.name = "whMode"; r.value = v; r.checked = mode === v;
    r.addEventListener("change", () => setMode(iso, v));
    l.append(r, document.createTextNode(" " + label)); fs.append(l);
  }
  ed.append(fs);
  if(mode === "custom"){
    const box = el("div", "wh-spans");
    const fo = u.office || { from:wh.usual.office.from, to:wh.usual.office.to };
    const fp = u.phone || { from:wh.usual.phone.from, to:wh.usual.phone.to };
    box.append(spanRow("whOffice", "Office open", day.office, fo, v => setDay(iso, { office:v })),
               spanRow("whPhone", "Phone answered", day.phone, fp, v => setDay(iso, { phone:v })));
    ed.append(box);
  }
  if(mode !== "usual"){
    const l = el("label", "field wh-note"); l.append(el("span", null, "Note on the sign (optional)"));
    const i = el("input"); i.type = "text"; i.id = "whNote"; i.maxLength = WH.noteMax; i.autocomplete = "off"; i.placeholder = mode === "closed" ? "e.g. staff training" : "e.g. election training";
    i.value = day.note || ""; i.setAttribute("aria-describedby", "whNoteCount");
    const nc = el("span", "wh-count"); nc.id = "whNoteCount"; nc.setAttribute("aria-live", "polite");
    const count = () => { const left = WH.noteMax - i.value.length; nc.textContent = left + (left === 1 ? " character" : " characters") + " left" + (left <= 0 ? ": that's the most that fits on the sign" : ""); nc.classList.toggle("full", left <= 0); };
    i.addEventListener("input", () => { const d = Object.assign({}, dayOf(iso), { note: i.value }); wh.days[iso] = d; markDirty(); drawTiles(); drawSignLine(); count(); });
    count(); l.append(i, nc); ed.append(l);
  }
  const line = el("div", "wh-signline"); line.id = "whSignLine"; line.setAttribute("aria-live", "polite"); ed.append(line);
  drawSignLine();
}
/* ---------- live preview (Luke, Dec 23 2026): the selected day's banner exactly as the window sign
   (1.16) and the website box will show it, redrawn on every change before anything is saved. The
   wording, line limits and icons follow sign_status.py / status.js 1.16 and the website's hours box. ---------- */
// Icons from Lucide (lucide.dev), ISC License. Copyright (c) Lucide Contributors 2022; portions
// Copyright (c) Cole Bemis 2013-2022 (Feather, MIT). Permission to use, copy, modify, and/or
// distribute with or without fee is granted, provided this notice appears in all copies.
// Provided "AS IS", without warranty.
const WH_ICONS = {
  "gift": "<rect x=\"3\" y=\"8\" width=\"18\" height=\"4\" rx=\"1\" /><path d=\"M12 8v13\" /><path d=\"M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7\" /><path d=\"M7.5 8a2.5 2.5 0 0 1 0-5A4.8 8 0 0 1 12 8a4.8 8 0 0 1 4.5-5 2.5 2.5 0 0 1 0 5\" />",
  "party-popper": "<path d=\"M5.8 11.3 2 22l10.7-3.79\" /><path d=\"M4 3h.01\" /><path d=\"M22 8h.01\" /><path d=\"M15 2h.01\" /><path d=\"M22 20h.01\" /><path d=\"m22 2-2.24.75a2.9 2.9 0 0 0-1.96 3.12c.1.86-.57 1.63-1.45 1.63h-.38c-.86 0-1.6.6-1.76 1.44L14 10\" /><path d=\"m22 13-.82-.33c-.86-.34-1.82.2-1.98 1.11c-.11.7-.72 1.22-1.43 1.22H17\" /><path d=\"m11 2 .33.82c.34.86-.2 1.82-1.11 1.98C9.52 4.9 9 5.52 9 6.23V7\" /><path d=\"M11 13c1.93 1.93 2.83 4.17 2 5-.83.83-3.07-.07-5-2-1.93-1.93-2.83-4.17-2-5 .83-.83 3.07.07 5 2Z\" />",
  "heart-handshake": "<path d=\"M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z\" /><path d=\"M12 5 9.04 7.96a2.17 2.17 0 0 0 0 3.08c.82.82 2.13.85 3 .07l2.07-1.9a2.82 2.82 0 0 1 3.79 0l2.96 2.66\" /><path d=\"m18 15-2-2\" /><path d=\"m15 18-2-2\" />",
  "landmark": "<line x1=\"3\" x2=\"21\" y1=\"22\" y2=\"22\" /><line x1=\"6\" x2=\"6\" y1=\"18\" y2=\"11\" /><line x1=\"10\" x2=\"10\" y1=\"18\" y2=\"11\" /><line x1=\"14\" x2=\"14\" y1=\"18\" y2=\"11\" /><line x1=\"18\" x2=\"18\" y1=\"18\" y2=\"11\" /><polygon points=\"12 2 20 7 4 7\" />",
  "ribbon": "<path d=\"M12 11.22C11 9.997 10 9 10 8a2 2 0 0 1 4 0c0 1-.998 2.002-2.01 3.22\" /><path d=\"m12 18 2.57-3.5\" /><path d=\"M6.243 9.016a7 7 0 0 1 11.507-.009\" /><path d=\"M9.35 14.53 12 11.22\" /><path d=\"M9.35 14.53C7.728 12.246 6 10.221 6 7a6 5 0 0 1 12 0c-.005 3.22-1.778 5.235-3.43 7.5l3.557 4.527a1 1 0 0 1-.203 1.43l-1.894 1.36a1 1 0 0 1-1.384-.215L12 18l-2.679 3.593a1 1 0 0 1-1.39.213l-1.865-1.353a1 1 0 0 1-.203-1.422z\" />",
  "star": "<path d=\"M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z\" />",
  "flag": "<path d=\"M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z\" /><line x1=\"4\" x2=\"4\" y1=\"22\" y2=\"15\" />",
  "hammer": "<path d=\"m15 12-8.373 8.373a1 1 0 1 1-3-3L12 9\" /><path d=\"m18 15 4-4\" /><path d=\"m21.5 11.5-1.914-1.914A2 2 0 0 1 19 8.172V7l-2.26-2.26a6 6 0 0 0-4.202-1.756L9 2.96l.92.82A6.18 6.18 0 0 1 12 8.4V10l2 2h1.172a2 2 0 0 1 1.414.586L18.5 14.5\" />",
  "sailboat": "<path d=\"M22 18H2a4 4 0 0 0 4 4h12a4 4 0 0 0 4-4Z\" /><path d=\"M21 14 10 2 3 14h18Z\" /><path d=\"M10 2v16\" />",
  "ghost": "<path d=\"M9 10h.01\" /><path d=\"M15 10h.01\" /><path d=\"M12 2a8 8 0 0 0-8 8v12l3-3 2.5 2.5L12 19l2.5 2.5L17 19l3 3V10a8 8 0 0 0-8-8z\" />",
  "wheat": "<path d=\"M2 22 16 8\" /><path d=\"M3.47 12.53 5 11l1.53 1.53a3.5 3.5 0 0 1 0 4.94L5 19l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z\" /><path d=\"M7.47 8.53 9 7l1.53 1.53a3.5 3.5 0 0 1 0 4.94L9 15l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z\" /><path d=\"M11.47 4.53 13 3l1.53 1.53a3.5 3.5 0 0 1 0 4.94L13 11l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z\" /><path d=\"M20 2h2v2a4 4 0 0 1-4 4h-2V6a4 4 0 0 1 4-4Z\" /><path d=\"M11.47 17.47 13 19l-1.53 1.53a3.5 3.5 0 0 1-4.94 0L5 19l1.53-1.53a3.5 3.5 0 0 1 4.94 0Z\" /><path d=\"M15.47 13.47 17 15l-1.53 1.53a3.5 3.5 0 0 1-4.94 0L9 15l1.53-1.53a3.5 3.5 0 0 1 4.94 0Z\" /><path d=\"M19.47 9.47 21 11l-1.53 1.53a3.5 3.5 0 0 1-4.94 0L13 11l1.53-1.53a3.5 3.5 0 0 1 4.94 0Z\" />",
  "cloud-lightning": "<path d=\"M6 16.326A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 .5 8.973\" /><path d=\"m13 12-3 5h4l-3 5\" />",
  "calendar-x": "<path d=\"M8 2v4\" /><path d=\"M16 2v4\" /><rect width=\"18\" height=\"18\" x=\"3\" y=\"4\" rx=\"2\" /><path d=\"M3 10h18\" /><path d=\"m14 14-4 4\" /><path d=\"m10 14 4 4\" />",
  "clock": "<circle cx=\"12\" cy=\"12\" r=\"10\" /><polyline points=\"12 6 12 12 16 14\" />"
};
const WH_ICON_WORDS = [
  [/christmas/i, "gift"], [/new year/i, "party-popper"], [/martin luther king|\bmlk\b/i, "heart-handshake"],
  [/presidents/i, "landmark"], [/memorial day/i, "ribbon"], [/juneteenth/i, "star"],
  [/independence day|fourth of july|4th of july/i, "flag"], [/labor day/i, "hammer"], [/columbus/i, "sailboat"],
  [/halloween/i, "ghost"], [/veterans/i, "flag"], [/thanksgiving/i, "wheat"]
];
const WH_LIM = { head:30, big:34, detail:45 };
const WH_LONG_DATE = /\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), (January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b/g;
function shortDates(t){ return String(t).replace(WH_LONG_DATE, (m, d, mo, n) => d.slice(0, 3) + ", " + mo.slice(0, 3) + " " + n); }
function fitDetail(line){
  if(line.length <= WH_LIM.detail) return [line];
  line = shortDates(line);
  if(line.length <= WH_LIM.detail || line.indexOf(" \u00b7 ") < 0) return [line];
  return line.split(" \u00b7 ").map(shortDates);
}
function fitLines(lines, hours){   // the same rules as sign_status.py fit_lines()
  if(!lines.length) return { lines, big:0 };
  const out = [lines[0]]; let big = 1; let rest = lines.slice(1);
  if(rest.length){
    let first = rest.shift(), extra = [];
    if(first.length > WH_LIM.big){
      if(/ due to weather$/.test(first)){ first = first.slice(0, -" due to weather".length); extra = ["Due to weather"]; }
      else if(first.indexOf(": ") >= 0){ const k = first.indexOf(": "), why = first.slice(k + 2).trim(); first = first.slice(0, k); if(why) extra = [why[0].toUpperCase() + why.slice(1)]; }
      if(first.length > WH_LIM.big) first = shortDates(first);
    }
    out.push(first);
    if(extra.length && hours) rest = extra.concat(rest);
    else if(extra.length){ out.push(...extra); big = 2; }
  }
  for(const x of rest) out.push(...fitDetail(x));
  return { lines:out, big };
}
function closedByHub(iso){ return !!(wh.closure && wh.closure.has(iso)); }
function specialDay(iso){ return closedByHub(iso) || !!holidayOn(iso) || isChanged(iso, dayOf(iso), wh.usual); }
function openOn(iso){ return closedByHub(iso) ? { office:null, phone:null, note:"" } : dayOf(iso); }
function closedDay(iso){ if(closedByHub(iso)) return true; if(!specialDay(iso)) return false; const d = dayOf(iso); return !d.office && !d.phone; }
function whyText(iso){
  if(closedByHub(iso)){ const n = wh.closureNote || {}; return n.type === "other" ? (n.reason ? ": " + String(n.reason).replace(/\s+/g, " ").trim() : "") : " due to weather"; }
  const d = dayOf(iso), h = holidayOn(iso);
  return d.note ? ": " + d.note : h ? ": " + h : "";
}
function changeText(iso){   // the sign's hours_change_text()
  const d = dayOf(iso), name = weekdayName(fromIso(iso)), parts = [];
  if(d.office || wh.usual.office.days.includes(name)) parts.push(d.office ? "Office " + spanText(d.office) : "Office closed");
  if(d.phone || wh.usual.phone.days.includes(name)) parts.push(d.phone ? "Phone " + spanText(d.phone) : "Phone not answered");
  return parts.join(" \u00b7 ");
}
function lastClosed(iso){ let x = iso; for(let n = 0; n < 60; n++){ const y = isoDay(addDays(fromIso(x), 1)); if(!closedDay(y)) break; x = y; } return x; }
function nextOpen(last){
  let o = null, p = null;
  for(let n = 1; n <= 60 && !(o && p); n++){ const x = isoDay(addDays(fromIso(last), n)), d = openOn(x); if(!o && d.office) o = x; if(!p && d.phone) p = x; }
  return { o, p };
}
function previewOf(iso){   // { kind, icon, sign:{lines,big}, web:{before:{main,sub}, day:{main,sub}} } or null
  if(!specialDay(iso)) return null;
  const hub = wh.closureNote || {};
  if(closedDay(iso)){
    const last = lastClosed(iso), why = whyText(iso), { o, p } = nextOpen(last);
    let more = [];
    if(o && p && o === p){ more = ["Reopens " + longDay(o) + ":", "Office " + spanText(openOn(o).office) + " \u00b7 Phone " + spanText(openOn(p).phone)]; }
    else { if(p) more.push("Phone answered " + longDay(p) + ": " + spanText(openOn(p).phone)); if(o) more.push("Office reopens " + longDay(o) + ": " + spanText(openOn(o).office)); }
    if(p) more.push(WH.phone);
    let lines = ["Town Hall office closed", longDay(iso) + why];
    if(closedByHub(iso) && hub.phones_answered === true){ lines.push("Phone answered today: " + WH.phone); more = more.filter(x => x !== WH.phone && x.indexOf("Phone answered ") !== 0); }
    lines = lines.concat(more);
    const fit = (t, m) => t.length > m ? shortDates(t) : t;
    let sub = "";
    if(o && p && o === p) sub = fit("Reopens " + longDay(o) + ":", 45) + " " + fit("Office " + spanText(openOn(o).office) + " \u00b7 Phone " + spanText(openOn(p).phone), 45);
    else sub = [p ? fit("Phone answered " + longDay(p) + ": " + spanText(openOn(p).phone), 45) : "", o ? fit("Office reopens " + longDay(o) + ": " + spanText(openOn(o).office), 45) : ""].filter(Boolean).join(" \u00b7 ");
    const span = fit(longDay(iso) + (last !== iso ? " through " + longDay(last) : ""), 34);
    const text = lines.join(" ");
    let icon = "calendar-x";
    for(const [re, n] of WH_ICON_WORDS) if(re.test(text)){ icon = n; break; }
    if(icon === "calendar-x" && /weather/i.test(why)) icon = "cloud-lightning";
    return { kind:"closed", icon, sign: fitLines(lines, false),
      web: { before: { main: "Town Hall office closed tomorrow, " + span + why, sub }, day: { main: "Town Hall office closed today" + why, sub } } };
  }
  const d = dayOf(iso), what = changeText(iso), name = weekdayName(fromIso(iso));
  const lines = ["Town Hall hours change", longDay(iso) + ": " + what];
  if(d.phone) lines.push(WH.phone);   // sign 1.18: the number right under the hours, the note last (Luke, Dec 24)
  if(d.note) lines.push(d.note);
  return { kind:"hours", icon:"clock", sign: fitLines(lines, true),
    web: { before: { main: "Town Hall hours tomorrow, " + longDay(iso) + ": " + what, sub: d.note || "" }, day: { main: "Town Hall hours today: " + what, sub: d.note || "" } } };
}
function iconSvg(name){ const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor"); svg.setAttribute("stroke-width", "2"); svg.setAttribute("stroke-linecap", "round"); svg.setAttribute("stroke-linejoin", "round"); svg.innerHTML = WH_ICONS[name] || ""; return svg; }
function fitPreview(box){   // shrink a line that would run into the icon, as the sign does
  for(const l of box.querySelectorAll(".whp-main, .whp-l")){
    l.style.fontSize = ""; l.classList.remove("whp-wrap");
    const base = parseFloat(getComputedStyle(l).fontSize) || 0; let size = base;
    while(base && l.scrollWidth > l.clientWidth + 1 && size > base * 0.7){ size -= base * 0.04; l.style.fontSize = size + "px"; }
    if(l.scrollWidth > l.clientWidth + 1) l.classList.add("whp-wrap");
  }
}
function drawSignLine(){
  const p = $("#whSignLine"); if(!p || !wh.sel) return;
  p.textContent = "";
  const top = el("div", "whp-top");
  top.append(el("strong", null, "Preview"), el("span", null, "The banner for " + longDay(wh.sel) + ", exactly as the window sign and the website show it. It updates as you edit. Both show it from 2 days before through the day. If another closure or change falls on the same days, they take turns, 10 seconds each."));
  p.append(top);
  const pv = previewOf(wh.sel);
  if(!pv){ p.append(el("p", "whp-none", "No banner: this day has the usual hours, so the sign and the website show nothing extra. (" + summary(wh.sel, dayOf(wh.sel)) + ")")); return; }
  const red = pv.kind !== "hours";
  const sw = el("div", "whp-sign"); sw.append(el("span", "whp-label", "Window sign and website"));
  const frame = el("div", "whp-frame");
  const ban = el("div", "whp-ban" + (red ? "" : " teal")); ban.setAttribute("role", "img");
  ban.setAttribute("aria-label", "Banner: " + pv.sign.lines.join(". "));
  const art = el("span", "whp-art"); art.append(iconSvg(pv.icon));
  const text = el("div", "whp-text");
  pv.sign.lines.forEach((t, i) => text.append(el("div", i === 0 ? "whp-main" : i <= pv.sign.big ? "whp-l whp-l1" + (i < pv.sign.big ? " whp-tight" : "") : "whp-l", t)));
  ban.append(art, el("span", "whp-dot"), text);
  frame.append(ban); sw.append(frame);
  p.append(sw);
  requestAnimationFrame(() => fitPreview(ban));
}

function setMode(iso, v){
  const u = usualDay(iso, wh.usual), cur = dayOf(iso);
  delete wh.forced[iso];
  if(v === "usual"){ delete wh.days[iso]; }
  else if(v === "closed"){ wh.days[iso] = { office:null, phone:null, note:cur.note || "" }; }
  else {
    wh.forced[iso] = true;
    const hol = holidayOn(iso);
    if(hol && !cur.office && !cur.phone){   // opening a holiday: start from that weekday's usual hours
      const d = fromIso(iso), name = weekdayName(d);
      wh.days[iso] = { office: wh.usual.office.days.includes(name) ? { from:wh.usual.office.from, to:wh.usual.office.to } : null,
                       phone: wh.usual.phone.days.includes(name) || !wh.usual.office.days.includes(name) ? { from:wh.usual.phone.from, to:wh.usual.phone.to } : null, note:"" };
    } else wh.days[iso] = Object.assign({}, cur.office || cur.phone ? cur : u.office || u.phone ? u : { office:null, phone:{ from:wh.usual.phone.from, to:wh.usual.phone.to } }, { note:cur.note || "" });
  }
  markDirty(); draw();
}
function setDay(iso, patch){
  wh.days[iso] = Object.assign({}, dayOf(iso), patch);
  wh.forced[iso] = true;
  markDirty(); drawTiles(); drawEditor();
}

function longDayYear(iso){ const d = fromIso(iso); return d ? d.toLocaleDateString("en-US", { weekday:"long", month:"long", day:"numeric", year:"numeric" }) : iso; }
function lyText(e){ return summary(e.from, e.day); }
function sameDay(a, b){ return sameSpan(a.office, b.office) && sameSpan(a.phone, b.phone) && (a.note || "") === (b.note || ""); }
function useLastYear(e, on){   // copy last year's day in (or put back what was there); still needs Save
  const iso = e.to;
  if(on){
    if(!wh.lyStash[iso]) wh.lyStash[iso] = { had: Object.prototype.hasOwnProperty.call(wh.days, iso), day: wh.days[iso], forced: !!wh.forced[iso] };
    wh.days[iso] = { office: e.day.office ? Object.assign({}, e.day.office) : null, phone: e.day.phone ? Object.assign({}, e.day.phone) : null, note: e.day.note || "" };
    if(e.day.office || e.day.phone) wh.forced[iso] = true; else delete wh.forced[iso];
  } else {
    const st = wh.lyStash[iso]; if(!st) return;
    if(st.had) wh.days[iso] = st.day; else delete wh.days[iso];
    if(st.forced) wh.forced[iso] = true; else delete wh.forced[iso];
    delete wh.lyStash[iso];
  }
  markDirty(); draw();
  if(on && iso !== wh.sel) setMsg("Copied last year's hours into " + longDay(iso) + ". Not saved yet. Press Save to the window sign when you're done.", "warn");
}
function lyCheck(e, label, id){
  const l = el("label", "wh-check"); const cb = el("input"); cb.type = "checkbox"; if(id) cb.id = id;
  cb.checked = !!wh.lyStash[e.to];
  cb.addEventListener("change", () => useLastYear(e, cb.checked));
  l.append(cb, document.createTextNode(" " + label));
  return l;
}
function lastYearBox(e){
  const box = el("div", "wh-ly");
  box.append(el("b", null, "Last year: " + longDayYear(e.from) + (e.why ? ", " + e.why : "")), el("span", null, lyText(e)));
  if(!wh.lyStash[e.to] && sameDay(dayOf(e.to), e.day)) box.append(el("span", "wh-ly-same", "This day already has last year\u2019s hours."));
  else box.append(lyCheck(e, "Use last year\u2019s hours for this day", "whLyUse"));
  return box;
}
function drawLastYear(){   // last year's changed days that line up with this week and next
  const box = $("#whLy"); if(!box) return;
  box.textContent = "";
  const today = isoDay(new Date()), isos = [];
  for(let n = 0; n < 14; n++) isos.push(isoDay(addDays(wh.weekStart, n)));
  const list = lastYearFor(isos.filter(i => i >= today), wh.history);
  box.append(el("h4", null, "Last year\u2019s changed hours"));
  if(!list.length){ box.append(el("p", "wh-ly-none", "Nothing from last year lines up with this week or next.")); return; }
  for(const e of list){
    const row = el("div", "wh-ly-row"), what = el("div", "wh-ly-what");
    what.append(el("b", null, longDayYear(e.from)), document.createTextNode(e.why ? ", " + e.why : ""), el("small", null, lyText(e)));
    const d = fromIso(e.to), tag = weekdayName(d).slice(0, 3) + ", " + shortDate(e.to);
    row.append(what, !wh.lyStash[e.to] && sameDay(dayOf(e.to), e.day) ? el("span", "wh-ly-same", "Already set for " + tag) : lyCheck(e, "Use for " + tag));
    box.append(row);
  }
}

function drawUsual(){
  const det = $("#whUsual"); if(!det) return;
  const open = det.open; det.textContent = ""; det.open = open;
  const sum = el("summary", null, "Usual hours: " + usualText(wh.usual)); det.append(sum);
  const box = el("div", "wh-usual-body");
  for(const [k, word] of [["office", "Office open"], ["phone", "Phone answered"]]){
    const fs = el("fieldset", "wh-udays"); fs.append(el("legend", null, word));
    for(const d of DAYS){
      const l = el("label", "wh-check"); const cb = el("input"); cb.type = "checkbox"; cb.checked = wh.usual[k].days.includes(d);
      cb.setAttribute("aria-label", word + " on " + d);
      cb.addEventListener("change", () => { const set = new Set(wh.usual[k].days); cb.checked ? set.add(d) : set.delete(d); wh.usual[k].days = DAYS.filter(x => set.has(x)); markDirty(); draw(); });
      l.append(cb, document.createTextNode(" " + d.slice(0, 3))); fs.append(l);
    }
    const t = el("div", "wh-span");
    t.append(timeSelect("whU" + k + "From", wh.usual[k].from, word + " usual start", false, v => { wh.usual[k].from = v; markDirty(); draw(); }), el("span", null, "to"),
             timeSelect("whU" + k + "To", wh.usual[k].to, word + " usual end", false, v => { wh.usual[k].to = v; markDirty(); draw(); }));
    fs.append(t);
    box.append(fs);
  }
  box.append(el("p", "help", "Days you've changed keep their own hours. Save to the window sign to use new usual hours."));
  det.append(box);
}
function usualText(u){
  const part = (x, w) => x.days.length ? w + " " + x.days.map(d => d.slice(0, 3)).join(", ") + " " + spanText(x) : w + " never";
  return part(u.office, "Office") + "; " + part(u.phone, "Phone");
}

function draw(){
  const state = $("#whState"); if(!state) return;
  const iso = weekIsos();
  $("#whRange").textContent = longDay(iso[0]) + " to " + longDay(iso[6]);
  {   // hidden, but keeps its place, so Previous week and Next week stay put (Luke, Dec 27)
    const t = $("#whThis"), here = isoDay(wh.weekStart) === isoDay(mondayOf(new Date()));
    t.classList.toggle("wh-gone", here); t.disabled = here; t.setAttribute("aria-hidden", here ? "true" : "false");
  }
  if(!wh.mcp) state.textContent = "Open the hub inside Claude (the app or claude.ai) to change the sign\u2019s hours. Shown: the usual hours and holidays.";
  else if(!wh.loaded) state.textContent = wh.err ? "Couldn\u2019t read the hours note: " + errText(wh.err, "read the hours note") : "Checking the window sign\u2019s hours note\u2026";
  else state.textContent = wh.savedAt && !isNaN(wh.savedAt) ? "Last saved " + wh.savedAt.toLocaleString("en-US", { weekday:"short", month:"short", day:"numeric", hour:"numeric", minute:"2-digit" }) + "." : "Not saved from the hub yet: the sign uses its own usual hours and the holidays.";
  if(!iso.includes(wh.sel)) wh.sel = iso[0];
  drawTiles(); drawLastYear(); drawEditor(); drawUsual();
  syncButtons();
}

async function load(manual){
  if(!wh.mcp || wh.loading || wh.busy) return;
  if(wh.dirty && !manual) return;            // never drop unsaved edits on a timer
  wh.loading = true; draw();
  const r = await readNotes();
  wh.loading = false;
  if(r.err){ wh.err = r.err; if(manual) setMsg(errText(r.err, "read the hours note"), "bad"); }
  else {
    wh.err = null; wh.loaded = true;
    wh.closure = closureDays(r.closure); wh.closureNote = r.closure && typeof r.closure === "object" ? r.closure : null;
    wh.historyErr = r.historyErr || null; wh.historyFile = r.historyErr ? null : cleanHistory(r.history);
    if(!wh.dirty || manual){ applyNote(r.hours); wh.dirty = false; if(manual) setMsg(""); }
    else wh.history = mergeHistory(wh.historyFile || {}, wh.note ? cleanHistory(wh.note) : {}, wh.usual, isoDay(new Date()));
  }
  draw();
}
async function onSave(){
  for(const iso of Object.keys(wh.days)){ const p = validateDay(wh.days[iso]); if(p){ wh.sel = iso; wh.weekStart = mondayOf(fromIso(iso)); draw(); setMsg(longDay(iso) + ": " + p, "bad"); return; } }
  for(const k of ["office", "phone"]) if(!(wh.usual[k].from < wh.usual[k].to)){ setMsg("Usual hours: the " + k + " end time is before it starts.", "bad"); return; }
  wh.busy = true; setMsg("Saving\u2026"); draw();
  const note = makeNote(wh.usual, wh.days);
  const hist = mergeHistory(wh.historyFile || {}, wh.days, wh.usual, isoDay(new Date()));   // before the note drops old days
  const r = await saveNote(note);
  let hr = { ok:true };
  if(r.ok && !wh.historyErr && JSON.stringify(hist) !== JSON.stringify(wh.historyFile || {})){
    hr = await saveNote(makeHistory(hist), WH.historyNote);
    if(hr.ok) wh.historyFile = hist;
  }
  wh.busy = false;
  if(r.ok){ applyNote(note); wh.dirty = false; draw();
    const extra = wh.historyErr ? " Last year\u2019s hours weren\u2019t updated because the hub couldn\u2019t read that list; press Check again before your next save." : hr.ok ? "" : " Last year\u2019s hours weren\u2019t updated: " + errText(hr.err, "save the last year\u2019s hours list");
    setMsg("Saved. The window sign picks it up " + signBy() + "." + extra, extra ? "warn" : "ok"); }
  else { draw(); setMsg("Not saved. " + errText(r.err, "save the hours note"), "bad"); }
}

/* ---------- start ---------- */
(async () => {
  const panel = document.getElementById("panel-communication");
  if(!panel) return;
  applyNote(null);
  wh.weekStart = mondayOf(new Date()); wh.sel = isoDay(new Date());
  const s = section();
  const pick = document.getElementById("cmPick");
  if(pick && pick.parentNode === panel) panel.insertBefore(s, pick); else panel.append(s);
  draw();
  try{ wh.mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null; }catch(e){ wh.mcp = null; }
  draw();
  if(wh.mcp){
    await load(false);
    setInterval(() => { if(!document.hidden) load(false); }, 5 * 60000);
  }
  window.addEventListener("beforeunload", e => { if(wh.dirty){ e.preventDefault(); e.returnValue = ""; } });
})();

window.__hoursTest = { signWeek, anchorOf, nextYearOf, lastYearFor, mergeHistory, cleanHistory, makeHistory, useLastYear, previewOf, fitLines, shortDates, isoDay, fromIso, addDays, mondayOf, clock, spanText, holidays, holidayOn, cleanUsual, usualDay, isChanged, makeNote, validateDay, summary, modeOf, setMode, setDay, applyNote, uriIn, signBy, wh, WH, draw };
}
