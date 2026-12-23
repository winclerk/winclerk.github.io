/* Town Hall hours box (winchesterwi.com). Goes with public/hours-module.html in a Beaver Builder
   HTML module. Add as a JavaScript file in Simple Custom CSS and JS: Footer, on all pages
   (it does nothing where the box isn't). Same script as public/hours-block.html. */
(function(){
  var URL = "https://records.winchesterwi.com/public/hours.json";
  var NOTICE_DAYS = 7;   // show the box when a closure, holiday or change of hours is within this many days
  var DAYS = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
  var MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  var box = document.getElementById("whx"); if(!box) return;
  var rows = document.getElementById("whx-rows"), range = document.getElementById("whx-range");
  var soon = document.getElementById("whx-soon"), usualP = document.getElementById("whx-usual");
  var bThis = document.getElementById("whx-this"), bNext = document.getElementById("whx-next");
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
    var k = iso(d), u = data.usual || {}, name = DAYS[wd(d)];
    var hol = data.holidays && data.holidays[k], ch = data.changes && data.changes[k];
    var closedWhy = data.closed && data.closed[k];
    if(closedWhy) return { office:"", phone:"", why: closedWhy === "weather" ? "Closed due to weather" : "Closed" + (closedWhy ? ": " + closedWhy : ""), changed:true };
    if(ch) return { office: span(ch.office), phone: span(ch.phone), why: !ch.office && !ch.phone ? "Closed" + (ch.note ? ": " + ch.note : hol ? ": " + hol : "") : "", note: ch.note || "", changed:true };
    if(hol) return { office:"", phone:"", why:"Closed: " + hol, holiday:true };
    var o = u.office && (u.office.days || []).indexOf(name) >= 0 ? span(u.office) : "";
    var p = u.phone && (u.phone.days || []).indexOf(name) >= 0 ? span(u.phone) : "";
    return { office:o, phone:p, why:"" };
  }
  function el(tag, cls, text){ var e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
  function cell(cls, label, text){ var c = el("span", cls); c.setAttribute("role", "cell"); c.appendChild(el("span", "whx-lab", label + ": ")); c.appendChild(document.createTextNode(text)); return c; }

  function special(d){ var i = dayInfo(d); return !!(i.changed || i.holiday); }
  function firstNotice(today){   // the first day from today on, within NOTICE_DAYS, that isn't the usual hours
    for(var n = 0; n <= NOTICE_DAYS; n++){ var d = add(today, n); if(special(d)) return d; }
    return null;
  }
  function draw(){
    if(!data) return;
    var today = todayCentral(), start = add(today, -wd(today));
    var first = firstNotice(today);
    box.hidden = !first;                                        // nothing coming up: no box
    if(!first) return;
    if(offset === null) offset = first >= add(start, 7) ? 1 : 0;  // open on the week that has it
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
