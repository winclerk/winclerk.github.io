{
/* ======================================================= Office closure (window sign)
   "Close office" puts a red banner on the Town Hall window sign: "Town Hall office closed today due
   to weather" (or the clerk's short reason), "Notice from the Town Clerk", plus the office phone
   when "Phones answered" is on. It saves a small note, sign-closure.json, in the ClerkHubStatus
   folder of the System Status site (the same folder as the Sync sign note). Each sign reads it
   with its own Winchester Sign app (sign_status.py): every 5 minutes from 7 to 9 AM, and once an
   hour the rest of the time. "Reopen now" saves the note again marked not active, which takes the
   banner down at the sign's next check. A closure also ends by itself after its last day.
   Holidays are not set here: the sign shows all federal holidays by itself. */
const M365 = "Microsoft 365";
const OC = {
  note: "sign-closure.json",
  folderName: "ClerkHubStatus",
  sitePath: "/sites/SystemStatus/",
  folderKey: "winchesterHubStatusFolder",     // the status board's remembered folder (shared)
  phone: "(715) 686-2123",
  maxDays: 31, reasonMax: 34,   // 34 fits beside the holiday icon on the sign (Luke, Dec 23)
  fastFrom: 7, fastUntil: 9,                  // the sign checks every 5 minutes 7-9 AM, hourly otherwise
};
const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const oc = { mcp:null, note:null, loaded:false, loading:false, err:null, busy:false, editing:false };

/* ---------- pure helpers (also used by the tests) ---------- */
function pad(n){ return String(n).padStart(2, "0"); }
function isoDay(d){ return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
function fromIso(s){ const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || "")); if(!m) return null; const d = new Date(+m[1], +m[2] - 1, +m[3]); return isoDay(d) === s ? d : null; }
function daysBetween(first, last){
  const a = fromIso(first), b = fromIso(last); if(!a || !b || b < a) return [];
  const out = []; for(let d = new Date(a); d <= b && out.length <= OC.maxDays; d.setDate(d.getDate() + 1)) out.push(isoDay(d));
  return out;
}
function cleanReason(s){ return String(s || "").replace(/\s+/g, " ").trim().slice(0, OC.reasonMax); }
function bannerLines(type, reason, phones){
  const r = cleanReason(reason);
  const main = type === "other" ? "Town Hall office closed today" + (r ? ": " + r : "") : "Town Hall office closed today due to weather";
  return { main, sub: "Notice from the Town Clerk" + (phones ? " \u00b7 Phones answered: " + OC.phone : "") };
}
/* the closure that still matters (active, with a day today or later), or null */
function current(note, now){
  if(!note || note.active !== true || !Array.isArray(note.dates)) return null;
  const today = isoDay(now || new Date());
  const days = note.dates.map(String).filter(d => fromIso(d)).sort();
  if(!days.length || days[days.length - 1] < today) return null;
  return { type: note.type === "other" ? "other" : "weather", reason: cleanReason(note.reason), days, phones: note.phones_answered === true };
}
function shortDay(s){ const d = fromIso(s); return d ? d.toLocaleDateString("en-US", { weekday:"short", month:"short", day:"numeric" }) : s; }
function rangeText(days){ return days.length === 1 ? shortDay(days[0]) : shortDay(days[0]) + " \u2013 " + shortDay(days[days.length - 1]); }
/* when the sign will have picked up a change saved at `now` */
function signBy(now){
  const n = new Date(now || Date.now()), h = n.getHours();
  if(h >= OC.fastFrom && h < OC.fastUntil) return "within about 5 minutes";
  const t = new Date(n); t.setMinutes(5, 0, 0); if(t <= n) t.setHours(t.getHours() + 1);
  return "by about " + t.toLocaleTimeString("en-US", { hour:"numeric", minute:"2-digit" });
}
function validate(f, now){
  const today = isoDay(now || new Date());
  if(!fromIso(f.first)) return "Pick the first day of the closure.";
  if(!fromIso(f.last)) return "Pick the last day of the closure.";
  if(f.last < f.first) return "The last day is before the first day.";
  if(f.last < today) return "Those days have already passed.";
  if(daysBetween(f.first, f.last).length > OC.maxDays) return "A closure can be up to " + OC.maxDays + " days. Set a shorter one and extend it later.";
  if(f.type === "other" && !cleanReason(f.reason)) return "Type a short reason, or choose Weather.";
  return "";
}
function makeNote(f, now){
  const t = now || new Date();
  return {
    version: 1, kind: "office-closure", from: "Clerk Hub", active: true,
    type: f.type === "other" ? "other" : "weather", reason: f.type === "other" ? cleanReason(f.reason) : "",
    dates: daysBetween(f.first, f.last), phones_answered: !!f.phones, set: t.toISOString(),
    id: t.getTime().toString(36) + Math.random().toString(36).slice(2, 8),
    _help: "Left by the Clerk Hub's Close office control. Each window sign shows a red 'Town Hall office closed today' banner on these dates. Reopen now in the hub marks it not active. Safe to leave here."
  };
}
function reopenNote(prev, now){
  const t = now || new Date();
  return Object.assign({}, prev || {}, { version: 1, kind: "office-closure", from: "Clerk Hub", active: false, cleared: t.toISOString(),
    _help: "Left by the Clerk Hub. Not active: the window signs show no closure. The next Close office replaces it." });
}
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
function noteUri(listingText){
  const m = new RegExp("^" + OC.note.replace(/[.]/g, "\\.") + " \\(file, [\\d,]+ bytes\\) (file:\\/\\/\\/[A-Za-z0-9!_-]+\\/[A-Za-z0-9]+)\\s*$", "m").exec(String(listingText || ""));
  return m ? m[1] : null;
}
function errText(code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through Microsoft 365. Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect Microsoft 365 in claude.ai Settings \u2192 Connectors, then try again.";
  if(code === "server_not_connected") return "Microsoft 365 isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "missing") return "The ClerkHubStatus folder wasn't found in the System Status site.";
  return "Microsoft 365 didn't answer (" + (code || "error") + "). Try again in a minute.";
}

