/* ======================================================= Side menu (Luke picked layout B, Dec 23, 2026)
   Turns the four tabs into a menu down the left side, with a spot for each part of the Hub:
   Home, Dog licenses, Operator's licenses, Short Term Rental licenses, Meeting agenda, Agenda items, Notices, Hours and window sign, Records requests, Incident reports, Documents,
   and System status at the bottom. Clicking a spot shows only that part on the right.
   It reuses the tabs (licenses.js) and the license switch (licswitch.js), which stay in the page, hidden:
   every other file keeps working the way it did. A part is hidden with the class "sm-off" (never with
   the hidden attribute, which the parts' own scripts use).
   The three-line menu button at the top shrinks the menu to icons and back (one click). On a phone it opens and closes the menu.
   Home sits on the same top row, to the right of the menu button (Luke, Dec 24); when the menu is shrunk it drops under the button.
   No single-side accent borders (Luke, Dec 23): the picked spot shows with a fill and an even outline.
   What you last picked, and whether the menu is shrunk, are remembered in this browser only.
   No reads, no credits. */
{
const VIEW_KEY = "wchHubView", SLIM_KEY = "wchHubSlim";
const SVGNS = "http://www.w3.org/2000/svg";
const ICONS = {
  home:"M3 10 10 3.5 17 10M5.5 8.5V16.5h9V8.5",
  dog:"M3.5 3.5h6l7 7-6 6-7-7zM7 7h.01",
  op:"M2.5 5h15v10h-15zM9.5 9.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0M5 13.5c.5-1.3 1.5-2 2.5-2s2 .7 2.5 2M12 8.5h3.5M12 11.5h3.5",
  acc:"M2.5 9 10 3l7.5 6M4.5 7.5v9h11v-9M8.5 16.5v-4.5h3v4.5",
  agenda:"M5 2.5h7l3.5 3.5v11.5H5zM12 2.5V6h3.5M7.5 9.5h5M7.5 12.5h5",
  items:"M7.5 5.5h9M7.5 10h9M7.5 14.5h9M3.5 5.5h.01M3.5 10h.01M3.5 14.5h.01",
  notices:"M3 8v4h3l6 4V4L6 8zM15 7.5a3.5 3.5 0 0 1 0 5",
  hours:"M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M10 6v4l2.5 2.5",
  docs:"M2.5 5.5h5l1.5 2h8.5v8.5h-15zM2.5 9.5h15",
  records:"M5 2.5h10v15H5zM7.5 6h5M7.5 9h5M7.5 12h3M12 13.5l1.5 1.5 2.5-3",
  incidents:"M10 3 17.5 16.5h-15zM10 8v4M10 14.2h.01",
  signs:"M10 2.5v15M6.5 17.5h7M4 4.5h10l2.5 2-2.5 2H4zM16 10H6l-2.5 2 2.5 2h10z",
  status:"M2.5 10h3.5l2-5.5 4 11 2-5.5h3.5",
  menu:"M3.5 5.5h13M3.5 10h13M3.5 14.5h13"
};
// each spot: the tab it lives on, and which of that tab's parts (by id or class) it shows
const VIEWS = [
  { key:"home",    label:"Home",                   tab:"hub",           hide:["#status"] },
  { group:"Licenses" },
  { key:"dog",     label:"Dog licenses",           tab:"licenses",      lic:"dog" },
  { key:"op",      label:"Operator's licenses",    tab:"licenses",      lic:"operator" },
  { key:"acc",     label:"Short Term Rental",      tab:"licenses",      lic:"accommodations" },
  { group:"Meetings" },
  { key:"agenda",  label:"Meeting agenda",         tab:"agenda",        hide:["#aiBox"] },
  { key:"items",   label:"Agenda items",           tab:"agenda",        only:["#aiBox"] },
  { group:"Communication" },
  { key:"notices", label:"Notices",                tab:"communication", hide:["#weekHours"] },
  { key:"hours",   label:"Hours and window sign",  tab:"communication", only:["#weekHours"] },
  { group:"Roads" },
  { key:"signs",   label:"Fire and street signs", tab:"signs" },
  { group:"Records" },
  { key:"records", label:"Records requests",       tab:"records" },
  { key:"incidents", label:"Incident reports",     tab:"incidents" },
  { key:"docs",    label:"Documents",              tab:"docs" },
  { key:"status",  label:"System status",          tab:"hub",           only:["#status", "#statusNotice", "#notice"], foot:true }
];
const SPOTS = VIEWS.filter(v => v.key);
const LIC_SPOT = { dog:"dog", operator:"op", accommodations:"acc" };   // license switch type -> menu spot
const byKey = k => SPOTS.find(v => v.key === k);
const $ = (s, el=document) => el.querySelector(s);
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function icon(name){
  const s = document.createElementNS(SVGNS, "svg"); s.setAttribute("viewBox", "0 0 20 20"); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "sm-ic");
  const p = document.createElementNS(SVGNS, "path"); p.setAttribute("d", ICONS[name]); s.append(p); return s;
}
const store = { get(k){ try{ return localStorage.getItem(k); }catch(e){ return null; } }, set(k, v){ try{ localStorage.setItem(k, v); }catch(e){} } };

