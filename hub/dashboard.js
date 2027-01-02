{
/* ======================================================= Home: dashboard (Needs attention + stats)
   Dec 29, 2026 (Luke): the list is titled "Needs attention" (was "Needs you"), "Seeing what needs attention…"
   while it loads. Records requests logged from email show here until their received email is sent.
   The top of the Home tab: "Needs you", one list of what is waiting on the Clerk, soonest first,
   and a column of tiles with a few numbers. It makes NO reads or writes of its own: it only looks at
   what the other parts of the hub have already loaded, so it adds no connector calls and no credits.
   Sources (each file keeps its own data; this file reads the objects they expose):
     licenses.js   window.__licTest  st, classify, salesYears, allRows   dog licenses, tag stock
     oplicenses.js window.__oplTest  st, classify, needs                 operator's licenses
     agenda.js     window.__agTest   ag, meetingDate, lastSend           Next Meeting PDFs, Word drafts, sent log
     agendaitems.js window.__aiTest  ai                                   Priority / Future lists
     comm.js       window.__commTest dueItems                             election notices coming up
     closure.js    window.__ocTest   oc, current                          office closure banner
     records.js    window.__rrTest   rr, standing                         records requests (due dates, day-3 question)
     incidents.js  window.__irTest   ir, standing, newRows                 incident reports not yet reviewed (Dec 30, 2026)
     index.html    the status lights (#pills .spill) and workflow tiles (#grid .pill.bad)
   If one of those names changes, its part of the dashboard says it is still loading; nothing breaks.
   Layout 1 (Luke, Dec 27, 2026): a greeting band ("Good evening, Luke.") with count chips, Needs you split
   into Due soon / Waiting on you / When you have a minute (rows boxed all the way round, no dividers), and
   a quick-access column: Coming up, Records requests, Agenda lists, Left in Next Meeting. "Left in Next
   Meeting" uses agenda.js's own listing of Next Meeting and Internal Only (ag.nextFiles, ag.internalFiles).
   It redraws when the licenses send "wch-lic-count", when a tab changes, and every 5 seconds while
   Home is showing (only if something changed, so focus and scrolling are kept). */
const DB = { name: "Luke", everyMs: 5000, soonDays: 14, unpaidAlertDays: 3, meetingWindowDays: 21 };
const $ = (s, e=document) => e.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
const RANK = { red:3, amber:2, teal:1, ok:0 };

/* ---------- dates ---------- */
function dayNum(d){ return Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000); }   // a local calendar day as a number
function ctToday(now){
  const p = new Intl.DateTimeFormat("en-CA", { timeZone:"America/Chicago", year:"numeric", month:"2-digit", day:"2-digit" }).format(now || new Date());
  const [y, m, d] = p.split("-").map(Number); return new Date(y, m - 1, d);
}
function shortDate(d){ return d.toLocaleDateString("en-US", { weekday:"short", month:"short", day:"numeric" }); }
function monthDay(d){ return d.toLocaleDateString("en-US", { month:"short", day:"numeric" }); }
function plural(n, one, many){ return n + " " + (n === 1 ? one : (many || one + "s")); }
function utcDay(dt){ return new Date(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate()); }   // comm.js keeps dates at UTC midnight

