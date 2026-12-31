/* Clerk Hub: the window sign's "This Week's Hours" page, drawn in the hub's sign preview
   (This week's hours, Communication tab; Luke, Dec 27 2026). This page holds no postings, no
   weather and no banner: only the hours page, between the sign's own header and footer, at the
   sign's real size (1080 x 1920), with the sign's own style sheets (sign.css, status.css) and the
   functions below copied word for word from the sign's status.js (version 1.22, winclerk/sign-live
   1a990e5). If the sign's hours page changes, copy them here again.
   The hub sends the week with postMessage: { type: "wh-sign-week", week, today }, where week is
   what sign_status.py would put in status.json as hours_week (worked out in hours.js from the
   hub's own week, unsaved changes included). Nothing here reads or writes anything. */
(function () {
  "use strict";
  var TZ = "America/Chicago";
  var today = "";
  function todayIso() { return today; }

  // 1.19: the week's hours page, redrawn (Luke's design A, Dec 25-26 2026). A compact table:
  // Saturday and Sunday share one row unless they differ (then all seven rows shrink to fit);
  // closed days in the closure banner's dark red, changed days in the hours banner's teal with a
  // gold "CHANGED THIS WEEK" chip under the part that changed; today has a gold outline that
  // pulses three times and takes the table's shape where it sits. The whole page grows to fill
  // the space it has (with or without a banner): first everything, until the widest day or hours
  // reach the edge of their column, then the rows get taller until the page is full.
  function renderHours(s) {
    var w = s.week, today = todayIso();
    var days = w.days.map(function (d) {
      var closedAll = !d.office && !d.phone && !!d.why;
      return { day: d.day, date: d.date, label: d.label || "", office: d.office || "", phone: d.phone || "", why: closedAll ? d.why : "",
               red: closedAll || !!d.holiday, oc: !!d.office_changed, pc: !!d.phone_changed,
               teal: !!d.changed && !d.holiday && !closedAll };
    });
    var sat = days[5], sun = days[6];
    if (sat.office === sun.office && sat.phone === sun.phone && sat.why === sun.why && !sat.red && !sun.red && !sat.teal && !sun.teal) {
      days = days.slice(0, 5).concat([{ day: "Sat\u2013Sun", date: today === sun.date ? sun.date : sat.date, label: spanLabel(sat.label, sun.label),
        office: sat.office, phone: sat.phone, why: "", red: false, teal: false, oc: false, pc: false }]);
    }
    var page = node("div", "wx-page hours-page" + (days.length === 7 ? " hp-seven" : ""));
    page.appendChild(node("div", "hp-chip", "TOWN HALL HOURS"));
    page.appendChild(node("h1", "hp-head", w.title || "This Week's Hours"));
    if (w.range) page.appendChild(node("div", "hp-range", w.range));
    var t = node("div", "hp-table");
    var hd = node("div", "hp-row hp-th");
    ["Day", "Office", "Phone"].forEach(function (x) { hd.appendChild(node("div", null, x)); });
    t.appendChild(hd);
    days.forEach(function (d) {
      var row = node("div", "hp-row" + (d.red ? " hp-red" : d.teal ? " hp-teal" : "") + (d.date === today ? " hp-today" : ""));
      var c1 = node("div", "hp-day");
      c1.appendChild(node("div", "hp-name", d.day));
      c1.appendChild(node("div", "hp-date", d.label));
      row.appendChild(c1);
      if (d.why) row.appendChild(node("div", "hp-closed", d.why === "Closed" ? "Closed" : "Closed: " + d.why));
      else {
        [[d.office, "Closed", d.oc], [d.phone, "Not answered", d.pc]].forEach(function (v) {
          var cell = node("div", "hp-cell " + (v[0] ? "hp-open" : "hp-off"));
          cell.appendChild(node("span", null, v[0] || v[1]));
          if (v[2] && d.teal) cell.appendChild(node("em", "hp-tag", "CHANGED THIS WEEK"));
          row.appendChild(cell);
        });
      }
      t.appendChild(row);
    });
    page.appendChild(t);
    if (Array.isArray(w.usual) && w.usual.length) {
      var us = node("div", "hp-usual");   // two lines: office, then phone
      w.usual.forEach(function (u, n) { us.appendChild(node("div", null, (n === 0 ? "Normal hours: " : "") + u + ".")); });
      page.appendChild(us);
    }
    if (w.phone) page.appendChild(node("div", "hp-phone", "Questions? Call the Town Clerk: " + w.phone));
    fitWhenShown(page);
    return page;
  }
  function spanLabel(a, b) {   // "December 26" + "December 27" -> "December 26–27"
    var x = a.split(" "), y = b.split(" ");
    return x.length === 2 && y.length === 2 && x[0] === y[0] ? x[0] + " " + x[1] + "\u2013" + y[1] : a + " \u2013 " + b;
  }
  // grow the page to fill its space; again whenever that space changes (a banner comes or goes)
  function fitWhenShown(page) {
    var last = "";
    function run() {
      if (!page.isConnected || !page.clientHeight) return;
      var key = page.clientWidth + "x" + page.clientHeight;
      if (key === last) return;
      last = key;
      try { fitHours(page); } catch (e) { /* keep the page at its base size */ }
    }
    if (window.ResizeObserver) new ResizeObserver(run).observe(page);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { last = ""; run(); });
    requestAnimationFrame(function () { requestAnimationFrame(run); });
  }
  function fitHours(page) {
    var lines = page.querySelectorAll(".hp-usual div, .hp-phone");
    function fits() {
      if (page.scrollHeight > page.clientHeight + 1) return false;
      var t = page.querySelector(".hp-table");
      if (t && t.scrollHeight > t.clientHeight + 1) return false;
      var last = page.lastElementChild;
      if (last && last.getBoundingClientRect().bottom > page.getBoundingClientRect().bottom - parseFloat(getComputedStyle(page).paddingBottom) + 1) return false;
      var cells = page.querySelectorAll(".hp-day, .hp-cell, .hp-closed");
      for (var i = 0; i < cells.length; i++) if (cells[i].scrollWidth > cells[i].clientWidth + 1) return false;
      return true;
    }
    function search(name, lo, hi) {   // the largest value of this setting that still fits
      page.style.setProperty(name, lo);
      if (!fits()) return lo;
      for (var n = 0; n < 14; n++) { var mid = (lo + hi) / 2; page.style.setProperty(name, mid.toFixed(4)); if (fits()) lo = mid; else hi = mid; }
      page.style.setProperty(name, lo.toFixed(4));
      return lo;
    }
    page.classList.add("hp-fitting");
    Array.prototype.forEach.call(lines, function (l) { l.style.fontSize = ""; });
    page.style.setProperty("--kv", 1);
    search("--k", 0.5, 2);
    search("--kv", 1, 3);
    // the normal hours and phone lines keep one size on every version; only a line that is too wide shrinks
    Array.prototype.forEach.call(lines, function (l) {
      var base = parseFloat(getComputedStyle(l).fontSize), size = base;
      while (l.scrollWidth > l.clientWidth + 1 && size > base * 0.6) { size -= base * 0.02; l.style.fontSize = size + "px"; }
    });
    page.classList.remove("hp-fitting");
  }

  function node(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  // ---------- the rest of the sign around the page (sign.js does this on the sign) ----------
  function $(id) { return document.getElementById(id); }
  function fmtTime(d) { return d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: TZ }); }
  function tickClock() {
    var n = new Date();
    $("clockTime").textContent = fmtTime(n);
    $("clockDay").textContent = n.toLocaleDateString("en-US", { weekday: "long", timeZone: TZ });
    $("clockDate").textContent = n.toLocaleDateString("en-US", { month: "long", day: "numeric", timeZone: TZ });
  }
  var last = "";
  function show(week, day) {
    var key = JSON.stringify([week, day]);
    if (key === last) return;
    last = key;
    today = day || "";
    var slide = document.querySelector(".slide");
    slide.textContent = "";
    var page = renderHours({ kind: "wx", hours: true, week: week });
    slide.appendChild(page);
    // restart the today pulses, as when the page comes round on the sign
    slide.classList.remove("on"); void slide.offsetWidth; slide.classList.add("on");
  }
  window.addEventListener("message", function (e) {
    if (e.source !== window.parent) return;
    var m = e.data;
    if (!m || m.type !== "wh-sign-week" || !m.week || !Array.isArray(m.week.days) || m.week.days.length !== 7) return;
    try { show(m.week, String(m.today || "")); } catch (err) { /* leave the page as it was */ }
  });
  tickClock();
  setInterval(tickClock, 15 * 1000);
  try { window.parent.postMessage({ type: "wh-sign-ready" }, "*"); } catch (e) { /* not in the hub */ }
})();
