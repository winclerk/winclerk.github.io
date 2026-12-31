{
/* ======================================================= Communication tab
   One place for the three kinds of town communication, plus a document check:
     0. I have a document - pick its kind or choose the file; it suggests the notice it needs and fills the right screen.
     1. Legal notice   - pick Type A to E (or a newspaper notice) and an election; the tab works out the
                         statutory dates, where to post, who to contact and by when, and keeps a checklist.
     2. Local posting  - one message, prepared for each place it goes (website, roadside sign, TextMyGov,
                         email groups, Town News column, bulletin boards), with a checklist per place.
     3. Agenda         - hands over to the Agenda tab (agenda.js), which already sends through GitHub.
   Nothing here sends or posts. Buttons only save: an email as a draft in Luke's Outlook (outlook_create_draft),
   a website post as a .docx in Governance > News > Internal Only (never posted from there). Document detection
   reads the file in the page (pdf.js from jsdelivr, or the .docx's own XML), so no Claude credits anywhere.
   Checklists and settings are kept only in this browser (localStorage).
   Sources for the date rules: Wis. Stat. 10.05, 10.06(3), 5.84(1), 985.01(1m), 985.02(2), 985.07;
   WEC "Election Notices" page; Town of Winchester Resolution 2026-05 (posting locations). */
const COMM = {
  noticesUrl: "https://townofwinchester54557.sharepoint.com/sites/Governance/Notices",
  electionNoticesUrl: "https://townofwinchester54557.sharepoint.com/sites/Elections/Election%20Notices",
  textmygovUrl: "https://app-api.textmygov.com/login",
  wecNoticesUrl: "https://elections.wi.gov/node/3341",
  paper: { name:"The Lakeland Times", who:"Heather Holmes", email:"heatherholmes@lakelandtimes.com", phone:"715-356-5236", account:"2061799", days:[2,5] },  // Tue, Fri editions
  county: { name:"Vilas County Clerk's office", who:"Cherie Adler", email:"chadle@Vilascountywi.gov" },
  board: "townboard@winchester.wi.gov",
  column: "editor@lakelandtimes.com",
};
const SET_KEY = "wchCommSettings", CHECK_KEY = "wchCommChecks", DRAFT_KEY = "wchCommDraft", VIEW_KEY = "wchCommView";
const DEFAULTS = { cushion: 0, textmygovUrl: COMM.textmygovUrl, signDays: 7 };
const DAY = 86400000;

const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function load_(k, d){ try{ const v = JSON.parse(localStorage.getItem(k) || "null"); return v && typeof v === "object" ? Object.assign({}, d, v) : Object.assign({}, d); }catch(e){ return Object.assign({}, d); } }
function save_(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

/* ---------- dates (all in UTC so no time-zone or daylight-saving drift) ---------- */
const D = (y, m, d) => new Date(Date.UTC(y, m - 1, d));
const add = (dt, n) => new Date(dt.getTime() + n * DAY);
const iso = dt => dt.toISOString().slice(0, 10);
const fromIso = s => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || ""); return m ? D(+m[1], +m[2], +m[3]) : null; };
function today(){ const n = new Date(); return D(n.getFullYear(), n.getMonth() + 1, n.getDate()); }
// nth weekday (0 = Sunday) of a month; n = 1 for the first
function nthWeekday(y, m, wd, n){ const first = D(y, m, 1); return add(first, (wd - first.getUTCDay() + 7) % 7 + (n - 1) * 7); }
function fmt(dt, long){ return dt ? dt.toLocaleDateString("en-US", { weekday: long ? "long" : "short", month: long ? "long" : "short", day:"numeric", year:"numeric", timeZone:"UTC" }) : ""; }
function ymd(dt){ return iso(dt).replace(/-/g, ""); }
function daysFrom(a, b){ return Math.round((b - a) / DAY); }
function rel(dt, now){
  const n = daysFrom(now || today(), dt);
  if(n === 0) return "today"; if(n === 1) return "tomorrow"; if(n === -1) return "yesterday";
  return n > 0 ? "in " + n + " days" : n * -1 + " days ago";
}
// weekday before a date if it lands on a weekend (for "email by")
function weekdayOnOrBefore(dt){ const w = dt.getUTCDay(); return w === 0 ? add(dt, -2) : w === 6 ? add(dt, -1) : dt; }

/* ---------- election calendar (Wis. Stat. 5.02) ---------- */
// spring primary: 3rd Tuesday in February; spring election: 1st Tuesday in April;
// partisan primary: 2nd Tuesday in August (even years); general: Tuesday after the 1st Monday in November (even years)
function electionsOf(y){
  const out = [
    { key:"spring-primary-" + y, kind:"springPrimary", name:"Spring primary", slug:"Spring-Primary", date:nthWeekday(y, 2, 2, 3), ifNeeded:true },
    { key:"spring-election-" + y, kind:"springElection", name:"Spring election", slug:"Spring-Election", date:nthWeekday(y, 4, 2, 1) },
  ];
  if(y % 2 === 0){
    out.push({ key:"partisan-primary-" + y, kind:"partisanPrimary", name:"Partisan primary", slug:"Partisan-Primary", date:nthWeekday(y, 8, 2, 2) });
    out.push({ key:"general-" + y, kind:"general", name:"General election", slug:"General-Election", date:add(nthWeekday(y, 11, 1, 1), 1) });
  }
  return out;
}
function upcomingElections(now, years){
  now = now || today(); const y = now.getUTCFullYear(); let all = [];
  for(let i = 0; i < (years || 3); i++) all = all.concat(electionsOf(y + i));
  return all.filter(e => e.date >= now).sort((a, b) => a.date - b.date);
}
function electionLabel(e){ return e.name + ", " + fmt(e.date) + (e.ifNeeded ? " (only if a primary is needed)" : ""); }

/* ---------- what each notice type is (WEC Election Notices page) ---------- */
const TYPES = {
  A: { name:"Type A", what:"Notice of election: the offices on the ballot (and any referendum question)" },
  B: { name:"Type B", what:"Voting instructions and sample ballot" },
  C: { name:"Type C", what:"Referendum notice: the question, its resolution text and explanation" },
  D: { name:"Type D", what:"Polling place location and hours" },
  E: { name:"Type E", what:"Absentee voting: where and when to vote absentee in person, and how to request a ballot" },
};
const POST_WHERE = [
  "Town Hall public bulletin board, 7228 CTH W (official, Res. 2026-05)",
  "winchesterwi.com (official, Res. 2026-05)",
  "Winchester Public Library and the Recycling Station (courtesy copies, not legally required)",
];

/* For one election, every election notice Winchester handles, with its dates.
   Winchester has no newspaper published in the town, so it posts instead of publishing (s. 10.05):
   Types A and E are posted no later than the statutory publication date; Types B, C and D at least one
   week before the election (s. 985.02(2), WEC). */
function noticePlan(e){
  const t = e.date, out = [];
  const item = (types, statute, postBy, cite, extra) => out.push(Object.assign({ types, statute, postBy, cite, election:e }, extra || {}));
  if(e.kind === "springElection"){
    const aDate = nthWeekday(t.getUTCFullYear() - 1, 11, 2, 4);   // 4th Tuesday in November before
    item(["A"], aDate, aDate, "s. 10.06(3)(a)", { note:"Next day if that Tuesday is a legal holiday. Posted no later than this date." });
    item(["E"], add(t, -28), add(t, -28), "s. 10.06(3)(bs)", { ifRef:["A"], note:"A Type A for any town referendum goes out at the same time." });
    item(["B", "D"], add(t, -1), add(t, -7), "s. 10.06(3)(c), s. 10.05", { ifRef:["C"], note:"Statute date is the Monday before; posting towns post at least one week before. Type B also goes up at the polling place with two sample ballots. Type D in 18-point type." });
  } else if(e.kind === "springPrimary"){
    item(["E"], add(t, -28), add(t, -28), "s. 10.06(3)(as)", { note:"Only if a primary is held." });
    item(["B", "D"], add(t, -1), add(t, -7), "s. 10.06(3)(b), s. 10.05", { ifRef:["C"], note:"Only if a primary is held. Statute date is the Monday before; posting towns post at least one week before. Type D in 18-point type." });
  } else if(e.kind === "partisanPrimary" || e.kind === "general"){
    item(["E"], add(t, -28), add(t, -28), "s. 10.06(3)(cm)", { ifRef:["A"], note:"A Type A for any town referendum goes out at the same time." });
    if(e.kind === "general") item(["D"], add(t, -1), add(t, -7), "s. 10.06(3)(d), s. 10.05", { ifRef:["B", "C"], note:"Vilas County has published the combined Type B, C and D notice for fall elections and emails clerks to confirm the Type D details. Check with the county whether Winchester also posts its own." , county:true });
    else item(["B", "D"], add(t, -1), add(t, -7), "s. 10.06(3)(e), s. 10.05", { note:"Winchester posted its own Type B and Type D for the Aug 11, 2026 primary. Vilas County also publishes a combined Type B, C and D notice and emails clerks to confirm the Type D details.", county:true });
  } else if(e.kind === "special"){
    item(["A"], add(t, -40), add(t, -40), "s. 10.06(3)(f)", { note:"At least 40 days before a special town primary or election. The other notices for a special election follow s. 10.06(3)(f) and WEC's calendar for that election." });
  }
  return out;
}

