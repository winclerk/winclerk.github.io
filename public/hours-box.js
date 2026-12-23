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
    if(o && p && iso(o) === iso(p)) return "Reopens " + longDate(o) + ": Office " + dayInfo(o).office + " \u00b7 Phone " + dayInfo(p).phone;
    var out = [];
    if(p) out.push("Phone answered " + longDate(p) + ": " + dayInfo(p).phone);
    if(o) out.push("Office reopens " + longDate(o) + ": " + dayInfo(o).office);
    return out.join(" \u00b7 ");
  }
  function notice(today){   // today's banner, or the heads-up on the NOTICE_DAYS days before, as on the sign
    for(var n = 0; n <= NOTICE_DAYS; n++){
      var d = add(today, n); if(!special(d)) continue;
      var when = n === 0 ? "today" : (n === 1 ? "tomorrow, " : "") + longDate(d);
      if(closedDay(d)){
        var last = lastClosed(d);
        if(n > 0 && iso(last) !== iso(d)) when += " through " + longDate(last);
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