/* ---------- SharePoint ---------- */
async function call(tool, input){
  try{ return { result: await oc.mcp.callTool(M365, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function cachedFolder(){ try{ const v = localStorage.getItem(OC.folderKey); return v && /^file:\/\/\/[A-Za-z0-9!_-]+\/[A-Za-z0-9]+$/.test(v) ? v : null; }catch(e){ return null; } }
async function folder(fresh){
  let f = fresh ? null : cachedFolder();
  if(f) return { uri:f };
  const r = await call("sharepoint_folder_search", { name: OC.folderName, limit: 10 });
  if(r.err) return { err:r.err };
  // the answer is JSON (a list, or { results:[...] }), as an object or as text
  let list = [];
  const p = r.result && r.result.payload;
  if(Array.isArray(p)) list = p; else if(p && Array.isArray(p.results)) list = p.results;
  if(!list.length){ try{ const j = JSON.parse(textsOf(r.result)); list = Array.isArray(j) ? j : (j && Array.isArray(j.results) ? j.results : []); }catch(e){} }
  const hit = list.find(o => o && o.uri && String(o.name || "").toLowerCase() === OC.folderName.toLowerCase() && String(o.webUrl || "").includes(OC.sitePath));
  if(!hit) return { err:"missing" };
  try{ localStorage.setItem(OC.folderKey, hit.uri); }catch(e){}
  return { uri:hit.uri };
}
async function readNote(){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const r = await call("read_resource", { uri:f.uri });
    if(r.err){ if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(OC.folderKey); }catch(e){} continue; } return { err:r.err }; }
    const uri = noteUri(textsOf(r.result));
    if(!uri) return { note:null, folder:f.uri };
    const n = await call("read_resource", { uri });
    if(n.err) return { err:n.err };
    return { note: jsonOf(n.result), folder:f.uri };
  }
  return { err:"error" };
}
async function saveNote(note){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const m = /^file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Za-z0-9]+)$/.exec(f.uri);
    if(!m){ try{ localStorage.removeItem(OC.folderKey); }catch(e){} continue; }
    const r = await call("sharepoint_upload_file", { driveId:m[1], parentItemId:m[2], filename:OC.note, conflictBehavior:"replace", content: JSON.stringify(note, null, 1) });
    if(!r.err) return { ok:true };
    if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(OC.folderKey); }catch(e){} continue; }
    return { err:r.err };
  }
  return { err:"error" };
}