/* ---------- what each source adds (pure: given the objects, returns to-dos and numbers) ---------- */
function meetingKind(code){ return /^S/i.test(code) ? "special meeting" : /^R/i.test(code) ? "regular meeting" : "board meeting"; }
function meetingsOf(A, today){
  // every meeting in Next Meeting (PDF agendas) or Internal Only (Word agendas), keyed by type and date
  const out = {};
  const add = (f, isPdf) => {
    const d = A.meetingDate(f.name), m = /^Agenda_([A-Za-z]{1,4}TBM)_/i.exec(f.name || "");
    if(!d) return;
    const code = m ? m[1].toUpperCase() : "TBM", key = code + ":" + dayNum(d);
    const o = out[key] = out[key] || { code, date:d, days:dayNum(d) - dayNum(today), pdfs:[], drafts:[] };
    (isPdf ? o.pdfs : o.drafts).push(f);
  };
  for(const f of (A.ag.agendas || [])) add(f, true);
  for(const f of (A.ag.drafts || [])) add(f, false);
  return Object.values(out).filter(m => m.days >= 0).sort((a, b) => a.days - b.days);
}
function agendaTodos(A, today){
  const todos = [], ag = A.ag, pend = Object.values(ag.pending || {});
  const haveLog = ag.log && Array.isArray(ag.log.sends);
  for(const m of meetingsOf(A, today)){
    if(m.days > DB.meetingWindowDays) continue;
    const label = monthDay(m.date) + " " + meetingKind(m.code);
    const level = m.days <= 2 ? "red" : m.days <= 4 ? "amber" : "teal";
    const due = m.days - 1;   // the agenda is posted at least 24 hours ahead, so the day before
    const tag = due < 0 ? "Meeting today" : due === 0 ? "Due today" : due === 1 ? "Due tomorrow" : "Due " + shortDate(new Date(m.date.getTime() - 86400000));
    const sending = pend.some(p => m.pdfs.concat(m.drafts).some(f => f.id === p.item) && /send/.test(p.kind || ""));
    if(sending) continue;
    if(!m.pdfs.length){
      if(!m.drafts.some(f => /_DRAFT\.docx$/i.test(f.name))) continue;
      todos.push({ id:"ag-draft-" + m.code + m.days, level, tag, sort:m.days, strong:"The " + label + " agenda",
                   rest:" is still a Word draft. Publish and send it at least 24 hours before the meeting.", go:"Open Agenda", to:{ tab:"agenda" } });
    } else if(haveLog && !m.pdfs.some(f => A.lastSend(ag.log, f.id))){
      todos.push({ id:"ag-send-" + m.code + m.days, level, tag, sort:m.days, strong:"The " + label + " agenda",
                   rest:" is in Next Meeting but hasn't been emailed to the board yet.", go:"Open Agenda", to:{ tab:"agenda" } });
    }
  }
  return todos;
}
function itemTodos(I){
  const d = I.ai.data; if(!d) return [];
  const n = d.priority.concat(d.future).filter(x => x.isNew).length;
  return n ? [{ id:"ai-new", level:"teal", tag:"New", sort:90, strong:plural(n, "new agenda item"),
               rest:" came in from the minutes. Sort them into Priority or Future.", go:"Open lists", to:{ tab:"agenda", el:"aiBox" } }] : [];
}
function dogTodos(L, now){
  if(!L.st.rows) return [];
  const c = L.classify(now), out = [], dog = { tab:"licenses", lic:"dog" };
  if(c.waiting.length){
    const first = L.parseDate(c.waiting[0].submitted), days = first ? Math.max(0, dayNum(ctToday(new Date(now))) - dayNum(first)) : 0;
    out.push({ id:"dog-wait", level: days >= DB.unpaidAlertDays ? "amber" : "teal", tag: days >= 1 ? "Waiting " + plural(days, "day") : "New", sort:40 - Math.min(days, 30),
               strong:plural(c.waiting.length, "dog license application"), rest:(c.waiting.length === 1 ? " is" : " are") + " waiting on payment.", go:"Open Licenses", to:dog });
  }
  const selling = L.salesYears(new Date(now));
  for(const p of c.problems.filter(p => p.kind === "stock" && selling.includes(p.year)))
    out.push({ id:"dog-stock-" + p.year, level: p.left <= 0 ? "red" : "amber", tag:"Low stock", sort:30, strong: p.left <= 0 ? "No dog tags left" : "Only " + plural(p.left, "dog tag") + " left",
               rest:" for " + p.year + " in Tag Stock.", go:"Open Licenses", to:dog });
  const dups = c.problems.filter(p => p.kind === "dup");
  if(dups.length) out.push({ id:"dog-dup", level:"red", tag:"Needs a look", sort:20, strong:plural(dups.length, "dog tag number"),
               rest:(dups.length === 1 ? " is" : " are") + " in the register twice.", go:"Open Licenses", to:dog });
  const other = c.problems.filter(p => p.kind !== "stock" && p.kind !== "dup");
  if(other.length) out.push({ id:"dog-prob", level:"amber", tag:"Needs a look", sort:35, strong:plural(other.length, "dog license"),
               rest:(other.length === 1 ? " needs" : " need") + " a look (a missing tag, certificate or confirmation).", go:"Open Licenses", to:dog });
  if(c.finish.length) out.push({ id:"dog-finish", level:"teal", tag:"To do", sort:60, strong:plural(c.finish.length, "counter sale"),
               rest:" still need" + (c.finish.length === 1 ? "s" : "") + " the rest of the application.", go:"Open Licenses", to:dog });
  if(c.handover.length) out.push({ id:"dog-hand", level:"teal", tag:"To do", sort:65, strong:plural(c.handover.length, "dog tag"),
               rest:(c.handover.length === 1 ? " is" : " are") + " ready to mail or hand over.", go:"Open Licenses", to:dog });
  if(c.pickup.length) out.push({ id:"dog-pick", level:"teal", tag:"To do", sort:70, strong:plural(c.pickup.length, "dog tag"),
               rest:(c.pickup.length === 1 ? " is" : " are") + " ready for the owner to pick up.", go:"Open Licenses", to:dog });
  return out;
}
function opTodos(O){
  if(!O.st.rows) return [];
  const c = O.classify(), out = [], op = { tab:"licenses", lic:"operator" };
  if(c.waiting.length){
    const needs = [...new Set(c.waiting.flatMap(r => O.needs(r)))];
    const what = needs.length === 1 ? needs[0] : needs.length === 2 ? needs.join(" or ") : "payment or checks";
    out.push({ id:"op-wait", level:"teal", tag:"To do", sort:50, strong:plural(c.waiting.length, "operator's license application"),
               rest:(c.waiting.length === 1 ? " is" : " are") + " waiting on " + what + ".", go:"Open Licenses", to:op });
  }
  if(c.handover.length) out.push({ id:"op-hand", level:"teal", tag:"To do", sort:66, strong:plural(c.handover.length, "operator's license"),
               rest:(c.handover.length === 1 ? " is" : " are") + " ready to hand over.", go:"Open Licenses", to:op });
  return out;
}
function accTodos(A){
  if(!A.st.rows) return [];
  const c = A.classify(), out = [], to = { tab:"licenses", lic:"accommodations" };
  if(c.waiting.length){
    const needs = [...new Set(c.waiting.flatMap(r => A.needs(r)))];
    const what = needs.length === 1 ? needs[0] : needs.length === 2 ? needs.join(" or ") : "payment or validations";
    out.push({ id:"acc-wait", level:"teal", tag:"To do", sort:52, strong:plural(c.waiting.length, "Short Term Rental license application"),
               rest:(c.waiting.length === 1 ? " is" : " are") + " waiting on " + what + ".", go:"Open Licenses", to });
  }
  if(c.mail && c.mail.length)
    out.push({ id:"acc-mail", level:"teal", tag:"To do", sort:53, strong:plural(c.mail.length, "Short Term Rental license"),
               rest:" to print and mail.", go:"Open Licenses", to });
  return out;
}
function noticeTodos(C, today){
  const out = [];
  for(const x of C.dueItems(utcToday(today))){
    if(x.done || x.d > DB.soonDays) continue;
    const when = utcDay(x.p.postBy);
    out.push({ id:"ln-" + x.e.key + x.p.types.join(""), level: x.d < 0 ? "red" : x.d <= 3 ? "amber" : "teal",
               tag: x.d < 0 ? "Overdue" : x.d === 0 ? "Due today" : x.d === 1 ? "Due tomorrow" : "Due " + shortDate(when), sort:x.d,
               strong: x.p.types.map(t => "Type " + t).join(" and ") + " notice", rest:" for the " + String(x.e.name || "election").toLowerCase() + (x.e.ifNeeded ? " (if a primary is needed)" : "") + ". Post by " + shortDate(when) + ".",
               go:"Open notices", to:{ tab:"communication", el:"cmDue" } });
  }
  return out;
}
function utcToday(today){ return new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())); }
function closureTodos(K, now){
  const c = K.oc.note ? K.current(K.oc.note, new Date(now)) : null;
  if(!c) return [];
  return [{ id:"oc", level:"teal", tag:"On now", sort:80, strong:"The office closure banner", rest:" is on the window sign (" + K.rangeText(c.days) + ").", go:"See closure", to:{ el:"officeClosure" } }];
}
function recordTodos(R){
  const out = [], today = R.ctToday();
  if(!R.rr.view) return out;
  for(const r of R.openRows()){
    const st = R.standing(r, today), name = r.contact_name || "a requester";
    const fromEmail = r.confirmation_sent && r.confirmation_sent === (R.rr.view.email_waiting || "Waiting for you (came by email)");
    if(fromEmail) out.push({ id:"rr-email-" + r.request_id, level:"amber", tag:"From email", sort:st.left == null ? 40 : Math.min(st.left, 40),
      strong:"Records request " + r.request_id, rest:" from " + name + " came by email: check it and send the received email.", go:"Open requests", to:{ tab:"records" } });
    else if(st.askNow) out.push({ id:"rr-ask-" + r.request_id, level:"amber", tag:"Business day " + (r.business_day || 3), sort:st.left == null ? 50 : st.left,
      strong:"Records request " + r.request_id, rest:" from " + name + ": do you need more time? Answer in the email or the Hub.", go:"Open requests", to:{ tab:"records" } });
    else if(st.level === "red" || st.level === "amber") out.push({ id:"rr-due-" + r.request_id + st.due, level:st.level, tag:st.tag, sort:st.left == null ? 50 : st.left,
      strong:"Records request " + r.request_id, rest:" from " + name + (st.level === "red" ? " is due today or past its date." : " is due " + shortDate(new Date(st.due + "T12:00:00")) + "."),
      go:"Open requests", to:{ tab:"records" } });
  }
  return out;
}
function signTodos(S){
  // Fire and street signs (Jan 1, 2027): one row per kind of work, not one per sign
  const out = [], t = S.todo(), to = { tab:"signs" };
  if(!S.fs.view) return out;
  const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");
  if(t.kyle) out.push({ id:"fs-kyle", level:"teal", tag:"To do", sort:54, strong:plural(t.kyle, "email") + " from Kyle Larson",
                        rest:" to look at for new signs.", go:"Open signs", to });
  if(t.county) out.push({ id:"fs-county", level:"teal", tag:"To do", sort:55, strong:plural(t.county, "installed sign"),
                          rest:" to tell the county about.", go:"Open signs", to });
  if(t.fee) out.push({ id:"fs-fee", level:"teal", tag:"To do", sort:56, strong:plural(t.fee, "fire number sign"),
                       rest:" with the fee not paid yet.", go:"Open signs", to });
  if(t.order) out.push({ id:"fs-order", level:"teal", tag:"To do", sort:57, strong:plural(t.order, "sign"),
                         rest:" for the next Lange order.", go:"Open signs", to });
  return out;
}
function incidentTodos(N){
  const out = [], today = N.ctToday();
  if(!N.ir.view) return out;
  for(const r of N.newRows()){
    const st = N.standing(r, today), late = st.level === "red";
    out.push({ id:"ir-" + r.report_id, level:late ? "red" : "amber", tag:st.tag, sort:late ? 8 : (st.hurt ? 12 : 30),
      strong:"Incident report " + r.report_id, rest:" from " + (r.reporter_name || "staff") + (st.hurt ? ": someone was hurt. Review it." : ": review it."),
      go:"Open reports", to:{ tab:"incidents" } });
  }
  return out;
}
function statusTodos(lights, failed){
  const out = [];
  for(const l of lights){
    if(l.level !== "red" && l.level !== "yellow") continue;
    out.push({ id:"sys-" + l.id, level: l.level === "red" ? "red" : "amber", tag: l.level === "red" ? "Down" : "Needs a look", sort: l.level === "red" ? 5 : 25,
               strong:l.name, rest: l.level === "red" ? " is down or out of sync." : " needs a look.", go:"See details", to:{ el:"sys-" + l.id } });
  }
  for(const f of failed) out.push({ id:"wf-" + f.key, level:"amber", tag:"Run failed", sort:26, strong:f.name, rest:"'s last run failed.", go:"See workflow", to:{ el:"wf-" + f.key } });
  return out;
}
function sortTodos(list){ return list.sort((a, b) => (RANK[b.level] - RANK[a.level]) || (a.sort - b.sort)); }

