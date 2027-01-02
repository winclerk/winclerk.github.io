/* staff_hub_fake_graph.js: a small in-memory Microsoft Graph for the staff Hub tests (tools/test_staff_hub.js).
   Made-up files only; no network. */
"use strict";

function makeFakeGraph(){
  const drives = {};            // driveId -> { items: { id: item }, root: id }
  const calls = [];
  let seq = 0;
  const newId = () => "01FAKE" + String(++seq).padStart(28, "0");
  function drive(d){ if(!drives[d]) { drives[d] = { items:{}, root:null }; const r = add(d, null, "root", { folder:true }); drives[d].root = r.id; } return drives[d]; }
  function add(d, parentId, name, o){
    const D = drives[d] || (drives[d] = { items:{}, root:null });
    const id = (o && o.id) || newId();
    const it = { id, name, parent:parentId, folder:!!(o && o.folder), content:(o && o.content) || "", sheets:(o && o.sheets) || null,
                 webUrl:"https://example.sharepoint.com/sites/Test/" + encodeURIComponent(name), createdBy:(o && o.createdBy) || "Test Person",
                 mime:(o && o.mime) || "" };
    D.items[id] = it;
    return it;
  }
  function size(it){ return it.folder ? Object.values(drivesOf(it)).filter(c => c.parent === it.id).reduce((a, c) => a + size(c), 0) : Buffer.byteLength(it.content || ""); }
  let curDrive = null;
  function drivesOf(){ return drives[curDrive].items; }
  function view(d, it){ curDrive = d; const v = { id:it.id, name:it.name, size:size(it), webUrl:it.webUrl }; if(it.folder) v.folder = { childCount:Object.values(drives[d].items).filter(c => c.parent === it.id).length }; else v.file = { mimeType:it.mime || (/\.json$/.test(it.name) ? "application/json" : /\.xlsx$/.test(it.name) ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" : "application/octet-stream") }; return v; }
  function res(status, body, ct){
    const text = body == null ? "" : (typeof body === "string" ? body : JSON.stringify(body));
    return { status, ok:status >= 200 && status < 300, headers:{ get:k => /content-type/i.test(k) ? (ct || (typeof body === "string" ? "text/plain" : "application/json")) : null },
             json:async () => JSON.parse(text), text:async () => text };
  }
  const state = { me:{ id:"u1", displayName:"Test Person", mail:"test@example.gov", userPrincipalName:"test@example.gov", jobTitle:"Tester" },
                  events:[], messages:[], sent:[], searchHits:[], listItems:[], failNext:0 };

  async function fetch(url, opts){
    opts = opts || {}; const method = (opts.method || "GET").toUpperCase();
    calls.push({ method, url, body:opts.body });
    if(state.failNext > 0){ state.failNext--; return res(503, { error:{ message:"busy" } }); }
    if(!/^Bearer tok/.test(opts.headers && opts.headers.Authorization || "")) return res(401, { error:{ message:"no token" } });
    const u = new URL(url);
    let p = decodeURIComponent(u.pathname.replace(/^\/v1\.0/, ""));
    let m;
    // path addressing: /drives/{d}/root:/a/b:[/rest] -> /drives/{d}/items/{id}[/rest]
    if((m = /^\/drives\/([^/]+)\/root:\/(.+?):(\/.*)?$/.exec(p)) && !/^:\//.test(m[3] || "") && drives[m[1]]){
      const D = drives[m[1]]; let cur = D.items[D.root];
      for(const part of m[2].split("/")){ cur = cur && Object.values(D.items).find(c => c.parent === cur.id && c.name === part); }
      if(!cur) return res(404, { error:{ message:"itemNotFound" } });
      p = "/drives/" + m[1] + "/items/" + cur.id + (m[3] || "");
    }
    // the Town Board site's Quorum Notices list
    if(/^\/sites\/[^/]+:\/sites\/TownBoard:$/.test(p)) return res(200, { id:"site-townboard" });
    if((m = /^\/sites\/site-townboard\/lists\/Quorum Notices\/items(?:\/(\d+)(\/fields)?)?$/.exec(p))){
      if(!m[1] && method === "GET") return res(200, { value:state.listItems.map(x => Object.assign({}, x)) });
      if(!m[1] && method === "POST"){ const b = JSON.parse(opts.body); const it = { id:String(state.listItems.length + 1), createdDateTime:"2027-01-02T12:00:00Z",
        createdBy:{ user:{ email:state.me.mail, displayName:state.me.displayName } }, fields:b.fields }; state.listItems.push(it); return res(201, it); }
      const it = state.listItems.find(x => x.id === m[1]); if(!it) return res(404, { error:{ message:"itemNotFound" } });
      if(m[2] && method === "PATCH"){ Object.assign(it.fields, JSON.parse(opts.body)); return res(200, it.fields); }
    }
    if(p === "/me/sendMail" && method === "POST"){ state.sent.push(JSON.parse(opts.body)); return res(202, ""); }
    if(p === "/me") return res(200, state.me);
    if(p === "/me/messages" && method === "POST"){ const b = JSON.parse(opts.body); const msg = Object.assign({ id:"m" + state.messages.length, webLink:"https://outlook.office.com/mail/drafts/id/x" }, b); state.messages.push(msg); return res(201, msg); }
    if(p === "/me/calendarView"){ const s = Date.parse(u.searchParams.get("startDateTime")), e = Date.parse(u.searchParams.get("endDateTime")); return res(200, { value:state.events.filter(ev => Date.parse(ev.start.dateTime) >= s && Date.parse(ev.start.dateTime) <= e) }); }
    if(p === "/search/query" && method === "POST"){
      const b = JSON.parse(opts.body), q = b.requests[0].query.queryString;
      const want = (/"([^"]*)"/.exec(q) || [])[1] || "";
      const hits = state.searchHits.filter(h => h.resource.name.toLowerCase().includes(want.toLowerCase()) && (!/IsContainer:true/.test(q) || !h.resource.file));
      return res(200, { value:[{ hitsContainers:[{ hits }] }] });
    }
    if((m = /^\/drives\/([^/]+)\/(root|items\/([^/:]+))(.*)$/.exec(p))){
      const d = m[1]; if(!drives[d]) return res(404, { error:{ message:"no drive" } });
      const D = drives[d]; const id = m[2] === "root" ? D.root : m[3]; let rest = m[4] || "";
      const it = D.items[id]; if(!it) return res(404, { error:{ message:"itemNotFound" } });
      if(rest === "" && method === "GET") return res(200, view(d, it));
      if(rest === "/children"){
        const kids = Object.values(D.items).filter(c => c.parent === it.id).sort((a, b) => a.name.localeCompare(b.name));
        const top = +(u.searchParams.get("$top") || 200), skip = +(u.searchParams.get("$skiptoken") || 0);
        const page = kids.slice(skip, skip + top).map(k => view(d, k));
        const body = { value:page };
        if(skip + top < kids.length){ const n = new URL(url); n.searchParams.set("$skiptoken", String(skip + top)); body["@odata.nextLink"] = n.toString(); }
        return res(200, body);
      }
      if(rest === "/content" && method === "GET") return res(200, it.content, "text/plain");
      if(rest === "/content" && method === "PUT"){ it.content = Buffer.from(opts.body).toString("utf8"); return res(200, view(d, it)); }
      if((m = /^:\/(.+):\/content$/.exec(rest)) && method === "PUT"){
        const name = m[1], how = u.searchParams.get("@microsoft.graph.conflictBehavior");
        let ex = Object.values(D.items).find(c => c.parent === it.id && c.name === name);
        if(ex && how === "fail") return res(409, { error:{ message:"nameAlreadyExists" } });
        let nm = name; if(ex && how === "rename"){ nm = name.replace(/(\.[^.]*)?$/, " 1$1"); ex = null; }
        const f = ex || add(d, it.id, nm, {});
        f.content = Buffer.from(opts.body).toString("utf8");
        return res(ex ? 200 : 201, view(d, f));
      }
      if(rest === "/workbook/worksheets") return res(200, { value:(it.sheets || []).map((s, i) => ({ id:"{S" + i + "}", name:s.name, position:i, visibility:"Visible" })) });
      if((m = /^\/workbook\/worksheets\/([^/]+)\/usedRange\(valuesOnly=true\)$/.exec(rest))){
        const s = (it.sheets || []).find((x, i) => "{S" + i + "}" === m[1]); if(!s) return res(404, {});
        const cols = Math.max(...s.rows.map(r => r.length));
        return res(200, { address:s.name + "!A1:" + String.fromCharCode(64 + cols) + s.rows.length, rowCount:s.rows.length, columnCount:cols, text:s.rows });
      }
    }
    return res(400, { error:{ message:"fake graph doesn't know " + method + " " + p } });
  }
  return { fetch, drives, drive, add, calls, state };
}
module.exports = { makeFakeGraph };
