/* graphmcp.js: lets the Clerk Hub's own files run outside Claude, for Town staff who sign in with
   their Microsoft 365 account (Luke, Dec 31, 2026: John and Adeline get the same Hub he has).

   Inside Claude, the Hub calls Microsoft 365 through Luke's Claude connector:
       mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///<drive>/<item>" })
   This file answers those same calls straight from Microsoft Graph, with the signed-in person's own
   sign-in, and words each answer the way the connector does, so the Hub's sections read it unchanged:
     - a folder reads as one line per item: "<name> (file|folder, <size> bytes) file:///<drive>/<id>"
     - a workbook reads as "## Sheet: <name> — N rows × M columns (A1:..)" then tab-separated rows
     - a JSON or text file reads as its own text
     - folder search answers one JSON object per folder ({ uri, driveId, id, name, webUrl, ... })
   The person only ever reaches what SharePoint already lets them open.

   Not here (they need Claude, so they stay in Luke's Claude Hub): Claude Code Remote (Run buttons and
   the sync lights' runs), Make (starting GitHub right away; GitHub's own schedule picks notes up instead),
   SharePoint content search and Ask Claude.

   No Claude, no credits. Works in a browser and in Node (tools/test_staff_hub.js). */
(function(root){
"use strict";
const GRAPH = "https://graph.microsoft.com/v1.0";
const M365 = "Microsoft 365";
const PAGE = 200;                       // folder entries per page, like the connector
const TEXT_EXT = /\.(json|txt|csv|tsv|md|xml|html?|log|ya?ml)$/i;
const ID_RE = /^[A-Za-z0-9]{20,48}$/;
const TZ_WINDOWS = "Central Standard Time";   // the Hub's calendar times are Central, like Luke's Outlook
const SEND_TO = ["clerk@winchester.wi.gov"];   // the board page's agenda suggestions go here and nowhere else
/* The Town Board site's "Quorum Notices" list (quorum_notices.py posts each row as a notice). The board page adds
   and cancels rows with the member's own sign-in, the same as adding them in SharePoint (Luke, Jan 2 2027). */
const QUORUM_SITE = "townofwinchester54557.sharepoint.com:/sites/TownBoard:";
const QUORUM_LIST = "Quorum Notices";
const QUORUM_FIELDS = ["Title", "Host", "StartTime", "EndTime", "Place", "Address", "Purpose", "GoodCause", "SignerTitle", "NoticeAction"];
const QUORUM_SHOW = QUORUM_FIELDS.concat(["NoticeStatus", "NoticeFile"]);

function mcpError(code, message){ const e = new Error(message || code); e.code = code; return e; }
function textResult(text, payload){
  const r = { content:[{ type:"text", text:String(text) }], isError:false };
  if(payload !== undefined) r.payload = payload;
  else { try{ r.payload = JSON.parse(text); }catch(e){ r.payload = String(text); } }
  return r;
}
function blocksResult(objs, payload){
  return { content:objs.map(o => ({ type:"text", text:JSON.stringify(o) })), isError:false, payload };
}
function enc(s){ return encodeURIComponent(s); }
function encPath(p){ return String(p).split("/").map(enc).join("/"); }
function utf8ToBase64(s){
  if(typeof Buffer !== "undefined") return Buffer.from(String(s), "utf8").toString("base64");
  const bytes = new TextEncoder().encode(String(s)); let bin = "";
  for(let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
function base64ToBytes(b64){
  const clean = String(b64 || "").replace(/\s+/g, "");
  if(typeof Buffer !== "undefined") return new Uint8Array(Buffer.from(clean, "base64"));
  const bin = atob(clean), out = new Uint8Array(bin.length);
  for(let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/* "file:///<drive>/<item id>", "file:///<drive>/root" or "file:///<drive>/<path/to/file>" (query like ?as=file dropped) */
function parseFileUri(uri){
  const m = /^file:\/\/\/([A-Za-z0-9!_-]+)\/([^?#]*)/.exec(String(uri || ""));
  if(!m) return null;
  const rest = decodeURIComponent(m[2] || "").replace(/^\/+|\/+$/g, "");
  if(!rest || rest === "root") return { drive:m[1], root:true };
  if(ID_RE.test(rest) && !rest.includes("/")) return { drive:m[1], id:rest };
  return { drive:m[1], path:rest };
}
function itemUrl(p){
  const base = GRAPH + "/drives/" + enc(p.drive);
  if(p.root) return base + "/root";
  if(p.id) return base + "/items/" + enc(p.id);
  return base + "/root:/" + encPath(p.path) + ":";
}
/* a "## Sheet" address without the sheet name: "Accommodations!A1:AO12" -> "A1:AO12" */
function bareAddress(a){ return String(a || "").replace(/^.*!/, ""); }

/* parses the connector's date words: ISO dates, "today", "tomorrow", "in 9 months", "in 3 weeks", "in 10 days" */
function parseWhen(s, now){
  const t = String(s || "").trim().toLowerCase(), d = new Date(now);
  if(!t || t === "now") return d;
  if(t === "today"){ d.setHours(0, 0, 0, 0); return d; }
  if(t === "tomorrow"){ d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + 1); return d; }
  if(t === "yesterday"){ d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - 1); return d; }
  const m = /^in (\d{1,3}) (day|week|month|year)s?$/.exec(t);
  if(m){
    const n = +m[1];
    if(m[2] === "day") d.setDate(d.getDate() + n);
    else if(m[2] === "week") d.setDate(d.getDate() + 7 * n);
    else {                                   // months and years keep the day, or the month's last day (Dec 31 + 9 months = Sep 30)
      const day = d.getDate(); d.setDate(1);
      if(m[2] === "month") d.setMonth(d.getMonth() + n); else d.setFullYear(d.getFullYear() + n);
      d.setDate(Math.min(day, new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()));
    }
    return d;
  }
  if(/^\d{4}-\d{2}-\d{2}$/.test(t)){ const [y, mo, da] = t.split("-").map(Number); return new Date(y, mo - 1, da); }
  const p = Date.parse(s);
  if(!isNaN(p)) return new Date(p);
  return null;
}

function createGraphMcp(opts){
  const getToken = opts.getToken;                       // async () => access token
  const fetchFn = opts.fetch || (typeof fetch !== "undefined" ? fetch.bind(root) : null);
  const now = opts.now || (() => Date.now());
  const sleep = opts.sleep || (ms => new Promise(ok => setTimeout(ok, ms)));
  const watches = new Map();
  const onDenied = opts.onDenied || (() => {});      // told about each read SharePoint refused as not shared (403) or not there (404)

  async function graph(method, url, { body, headers, raw, okStatus, once } = {}){
    for(let attempt = 0; attempt < 3; attempt++){
      let token;
      try{ token = await getToken(); }catch(e){ throw mcpError("needs_reauth", "Sign in again"); }
      const h = Object.assign({ Authorization:"Bearer " + token }, headers || {});
      if(body !== undefined && !ArrayBuffer.isView(body) && typeof body !== "string"){ h["Content-Type"] = "application/json"; body = JSON.stringify(body); }
      let res;
      try{ res = await fetchFn(url, { method, headers:h, body }); }
      catch(e){ if(attempt < 2 && !once){ await sleep(800 * (attempt + 1)); continue; } throw mcpError("server_unavailable", "Microsoft 365 didn't answer"); }
      if(res.status === 401) throw mcpError("needs_reauth", "Sign in again");
      if((res.status === 429 || res.status >= 500) && attempt < 2){
        const wait = Math.min(8000, (+(res.headers && res.headers.get && res.headers.get("Retry-After")) || (attempt + 1)) * 1000);
        await sleep(wait); continue;
      }
      if(res.status >= 500 || res.status === 429) throw mcpError("server_unavailable", "Microsoft 365 is busy (" + res.status + ")");
      if(!res.ok && !(okStatus && okStatus.includes(res.status))){
        if(res.status === 403 || res.status === 404){ try{ onDenied(url, res.status); }catch(e){} }
        let msg = "";
        try{ const j = await res.json(); msg = j && j.error && j.error.message || ""; }catch(e){}
        throw mcpError("tool_error", "Microsoft 365 refused the request (" + res.status + ")" + (msg ? ": " + msg : ""));
      }
      if(raw) return res;
      if(res.status === 204) return null;
      const ct = (res.headers && res.headers.get && res.headers.get("Content-Type")) || "";
      return /json/i.test(ct) ? res.json() : res.text();
    }
    throw mcpError("server_unavailable");
  }

  /* ---------- read_resource ---------- */
  async function listFolder(p, folder, page){
    let url = itemUrl(p) + "/children?$top=" + PAGE + "&$select=id,name,size,file,folder";
    let data = null;
    for(let i = 1; i <= page; i++){
      data = await graph("GET", url);
      if(i < page){ if(!data["@odata.nextLink"]) return { items:[], more:false }; url = data["@odata.nextLink"]; }
    }
    return { items:(data && data.value) || [], more:!!(data && data["@odata.nextLink"]) };
  }
  function folderText(drive, items, folder, page, more){
    const lines = items.map(it => it.name + " (" + (it.folder ? "folder" : "file") + ", " + (it.size || 0) + " bytes) file:///" + drive + "/" + it.id);
    if(more) lines.push("Note: more entries follow; re-call with startPage=" + (page + 1) + ".");
    else if(folder && folder.webUrl) lines.push("Note: this folder's web link is <" + folder.webUrl + ">. For an item above, add a slash and its percent-encoded name to that link.");
    return lines.join("\n");
  }
  async function workbookText(p, item, startPage, endPage){
    const base = GRAPH + "/drives/" + enc(p.drive) + "/items/" + enc(item.id) + "/workbook";
    const ws = await graph("GET", base + "/worksheets?$select=id,name,position,visibility");
    const sheets = ((ws && ws.value) || []).slice().sort((a, b) => (a.position || 0) - (b.position || 0));
    const from = Math.max(1, startPage || 1), to = Math.min(sheets.length, endPage || sheets.length);
    const out = ["Workbook: " + sheets.length + " worksheets. Cell values are tab-separated rows.",
                 "Worksheets (startPage and endPage select them by these numbers):"];
    sheets.forEach((s, i) => out.push((i + 1) + ". " + s.name));
    out.push("This read covers sheet" + (from === to ? " " + from : "s " + from + "–" + to) + ".");
    for(let i = from; i <= to; i++){
      const s = sheets[i - 1];
      const r = await graph("GET", base + "/worksheets/" + enc(s.id) + "/usedRange(valuesOnly=true)?$select=address,text,rowCount,columnCount");
      const rows = (r && r.text) || [];
      out.push("", "## Sheet: " + s.name + " — " + (r && r.rowCount || 0) + " rows × " + (r && r.columnCount || 0) + " columns (" + bareAddress(r && r.address) + ")");
      let empty = 0;
      for(const row of rows){
        const cells = row.map(c => String(c == null ? "" : c));
        if(cells.every(c => c === "")){ empty++; continue; }
        if(empty){ out.push("[" + empty + " empty row" + (empty > 1 ? "s" : "") + "]"); empty = 0; }
        out.push(cells.join("\t"));
      }
    }
    if(to < sheets.length) out.push("", "[Sheets " + (to + 1) + "–" + sheets.length + " were not read; call again with startPage=" + (to + 1) + " to continue from sheet " + (to + 1) + " (\"" + sheets[to].name + "\").]");
    return out.join("\n");
  }
  async function readResource(input){
    const p = parseFileUri(input && input.uri);
    if(!p) throw mcpError("tool_error", "Only SharePoint and OneDrive files can be read in the staff Hub.");
    const item = await graph("GET", itemUrl(p) + "?$select=id,name,size,file,folder,webUrl");
    const page = Math.max(1, +(input.startPage || 1));
    if(item.folder){
      const got = await listFolder({ drive:p.drive, id:item.id }, item, page);
      return textResult(folderText(p.drive, got.items, item, page, got.more), undefined);
    }
    if(/\.xlsx$/i.test(item.name)) return textResult(await workbookText(p, item, input.startPage, input.endPage));
    const mime = (item.file && item.file.mimeType) || "";
    if(TEXT_EXT.test(item.name) || /^text\/|json/.test(mime)){
      if(page > 1) return textResult("");
      const text = await graph("GET", GRAPH + "/drives/" + enc(p.drive) + "/items/" + enc(item.id) + "/content", { headers:{ Accept:"*/*" }, raw:true }).then(r => r.text());
      return textResult(text);
    }
    return textResult("[" + item.name + " can't be read as text in the staff Hub. Open it in SharePoint: " + (item.webUrl || "") + "]", "");
  }

  /* ---------- search ---------- */
  function folderHit(h){
    const r = h.resource || {}, ref = r.parentReference || {};
    const drive = ref.driveId || "";
    return { uri:"file:///" + drive + "/" + r.id, driveId:drive, id:r.id, name:r.name, webUrl:r.webUrl,
             lastModifiedDateTime:r.lastModifiedDateTime,
             createdBy:r.createdBy && r.createdBy.user && r.createdBy.user.displayName || "",
             lastModifiedBy:r.lastModifiedBy && r.lastModifiedBy.user && r.lastModifiedBy.user.displayName || "" };
  }
  async function folderSearch(input){
    const name = String(input && input.name || "").trim();
    if(!name) throw mcpError("tool_error", "A folder name is needed");
    const limit = Math.min(50, Math.max(1, +(input.limit || 10))), from = Math.max(0, +(input.offset || 0));
    const q = "\"" + name.replace(/"/g, "") + "\"";
    async function run(queryString){
      const req = { entityTypes:["driveItem"], query:{ queryString }, from, size:Math.min(50, limit * 3),
                    fields:["id", "name", "webUrl", "parentReference", "lastModifiedDateTime", "createdBy", "lastModifiedBy", "file", "folder"] };
      let j;
      try{ j = await graph("POST", GRAPH + "/search/query", { body:{ requests:[req] } }); }
      catch(e){ if(e.code !== "tool_error") throw e; delete req.fields; j = await graph("POST", GRAPH + "/search/query", { body:{ requests:[req] } }); }
      const hits = [];
      for(const resp of (j && j.value) || []) for(const c of resp.hitsContainers || []) for(const h of c.hits || []) hits.push(h);
      return hits;
    }
    let hits = await run(q + " AND IsContainer:true");
    if(!hits.length) hits = await run(q);
    const low = name.toLowerCase();
    const folders = hits.filter(h => h.resource && !h.resource.file && String(h.resource.name || "").toLowerCase().includes(low))
                        .slice(0, limit).map(folderHit).map((o, i) => Object.assign(o, { offset:from + i }));
    return blocksResult(folders.concat([{ totalResultCount:folders.length }]), folders);
  }

  /* ---------- writing ---------- */
  async function upload(input){
    const drive = input.driveId, parent = input.parentItemId, name = String(input.filename || "");
    if(!drive || !parent || !name || /[\\/]/.test(name)) throw mcpError("tool_error", "driveId, parentItemId and a file name are needed");
    const bytes = input.contentBase64 != null ? base64ToBytes(input.contentBase64) : new TextEncoder().encode(String(input.content == null ? "" : input.content));
    if(input.expectedBytes != null && +input.expectedBytes !== bytes.length) throw mcpError("tool_error", "The file arrived cut short; nothing was saved.");
    if(bytes.length > 4 * 1024 * 1024) throw mcpError("tool_error", "Files over 4 MB can't be saved from the staff Hub.");
    const conflict = ["fail", "replace", "rename"].includes(input.conflictBehavior) ? input.conflictBehavior : "fail";
    const url = GRAPH + "/drives/" + enc(drive) + "/items/" + enc(parent) + ":/" + enc(name) + ":/content?@microsoft.graph.conflictBehavior=" + conflict;
    const it = await graph("PUT", url, { body:bytes, headers:{ "Content-Type":"application/octet-stream" } });
    const out = { id:it.id, name:it.name, size:it.size, webUrl:it.webUrl, uri:"file:///" + drive + "/" + it.id };
    return textResult(JSON.stringify(out), out);
  }
  async function update(input){
    const drive = input.driveId, id = input.itemId;
    if(!drive || !id) throw mcpError("tool_error", "driveId and itemId are needed");
    const bytes = input.contentBase64 != null ? base64ToBytes(input.contentBase64) : new TextEncoder().encode(String(input.content == null ? "" : input.content));
    const it = await graph("PUT", GRAPH + "/drives/" + enc(drive) + "/items/" + enc(id) + "/content", { body:bytes, headers:{ "Content-Type":"application/octet-stream" } });
    const out = { id:it.id, name:it.name, size:it.size, webUrl:it.webUrl, uri:"file:///" + drive + "/" + it.id };
    return textResult(JSON.stringify(out), out);
  }

  /* ---------- mail and calendar (the signed-in person's own) ---------- */
  async function createDraft(input){
    const to = (Array.isArray(input.to) ? input.to : [input.to]).filter(Boolean).map(a => ({ emailAddress:{ address:String(a) } }));
    const cc = (Array.isArray(input.cc) ? input.cc : []).filter(Boolean).map(a => ({ emailAddress:{ address:String(a) } }));
    const body = { subject:String(input.subject || ""), body:{ contentType:/html/i.test(input.bodyType || "") ? "HTML" : "Text", content:String(input.body || "") },
                   toRecipients:to, ccRecipients:cc };
    const m = await graph("POST", GRAPH + "/me/messages", { body });
    const out = { id:m.id, subject:m.subject, webLink:m.webLink, isDraft:true };
    return textResult(JSON.stringify(out), out);
  }
  async function calendarSearch(input){
    const start = parseWhen(input.afterDateTime || "today", now()) || new Date(now());
    const end = parseWhen(input.beforeDateTime || "in 3 months", now()) || new Date(now() + 90 * 86400000);
    const limit = Math.min(50, Math.max(1, +(input.limit || 25)));
    const url = GRAPH + "/me/calendarView?startDateTime=" + enc(start.toISOString()) + "&endDateTime=" + enc(end.toISOString())
              + "&$top=200&$orderby=start/dateTime" + (input.order === "newest" ? "%20desc" : "")
              + "&$select=id,subject,start,end,location,isCancelled,organizer,webLink";
    const j = await graph("GET", url, { headers:{ Prefer:"outlook.timezone=\"" + TZ_WINDOWS + "\"" } });
    const words = String(input.query || "").toLowerCase().split(/\s+/).filter(Boolean);
    const events = ((j && j.value) || []).filter(e => { const s = String(e.subject || "").toLowerCase(); return words.every(w => s.includes(w)); }).slice(0, limit)
      .map(e => ({ uri:"calendar:///events/" + e.id, subject:e.subject, start:e.start, end:e.end,
                   location:e.location && e.location.displayName || "", isCancelled:!!e.isCancelled,
                   organizer:e.organizer && e.organizer.emailAddress && e.organizer.emailAddress.name || "", webLink:e.webLink }));
    return blocksResult(events.length ? events : [{ results:[] }], events);
  }
  async function getMe(){
    const me = await graph("GET", GRAPH + "/me?$select=id,displayName,mail,userPrincipalName,jobTitle");
    const out = { id:me.id, displayName:me.displayName, mail:me.mail, userPrincipalName:me.userPrincipalName, jobTitle:me.jobTitle || null };
    return textResult(JSON.stringify(out), out);
  }

  /* ---------- board page only (hub/board/) ---------- */
  async function getItem(input){                 // { uri } -> { id, name, webUrl, folder }
    const p = parseFileUri(input && input.uri);
    if(!p) throw mcpError("tool_error", "Only SharePoint and OneDrive files");
    const it = await graph("GET", itemUrl(p) + "?$select=id,name,webUrl,folder,file,lastModifiedDateTime");
    const out = { id:it.id, name:it.name, webUrl:it.webUrl, folder:!!it.folder, modified:it.lastModifiedDateTime, uri:"file:///" + p.drive + "/" + it.id };
    return textResult(JSON.stringify(out), out);
  }
  async function sendMail(input){                // only to the Clerk's office (SEND_TO), from the person's own mailbox
    const to = String(input && input.to || "").toLowerCase();
    if(!SEND_TO.includes(to)) throw mcpError("tool_error", "The board page only sends mail to the Clerk's office.");
    await graph("POST", GRAPH + "/me/sendMail", { body:{ message:{ subject:String(input.subject || "").slice(0, 200),
      body:{ contentType:"Text", content:String(input.body || "").slice(0, 4000) }, toRecipients:[{ emailAddress:{ address:to } }] }, saveToSentItems:true }, once:true });   // once: a send that timed out may have gone, so it isn't sent again
    return textResult(JSON.stringify({ sent:true, to }), { sent:true, to });
  }

  let quorumBase = null;
  async function quorumUrl(){
    if(!quorumBase){
      const site = await graph("GET", GRAPH + "/sites/" + QUORUM_SITE + "?$select=id");
      quorumBase = GRAPH + "/sites/" + enc(site.id) + "/lists/" + enc(QUORUM_LIST);
    }
    return quorumBase;
  }
  function quorumFields(input){
    const f = {};
    for(const k of QUORUM_FIELDS) if(input && input[k] != null && String(input[k]).trim() !== "") f[k] = String(input[k]).slice(0, k === "Purpose" || k === "GoodCause" ? 2000 : 255);
    return f;
  }
  async function quorumRows(){                   // the signed-in person's own rows, newest meeting first
    const base = await quorumUrl(), me = await graph("GET", GRAPH + "/me?$select=mail,userPrincipalName");
    const mine = [String(me.mail || ""), String(me.userPrincipalName || "")].map(x => x.toLowerCase()).filter(Boolean);
    let url = base + "/items?$top=200&$expand=fields($select=" + QUORUM_SHOW.join(",") + ")&$select=id,createdBy,createdDateTime", rows = [];
    for(let n = 0; url && n < 10; n++){
      const r = await graph("GET", url);
      rows = rows.concat(r.value || []);
      url = r["@odata.nextLink"] || null;
    }
    const out = rows.filter(r => { const u = (r.createdBy && r.createdBy.user) || {}; return mine.includes(String(u.email || u.userPrincipalName || "").toLowerCase()); })
      .map(r => Object.assign({ id:r.id, created:r.createdDateTime }, ...QUORUM_SHOW.map(k => ({ [k]:(r.fields || {})[k] || "" }))))
      .sort((a, b) => String(b.StartTime).localeCompare(String(a.StartTime)));
    return textResult(JSON.stringify(out), out);
  }
  async function quorumAdd(input){
    const f = quorumFields(input);
    if(!f.Title || !f.StartTime || !f.Place || !f.Purpose || !f.SignerTitle) throw mcpError("tool_error", "The meeting, start, place, what it's about and your title are needed.");
    f.NoticeAction = f.NoticeAction === "Not yet (draft)" ? "Not yet (draft)" : "Post it";
    const it = await graph("POST", (await quorumUrl()) + "/items", { body:{ fields:f }, once:true });
    return textResult(JSON.stringify({ id:it.id }), { id:it.id });
  }
  async function quorumCancel(input){
    const id = String(input && input.id || "");
    if(!/^\d+$/.test(id)) throw mcpError("tool_error", "Which notice?");
    await graph("PATCH", (await quorumUrl()) + "/items/" + id + "/fields", { body:{ NoticeAction:"Cancel it" } });
    return textResult(JSON.stringify({ id, cancelled:true }), { id, cancelled:true });
  }

  const TOOLS = {
    get_me:getMe, read_resource:readResource, sharepoint_folder_search:folderSearch,
    sharepoint_upload_file:upload, sharepoint_update_file:update,
    outlook_create_draft:createDraft, outlook_calendar_search:calendarSearch,
    get_item:getItem, send_mail:sendMail, quorum_rows:quorumRows, quorum_add:quorumAdd, quorum_cancel:quorumCancel
  };

  async function callTool(server, tool, input){
    if(server === "Claude Code Remote" && tool === "list_triggers") return textResult(JSON.stringify({ data:[] }), { data:[] });
    if(server !== M365) throw mcpError("server_not_connected", server + " is only in Luke's Claude Hub");
    const fn = TOOLS[tool];
    if(!fn) throw mcpError("not_in_manifest", tool + " isn't available in the staff Hub");
    return fn(input || {});
  }
  function watchTool(server, tool, input, handler, o){
    const key = {}; let stopped = false;
    const tick = async () => {
      if(stopped) return;
      try{ handler({ type:"data", result:await callTool(server, tool, input) }); }
      catch(e){ handler({ type:"error", error:e }); }
    };
    tick();
    const every = o && o.refetchInterval;
    if(every) watches.set(key, setInterval(tick, Math.max(15000, every)));
    return () => { stopped = true; clearInterval(watches.get(key)); watches.delete(key); };
  }
  async function invalidate(){ return true; }
  async function listTools(server){ return server === M365 ? Object.keys(TOOLS).map(name => ({ name })) : []; }
  return Object.freeze({ callTool, watchTool, invalidate, listTools });
}

const api = { createGraphMcp, parseFileUri, parseWhen };
if(typeof module !== "undefined" && module.exports) module.exports = api;
else root.WinchesterGraphMcp = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