/* ---------- numbers for the tiles ---------- */
function upcoming(A, C, today){
  const rows = [];
  if(A && A.ag.agendas) for(const m of meetingsOf(A, today).slice(0, 3)) rows.push({ date:m.date, text:m.code === "STBM" ? "Special board meeting" : m.code === "RTBM" ? "Regular board meeting" : "Board meeting" });
  if(C){ const n = C.dueItems(utcToday(today)).find(x => !x.done && x.d >= 0); if(n) rows.push({ date:utcDay(n.p.postBy), text:n.p.types.map(t => "Type " + t).join(", ") + " notice due" }); }
  return rows.sort((a, b) => a.date - b.date).slice(0, 4);
}
function dogNumbers(L){
  if(!L || !L.st.rows) return null;
  const years = L.salesYears(new Date()), y = years[years.length - 1];
  const rows = L.allRows().filter(r => parseInt(r.license_year, 10) === y && String(r.status || "").trim().toLowerCase() === "issued");
  const s = L.st.stock[y], c = L.classify(Date.now());
  const left = s ? (s.last - s.first + 1) - ((c.used[y] && c.used[y].size) || 0) : null;
  return { year:y, issued:rows.length, left };
}
function opNumbers(O){
  if(!O || !O.st.rows) return null;
  const t = ctToday(), y = t.getMonth() >= 6 ? t.getFullYear() + 1 : t.getFullYear();   // license periods run July 1 to June 30, named by the year they end
  const n = O.st.rows.filter(r => String(r.status || "").trim().toLowerCase() === "issued" && parseInt(r.license_year, 10) === y).length;
  return { period:(y - 1) + "-" + String(y).slice(2), issued:n };
}

