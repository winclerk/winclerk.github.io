{
/* ======================================================= Website notices (winchesterwi.com)
   On/off notices for the website, starting with the Transfer Station page (Luke, Dec 25 2026):
   "Bulk Dumpster closed for the season". Ticking the box saves a small note, website-notices.json, in
   the ClerkHubStatus folder of the System Status site (next to the window sign's notes), then starts
   Make's Portal sync scenario. GitHub's "Website hours" job (public_hours.py) publishes it as
   public/website-notices.json, and transfer-box.js on the Transfer Station page shows the Bulk Dumpster
   notice on the left with the electronics banner on the right. Unticked, the electronics banner fills
   the row. The words themselves are in the page's Beaver Builder module. No Claude, no credits. */
const WN = {
  note: "website-notices.json",
  folderName: "ClerkHubStatus",
  sitePath: "/sites/SystemStatus/",
  folderKey: "winchesterHubStatusFolder",     // the status board's remembered folder (shared with closure.js)
  makeScenario: 6840394,                      // Make: Portal sync (starts GitHub right away)
};
const M365 = "Microsoft 365", MAKE = "Make";
const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const wn = { mcp:null, note:null, loaded:false, loading:false, err:null, busy:false };

/* ---------- pure helpers (also used by the tests) ---------- */
function isOn(note){ return !!(note && note.kind === "website-notices" && note.bulk_dumpster_closed === true); }
function makeNote(prev, on, now){
  const t = now || new Date();
  const base = prev && prev.kind === "website-notices" ? prev : {};
  return Object.assign({}, base, { version: 1, kind: "website-notices", from: "Clerk Hub", bulk_dumpster_closed: !!on, changed: t.toISOString(),
    _help: "Left by the Clerk Hub's Website notices box. bulk_dumpster_closed true shows the Bulk Dumpster notice on the Transfer Station page of winchesterwi.com (public_hours.py publishes it). Safe to leave here." });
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
function splitJSON(text){   // every JSON value in a text, as the status board reads them (index.html)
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
  const m = new RegExp("^" + WN.note.replace(/[.]/g, "\\.") + " \\(file, [\\d,]+ bytes\\) (file:\\/\\/\\/[A-Za-z0-9!_-]+\\/[A-Za-z0-9]+)\\s*$", "m").exec(String(listingText || ""));
  return m ? m[1] : null;
}
function errText(code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect Microsoft 365 in claude.ai Settings \u2192 Connectors, then try again.";
  if(code === "server_not_connected") return "Microsoft 365 isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  if(code === "missing") return "The ClerkHubStatus folder wasn't found in the System Status site.";
  return "Microsoft 365 didn't answer (" + (code || "error") + "). Try again in a minute.";
}

/* ---------- SharePoint and Make ---------- */
async function call(server, tool, input){
  try{ return { result: await wn.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function cachedFolder(){ try{ const v = localStorage.getItem(WN.folderKey); return v && /^file:\/\/\/[A-Za-z0-9!_-]+\/[A-Za-z0-9]+$/.test(v) ? v : null; }catch(e){ return null; } }
async function folder(fresh){
  let f = fresh ? null : cachedFolder();
  if(f) return { uri:f };
  const r = await call(M365, "sharepoint_folder_search", { name: WN.folderName, limit: 10 });
  if(r.err) return { err:r.err };
  const list = objectsOf(r.result);   // one JSON object per folder, often back to back in one text block
  const hit = list.find(o => o && o.uri && String(o.name || "").toLowerCase() === WN.folderName.toLowerCase() && String(o.webUrl || "").includes(WN.sitePath));
  if(!hit) return { err:"missing" };
  try{ localStorage.setItem(WN.folderKey, hit.uri); }catch(e){}
  return { uri:hit.uri };
}
async function readNote(){
  for(let attempt = 0; attempt < 2; attempt++){
    const f = await folder(attempt > 0);
    if(f.err) return { err:f.err };
    const r = await call(M365, "read_resource", { uri:f.uri });
    if(r.err){ if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(WN.folderKey); }catch(e){} continue; } return { err:r.err }; }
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
    if(!m){ try{ localStorage.removeItem(WN.folderKey); }catch(e){} continue; }
    const r = await call(M365, "sharepoint_upload_file", { driveId:m[1], parentItemId:m[2], filename:WN.note, conflictBehavior:"replace", content: JSON.stringify(note, null, 1) });
    if(!r.err) return { ok:true };
    if(r.err === "tool_error" && attempt === 0){ try{ localStorage.removeItem(WN.folderKey); }catch(e){} continue; }
    return { err:r.err };
  }
  return { err:"error" };
}

/* ---------- page ---------- */
function section(){
  const s = el("section", "wn-section"); s.id = "webNotices"; s.setAttribute("aria-labelledby", "wnHeading");
  const h = el("h2", null, "Website notices"); h.id = "wnHeading"; s.append(h);
  const card = el("div", "wn-card");
  card.append(el("h3", "wn-sub", "Transfer Station page"));
  const lab = el("label", "wn-check");
  const box = el("input"); box.type = "checkbox"; box.id = "wnBulk"; box.setAttribute("aria-describedby", "wnNow");
  lab.append(box, el("span", null, "Bulk Dumpster closed for the season"));
  const now = el("p", "wn-now"); now.id = "wnNow"; now.setAttribute("aria-live", "polite");
  const pv = el("div", "wn-pv"); pv.id = "wnPv"; pv.setAttribute("aria-label", "How it looks on the Transfer Station page");
  const msg = el("p", "msg"); msg.id = "wnMsg"; msg.setAttribute("role", "status");
  const tools = el("div", "wn-tools");
  const rf = el("button", "ghost", "Check again"); rf.type = "button"; rf.id = "wnRefresh"; rf.addEventListener("click", () => load(true));
  tools.append(rf);
  card.append(lab, now, el("p", "wn-pv-label", "On the Transfer Station page:"), pv, msg, tools);
  s.append(card);
  s.append(el("p", "help", "Ticked, the Bulk Dumpster notice shows on the left of the Transfer Station banner and the electronics recycling banner shrinks to half, on the right. Unticked, the electronics banner fills the row. The website picks up a change within a few minutes. To change the words, edit the banner module on the Transfer Station page in Beaver Builder."));
  box.addEventListener("change", () => onToggle(box.checked));
  return s;
}
function block(cls, k, t, p){ const b = el("div", "wn-blk " + cls); b.append(el("span", "wn-k", k), el("span", "wn-t", t)); if(p) b.append(el("span", "wn-p", p)); return b; }
function setMsg(text, cls){ const m = $("#wnMsg"); if(!m) return; m.className = "msg" + (cls ? " " + cls : ""); m.textContent = text || ""; }
function draw(){
  const box = $("#wnBulk"), now = $("#wnNow"), pv = $("#wnPv"), rf = $("#wnRefresh");
  if(!box) return;
  const on = isOn(wn.note);
  box.checked = on;
  box.disabled = !wn.mcp || !wn.loaded || wn.busy || wn.loading;
  rf.disabled = !wn.mcp || wn.busy || wn.loading;
  if(!wn.mcp) now.textContent = "Open the hub inside Claude (the app or claude.ai) to change website notices.";
  else if(!wn.loaded) now.textContent = wn.err ? "Couldn\u2019t read the website notices: " + errText(wn.err, "read the website notices through Microsoft 365") : "Checking the website notices\u2026";
  else now.textContent = on ? "On: the Transfer Station page shows the Bulk Dumpster notice." : "Off: the Transfer Station page shows only the electronics recycling banner.";
  pv.textContent = ""; pv.classList.toggle("wn-two", on);
  if(on) pv.append(block("wn-bulk", "Bulk Dumpster", "Closed for the season", "It\u2019s expected to reopen this spring, after the snow is gone."));
  pv.append(block("wn-elec", "Transfer Station", "Now accepting electronics for free recycling", "Lithium-ion batteries are not accepted."));
}
async function load(manual){
  if(!wn.mcp || wn.loading || wn.busy) return;
  wn.loading = true; draw();
  const r = await readNote();
  wn.loading = false;
  if(r.err){ wn.err = r.err; if(manual) setMsg(errText(r.err, "read the website notices through Microsoft 365"), "bad"); }
  else { wn.err = null; wn.note = r.note; wn.loaded = true; if(manual) setMsg(""); }
  draw();
}
async function onToggle(on){
  if(wn.busy || !wn.loaded) return;
  wn.busy = true; setMsg("Saving\u2026"); draw(); $("#wnBulk").checked = on;
  const note = makeNote(wn.note, on);
  const r = await saveNote(note);
  if(!r.ok){ wn.busy = false; draw(); setMsg("Not saved, nothing changed. " + errText(r.err, "save the website notices through Microsoft 365"), "bad"); $("#wnBulk").focus(); return; }
  wn.note = note;
  const run = await call(MAKE, "scenario_run", { scenarioId:WN.makeScenario });
  wn.busy = false; draw(); $("#wnBulk").focus();
  const what = on ? "The Bulk Dumpster notice goes up" : "The Bulk Dumpster notice comes down";
  if(run.err) setMsg("Saved. " + what + " on the website at GitHub\u2019s next hourly run (the quick start didn\u2019t go: " + errText(run.err, "start Make's Portal sync") + ")", "warn");
  else setMsg("Saved. " + what + " on the website in a few minutes.", "ok");
}

/* ---------- start ---------- */
(async () => {
  const panel = document.getElementById("panel-communication");
  if(!panel) return;
  const s = section();
  const pick = document.getElementById("cmPick");
  if(pick && pick.parentNode === panel) panel.insertBefore(s, pick); else panel.append(s);
  draw();
  try{ wn.mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null; }catch(e){ wn.mcp = null; }
  draw();
  if(wn.mcp){
    await load(false);
    setInterval(() => { if(!document.hidden && !wn.busy) load(false); }, 5 * 60000);
  }
})();

window.__wnTest = { isOn, makeNote, noteUri, jsonOf, objectsOf, wn, WN };
}