const wrap = $("main .wrap"), tabs = $(".tabs");
if(wrap && tabs && !$("#smRail")){
  document.body.classList.add("sm-on");
  // everything that was in the page column moves into the right-hand column, unchanged
  const main = el("div", "sm-main"); main.id = "smMain";
  while(wrap.firstChild) main.appendChild(wrap.firstChild);

  const rail = el("nav", "sm-rail"); rail.id = "smRail"; rail.setAttribute("aria-label", "Hub sections");
  // one three-line menu button: on a computer it shrinks the menu to icons and back; on a phone it opens the menu
  const burger = el("button", "sm-burger"); burger.type = "button"; burger.id = "smBurger";
  burger.setAttribute("aria-controls", "smList");
  burger.append(icon("menu"));
  const list = el("ul", "sm-list"); list.id = "smList";
  const foot = el("ul", "sm-list sm-foot");
  const top = el("div", "sm-top"); top.append(burger);
  const buttons = {}, badges = {};
  for(const v of VIEWS){
    if(v.group){ const g = el("li", "sm-group", v.group); g.setAttribute("aria-hidden", "true"); list.append(g); continue; }
    const li = el("li");
    const b = el("button", "sm-item"); b.type = "button"; b.id = "smBtn-" + v.key; b.dataset.view = v.key;
    const ic = v.key === "status" ? el("span", "sm-light") : icon(v.key);
    if(v.key === "status"){ ic.setAttribute("aria-hidden", "true"); }
    const lab = el("span", "sm-lab", v.label);
    const n = el("span", "badge sm-n"); n.hidden = true; n.setAttribute("aria-hidden", "true");
    b.append(ic, lab, n);
    b.addEventListener("click", () => { show(v.key, true); closeMenu(); });
    buttons[v.key] = b; badges[v.key] = n;
    if(v.key === "home"){ b.title = v.label; top.append(b); continue; }   // Home: a square on the top row, right of the menu button
    li.append(b); (v.foot ? foot : list).append(li);
  }
  list.append(...foot.childNodes);   // keep one list for the phone menu; System status still sits last
  const sep = list.querySelector("#smBtn-status").parentNode; sep.classList.add("sm-last");
  rail.append(top, list);
  wrap.append(rail, main);

  // ---------- showing one spot ----------
  let current = null, busy = false;
  const offAll = () => document.querySelectorAll(".sm-off").forEach(e => e.classList.remove("sm-off"));
  function apply(v){
    offAll();
    const panel = document.getElementById("panel-" + v.tab); if(!panel) return;
    const kids = [...panel.children];
    const match = (c, sels) => sels.some(s => c.matches(s));
    if(v.only) kids.forEach(c => { if(!match(c, v.only)) c.classList.add("sm-off"); });
    if(v.hide) kids.forEach(c => { if(match(c, v.hide)) c.classList.add("sm-off"); });
    if(v.lic){
      const pb = document.getElementById("licBtn-" + v.lic);
      if(pb && pb.getAttribute("aria-pressed") !== "true"){ busy = true; pb.click(); busy = false; }
    }
  }
  function show(key, remember){
    const v = byKey(key) || byKey("home");
    const tab = document.getElementById("tab-" + v.tab);
    current = v.key;   // set first: selectTab sends "hubtab", which must not pick another spot
    if(tab && tab.getAttribute("aria-selected") !== "true"){ busy = true; tab.click(); busy = false; }
    apply(v);
    for(const k in buttons){ if(k === v.key) buttons[k].setAttribute("aria-current", "page"); else buttons[k].removeAttribute("aria-current"); }
    if(remember) store.set(VIEW_KEY, v.key);
    document.dispatchEvent(new CustomEvent("hubview", { detail:v.key }));
  }
  // something else changed the tab (a dashboard button, a workflow tile, the address bar): follow it
  document.addEventListener("hubtab", e => {
    if(busy) return;
    const cur = byKey(current);
    if(cur && cur.tab === e.detail) return;
    const lic = $("#licSwitch [aria-pressed=\"true\"]");
    const def = { hub:"home", licenses: (lic && LIC_SPOT[lic.dataset.licType]) || "dog", agenda:"agenda", communication:"notices", docs:"docs", records:"records", incidents:"incidents", signs:"signs" }[e.detail];
    if(def) show(def, false);
  });
  // the license switch was pressed by other code (the dashboard's "Open" buttons do this)
  document.addEventListener("click", e => {
    const b = e.target.closest && e.target.closest("#licSwitch button");
    if(!b || busy) return;
    setTimeout(() => show(LIC_SPOT[b.dataset.licType] || "dog", false), 0);
  });
  // something jumped to a part this spot hides (a status light's card, a Needs you row): show the spot that has it
  document.addEventListener("focusin", e => {
    const off = e.target.closest && e.target.closest(".sm-off");
    if(!off) return;
    const panel = off.closest(".tabpanel"); if(!panel) return;
    const tab = panel.id.replace(/^panel-/, "");
    const v = SPOTS.find(s => s.tab === tab && (s.only ? s.only.some(q => off.matches(q)) : !(s.hide || []).some(q => off.matches(q))));
    if(v){ show(v.key, false); e.target.scrollIntoView({ block:"start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
  });

  // ---------- counts ----------
  function paint(){
    const c = window.wchLicCounts || {};
    const set = (k, n, what) => {
      const b = badges[k]; if(!b) return;
      n = Math.max(0, n | 0); b.hidden = !n; b.textContent = n > 99 ? "99+" : String(n);
      buttons[k].setAttribute("aria-label", byKey(k).label + (n ? ", " + n + " " + what : ""));
    };
    set("dog", c.dog, "need attention"); set("op", c.operator, "need attention"); set("acc", (c.accommodations | 0) + (c.strReturns | 0), "need attention");   // licenses + quarterly returns (strreturns.js)
    set("home", window.wchNeedsCount, "waiting on you");
    set("docs", window.wchDocsCount, "waiting to be filed");
    set("records", window.wchRecordsCount, "open");
    set("incidents", window.wchIncidentsCount, "new");
    set("signs", window.wchSignsCount, "need attention");
  }
  window.addEventListener("wch-lic-count", paint);
  window.addEventListener("wch-needs-count", paint);
  window.addEventListener("wch-docs-count", paint);
  window.addEventListener("wch-records-count", paint);
  window.addEventListener("wch-incidents-count", paint);
  window.addEventListener("wch-signs-count", paint);
  // System status shows the same light shape as the header's summary light
  const sum = $("#sumLight"), light = $(".sm-light", rail);
  // copy only the level (green, yellow, red, gray): the header's own size classes would make it a 34px light (Luke, Dec 24: "the circle is huge")
  const copyLight = () => { if(!sum) return; const m = /\b(green|yellow|red|gray)\b/.exec(sum.className); light.className = "sm-light" + (m ? " " + m[1] : ""); };
  if(sum){ copyLight(); new MutationObserver(copyLight).observe(sum, { attributes:true, attributeFilter:["class"] }); }

  // ---------- the menu button: shrink on a computer, open and close on a phone ----------
  const narrow = () => matchMedia("(max-width: 760px)").matches;
  function label(){
    if(narrow()){ const open = rail.classList.contains("sm-open");
      burger.setAttribute("aria-label", open ? "Close menu" : "Open menu"); burger.setAttribute("aria-expanded", String(open)); burger.title = open ? "Close menu" : "Menu"; }
    else { const slim = document.body.classList.contains("sm-slim");
      burger.setAttribute("aria-label", slim ? "Show menu names" : "Shrink menu to icons"); burger.setAttribute("aria-expanded", String(!slim)); burger.title = slim ? "Show menu names" : "Shrink menu"; }
  }
  function setSlim(on, remember){
    document.body.classList.toggle("sm-slim", on);
    if(remember) store.set(SLIM_KEY, on ? "1" : "0");
    label();
  }
  function closeMenu(){ if(rail.classList.contains("sm-open")){ rail.classList.remove("sm-open"); label(); } }
  burger.addEventListener("click", () => {
    if(narrow()){ const open = rail.classList.toggle("sm-open"); label(); if(open){ const cur = buttons[current]; if(cur) cur.focus(); } }
    else setSlim(!document.body.classList.contains("sm-slim"), true);
  });
  document.addEventListener("keydown", e => { if(e.key === "Escape" && rail.classList.contains("sm-open")){ closeMenu(); burger.focus(); } });
  document.addEventListener("click", e => { if(rail.classList.contains("sm-open") && !rail.contains(e.target)) closeMenu(); });
  try{ matchMedia("(max-width: 760px)").addEventListener("change", () => { closeMenu(); label(); }); }catch(e){}
  // arrow keys move between the menu's buttons
  rail.addEventListener("keydown", e => {
    if(e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const all = [...rail.querySelectorAll(".sm-item")].filter(b => b.getClientRects().length > 0);
    const i = all.indexOf(document.activeElement); if(i < 0) return;
    e.preventDefault(); all[(i + (e.key === "ArrowDown" ? 1 : all.length - 1)) % all.length].focus();
  });

  // ---------- start ----------
  setSlim(store.get(SLIM_KEY) === "1", false);
  const sel = $(".tabs .tab[aria-selected=\"true\"]"), tabNow = sel ? sel.dataset.tab : "hub";
  const saved = byKey(store.get(VIEW_KEY) || "");
  const licNow = $("#licSwitch [aria-pressed=\"true\"]");
  const start = saved && saved.tab === tabNow && !(saved.lic && licNow && licNow.dataset.licType !== saved.lic) ? saved.key
    : ({ hub:"home", licenses: (licNow && LIC_SPOT[licNow.dataset.licType]) || "dog", agenda:"agenda", communication:"notices", docs:"docs", records:"records", incidents:"incidents", signs:"signs" }[tabNow] || "home");
  show(start, false); paint();

  // exposed for automated tests only
  window.__smTest = { show, current:() => current, setSlim, VIEWS };
}
}