/* Files from past meetings still in Next Meeting or Internal Only. The last meeting is the newest
   Agenda_ file dated before today; a file counts when the date in its name is on or before that day.
   Templates and folders (Financial, Minutes Held for Next Regular Meeting) are left out. Files with no
   date in the name are counted on their own line, since they may be for the next meeting. */
function leftovers(A, today){
  if(!A || !A.ag || !A.ag.nextFiles) return null;
  const files = A.ag.nextFiles.map(f => Object.assign({}, f, { where:"Next Meeting" }))
    .concat((A.ag.internalFiles || []).map(f => Object.assign({}, f, { where:"Internal Only" })))
    .filter(f => !/^template[ _-]/i.test(f.name || ""));
  const t = dayNum(today); let last = null;
  for(const f of files){ if(!/^agenda[ _-]/i.test(f.name || "")) continue; const d = A.meetingDate(f.name); if(d && dayNum(d) < t && (!last || d > last)) last = d; }
  if(!last) return { last:null, dated:[], undated:[] };
  const dated = [], undated = [];
  for(const f of files){ const d = A.meetingDate(f.name); if(!d) undated.push(f); else if(dayNum(d) <= dayNum(last)) dated.push(f); }
  return { last, dated, undated };
}
function recordNumbers(R){
  if(!R || !R.rr) return null;
  if(!R.rr.view) return R.rr.err ? { err:true } : null;
  const today = R.ctToday(), open = R.openRows();
  let next = null;
  for(const r of open){ const st = R.standing(r, today); if(st.due && (!next || st.due < next.due)) next = { due:st.due, id:r.request_id, level:st.level }; }
  return { open:open.length, next };
}
/* which Needs you group a row goes in */
function groupOf(t){ return t.level === "red" ? "red" : (t.id === "ai-new" || t.id === "oc") ? "later" : "wait"; }
const GROUPS = [["red", "Due soon", "due soon"], ["wait", "Waiting on you", "waiting on you"], ["later", "When you have a minute", "when you have a minute"]];