/* ---------- page ---------- */
function section(){
  const s = el("section", "oc-section"); s.id = "officeClosure"; s.setAttribute("aria-labelledby", "ocHeading");
  const h = el("h2", null, "Office closure on the window sign"); h.id = "ocHeading"; s.append(h);
  const card = el("div", "oc-card");
  const now = el("p", "oc-now"); now.id = "ocNow"; now.setAttribute("aria-live", "polite"); now.textContent = "Checking the window sign\u2019s closure note\u2026";
  const tools = el("div", "oc-tools"); tools.id = "ocTools";
  const msg = el("p", "msg"); msg.id = "ocMsg"; msg.setAttribute("role", "status");
  card.append(now, tools, formEl(), msg);
  s.append(card);
  s.append(el("p", "help", "Shows a red \u201cTown Hall office closed today\u201d banner on the window sign on the days you pick. The sign checks for it every 5 minutes from 7 to 9 AM, and once an hour the rest of the time. Reopen now takes it down at the next check, and it ends by itself after the last day. Federal holidays show on the sign by themselves (gold banner); you don\u2019t need to set them here."));
  return s;
}
function formEl(){
  const f = el("form", "oc-form"); f.id = "ocForm"; f.hidden = true; f.noValidate = true;
  const type = el("fieldset", "oc-type"); type.append(el("legend", null, "Why is the office closed?"));
  for(const [v, label] of [["weather", "Weather"], ["other", "Other reason"]]){
    const l = el("label"); const r = el("input"); r.type = "radio"; r.name = "ocType"; r.value = v; if(v === "weather") r.checked = true;
    l.append(r, document.createTextNode(" " + label)); type.append(l);
  }
  const reason = el("label", "field oc-reason"); reason.hidden = true; reason.append(el("span", null, "Short reason (shown on the sign)"));
  const ri = el("input"); ri.type = "text"; ri.id = "ocReason"; ri.maxLength = OC.reasonMax; ri.autocomplete = "off"; ri.placeholder = "e.g. staff training"; ri.setAttribute("aria-describedby", "ocReasonCount");
  const rc = el("span", "oc-count"); rc.id = "ocReasonCount"; rc.setAttribute("aria-live", "polite"); reason.append(ri, rc);
  const dates = el("div", "oc-dates");
  for(const [id, label] of [["ocFirst", "First day closed"], ["ocLast", "Last day closed"]]){
    const l = el("label", "field"); l.append(el("span", null, label)); const i = el("input"); i.type = "date"; i.id = id; i.required = true; l.append(i); dates.append(l);
  }
  const ph = el("label", "oc-check"); const pc = el("input"); pc.type = "checkbox"; pc.id = "ocPhones";
  ph.append(pc, document.createTextNode(" Phones answered (adds \u201cPhones answered: " + OC.phone + "\u201d to the sign)"));
  const prev = el("div", "oc-preview"); prev.id = "ocPreview"; prev.setAttribute("aria-label", "How it will look on the sign");
  const acts = el("div", "oc-actions");
  const save = el("button", null, "Save to the window sign"); save.type = "submit"; save.id = "ocSave";
  const cancel = el("button", "ghost", "Cancel"); cancel.type = "button"; cancel.id = "ocCancel";
  acts.append(save, cancel);
  f.append(type, reason, dates, ph, el("p", "oc-preview-label", "On the sign:"), prev, acts);
  f.addEventListener("input", preview); f.addEventListener("change", preview);
  f.addEventListener("submit", e => { e.preventDefault(); onSave(); });
  cancel.addEventListener("click", () => { oc.editing = false; draw(); const b = $("#ocClose") || $("#ocChange"); if(b) b.focus(); });
  return f;
}
function formValues(){
  const t = $("input[name=ocType]:checked");
  return { type: t ? t.value : "weather", reason: $("#ocReason").value, first: $("#ocFirst").value, last: $("#ocLast").value, phones: $("#ocPhones").checked };
}
function preview(){
  const v = formValues();
  $(".oc-reason").hidden = v.type !== "other";
  const n = v.reason.length, rc = $("#ocReasonCount");
  if(rc){ const left = OC.reasonMax - n; rc.textContent = left + (left === 1 ? " character" : " characters") + " left" + (left <= 0 ? ": that's the most that fits on the sign" : ""); rc.classList.toggle("full", left <= 0); }
  const b = bannerLines(v.type, v.reason, v.phones), p = $("#ocPreview");
  p.textContent = "";
  p.append(el("div", "oc-pv-main", b.main), el("div", "oc-pv-sub", b.sub));
}
function fillForm(c){
  const today = isoDay(new Date());
  const first = c ? (c.days[0] < today ? today : c.days[0]) : today;
  for(const r of document.querySelectorAll("input[name=ocType]")) r.checked = r.value === (c ? c.type : "weather");
  $("#ocReason").value = c ? c.reason : "";
  $("#ocFirst").value = first; $("#ocFirst").min = today;
  $("#ocLast").value = c ? c.days[c.days.length - 1] : first; $("#ocLast").min = today;
  $("#ocPhones").checked = c ? c.phones : false;
  preview();
}
function setMsg(text, cls){ const m = $("#ocMsg"); m.className = "msg" + (cls ? " " + cls : ""); m.textContent = text || ""; }
function draw(){
  const now = $("#ocNow"), tools = $("#ocTools"), form = $("#ocForm");
  if(!now) return;
  tools.textContent = "";
  const c = current(oc.note);
  if(!oc.mcp){ now.textContent = "Open the hub inside Claude (the app or claude.ai) to set an office closure."; form.hidden = true; return; }
  if(!oc.loaded){ now.textContent = oc.err ? "Couldn\u2019t read the closure note: " + errText(oc.err, "read the closure note") : "Checking the window sign\u2019s closure note\u2026"; }
  else if(c){
    const b = bannerLines(c.type, c.reason, c.phones);
    now.textContent = "";
    now.append(el("strong", null, "Closed " + rangeText(c.days)), document.createTextNode(" \u2014 the sign shows: \u201c" + b.main + "\u201d / \u201c" + b.sub + "\u201d"));
  } else now.textContent = "No closure set. The window sign shows the office as usual (holidays show by themselves).";
  form.hidden = !oc.editing;
  if(!oc.editing){
    if(c){
      const ch = el("button", "ghost", "Change"); ch.type = "button"; ch.id = "ocChange";
      ch.addEventListener("click", () => { oc.editing = true; setMsg(""); fillForm(current(oc.note)); draw(); $("#ocFirst").focus(); });
      const ro = el("button", null, "Reopen now"); ro.type = "button"; ro.id = "ocReopen";
      ro.addEventListener("click", onReopen);
      tools.append(ro, ch);
    } else {
      const cl = el("button", null, "Close office"); cl.type = "button"; cl.id = "ocClose";
      cl.addEventListener("click", () => { oc.editing = true; setMsg(""); fillForm(null); draw(); const r = $("input[name=ocType]:checked"); if(r) r.focus(); });
      tools.append(cl);
    }
    const rf = el("button", "ghost", "Check again"); rf.type = "button"; rf.id = "ocRefresh";
    rf.addEventListener("click", () => load(true));
    tools.append(rf);
  }
  for(const b of tools.querySelectorAll("button")) b.disabled = oc.busy || oc.loading || (!oc.loaded && b.id !== "ocRefresh");
  const s = $("#ocSave"); if(s) s.disabled = oc.busy;
}
async function load(manual){
  if(!oc.mcp || oc.loading || oc.busy) return;
  oc.loading = true; draw();
  const r = await readNote();
  oc.loading = false;
  if(r.err){ oc.err = r.err; if(manual) setMsg(errText(r.err, "read the closure note"), "bad"); }
  else { oc.err = null; oc.note = r.note; oc.loaded = true; if(manual) setMsg(""); }
  draw();
}
async function onSave(){
  const v = formValues(), problem = validate(v);
  if(problem){ setMsg(problem, "bad"); return; }
  oc.busy = true; setMsg("Saving\u2026"); draw();
  const note = makeNote(v);
  const r = await saveNote(note);
  oc.busy = false;
  if(r.ok){
    oc.note = note; oc.loaded = true; oc.editing = false; draw();
    setMsg("Saved. The window sign shows it on " + rangeText(note.dates) + " (" + signBy() + " if one of those days is today).", "ok");
    const b = $("#ocChange"); if(b) b.focus();
  } else { draw(); setMsg("Not saved. " + errText(r.err, "save the closure note"), "bad"); }
}
async function onReopen(){
  if(oc.busy) return;
  const tools = $("#ocTools");
  if(!tools.querySelector(".go")){
    // ask once: a quick confirm, like Sync sign
    const yes = el("button", "go", "Yes, reopen"); yes.type = "button"; yes.id = "ocYes";
    const no = el("button", "ghost", "Keep closed"); no.type = "button"; no.id = "ocNo";
    tools.textContent = ""; tools.append(el("span", "oc-ask", "Take the closure off the window sign?"), yes, no);
    no.addEventListener("click", () => { draw(); const b = $("#ocReopen"); if(b) b.focus(); });
    yes.addEventListener("click", async () => {
      oc.busy = true; setMsg("Saving\u2026"); draw();
      const note = reopenNote(oc.note);
      const r = await saveNote(note);
      oc.busy = false;
      if(r.ok){ oc.note = note; draw(); setMsg("Reopened. The banner comes off the window sign " + signBy() + ".", "ok"); const b = $("#ocClose"); if(b) b.focus(); }
      else { draw(); setMsg("Not saved. " + errText(r.err, "save the closure note"), "bad"); }
    });
    yes.focus();
  }
}

/* ---------- start ---------- */
(async () => {
  const status = document.getElementById("status");
  const s = section();
  if(status && status.parentNode) status.parentNode.insertBefore(s, status); else { const w = $("main .wrap"); if(w) w.append(s); }
  draw();
  try{ oc.mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null; }catch(e){ oc.mcp = null; }
  draw();
  if(oc.mcp){
    await load(false);
    setInterval(() => { if(!document.hidden && !oc.editing) load(false); }, 5 * 60000);
  }
})();

window.__ocTest = { isoDay, fromIso, daysBetween, cleanReason, bannerLines, current, rangeText, signBy, validate, makeNote, reopenNote, noteUri, jsonOf, oc, OC };
}
