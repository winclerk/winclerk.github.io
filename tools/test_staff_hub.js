/* test_staff_hub.js: offline checks for hub/staff/graphmcp.js, the staff Hub's stand-in for Claude's
   Microsoft 365 connector. Runs with plain Node (no packages, no network):  node tools/test_staff_hub.js
   Each answer is read back with the same patterns the Clerk Hub's own files use, so a change to the
   connector's wording here would show up as a failure. */
"use strict";
const path = require("path");
const { createGraphMcp, parseFileUri, parseWhen } = require(path.join(__dirname, "..", "hub", "staff", "graphmcp.js"));
const { makeFakeGraph } = require(path.join(__dirname, "staff_hub_fake_graph.js"));

let fails = 0, passes = 0;
function ok(cond, what){ if(cond) passes++; else { fails++; console.log("FAIL:", what); } }
function texts(r){ return (r.content || []).filter(b => b.type === "text").map(b => b.text).join("\n"); }

/* the Hub's own readers (copied from agenda.js, acclicenses.js and index.html, Dec 31 2026) */
function listing(text){
  const out = [], re = /^(.+?) \((file|folder), [\d,]+ bytes\) file:\/\/\/([A-Za-z0-9!_-]+)\/([A-Z0-9]{34})\s*$/gm; let m;
  while((m = re.exec(String(text || "")))) out.push({ name:m[1].trim(), kind:m[2], drive:m[3], id:m[4] });
  return out;
}
const ROW_START = /^[A-Z]{3}-/;
const ID_RE = /^[A-Z]{3}-\d/;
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
function calendarMeetings(text, today){
  const out = [], seen = new Set();
  const re = /"subject":"((?:[^"\\]|\\.)*)".*?"start":\{"dateTime":"(20\d\d-\d\d-\d\d)T(\d\d:\d\d)/g; let m;
  while((m = re.exec(String(text || "")))){
    if(!/town board/i.test(m[1]) || /cancel/i.test(m[1]) || m[2] < today) continue;
    const k = m[2] + m[3]; if(seen.has(k)) continue; seen.add(k);
    out.push({ date:m[2], time:m[3], kind:/special/i.test(m[1]) ? "special" : "regular" });
  }
  return out;
}
function splitJSON(text){
  const out = []; let depth = 0, start = -1, inStr = false, esc = false;
  for(let i=0;i<text.length;i++){
    const ch = text[i];
    if(inStr){ if(esc) esc=false; else if(ch==="\\") esc=true; else if(ch==='"') inStr=false; continue; }
    if(ch==='"'){ inStr=true; continue; }
    if(ch==="{"||ch==="["){ if(depth===0) start=i; depth++; }
    else if(ch==="}"||ch==="]"){ depth--; if(depth===0 && start>=0){ try{ out.push(JSON.parse(text.slice(start,i+1))); }catch(e){} start=-1; } }
  }
  return out;
}