/* ---------- reading what the page already has ---------- */
function lightsOnPage(){
  return [...document.querySelectorAll("#pills .spill")].map(b => ({ id:b.id.replace(/^pill-/, ""), level:b.dataset.level || "gray",
    name:(b.getAttribute("aria-label") || "").split(":")[0] || b.textContent.trim() }));
}
function failedOnPage(){
  return [...document.querySelectorAll("#grid article.tile")].filter(t => t.querySelector(".status .pill.bad"))
    .map(t => ({ key:t.id.replace(/^wf-/, ""), name:(t.querySelector("h2") || {}).textContent || "A workflow" }));
}
function gather(now){
  const L = window.__licTest, O = window.__oplTest, A = window.__agTest, I = window.__aiTest, C = window.__commTest, K = window.__ocTest, R = window.__rrTest, N = window.__irTest;
  const today = ctToday(now), todos = [], loading = [];
  const safe = (name, ok, f) => { if(!ok){ loading.push(name); return; } try{ todos.push(...f()); }catch(e){ loading.push(name); } };
  safe("licenses", L && L.st && L.st.rows, () => dogTodos(L, now));
  safe("operator's licenses", O && O.st && (O.st.rows || O.st.setup), () => opTodos(O));
  const AC = window.__accTest;
  safe("Short Term Rental licenses", AC && AC.st && (AC.st.rows || AC.st.setup), () => accTodos(AC));
  safe("agendas", A && A.ag && A.ag.agendas, () => agendaTodos(A, today));
  safe("agenda lists", I && I.ai && I.ai.data, () => itemTodos(I));
  safe("notices", C && C.dueItems, () => noticeTodos(C, today));
  safe("office closure", K && K.oc && K.oc.loaded, () => closureTodos(K, now));
  safe("records requests", R && R.rr && (R.rr.view || R.rr.err || !R.rr.mcp), () => recordTodos(R));
  safe("incident reports", N && N.ir && (N.ir.view || N.ir.err || !N.ir.mcp), () => incidentTodos(N));
  const FSG = window.__fsTest;
  safe("fire and street signs", FSG && FSG.fs && (FSG.fs.view || FSG.fs.err || !FSG.fs.mcp), () => signTodos(FSG));
  const lights = lightsOnPage(); const checked = !!($("#sumWhen") && $("#sumWhen").textContent);
  safe("system status", checked, () => statusTodos(lights, failedOnPage()));
  let dog = null, op = null, up = [], rec = null, left = null;
  try{ dog = dogNumbers(L); }catch(e){} try{ op = opNumbers(O); }catch(e){} try{ up = upcoming(A, C, today); }catch(e){}
  try{ rec = recordNumbers(R); }catch(e){} try{ left = leftovers(A, today); }catch(e){}
  const d = I && I.ai && I.ai.data;
  const lists = d ? { priority:d.priority.length, future:d.future.length } : null;
  const real = lights.filter(l => l.level !== "gray");
  const sys = checked && real.length ? { ok:real.filter(l => l.level === "green").length, all:real.length } : null;
  return { todos:sortTodos(todos), loading, dog, op, lists, sys, up, rec, left };
}

/* ---------- dismiss with undo (Luke, Dec 23, 2026) ----------
   Each Needs you row has a Dismiss button. The row goes away at once, and a bar at the bottom of the
   page offers Undo for 5 seconds; after that it stays dismissed. A dismissed row comes back by itself
   when what it says changes (a new count, a new date), or with "Bring back dismissed" under the list.
   Remembered in this browser only (no reads, no credits); entries older than 60 days are dropped. */