/* ---------- Lakeland Times schedule (Tuesday and Friday editions) ---------- */
function editionOnOrBefore(dt){ for(let i = 0; i < 7; i++){ const c = add(dt, -i); if(COMM.paper.days.includes(c.getUTCDay())) return c; } return null; }
// Class 1 = 1 insertion, Class 2 = 2, Class 3 = 3 (s. 985.07); Class 2 and 3 run once a week for consecutive
// weeks, the last at least one week before the event (s. 985.01(1m)).
function insertions(cls, eventOrBy, mode){
  const n = cls === 3 ? 3 : cls === 2 ? 2 : 1;
  const last = editionOnOrBefore(mode === "by" ? eventOrBy : add(eventOrBy, -7));
  const out = []; for(let i = n - 1; i >= 0; i--) out.push(add(last, -7 * i));
  return out;
}
// voting equipment public test: no more than 10 days before the election; Class 1 notice at least 48 hours before (s. 5.84(1))
function testNotice(testDate){ return editionOnOrBefore(add(testDate, -2)); }
// Lakeland Times legal ad deadlines (Heather Holmes, May 7 2026): Tuesday paper by 5 pm the Wednesday before,
// Friday paper by 5 pm the Monday before; earlier around holidays. "cushion" moves it earlier by that many days.
function emailBy(firstEdition, cushion){ const d = add(firstEdition, firstEdition.getUTCDay() === 2 ? -6 : -4); return weekdayOnOrBefore(add(d, -Math.max(0, cushion | 0))); }

/* ---------- email drafts ---------- */
function paperEmail(title, dates, cls, text){
  const list = dates.map(d => fmt(d, true)).join(", ");
  return { to:COMM.paper.email, subject:"Legal notice: " + (title || "notice") + " (" + dates.map(d => fmt(d)).join(", ") + ")",
    body:"Hi Heather,\n\nPlease publish the notice below as a Class " + cls + " legal notice in The Lakeland Times on " + list
      + ". Please send me the proof and the bill (account " + COMM.paper.account + ").\n\n" + (text || "[notice text]") + "\n\nThanks,\nLuke" };
}
// Elections > Election Notices > <Election>_<YYYYMMDD> > Notice_Type-<X>_<Election>_<YYYYMMDD>.pdf (as for the Aug 11, 2026 primary)
function noticeFolder(e){ return e.slug + "_" + ymd(e.date); }
function noticeFile(e, type){ return "Notice_Type-" + type + "_" + e.slug + "_" + ymd(e.date) + ".pdf"; }

/* ---------- state ---------- */
const cm = { view:null, set:load_(SET_KEY, DEFAULTS), checks:load_(CHECK_KEY, {}), draft:load_(DRAFT_KEY, { lnKind:"", lnElection:"", lnSpecial:"", lnRef:false, lnText:"", testDate:"",
             ocClass:"1", ocTitle:"", ocDate:"", ocMode:"by", lpTitle:"", lpBody:"", lpShort:"", lpStart:"", lpEnd:"", lpCh:{} }) };
cm.doc = { name:"", note:"", text:"", ranked:[], type:"", date:"", dateFrom:"", title:"", draftFile:false, forfeiture:false };  // this visit only
try{ cm.view = localStorage.getItem(VIEW_KEY) || null; }catch(e){}
function saveDraft(){ save_(DRAFT_KEY, cm.draft); }

