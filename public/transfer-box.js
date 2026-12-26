/* Transfer Station banner (winchesterwi.com, Transfer Station page). Goes with public/transfer-module.html
   in a Beaver Builder HTML module. Add as a JavaScript file in Simple Custom CSS and JS: footer, front end,
   all pages (it does nothing where the banner isn't).
   The electronics recycling block shows all year, full width. When "Bulk Dumpster closed for the season"
   is ticked in the Clerk Hub, the Bulk Dumpster block shows on the left and the electronics block shrinks
   to half, on the right (Luke, Dec 25 2026). The Hub saves website-notices.json in ClerkHubStatus;
   public_hours.py publishes it as public/website-notices.json. No Claude, no credits.
   If the file can't be read, the page keeps what it showed: the electronics block alone. */
(function(){
 function start(){
  var URL = "https://records.winchesterwi.com/public/website-notices.json";
  var wrap = document.getElementById("wts"); if(!wrap) return;
  var bulk = document.getElementById("wts-bulk"); if(!bulk) return;
  function show(on){
   bulk.hidden = !on;
   wrap.classList.toggle("wts-two", !!on);
  }
  function load(){
   if(!window.fetch) return;
   fetch(URL + "?t=" + Date.now(), { cache:"no-store" })
    .then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
    .then(function(d){ show(!!(d && d.bulk_dumpster_closed === true)); })
    .catch(function(){ /* keep what's showing */ });
  }
  load();
  setInterval(function(){ if(!document.hidden) load(); }, 15 * 60000);
 }
 if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
