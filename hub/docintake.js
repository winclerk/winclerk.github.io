/* ======================================================= Documents (scan intake), Dec 23, 2026
   The scans and files in WINCHESTER-TOWN-RECORDS/INBOUND-SCANS, each with a suggested town-format name
   (Document-Type_Description_YYYYMMDD) and folder. Change anything, then File it: nothing is renamed or
   moved until you press it. GitHub (doc_intake.py) reads the scans every 30 minutes on weekdays and does
   the renaming and moving after you approve; every move can be undone from Recently filed.
   Reads and notes go through the Microsoft 365 connector; pressing File it also asks Make's "Portal sync"
   scenario to start the GitHub run right away. No Claude credits.
   Files it reads (the Clerk's OneDrive, WINCHESTER-TOWN-RECORDS/INBOUND-SCANS-REVIEW):
     queue.json (suggestions), folders.json (folder list), filed-log.json (for Undo).
   Your edits are kept in this browser until the file is filed. */
{
const DI = {
  drive: "b!YAjJjIc0SE-7PCcqseOTjpjQ5Pzj7uZKkgG1Ui9h0JVBx-d617TTQIjTVzaC513t",   // the Clerk's OneDrive
  rootId: "01TW4WT7KXUUXHWIJWTRCYZMDZQ3WDZMP7",                                  // WINCHESTER-TOWN-RECORDS
  inboxId: "01TW4WT7KODTVU4X5F55GIJESHY7LLPRGK",                                 // INBOUND-SCANS
  review: "INBOUND-SCANS-REVIEW",
  runsUrl: "https://github.com/winclerk/winclerk.github.io/actions/workflows/doc_intake.yml",
  makeScenario: 6840394,
  uploadMax: 3145728,          // 3 MB (Luke, Dec 28 2026); the connector takes 1 MB, so bigger files go up in pieces
  slowMs: 120000, fastMs: 20000, forgetMs: 30 * 60000,
  showFiled: 15
};
const DI_SERVER = "Microsoft 365", DI_MAKE = "Make";
const EDIT_KEY = "wchDocEdits", PEND_KEY = "wchDocPending", VIEWK = "wchDocView";
const FLAG_WORDS = {
  "no-date": "No date found on it, so it uses the day it was scanned.",
  "date-from-scanner": "The date comes from the scanner's file name, not the page.",
  "no-description": "Type a short description (a name, vendor or subject).",
  "no-number": "No document number found; add it if it has one.",
  "no-type": "Couldn't tell what kind of document this is. Pick a type.",
  "no-text": "No readable text (blank page, photo or handwriting). Open it to check.",
  "folder-partly": "The usual folder isn't there, so it's set to the nearest one. Pick a folder.",
  "maybe-copy": "Looks like a copy of another scan in this list (same size and name)."
};
const $d = (s, el=document) => el.querySelector(s);
function mk(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const store = { get(k, d){ try{ const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; }catch(e){ return d; } },
                set(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} } };
const di = { mcp:null, queue:null, tree:null, filed:[], err:null, loading:false, loadedAt:0, msg:null, open:{}, busy:false,
             edits:store.get(EDIT_KEY, {}), pending:store.get(PEND_KEY, {}), view:store.get(VIEWK, "check"), reviewId:null,
             processedId:null, files:{}, timer:null, confirmAll:false, stay:{} };

/* ---------- names (same rules as doc_intake.py) ---------- */
const KEEP_UPPER = new Set(["LLC","WTLC","NEMSD","EMS","ROW","BOR","PC","WI","DNR","DOR","WEC","ETF","IRS","USA","ATV","UTV"]);
function slug(text, max=40){
  const words = String(text || "").match(/[A-Za-z0-9]+(?:'[A-Za-z]+)?/g) || [];
  const mixed = /[a-z]/.test(String(text || ""));
  const out = [];
  for(let w of words){
    w = w.replace(/'/g, "");
    if((/^[A-Z]+$/.test(w) && w.length <= 5 && mixed) || KEEP_UPPER.has(w)) out.push(w);
    else if(/^\d+$/.test(w)) out.push(w);
    else out.push(w.charAt(0).toUpperCase() + w.slice(1).toLowerCase());
    if(out.join("-").length > max){ out.pop(); break; }
  }
  return out.join("-");
}
function buildName(pattern, ext, iso, desc, number, draft){
  const [y, m, d] = String(iso || "").split("-");
  let out = String(pattern || "").replace("{YYYYMMDD}", y + m + d).replace("{YYYYMM}", y + m).replace("{YYYY}", y)
    .replace("{number}", number || "").replace("{description}", desc || "");
  out = out.replace(/-+_/g, "_").replace(/_-+/g, "_").replace(/_{2,}/g, "_").replace(/^[_-]+|[_-]+$/g, "");
  if(draft) out += "_DRAFT";
  out = out.replace(/[^A-Za-z0-9._-]/g, "");
  return out + "." + String(ext || "").toLowerCase().replace(/^\./, "");
}
const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9.-]*(_[A-Za-z0-9][A-Za-z0-9.-]*)*\.[a-z0-9]{2,5}$/;
function folderPaths(tree, pre="", out=[]){
  for(const k of Object.keys(tree || {})){ const p = pre ? pre + "/" + k : k; out.push(p); folderPaths(tree[k], p, out); }
  return out;
}

/* one queue item with the Clerk's edits on top */
function current(it){
  const e = di.edits[it.id] || {};
  const types = (di.queue && di.queue.types) || [];
  const type = e.type != null ? e.type : it.type;
  const t = types.find(x => x.id === type);
  const desc = e.description != null ? e.description : it.description;
  const number = e.number != null ? e.number : it.number;
  const date = e.date || it.date;
  const folder = e.folder != null ? e.folder : it.folder;
  const auto = t ? buildName(t.pattern, it.ext, date, desc, number, !!it.draft && type.startsWith("minutes-")) : "";
  const name = e.name && e.nameTouched ? e.name : auto;
  const problems = [];
  if(!t) problems.push("Pick a type.");
  if(t && t.pattern.includes("{description}") && !desc) problems.push("Add a description.");
  if(!folder) problems.push("Pick a folder.");
  if(name && !NAME_RE.test(name)) problems.push("The name can use letters, numbers, - and _ only.");
  if(name && it.ext && !name.toLowerCase().endsWith("." + it.ext)) problems.push("Keep the ." + it.ext + " ending.");
  return { type, t, desc, number, date, folder, name, problems, edited: !!di.edits[it.id] };
}
function isReady(it){ const c = current(it); return !c.problems.length && (it.status === "ready" || c.edited); }

/* ---------- connector calls ---------- */
async function call(server, tool, input){
  try{ return { result: await di.mcp.callTool(server, tool, input, { cache:false }) }; }
  catch(err){ return { err:(err && err.code) || "error" }; }
}
function errText(server, code, what){
  if(code === "approval_required" || code === "not_in_manifest") return "The hub needs your permission to " + what + " through " + server + ". Allow it when Claude asks, then try again.";
  if(code === "needs_reauth") return "Reconnect " + server + " in claude.ai Settings → Connectors, then try again.";
  if(code === "server_not_connected") return server + " isn't connected in this view. Open the hub in the Claude app or claude.ai.";
  return server + " didn't answer (" + (code || "error") + "). Try again in a minute.";
}
function texts(r){
  const out = [];
  if(r && Array.isArray(r.content)) for(const b of r.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  return out.join("\n");
}
function listing(text){
  const out = [], re = /^(.+?) \((file|folder), [\d,]+ bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], id:m[4] });
  return out;
}
/* a big JSON file (queue.json) comes back in pages: each page but the last ends with a note naming the next
   startPage, and the last page may end with a note that says "last page". Join the pages without the notes. */
async function readJson(id){
  let text = "", page = 1;
  for(let n = 0; n < 12; n++){
    const input = { uri:"file:///" + DI.drive + "/" + id }; if(page > 1) input.startPage = page;
    const r = await call(DI_SERVER, "read_resource", input);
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

/* ---------- loading ---------- */
async function load(){
  if(!di.mcp || di.loading) return;
  di.loading = true; render();
  try{
    const root = await call(DI_SERVER, "read_resource", { uri:"file:///" + DI.drive + "/" + DI.rootId });
    if(root.err){ di.err = root.err; return; }
    const rv = listing(texts(root.result)).find(f => f.kind === "folder" && f.name === DI.review);
    if(!rv){ di.err = "no-review"; return; }
    di.reviewId = rv.id;
    const ls = await call(DI_SERVER, "read_resource", { uri:"file:///" + DI.drive + "/" + rv.id });
    if(ls.err){ di.err = ls.err; return; }
    const files = listing(texts(ls.result));
    di.files = {}; for(const f of files) di.files[f.name] = f;
    const pr = files.find(f => f.kind === "folder" && f.name === "Processed"); di.processedId = pr ? pr.id : null;
    const [q, fo, fl] = await Promise.all([
      di.files["queue.json"] ? readJson(di.files["queue.json"].id) : Promise.resolve({ err:"no-queue" }),
      di.files["folders.json"] && (!di.tree || Date.now() - di.loadedAt > 3600000) ? readJson(di.files["folders.json"].id) : Promise.resolve({ skip:true }),
      di.files["filed-log.json"] ? readJson(di.files["filed-log.json"].id) : Promise.resolve({ value:[] }),
    ]);
    if(q.err){ di.err = q.err === "no-queue" ? "no-queue" : q.err; return; }
    di.queue = q.value || { items:[] };
    if(!fo.skip && !fo.err && fo.value) di.tree = fo.value.tree || {};
    const sl = $d("#diScans"); if(sl && /^https:\/\/[a-z0-9-]+(-my)?\.sharepoint\.com\//.test(di.queue.inbox_url || "")){ sl.href = di.queue.inbox_url; sl.hidden = false; }
    if(!fl.err && Array.isArray(fl.value)) di.filed = fl.value;
    // forget edits for files that are no longer waiting
    const ids = new Set((di.queue.items || []).map(x => x.id));
    for(const id of Object.keys(di.edits)) if(!ids.has(id)) delete di.edits[id];
    store.set(EDIT_KEY, di.edits);
    di.err = null; di.loadedAt = Date.now();
    await settle();
  } finally {
    di.loading = false; render(); schedule(); count();
  }
}
/* a note is done when it shows up in Processed */
async function settle(){
  const names = Object.keys(di.pending); if(!names.length || !di.processedId) return;
  const ls = await call(DI_SERVER, "read_resource", { uri:"file:///" + DI.drive + "/" + di.processedId });
  const files = ls.err ? [] : listing(texts(ls.result));
  for(const name of names){
    const p = di.pending[name], f = files.find(x => x.name === name);
    if(f){
      const got = await readJson(f.id); if(got.err) continue;
      const res = got.value || {}, items = Array.isArray(res.items) ? res.items : [];
      const bad = items.filter(x => !/^done/.test(String(x.result || "")));
      const verb = { file:"filed", skip:"left in scans", unskip:"brought back", undo:"moved back to INBOUND-SCANS", rescan:"read again" }[p.kind] || "done";
      const ok = items.length - bad.length;
      di.msg = bad.length
        ? { cls:"bad", text:(ok ? ok + " " + verb + ". " : "") + bad.length + " didn't go through: " + String(bad[0].result || res.result || "").replace(/^(refused|failed|skipped): /, "") + "." }
        : { cls:"ok", text:(p.n === 1 ? "1 document" : p.n + " documents") + " " + verb + "." };
      delete di.pending[name];
    } else if(Date.now() - p.at > DI.forgetMs) delete di.pending[name];
  }
  store.set(PEND_KEY, di.pending);
}
function schedule(){
  clearTimeout(di.timer);
  di.timer = setTimeout(() => { const pn = $d("#panel-docs"); if(!document.hidden && pn && !pn.hidden) load(); else schedule(); },
                        Object.keys(di.pending).length ? DI.fastMs : DI.slowMs);
}
function pendingIds(){ const s = new Set(); for(const p of Object.values(di.pending)) (p.ids || []).forEach(i => s.add(i)); return s; }
function count(){
  const items = (di.queue && di.queue.items) || [], skipped = new Set((di.queue && di.queue.skipped) || []);
  window.wchDocsCount = items.filter(x => !skipped.has(x.id)).length;
  window.dispatchEvent(new CustomEvent("wch-docs-count", { detail:{ n:window.wchDocsCount } }));
}

/* ---------- notes to GitHub ---------- */
async function sendNote(kind, items){
  if(di.busy || !di.reviewId) return;
  di.busy = true; di.msg = null; render();
  const stamp = Date.now(), file = "intake-" + kind + "-" + stamp + ".json";
  const note = { kind, items, from:"Clerk Hub", requested:new Date(stamp).toISOString(),
                 _help:"Saved by the Clerk Hub's Documents section. doc_intake.py (GitHub) does this on its next run and files the note in Processed." };
  const up = await call(DI_SERVER, "sharepoint_upload_file", { driveId:DI.drive, parentItemId:di.reviewId, filename:file, conflictBehavior:"fail", content:JSON.stringify(note, null, 1) });
  if(up.err){ di.busy = false; di.msg = { cls:"bad", text:"Nothing changed. " + errText(DI_SERVER, up.err, "save to OneDrive") }; render(); return; }
  di.pending[file] = { at:stamp, kind, n:items.length, ids:items.map(i => i.id) };
  store.set(PEND_KEY, di.pending);
  const run = await call(DI_MAKE, "scenario_run", { scenarioId:DI.makeScenario });
  di.msg = run.err ? { cls:"warn", text:"Saved. GitHub didn't start right away (" + errText(DI_MAKE, run.err, "start the run") + ") The next run, within 30 minutes on weekdays, will do it." }
                   : { cls:"ok", text:"Sent to GitHub. It usually takes 1 to 3 minutes." };
  di.busy = false; di.confirmAll = false; render(); schedule();
}
function fileItems(list){
  const items = list.map(it => { const c = current(it);
    return { id:it.id, name:c.name, folder:c.folder, type:c.type, description:c.desc, sender:it.sender || "" }; });
  sendNote("file", items);
}

/* ---------- upload (files up to 3 MB) ----------
   Over 1 MB a file goes up in pieces (name.p1of3, ...) and doc_intake.py (hub_pieces.py) joins them on its
   next run, before it reads INBOUND-SCANS. Each upload is tried twice. */
function diB64(bytes){ let s = ""; const step = 0x8000; for(let i = 0; i < bytes.length; i += step) s += String.fromCharCode.apply(null, bytes.subarray(i, i + step)); return btoa(s); }
async function diSend(name, part, conflict){
  let up = {};
  for(let t = 0; t < 2; t++){
    up = await call(DI_SERVER, "sharepoint_upload_file", { driveId:DI.drive, parentItemId:DI.inboxId, filename:name, conflictBehavior:conflict, contentBase64:diB64(part), expectedBytes:part.length });
    if(!up.err) break;
  }
  return up;
}
async function upload(files){
  if(!di.mcp || di.busy) return;
  const big = [], ok = [];
  for(const f of files) (f.size > DI.uploadMax ? big : ok).push(f);
  di.busy = true; di.msg = null; render();
  let done = 0, failed = 0;
  for(const f of ok){
    let bytes; try{ bytes = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(new Uint8Array(r.result)); r.onerror = rej; r.readAsArrayBuffer(f); }); }catch(e){ failed++; continue; }
    const name = f.name.replace(/[\\/:*?"<>|#%]/g, "-");
    let up;
    if(bytes.length <= 1000000) up = await diSend(name, bytes, "rename");
    else {
      const n = Math.ceil(bytes.length / 700000);
      for(let i = 0; i < n; i++){ up = await diSend(name + ".p" + (i + 1) + "of" + n, bytes.subarray(i * 700000, (i + 1) * 700000), "replace"); if(up.err) break; }
    }
    if(up.err){ failed++; if(failed === 1) di.msg = { cls:"bad", text:errText(DI_SERVER, up.err, "add files to OneDrive") }; } else done++;
  }
  if(done){ await call(DI_MAKE, "scenario_run", { scenarioId:DI.makeScenario }); }
  const parts = [];
  if(done) parts.push(done + " added to INBOUND-SCANS. They show up here once GitHub reads them, usually in 1 to 3 minutes.");
  if(big.length) parts.push(big.length + (big.length === 1 ? " is" : " are") + " over 3 MB, which the hub can't send. Save " + (big.length === 1 ? "it" : "them") + " into the scans folder instead (Scans folder link above).");
  if(failed && !(di.msg && di.msg.cls === "bad")) parts.push(failed + " couldn't be added.");
  if(parts.length) di.msg = { cls: big.length || failed ? "warn" : "ok", text:parts.join(" ") };
  di.busy = false; render(); schedule();
}

/* ---------- drawing ---------- */
let panel = null;
function lab(text, ctl){ const l = mk("label", "di-f"); l.append(mk("span", "di-l", text), ctl); return l; }
function render(){
  if(!panel) return;
  const st = $d("#diState"); const body = $d("#diBody");
  st.textContent = di.loading ? "Loading…" : di.loadedAt ? "Checked " + new Date(di.loadedAt).toLocaleTimeString([], { hour:"numeric", minute:"2-digit" }) : "";
  body.replaceChildren();
  if(di.msg){ const m = mk("p", "msg " + di.msg.cls, di.msg.text); m.setAttribute("role", "status"); body.append(m); }
  if(!di.mcp){ body.append(mk("p", "help", "Open the hub in the Claude app or claude.ai to see your scans.")); return; }
  if(di.err){
    const t = di.err === "no-review" || di.err === "no-queue"
      ? "The document reader hasn't run yet. It starts once its GitHub pull request is merged, then lists your scans here within 30 minutes."
      : errText(DI_SERVER, di.err, "read OneDrive");
    body.append(mk("p", "help", t)); return;
  }
  if(!di.queue){ body.append(mk("p", "help", "Loading your scans…")); return; }
  const skipped = new Set(di.queue.skipped || []), pend = pendingIds();
  const all = (di.queue.items || []);
  const waiting = all.filter(x => !skipped.has(x.id));
  // a row you have open stays in its list while you edit it, even if your edits make it ready
  const where = x => di.stay[x.id] || (isReady(x) ? "ready" : "check");
  const ready = waiting.filter(x => where(x) === "ready" && !pend.has(x.id));
  const check = waiting.filter(x => where(x) === "check" && !pend.has(x.id));
  const left = all.filter(x => skipped.has(x.id));
  const views = [["ready", "Ready to file", ready], ["check", "Needs a look", check], ["skipped", "Left in scans", left], ["filed", "Recently filed", null]];
  if(!views.some(v => v[0] === di.view)) di.view = "check";

  // summary + upload
  const top = mk("div", "di-top");
  const sum = mk("p", "di-sum");
  sum.textContent = waiting.length ? waiting.length + " waiting: " + ready.length + " ready to file, " + check.length + " need a look"
    + (di.queue.unread ? ". " + di.queue.unread + " more still being read." : ".") : "Nothing waiting in INBOUND-SCANS.";
  const drop = mk("label", "di-drop");
  const inp = mk("input"); inp.type = "file"; inp.multiple = true; inp.className = "di-sr"; inp.setAttribute("aria-label", "Add files to INBOUND-SCANS");
  inp.addEventListener("change", () => { if(inp.files.length) upload([...inp.files]); inp.value = ""; });
  drop.append(inp, mk("span", "", di.busy ? "Working…" : "Drop files here, or choose files (up to 3 MB each)"));
  drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", e => { e.preventDefault(); drop.classList.remove("over"); if(e.dataTransfer.files.length) upload([...e.dataTransfer.files]); });
  top.append(sum, drop);
  body.append(top);

  // view switch
  const sw = mk("div", "di-views"); sw.setAttribute("role", "group"); sw.setAttribute("aria-label", "Show");
  for(const [k, label, list] of views){
    const b = mk("button", "ghost di-view", label + (list ? " (" + list.length + ")" : ""));
    b.type = "button"; b.setAttribute("aria-pressed", String(di.view === k));
    b.addEventListener("click", () => { di.view = k; store.set(VIEWK, k); di.confirmAll = false; di.stay = {}; di.open = {}; render(); });
    sw.append(b);
  }
  body.append(sw);

  if(Object.keys(di.pending).length){ body.append(mk("p", "help", pend.size + " being done on GitHub now…")); }

  if(di.view === "filed"){ body.append(filedList()); return; }
  const list = di.view === "ready" ? ready : di.view === "check" ? check : left;
  if(di.view === "ready" && ready.length){
    const bar = mk("div", "di-bulk");
    if(!di.confirmAll){
      const b = mk("button", "", "File all " + ready.length + " ready"); b.type = "button"; b.disabled = di.busy;
      b.addEventListener("click", () => { di.confirmAll = true; render(); });
      bar.append(b);
    } else {
      bar.append(mk("p", "di-confirm", "File all " + ready.length + " with the names and folders shown? You can undo each one from Recently filed."));
      const y = mk("button", "", "File them"); y.type = "button"; y.disabled = di.busy; y.addEventListener("click", () => fileItems(ready));
      const n = mk("button", "ghost", "Cancel"); n.type = "button"; n.addEventListener("click", () => { di.confirmAll = false; render(); });
      bar.append(y, n);
    }
    body.append(bar);
  }
  if(!list.length){
    body.append(mk("p", "help", { ready:"Nothing is ready yet. Files move here once they have a type, a description and a folder, or once you edit them.",
      check:"Nothing needs a look.", skipped:"No files are being left in INBOUND-SCANS." }[di.view]));
    return;
  }
  const ul = mk("ul", "di-list");
  for(const it of list) ul.append(row(it, di.view === "skipped"));
  body.append(ul);
}

function row(it, isSkipped){
  const c = current(it), open = !!di.open[it.id];
  const li = mk("li", "di-row" + (open ? " open" : ""));
  const head = mk("button", "di-head ghost"); head.type = "button"; head.setAttribute("aria-expanded", String(open)); head.dataset.id = it.id;
  const nm = mk("span", "di-name", c.name || "(no name yet)");
  const meta = mk("span", "di-meta", (c.t ? c.t.name : "Type not known") + " · " + (c.folder ? c.folder.replace(/\//g, " › ") : "No folder") + " · was " + it.name);
  head.append(nm, meta);
  head.addEventListener("click", () => {
    di.open[it.id] = !open;
    if(open) delete di.stay[it.id]; else if(di.view === "ready" || di.view === "check") di.stay[it.id] = di.view;
    render();
    const h = document.querySelector("#diBody [data-id=\"" + it.id + "\"]"); if(h) h.focus({ preventScroll:true });
  });
  li.append(head);
  if(!open){
    const acts = mk("div", "di-acts");
    if(!isSkipped){
      const f = mk("button", "", "File it"); f.type = "button"; f.disabled = di.busy || c.problems.length > 0;
      f.title = c.problems.join(" "); f.addEventListener("click", () => fileItems([it]));
      acts.append(f);
    }
    if(it.webUrl){ const a = mk("a", "openrun", "Open ↗"); a.href = it.webUrl; a.target = "_blank"; a.rel = "noopener"; acts.append(a); }
    li.append(acts);
    if(c.problems.length && !isSkipped) li.append(mk("p", "msg warn di-why", c.problems.join(" ")));
    return li;
  }
  // details
  const box = mk("div", "di-box");
  const types = ((di.queue && di.queue.types) || []).slice().sort((a, b) => a.name.localeCompare(b.name));
  const ts = mk("select"); ts.append(new Option("Pick a type", ""));
  for(const t of types) ts.append(new Option(t.name, t.id, false, t.id === c.type));
  ts.addEventListener("change", () => edit(it, { type:ts.value, nameTouched:false }));
  const de = mk("input"); de.type = "text"; de.value = c.desc || ""; de.placeholder = "Vendor, name or subject"; de.maxLength = 60;
  de.addEventListener("change", () => edit(it, { description:slug(de.value), nameTouched:false }));
  const dt = mk("input"); dt.type = "date"; dt.value = c.date || "";
  dt.addEventListener("change", () => { if(dt.value) edit(it, { date:dt.value, nameTouched:false }); });
  const fs = mk("select"); fs.append(new Option("Pick a folder", ""));
  const paths = folderPaths(di.tree).sort((a, b) => a.localeCompare(b));
  if(c.folder && !paths.includes(c.folder)) paths.unshift(c.folder);
  for(const p of paths) fs.append(new Option(p.replace(/\//g, " › "), p, false, p === c.folder));
  fs.addEventListener("change", () => edit(it, { folder:fs.value }));
  const fields = mk("div", "di-fields");
  fields.append(lab("Type", ts), lab("Description", de), lab("Date", dt));
  if(c.t && c.t.pattern.includes("{number}")){
    const no = mk("input"); no.type = "text"; no.value = c.number || ""; no.placeholder = "2026-03 or EL-154"; no.maxLength = 20;
    no.addEventListener("change", () => edit(it, { number:no.value.trim().replace(/[^A-Za-z0-9-]/g, "").toUpperCase(), nameTouched:false }));
    fields.append(lab("Number", no));
  }
  const fl = lab("Folder", fs); fl.classList.add("wide"); fields.append(fl);
  const nmIn = mk("input"); nmIn.type = "text"; nmIn.value = c.name; nmIn.maxLength = 160; nmIn.spellcheck = false;
  nmIn.addEventListener("change", () => edit(it, { name:nmIn.value.trim(), nameTouched:true }));
  const nl = lab("New name", nmIn); nl.classList.add("wide"); fields.append(nl);
  box.append(fields);
  const notes = (it.flags || []).map(f => FLAG_WORDS[f]).filter(Boolean);
  if(it.date_how && it.date_how !== "upload" && !(it.flags || []).includes("no-date")) notes.unshift("Date read from the " + (it.date_how === "labeled" ? "document's date line." : it.date_how === "text" ? "document." : "scanner's file name."));
  if(notes.length){ const ul = mk("ul", "di-notes"); for(const n of notes) ul.append(mk("li", "", n)); box.append(ul); }
  if(it.text){ const p = mk("p", "di-text"); p.append(mk("b", "", "What it says: "), document.createTextNode(it.text.slice(0, 400) + (it.text.length > 400 ? "…" : ""))); box.append(p); }
  if(c.problems.length) box.append(mk("p", "msg warn", c.problems.join(" ")));
  const acts = mk("div", "di-acts");
  if(!isSkipped){
    const f = mk("button", "", "File it"); f.type = "button"; f.disabled = di.busy || c.problems.length > 0;
    f.addEventListener("click", () => fileItems([it])); acts.append(f);
  }
  if(it.webUrl){ const a = mk("a", "openrun", "Open ↗"); a.href = it.webUrl; a.target = "_blank"; a.rel = "noopener"; acts.append(a); }
  const sk = mk("button", "ghost", isSkipped ? "Suggest it again" : "Leave in scans"); sk.type = "button"; sk.disabled = di.busy;
  sk.addEventListener("click", () => sendNote(isSkipped ? "unskip" : "skip", [{ id:it.id }])); acts.append(sk);
  const rs = mk("button", "ghost", "Read it again"); rs.type = "button"; rs.disabled = di.busy;
  rs.addEventListener("click", () => { delete di.edits[it.id]; store.set(EDIT_KEY, di.edits); sendNote("rescan", [{ id:it.id }]); }); acts.append(rs);
  if(c.edited){ const u = mk("button", "ghost", "Undo my changes"); u.type = "button"; u.addEventListener("click", () => { delete di.edits[it.id]; store.set(EDIT_KEY, di.edits); render(); }); acts.append(u); }
  box.append(acts);
  li.append(box);
  return li;
}
function edit(it, change){
  const a = document.activeElement, f = a && a.closest ? a.closest(".di-f") : null, lbl = f ? f.querySelector(".di-l").textContent : null;
  const e = Object.assign({}, di.edits[it.id] || {}, change);
  di.edits[it.id] = e; store.set(EDIT_KEY, di.edits); render();
  // put you back in the field you were in (render draws the row again)
  if(lbl){
    const head = document.querySelector("#diBody [data-id=\"" + it.id + "\"]"), row = head && head.closest(".di-row");
    const again = row && [...row.querySelectorAll(".di-f")].find(x => x.querySelector(".di-l").textContent === lbl);
    if(again) again.querySelector("input,select").focus({ preventScroll:true });
  }
}
function filedList(){
  const wrap = mk("div");
  const recent = di.filed.slice(-DI.showFiled).reverse();
  if(!recent.length){ wrap.append(mk("p", "help", "Nothing filed yet.")); return wrap; }
  const ul = mk("ul", "di-list");
  const pend = pendingIds();
  for(const e of recent){
    const li = mk("li", "di-row");
    const p = mk("p", "di-filed"); p.append(mk("span", "di-name", e.to), mk("span", "di-meta", (e.folder || "").replace(/\//g, " › ") + " · was " + e.from + (e.undone ? " · moved back" : "")));
    li.append(p);
    if(!e.undone){
      const acts = mk("div", "di-acts");
      const u = mk("button", "ghost", pend.has(e.id) ? "Moving back…" : "Undo"); u.type = "button"; u.disabled = di.busy || pend.has(e.id);
      u.addEventListener("click", () => sendNote("undo", [{ id:e.id }]));
      acts.append(u); li.append(acts);
    }
    ul.append(li);
  }
  wrap.append(ul, mk("p", "help", "Undo moves the file back into INBOUND-SCANS under its old name."));
  return wrap;
}

/* ---------- the Documents tab ---------- */
const tabs = $d(".tabs"), wrapEl = $d("main .wrap");
if(tabs && !$d("#panel-docs")){
  const tab = mk("button", "tab", "Documents"); tab.type = "button"; tab.setAttribute("role", "tab"); tab.id = "tab-docs"; tab.dataset.tab = "docs";
  tab.setAttribute("aria-controls", "panel-docs"); tab.setAttribute("aria-selected", "false"); tab.tabIndex = -1;
  tabs.append(tab);
  panel = mk("div", "tabpanel"); panel.id = "panel-docs"; panel.setAttribute("role", "tabpanel"); panel.setAttribute("aria-labelledby", "tab-docs"); panel.tabIndex = -1; panel.hidden = true;
  panel.innerHTML = "<div class=\"lic-head\"><h2>Documents</h2><div class=\"lic-tools\"><span id=\"diState\" aria-live=\"polite\"></span>"
    + "<button class=\"ghost\" id=\"diRefresh\" type=\"button\">Refresh</button>"
    + "<a id=\"diScans\" target=\"_blank\" rel=\"noopener\">Scans folder ↗</a><a id=\"diRuns\" target=\"_blank\" rel=\"noopener\">GitHub runs ↗</a></div></div>"
    + "<p class=\"help\">Scans and files in INBOUND-SCANS, each with a suggested town-format name and folder. Change anything, then press File it. Nothing is renamed or moved until you do, and you can undo it from Recently filed.</p>"
    + "<div id=\"diBody\" aria-live=\"polite\"></div>";
  const panels = document.querySelectorAll(".tabpanel"); const last = panels[panels.length - 1];
  (last && last.parentNode ? last.parentNode : wrapEl).insertBefore(panel, last ? last.nextSibling : null);
  $d("#diScans").hidden = true; $d("#diRuns").href = DI.runsUrl;
  $d("#diRefresh").addEventListener("click", () => { di.msg = null; load(); });
  tab.addEventListener("click", () => { if(typeof selectTab === "function") selectTab("docs"); });
  document.addEventListener("hubtab", e => { if(e.detail === "docs" && di.mcp && Date.now() - di.loadedAt > 30000) load(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden && !panel.hidden && di.mcp && Date.now() - di.loadedAt > 60000) load(); });
  // open on Documents if that's where you were (the tabs were set up before this tab existed, so they opened Home)
  let saved = null; try{ saved = localStorage.getItem("wchHubView"); }catch(e){}
  if(saved === "docs" && typeof selectTab === "function") selectTab("docs");
  render();
  (async () => {
    const mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null;
    di.mcp = mcp; render();
    if(mcp) load();
  })();
}

// exposed for automated tests only
window.__diTest = { slug, buildName, current, isReady, folderPaths, listing, di, DI, render };
}
