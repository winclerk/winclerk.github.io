/* Town Hall hours box (winchesterwi.com). Goes with public/hours-module.html in a Beaver Builder
   HTML module. Add as a JavaScript file in Simple Custom CSS and JS: Footer, on all pages
   (it does nothing where the box isn't). Same script as public/hours-block.html. */
(function(){
  var URL = "https://records.winchesterwi.com/public/hours.json";
  var NOTICE_DAYS = 2;   // show the box this many days before a closure, holiday or change of hours (the window sign's notice_days_before)
  var DAYS = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
  var MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  var box = document.getElementById("whx"); if(!box) return;
  var rows = document.getElementById("whx-rows"), range = document.getElementById("whx-range");
  var soon = document.getElementById("whx-soon"), usualP = document.getElementById("whx-usual");
  var bThis = document.getElementById("whx-this"), bNext = document.getElementById("whx-next");
  var alertBox = document.getElementById("whx-alert"), alertMain = document.getElementById("whx-alert-main"), alertSub = document.getElementById("whx-alert-sub");
  var data = null, offset = null;

  function pad(n){ return (n < 10 ? "0" : "") + n; }
  function iso(d){ return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()); }
  function todayCentral(){   // today's date at Town Hall, as a UTC-midnight Date
    var s = new Date().toLocaleDateString("en-CA", { timeZone:"America/Chicago" });   // YYYY-MM-DD
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : new Date(Date.UTC(new Date().getFullYear(), new Date().getMonth(), new Date().getDate()));
  }
  function add(d, n){ return new Date(d.getTime() + n * 864e5); }
  function wd(d){ return (d.getUTCDay() + 6) % 7; }   // 0 = Monday
  function longDate(d){ return DAYS[wd(d)] + ", " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate(); }
  function clock(v){
    var m = /^(\d{1,2}):(\d{2})$/.exec(String(v || "")); if(!m) return "";
    var h = +m[1], mi = +m[2];
    if(h === 12 && mi === 0) return "noon";
    return (h % 12 || 12) + (mi ? ":" + pad(mi) : "") + (h < 12 ? " AM" : " PM");
  }
  function span(s){ return s && s.from && s.to ? clock(s.from) + " \u2013 " + clock(s.to) : ""; }

  function dayInfo(d){
    var k = iso(d);
    var hol = data.holidays && data.holidays[k], ch = data.changes && data.changes[k];
    var closedWhy = data.closed && data.closed[k];
    if(data.closed && Object.prototype.hasOwnProperty.call(data.closed, k)) return { office:"", phone:"", why: closedWhy === "weather" ? "Closed due to weather" : "Closed" + (closedWhy ? ": " + closedWhy : ""), changed:true };
    if(ch) return { office: span(ch.office), phone: span(ch.phone), why: !ch.office && !ch.phone ? "Closed" + (ch.note ? ": " + ch.note : hol ? ": " + hol : "") : "", note: ch.note || "", changed:true };
    if(hol) return { office:"", phone:"", why:"Closed: " + hol, holiday:true };
    var us = usualOf(d);
    return { office:us.office, phone:us.phone, why:"" };
  }
  function usualOf(d){
    var u = data.usual || {}, name = DAYS[wd(d)];
    return { office: u.office && (u.office.days || []).indexOf(name) >= 0 ? span(u.office) : "",
             phone: u.phone && (u.phone.days || []).indexOf(name) >= 0 ? span(u.phone) : "" };
  }
  function el(tag, cls, text){ var e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
  function cell(cls, label, text){ var c = el("span", cls); c.setAttribute("role", "cell"); c.appendChild(el("span", "whx-lab", label + ": ")); c.appendChild(document.createTextNode(text)); return c; }

  function special(d){ var i = dayInfo(d); return !!(i.changed || i.holiday); }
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
  var ICON_WORDS = [
    [/christmas/i, "gift"], [/new year/i, "party-popper"], [/martin luther king|\bmlk\b/i, "heart-handshake"],
    [/presidents/i, "landmark"], [/memorial day/i, "ribbon"], [/juneteenth/i, "star"],
    [/independence day|fourth of july|4th of july/i, "flag"], [/labor day/i, "hammer"], [/columbus/i, "sailboat"],
    [/halloween/i, "ghost"], [/veterans/i, "flag"], [/thanksgiving/i, "wheat"]
  ];
  function iconFor(note){   // the same icon as the window sign
    if(note.kind === "hours") return "clock";
    for(var i = 0; i < ICON_WORDS.length; i++) if(ICON_WORDS[i][0].test(note.main)) return ICON_WORDS[i][1];
    return /weather/i.test(note.main) ? "cloud-lightning" : "calendar-x";
  }
  var LONG_DATE = /\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), (January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b/g;
  function shortDates(t){ return t.replace(LONG_DATE, function(m, d, mo, n){ return d.slice(0, 3) + ", " + mo.slice(0, 3) + " " + n; }); }
  function fit(t, max){ return t.length > max ? shortDates(t) : t; }   // the sign's line limits: 34 for dates, 45 for details
  function closedDay(d){ var i = dayInfo(d); return !!((i.changed || i.holiday) && !i.office && !i.phone && i.why); }
  function reason(d){   // the banner's reason, worded like the sign's
    var k = iso(d), hol = data.holidays && data.holidays[k], ch = data.changes && data.changes[k];
    if(data.closed && Object.prototype.hasOwnProperty.call(data.closed, k)){ var c = data.closed[k]; return c === "weather" ? " due to weather" : c ? ": " + c : ""; }
    if(ch) return ch.note ? ": " + ch.note : hol ? ": " + hol : "";
    return hol ? ": " + hol : "";
  }
  function changeText(d){   // "Office closed \u00b7 Phone 9 AM \u2013 noon", like the sign
    var i = dayInfo(d), u = usualOf(d), parts = [];
    if(i.office || u.office) parts.push(i.office ? "Office " + i.office : "Office closed");
    if(i.phone || u.phone) parts.push(i.phone ? "Phone " + i.phone : "Phone not answered");
    return parts.join(" \u00b7 ");
  }
  function lastClosed(d){ while(closedDay(add(d, 1))) d = add(d, 1); return d; }
  function reopen(last){   // when the office reopens and the phones are answered again
    var o = null, p = null;
    for(var n = 1; n <= 60 && !(o && p); n++){ var x = add(last, n), i = dayInfo(x); if(!o && i.office) o = x; if(!p && i.phone) p = x; }
    if(o && p && iso(o) === iso(p)) return fit("Reopens " + longDate(o) + ":", 45) + " " + fit("Office " + dayInfo(o).office + " \u00b7 Phone " + dayInfo(p).phone, 45);
    var out = [];
    if(p) out.push(fit("Phone answered " + longDate(p) + ": " + dayInfo(p).phone, 45));
    if(o) out.push(fit("Office reopens " + longDate(o) + ": " + dayInfo(o).office, 45));
    return out.join(" \u00b7 ");
  }
  function notice(today){   // today's banner, or the heads-up on the NOTICE_DAYS days before, as on the sign
    for(var n = 0; n <= NOTICE_DAYS; n++){
      var d = add(today, n); if(!special(d)) continue;
      var when = n === 0 ? "today" : (n === 1 ? "tomorrow, " : "") + longDate(d);
      if(closedDay(d)){
        var last = lastClosed(d);
        if(n > 0 && iso(last) !== iso(d)) when = (n === 1 ? "tomorrow, " : "") + fit(longDate(d) + " through " + longDate(last), 34);
        return { day:d, kind:"closed", main:"Town Hall office closed " + when + reason(d), sub: reopen(last) };
      }
      return { day:d, kind:"hours", main:"Town Hall hours " + when + ": " + changeText(d), sub: dayInfo(d).note || "" };
    }
    return null;
  }
  function draw(){
    if(!data) return;
    var today = todayCentral(), start = add(today, -wd(today));
    var note = notice(today);
    box.hidden = !note;                                         // nothing coming up: no box
    if(!note) return;
    alertBox.className = "whx-alert" + (note.kind === "hours" ? " whx-a-hours" : "");
    alertMain.textContent = note.main;
    alertSub.textContent = note.sub; alertSub.hidden = !note.sub;
    var ic = iconFor(note), art = document.getElementById("whx-art");
    if(art && art.getAttribute("data-icon") !== ic){
      art.setAttribute("data-icon", ic);
      art.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + ICONS[ic] + "</svg>";
    }
    if(offset === null) offset = note.day >= add(start, 7) ? 1 : 0;  // open on the week that has it
    start = add(start, 7 * offset);
    bThis.setAttribute("aria-pressed", offset === 0 ? "true" : "false");
    bNext.setAttribute("aria-pressed", offset === 1 ? "true" : "false");
    range.textContent = (offset === 0 ? "This week: " : "Next week: ") + longDate(start) + " to " + longDate(add(start, 6));
    rows.textContent = "";
    for(var i = 0; i < 7; i++){
      var d = add(start, i), info = dayInfo(d), isToday = iso(d) === iso(today);
      var r = el("div", "whx-row" + (isToday ? " whx-today" : "") + (info.holiday || (info.why && !info.office && !info.phone && info.changed) ? " whx-hol" : ""));
      r.setAttribute("role", "row");
      var c1 = el("span", "whx-day"); c1.setAttribute("role", "rowheader");
      var b = el("b", null, DAYS[wd(d)]); if(isToday) b.appendChild(el("span", "whx-now", "Today"));
      c1.appendChild(b); c1.appendChild(el("small", null, MONTHS[d.getUTCMonth()] + " " + d.getUTCDate()));
      r.appendChild(c1);
      if(!info.office && !info.phone && info.why){
        var c = el("span", "whx-closed", info.why); c.setAttribute("role", "cell"); r.appendChild(c);
      } else {
        r.appendChild(cell(info.office ? "whx-open" : "whx-off", "Office", info.office || "Closed"));
        r.appendChild(cell(info.phone ? "whx-open" : "whx-off", "Phone", info.phone || "Not answered"));
        if(info.changed) r.appendChild(el("span", "whx-tag", "Different hours" + (info.note ? ": " + info.note : "")));
      }
      rows.appendChild(r);
    }
    // coming up: the next few days after this week that aren't the usual hours
    var items = [], end = add(start, 7);
    for(var n = 0; n < 60 && items.length < 3; n++){
      var x = add(end, n), inf = dayInfo(x);
      if(!inf.changed && !inf.holiday) continue;
      var what = !inf.office && !inf.phone ? (inf.why || "Closed") : [inf.office ? "Office " + inf.office : "", inf.phone ? "Phone " + inf.phone : ""].filter(Boolean).join(", ") + (inf.note ? " (" + inf.note + ")" : "");
      items.push(longDate(x) + ": " + what);
    }
    soon.textContent = "";
    soon.hidden = !items.length;
    if(items.length){
      soon.appendChild(el("p", null, "Coming up"));
      var ul = el("ul"); items.forEach(function(t){ ul.appendChild(el("li", null, t)); }); soon.appendChild(ul);
    }
    var u = data.usual || {}, parts = [];
    function list(x){ return (x.days || []).map(function(n){ return n; }).join(", "); }
    if(u.office && u.office.days && u.office.days.length) parts.push("Office " + list(u.office) + ", " + span(u.office));
    if(u.phone && u.phone.days && u.phone.days.length) parts.push("Phone " + list(u.phone) + ", " + span(u.phone));
    usualP.textContent = parts.length ? "Usual hours: " + parts.join(". ") + ". Closed on federal holidays." : "";
  }
  function fail(){ /* hours file not available: the box stays as it was (hidden until there's news) */ }
  function load(){
    fetch(URL + "?t=" + Date.now(), { cache:"no-store" })
      .then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(j){ if(j && typeof j === "object" && j.usual){ data = j; draw(); } else fail(); })
      .catch(fail);
  }
  bThis.addEventListener("click", function(){ offset = 0; draw(); });
  bNext.addEventListener("click", function(){ offset = 1; draw(); });
  load(); setInterval(load, 15 * 60000);
})();