const DISMISS_KEY = "wchDashDismissed", UNDO_MS = 5000;
const todoKey = t => [t.strong, t.rest, t.go, JSON.stringify(t.to || {})].join("|");
function loadDismissed(){ try{ const o = JSON.parse(localStorage.getItem(DISMISS_KEY) || "{}"); const cut = Date.now() - 60 * 86400000; for(const k in o) if(!(o[k] > cut)) delete o[k]; return o; }catch(e){ return {}; } }
function saveDismissed(){ try{ localStorage.setItem(DISMISS_KEY, JSON.stringify(dismissed)); }catch(e){} }
let dismissed = loadDismissed(), pendingUndo = null;
function undoBar(){
  let b = document.getElementById("dashUndo");
  if(!b){
    b = el("div", "dash-undo"); b.id = "dashUndo"; b.setAttribute("role", "status"); b.hidden = true;
    const msg = el("span", "dash-undo-msg"); msg.id = "dashUndoMsg";
    const u = el("button", "dash-undo-btn", "Undo"); u.type = "button"; u.id = "dashUndoBtn";
    const bar = el("span", "dash-undo-time"); bar.setAttribute("aria-hidden", "true");
    b.append(msg, u, bar); document.body.append(b);
    u.addEventListener("click", () => { if(pendingUndo) pendingUndo.undo(); });
  }
  return b;
}
function finishUndo(){ if(!pendingUndo) return; clearTimeout(pendingUndo.timer); pendingUndo = null; const b = document.getElementById("dashUndo"); if(b) b.hidden = true; }
function dismiss(t, li){
  if(pendingUndo) finishUndo();   // the earlier one is final now
  const key = todoKey(t);
  // focus moves to the next row's button, or to the list heading
  const next = li.nextElementSibling || li.previousElementSibling;
  dismissed[key] = Date.now(); saveDismissed(); render(true);
  const go = next && [...document.querySelectorAll("#dash .dash-x")].find(x => x.dataset.key !== key);
  (go || document.getElementById("dashTitle")).focus && (go || document.getElementById("dashTitle")).focus();
  const b = undoBar();
  document.getElementById("dashUndoMsg").textContent = "Dismissed: " + t.strong.trim();
  b.hidden = false; b.classList.remove("run"); void b.offsetWidth; b.classList.add("run");
  pendingUndo = {
    timer: setTimeout(finishUndo, UNDO_MS),
    undo(){ delete dismissed[key]; saveDismissed(); finishUndo(); render(true);
      const x = [...document.querySelectorAll("#dash .dash-x")].find(e => e.dataset.key === key); if(x) x.focus(); }
  };
}
function bringBack(){ for(const k of Object.keys(dismissed)) delete dismissed[k]; saveDismissed(); finishUndo(); render(true); }

