/* Town Hall notice banner (winchesterwi.com). Goes with public/hours-module.html in a Beaver Builder
   HTML module. Add as a JavaScript file in Simple Custom CSS and JS: footer, front end, all pages
   (it does nothing where the banner isn't). Same script as public/hours-block.html.
   Dec 23 2026: two or more notices on a day take turns, 10 seconds each, rolling up (Luke's pick C,
   the same as the window sign 1.17). It also works when added to the header: it waits for the page. */
(function(){
 function start(){
  var URL = "https://records.winchesterwi.com/public/hours.json";
  var TURN_MS = 10000, ROLL_MS = 350;
  var box = document.getElementById("whx"); if(!box) return;
  var ban = document.getElementById("whx-ban"), text = document.getElementById("whx-text"), art = document.getElementById("whx-art");
  var data = null, shown = "", shownList = "", rolling = false;
  var all = document.createElement("span");   // screen readers get every notice at once, not each turn
  all.className = "whx-sr"; ban.appendChild(all);
  // Icons from Lucide (lucide.dev), ISC License. Copyright (c) Lucide Contributors 2022; portions
  // Copyright (c) Cole Bemis 2013-2022 (Feather, MIT). Permission to use, copy, modify, and/or
  // distribute with or without fee is granted, provided this notice appears in all copies.
  // Provided "AS IS", without warranty.
  var ICONS = {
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
  var ICON_WORDS = [   // the same as the window sign (status.js 1.16)
    [/christmas/i, "gift"], [/new year/i, "party-popper"], [/martin luther king|\bmlk\b/i, "heart-handshake"],
    [/presidents/i, "landmark"], [/memorial day/i, "ribbon"], [/juneteenth/i, "star"],
    [/independence day|fourth of july|4th of july/i, "flag"], [/labor day/i, "hammer"], [/columbus/i, "sailboat"],
    [/halloween/i, "ghost"], [/veterans/i, "flag"], [/thanksgiving/i, "wheat"]
  ];
  function todayCentral(){   // today's date at Town Hall, YYYY-MM-DD
    var s = new Date().toLocaleDateString("en-CA", { timeZone:"America/Chicago" });
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    if(m) return m[1] + "-" + m[2] + "-" + m[3];
    var d = new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
  }
  function kindOf(b){ var k = b.kind === "upcoming" ? b.of : b.kind; return k === "hours" ? "hours" : k === "holiday" ? "holiday" : "closure"; }
  function iconFor(b){
    if(kindOf(b) === "hours") return "clock";
    var t = b.lines.slice(0, 3).join(" ");
    for(var i = 0; i < ICON_WORDS.length; i++) if(ICON_WORDS[i][0].test(t)) return ICON_WORDS[i][1];
    return /weather/i.test(t) ? "cloud-lightning" : "calendar-x";
  }
  function fit(){   // shrink a line that would run into the icon, as the sign does
    var ls = text.children;
    for(var i = 0; i < ls.length; i++){
      var l = ls[i]; l.style.removeProperty("font-size"); l.classList.remove("whx-wrap");
      if(getComputedStyle(l).whiteSpace !== "nowrap") continue;
      var base = parseFloat(getComputedStyle(l).fontSize) || 0, size = base;
      while(base && l.scrollWidth > l.clientWidth + 1 && size > base * 0.7){ size -= base * 0.04; l.style.setProperty("font-size", size + "px", "important"); }
      if(l.scrollWidth > l.clientWidth + 1) l.classList.add("whx-wrap");
    }
  }
  function good(b){ return b && Array.isArray(b.lines) && b.lines.length && b.lines.every(function(x){ return typeof x === "string"; }); }
  function list(){   // today's notices: the day's own first, then any others ("more")
    var b = data && data.banners && data.banners[todayCentral()];
    if(!good(b)) return [];
    var out = [b];
    (Array.isArray(b.more) ? b.more : []).forEach(function(m){ if(good(m)) out.push(m); });
    return out;
  }
  function still(){ return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches; }
  function draw(){
    if(rolling) return;
    var ls = list();
    if(!ls.length){
      var uk = box.hasAttribute("data-usual") && usualLines() ? "usual:" + JSON.stringify([usualLines(), data.phone]) : "";
      if(uk){ if(shown !== uk || box.hidden){ paintUsual(); shown = uk; } return; }
      box.hidden = true; shown = ""; shownList = ""; return;
    }
    var b = ls[Math.floor(Date.now() / TURN_MS) % ls.length];
    var key = JSON.stringify(b), lkey = JSON.stringify(ls);
    if(key === shown && !box.hidden) return;
    var turn = shown !== "" && !box.hidden && ls.length > 1 && lkey === shownList && !still();
    shown = key; shownList = lkey;
    ban.setAttribute("aria-live", ls.length > 1 ? "off" : "polite");
    text.setAttribute("aria-hidden", ls.length > 1 ? "true" : "false");
    all.textContent = ls.length > 1 ? ls.map(function(x){ return x.lines.join(". "); }).join(". Also: ") : "";
    if(turn){
      rolling = true; ban.classList.add("whx-out");
      setTimeout(function(){
        try { paint(b); ban.classList.add("whx-wait"); void ban.offsetHeight; ban.classList.remove("whx-wait"); } catch(e) {}
        setTimeout(function(){ rolling = false; }, ROLL_MS);
      }, ROLL_MS);
      return;
    }
    paint(b);
  }
  function paint(b){
    var big = Math.max(1, Math.min(b.lines.length - 1, +b.big || 1));
    ban.className = "whx-ban" + (kindOf(b) === "hours" ? " whx-teal" : "");
    text.textContent = "";
    b.lines.forEach(function(t, i){
      var l = document.createElement("p");
      l.className = i === 0 ? "whx-main" : i <= big ? "whx-l whx-l1" + (i < big ? " whx-tight" : "") : "whx-l";
      l.textContent = t; text.appendChild(l);
    });
    var ic = iconFor(b);
    if(art.getAttribute("data-icon") !== ic){
      art.setAttribute("data-icon", ic);
      art.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + ICONS[ic] + "</svg>";
    }
    box.hidden = false;
    fit();
  }
  // Dec 24 2026 (Luke): where the box has data-usual, a day with no notice shows the usual Town Hall
  // hours from the Clerk Hub instead of nothing: calm and still, with no dot, sweep or gold edge.
  var DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  function clock(t){
    var m = /^(\d{1,2}):(\d{2})/.exec(t || ""); if(!m) return "";
    var h = +m[1], mi = m[2];
    if(h === 12 && mi === "00") return "noon";
    if(h === 0 && mi === "00") return "midnight";
    return (h % 12 || 12) + (mi === "00" ? "" : ":" + mi) + (h < 12 ? " AM" : " PM");
  }
  function dayList(days){   // Monday, Wednesday – Friday
    var idx = (days || []).map(function(d){ return DAYS.indexOf(d); }).filter(function(i){ return i >= 0; }).sort();
    var runs = [], i = 0;
    while(i < idx.length){ var j = i; while(j + 1 < idx.length && idx[j + 1] === idx[j] + 1) j++; runs.push([idx[i], idx[j]]); i = j + 1; }
    return runs.map(function(r){
      return r[0] === r[1] ? DAYS[r[0]] : r[1] === r[0] + 1 ? DAYS[r[0]] + ", " + DAYS[r[1]] : DAYS[r[0]] + " \u2013 " + DAYS[r[1]];
    }).join(", ");
  }
  function usualLines(){
    var u = data && data.usual; if(!u || typeof u !== "object") return null;
    var out = [];
    [["office", "Office"], ["phone", "Phone"]].forEach(function(k){
      var h = u[k[0]]; if(!h || !Array.isArray(h.days) || !h.days.length) return;
      var d = dayList(h.days), a = clock(h.from), b = clock(h.to);
      if(d && a && b) out.push([k[1], d + ", " + a + " \u2013 " + b]);
    });
    return out.length ? out : null;
  }
  function paintUsual(){
    var rows = usualLines();
    ban.className = "whx-ban whx-teal whx-usual";
    ban.setAttribute("aria-live", "off");
    text.setAttribute("aria-hidden", "false");
    all.textContent = "";
    text.textContent = "";
    var h = document.createElement("p"); h.className = "whx-main"; h.textContent = "Town Hall hours"; text.appendChild(h);
    rows.forEach(function(r){
      var l = document.createElement("p"), k = document.createElement("span");
      l.className = "whx-l"; k.className = "whx-k"; k.textContent = r[0] + ": ";
      l.appendChild(k); l.appendChild(document.createTextNode(r[1])); text.appendChild(l);
    });
    if(typeof data.phone === "string" && data.phone){ var p = document.createElement("p"); p.className = "whx-l"; p.textContent = data.phone; text.appendChild(p); }
    if(art.getAttribute("data-icon") !== "clock"){
      art.setAttribute("data-icon", "clock");
      art.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + ICONS.clock + "</svg>";
    }
    shownList = "";
    box.hidden = false;
    fit();
  }
  function syncSweep(){   // the light sweep keeps time with the clock, so a turn comes just after a sweep
    try {
      if(!document.getAnimations || box.hidden) return;
      var want = Date.now() % 5000;
      document.getAnimations().forEach(function(an){
        if(an.animationName !== "whx-sweep" || an.currentTime == null) return;
        var off = Math.abs(an.currentTime % 5000 - want);
        if(off > 150 && off < 4850) an.currentTime = an.currentTime - an.currentTime % 5000 + want;
      });
    } catch(e) {}
  }
  function load(){
    if(!window.fetch) return;
    fetch(URL + "?t=" + Date.now(), { cache:"no-store" })
      .then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(j){ if(j && typeof j === "object"){ data = j; draw(); } })
      .catch(function(){ /* keep what's showing; stays hidden if nothing has loaded */ });
  }
  window.addEventListener("resize", function(){ if(!box.hidden) fit(); });
  if(document.fonts && document.fonts.ready) document.fonts.ready.then(function(){ if(!box.hidden) fit(); });
  load(); setInterval(load, 15 * 60000);
  setInterval(function(){ draw(); syncSweep(); }, 1000);   // each turn on time; a new day changes the banner too
 }
 if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
