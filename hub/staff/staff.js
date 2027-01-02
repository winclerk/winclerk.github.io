/* staff.js: the staff Hub's Microsoft 365 sign-in (Luke, Dec 31, 2026: everyone gets the same Hub he has).
   Loaded at the top of the Hub's index.html (tools/build_staff_hub.py puts it there), before any Hub script.
   It stands in for Claude's page runtime: window.claude.use("mcp") resolves, once the person has signed in,
   to graphmcp.js answering the Hub's Microsoft 365 calls with their own Microsoft sign-in.
   Only people assigned to the Entra app "Winchester Clerk Hub" can sign in at all.
   No Claude, no credits. */
(function(){
"use strict";
const cfg = window.STAFF_HUB_CONFIG || {};
const NOTICE_KEY = "wchStaffHubNotice1";
const ROOT = document.documentElement.dataset.root || "";          // "../" on the board page (hub/board/)
const ON_BOARD = document.documentElement.dataset.page === "board";
document.documentElement.classList.add("staff-hub");

let resolveMcp;
const mcpReady = new Promise(ok => { resolveMcp = ok; });
window.claude = Object.freeze({ use(name){ return name === "mcp" ? mcpReady : Promise.resolve(null); } });

function el(tag, cls, text){ const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; }
function onBody(fn){ if(document.body) fn(); else document.addEventListener("DOMContentLoaded", fn, { once:true }); }

/* The Hub's own messages for Claude-only parts read as if something were broken here. Reword them in
   place (the Hub's files stay exactly as they are in the Clerk's Claude Hub). */
const REWORD = [
  [/Make isn't connected in this view\. Open the hub in the Claude app or claude\.ai\./g,
   "this Hub doesn't start GitHub runs itself, so the next scheduled run picks it up, usually within 30 minutes on weekdays."],
  [/Claude Code Remote isn't (?:connected|available) in this view\. Open the hub in the Claude app or claude\.ai\./g,
   "Runs start from the Clerk's Claude Hub."],
  [/Add the Make connector in claude\.ai Settings → Connectors to check this\./g,
   "Checked in the Clerk's Claude Hub."],
  [/Asking Claude isn't available in this view\. Open the hub in the Claude app or claude\.ai\./g,
   "Ask Claude is only in the Clerk's Claude Hub."]
];
/* Short Term Rental tax returns are confidential to the Treasurer (Ordinance 2026-08, VI.L), and their folder
   is shared only with the Treasurer and the Clerk (Luke, Jan 2, 2027: "Close it to Adeline"). When SharePoint
   turns this person away from that folder, the returns section says why instead of "refused the request". */
const RETURNS_FOLDER = "01UVO6XCUJ2S3LR5DZ5RGIOHRT5FVNOJRF";
const denied = new Set();
function noteDenied(url){ if(String(url).includes(RETURNS_FOLDER)){ denied.add(RETURNS_FOLDER); const s = document.getElementById("qrSection"); if(s) reword(s); } }
function rewordReturns(node){
  if(!denied.has(RETURNS_FOLDER)) return;
  const sec = node.parentElement && node.parentElement.closest("#qrSection");
  if(sec && /Microsoft 365 refused the request\./.test(node.nodeValue))
    node.nodeValue = node.nodeValue.replace(/Microsoft 365 refused the request\./g, "Short Term Rental tax returns are open only to the Treasurer and the Clerk.");
}
function reword(node){
  if(node.nodeType === 3){
    rewordReturns(node);
    let t = node.nodeValue, n = t;
    if(!/in this view|Add the Make connector/.test(t)) return;
    for(const [re, to] of REWORD) n = n.replace(re, to);
    if(n !== t) node.nodeValue = n;
    return;
  }
  if(node.nodeType !== 1) return;
  const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  for(let x = walk.nextNode(); x; x = walk.nextNode()) reword(x);
}
onBody(() => {
  reword(document.body);
  new MutationObserver(list => { for(const m of list){ if(m.type === "characterData") reword(m.target); else m.addedNodes.forEach(reword); } })
    .observe(document.body, { childList:true, subtree:true, characterData:true });
});

let gate = null;
function showGate(kind, detail){
  onBody(() => {
    if(!gate){
      gate = el("div", "sh-gate"); gate.setAttribute("role", "dialog"); gate.setAttribute("aria-modal", "true"); gate.setAttribute("aria-labelledby", "shTitle");
      document.body.append(gate);
    }
    gate.replaceChildren();
    const card = el("div", "sh-card");
    const logo = el("img", "sh-logo"); logo.src = ROOT + "logo.png"; logo.alt = "Town of Winchester, Wisconsin"; logo.width = 98; logo.height = 64;
    const h = el("h1", null, "Clerk Hub"); h.id = "shTitle";
    card.append(logo, h);
    if(kind === "setup"){
      card.append(el("p", null, "The Clerk Hub's Microsoft sign-in isn't set up yet."),
                  el("p", "sh-help", "The Clerk finishes it in Microsoft Entra (STAFF-HUB-SETUP.md in the Town's GitHub repository)."));
    } else if(kind === "norole"){
      card.append(el("p", null, "You're signed in, but your account doesn't have a Clerk Hub role yet."),
                  el("p", "sh-help", "Ask the Town Clerk to add you."));
      const o = el("button", "sh-btn sh-small", "Sign out"); o.type = "button";
      o.addEventListener("click", () => pca.logoutRedirect({ account, postLogoutRedirectUri:location.origin + location.pathname }));
      card.append(o);
    } else if(kind === "busy"){
      card.append(el("p", null, "Signing you in…"));
    } else {
      card.append(el("p", null, "Sign in with your Town of Winchester Microsoft 365 account."));
      if(detail) card.append(el("p", "sh-msg", detail));
      const b = el("button", "sh-btn", "Sign in"); b.type = "button";
      b.addEventListener("click", signIn);
      card.append(b);
      setTimeout(() => b.focus(), 0);
    }
    gate.append(card);
    gate.hidden = false;
  });
}
function hideGate(){ if(gate) gate.hidden = true; }

function errorText(e){
  const s = String(e && (e.errorMessage || e.message) || "");
  if(/AADSTS50105/.test(s)) return "Your account isn't set up for the Clerk Hub yet. Ask the Town Clerk to add you.";
  if(/AADSTS65001|consent/i.test(s)) return "The Clerk Hub is waiting on the Town's admin approval in Microsoft Entra.";
  if(/user_cancelled|cancel/i.test(s)) return "";
  return "Microsoft didn't finish the sign-in. Try again.";
}

let pca = null, account = null;
async function signIn(){
  showGate("busy");
  try{ await pca.loginRedirect({ scopes:cfg.scopes, prompt:"select_account" }); }
  catch(e){ showGate("signin", errorText(e)); }
}
async function getToken(){
  const req = { scopes:cfg.scopes, account };
  try{ return (await pca.acquireTokenSilent(req)).accessToken; }
  catch(e){
    if(e instanceof msal.InteractionRequiredAuthError || /interaction_required|login_required|consent_required/.test(String(e && e.errorCode))){
      await pca.acquireTokenRedirect(req);     // leaves the page; the Hub reloads signed in
    }
    throw e;
  }
}

function accountChip(){
  onBody(() => {
    const chip = el("aside", "sh-chip"); chip.setAttribute("aria-label", "Your account");
    chip.append(el("span", "sh-who", account.name || account.username));
    if(!ON_BOARD){ const b = el("a", "sh-out", "Town Board page"); b.href = "board/"; chip.append(b); }   // staff see what the board sees
    const out = el("button", "sh-out", "Sign out"); out.type = "button";
    out.addEventListener("click", () => pca.logoutRedirect({ account, postLogoutRedirectUri:location.origin + location.pathname }));
    chip.append(out);
    document.body.append(chip);
    let seen = ON_BOARD; try{ seen = seen || localStorage.getItem(NOTICE_KEY) === "1"; }catch(e){}
    if(!seen){
      const n = el("div", "sh-note"); n.setAttribute("role", "status");
      n.append(el("p", null, "This is the Clerk Hub with your own Microsoft sign-in. Buttons that need Claude (running workflows, Ask Claude) stay in the Clerk's Hub, and what you save here is picked up at GitHub's next run, usually within 30 minutes on weekdays."));
      const ok = el("button", "sh-btn sh-small", "Got it"); ok.type = "button";
      ok.addEventListener("click", () => { n.remove(); try{ localStorage.setItem(NOTICE_KEY, "1"); }catch(e){} });
      n.append(ok);
      document.body.append(n);
    }
  });
}

async function start(){
  if(!cfg.clientId || typeof msal === "undefined"){ showGate("setup"); return; }
  pca = new msal.PublicClientApplication({
    auth:{ clientId:cfg.clientId, authority:"https://login.microsoftonline.com/" + (cfg.tenant || "organizations"),
           redirectUri:location.origin + location.pathname, postLogoutRedirectUri:location.origin + location.pathname },
    cache:{ cacheLocation:"localStorage" }
  });
  await pca.initialize();
  let res = null;
  try{ res = await pca.handleRedirectPromise(); }
  catch(e){ showGate("signin", errorText(e)); return; }
  account = (res && res.account) || pca.getActiveAccount() || pca.getAllAccounts()[0] || null;
  if(!account){ showGate("signin"); return; }
  pca.setActiveAccount(account);
  try{ await getToken(); }
  catch(e){ showGate("signin", errorText(e)); return; }
  /* Roles on the Entra app (STAFF-HUB-SETUP.md): Staff gets the whole Hub; Chair and Supervisor get the
     board page (Luke, Jan 2 2027). What each can change is checked again by GitHub (board_hub.py). */
  const roles = ((account.idTokenClaims && account.idTokenClaims.roles) || []).map(String);
  const who = { staff:roles.includes("Staff"), chair:roles.includes("Chair"), supervisor:roles.includes("Supervisor") };
  window.STAFF_HUB_USER = Object.freeze({ name:account.name || "", email:String(account.username || "").toLowerCase(), roles:Object.freeze(roles.slice()),
                                          staff:who.staff, chair:who.chair, supervisor:who.supervisor });
  if(!ON_BOARD && !who.staff){
    if(who.chair || who.supervisor){ location.replace("board/"); return; }
    showGate("norole"); return;
  }
  if(ON_BOARD && !(who.staff || who.chair || who.supervisor)){ showGate("norole"); return; }
  hideGate();
  accountChip();
  resolveMcp(WinchesterGraphMcp.createGraphMcp({ getToken, onDenied:noteDenied }));
}
showGate("busy");
start().catch(e => showGate("signin", errorText(e)));
})();