/* ---------- drawing ---------- */
function goTo(to){
  const scroll = id => { const t = document.getElementById(id); if(!t) return; t.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block:"start" });
    const h = t.querySelector("h2, h3") || t; if(!h.hasAttribute("tabindex")) h.setAttribute("tabindex", "-1"); h.focus({ preventScroll:true }); };
  if(to.tab){
    const tab = document.getElementById("tab-" + to.tab); if(tab) tab.click();
    if(to.lic){ const b = document.getElementById("licBtn-" + to.lic); if(b && b.getAttribute("aria-pressed") !== "true") b.click(); }
    setTimeout(() => { if(to.el) scroll(to.el); else { const p = document.getElementById("panel-" + to.tab); if(p) p.focus({ preventScroll:false }); } }, 30);
  } else if(to.el) scroll(to.el);
}
function todoRow(t, first){
  const li = el("li", "dash-row " + t.level);
  li.append(el("span", "dash-tag " + t.level, t.tag));
  const p = el("p", "dash-text"); p.append(el("strong", null, t.strong), document.createTextNode(t.rest)); li.append(p);
  const b = el("button", "dash-go" + (first && t.level === "red" ? "" : " ghost"), t.go); b.type = "button";
  b.setAttribute("aria-label", t.go + ": " + t.strong + t.rest);
  b.addEventListener("click", () => goTo(t.to)); li.append(b);
  const x = el("button", "dash-x ghost"); x.type = "button"; x.dataset.key = todoKey(t);
  x.setAttribute("aria-label", "Dismiss: " + t.strong + t.rest); x.title = "Dismiss";
  x.innerHTML = "<svg viewBox=\"0 0 20 20\" aria-hidden=\"true\"><path d=\"M5 5l10 10M15 5 5 15\"/></svg>";   // fixed markup, no data
  x.addEventListener("click", () => dismiss(t, li)); li.append(x);
  return li;
}
function tile(title, rows){
  const s = el("section", "dash-tile"); s.append(el("h3", null, title));
  const dl = el("dl"); for(const [k, v] of rows){ const r = el("div"); r.append(el("dt", null, k), el("dd", null, v)); dl.append(r); }
  s.append(dl); return s;
}
let lastSig = "";
function hello(now){
  const h = +new Intl.DateTimeFormat("en-US", { timeZone:"America/Chicago", hour:"numeric", hourCycle:"h23" }).format(now);
  return (h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening") + (DB.name ? ", " + DB.name : "") + ".";
}
function summary(n, loading){
  const due = n.red, more = n.wait + n.later;
  if(!due && !more) return loading ? "Seeing what needs attention\u2026" : "Nothing needs attention right now.";
  if(!due) return (more === 1 ? "1 thing is" : more + " things are") + " waiting on you.";
  return (due === 1 ? "1 thing is" : due + " things are") + " due soon" + (more ? " and " + more + " more " + (more === 1 ? "is" : "are") + " waiting." : ".");
}
function linkTo(text, href){ const a = el("a", "dash-link", text + " \u2197"); a.href = href; a.target = "_blank"; a.rel = "noopener"; return a; }
function render(force){
  const box = $("#dash"); if(!box) return;
  const g = gather(Date.now());
  const all = g.todos; g.todos = all.filter(t => !dismissed[todoKey(t)]); g.hid = all.length - g.todos.length;
  const sig = JSON.stringify(g);
  if(!force && sig === lastSig) return;
  lastSig = sig;
  const list = $("#dashList"), groups = $("#dashGroups"), side = $("#dashSide"), count = $("#dashCount"), note = $("#dashNote"), chips = $("#dashChips");
  list.textContent = ""; groups.textContent = ""; side.textContent = ""; chips.textContent = "";
  count.textContent = g.todos.length ? " \u00b7 " + g.todos.length : "";
  // greeting band
  const now = new Date(), n = { red:0, wait:0, later:0 };
  for(const t of g.todos) n[groupOf(t)]++;
  $("#dashDate").textContent = now.toLocaleDateString("en-US", { timeZone:"America/Chicago", weekday:"long", month:"long", day:"numeric" });
  $("#dashHello").textContent = hello(now) + " " + summary(n, g.loading.length > 0);
  // groups (rows soonest first inside each)
  let first = true;
  for(const [key, title, chip] of GROUPS){
    const rows = g.todos.filter(t => groupOf(t) === key); if(!rows.length) continue;
    const sec = el("section", "dash-group g-" + key); sec.id = "dashGrp-" + key;
    const h = el("h3", "dash-gtitle", title + " \u00b7 " + rows.length); h.id = "dashGrpT-" + key; sec.setAttribute("aria-labelledby", h.id);
    const ul = el("ul", "dash-list"); rows.forEach(t => { ul.append(todoRow(t, first)); first = false; });
    sec.append(h, ul); groups.append(sec);
    const c = el("button", "dash-chip g-" + key, n[key] + " " + chip); c.type = "button";
    c.addEventListener("click", () => goTo({ el:"dashGrp-" + key })); chips.append(c);
  }
  if(!g.todos.length) list.append(el("li", "dash-empty", g.loading.length ? "Seeing what needs attention\u2026" : "Nothing needs attention right now."));
  note.textContent = g.loading.length && g.todos.length ? "Still loading: " + g.loading.join(", ") + "." : "";
  if(g.hid){ const li = el("li", "dash-back"); const bb = el("button", "ghost", "Bring back dismissed (" + g.hid + ")"); bb.type = "button"; bb.id = "dashBack";
    bb.addEventListener("click", bringBack); li.append(bb); list.append(li); }
  list.hidden = !list.children.length;
  window.wchNeedsCount = g.todos.length; window.dispatchEvent(new CustomEvent("wch-needs-count", { detail:{ n:g.todos.length } }));
  $("#dashWhen").textContent = "Updated " + new Date().toLocaleTimeString([], { hour:"numeric", minute:"2-digit" });
  // quick access: Coming up, Records requests, Agenda lists, Left in Next Meeting
  if(g.up.length){ const s = el("section", "dash-tile"); s.append(el("h3", null, "Coming up"));
    const ul = el("ul", "dash-dates"); for(const r of g.up){ const li = el("li"); li.append(el("span", "d", monthDay(r.date)), el("span", null, r.text)); ul.append(li); } s.append(ul); side.append(s); }
  if(g.rec){
    if(g.rec.err) side.append(tile("Records requests", [["Open", "Couldn't load"]]));
    else { const rows = [["Open", String(g.rec.open)]];
      if(g.rec.next) rows.push(["Next due", monthDay(new Date(g.rec.next.due + "T12:00:00")) + " \u00b7 " + g.rec.next.id]);
      const s = tile("Records requests", rows);
      if(!g.rec.open){ s.querySelector("dl").remove(); s.append(el("p", "dash-quiet", "No open requests.")); }
      const b = el("button", "ghost dash-tilego", "Open requests"); b.type = "button"; b.addEventListener("click", () => goTo({ tab:"records" })); s.append(b);
      side.append(s); }
  }
  if(g.lists){ const s = tile("Agenda lists", [["Priority", String(g.lists.priority)], ["Future", String(g.lists.future)]]);
    const b = el("button", "ghost dash-tilego", "Open lists"); b.type = "button"; b.addEventListener("click", () => goTo({ tab:"agenda", el:"aiBox" })); s.append(b); side.append(s); }
  if(g.left){
    const s = el("section", "dash-tile dash-left"); s.append(el("h3", null, "Left in Next Meeting"));
    const files = g.left.dated.concat(g.left.undated);
    if(!g.left.last || !files.length) s.append(el("p", "dash-quiet", "Nothing left from past meetings."));
    else {
      const dl = el("dl");
      const add = (k, v) => { const r = el("div"); r.append(el("dt", null, k), el("dd", null, v)); dl.append(r); };
      if(g.left.dated.length) add("From the " + monthDay(g.left.last) + " meeting or before", plural(g.left.dated.length, "file"));
      if(g.left.undated.length) add("No date in the name", plural(g.left.undated.length, "file"));
      s.append(dl);
      const det = el("details", "dash-files"); det.append(el("summary", null, "See the files"));
      const ul = el("ul");
      for(const f of g.left.dated.concat(g.left.undated)){ const li = el("li"); li.append(el("span", null, f.name), el("span", "dash-where", f.where)); ul.append(li); }
      det.append(ul); s.append(det);
      const AG = window.__agTest && window.__agTest.AG, links = el("p", "dash-links");
      if(AG && files.some(f => f.where === "Next Meeting")) links.append(linkTo("Next Meeting", AG.nextMeetingUrl));
      if(AG && files.some(f => f.where === "Internal Only")) links.append(linkTo("Internal Only", AG.internalOnlyUrl));
      if(links.children.length) s.append(links);
    }
    side.append(s);
  }
  if(!side.children.length) side.append(el("p", "help", "Numbers show here once the hub has loaded."));
}
function homeShowing(){ const p = $("#panel-hub"); return !p || !p.hidden; }

/* ---------- boot ---------- */
(function start(){
  const hub = $("#panel-hub") || $("main .wrap"); if(!hub || $("#dash")) return;
  const s = el("section", "dash"); s.id = "dash"; s.setAttribute("aria-labelledby", "dashTitle");
  s.innerHTML = "<div class=\"dash-greet\"><p class=\"dash-date\" id=\"dashDate\"></p><p class=\"dash-hello\" id=\"dashHello\"></p>"
    + "<div class=\"dash-chips\" id=\"dashChips\"></div></div>"
    + "<div class=\"dash-cols\"><div class=\"dash-main\"><div class=\"dash-head\"><h2 id=\"dashTitle\">Needs attention<span id=\"dashCount\"></span></h2>"
    + "<span class=\"dash-when\" id=\"dashWhen\" aria-live=\"polite\"></span></div>"
    + "<div class=\"dash-groups\" id=\"dashGroups\"></div><ul class=\"dash-list\" id=\"dashList\"></ul><p class=\"help\" id=\"dashNote\"></p></div>"
    + "<aside class=\"dash-side\" id=\"dashSide\" aria-label=\"Quick access\"></aside></div>";
  const grid = $("#grid");   // after the permission notices, before the workflow tiles
  if(grid && grid.parentNode) grid.parentNode.insertBefore(s, grid); else hub.prepend(s);
  render(true);
  window.addEventListener("wch-lic-count", () => render());
  window.addEventListener("wch-records-count", () => render());
  window.addEventListener("wch-incidents-count", () => render());
  window.addEventListener("wch-signs-count", () => render());
  document.addEventListener("hubtab", e => { if(e.detail === "hub") render(); });
  document.addEventListener("visibilitychange", () => { if(!document.hidden) render(); });
  setInterval(() => { if(!document.hidden && homeShowing()) render(); }, DB.everyMs);
})();

// exposed for automated tests only
window.__dashTest = { dismiss, bringBack, todoKey, dismissed:() => dismissed, finishUndo, gather, meetingsOf, agendaTodos, itemTodos, dogTodos, opTodos, accTodos, noticeTodos, closureTodos, statusTodos, sortTodos, leftovers, recordNumbers, groupOf, summary, hello, dogNumbers, opNumbers, upcoming, ctToday, render, DB };
}