async function main(){
  const G = makeFakeGraph();
  const D = "b!FAKEDRIVE_records-1";
  G.drive(D);
  const root = G.drives[D].items[G.drives[D].root];
  const folder = G.add(D, root.id, "2026 and Newer", { folder:true });
  const reqs = G.add(D, folder.id, "Requests", { folder:true });
  G.add(D, folder.id, "settings.json", { content:'{"test_mode":false}' });
  G.add(D, folder.id, "Scan.pdf", { content:"%PDF-fake" });
  G.add(D, folder.id, "License Register.xlsx", { sheets:[
    { name:"Operators", rows:[["application_id", "name", "license_year"], ["OPR-261216-12", "A. Person", "2027"]] },
    { name:"Accommodations", rows:[["application_id", "property_name", "clerk_notes", "treasurer_validated"],
                                   ["ACC-20261220-01", "Lake Cabin", "line one\nline two", ""],
                                   ["", "", "", ""],
                                   ["ACC-20261221-02", "Pine Lodge", "", "JG 2026-12-22"]] } ] });
  for(let i = 0; i < 205; i++) G.add(D, reqs.id, "request-ACC-20261220-01-" + (1000 + i) + ".json", { content:"{}" });
  let tokenCalls = 0;
  const mcp = createGraphMcp({ getToken: async () => { tokenCalls++; return "tok"; }, fetch:G.fetch, now:() => Date.parse("2026-12-31T12:00:00Z"), sleep:async () => {} });

  // uri parsing
  ok(parseFileUri("file:///b!abc/01ABCDEFGHIJKLMNOPQRSTUVWXYZ012345").id === "01ABCDEFGHIJKLMNOPQRSTUVWXYZ012345", "item uri");
  ok(parseFileUri("file:///b!abc/root").root === true, "root uri");
  ok(parseFileUri("file:///b!abc/Folder/My%20File.json?as=file").path === "Folder/My File.json", "path uri");
  ok(parseFileUri("https://x") === null, "web url refused");
  const w = parseWhen("in 9 months", Date.parse("2026-12-31T12:00:00Z")); ok(w && w.getMonth() === 8 && w.getFullYear() === 2027, "in 9 months");

  // folder listing, read the way the Hub reads it
  let r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + folder.id });
  let items = listing(texts(r));
  ok(items.length === 4, "folder lists 4 entries (got " + items.length + ")");
  ok(items.some(i => i.name === "Requests" && i.kind === "folder"), "folder kind");
  ok(items.some(i => i.name === "License Register.xlsx" && i.kind === "file" && i.drive === D), "file kind and drive");
  ok(/Note: this folder's web link is </.test(texts(r)), "web link note");
  // the root, as records.js and incidents.js read it
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/root" });
  ok(listing(texts(r)).some(i => i.name === "2026 and Newer"), "root listing");
  // paging past 200 entries
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + reqs.id });
  ok(listing(texts(r)).length === 200 && /startPage=2/.test(texts(r)), "first page of 200 with a next-page note");
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + reqs.id, startPage:2 });
  ok(listing(texts(r)).length === 5, "second page has the other 5");

  // a JSON file reads as its text
  const settings = items.find(i => i.name === "settings.json");
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + settings.id });
  ok(texts(r) === '{"test_mode":false}' && r.payload && r.payload.test_mode === false, "json text and payload");
  // a PDF doesn't pretend to be text
  const pdf = items.find(i => i.name === "Scan.pdf");
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + pdf.id });
  ok(/can't be read as text/.test(texts(r)), "pdf note");

  // the register, read with the licenses sections' own sheet reader
  const reg = items.find(i => i.name === "License Register.xlsx");
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + reg.id });
  const acc = sheetRows(texts(r), "Accommodations");
  ok(acc && acc.length === 2, "two Short Term Rental rows");
  ok(acc && acc[0].clerk_notes === "line one\nline two", "a cell with a line break stays in its row");
  ok(acc && acc[1].treasurer_validated === "JG 2026-12-22", "later columns line up");
  const opr = sheetRows(texts(r), "Operators");
  ok(opr && opr.length === 1 && opr[0].name === "A. Person", "operators sheet");
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + reg.id, startPage:1, endPage:1 });
  ok(sheetRows(texts(r), "Operators") && !sheetRows(texts(r), "Accommodations") && /\[Sheets 2–2 were not read/.test(texts(r)), "startPage/endPage pick sheets");

  // saving notes
  r = await mcp.callTool("Microsoft 365", "sharepoint_upload_file", { driveId:D, parentItemId:reqs.id, filename:"request-ACC-20261220-01-99.json", conflictBehavior:"fail", content:'{"kind":"check-done"}' });
  ok(r.payload && r.payload.id && r.payload.uri.startsWith("file:///" + D + "/"), "upload answers id and uri");
  let err = null;
  try{ await mcp.callTool("Microsoft 365", "sharepoint_upload_file", { driveId:D, parentItemId:reqs.id, filename:"request-ACC-20261220-01-99.json", conflictBehavior:"fail", content:"{}" }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error", "fail on an existing name is a tool_error");
  r = await mcp.callTool("Microsoft 365", "sharepoint_upload_file", { driveId:D, parentItemId:reqs.id, filename:"piece.p1of2", conflictBehavior:"replace", contentBase64:Buffer.from("hello").toString("base64"), expectedBytes:5 });
  ok(r.payload && r.payload.name === "piece.p1of2", "base64 upload");
  err = null;
  try{ await mcp.callTool("Microsoft 365", "sharepoint_upload_file", { driveId:D, parentItemId:reqs.id, filename:"x.bin", contentBase64:Buffer.from("hello").toString("base64"), expectedBytes:9 }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error", "a short upload is refused");
  r = await mcp.callTool("Microsoft 365", "sharepoint_update_file", { driveId:D, itemId:settings.id, content:'{"test_mode":true}' });
  r = await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/" + settings.id });
  ok(texts(r) === '{"test_mode":true}', "update replaces the file");

  // folder search: one JSON object per folder, like the connector
  G.state.searchHits = [
    { resource:{ id:"01STATUS0000000000000000000000000A", name:"ClerkHubStatus", webUrl:"https://example.sharepoint.com/sites/SystemStatus/Shared%20Documents/ClerkHubStatus", parentReference:{ driveId:"b!STATUS" }, folder:{} } },
    { resource:{ id:"01STATUS0000000000000000000000000B", name:"ClerkHubStatus notes.docx", webUrl:"https://example.sharepoint.com/x.docx", parentReference:{ driveId:"b!STATUS" }, file:{} } } ];
  r = await mcp.callTool("Microsoft 365", "sharepoint_folder_search", { name:"ClerkHubStatus", limit:10 });
  const objs = texts(r).split("\n").flatMap(splitJSON);
  const hit = objs.find(o => o && o.name === "ClerkHubStatus");
  ok(hit && hit.uri === "file:///b!STATUS/01STATUS0000000000000000000000000A" && hit.webUrl.includes("/sites/SystemStatus/"), "folder search hit");
  ok(!objs.some(o => o && o.name === "ClerkHubStatus notes.docx"), "files left out of folder search");
  ok(Array.isArray(r.payload) && r.payload.length === 1, "folder search payload is a list (closure.js, hours.js)");

  // calendar: the agenda items list's meeting reader
  G.state.events = [
    { id:"e1", subject:"Regular Town Board Meeting", start:{ dateTime:"2027-01-11T18:00:00.0000000", timeZone:"Central Standard Time" }, end:{ dateTime:"2027-01-11T20:00:00", timeZone:"Central Standard Time" } },
    { id:"e2", subject:"Lunch", start:{ dateTime:"2027-01-12T12:00:00", timeZone:"Central Standard Time" }, end:{ dateTime:"2027-01-12T13:00:00" } } ];
  r = await mcp.callTool("Microsoft 365", "outlook_calendar_search", { query:"Town Board Meeting", afterDateTime:"2026-12-31", beforeDateTime:"in 9 months", order:"oldest", limit:25 });
  const meets = calendarMeetings(texts(r), "2026-12-31");
  ok(meets.length === 1 && meets[0].date === "2027-01-11" && meets[0].time === "18:00", "calendar meeting read");
  const calCall = G.calls.filter(c => /calendarView/.test(c.url)).pop();
  ok(calCall && /startDateTime=2026-12-31/.test(decodeURIComponent(calCall.url)), "calendar window starts on the given day");

  // mail draft, as comm.js reads it
  r = await mcp.callTool("Microsoft 365", "outlook_create_draft", { to:["a@example.gov"], subject:"Hi", body:"<p>x</p>", bodyType:"html" });
  ok(r.payload && /^https:\/\/outlook\.office\.com\//.test(r.payload.webLink) && G.state.messages[0].body.contentType === "HTML", "draft made in the person's own mailbox");

  // get_me
  r = await mcp.callTool("Microsoft 365", "get_me", {});
  ok(r.payload && r.payload.mail === "test@example.gov", "get_me");

  // what stays in Luke's Claude Hub
  r = await mcp.callTool("Claude Code Remote", "list_triggers", { limit:50 });
  ok(r.payload && Array.isArray(r.payload.data) && r.payload.data.length === 0, "no Claude runs listed");
  for(const [server, tool] of [["Claude Code Remote", "fire_trigger"], ["Make", "scenario_run"], ["Make", "scenario_list"]]){
    err = null; try{ await mcp.callTool(server, tool, {}); }catch(e){ err = e; }
    ok(err && err.code === "server_not_connected", server + " " + tool + " isn't here");
  }
  err = null; try{ await mcp.callTool("Microsoft 365", "sharepoint_search", { query:"x" }); }catch(e){ err = e; }
  ok(err && err.code === "not_in_manifest", "content search (Ask Claude) isn't here");

  // Microsoft busy once: retried
  G.state.failNext = 1;
  r = await mcp.callTool("Microsoft 365", "get_me", {});
  ok(r.payload && r.payload.mail, "a 503 is retried");
  // signed out: needs_reauth
  const out = createGraphMcp({ getToken: async () => { throw new Error("no"); }, fetch:G.fetch, sleep:async () => {} });
  err = null; try{ await out.callTool("Microsoft 365", "get_me", {}); }catch(e){ err = e; }
  ok(err && err.code === "needs_reauth", "no token: needs_reauth");
  // someone without access to a folder: tool_error, as the connector gives
  err = null; try{ await mcp.callTool("Microsoft 365", "read_resource", { uri:"file:///b!nodrive/01ABCDEFGHIJKLMNOPQRSTUVWXYZ012345" }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error", "an unreachable file is a tool_error");

  // a folder SharePoint turns this person away from is reported (the staff Hub's returns message uses it)
  const seen = [];
  const mcp2 = createGraphMcp({ getToken: async () => "tok", fetch:G.fetch, sleep:async () => {}, onDenied:(u, code) => seen.push(code + " " + u) });
  err = null; try{ await mcp2.callTool("Microsoft 365", "read_resource", { uri:"file:///" + D + "/01UVO6XCUJ2S3LR5DZ5RGIOHRT5FVNOJRF" }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error" && seen.length === 1 && /^404 .*01UVO6XCUJ2S3LR5DZ5RGIOHRT5FVNOJRF/.test(seen[0]), "refused reads are reported");

  // board page: mail goes to the Clerk's office only, and is sent once
  err = null; try{ await mcp.callTool("Microsoft 365", "send_mail", { to:"someone@example.com", subject:"x", body:"y" }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error" && !G.state.sent.length, "send_mail refuses any address but the Clerk's office");
  r = await mcp.callTool("Microsoft 365", "send_mail", { to:"Clerk@winchester.wi.gov", subject:"Agenda item", body:"Snowplow" });
  ok(r.payload.sent && G.state.sent.length === 1 && G.state.sent[0].message.toRecipients[0].emailAddress.address === "clerk@winchester.wi.gov", "send_mail sends to the Clerk's office");
  // board page: Quorum Notices rows, the person's own only
  err = null; try{ await mcp.callTool("Microsoft 365", "quorum_add", { Title:"Dinner" }); }catch(e){ err = e; }
  ok(err && err.code === "tool_error" && !G.state.listItems.length, "quorum_add needs the required fields");
  r = await mcp.callTool("Microsoft 365", "quorum_add", { Title:"Dinner", StartTime:"2027-01-10T00:00:00Z", Place:"Hall", Purpose:"Social", SignerTitle:"Town Supervisor",
                                                        NoticeStatus:"Posted", NoticeAction:"whatever", Extra:"x" });
  const li = G.state.listItems[0];
  ok(li && li.fields.NoticeAction === "Post it" && !("NoticeStatus" in li.fields) && !("Extra" in li.fields), "quorum_add writes only the form's fields");
  G.state.listItems.push({ id:"2", createdBy:{ user:{ email:"other@example.gov" } }, fields:{ Title:"Theirs", StartTime:"2027-01-11T00:00:00Z" } });
  r = await mcp.callTool("Microsoft 365", "quorum_rows", {});
  ok(r.payload.length === 1 && r.payload[0].Title === "Dinner", "quorum_rows lists only the person's own rows");
  await mcp.callTool("Microsoft 365", "quorum_cancel", { id:li.id });
  ok(li.fields.NoticeAction === "Cancel it", "quorum_cancel sets Cancel it");

  // watchTool replays and stops
  let got = 0; const stop = mcp.watchTool("Claude Code Remote", "list_triggers", { limit:50 }, ev => { if(ev.type === "data") got++; }, { refetchInterval:60000 });
  await new Promise(ok => setTimeout(ok, 20)); stop();
  ok(got === 1, "watchTool answers once at the start");

  console.log(passes + " passed, " + fails + " failed");
  process.exit(fails ? 1 : 0);
}
main().catch(e => { console.error(e); process.exit(1); });
