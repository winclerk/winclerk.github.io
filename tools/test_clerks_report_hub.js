/* test_clerks_report_hub.js: offline checks for hub/clerksreport.js's pure parts (the review list, the calendar
   checklist and the note for GitHub). Plain Node, no packages:  node tools/test_clerks_report_hub.js */
"use strict";
const fs = require("fs"), path = require("path");
global.window = {}; global.document = { querySelector: () => null, addEventListener: () => {} };
global.localStorage = { getItem: () => null, setItem: () => {} };
eval(fs.readFileSync(path.join(__dirname, "..", "hub", "clerksreport.js"), "utf8"));
const T = window.__crTest;
let fails = 0;
function ok(c, what){ if(!c){ fails++; console.log("FAIL:", what); } }

ok(T.crSimilar("Sent the weekly Town News (Dec. 8 edition).", "Sent the weekly Town News (Dec. 8 and 15 editions)."), "same thing");
ok(!T.crSimilar("December 23 Special Town Board Meeting held.", "November 13 Special Town Board Meeting held as scheduled."), "different dates");
const calText = JSON.stringify([
  { subject:"WTA Vilas County Unit Meeting", start:{ dateTime:"2026-12-17T18:00:00" } },
  { subject:"Regular Town Board Meeting", start:{ dateTime:"2027-01-11T18:00:00" } },
  { subject:"Clerk office hours", start:{ dateTime:"2026-12-21T10:00:00" } },
  { subject:"Vilas County clerks training", start:{ dateTime:"2027-01-20T09:00:00" } },
  { subject:"Vilas County clerks training", start:{ dateTime:"2027-01-20T09:00:00" } }]);
const cal = T.crCalendar(calText);
ok(cal.length === 2 && cal[0].subject === "WTA Vilas County Unit Meeting", "calendar: board meetings, routine blocks and repeats left out");
ok(T.crCalLine(cal[0], "2027-01-11") === "WTA Vilas County Unit Meeting (Dec. 17).", T.crCalLine(cal[0], "2027-01-11"));
ok(T.crCalLine(cal[1], "2027-01-11") === "Vilas County clerks training: Wednesday, January 20, 2027.", T.crCalLine(cal[1], "2027-01-11"));

const view = { meeting:{ date:"2027-01-11", title:"Regular Town Board Meeting - January 11, 2027", kind:"regular" },
  since:{ date:"2026-12-14" }, window:{ start:"2026-12-15", end:"2027-01-11" },
  last_report:{ name:"x.docx", lines:["Hosted the WTA Vilas County Unit Meeting at Town Hall (Dec. 17)."] },
  items:[{ id:"lic-dog", text:"Dog licenses: 4 received.", section:"Licenses & Permits", kind:"count", default:true },
         { id:"pr-website", text:"Website: news from SharePoint.", section:"Website Updates", default:true },
         { id:"old", text:"Road certification done.", section:"Projects & Operations", default:false, repeat:"Already in the December 14 report" }] };
const lines = T.crCleanLines({ lines:[{ id:"l1", text:"Went to the WTA clerk training.", section:"Meetings & Agendas", meeting:"2027-01-11" },
                                      { id:"l0", text:"Old meeting's line.", section:"Coming Up", meeting:"2026-12-14" }] });
let picks = { t:{}, e:{}, skipCal:false };
let rows = T.crRows(view, lines, cal, picks);
ok(rows.map(r => r.id).join(",") === ["own-l1", cal[0].id, "lic-dog", "pr-website", "old", cal[1].id].join(","), "section order: " + rows.map(r => r.id));
ok(!rows.find(r => r.id === "own-l0"), "another meeting's own lines stay out");
ok(rows.filter(r => r.cal).every(r => !r.ticked), "calendar lines start unticked");
ok(rows.find(r => r.id === cal[0].id).repeat, "a calendar line the last report had is marked");
ok(!rows.find(r => r.id === "old").ticked && rows.find(r => r.id === "lic-dog").ticked, "defaults from GitHub");
picks = { t:{ [cal[1].id]:true, "lic-dog":false }, e:{ "pr-website":"The website now shows news from SharePoint." }, skipCal:false };
rows = T.crRows(view, lines, cal, picks);
const note = T.crNote(view, rows, 1798880000000);
ok(note.kind === "make" && note.meeting_date === "2027-01-11", "note header");
ok(JSON.stringify(note.sections) === JSON.stringify([
  { title:"Meetings & Agendas", lines:["Went to the WTA clerk training."] },
  { title:"Website Updates", lines:["The website now shows news from SharePoint."] },
  { title:"Coming Up", lines:["Vilas County clerks training: Wednesday, January 20, 2027."] }]), "note sections " + JSON.stringify(note.sections));
ok(/keep every number, date, name/.test(T.crSmoothPrompt(rows)) && /"id":"pr-website"/.test(T.crSmoothPrompt(rows.filter(r => r.ticked))), "wording prompt");
console.log("clerksreport.js checks:", fails ? fails + " failed" : "all passed");
process.exit(fails ? 1 : 0);
