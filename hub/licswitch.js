/* License type switch for the Licenses tab.
   Every license type lives in its own <section> inside #panel-licenses, marked with
   data-lic-type="key" and data-lic-label="Button text". This file turns them into a row of
   switch buttons at the top of the tab and shows one type at a time.
   Dog licenses (licenses.js) are wrapped here; Operator's licenses come from oplicenses.js.
   To add a license type later: give its section those two attributes, load its script before
   this one, and have it send its waiting count with
   window.dispatchEvent(new CustomEvent("wch-lic-count", { detail: { type:"key", n: count } })).
   The last type picked is remembered in this browser only. */
{
const LSKEY = "wchLicType";
const panel = document.getElementById("panel-licenses");
if(panel && !document.getElementById("licSwitch")){
  // Dog licenses: everything in the panel that isn't already its own license section
  const dog = document.createElement("section");
  dog.id = "licPane-dog"; dog.dataset.licType = "dog"; dog.dataset.licLabel = "Dog";
  [...panel.children].filter(c => !c.dataset.licType).forEach(c => dog.appendChild(c));
  panel.prepend(dog);

  const panes = [...panel.querySelectorAll(":scope > [data-lic-type]")];
  const bar = document.createElement("div");
  bar.className = "licswitch"; bar.id = "licSwitch"; bar.setAttribute("role", "group"); bar.setAttribute("aria-label", "License type");
  const counts = Object.assign({}, window.wchLicCounts || {});
  const buttons = panes.map(p => {
    const key = p.dataset.licType;
    if(!p.id) p.id = "licPane-" + key;
    p.classList.add("licpane");
    const b = document.createElement("button");
    b.type = "button"; b.id = "licBtn-" + key; b.dataset.licType = key; b.setAttribute("aria-controls", p.id);
    const name = document.createElement("span"); name.textContent = p.dataset.licLabel || key;
    const n = document.createElement("span"); n.className = "badge"; n.hidden = true; n.setAttribute("aria-hidden", "true");
    b.append(name, n);
    b.addEventListener("click", () => show(key, true));
    return b;
  });
  bar.append(...buttons);
  panel.prepend(bar);

  function paint(){
    buttons.forEach(b => {
      const k = b.dataset.licType, n = counts[k] | 0, badge = b.querySelector(".badge"), label = b.firstChild.textContent;
      badge.hidden = !n; badge.textContent = n > 99 ? "99+" : String(n);
      b.setAttribute("aria-label", label + (n ? ", " + n + (n === 1 ? " needs" : " need") + " attention" : ""));
    });
  }
  function show(key, remember){
    if(!panes.some(p => p.dataset.licType === key)) key = panes[0].dataset.licType;
    panes.forEach(p => { p.hidden = p.dataset.licType !== key; });
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.licType === key)));
    if(remember){ try{ localStorage.setItem(LSKEY, key); }catch(e){} }
  }
  window.addEventListener("wch-lic-count", e => {
    const d = e.detail || {}; if(!d.type) return;
    counts[d.type] = Math.max(0, d.n | 0); paint();
  });
  let start = null; try{ start = localStorage.getItem(LSKEY); }catch(e){}
  show(start || "dog"); paint();
}
}
