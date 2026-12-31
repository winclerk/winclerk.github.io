{
/* ======================================================= Tab links (all tabs)
   Puts the links at the top of each tab section ("Open Next Meeting ↗", "Open the register ↗" and
   the like) in a row of link buttons right under the section's heading (Luke picked this layout,
   Dec 22 2026). Every section heading is a ".lic-head" with a ".lic-tools" row holding its status
   text, its buttons (Refresh, Paper application…) and its links (a[target=_blank]). Only the links
   move; the status text and buttons stay by the heading, and every link keeps its id, address and
   handlers. A section added later gets its row by itself, as long as its heading uses
   .lic-head/.lic-tools and this file loads after it. Nothing is read or saved: no connectors, no credits. */
const SVGNS = "http://www.w3.org/2000/svg";
function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function icon(){   // small "opens in a new tab" arrow, decoration only
  const s = document.createElementNS(SVGNS, "svg"); s.setAttribute("viewBox", "0 0 16 16"); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "tl-ext");
  const p = document.createElementNS(SVGNS, "path"); p.setAttribute("d", "M6 3h7v7M13 3 4 12"); p.setAttribute("fill", "none"); p.setAttribute("stroke", "currentColor"); p.setAttribute("stroke-width", "1.6"); p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round");
  s.append(p); return s;
}

/* "Open the register ↗" -> "Register", "Open Next Meeting ↗" -> "Next Meeting" */
function shortLabel(t){
  let s = String(t || "").replace(/\s*↗\s*$/, "").replace(/^Open (the )?/i, "").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : String(t || "");
}

/* every heading's links, with where each lived and its old text, so the row can be undone (tests) */
let found = [], made = [];
function apply(){
  undo();
  for(const tools of document.querySelectorAll(".lic-head > .lic-tools")){
    const links = [...tools.querySelectorAll(":scope > a[target=\"_blank\"]")];
    if(!links.length) continue;
    const head = tools.parentNode, h2 = head.querySelector("h2");
    const nav = el("nav", "tl-bar"); nav.setAttribute("aria-label", (h2 ? h2.textContent.trim() : "Section") + " links");
    const ul = el("ul", "tl-chips");
    for(const a of links){
      found.push({ a, tools, text: a.textContent });
      a.textContent = ""; a.classList.add("tl-link");
      a.append(el("span", null, shortLabel(found[found.length - 1].text)), icon(), el("span", "sr", " (opens in a new tab)"));
      const li = el("li"); li.append(a); ul.append(li);
    }
    nav.append(ul); head.after(nav); made.push(nav);
  }
}
function undo(){
  for(const f of found){ f.a.textContent = f.text; f.a.classList.remove("tl-link"); f.tools.append(f.a); }
  for(const m of made) m.remove();
  found = []; made = [];
}

apply();

// exposed for automated tests only
window.__tlTest = { apply, undo, shortLabel, found: () => found };
}
