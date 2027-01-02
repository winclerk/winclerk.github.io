/* ======================================================= Envelope printing for mail requests (Dec 2026)
   Luke asked (Dec 22, 2026) for a ready-to-print envelope wherever someone asks for something to be mailed:
   Electrolize in Winchester teal, the address centered on the envelope.
   Sizes (Luke): dog licenses go in a #10 envelope; operator's, accommodations and liquor licenses in a 9 x 13 clasp.
   The envelope page lives on the records portal (envelope.html in winclerk/winclerk.github.io), because this
   page can't print by itself. Each link opens it in a new tab with the name and address after "#", so the
   address stays in this browser and is never sent to a server. No connector calls, no credits.
   Used by:
     licenses.js   (Dog licenses, "Hand over the tag" card when the owner asked for the tag to be mailed)
     oplicenses.js (Operator's licenses, "Ready to hand over" card)
     this file     ("Print an envelope" link under the license type switch, blank, for anything else)
   Add another license type: call wchEnvelope.link({ size:"9x13", name, address:[lines] }) from its card.
   Address labels (Luke, Dec 31 2026): the office printer can't take 9 x 13 clasp envelopes, so every 9x13
   link now opens the address label page instead (labels.html on the records portal: Avery 1 x 2 5/8 in
   labels, 30 a sheet, with a picker for which label to start on). The callers in oplicenses.js and
   acclicenses.js still ask for size "9x13"; link() turns that into a "Print address label" link.
   #10 envelopes (dog licenses) are unchanged. */
{
const ENV = {
  url: "https://records.winchesterwi.com/envelope.html",
  labels: "https://records.winchesterwi.com/labels.html",
  sizes: { "10": "#10", "9x13": "9×13" },
};
const tidy = v => String(v == null ? "" : v).replace(/^'/, "").replace(/\s+/g, " ").trim();

/* An address typed on one line ("123 Main St, Winchester, WI 54557") becomes street + city lines.
   Anything that doesn't look like that stays as typed; the envelope page lets you fix it before printing. */
function split(text){
  const t = String(text == null ? "" : text).replace(/\r/g, "");
  if(/\n/.test(t)) return t.split("\n").map(tidy).filter(Boolean);
  const parts = t.split(",").map(tidy).filter(Boolean);
  if(parts.length >= 3 && /^[A-Za-z]{2}\.?\s+\d{5}(-\d{4})?$/.test(parts[parts.length - 1]))
    return [parts.slice(0, -2).join(", "), parts.slice(-2).join(", ")];
  if(parts.length >= 2 && /\b[A-Za-z]{2}\.?\s+\d{5}(-\d{4})?$/.test(parts[parts.length - 1]))
    return [parts.slice(0, -1).join(", "), parts[parts.length - 1]];
  return parts.length ? [parts.join(", ")] : [];
}
function url(o){
  o = o || {};
  const p = new URLSearchParams();
  p.set("s", ENV.sizes[o.size] ? o.size : "10");
  const to = [tidy(o.name)].concat((o.address || []).map(tidy)).filter(Boolean).join("\n");
  if(to) p.set("to", to);
  return ENV.url + "#" + p.toString();
}
/* address label page: same "#" handoff as the envelope page; several addresses go with a blank line between */
function labelUrl(o){
  o = o || {};
  const to = [tidy(o.name)].concat((o.address || []).map(tidy)).filter(Boolean).join("\n");
  return ENV.labels + (to ? "#" + new URLSearchParams({ to }).toString() : "");
}
function labelLink(o, label){
  const a = document.createElement("a");
  a.className = "btn ghost"; a.href = labelUrl(o); a.target = "_blank"; a.rel = "noopener";
  a.textContent = label || "Print address label ↗";
  return a;
}
function link(o, label){
  if(o && o.size === "9x13") return labelLink(o, label);   // 9 x 13 clasp envelopes now get an address label
  const a = document.createElement("a");
  a.className = "btn ghost"; a.href = url(o); a.target = "_blank"; a.rel = "noopener";
  a.textContent = label || "Print " + (ENV.sizes[o && o.size] || "#10") + " envelope ↗";
  return a;
}
window.wchEnvelope = { url, link, split, labelUrl, labelLink };

/* Blank "Print address labels" and "Print a #10 envelope" links on the Licenses tab, for mail the Hub
   doesn't list yet (liquor licenses and anything else). licswitch.js builds the switch bar before this file runs;
   if it isn't there, the link goes at the top of the Licenses panel. */
function addGeneral(){
  if(document.getElementById("envGeneral")) return;
  const panel = document.getElementById("panel-licenses"); if(!panel) return;
  const p = document.createElement("p"); p.className = "env-general"; p.id = "envGeneral";
  p.append(labelLink({}, "Print address labels ↗"), link({ size:"10" }, "Print a #10 envelope ↗"));
  const s = document.createElement("span"); s.className = "help"; s.textContent = "For anything else you're mailing. Type the address there.";
  p.append(s);
  const bar = document.getElementById("licSwitch");
  if(bar && bar.parentNode === panel) bar.after(p); else panel.prepend(p);
}
addGeneral();
}
