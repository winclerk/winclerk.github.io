/* Homepage quick-link buttons (winchesterwi.com homepage). Goes with public/homepage-buttons-module.html in a
   Beaver Builder HTML module. Add as a JavaScript file in Simple Custom CSS and JS: footer, front end, all
   pages (it does nothing where the buttons aren't).
   The Clerk Hub's Homepage buttons screen saves homepage-buttons.json in ClerkHubStatus; public_hours.py
   publishes the homepage row as public/homepage-buttons.json. This shows the buttons that are on today,
   in that order: "always" buttons, and dated buttons between their From and Until days (both included).
   "Every year" buttons repeat on the same month and day each year, also across New Year (Nov 1 to Jan 31).
   The last list read is kept in this browser, so the next visit draws it at once. If the file can't be
   read and nothing is kept, the buttons written in the module stay. No Claude, no credits.
   Luke, Dec 26 2026. */
(function(){
 var URL = "https://records.winchesterwi.com/public/homepage-buttons.json";
 var KEEP = "winchesterHomeButtons";
 // Icons from Lucide (lucide.dev), ISC License. Copyright (c) Lucide Contributors 2022; portions
 // Copyright (c) Cole Bemis 2013-2022 (Feather, MIT). Permission to use, copy, modify, and/or
 // distribute with or without fee is granted, provided this notice appears in all copies.
 // Provided "AS IS", without warranty. "road" and "spark" are the Town's own.
 var ICONS = {
  chat: '<path d="M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/><path d="M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1"/>',
  house: '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  dollar: '<circle cx="12" cy="12" r="10"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 18V6"/>',
  road: '<path d="M4 22 L9 2"/><path d="M20 22 L15 2"/><path d="M12 4 v3"/><path d="M12 11 v3"/><path d="M12 18 v3"/>',
  spark: '<path d="M12 3 L13.8 8.2 L19 10 L13.8 11.8 L12 17 L10.2 11.8 L5 10 L10.2 8.2 Z"/><path d="M19 15 v4"/><path d="M17 17 h4"/><path d="M5 17 v3"/><path d="M3.5 18.5 h3"/>',
  cal: '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
  mega: '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  vote: '<path d="m9 12 2 2 4-4"/><path d="M5 7c0-1.1.9-2 2-2h10a2 2 0 0 1 2 2v12H5V7Z"/><path d="M22 19H2"/>',
  snow: '<line x1="2" x2="22" y1="12" y2="12"/><line x1="12" x2="12" y1="2" y2="22"/><path d="m20 16-4-4 4-4"/><path d="m4 8 4 4-4 4"/><path d="m16 4-4 4-4-4"/><path d="m8 20 4-4 4 4"/>',
  hall: '<line x1="3" x2="21" y1="22" y2="22"/><line x1="6" x2="6" y1="18" y2="11"/><line x1="10" x2="10" y1="18" y2="11"/><line x1="14" x2="14" y1="18" y2="11"/><line x1="18" x2="18" y1="18" y2="11"/><polygon points="12 2 20 7 4 7"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'
 };
 function pad(n){ return (n < 10 ? "0" : "") + n; }
 function today(){ var d = new Date(); return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
 function isDate(s){ return typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s); }
 // is button b on, on day t (YYYY-MM-DD)?
 function isOn(b, t){
  if(!b || b.when !== "dates") return true;
  if(!isDate(b.from) || !isDate(b.until)) return true;
  if(!b.yearly) return b.from <= t && t <= b.until;
  var md = t.slice(5), f = b.from.slice(5), u = b.until.slice(5);
  return f <= u ? (f <= md && md <= u) : (md >= f || md <= u);   // across New Year
 }
 function safeLink(s){
  s = typeof s === "string" ? s : "";
  if(/^\/(?!\/)[^\s"'<>`\\]*$/.test(s)) return s;
  if(/^https:\/\/[^\s"'<>`\\@\/]+(\/[^\s"'<>`\\]*)?$/.test(s)) return s;
  return null;
 }
 function button(b){
  var link = safeLink(b.link); if(!link || !b.title) return null;
  var a = document.createElement("a"); a.className = "whb-b"; a.href = link;
  var i = document.createElement("span"); i.className = "whb-i"; i.setAttribute("aria-hidden", "true");
  i.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" focusable="false">' + (ICONS[b.icon] || ICONS.info) + "</svg>";
  var t = document.createElement("span"); t.className = "whb-t";
  var s = document.createElement("strong"); s.textContent = String(b.title); t.appendChild(s);
  if(b.line){ var l = document.createElement("span"); l.textContent = String(b.line); t.appendChild(l); }
  var r = document.createElement("span"); r.className = "whb-a"; r.setAttribute("aria-hidden", "true"); r.textContent = "\u2192";
  a.appendChild(i); a.appendChild(t); a.appendChild(r);
  return a;
 }
 function draw(box, data){
  if(!data || !Array.isArray(data.buttons)) return false;
  var t = today(), out = [];
  for(var k = 0; k < data.buttons.length && out.length < 4; k++){
   if(!isOn(data.buttons[k], t)) continue;
   var a = button(data.buttons[k]); if(a) out.push(a);
  }
  while(box.firstChild) box.removeChild(box.firstChild);
  for(var j = 0; j < out.length; j++) box.appendChild(out[j]);
  box.setAttribute("data-n", String(out.length));
  return true;
 }
 function start(){
  var box = document.getElementById("whb"); if(!box) return;
  var kept = null;
  try{ kept = JSON.parse(localStorage.getItem(KEEP) || "null"); }catch(e){ kept = null; }
  if(kept) draw(box, kept);
  if(!window.fetch) return;
  function load(){
   fetch(URL + "?t=" + Date.now(), { cache: "no-store" })
    .then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
    .then(function(d){ if(draw(box, d)){ try{ localStorage.setItem(KEEP, JSON.stringify({ buttons: d.buttons })); }catch(e){} } })
    .catch(function(){ /* keep what's showing */ });
  }
  load();
  setInterval(function(){ if(!document.hidden) load(); }, 15 * 60000);
 }
 window.__whbTest = { isOn: isOn, safeLink: safeLink };
 if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