/* ---------- connector calls (only when you press a button; the Hub never sends) ---------- */
const M365 = "Microsoft 365";
const mx = { mcp:null, tried:false };
async function getMcp(){
  if(!mx.mcp && !mx.tried){ mx.tried = true; try{ mx.mcp = window.claude && window.claude.use ? await window.claude.use("mcp") : null; }catch(e){ mx.mcp = null; } }
  return mx.mcp;
}
function textsOf(result){
  const out = [];
  if(result && Array.isArray(result.content)) for(const b of result.content) if(b && b.type === "text" && typeof b.text === "string") out.push(b.text);
  if(!out.length && result && typeof result.payload === "string") out.push(result.payload);
  return out;
}
async function call(server, tool, input){
  const mcp = await getMcp();
  if(!mcp) return { err:"server_not_connected" };
  try{ return { result: await mcp.callTool(server, tool, input, { cache:false }) }; }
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
function https(u){ return /^https:\/\/[^\s"'<>]+$/.test(String(u || "")) ? String(u) : ""; }
// plain text -> the HTML Outlook keeps paragraphs with (only <p> and <br>, which its allowlist takes)
function toHtml(text){
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return String(text || "").replace(/\r\n?/g, "\n").split(/\n{2,}/).map(p => p.trim()).filter(Boolean).map(p => "<p>" + esc(p).replace(/\n/g, "<br>") + "</p>").join("");
}
// the draft's Outlook link, wherever the answer puts it
function linkIn(result, key){
  const tries = [];
  if(result && result.structuredContent) tries.push(result.structuredContent);
  if(result && result.payload && typeof result.payload === "object") tries.push(result.payload);
  for(const t of textsOf(result)){ try{ tries.push(JSON.parse(t)); }catch(e){} }
  for(const o of tries){ const v = o && (o[key] || (o.message && o.message[key]) || (o.item && o.item[key])); if(https(v)) return v; }
  const re = key === "webLink" ? /https:\/\/outlook\.(?:office|office365|live)\.com\/[^\s"'<>\\)]+/ : /https:\/\/[a-z0-9-]+\.sharepoint\.com\/[^\s"'<>\\)]+/i;
  for(const t of textsOf(result)){ const m = t.match(re); if(m) return m[0]; }
  return "";
}
// Saves a draft in Luke's Outlook Drafts folder. It never sends: he opens it, checks it and sends it himself.
async function saveOutlookDraft(mail){
  const r = await call(M365, "outlook_create_draft", { to:[mail.to], subject:mail.subject, body:toHtml(mail.body), bodyType:"html" });
  if(r.err) return { ok:false, msg:errText(M365, r.err, "save drafts in your Outlook") };
  if(r.result && r.result.isError) return { ok:false, msg:"Outlook didn't save the draft: " + (textsOf(r.result).join(" ").slice(0, 200) || "no reason given") + "." };
  return { ok:true, link:linkIn(r.result, "webLink") };
}

/* ---------- Word files, made and read in the page (no Claude, no outside service) ---------- */
const CRC_T = (() => { const t = new Uint32Array(256); for(let n = 0; n < 256; n++){ let c = n; for(let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(u8){ let c = 0xFFFFFFFF; for(let i = 0; i < u8.length; i++) c = CRC_T[(c ^ u8[i]) & 0xFF] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; }
// a zip of stored (uncompressed) files: [[name, Uint8Array], ...]
function zipStored(files){
  const enc = new TextEncoder(), parts = [], cen = []; let off = 0;
  for(const [name, data] of files){
    const nm = enc.encode(name), crc = crc32(data);
    const lh = new DataView(new ArrayBuffer(30));
    lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint16(6, 0x0800, true); lh.setUint16(8, 0, true);
    lh.setUint16(10, 0, true); lh.setUint16(12, 0x0021, true); lh.setUint32(14, crc, true); lh.setUint32(18, data.length, true);
    lh.setUint32(22, data.length, true); lh.setUint16(26, nm.length, true); lh.setUint16(28, 0, true);
    parts.push(new Uint8Array(lh.buffer), nm, data);
    const ch = new DataView(new ArrayBuffer(46));
    ch.setUint32(0, 0x02014b50, true); ch.setUint16(4, 20, true); ch.setUint16(6, 20, true); ch.setUint16(8, 0x0800, true); ch.setUint16(10, 0, true);
    ch.setUint16(12, 0, true); ch.setUint16(14, 0x0021, true); ch.setUint32(16, crc, true); ch.setUint32(20, data.length, true); ch.setUint32(24, data.length, true);
    ch.setUint16(28, nm.length, true); ch.setUint32(42, off, true);
    cen.push(new Uint8Array(ch.buffer), nm);
    off += 30 + nm.length + data.length;
  }
  const cenLen = cen.reduce((s, p) => s + p.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
  end.setUint32(12, cenLen, true); end.setUint32(16, off, true);
  const all = [...parts, ...cen, new Uint8Array(end.buffer)], out = new Uint8Array(all.reduce((s, p) => s + p.length, 0));
  let p = 0; for(const a of all){ out.set(a, p); p += a.length; }
  return out;
}
function xmlEsc(s){ return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, ""); }
// The first paragraph is the title (that's how the website news step reads it); blank lines start new paragraphs.
function buildDocx(title, body){
  const enc = new TextEncoder();
  const para = (text, bold) => "<w:p><w:r>" + (bold ? "<w:rPr><w:b/></w:rPr>" : "") +
    String(text).split("\n").map(l => "<w:t xml:space=\"preserve\">" + xmlEsc(l) + "</w:t>").join("<w:br/>") + "</w:r></w:p>";
  const paras = String(body || "").replace(/\r\n?/g, "\n").split(/\n{2,}/).map(p => p.trim()).filter(Boolean);
  const doc = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
    + "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>"
    + para(String(title || "").replace(/\s+/g, " ").trim(), true) + paras.map(p => para(p)).join("") + "<w:sectPr/></w:body></w:document>";
  const types = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
    + "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
    + "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>"
    + "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
    + "<Override PartName=\"/word/document.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/></Types>";
  const rels = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
    + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
    + "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"word/document.xml\"/></Relationships>";
  return zipStored([["[Content_Types].xml", enc.encode(types)], ["_rels/.rels", enc.encode(rels)], ["word/document.xml", enc.encode(doc)]]);
}
function toBase64(u8){ let s = ""; for(let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); }
// read one file out of a zip (stored, or deflated through the browser's own DecompressionStream)
async function unzipEntry(buf, wanted){
  const u8 = new Uint8Array(buf), dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  let eocd = -1;
  for(let i = u8.length - 22; i >= Math.max(0, u8.length - 65557); i--) if(dv.getUint32(i, true) === 0x06054b50){ eocd = i; break; }
  if(eocd < 0) return null;
  const count = dv.getUint16(eocd + 10, true); let p = dv.getUint32(eocd + 16, true);
  const dec = new TextDecoder();
  for(let k = 0; k < count && p + 46 <= u8.length; k++){
    if(dv.getUint32(p, true) !== 0x02014b50) return null;
    const method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true);
    const nl = dv.getUint16(p + 28, true), xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), lo = dv.getUint32(p + 42, true);
    const name = dec.decode(u8.subarray(p + 46, p + 46 + nl));
    if(name === wanted){
      if(dv.getUint32(lo, true) !== 0x04034b50) return null;
      const start = lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true);
      const data = u8.slice(start, start + csize);
      if(method === 0) return data;
      if(method === 8 && typeof DecompressionStream === "function")
        return new Uint8Array(await new Response(new Response(data).body.pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer());
      return null;
    }
    p += 46 + nl + xl + cl;
  }
  return null;
}
// the words of word/document.xml, one line per paragraph
function docxXmlText(xml){
  const ent = s => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, "\"").replace(/&apos;/g, "'").replace(/&#(\d+);/g, (m, n) => String.fromCharCode(+n)).replace(/&amp;/g, "&");
  return String(xml).split(/<\/w:p>/).map(p => {
    let s = ""; const re = /<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>|<w:(tab|br|cr)\b[^>]*\/>/g; let m;
    while((m = re.exec(p))) s += m[1] != null ? ent(m[1]) : m[2] === "tab" ? "\t" : "\n";
    return s;
  }).join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

/* ---------- website news draft: News > Internal Only on the Governance site ---------- */
// The website news step posts .docx files that sit directly in the News library; anything in Internal Only is never posted.
const NEWS_DRAFTS = /\/sites\/Governance\/News\/Internal Only\/?$/i;
function foldersIn(result){
  const out = [];
  const take = o => { if(Array.isArray(o)) o.forEach(take); else if(o && typeof o === "object"){ if(o.driveId && o.id) out.push(o); else for(const k of ["folders", "items", "value", "results"]) if(o[k]) take(o[k]); } };
  for(const t of textsOf(result)){ try{ take(JSON.parse(t)); }catch(e){ (t.match(/\{[^{}]*\}/g) || []).forEach(s => { try{ take(JSON.parse(s)); }catch(e2){} }); } }
  if(result && result.structuredContent) take(result.structuredContent);
  return out;
}
function decodedUrl(u){ try{ return decodeURIComponent(String(u || "")); }catch(e){ return String(u || ""); } }
function newsFileName(title, now){
  const slug = String(title || "news").normalize("NFKD").replace(/[^\w\s-]/g, "").trim().replace(/[\s_]+/g, "-").replace(/-+/g, "-").slice(0, 50) || "news";
  return "News_" + slug + "_" + ymd(now || today()) + ".docx";
}
async function saveNewsDraft(title, body){
  const f = await call(M365, "sharepoint_folder_search", { name:"Internal Only", limit:50 });
  if(f.err) return { ok:false, msg:errText(M365, f.err, "find the News folder in SharePoint") };
  const folder = foldersIn(f.result).find(x => NEWS_DRAFTS.test(decodedUrl(x.webUrl)));
  if(!folder) return { ok:false, wait:true, msg:"The News folder on the Governance site isn't set up yet. It's part of the website news setup after the Dec 14 meeting. Copy the post for now." };
  const file = newsFileName(title);
  const up = await call(M365, "sharepoint_upload_file", { driveId:folder.driveId, parentItemId:folder.id, filename:file, conflictBehavior:"rename", contentBase64:toBase64(buildDocx(title, body)) });
  if(up.err) return { ok:false, msg:errText(M365, up.err, "save files in SharePoint") };
  if(up.result && up.result.isError) return { ok:false, msg:"SharePoint didn't save it: " + (textsOf(up.result).join(" ").slice(0, 200) || "no reason given") + "." };
  return { ok:true, file, link:linkIn(up.result, "webUrl"), folder:https(folder.webUrl) };
}

/* ---------- small UI pieces ---------- */
function link(text, href){ const a = el("a", null, text); a.href = href; a.target = "_blank"; a.rel = "noopener"; return a; }
let uid = 0;
function field(label, input, hint){
  const w = el("label", "field"); w.append(el("span", null, label), input);
  if(hint){ const h = el("small", "cm-hint", hint); h.id = "cmh" + (++uid); input.setAttribute("aria-describedby", h.id); w.append(h); }
  return w;
}
function input(type, value, on){ const i = el("input"); i.type = type; i.value = value || ""; i.addEventListener("input", () => on(i.value)); return i; }
async function copyText(text, msg){
  let ok = false;
  try{ if(navigator.clipboard && navigator.clipboard.writeText){ await navigator.clipboard.writeText(text); ok = true; } }catch(e){}
  if(!ok){ try{ const t = el("textarea"); t.value = text; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0"; document.body.append(t); t.select(); ok = document.execCommand("copy"); t.remove(); }catch(e){} }
  if(msg){ msg.className = "msg " + (ok ? "ok" : "warn"); msg.textContent = ok ? "Copied." : "Couldn't copy here. Select the text and press Ctrl+C."; }
}
function copyBox(label, text, rows){
  const box = el("div", "cm-copy");
  const ta = el("textarea"); ta.readOnly = true; ta.value = text; ta.rows = rows || Math.min(12, text.split("\n").length + 1);
  ta.setAttribute("aria-label", label);
  const msg = el("p", "msg"); msg.setAttribute("aria-live", "polite");
  const b = el("button", "ghost", "Copy"); b.type = "button"; b.setAttribute("aria-label", "Copy " + label.toLowerCase());
  b.addEventListener("click", () => copyText(ta.value, msg));
  box.append(el("p", "cm-label", label), ta, el("div", "lic-acts"));
  box.lastChild.append(b, msg);
  return box;
}
// check: when set, the Save button stays off until the recipients have been checked (Luke: "verify before ever sending")
function emailBox(label, mail, check){
  const wrap = el("div", "cm-mail");
  wrap.append(el("p", "cm-label", label));
  const meta = el("p", "lic-meta"); meta.append(el("span", null, "To: " + mail.to), el("span", null, "Subject: " + mail.subject)); wrap.append(meta);
  const c = copyBox("Email text", mail.body, 9); c.firstChild.remove(); wrap.append(c);
  const missing = /\[notice text\]/.test(mail.body) || !String(mail.subject || "").trim();
  let ok = null;
  if(check){
    const l = el("label", "cm-confirm"); ok = el("input"); ok.type = "checkbox";
    l.append(ok, el("span", null, "I checked the recipients: only " + mail.to + " gets this."));
    wrap.append(l);
  }
  const acts = el("div", "lic-acts");
  const d = el("button", null, "Save as Outlook draft"); d.type = "button";
  const msg = el("p", "msg"); msg.setAttribute("aria-live", "polite");
  const sync = () => { d.disabled = missing || (ok && !ok.checked); };
  if(ok) ok.addEventListener("change", sync);
  sync();
  d.addEventListener("click", async () => {
    if(d.disabled) return;
    d.disabled = true; d.textContent = "Saving…"; msg.className = "msg"; msg.textContent = "";
    const r = await saveOutlookDraft(mail);
    d.textContent = "Save as Outlook draft";
    if(r.ok){
      msg.className = "msg ok"; msg.textContent = "Saved in your Outlook Drafts. Nothing has been sent: open it, check it and send it yourself. ";
      if(r.link) msg.append(link("Open the draft ↗", r.link));
      d.textContent = "Saved to Drafts";
    } else { msg.className = "msg bad"; msg.textContent = r.msg; sync(); }
  });
  acts.append(d);
  acts.append(el("span", "cm-hint", missing ? "Add the notice text and a title first." : "Saves a draft only. It never sends."));
  wrap.append(acts, msg);
  return wrap;
}
// a checklist whose ticks are kept in this browser, keyed by what it is for
function checklist(key, steps){
  const ul = el("ul", "cm-checks");
  const saved = cm.checks[key] || {};
  steps.forEach((s, i) => {
    const li = el("li"); const id = "cmc-" + key.replace(/[^A-Za-z0-9]/g, "-") + "-" + i;
    const cb = el("input"); cb.type = "checkbox"; cb.id = id; cb.checked = !!saved[i];
    const lab = el("label", null, typeof s === "string" ? s : s.text); lab.htmlFor = id;
    cb.addEventListener("change", () => {
      const cur = cm.checks[key] || (cm.checks[key] = {});
      if(cb.checked) cur[i] = new Date().toISOString(); else delete cur[i];
      if(!Object.keys(cur).length) delete cm.checks[key];
      save_(CHECK_KEY, cm.checks); li.classList.toggle("done", cb.checked); renderDue();
    });
    li.classList.toggle("done", cb.checked);
    li.append(cb, lab);
    if(s.link) li.append(" ", link(s.link[0] + " ↗", s.link[1]));
    ul.append(li);
  });
  return ul;
}
function checksDone(key, n){ const c = cm.checks[key] || {}; return Object.keys(c).length >= n; }

/* ---------- legal notice ---------- */
const LN_KINDS = [
  ["A", "Type A: notice of election"], ["B", "Type B: voting instructions and sample ballot"], ["C", "Type C: referendum notice"],
  ["D", "Type D: polling place and hours"], ["E", "Type E: absentee voting"],
  ["test", "Voting equipment public test (newspaper, Class 1)"], ["other", "Other newspaper notice (Class 1, 2 or 3)"],
];
function electionChoice(){
  const v = cm.draft.lnElection;
  if(v === "special"){ const d = fromIso(cm.draft.lnSpecial); return d ? { key:"special-" + iso(d), kind:"special", name:"Special election", slug:"Special-Election", date:d } : null; }
  return upcomingElections(today(), 3).find(e => e.key === v) || null;
}
function noticeSteps(p){
  const types = p.types.join(" and ");
  const steps = [
    { text:"Draft the " + types + " notice (WEC's notice templates)", link:["WEC notices", COMM.wecNoticesUrl] },
    { text:"Save " + p.types.map(t => noticeFile(p.election, t)).join(" and ") + " in Elections > Election Notices > " + noticeFolder(p.election), link:["Election Notices", COMM.electionNoticesUrl] },
    "Post it on the Town Hall bulletin board",
    "Post it on winchesterwi.com",
    "Leave courtesy copies at the library and the Recycling Station",
    "Sign and file the Affidavit of Posting (s. 985.02(2)(d))",
  ];
  if(p.types.includes("B")) steps.splice(4, 0, "Post Type B at the polling place with two sample ballots");
  if(p.county) steps.unshift("Answer the Vilas County Clerk's email confirming the Type D details");
  if(p.types.includes("A")) steps.push("Let the board know it's posted (" + COMM.board + ")");
  return steps;
}
function planCard(p, now, refOn){
  const card = el("article", "lic-card cm-plan");
  const types = p.types.slice(); if(refOn && p.ifRef) for(const t of p.ifRef) if(!types.includes(t)) types.push(t);
  const top = el("div", "lic-top");
  top.append(el("h4", "lic-who", types.map(t => TYPES[t].name).join(", ") + " for the " + p.election.name.toLowerCase()));
  const late = p.postBy < now;
  const due = el("span", "chip " + (late ? "bad" : daysFrom(now, p.postBy) <= 14 ? "warn" : ""), (late ? "Was due " : "Post by ") + fmt(p.postBy) + " (" + rel(p.postBy, now) + ")");
  top.append(due); card.append(top);
  const ul = el("ul", "cm-facts");
  for(const t of types) ul.append(el("li", null, TYPES[t].name + ": " + TYPES[t].what));
  if(iso(p.statute) !== iso(p.postBy)) ul.append(el("li", null, "Statutory publication date: " + fmt(p.statute) + ". Because Winchester posts instead of publishing, post by " + fmt(p.postBy) + "."));
  ul.append(el("li", null, "Rule: " + p.cite + ". " + (p.note || "")));
  card.append(ul);
  const key = "ln-" + p.election.key + "-" + p.types.join("");
  card.append(el("p", "cm-label", "Checklist"), checklist(key, noticeSteps(Object.assign({}, p, { types }))));
  return card;
}
function renderLegal(box){
  const now = today(), dr = cm.draft;
  const form = el("div", "lic-pay cm-form");
  const fs = el("fieldset"); fs.append(el("legend", null, "1. What kind of notice?"));
  for(const [k, label] of LN_KINDS){
    const l = el("label"); const r = el("input"); r.type = "radio"; r.name = "cm-kind"; r.value = k; r.checked = dr.lnKind === k;
    r.addEventListener("change", () => { dr.lnKind = k; saveDraft(); renderView(); });
    l.append(r, el("span", null, label)); fs.append(l);
  }
  form.append(fs); box.append(form);
  if(!dr.lnKind){ box.append(el("p", "lic-empty", "Pick a kind of notice to see its dates, where it goes and who to contact.")); return; }

  if(dr.lnKind === "other") return renderOtherNotice(box, now);

  // 2. which election
  const f2 = el("div", "lic-pay cm-form");
  const sel = el("select"); sel.append(new Option("Choose an election", ""));
  for(const e of upcomingElections(now, 3)) sel.append(new Option(electionLabel(e), e.key, false, dr.lnElection === e.key));
  sel.append(new Option("Special election (enter the date)", "special", false, dr.lnElection === "special"));
  sel.addEventListener("change", () => { dr.lnElection = sel.value; saveDraft(); renderView(); });
  const row = el("div", "row"); row.append(field("2. Which election?", sel));
  if(dr.lnElection === "special") row.append(field("Special election date", input("date", dr.lnSpecial, v => { dr.lnSpecial = v; saveDraft(); renderResult(); })));
  f2.append(row);
  if(dr.lnKind !== "test"){
    const l = el("label", "ag-check"); const cb = el("input"); cb.type = "checkbox"; cb.checked = !!dr.lnRef;
    cb.addEventListener("change", () => { dr.lnRef = cb.checked; saveDraft(); renderResult(); });
    l.append(cb, el("span", null, "This election has a town referendum question")); f2.append(l);
  } else {
    f2.append(field("Test date (if set)", input("date", dr.testDate, v => { dr.testDate = v; saveDraft(); renderResult(); }), "The test is held no more than 10 days before the election."));
  }
  box.append(f2);
  const out = el("div", "cm-result"); out.id = "cmResult"; out.setAttribute("aria-live", "polite"); box.append(out);
  renderResult();
}
function renderResult(){
  const out = $("#cmResult"); if(!out) return;
  out.textContent = "";
  const now = today(), dr = cm.draft, e = electionChoice();
  if(!e){ out.append(el("p", "lic-empty", dr.lnElection === "special" ? "Enter the special election date." : "Choose the election.")); return; }
  if(dr.lnKind === "test") return out.append(testCard(e, now));
  const plans = noticePlan(e).filter(p => p.types.includes(dr.lnKind) || (dr.lnRef && p.ifRef && p.ifRef.includes(dr.lnKind)));
  if(!plans.length){
    const msg = dr.lnKind === "C" ? "Type C is only needed when there's a referendum question. Tick the referendum box above if there is one."
      : TYPES[dr.lnKind].name + " isn't one of Winchester's notices for the " + e.name.toLowerCase() + ". " + (e.kind === "partisanPrimary" ? "Vilas County publishes the fall notices." : "Check WEC's calendar for this election.");
    out.append(el("p", "msg warn", msg));
  }
  for(const p of plans) out.append(planCard(p, now, dr.lnRef));
  out.append(contactCard(e));
}
function contactCard(e){
  const c = el("article", "lic-card");
  c.append(el("h4", "lic-who", "Where it goes and who to tell"));
  const ul = el("ul", "cm-facts");
  for(const w of POST_WHERE) ul.append(el("li", null, w));
  ul.append(el("li", null, "Use the same method for every notice of one election; switching methods takes a notice by the old method first (s. 10.05)."));
  ul.append(el("li", null, "Newspaper: not needed for Types A to E, since Winchester posts. The voting equipment test notice does go in " + COMM.paper.name + "."));
  if(e.kind === "partisanPrimary" || e.kind === "general") ul.append(el("li", null, COMM.county.name + " (" + COMM.county.who + ", " + COMM.county.email + ") publishes the county's combined notices and asks clerks to confirm the Type D details."));
  ul.append(el("li", null, "Board: " + COMM.board + " (you emailed them when the April Type A went up)."));
  c.append(ul);
  const l = el("p", "help"); l.append("Saved notices: ", link("Elections > Election Notices ↗", COMM.electionNoticesUrl)); c.append(l);
  return c;
}
function testCard(e, now){
  const c = el("article", "lic-card cm-plan");
  c.append(el("h4", "lic-who", "Voting equipment public test for the " + e.name.toLowerCase()));
  const first = add(e.date, -10), last = add(e.date, -1);
  const ul = el("ul", "cm-facts");
  ul.append(el("li", null, "Hold the test between " + fmt(first) + " and " + fmt(last) + " (no more than 10 days before the election, s. 5.84(1))."));
  ul.append(el("li", null, "Class 1 notice in " + COMM.paper.name + " at least 48 hours before the test (s. 5.84(1), s. 985.07(1)). The paper prints Tuesdays and Fridays."));
  c.append(ul);
  const td = fromIso(cm.draft.testDate);
  if(!td){ c.append(el("p", "lic-empty", "Enter the test date to see which edition to use and when to email Heather.")); return c; }
  if(td < first || td > last){ c.append(el("p", "msg bad", fmt(td) + " is outside the window. The test has to be between " + fmt(first) + " and " + fmt(last) + ".")); return c; }
  const ed = testNotice(td), by = emailBy(ed, cm.set.cushion);
  const fx = el("div", "lic-meta");
  fx.append(el("span", null, "Edition: " + fmt(ed)), el("span", null, "Email Heather by " + fmt(by) + " (" + rel(by, now) + ")"));
  c.append(fx, el("p", "cm-hint", "The paper's deadline is 5 p.m.: the Wednesday before a Tuesday paper, the Monday before a Friday paper, and earlier around holidays."));
  if(by < now) c.append(el("p", "msg bad", "The email date for that edition has passed. Ask Heather whether it can still run, or move the test later in the window."));
  const text = "NOTICE OF PUBLIC TEST OF ELECTRONIC VOTING EQUIPMENT\n\nNotice is hereby given that the public test of the electronic voting equipment to be used at the " + e.name + " on " + fmt(e.date, true) + " will be held on " + fmt(td, true) + " at [time] at the Winchester Town Hall, 7228 CTH W. The test is open to the public.\n\nLuke Huybrecht, Clerk\nTown of Winchester";
  c.append(el("p", "cm-hint", "The notice text below is a starting point for you to check against WEC's wording."));
  c.append(emailBox("Email to " + COMM.paper.who + ", " + COMM.paper.name, paperEmail("Public test of voting equipment", [ed], 1, text)));
  c.append(el("p", "cm-label", "Checklist"), checklist("test-" + e.key, [
    "Set the test date and time", "Email the notice to Heather", "Check the proof Heather sends back", "Confirm it ran in the " + fmt(ed) + " edition",
    "Post a copy on the Town Hall bulletin board and winchesterwi.com", "Hold the test and file the results",
  ]));
  return c;
}
function renderOtherNotice(box, now){
  const dr = cm.draft;
  const f = el("div", "lic-pay cm-form");
  const sel = el("select");
  for(const [v, t] of [["1", "Class 1 (one insertion)"], ["2", "Class 2 (two insertions, a week apart)"], ["3", "Class 3 (three insertions, a week apart)"]]) sel.append(new Option(t, v, false, dr.ocClass === v));
  sel.addEventListener("change", () => { dr.ocClass = sel.value; if(sel.value !== "1") dr.ocMode = "event"; saveDraft(); renderView(); });
  const row = el("div", "row");
  row.append(field("Class", sel, "The statute that requires the notice says which class."));
  row.append(field("What it's for", input("text", dr.ocTitle, v => { dr.ocTitle = v; saveDraft(); renderOther(); })));
  f.append(row);
  const row2 = el("div", "row");
  if(dr.ocClass === "1"){
    const m = el("select");
    m.append(new Option("Must be published by", "by", false, dr.ocMode !== "event"), new Option("At least a week before an event on", "event", false, dr.ocMode === "event"));
    m.addEventListener("change", () => { dr.ocMode = m.value; saveDraft(); renderOther(); });
    row2.append(field("Timing", m));
  }
  row2.append(field(dr.ocClass === "1" && dr.ocMode !== "event" ? "Date" : "Event date (hearing, meeting)", input("date", dr.ocDate, v => { dr.ocDate = v; saveDraft(); renderOther(); })));
  f.append(row2);
  const ta = el("textarea"); ta.rows = 5; ta.value = dr.lnText || "";
  ta.addEventListener("input", () => { dr.lnText = ta.value; saveDraft(); renderOther(); });
  f.append(field("Notice text (paste it here to build the email)", ta));
  box.append(f);
  const out = el("div", "cm-result"); out.id = "cmOther"; out.setAttribute("aria-live", "polite"); box.append(out);
  renderOther();
}
function renderOther(){
  const out = $("#cmOther"); if(!out) return; out.textContent = "";
  const dr = cm.draft, now = today(), dt = fromIso(dr.ocDate), cls = +dr.ocClass || 1;
  if(!dt){ out.append(el("p", "lic-empty", "Enter the date to see the editions and when to email Heather.")); return; }
  const mode = cls === 1 && dr.ocMode !== "event" ? "by" : "event";
  const eds = insertions(cls, dt, mode), by = emailBy(eds[0], cm.set.cushion);
  const c = el("article", "lic-card cm-plan");
  const top = el("div", "lic-top"); top.append(el("h4", "lic-who", "Class " + cls + " notice" + (dr.ocTitle ? ": " + dr.ocTitle : "")));
  top.append(el("span", "chip " + (by < now ? "bad" : daysFrom(now, by) <= 7 ? "warn" : ""), "Email Heather by " + fmt(by) + " (" + rel(by, now) + ")")); c.append(top);
  const ul = el("ul", "cm-facts");
  ul.append(el("li", null, (eds.length > 1 ? "Editions: " : "Edition: ") + eds.map(d => fmt(d)).join(", ")));
  ul.append(el("li", null, mode === "event" ? "Last insertion at least one week before " + fmt(dt) + " (s. 985.01(1m))." : "Runs on or before " + fmt(dt) + "."));
  ul.append(el("li", null, "Deadline is 5 p.m. that day (the Wednesday before a Tuesday paper, the Monday before a Friday paper; earlier around holidays)."));
  c.append(ul);
  if(by < now) c.append(el("p", "msg bad", "That email date has passed. Ask Heather whether a later edition still works."));
  c.append(emailBox("Email to " + COMM.paper.who + ", " + COMM.paper.name, paperEmail(dr.ocTitle, eds, cls, dr.lnText)));
  c.append(el("p", "cm-label", "Checklist"), checklist("other-" + cls + "-" + iso(dt) + "-" + (dr.ocTitle || "").slice(0, 30), [
    "Email the notice to Heather", "Check the proof Heather sends back", ...eds.map(d => "Confirm it ran on " + fmt(d)),
    "Save the notice PDF in Governance > Notices", "File the bill when it comes",
  ]));
  out.append(c);
}

/* ---------- local posting ---------- */
const CHANNELS = [
  ["web", "Website news post (winchesterwi.com)"], ["sign", "Roadside LED sign"], ["text", "TextMyGov text alert"],
  ["email", "Email to the board (townboard@)"], ["column", "Town News column (Lakeland Times)"], ["board", "Town Hall bulletin board"], ["courtesy", "Library and Recycling Station"],
];
function renderLocal(box){
  const dr = cm.draft;
  const f = el("div", "lic-pay cm-form");
  f.append(field("Title", input("text", dr.lpTitle, v => { dr.lpTitle = v; saveDraft(); renderLocalOut(); })));
  const body = el("textarea"); body.rows = 5; body.value = dr.lpBody;
  body.addEventListener("input", () => { dr.lpBody = body.value; saveDraft(); renderLocalOut(); });
  f.append(field("Full message (website, email, bulletin board)", body));
  const short = el("textarea"); short.rows = 2; short.value = dr.lpShort;
  short.addEventListener("input", () => { dr.lpShort = short.value; saveDraft(); renderLocalOut(); });
  f.append(field("Short version (roadside sign and text alert)", short, "Keep it short enough to read while driving past."));
  const row = el("div", "row");
  row.append(field("Start", input("date", dr.lpStart, v => { dr.lpStart = v; saveDraft(); renderLocalOut(); })));
  row.append(field("Take down", input("date", dr.lpEnd, v => { dr.lpEnd = v; saveDraft(); renderLocalOut(); }), "Leave blank to use " + cm.set.signDays + " days after the start."));
  f.append(row);
  const fs = el("fieldset"); fs.append(el("legend", null, "Where should it go?"));
  for(const [k, label] of CHANNELS){
    const l = el("label"); const cb = el("input"); cb.type = "checkbox"; cb.checked = !!dr.lpCh[k];
    cb.addEventListener("change", () => { dr.lpCh[k] = cb.checked; saveDraft(); renderLocalOut(); });
    l.append(cb, el("span", null, label)); fs.append(l);
  }
  f.append(fs);
  box.append(f);
  const out = el("div", "cm-result"); out.id = "cmLocal"; out.setAttribute("aria-live", "polite"); box.append(out);
  renderLocalOut();
}
function postKey(){ const d = cm.draft; return "lp-" + (d.lpStart || "nodate") + "-" + (d.lpTitle || "untitled").slice(0, 30); }
function smsInfo(s){ const n = s.length; return n + " characters" + (n > 160 ? ", " + Math.ceil(n / 153) + " text messages" : ", 1 text message"); }
function newsBox(title, body){
  const acts = el("div", "lic-acts");
  const b = el("button", null, "Save as a draft post"); b.type = "button";
  const msg = el("p", "msg"); msg.setAttribute("aria-live", "polite");
  b.disabled = !String(title || "").trim() || !String(body || "").trim();
  b.addEventListener("click", async () => {
    if(b.disabled) return;
    b.disabled = true; b.textContent = "Saving…"; msg.className = "msg"; msg.textContent = "";
    const r = await saveNewsDraft(title, body);
    b.textContent = "Save as a draft post";
    if(r.ok){
      msg.className = "msg ok"; msg.textContent = "Saved as " + r.file + " in News > Internal Only. It's not on the website. Move it up into News when you want it posted. ";
      if(r.link) msg.append(link("Open the file ↗", r.link)); else if(r.folder) msg.append(link("Open the folder ↗", r.folder));
      b.textContent = "Saved";
    } else { msg.className = "msg " + (r.wait ? "warn" : "bad"); msg.textContent = r.msg; b.disabled = false; }
  });
  acts.append(b, el("span", "cm-hint", b.disabled ? "Add a title and message first." : "Saves a draft only. It never posts."));
  const w = el("div"); w.append(acts, msg); return w;
}
function renderLocalOut(){
  const out = $("#cmLocal"); if(!out) return; out.textContent = "";
  const dr = cm.draft, chosen = CHANNELS.filter(([k]) => dr.lpCh[k]);
  if(!dr.lpTitle && !dr.lpBody){ out.append(el("p", "lic-empty", "Type a title and message, then pick where it goes.")); return; }
  if(!chosen.length){ out.append(el("p", "lic-empty", "Pick at least one place for it to go.")); return; }
  const start = fromIso(dr.lpStart), end = fromIso(dr.lpEnd) || (start ? add(start, cm.set.signDays) : null);
  const short = (dr.lpShort || dr.lpTitle || "").trim(), full = (dr.lpTitle ? dr.lpTitle + "\n\n" : "") + (dr.lpBody || "");
  const key = postKey();
  for(const [k, label] of chosen){
    const c = el("article", "lic-card"); c.append(el("h4", "lic-who", label));
    if(k === "web"){
      c.append(el("p", "cm-hint", "Saves the post as a Word file in News > Internal Only on the Governance site. Nothing from that folder goes on the website. When it reads right, move it up into the News folder and the website news step posts it, with no credits."));
      c.append(copyBox("Website post", full));
      c.append(newsBox(dr.lpTitle, dr.lpBody));
      c.append(checklist(key + "-web", ["Post it on winchesterwi.com", "Take it down" + (end ? " on " + fmt(end) : " when it's over")]));
    } else if(k === "sign"){
      const t = short.toUpperCase();
      c.append(el("p", "lic-meta", t.length + " characters"));
      c.append(copyBox("Sign text", t, 3));
      c.append(checklist(key + "-sign", ["Load it on the sign from the town desktop", "Check it's scrolling by the road", "Remove it" + (end ? " on " + fmt(end) : "")]));
    } else if(k === "text"){
      c.append(el("p", "lic-meta", smsInfo(short)));
      c.append(copyBox("Text alert", short, 3));
      const acts = el("div", "lic-acts");
      const tmg = cm.set.textmygovUrl || COMM.textmygovUrl;
      if(/^https:\/\//.test(tmg)) acts.append(link("Open TextMyGov ↗", tmg));
      else acts.append(el("span", "cm-hint", "Add your TextMyGov sign-in page under Settings to get an Open button here."));
      c.append(acts);
      c.append(checklist(key + "-text", ["Send it from TextMyGov to WINCHESTER subscribers"]));
    } else if(k === "email"){
      c.append(el("p", "cm-hint", "Saves a draft in your Outlook only after you tick that you checked the recipients. You send it from Outlook yourself."));
      c.append(emailBox("Email to the board", { to:COMM.board, subject:dr.lpTitle || "", body:dr.lpBody || "" }, true));
      c.append(checklist(key + "-email", ["Check the recipients", "Send it from Outlook to " + COMM.board]));
    } else if(k === "column"){
      c.append(el("p", "cm-hint", "Columns are due to " + COMM.column + " by 3 p.m. on the Tuesday of the week before the paper, 450 words at most. If no Thanks reply comes by noon Wednesday, call 715-356-5236."));
      c.append(copyBox("Column item", full));
      c.append(checklist(key + "-column", ["Add it to the next Town News column"]));
    } else if(k === "board"){
      c.append(checklist(key + "-board", ["Print and post it on the Town Hall bulletin board", "Take it down" + (end ? " on " + fmt(end) : "")]));
    } else if(k === "courtesy"){
      c.append(checklist(key + "-courtesy", ["Leave a copy at the library", "Leave a copy at the Recycling Station"]));
    }
    out.append(c);
  }
}

/* ---------- agenda ---------- */
function renderAgenda(box){
  const c = el("article", "lic-card");
  c.append(el("h4", "lic-who", "Agenda distribution"));
  c.append(el("p", "lic-text", "The Agenda tab emails the agenda in Next Meeting to the board (with a test to you first if you like) and makes one print set holding every copy. GitHub does the sending, so it uses no credits."));
  const acts = el("div", "lic-acts"); const b = el("button", null, "Open the Agenda tab"); b.type = "button";
  b.addEventListener("click", () => { location.hash = "agenda"; });
  acts.append(b); c.append(acts);
  box.append(c);
}

/* ---------- what's due (election notices in the next 120 days) ---------- */
function dueItems(now){
  now = now || today(); const out = [];
  for(const e of upcomingElections(add(now, -400), 4)){
    for(const p of noticePlan(e)){
      const d = daysFrom(now, p.postBy);
      if(d < -14 || d > 120) continue;
      const key = "ln-" + e.key + "-" + p.types.join("");
      const n = noticeSteps(p).length;
      out.push({ p, e, d, done:checksDone(key, n) });
    }
  }
  return out.sort((a, b) => a.p.postBy - b.p.postBy);
}
function renderDue(){
  const box = $("#cmDue"); if(!box) return; box.textContent = "";
  const now = today(), items = dueItems(now).filter(x => !(x.done && x.d < 0));
  box.append(el("h3", null, "Election notices coming up"));
  if(!items.length){ box.append(el("p", "lic-empty", "No election notices due in the next 120 days.")); return; }
  const ul = el("ul", "cm-due");
  for(const x of items){
    const li = el("li", x.done ? "done" : x.d < 0 ? "late" : x.d <= 14 ? "soon" : "");
    const when = el("span", "cm-when", fmt(x.p.postBy)); li.append(when);
    li.append(el("span", "grow", x.p.types.map(t => TYPES[t].name).join(", ") + " for the " + x.e.name.toLowerCase() + " (" + fmt(x.e.date) + ")" + (x.e.ifNeeded ? ", if a primary is needed" : "")));
    li.append(el("span", "chip " + (x.done ? "ok" : x.d < 0 ? "bad" : x.d <= 14 ? "warn" : ""), x.done ? "Done" : x.d < 0 ? "Overdue" : rel(x.p.postBy, now)));
    const b = el("button", "ghost", "Open"); b.type = "button"; b.setAttribute("aria-label", "Open " + x.p.types.join(" and ") + " for the " + x.e.name.toLowerCase());
    b.addEventListener("click", () => { cm.draft.lnKind = x.p.types[0]; cm.draft.lnElection = x.e.key; saveDraft(); setView("legal"); const r = $("#cmResult"); if(r) r.scrollIntoView({ block:"start" }); });
    li.append(b); ul.append(li);
  }
  box.append(ul);
  box.append(el("p", "help", "Your Outlook calendar also has these deadlines with a reminder a week ahead. Ticking every step of a notice's checklist marks it Done here."));
}

/* ---------- "What document are you working with?" ----------
   Pick the kind of document, or choose the file and the page reads its name and first pages right here
   (nothing is uploaded, no Claude credits), then shows what notice or communication it needs.
   Sources: Luke's "Public Notice Requirements" table (as of July 1, 2020), his "Meeting Notice Requirements"
   guide (statutes checked May 2026), Wis. Stat. 19.84, 60.47, 60.80, 65.90, 985.02(2), and Res. 2026-05. */
const STAR = "Publishing it in the paper, posting it in 3 public places, or posting it in 1 public place plus the town website all count (s. 985.02(2)).";
const DOC_TYPES = {
  agenda:   { name:"Meeting agenda (notice of a meeting)", src:"Wis. Stat. 19.84; 2020 notice table; Res. 2026-05",
              need:["Post it at least 24 hours before the meeting, not counting Sundays and holidays (2 hours only for good cause).", "Post it on the Town Hall bulletin board and winchesterwi.com (Res. 2026-05); the library and Recycling Station copies are courtesy copies.", "No newspaper notice is needed."],
              acts:[["agenda"], ["local", ["web", "board", "courtesy"]]] },
  quorum:   { name:"Notice of a possible quorum", src:"Wis. Stat. 19.84; 2020 notice table",
              need:["Post it at least 24 hours before, the same as a meeting notice, in the official places.", "No newspaper notice is needed."], acts:[["local", ["web", "board", "courtesy"]]] },
  minutes:  { name:"Town Board minutes", src:"2020 notice table",
              need:["No publication is required.", "Post them on the website once the board approves them."], acts:[["local", ["web"]]] },
  ordinance:{ name:"Ordinance", src:"Wis. Stat. 60.80; 2020 notice table",
              need:["Within 30 days of adoption, publish it as a Class 1 notice or post it in 3 public places with an affidavit of posting.", "It takes effect the day after it is published or posted.", "An ordinance with a forfeiture must be published in the paper; posting doesn't count."],
              acts:[["other", { cls:"1", mode:"by", plus:30, label:"Adopted on" }], ["local", ["board", "web", "courtesy"]]] },
  resolution:{ name:"Town Board resolution", src:"Wis. Stat. 60.80; 2020 notice table",
              need:["Within 30 days of adoption, publish it as a Class 1 notice or post it in 3 public places with an affidavit of posting.", "Resolutions that only approve borrowing (obligations) are exempt."],
              acts:[["other", { cls:"1", mode:"by", plus:30, label:"Adopted on" }], ["local", ["board", "web", "courtesy"]]] },
  budget:   { name:"Budget hearing notice", src:"Wis. Stat. 65.90(3)(a); 2020 notice table",
              need:["Post it in 3 public places at least 15 days before the hearing.", "No newspaper notice is needed.", "If the same notice calls a special town meeting of electors, that part is a Class 2 notice 15 to 20 days before. " + STAR],
              acts:[["local", ["board", "web", "courtesy"]]] },
  bid:      { name:"Bid request (public works contract)", src:"Wis. Stat. 60.47(2)(b); 2020 notice table",
              need:["$5,000 to $25,000: a Class 1 notice before the contract is signed.", "Over $25,000: a Class 2 notice before the bids are opened.", STAR],
              acts:[["other", { cls:"2", mode:"event", label:"Bid opening" }]] },
  bor:      { name:"Board of Review notice", src:"2020 notice table; May 2026 notice guide",
              need:["A Class 1 notice at least 15 days before the first session, or 30 days in a revaluation year (2027 is one).", "Your two guides disagree: the May 2026 guide says newspaper plus 3-place posting plus the Town Hall door, and the 2020 table says the newspaper isn't required. Worth checking before you rely on posting alone."],
              acts:[["other", { cls:"1", mode:"by", minus:15, label:"First session" }], ["local", ["board", "web"]]] },
  openbook: { name:"Open Book notice", src:"2020 notice table",
              need:["A Class 1 notice at least 15 days before Open Book.", STAR],
              acts:[["other", { cls:"1", mode:"by", minus:15, label:"Open Book date" }], ["local", ["board", "web"]]] },
  annualmtg:{ name:"Annual town meeting", src:"2020 notice table",
              need:["No notice is needed if it's held on the third Tuesday of April at the usual place and time.", "Otherwise it's a Class 2 notice 15 to 20 days before. " + STAR],
              acts:[["other", { cls:"2", mode:"event", label:"Meeting date" }], ["local", ["board", "web"]]] },
  specialmtg:{ name:"Special town meeting of electors", src:"2020 notice table",
              need:["A Class 2 notice 15 to 20 days before. " + STAR],
              acts:[["other", { cls:"2", mode:"event", label:"Meeting date" }], ["local", ["board", "web", "courtesy"]]] },
  alcohol:  { name:"Alcohol license application", src:"2020 notice table",
              need:["Publish it once in the paper, best at least a week before the meeting that grants it.", "The application has to be on file 15 days before the license is granted."],
              acts:[["other", { cls:"1", mode:"event", label:"Board meeting" }]] },
  hearing:  { name:"Other public hearing", src:"2020 notice table",
              need:["The statute that calls the hearing sets the class, usually Class 1 or Class 2. Check it before sending."],
              acts:[["other", { cls:"1", mode:"event", label:"Hearing date" }], ["local", ["board", "web"]]] },
  A:{ name:"Type A election notice", election:true, src:"WEC election notices", need:["Opens the Type A plan for that election."], acts:[["legal", "A"]] },
  B:{ name:"Type B notice or sample ballot", election:true, src:"WEC election notices", need:["Opens the Type B plan for that election."], acts:[["legal", "B"]] },
  C:{ name:"Type C referendum notice", election:true, src:"WEC election notices", need:["Opens the Type C plan for that election."], acts:[["legal", "C"]] },
  D:{ name:"Type D polling place and hours", election:true, src:"WEC election notices", need:["Opens the Type D plan for that election."], acts:[["legal", "D"]] },
  E:{ name:"Type E absentee voting", election:true, src:"WEC election notices", need:["Opens the Type E plan for that election."], acts:[["legal", "E"]] },
  test:{ name:"Public test of voting equipment", src:"Wis. Stat. 5.84(1)", need:["Opens the public test plan, which works out the newspaper date."], acts:[["legal", "test"]] },
  news:{ name:"Announcement or news item", src:"No statute", need:["No legal notice is needed. Share it where people will see it."], acts:[["local", ["web", "sign", "text", "board"]]] },
};
// filename rules weigh more than words in the document; "head" is checked in the first few hundred characters
const DETECT = [
  { k:"agenda", name:/^agenda[ _-]/i, head:/^\W*AGENDA\b|MEETING AGENDA\b|\bAGENDA (FOR )?(THE )?(REGULAR|SPECIAL)\b/, w:4 },
  { k:"minutes", name:/^minutes[ _-]/i, head:/MEETING MINUTES\b|^\W*MINUTES\b|\bMINUTES OF THE\b/, w:4 },
  { k:"quorum", name:/quorum/i, head:/NOTICE OF (A )?(POSSIBLE )?QUORUM/, w:6 },
  { k:"ordinance", name:/^ordinance/i, head:/ORDINANCE NO\b/, w:5 },
  { k:"resolution", name:/^resolution/i, head:/RESOLUTION NO\b/, w:5 },
  { k:"budget", name:/budget/i, head:/BUDGET[\s\S]{0,200}HEARING|HEARING[\s\S]{0,200}BUDGET/, w:5 },
  { k:"test", name:/public[-_ ]test/i, head:/PUBLIC TEST/, w:5 },
  { k:"A", name:/type[-_ ]?a(?![a-z0-9])/i, head:/NOTICE OF (THE )?(SPRING |GENERAL |PARTISAN |SPECIAL )?(ELECTION|PRIMARY)/, w:4, nw:7 },
  { k:"B", name:/sample[-_ ]ballot|type[-_ ]?b(?![a-z0-9])/i, head:/SAMPLE BALLOT|OFFICIAL BALLOT/, w:4, nw:7 },
  { k:"C", name:/referendum|type[-_ ]?c(?![a-z0-9])/i, head:/REFERENDUM/, w:4, nw:7 },
  { k:"D", name:/polling|type[-_ ]?d(?![a-z0-9])/i, head:/POLLING (HOURS|PLACE)/, w:5, nw:7 },
  { k:"E", name:/absentee|type[-_ ]?e(?![a-z0-9])/i, head:/ABSENTEE/, w:4, nw:7 },
  { k:"bor", name:/board[-_ ]of[-_ ]review|(^|[_-])BOR([_-]|$)/i, head:/BOARD OF REVIEW/, w:5 },
  { k:"openbook", name:/open[-_ ]book/i, head:/OPEN BOOK/, w:5 },
  { k:"specialmtg", name:/special[-_ ]town[-_ ]meeting/i, head:/SPECIAL TOWN MEETING OF (THE )?ELECTORS/, w:4 },
  { k:"annualmtg", name:/annual[-_ ](town[-_ ])?meeting/i, head:/ANNUAL (TOWN )?MEETING/, w:4 },
  { k:"bid", name:/(^|[_-])(bids?|rfp)([_-]|$)/i, head:/REQUEST FOR (BIDS|PROPOSALS)|INVITATION TO BID|NOTICE TO BIDDERS|ADVERTISEMENT FOR BIDS/, w:5 },
  { k:"alcohol", name:/liquor|alcohol|beer|(^|[_-])malt/i, head:/FERMENTED MALT|INTOXICATING LIQUOR|ALCOHOL BEVERAGE/, w:5 },
  { k:"hearing", name:/hearing/i, head:/PUBLIC HEARING/, w:3 },
  { k:"news", name:/revaluation|news|press|announce/i, head:/PRESS RELEASE|NOTICE OF MUNICIPAL REVALUATION/, w:3 },
];
const MONTHS = ["JANUARY","FEBRUARY","MARCH","APRIL","MAY","JUNE","JULY","AUGUST","SEPTEMBER","OCTOBER","NOVEMBER","DECEMBER"];
function detectDoc(name, text){
  name = String(name || ""); const T = String(text || "").replace(/\s+/g, " ").trim().toUpperCase(), head = T.slice(0, 400);
  const score = {}, why = {};
  const hit = (k, n, r) => { score[k] = (score[k] || 0) + n; (why[k] = why[k] || []).push(r); };
  for(const r of DETECT){
    if(r.name.test(name)) hit(r.k, r.nw || 6, "the file name");
    if(r.head.test(head)) hit(r.k, r.w, "its heading");
  }
  const ranked = Object.keys(score).sort((a, b) => score[b] - score[a] || DETECT.findIndex(r => r.k === a) - DETECT.findIndex(r => r.k === b))
    .map(k => ({ k, score:score[k], why:why[k] }));
  let date = null, dateFrom = "";
  const m = name.match(/(20\d\d)(\d\d)(\d\d)(?!\d)/);
  if(m && +m[2] >= 1 && +m[2] <= 12 && +m[3] >= 1 && +m[3] <= 31){ date = D(+m[1], +m[2], +m[3]); dateFrom = "the file name"; }
  if(!date){ const t = T.match(new RegExp("\\b(" + MONTHS.join("|") + ")\\s+(\\d{1,2}),?\\s+(20\\d\\d)\\b")); if(t){ date = D(+t[3], MONTHS.indexOf(t[1]) + 1, +t[2]); dateFrom = "the document"; } }
  return { ranked, date, dateFrom, draft:/draft|not[-_ ]adopted/i.test(name), forfeiture:/FORFEIT/.test(T), title:docTitle(name, text) };
}
const LETTERHEAD = /^(town of winchester( vilas county, wisconsin)?|town of winchester, vilas county, wisconsin|7228 cth w.*|winchester, wi 54557.*|winchesterwi\.com.*|vilas county)$/i;
function docTitle(name, text){
  const lines = String(text || "").split("\n").map(s => s.replace(/\s+/g, " ").trim()).filter(s => s && !LETTERHEAD.test(s));
  let t = "";
  const tc = l => l !== l.toUpperCase() ? l : l.toLowerCase().replace(/(^|[\s(&-])([a-z])/g, (m, a, b) => a + b.toUpperCase()).replace(/ (Of|The|And|For|In|On|At|To|A)\b/g, w => w.toLowerCase());
  for(const l of lines.slice(0, 3)){ if(l.length > 100) break; t = t ? t + " " + tc(l) : tc(l); if(t.length >= 25) break; }
  if(!t) t = String(name || "").replace(/\.[a-z0-9]+$/i, "").replace(/(^|_)20\d{6}(?=_|$)/g, "").replace(/[_-]+/g, " ").trim();
  return t;
}
// the election a Type A to E or test file is for, by its date (a test is usually a few days before)
function electionFor(dt){
  if(!dt) return null;
  const all = [].concat(electionsOf(dt.getUTCFullYear()), electionsOf(dt.getUTCFullYear() + 1));
  return all.find(e => daysFrom(dt, e.date) >= 0 && daysFrom(dt, e.date) <= 10) || null;
}

/* ---- reading the file, in this browser only ---- */
const PDFJS = { src:"https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/legacy/build/pdf.min.js", sri:"sha384-OemFRmhjDZwhIKuUld0HJozkF2YErsgDaCL41trxGQZt4/WgnopJQqQl2DvDZ07Z",
                worker:"https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/legacy/build/pdf.worker.min.js", workerSri:"sha384-sS8B4COeBqzQV9DaPpp5cbpF+xz2jPcFbN3L8FL3/dx0RMC6WLUwTUOFm0iFb1lw" };
function loadScript(src, sri){
  return new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.integrity = sri; s.crossOrigin = "anonymous";
    s.onload = ok; s.onerror = () => no(new Error("load")); document.head.append(s); });
}
let pdfReady = null;
function loadPdfJs(){
  // the worker script runs on the page too, so pdf.js needs no separate worker (the page's rules don't allow one from another site)
  if(!pdfReady) pdfReady = loadScript(PDFJS.src, PDFJS.sri).then(() => loadScript(PDFJS.worker, PDFJS.workerSri)).then(() => window.pdfjsLib).catch(e => { pdfReady = null; throw e; });
  return pdfReady;
}
async function readDocText(file){
  const n = file.name.toLowerCase();
  if(file.size > 25 * 1024 * 1024) return { text:"", note:"The file is large, so only its name was read." };
  try{
    if(n.endsWith(".pdf")){
      const lib = await loadPdfJs();
      const pdf = await lib.getDocument({ data:new Uint8Array(await file.arrayBuffer()), isEvalSupported:false, disableFontFace:true }).promise;
      let text = "";
      for(let i = 1; i <= Math.min(3, pdf.numPages); i++){
        const tc = await (await pdf.getPage(i)).getTextContent();
        text += tc.items.map(it => (it.str || "") + (it.hasEOL ? "\n" : " ")).join("") + "\n";
      }
      text = text.trim();
      return text ? { text } : { text:"", note:"The PDF has no readable text (likely a scan), so only its name was read." };
    }
    if(n.endsWith(".docx")){
      const xml = await unzipEntry(await file.arrayBuffer(), "word/document.xml");
      return xml ? { text:docxXmlText(new TextDecoder().decode(xml)) } : { text:"", note:"Couldn't open that Word file, so only its name was read." };
    }
    if(/\.(txt|md)$/.test(n)) return { text:await file.text() };
    if(/\.html?$/.test(n)) return { text:new DOMParser().parseFromString(await file.text(), "text/html").body.textContent || "" };
  }catch(e){ return { text:"", note:"Couldn't read the file's words here, so only its name was used." }; }
  return { text:"", note:"Only the file name was used for this kind of file." };
}

/* ---- the "I have a document" view ---- */
const DOC_ORDER = ["agenda", "quorum", "minutes", "ordinance", "resolution", "budget", "hearing", "bid", "bor", "openbook", "annualmtg", "specialmtg", "alcohol", "A", "B", "C", "D", "E", "test", "news"];
function renderDoc(box){
  const dc = cm.doc;
  const f = el("div", "lic-pay cm-form");
  const fi = el("input"); fi.type = "file"; fi.accept = ".pdf,.docx,.txt,.md,.html,.htm";
  f.append(field("Choose the file", fi, "It's read right here in this browser; nothing is uploaded. PDF, Word or text."));
  const sel = el("select");
  sel.append(new Option(dc.ranked.length ? "Detected: " + DOC_TYPES[dc.ranked[0].k].name : "Pick the kind of document", "", false, !dc.type));
  for(const k of DOC_ORDER) sel.append(new Option(DOC_TYPES[k].name, k, false, dc.type === k));
  sel.addEventListener("change", () => { dc.type = sel.value; renderDocOut(); });
  f.append(field("Or pick what it is", sel));
  const dt = input("date", dc.date, v => { dc.date = v; renderDocOut(); });
  f.append(field("Date it's for (meeting, hearing, adoption or election)", dt, "Filled in from the file when it has one. Check it."));
  fi.addEventListener("change", async () => {
    const file = fi.files && fi.files[0]; if(!file) return;
    const out = $("#cmDoc"); if(out){ out.textContent = ""; out.append(el("p", "msg", "Reading " + file.name + "…")); }
    const r = await readDocText(file);
    const det = detectDoc(file.name, r.text);
    Object.assign(dc, { name:file.name, note:r.note || "", text:(r.text || "").slice(0, 6000), ranked:det.ranked, draftFile:det.draft, forfeiture:det.forfeiture,
                        title:det.title, dateFrom:det.dateFrom, type:"", date:det.date ? iso(det.date) : "" });
    renderView();
  });
  box.append(f);
  const out = el("div", "cm-result"); out.id = "cmDoc"; out.setAttribute("aria-live", "polite"); box.append(out);
  renderDocOut();
}
function docKey(){ return cm.doc.type || (cm.doc.ranked[0] && cm.doc.ranked[0].k) || ""; }
function renderDocOut(){
  const out = $("#cmDoc"); if(!out) return; out.textContent = "";
  const dc = cm.doc, k = docKey();
  if(dc.name){
    const p = el("p", "lic-meta"); p.append(el("span", null, "File: " + dc.name));
    if(dc.ranked.length) p.append(el("span", null, "Looks like: " + DOC_TYPES[dc.ranked[0].k].name + " (from " + dc.ranked[0].why.join(" and ") + ")"));
    else p.append(el("span", null, "Couldn't tell what it is. Pick it from the list."));
    out.append(p);
    if(dc.note) out.append(el("p", "cm-hint", dc.note));
    if(dc.ranked.length > 1) out.append(el("p", "cm-hint", "It could also be: " + dc.ranked.slice(1, 3).map(r => DOC_TYPES[r.k].name).join(", ") + ". Pick from the list if so."));
    if(dc.draftFile) out.append(el("p", "msg warn", "The file name says it's a draft or not adopted yet. The deadlines below count from adoption."));
    if(dc.date && dc.dateFrom) out.append(el("p", "cm-hint", "Date taken from " + dc.dateFrom + ": " + fmt(fromIso(dc.date)) + "."));
  }
  if(!k){ out.append(el("p", "lic-empty", "Choose a file or pick the kind of document to see what notice it needs.")); return; }
  const t = DOC_TYPES[k], when = fromIso(dc.date);
  const c = el("article", "lic-card cm-plan");
  c.append(el("h4", "lic-who", t.name));
  const ul = el("ul", "cm-facts"); for(const n of t.need) ul.append(el("li", null, n)); c.append(ul);
  if(k === "ordinance" && dc.forfeiture) c.append(el("p", "msg warn", "This ordinance mentions a forfeiture, so it has to be published in the paper; posting doesn't count."));
  if((k === "ordinance" || k === "resolution") && when) c.append(el("p", "lic-meta", "If it was adopted " + fmt(when) + ", publish or post it by " + fmt(add(when, 30)) + "."));
  if(k === "budget" && when) c.append(el("p", "lic-meta", "For a hearing on " + fmt(when) + ", post it by " + fmt(add(when, -15)) + "."));
  if(k === "agenda" && when) c.append(el("p", "lic-meta", "Post it before the same time on " + fmt(add(when, when.getUTCDay() === 1 ? -2 : -1)) + " at the latest (24 hours, not counting Sunday)."));
  if((k === "specialmtg" || k === "annualmtg") && when) c.append(el("p", "lic-meta", "For " + fmt(when) + ": post or publish between " + fmt(add(when, -20)) + " and " + fmt(add(when, -15)) + "."));
  if((k === "bor" || k === "openbook") && when) c.append(el("p", "lic-meta", "For " + fmt(when) + ": at least 15 days before is " + fmt(add(when, -15)) + (k === "bor" ? "; 30 days before (revaluation year) is " + fmt(add(when, -30)) : "") + "."));
  if(t.election || k === "test"){ const e = electionFor(when); c.append(el("p", "lic-meta", e ? "For the " + e.name.toLowerCase() + " on " + fmt(e.date) + "." : "Pick the election on the next screen.")); }
  c.append(el("p", "cm-hint", "Source: " + t.src + "."));
  const acts = el("div", "lic-acts");
  for(const a of t.acts){
    const b = el("button", null, a[0] === "agenda" ? "Open agenda distribution" : a[0] === "local" ? "Start a local posting" : a[0] === "legal" ? "Open the " + (a[1] === "test" ? "public test" : "Type " + a[1]) + " plan" : "Start the newspaper notice");
    b.type = "button"; b.addEventListener("click", () => useDoc(k, a)); acts.append(b);
  }
  c.append(acts);
  out.append(c);
}
function useDoc(k, a){
  const dr = cm.doc, d = cm.draft, when = fromIso(dr.date), title = dr.title || DOC_TYPES[k].name;
  if(a[0] === "agenda"){ setView("agenda"); return; }
  if(a[0] === "local"){
    if((d.lpTitle || d.lpBody) && d.lpTitle !== title && !window.confirm("Replace the local posting you were working on with this one?")) return;
    if(d.lpTitle !== title){ d.lpBody = ""; d.lpShort = ""; d.lpEnd = ""; }
    d.lpTitle = title; d.lpCh = {}; for(const ch of a[1]) d.lpCh[ch] = true;
    d.lpStart = iso(today());
    saveDraft(); setView("local"); return;
  }
  if(a[0] === "legal"){
    d.lnKind = a[1];
    if(a[1] === "test"){ if(when) d.testDate = iso(when); }
    else { const e = electionFor(when); if(e) d.lnElection = e.key; }
    saveDraft(); setView("legal"); return;
  }
  const o = a[1];
  if(d.lnText && dr.text && d.lnText !== dr.text && !window.confirm("Replace the notice text you were working on with this document's text?")) return;
  d.lnKind = "other"; d.ocClass = o.cls; d.ocMode = o.mode; d.ocTitle = title;
  d.ocDate = when ? iso(o.plus ? add(when, o.plus) : o.minus ? add(when, -o.minus) : when) : "";
  if(dr.text) d.lnText = dr.text;
  saveDraft(); setView("legal");
}

/* ---------- settings ---------- */
function renderSettings(det){
  det.textContent = "";
  det.append(el("summary", null, "Settings"));
  const f = el("div", "lic-pay cm-form");
  const lead = input("number", String(cm.set.cushion), v => { const n = Math.max(0, Math.min(14, parseInt(v, 10) || 0)); cm.set.cushion = n; save_(SET_KEY, cm.set); renderView(); });
  lead.min = "0"; lead.max = "14";
  f.append(field("Extra days before the paper's deadline", lead, "0 uses the Lakeland Times deadline as it is: 5 p.m. Wednesday for Tuesday's paper, 5 p.m. Monday for Friday's."));
  f.append(field("TextMyGov sign-in page", input("url", cm.set.textmygovUrl, v => { cm.set.textmygovUrl = v.trim(); save_(SET_KEY, cm.set); }), "Where the Open TextMyGov button goes. Starts with https://"));
  const sd = input("number", String(cm.set.signDays), v => { cm.set.signDays = Math.max(1, Math.min(60, parseInt(v, 10) || 7)); save_(SET_KEY, cm.set); });
  f.append(field("Default days a local posting stays up", sd));
  det.append(f);
}

/* ---------- view switching ---------- */
const VIEWS = [["doc", "I have a document", "Pick it or choose the file, and see what notice it needs"], ["legal", "Legal notice", "Type A to E and newspaper notices"], ["local", "Local posting", "Website, roadside sign, TextMyGov and more"], ["agenda", "Agenda distribution", "Email and print the board agenda"]];
function setView(v){ cm.view = v; try{ localStorage.setItem(VIEW_KEY, v); }catch(e){} renderView(); }
function renderView(){
  const pick = $("#cmPick"), body = $("#cmBody"); if(!pick || !body) return;
  for(const b of pick.querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.view === cm.view ? "true" : "false");
  body.textContent = "";
  if(cm.view === "doc") renderDoc(body);
  else if(cm.view === "legal") renderLegal(body);
  else if(cm.view === "local") renderLocal(body);
  else if(cm.view === "agenda") renderAgenda(body);
  else body.append(el("p", "lic-empty", "Choose what you're sending out."));
  renderSettings($("#cmSet"));
  renderDue();
}

/* ---------- boot ---------- */
const panel = $("#panel-communication");
if(panel){
  const head = el("div", "lic-head"); head.append(el("h2", null, "Communication"));
  panel.append(head);
  panel.append(el("p", "msg cm-mock", "Nothing here sends or posts by itself. Emails are saved as Outlook drafts for you to check and send, and website posts are saved as drafts in News > Internal Only."));
  const pick = el("div", "cm-pick"); pick.id = "cmPick"; pick.setAttribute("role", "group"); pick.setAttribute("aria-label", "What are you sending out?");
  for(const [v, label, sub] of VIEWS){
    const b = el("button", "cm-opt"); b.type = "button"; b.dataset.view = v; b.setAttribute("aria-pressed", "false");
    b.append(el("span", "cm-opt-t", label), el("span", "cm-opt-s", sub));
    b.addEventListener("click", () => setView(v));
    pick.append(b);
  }
  panel.append(pick);
  const body = el("div", "cm-body"); body.id = "cmBody"; panel.append(body);
  const due = el("section", "lic-sec cm-duebox"); due.id = "cmDue"; due.setAttribute("aria-label", "Election notices coming up"); panel.append(due);
  const set = el("details", "lic-recent cm-set"); set.id = "cmSet"; panel.append(set);
  renderView();
}

// exposed for automated tests only
window.__commTest = { D, iso, fromIso, nthWeekday, electionsOf, upcomingElections, noticePlan, noticeFolder, insertions, testNotice, emailBy, editionOnOrBefore, paperEmail, noticeFile, dueItems, cm, today,
  toHtml, linkIn, buildDocx, unzipEntry, docxXmlText, crc32, toBase64, foldersIn, newsFileName, detectDoc, electionFor, DOC_TYPES, NEWS_DRAFTS, saveNewsDraft, mx };
}
