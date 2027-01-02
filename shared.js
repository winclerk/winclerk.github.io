const MEETINGS_JSON = 'data.json';

// Arrow used in every View / Watch button: a drawn icon instead of the
// "\u2192" text character, so it is centered and the same in every font.
const BTN_ARROW = '<svg class="btn-arrow" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 6h8M6.5 2.5 10 6l-3.5 3.5"/></svg>';

async function loadData() {
  const res = await fetch(MEETINGS_JSON + '?t=' + Date.now());
  if (!res.ok) throw new Error('Failed to load');
  const data = await res.json();
  window.__portalData = data;
  updateNextDot(data);
  return data;
}

// "8:00 AM" -> 480, so meetings on the same day sort by start time.
// A missing or unreadable time sorts to the end of the day.
function timeMinutes(t) {
  const m = /^\s*(\d{1,2}):(\d{2})\s*([AaPp])/.exec(t || '');
  if (!m) return 24 * 60;
  return (Number(m[1]) % 12 + (/p/i.test(m[3]) ? 12 : 0)) * 60 + Number(m[2]);
}

// Every upcoming Town Board meeting, soonest first. Usually one; two or more
// when Next Meeting holds more than one agenda (e.g. an 8 AM special meeting
// and a 6 PM budget hearing on the same day).
function upcomingMeetings(data) {
  return ((data && data.meetings) || [])
    .filter(m => m.status === 'upcoming')
    .sort((a, b) => (a.date || '').localeCompare(b.date || '') || timeMinutes(a.time) - timeMinutes(b.time));
}

// The times of every upcoming meeting on the soonest meeting's day, e.g.
// "8:00 AM and 6:00 PM", for the Next meeting tiles.
function upcomingTimesText(data) {
  const ups = upcomingMeetings(data);
  if (!ups.length) return '';
  const times = ups.filter(m => m.date === ups[0].date).map(m => m.time).filter(Boolean);
  return Array.from(new Set(times)).join(' and ');
}

// Inner pages: the next-meeting dot only pulses when the next meeting
// is within 7 calendar days (matches the homepage Town Board tile).
function updateNextDot(data) {
  const dot = document.querySelector('.next-dot');
  if (!dot) return;
  const upcoming = upcomingMeetings(data)[0];
  let active = false;
  if (upcoming && upcoming.date) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const day = new Date(upcoming.date + 'T00:00:00');
    const daysUntil = Math.round((day - today) / (1000 * 60 * 60 * 24));
    active = daysUntil >= 0 && daysUntil <= 7;
  }
  dot.classList.toggle('active', active);
}

/* ---------- Next meeting banner ----------
   The bar under the header ("Next meeting — date · time · place").
   It only shows when a meeting is coming up (today or later) AND its
   agenda has been uploaded; otherwise it stays hidden.

   scope:
     'townBoard'  – the next Town Board meeting (Town Board pages)
     'committees' – the next meeting of any committee (committees page)
     'all'        – the soonest of Town Board and committees
     a library name, e.g. 'Winchester Town Lakes Committee (WTLC)' –
                    that committee only (its own page)
   Committee meetings come from agendas named Agenda_<Body>_YYYYMMDD,
   since their meetings are not listed in data.json. */
function todayIso() {
  const t = new Date();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
}

function nextMeetings(data, scope) {
  const today = todayIso();
  const found = [];

  if (scope === 'townBoard' || scope === 'all') {
    (data.meetings || []).forEach(m => {
      if (m.status !== 'upcoming' || !m.date || m.date < today) return;
      const docs = (m.documents || []).slice();
      (m.subfolders || []).forEach(sf => (sf.documents || []).forEach(d => docs.push(d)));
      const agenda = docs.find(d => getDocTag(d.filename) === 'agenda');
      if (!agenda) return;
      found.push({ date: m.date, body: 'Town Board', time: m.time, location: m.location, agendaUrl: agenda.url });
    });
  }

  if (scope !== 'townBoard') {
    const libs = (data.sites && data.sites.boardsCommissions && data.sites.boardsCommissions.libraries) || [];
    libs.forEach(lib => {
      if (scope !== 'all' && scope !== 'committees' && lib.name !== scope) return;
      (lib.documents || []).forEach(d => {
        if (getDocTag(d.filename) !== 'agenda' || !d.date || d.date < today) return;
        found.push({ date: d.date, body: lib.name, agendaUrl: d.url });
      });
    });
  }

  return found.sort((a, b) => a.date.localeCompare(b.date) || timeMinutes(a.time) - timeMinutes(b.time));
}

function renderNextBar(data, scope) {
  const bar = document.getElementById('next-bar');
  const text = document.getElementById('next-text');
  if (!bar || !text) return;
  const next = nextMeetings(data || {}, scope)[0];
  if (!next) { bar.style.display = 'none'; return; }

  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  // Name the body on pages that cover more than one
  const showBody = scope === 'all' || scope === 'committees';
  const parts = [next.time, next.location].filter(Boolean).map(esc).join(' &middot; ');
  text.innerHTML =
    `Next meeting &mdash; ${showBody ? esc(next.body) + ' &middot; ' : ''}<strong>${formatDate(next.date)}</strong>` +
    (parts ? ' &middot; ' + parts : '') +
    `<a class="next-link" href="${esc(next.agendaUrl)}">View agenda &rarr;</a>`;
  bar.style.display = 'flex';

  // The dot pulses when the meeting is within 7 days
  const dot = bar.querySelector('.next-dot');
  if (dot) {
    const days = Math.round((new Date(next.date + 'T00:00:00') - new Date(todayIso() + 'T00:00:00')) / 86400000);
    dot.classList.toggle('active', days >= 0 && days <= 7);
  }
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  const d = new Date(dateStr + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
}

function formatDateShort(dateStr) {
  if (!dateStr) return '';
  const d = new Date(dateStr + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function getIconClass(filename) {
  const name = filename || '';
  // A file uploaded without an extension would otherwise show its whole
  // name inside the icon; treat it as a generic file.
  const ext = name.includes('.') ? name.split('.').pop().toLowerCase() : '';
  if (!ext || ext.length > 5) return ['icon-file', 'FILE'];
  if (ext === 'pdf') return ['icon-pdf', 'PDF'];
  if (['doc', 'docx'].includes(ext)) return ['icon-doc', 'DOC'];
  if (['xls', 'xlsx'].includes(ext)) return ['icon-xlsx', 'XLS'];
  return ['icon-file', ext.toUpperCase() || 'FILE'];
}

function getDocTag(filename) {
  const f = (filename || '').toLowerCase();
  if (f.includes('agenda')) return 'agenda';
  if (f.includes('minutes') || f.includes('minute')) return 'minutes';
  return 'other';
}

function isDraft(filename) {
  return (filename || '').toLowerCase().includes('draft');
}

function escHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// Document type, read from the filename prefix before the first underscore
// ("Map_...", "Letter_...", "Resolution_..."). A leading "SUPERSEDED-" is
// ignored. Each type belongs to a color family (shared.css .type-<family>),
// so a Letter is the same color on every page of the portal. Files without
// a recognized prefix get no type tag, except older agenda/minutes files,
// which keep the Agenda/Minutes tag they always had.
const DOC_TYPES = {
  'agenda':        ['Agenda', 'agenda'],
  'minutes':       ['Minutes', 'minutes'],
  'ordinance':     ['Ordinance', 'legal'],
  'resolution':    ['Resolution', 'legal'],
  'policy':        ['Policy', 'legal'],
  'report':        ['Report', 'finance'],
  'statement':     ['Statement', 'finance'],
  'disbursements': ['Disbursements', 'finance'],
  'fee-schedule':  ['Fee Schedule', 'finance'],
  'quote':         ['Quote', 'finance'],
  'certification': ['Certification', 'finance'],
  'contract':      ['Contract', 'legal'],
  'letter':        ['Letter', 'corresp'],
  'email':         ['Email', 'corresp'],
  'memo':          ['Memo', 'corresp'],
  'comm':          ['Communication', 'corresp'],
  'notice':        ['Notice', 'notice'],
  'notification':  ['Notification', 'notice'],
  'form':          ['Form', 'notice'],
  'permit':        ['Permit', 'notice'],
  'affidavit':     ['Affidavit', 'notice'],
  'handbook':      ['Handbook', 'ref'],
  'handout':       ['Handout', 'ref'],
  'guide':         ['Guide', 'ref'],
  'pocket-guide':  ['Pocket Guide', 'ref'],
  'presentation':  ['Presentation', 'ref'],
  'proposal':      ['Proposal', 'ref'],
  'map':           ['Map', 'ref']
};

function getDocType(filename) {
  const m = /^(?:SUPERSEDED-)?([A-Za-z-]+)_/i.exec(filename || '');
  const t = m && DOC_TYPES[m[1].toLowerCase()];
  if (t) return { label: t[0], family: t[1] };
  const tag = getDocTag(filename);
  if (tag === 'agenda') return { label: 'Agenda', family: 'agenda' };
  if (tag === 'minutes') return { label: 'Minutes', family: 'minutes' };
  return null;
}

function typeTagHtml(filename) {
  const t = getDocType(filename);
  return t ? `<span class="file-tag type-${t.family}">${t.label}</span>` : '';
}

// Type + Draft tags. Every page shows them in one place: on the line under
// the file title, after the date.
function docTagsHtml(filename) {
  return typeTagHtml(filename) + (isDraft(filename) ? '<span class="file-tag tag-draft">Draft</span>' : '');
}

// Types whose chip stands in for the type word at the front of the title.
// A "Handout_2026-Improvements_20261202.pdf" comes from sync as
// "Handout 2026 Improvements"; with the Handout chip showing, the title
// reads "2026 Improvements". data.json keeps the full label, so search
// still finds "handout" and the homepage list (no chips) still says it.
const CHIP_REPLACES_TITLE_WORD = ['Handout', 'Presentation'];

// File title for display. The Draft tag already says it, so a draft's
// title drops "(Draft)" or a standalone "DRAFT" word.
function docLabel(doc) {
  let label = doc.label || doc.filename || '';
  const type = getDocType(doc.filename);
  if (type && CHIP_REPLACES_TITLE_WORD.includes(type.label)) {
    const word = type.label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const rest = label.replace(new RegExp('^' + word + '[\\s:_-]+', 'i'), '').trim();
    if (rest) label = rest;
  }
  if (isDraft(doc.filename)) {
    const cleaned = label.replace(/\s*\(draft\)/ig, '').replace(/(^|[\s_-])draft(?=$|[\s_-])/ig, '$1')
      .replace(/\s{2,}/g, ' ').replace(/\s+-\s*$/, '').trim();
    if (cleaned) label = cleaned;
  }
  return label;
}

function meetingTotalDocs(m) {
  const docs = (m.documents || []).length;
  const sfDocs = (m.subfolders || []).reduce((s, sf) => s + (sf.documents || []).length, 0);
  return docs + sfDocs;
}

function renderStatTiles(data, folderDocCount) {
  const upcoming = upcomingMeetings(data)[0];
  const totalDocs = (data.meetings || []).reduce((sum, m) => sum + meetingTotalDocs(m), 0);

  const nextDate = upcoming ? formatDate(upcoming.date) : 'TBD';
  const nextTime = upcoming ? upcomingTimesText(data) : '';
  const nextLoc = upcoming ? (upcoming.location || '') : '';
  const nextSub = [nextTime, nextLoc].filter(Boolean).join(' &middot; ');
  // Opens the Next Meeting folder page, except on that page itself.
  const onNextPage = /next-meeting\.html$/.test(window.location.pathname);
  const nextInner = `
        <div class="stat-label">Next meeting</div>
        <div class="stat-value">${nextDate}</div>
        ${nextSub ? `<div class="stat-sub">${nextSub}</div>` : ''}`;
  const nextTile = upcoming && !onNextPage
    ? `<a class="stat-tile stat-tile-accent stat-tile-link" href="next-meeting.html">${nextInner}</a>`
    : `<div class="stat-tile stat-tile-accent">${nextInner}</div>`;

  return `
    <div class="stat-tiles">
      ${nextTile}
      <div class="stat-tile">
        <div class="stat-label">Documents here</div>
        <div class="stat-value">${folderDocCount}</div>
        <div class="stat-sub">In this folder</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">Total documents</div>
        <div class="stat-value">${totalDocs}</div>
        <div class="stat-sub">Across all meetings</div>
      </div>
    </div>`;
}

function renderFileRow(doc) {
  const [iconClass, iconLabel] = getIconClass(doc.filename);
  const tag = getDocTag(doc.filename);
  // doc.dateText: a list may give its own date words (e.g. "2018" for a
  // file whose name only has the year; see docDateInfo).
  const dateStr = doc.updated ? `Updated ${formatDateShort(doc.updated)}`
    : doc.dateText ? escHtml(doc.dateText)
    : (doc.date ? formatDateShort(doc.date) : '');
  const dateHtml = dateStr ? `<span class="file-date">${dateStr}</span>` : '';
  const metaHtml = dateHtml + docTagsHtml(doc.filename);
  const label = docLabel(doc);

  return `
    <div class="file-row" data-tag="${tag}">
      <div class="file-left">
        <div class="file-icon ${iconClass}">${iconLabel}</div>
        <div class="file-info">
          <div class="file-name">${label}</div>
          ${metaHtml ? `<div class="file-meta">${metaHtml}</div>` : ''}
        </div>
      </div>
      <a class="file-view" href="${doc.url}" target="_self">View${BTN_ARROW}</a>
    </div>`;
}

// Meeting recordings come from data.json "recordings" (collected by sync.py
// from the Video column on winchesterwi.com). Each is {date, title, url, body}.
const RECORDING_TAG = '<span class="file-tag tag-recording">Recording</span>';

function getRecordings(data, test) {
  return (data.recordings || []).filter(r => r && r.url && (!test || test(r)));
}

function renderRecordingRow(rec, metaHtml) {
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const dateStr = rec.date ? formatDateShort(rec.date) : '';
  // The Recording tag sits on the line under the title like every file row.
  // A page passing its own meta line includes the tag in it (RECORDING_TAG).
  const nameHtml = esc(rec.label || rec.title || 'Meeting recording');
  const meta = metaHtml != null
    ? metaHtml
    : `<div class="file-meta">${dateStr ? `<span class="file-date">${dateStr}</span>` : ''}${RECORDING_TAG}</div>`;
  return `
    <div class="file-row" data-tag="recording">
      <div class="file-left">
        <div class="file-icon icon-video">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>
        </div>
        <div class="file-info">
          <div class="file-name">${nameHtml}</div>
          ${meta}
        </div>
      </div>
      <a class="file-view" href="${esc(rec.url)}" target="_blank" rel="noopener">Watch${BTN_ARROW}</a>
    </div>`;
}

function filterFiles(tag, el, containerId) {
  el.closest('.filter-bar').querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  el.classList.add('active');
  const root = document.getElementById(containerId);
  const filtering = tag !== 'all';
  root.querySelectorAll('.file-row').forEach(row => {
    row.style.display = (!filtering || row.dataset.tag === tag) ? '' : 'none';
  });
  const visible = node => Array.from(node.querySelectorAll('.file-row')).filter(r => r.style.display !== 'none').length;

  // Folder sections, inner folder groups and lists with no matching files
  // are hidden while a filter is on, so no empty boxes are left behind.
  if (!root.matches('.file-list')) {
    root.querySelectorAll('.file-list').forEach(list => {
      if (!list.querySelector('.file-row')) return; // empty lists keep their own state
      list.hidden = filtering && visible(list) === 0;
    });
  }
  root.querySelectorAll('.doc-group, .subfolder-section').forEach(g => {
    g.hidden = filtering && visible(g) === 0;
  });
  // Agenda item sections: hide the ones with no matches, open the rest so
  // the matching files are visible, and show the matching count. Clearing
  // the filter puts every section back the way the visitor left it.
  root.querySelectorAll('.agenda-item').forEach(sec => {
    const n = visible(sec);
    sec.hidden = filtering && n === 0;
    const count = sec.querySelector('.agenda-count');
    if (count) count.textContent = docCountText(filtering ? n : Number(sec.dataset.total || 0));
    setAgendaItemOpen(sec, filtering ? true : sec.dataset.userOpen === 'true');
  });
  updateAgendaToggleAll();

  if (!root.matches('.file-list')) {
    let empty = root.querySelector(':scope > .filter-empty');
    if (!empty) {
      empty = document.createElement('div');
      empty.className = 'file-list filter-empty';
      empty.innerHTML = '<div class="no-docs">No files match this filter.</div>';
      root.prepend(empty);
    }
    empty.hidden = !(filtering && visible(root) === 0);
  }
}

function docCountText(n) {
  return `${n} document${n === 1 ? '' : 's'}`;
}

/* ---------------------------------------------------------------------
   Meeting folders (next-meeting.html, meeting.html)
   ---------------------------------------------------------------------
   When a meeting has folders numbered to match the agenda ("3. Minutes",
   "7. Discussion-Possible Action"), they are shown as collapsible agenda
   item sections in number order, followed by any unnumbered folders
   (e.g. "Financial"). Meetings without numbered folders keep the plain
   folder sections. Files from a folder's own inner folders (sync.py marks
   them with doc.group) are shown as labeled groups inside that folder.
   --------------------------------------------------------------------- */
function splitSectionName(name) {
  const m = /^\s*(\d+)\s*[.)\-]?\s+(\S.*)$/.exec(name || '');
  return m ? { num: m[1], title: m[2].trim() } : { num: '', title: (name || '').trim() };
}

const FOLDER_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>';

function renderFolderDocs(sf) {
  const docs = sf.documents || [];
  const loose = docs.filter(d => !d.group);
  const order = (sf.groups || []).map(g => g.name);
  docs.forEach(d => { if (d.group && !order.includes(d.group)) order.push(d.group); });

  let html = loose.map(doc => renderFileRow(doc)).join('');
  order.forEach(name => {
    const gDocs = docs.filter(d => d.group === name);
    if (!gDocs.length) return;
    html += `
      <div class="doc-group">
        <div class="doc-group-head">
          ${FOLDER_SVG}
          <span class="doc-group-name">${escHtml(name)}</span>
          <span class="doc-group-count">${docCountText(gDocs.length)}</span>
        </div>
        ${gDocs.map(doc => renderFileRow(doc)).join('')}
      </div>`;
  });
  return html || '<div class="no-docs">No documents in this folder.</div>';
}

function renderMeetingFolders(subfolders) {
  const folders = (subfolders || []).map((sf, i) => Object.assign({ i }, splitSectionName(sf.name), { sf }));
  const accordion = folders.some(f => f.num);

  if (!accordion) {
    const html = folders.map(({ sf }) => {
      const n = (sf.documents || []).length;
      return `
        <div class="subfolder-section">
          <div class="subfolder-header">
            <span class="subfolder-icon">${FOLDER_SVG}</span>
            <span class="subfolder-name">${escHtml(sf.name)}</span>
            <span class="subfolder-count">${docCountText(n)}</span>
          </div>
          <div class="file-list">${renderFolderDocs(sf)}</div>
        </div>`;
    }).join('');
    return { html, accordion: false };
  }

  const numbered = folders.filter(f => f.num).sort((a, b) => (Number(a.num) - Number(b.num)) || (a.i - b.i));
  const others = folders.filter(f => !f.num);
  const html = '<div class="agenda-items">' + numbered.concat(others).map((f, idx) => {
    const n = (f.sf.documents || []).length;
    const badge = f.num
      ? `<span class="agenda-num" aria-hidden="true">${escHtml(f.num)}</span>`
      : `<span class="agenda-num agenda-num-folder" aria-hidden="true">${FOLDER_SVG}</span>`;
    const label = f.num ? `Agenda item ${f.num}: ${f.title}` : f.title;
    return `
      <section class="agenda-item" data-total="${n}" data-user-open="false">
        <h2 class="agenda-item-heading">
          <button type="button" class="agenda-item-toggle" id="agenda-item-btn-${idx}" aria-expanded="false" aria-controls="agenda-item-panel-${idx}" aria-label="${escHtml(label)}" onclick="toggleAgendaItem(this)">
            ${badge}
            <span class="agenda-title">${escHtml(f.title)}</span>
            <span class="agenda-count">${docCountText(n)}</span>
            <svg class="agenda-chevron" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
          </button>
        </h2>
        <div class="agenda-panel" id="agenda-item-panel-${idx}" role="region" aria-labelledby="agenda-item-btn-${idx}" inert>
          <div class="agenda-panel-inner">
            ${renderFolderDocs(f.sf)}
          </div>
        </div>
      </section>`;
  }).join('') + '</div>';
  return { html, accordion: true };
}

function setAgendaItemOpen(sec, open) {
  const btn = sec.querySelector('.agenda-item-toggle');
  const panel = sec.querySelector('.agenda-panel');
  sec.classList.toggle('open', open);
  if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (panel) panel.inert = !open;
}

function toggleAgendaItem(btn) {
  const sec = btn.closest('.agenda-item');
  const open = btn.getAttribute('aria-expanded') !== 'true';
  sec.dataset.userOpen = open ? 'true' : 'false';
  setAgendaItemOpen(sec, open);
  updateAgendaToggleAll();
}

function agendaToggleAllHtml() {
  return '<button type="button" class="agenda-toggle-all" onclick="toggleAllAgendaItems()">Expand all</button>';
}

function toggleAllAgendaItems() {
  const secs = Array.from(document.querySelectorAll('.agenda-item:not([hidden])'));
  const open = secs.some(s => !s.classList.contains('open'));
  secs.forEach(s => { s.dataset.userOpen = open ? 'true' : 'false'; setAgendaItemOpen(s, open); });
  updateAgendaToggleAll();
}

function updateAgendaToggleAll() {
  const btn = document.querySelector('.agenda-toggle-all');
  if (!btn) return;
  const secs = Array.from(document.querySelectorAll('.agenda-item:not([hidden])'));
  btn.textContent = secs.length && secs.every(s => s.classList.contains('open')) ? 'Collapse all' : 'Expand all';
}

function renderFolderCard(name, meta, count, href) {
  return `
    <a class="folder-card" href="${href}">
      <div class="folder-top">
        <div class="folder-icon-wrap">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#A59664" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
        </div>
        <div class="folder-name">${name}</div>
      </div>
      <div class="folder-bottom">
        <div class="folder-meta">${meta}</div>
        <div class="folder-count">${count}</div>
        <div class="folder-arrow">View folder &rarr;</div>
      </div>
    </a>`;
}

/* ---------- Recent meetings + "See all" ----------
   Meeting lists show the 5 most recent meetings first, with a "See all"
   button under the list. Each page keeps a show-all flag, cuts its list
   with firstMeetings(), and puts seeAllHtml() after it. */
const RECENT_MEETINGS = 5;

// Keeps the items that belong to the first `n` meetings (items are newest
// first; keyFn says which meeting an item belongs to).
function firstMeetings(items, keyFn, n) {
  const keys = new Set();
  const limit = n == null ? RECENT_MEETINGS : n;
  return items.filter(it => {
    const k = keyFn(it);
    if (keys.has(k)) return true;
    if (keys.size >= limit) return false;
    keys.add(k);
    return true;
  });
}

function countMeetings(items, keyFn) {
  return new Set(items.map(keyFn)).size;
}

// The button under a cut list. Empty when there is nothing more to show.
function seeAllHtml(totalMeetings, showingAll) {
  if (totalMeetings <= RECENT_MEETINGS) return '';
  const label = showingAll ? 'Show recent meetings only' : `See all meetings (${totalMeetings})`;
  return `<div class="see-all-wrap"><button type="button" class="see-all" aria-expanded="${showingAll ? 'true' : 'false'}">${label}</button></div>`;
}

/* ---------- Sort menus ----------
   Every list of records has a small "Sort" menu (a plain <select>).
   sortControlHtml() draws it, wireSort() remembers the choice in this
   browser (localStorage, one entry per list) and redraws the list.
   Nothing here calls out to a server.

   Orders:
     newest  Newest first (the default everywhere)
     oldest  Oldest first
     az / za Title A–Z / Z–A (document lists only)
     number  Number, newest first: 2026-10, 2026-09 ... (ordinances,
             resolutions and policies)                                   */
const SORT_LABELS = {
  newest: 'Newest first',
  oldest: 'Oldest first',
  az: 'Title A\u2013Z',
  za: 'Title Z\u2013A',
  number: 'Number, newest first'
};
const MEETING_SORTS = ['newest', 'oldest'];
const DOC_SORTS = ['newest', 'oldest', 'az', 'za'];

function sortPref(key, allowed) {
  try {
    const v = localStorage.getItem('portal-sort:' + key);
    if (allowed.indexOf(v) !== -1) return v;
  } catch (e) { /* private mode: use the default */ }
  return allowed[0];
}

function saveSortPref(key, value) {
  try { localStorage.setItem('portal-sort:' + key, value); } catch (e) { /* not saved */ }
}

// what = words for screen readers, e.g. "meetings" -> "Sort meetings".
function sortControlHtml(id, allowed, value, what) {
  const opts = allowed.map(k =>
    `<option value="${k}"${k === value ? ' selected' : ''}>${SORT_LABELS[k]}</option>`).join('');
  return `<label class="sort-control" for="${id}"><span class="sort-control-label">Sort</span>` +
    `<select class="sort-select" id="${id}" aria-label="Sort ${what}">${opts}</select></label>`;
}

// Calls onChange(value) when the menu changes, after saving the choice.
function wireSort(id, key, onChange) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener('change', () => {
    saveSortPref(key, el.value);
    onChange(el.value);
  });
}

// Lists that are already newest first: "oldest" flips the meetings but keeps each
// meeting's own rows in their usual order (recording, minutes, agenda).
function orderMeetings(items, keyFn, order) {
  if (order !== 'oldest') return items.slice();
  const groups = new Map();
  items.forEach(it => {
    const k = keyFn(it);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(it);
  });
  return Array.from(groups.values()).reverse().reduce((all, g) => all.concat(g), []);
}

// The date a file is really from, for sorting. sync.py takes the date from
// the file name (..._YYYYMMDD.pdf); when the name has none it uses the day
// the file was put on SharePoint, which put 2018 ordinances at the top.
// Names with only a year (..._2018.pdf, ...-Report-2022.pdf, or an ordinance number such as
// 2018-04) sort at the end of that year instead.
function docDateInfo(doc) {
  const fn = String((doc && doc.filename) || '');
  let full = '';
  const re = /(\d{4})(\d{2})(\d{2})/g;
  let m;
  while ((m = re.exec(fn))) {
    const y = +m[1], mo = +m[2], d = +m[3];
    if (y >= 1900 && y <= 2100 && mo >= 1 && mo <= 12 && d >= 1 && d <= 31) full = `${m[1]}-${m[2]}-${m[3]}`;
  }
  if (full) return { key: full, text: '' };
  const base = fn.replace(/\.[a-z0-9]+$/i, '');
  const yearEnd = /[_-]((?:19|20)\d{2})$/.exec(base);
  const num = docNumber(doc);
  const year = yearEnd ? yearEnd[1] : num ? String(num.year) : '';
  if (year) return { key: year + '-12-31', text: year };
  // No date or year in the name: the upload day is all we have, so these
  // go after the dated files (both orders) and say "Posted <day>".
  const posted = String((doc && doc.date) || '');
  return { key: '', text: posted ? 'Posted ' + formatDateShort(posted) : '', undated: true };
}

// "Ordinance_2026-10_Town-Roads_20261214.pdf" -> { year: 2026, seq: 10 }
function docNumber(doc) {
  const fn = String((doc && doc.filename) || '').replace(/^SUPERSEDED-/i, '');
  const m = /(?:^|[_\s])((?:19|20)\d{2})-(\d{1,3})(?=[_\s-]|$)/.exec(fn);
  return m ? { year: +m[1], seq: +m[2] } : null;
}

// True when most files in the list carry a number like 2026-10.
function hasDocNumbers(docs) {
  const n = (docs || []).filter(d => docNumber(d)).length;
  return n > 0 && n >= (docs || []).length / 2;
}

// What Title A–Z goes by: the name as shown, without a leading type word
// or number. "2026-10 Town Roads Ordinance" -> "Town Roads Ordinance",
// "Ordinance 2018 01 Building (Amended...)" -> "Building (Amended...)".
function titleSortText(title, doc) {
  let t = String(title || '').trim();
  const type = doc ? getDocType(doc.filename) : null;
  const words = ['ordinance', 'resolution', 'policy', 'notice'].concat(type ? [type.label.toLowerCase()] : []);
  for (let i = 0; i < 3; i++) {
    const before = t;
    const w = /^([A-Za-z]+)[\s:_-]+/.exec(t);
    if (w && words.indexOf(w[1].toLowerCase()) !== -1 && t.length > w[0].length) t = t.slice(w[0].length);
    t = t.replace(/^(?:No\.?\s*)?\d{1,4}[\s_-]+\d{1,3}(?=\s)\s+/i, '');
    if (t === before) break;
  }
  return t.trim() || String(title || '');
}

// Sorts any list of documents. labelFn gives the title shown on the row.
function sortDocs(docs, order, labelFn) {
  const label = labelFn || (d => docLabel(d));
  const titles = new Map((docs || []).map(d => [d, titleSortText(label(d), d)]));
  const byTitle = (a, b) => titles.get(a).localeCompare(titles.get(b), undefined, { numeric: true, sensitivity: 'base' })
    || label(a).localeCompare(label(b), undefined, { numeric: true, sensitivity: 'base' });
  const num = d => docNumber(d);
  const byNumDesc = (a, b) => {
    const x = num(a), y = num(b);
    if (x && y) return (y.year - x.year) || (y.seq - x.seq);
    return x ? -1 : y ? 1 : 0;
  };
  const info = new Map((docs || []).map(d => [d, docDateInfo(d)]));
  const key = d => info.get(d).key;
  // Files with no date in the name go last, newest upload first.
  const undatedLast = (a, b) => (info.get(a).undated ? 1 : 0) - (info.get(b).undated ? 1 : 0)
    || (info.get(a).undated && info.get(b).undated ? String(b.date || '').localeCompare(String(a.date || '')) : 0);
  const list = (docs || []).slice();
  if (order === 'az') return list.sort(byTitle);
  if (order === 'za') return list.sort((a, b) => byTitle(b, a));
  if (order === 'oldest') return list.sort((a, b) => undatedLast(a, b) || key(a).localeCompare(key(b)) || byNumDesc(b, a) || byTitle(a, b));
  if (order === 'number') return list.sort((a, b) => byNumDesc(a, b) || undatedLast(a, b) || key(b).localeCompare(key(a)) || byTitle(a, b));
  return list.sort((a, b) => undatedLast(a, b) || key(b).localeCompare(key(a)) || byNumDesc(a, b) || byTitle(a, b));
}

/* ---------- Rolling 3-year window + "Older meetings" ----------
   Meeting lists show meetings from the last 36 months (counted back from
   today, so the window moves forward every month on its own). Anything
   older goes in a collapsed "Older meetings" section under the list,
   together with that body's yearly minutes compilations from the
   Records Archive site (Meeting Minutes Archive library, one folder per
   body). Nothing is moved or hidden from search. To change the window,
   change WINDOW_MONTHS. */
const WINDOW_MONTHS = 36;
const ARCHIVE_LIBRARY = 'Meeting Minutes Archive';

function ymdOf(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

// First date (YYYY-MM-DD) inside the window. Dec 2, 2026 -> 2023-12-02.
function windowCutoff(today) {
  const t = today || new Date();
  const c = new Date(t.getFullYear(), t.getMonth() - WINDOW_MONTHS, 1);
  const lastDay = new Date(c.getFullYear(), c.getMonth() + 1, 0).getDate();
  c.setDate(Math.min(t.getDate(), lastDay));   // Feb 29 -> Feb 28 etc.
  return ymdOf(c);
}

// Splits items into { recent, older }. dateFn returns YYYY-MM-DD (or a
// bare year for yearly items). Undated items stay with the recent ones.
function splitByWindow(items, dateFn, today) {
  const cut = windowCutoff(today);
  const recent = [], older = [];
  (items || []).forEach(it => {
    const d = (dateFn(it) || '').trim();
    if (!d) { recent.push(it); return; }
    const full = /^\d{4}$/.test(d) ? d + '-12-31' : d;
    (full >= cut ? recent : older).push(it);
  });
  return { recent, older, cutoff: cut };
}

// "Dec 2, 2023": the first day inside the window, for the section title.
function windowStartLabel(today) {
  const c = windowCutoff(today);
  return new Date(c + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

// Yearly compilations for one body ("Town Board", "Planning Commission",
// "Lakes Committee", "Broadband Committee"), newest first.
function archiveDocsFor(data, folderName) {
  const libs = (((data || {}).sites || {}).recordsArchive || {}).libraries || [];
  const lib = libs.find(l => l.name === ARCHIVE_LIBRARY);
  const long = ymd => new Date(ymd + 'T00:00:00').toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
  return ((lib && lib.documents) || [])
    .filter(d => d.folder === folderName)
    .map(d => {
      // Minutes-Archive_<Body>_2023.pdf -> "2023 minutes (full year)";
      // Minutes_<Body>_20201001.pdf     -> "Minutes – October 1, 2020"
      const fn = d.filename || '';
      const year = /_(\d{4})\.[a-z0-9]+$/i.exec(fn);
      const day = /_(\d{4})(\d{2})(\d{2})(?:_DRAFT)?\.[a-z0-9]+$/i.exec(fn);
      const kind = /^agenda/i.test(fn) ? 'Agenda' : 'Minutes';
      const label = year ? `${year[1]} minutes (full year)`
        : day ? `${kind} \u2013 ${long(`${day[1]}-${day[2]}-${day[3]}`)}` : d.label;
      const sortKey = year ? year[1] + '-12-31' : day ? `${day[1]}-${day[2]}-${day[3]}` : (d.date || '');
      return Object.assign({}, d, { label, sortKey });
    })
    .sort((a, b) => b.sortKey.localeCompare(a.sortKey));
}

// The collapsed section under a list. olderHtml = the page's own rows for
// meetings older than the window; archiveDocs = yearly compilations.
// Returns '' when there is nothing older to show.
function olderMeetingsHtml(olderHtml, olderMeetingCount, archiveDocs, today) {
  const nArchive = (archiveDocs || []).length;
  if (!olderHtml && !nArchive) return '';
  const parts = [];
  if (olderMeetingCount) parts.push(`${olderMeetingCount} meeting${olderMeetingCount !== 1 ? 's' : ''}`);
  if (nArchive) parts.push(`${nArchive} yearly archive${nArchive !== 1 ? 's' : ''}`);
  const archive = nArchive
    ? `<div class="older-sub">Yearly minutes archives</div><div class="file-list">${archiveDocs.map(renderFileRow).join('')}</div>`
    : '';
  const meetings = olderHtml ? `<div class="older-sub">Meetings</div>${olderHtml}` : '';
  return `
    <details class="older-meetings">
      <summary>
        <span class="older-title">Older meetings <span class="older-when">before ${windowStartLabel(today)}</span></span>
        <span class="older-count">${parts.join(' · ')}</span>
      </summary>
      <div class="older-body">${meetings}${archive}</div>
    </details>`;
}

/* =====================================================================
   Site-wide search
   ---------------------------------------------------------------------
   Adds a search box to the top bar of every portal page (any page whose
   top bar has the .topbar-portal class). It searches:
     - document names, meeting titles, library/folder names and dates
       (from data.json, which every page already loads), and
     - the text inside PDF and Word files (from search-index.json, which
       sync.py builds; it is only downloaded the first time someone
       uses the search box).
   On the homepage all results are listed together. On an inside page,
   results from that page's section are listed first, followed by
   "Also found elsewhere in the portal".

   Each result has a "Show folder" button. It opens the page where the
   file lives with ?doc=<file link> added (e.g. meeting.html?id=...&doc=...
   or governance.html?doc=...#lib-ordinances). The "Jump to a file" code
   further down reads that and scrolls to the file, opens its folder and
   highlights it. The "Share" button under it shares that same link, so
   whoever opens it lands on the file the same way.
   ===================================================================== */
(function () {
  const SECTION_LABELS = {
    townBoard: 'Town Board',
    boardsCommissions: 'Committees & Commissions',
    governance: 'Governance',
    elections: 'Elections',
    recordsArchive: 'Records Archive'
  };
  const SECTION_PAGES = {
    boardsCommissions: 'committees.html',
    governance: 'governance.html',
    elections: 'elections.html',
    recordsArchive: 'archive.html'
  };
  const PAGE_SECTIONS = {
    'town-board.html': 'townBoard',
    'meeting.html': 'townBoard',
    'next-meeting.html': 'townBoard',
    'previous-regular.html': 'townBoard',
    'previous-special.html': 'townBoard',
    'governance.html': 'governance',
    'elections.html': 'elections',
    'committees.html': 'boardsCommissions',
    'archive.html': 'recordsArchive',
    'agendas-minutes.html': 'agendas'
  };
  const INITIAL_SHOWN = 8;
  const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)');

  const S = {
    open: false,
    lastKeys: '',
    docs: null,          // built from data.json
    textLoaded: false,
    textLoading: null,
    query: '',
    expanded: {},
    els: {}
  };

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function norm(s) {
    return String(s || '').toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' ');
  }
  function slug(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
  }
  function currentSection() {
    const file = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
    return PAGE_SECTIONS[file] || null;
  }

  function buildDocs(data) {
    const out = [];
    const seen = new Set();
    function add(doc, section, context, contextHref) {
      if (!doc || !doc.url || seen.has(doc.url)) return;
      seen.add(doc.url);
      const dateStr = doc.date ? formatDate(doc.date) : '';
      out.push({
        doc, section, context, contextHref,
        tag: getDocTag(doc.filename),
        name: norm([doc.label, doc.filename, context, SECTION_LABELS[section], dateStr, doc.date].join(' | ')),
        text: ''
      });
    }
    (data.meetings || []).forEach(m => {
      const href = 'meeting.html?id=' + encodeURIComponent(m.id);
      (m.documents || []).forEach(d => add(d, 'townBoard', m.title, href));
      (m.subfolders || []).forEach(sf =>
        (sf.documents || []).forEach(d => add(d, 'townBoard', m.title + ' / ' + sf.name, href)));
    });
    Object.keys(data.sites || {}).forEach(key => {
      (data.sites[key].libraries || []).forEach(lib => {
        const page = SECTION_PAGES[key];
        const href = page ? page + '#lib-' + slug(lib.name) : null;
        (lib.documents || []).forEach(d =>
          add(d, key, lib.name + (d.folder && d.folder !== 'General' ? ' / ' + d.folder : ''), href));
      });
    });
    return out;
  }

  async function ensureDocs() {
    if (S.docs) return;
    const data = window.__portalData || await loadData();
    S.docs = buildDocs(data);
  }

  function ensureText() {
    if (S.textLoaded || S.textLoading) return S.textLoading;
    S.textLoading = fetch('search-index.json', { cache: 'no-cache' })
      .then(r => (r.ok ? r.json() : null))
      .then(idx => {
        if (idx && idx.docs && S.docs) {
          const byUrl = {};
          idx.docs.forEach(d => { byUrl[d.u] = d.t || ''; });
          S.docs.forEach(d => {
            const t = byUrl[d.doc.url];
            if (t) { d.rawText = t.replace(/\s+/g, ' '); d.text = norm(d.rawText); }
          });
        }
      })
      .catch(() => {})
      .then(() => { S.textLoaded = true; S.textLoading = null; });
    return S.textLoading;
  }

  function terms(q) {
    return norm(q).split(' ').map(t => t.replace(/^[^\w]+|[^\w]+$/g, '')).filter(t => t.length >= 2);
  }

  function countOf(hay, t, cap) {
    let n = 0, i = hay.indexOf(t);
    while (i !== -1 && n < cap) { n++; i = hay.indexOf(t, i + t.length); }
    return n;
  }

  function score(d, ts, phrase) {
    let s = 0;
    for (const t of ts) {
      const inName = d.name.indexOf(t) !== -1;
      const inText = d.text && d.text.indexOf(t) !== -1;
      if (!inName && !inText) return 0;
      if (inName) s += 10;
      if (inText) s += 1 + countOf(d.text, t, 10) / 2;
    }
    if (ts.length > 1) {
      if (d.name.indexOf(phrase) !== -1) s += 15;
      else if (d.text && d.text.indexOf(phrase) !== -1) s += 8;
    }
    return s;
  }

  function highlight(text, ts) {
    const parts = ts.slice().sort((a, b) => b.length - a.length)
      .map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (!parts.length) return esc(text);
    const re = new RegExp('(' + parts.join('|') + ')', 'gi');
    return String(text).split(re).map((piece, i) => (i % 2 ? '<mark>' + esc(piece) + '</mark>' : esc(piece))).join('');
  }

  function snippet(d, ts, phrase) {
    if (!d.text) return '';
    let pos = ts.length > 1 ? d.text.indexOf(phrase) : -1;
    if (pos === -1) {
      for (const t of ts) { const p = d.text.indexOf(t); if (p !== -1 && (pos === -1 || p < pos)) pos = p; }
    }
    if (pos === -1) return '';
    let start = Math.max(0, pos - 70), end = Math.min(d.rawText.length, pos + 150);
    if (start > 0) { const sp = d.rawText.indexOf(' ', start); if (sp !== -1 && sp < pos) start = sp + 1; }
    if (end < d.rawText.length) { const sp = d.rawText.lastIndexOf(' ', end); if (sp > pos) end = sp; }
    return (start > 0 ? '&hellip;' : '') + highlight(d.rawText.slice(start, end), ts) + (end < d.rawText.length ? '&hellip;' : '');
  }

  const SHARE_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><path d="M16 6l-4-4-4 4"/><path d="M12 2v13"/></svg>';
  const CHECK_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5L20 7"/></svg>';

  // "Share": phones get their own share menu; computers get the link
  // copied, and the button says "Link copied" for 2 seconds.
  async function shareResult(btn) {
    const url = btn.dataset.url;
    const title = btn.dataset.title || 'Town of Winchester record';
    if (navigator.share && window.matchMedia('(pointer: coarse)').matches) {
      try { await navigator.share({ title, url }); } catch (err) { /* closed the menu */ }
      return;
    }
    let ok = false;
    try { await navigator.clipboard.writeText(url); ok = true; } catch (err) {
      const ta = document.createElement('textarea');
      ta.value = url;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { ok = document.execCommand('copy'); } catch (e2) { ok = false; }
      ta.remove();
    }
    if (!ok) { window.prompt('Copy this link:', url); return; }
    clearTimeout(btn._copiedTimer);
    btn.classList.add('is-copied');
    btn.innerHTML = CHECK_SVG + '<span>Link copied</span>';
    if (S.els.live) S.els.live.textContent = 'Link copied';
    btn._copiedTimer = setTimeout(() => {
      btn.classList.remove('is-copied');
      btn.innerHTML = SHARE_SVG + '<span>Share</span>';
      if (S.els.live) S.els.live.textContent = '';
    }, 2000);
  }

  // Page link for "Show folder": the result's page plus ?doc=<file link>,
  // keeping any #lib-... section at the end.
  function folderHref(d) {
    if (!d.contextHref) return null;
    const hashAt = d.contextHref.indexOf('#');
    const base = hashAt === -1 ? d.contextHref : d.contextHref.slice(0, hashAt);
    const hash = hashAt === -1 ? '' : d.contextHref.slice(hashAt);
    return base + (base.indexOf('?') === -1 ? '?' : '&') + 'doc=' + encodeURIComponent(d.doc.url) + hash;
  }

  function renderResult(r, ts, phrase, i, animate) {
    const d = r.d, doc = d.doc;
    const [iconClass, iconLabel] = getIconClass(doc.filename);
    const tags = docTagsHtml(doc.filename);
    const ctx = d.contextHref
      ? `<a href="${esc(d.contextHref)}">${esc(d.context)}</a>`
      : esc(d.context);
    const date = doc.date ? ' &middot; ' + formatDateShort(doc.date) : '';
    const snip = snippet(d, ts, phrase);
    const fHref = folderHref(d);
    const label = docLabel(doc);
    const folderBtn = fHref
      ? `<div class="ps-actions">
          <a class="ps-folder" href="${esc(fHref)}" aria-label="Show folder for ${esc(label)}">${FOLDER_SVG}<span>Show folder</span></a>
          <button type="button" class="ps-folder ps-share" data-url="${esc(new URL(fHref, location.href).href)}" data-title="${esc(label)}" aria-label="Share link to ${esc(label)}">${SHARE_SVG}<span>Share</span></button>
        </div>`
      : '';
    return `
      <div class="ps-result${animate && i < 6 ? ' ps-enter' : ''}"${animate && i < 6 ? ` style="animation-delay:${i * 25}ms"` : ''}>
        <div class="file-icon ${iconClass}">${iconLabel}</div>
        <div class="ps-result-body">
          <a class="ps-result-title" href="${esc(doc.url)}">${highlight(docLabel(doc), ts)}</a>
          <div class="ps-result-meta"><span class="ps-chip">${esc(SECTION_LABELS[d.section] || '')}</span>${ctx}${date}${tags ? `<span class="tag-group">${tags}</span>` : ''}</div>
          ${snip ? `<div class="ps-snippet">${snip}</div>` : ''}
        </div>
        ${folderBtn}
      </div>`;
  }

  function renderGroup(key, title, list, ts, phrase, counter, animate) {
    if (!list.length) return '';
    const shown = S.expanded[key] ? list : list.slice(0, INITIAL_SHOWN);
    const more = list.length > shown.length
      ? `<button type="button" class="ps-more" data-group="${key}">Show all ${list.length}</button>` : '';
    return `
      <div class="ps-group">
        <div class="ps-group-title">${esc(title)} <span>${list.length}</span></div>
        ${shown.map(r => renderResult(r, ts, phrase, counter.i++, animate)).join('')}
        ${more}
      </div>`;
  }

  function run() {
    const panelBody = S.els.body;
    const q = S.query.trim();
    const ts = terms(q);
    if (!ts.length) { closePanel(); return; }
    openPanel();
    if (!S.docs) { setPanelContent('<div class="ps-status">Loading&hellip;</div>'); return; }

    const phrase = ts.join(' ');
    const results = [];
    S.docs.forEach(d => { const s = score(d, ts, phrase); if (s) results.push({ d, s }); });
    results.sort((a, b) => b.s - a.s || String(b.d.doc.date || '').localeCompare(String(a.d.doc.date || '')));

    const sec = currentSection();
    const inSection = r => sec === 'agendas' ? (r.d.tag !== 'other') : r.d.section === sec;
    const secTitle = sec === 'agendas' ? 'In agendas & minutes' : 'In ' + (SECTION_LABELS[sec] || 'this section');

    // Fade the first few rows in only when the set of results actually changes
    const keys = results.slice(0, 12).map(r => r.d.doc.url).join('|');
    const animate = keys !== S.lastKeys;
    S.lastKeys = keys;
    const counter = { i: 0 };

    const note = S.textLoaded ? '' : '<div class="ps-status ps-status-inline">Searching names now; document text is still loading&hellip;</div>';
    let html = `<div class="ps-summary" role="status">${results.length} result${results.length !== 1 ? 's' : ''} for &ldquo;${esc(q)}&rdquo;</div>${note}`;

    if (!results.length) {
      html += `<div class="ps-empty">No documents match. Try fewer words or a different spelling.<br>Scanned documents can only be found by their name.</div>`;
    } else if (sec) {
      const mine = results.filter(inSection);
      const rest = results.filter(r => !inSection(r));
      html += mine.length
        ? renderGroup('here', secTitle, mine, ts, phrase, counter, animate)
        : `<div class="ps-group"><div class="ps-group-title">${esc(secTitle)} <span>0</span></div><div class="ps-empty ps-empty-sm">No matches on this page.</div></div>`;
      html += renderGroup('else', 'Also found elsewhere in the portal', rest, ts, phrase, counter, animate);
    } else {
      html += renderGroup('all', 'All records', results, ts, phrase, counter, animate);
    }
    setPanelContent(html);
  }

  // Swap in new results and let the panel smoothly grow or shrink to fit.
  function setPanelContent(html) {
    const panel = S.els.panel;
    const wasShown = S.open && !S.justOpened && panel.offsetHeight > 0;
    S.justOpened = false;
    const from = wasShown ? panel.offsetHeight : 0;
    S.els.body.innerHTML = html;
    if (!wasShown || REDUCED_MOTION.matches) { panel.style.height = ''; return; }
    panel.style.height = '';
    const to = panel.offsetHeight;
    if (Math.abs(to - from) < 2) return;
    panel.style.height = from + 'px';
    panel.getBoundingClientRect();           // commit the start height
    panel.style.height = to + 'px';
    clearTimeout(S.heightTimer);
    S.heightTimer = setTimeout(() => { panel.style.height = ''; }, 260);
  }

  let timer = null;
  function onInput() {
    S.query = S.els.input.value;
    S.expanded = {};
    S.els.clear.hidden = !S.query;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      await ensureDocs().catch(() => {});
      run();
      const p = ensureText();
      if (p) p.then(() => { if (S.query.trim()) run(); });
    }, 120);
  }

  function positionPanel() {
    const bar = document.querySelector('.topbar-portal');
    const top = Math.max(0, bar ? bar.getBoundingClientRect().bottom : 64);
    S.els.panel.style.top = top + 8 + 'px';
    S.els.panel.style.maxHeight = `calc(100vh - ${top + 24}px)`;
    // The dimmed layer starts below the top bar, so the search box stays bright.
    S.els.backdrop.style.top = top + 'px';
  }
  function openPanel() {
    if (S.open) return;
    positionPanel();
    S.open = true;
    S.justOpened = true;
    S.els.panel.classList.add('is-open');
    S.els.backdrop.classList.add('is-open');
    S.els.input.setAttribute('aria-expanded', 'true');
  }
  function closePanel() {
    if (!S.open) return;
    S.open = false;
    S.lastKeys = '';
    S.els.panel.style.height = '';
    S.els.panel.classList.remove('is-open');
    S.els.backdrop.classList.remove('is-open');
    S.els.input.setAttribute('aria-expanded', 'false');
  }
  function clearSearch() {
    S.els.input.value = '';
    S.query = '';
    S.els.clear.hidden = true;
    closePanel();
  }

  function mount() {
    const bar = document.querySelector('.topbar-portal');
    if (!bar || bar.querySelector('.portal-search')) return;

    const form = document.createElement('form');
    form.className = 'portal-search';
    form.setAttribute('role', 'search');
    form.innerHTML = `
      <button type="button" class="ps-open" aria-label="Search records">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
      </button>
      <div class="ps-field">
        <svg class="ps-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
        <input type="search" class="ps-input" placeholder="Search records" aria-label="Search all records"
               autocomplete="off" spellcheck="false" aria-controls="ps-panel" aria-expanded="false">
        <button type="button" class="ps-clear" aria-label="Clear search" hidden>&times;</button>
        <button type="button" class="ps-close" aria-label="Close search">Cancel</button>
      </div>`;
    const links = bar.querySelector('.topbar-links');
    bar.insertBefore(form, links || null);

    const backdrop = document.createElement('div');
    backdrop.className = 'ps-backdrop';
    const panel = document.createElement('div');
    panel.className = 'ps-panel';
    panel.id = 'ps-panel';
    panel.setAttribute('role', 'region');
    panel.setAttribute('aria-label', 'Search results');
    panel.innerHTML = '<div class="ps-body"></div><div class="ps-live" role="status" aria-live="polite"></div>';
    document.body.appendChild(backdrop);
    document.body.appendChild(panel);

    S.els = {
      form, backdrop, panel,
      body: panel.querySelector('.ps-body'),
      live: panel.querySelector('.ps-live'),
      input: form.querySelector('.ps-input'),
      clear: form.querySelector('.ps-clear')
    };

    form.addEventListener('submit', e => { e.preventDefault(); onInput(); });
    S.els.input.addEventListener('input', onInput);
    S.els.input.addEventListener('focus', () => {
      ensureDocs().then(ensureText).catch(() => {});
      if (S.query.trim()) openPanel();
    });
    S.els.clear.addEventListener('click', () => { clearSearch(); S.els.input.focus(); });
    form.querySelector('.ps-open').addEventListener('click', () => {
      bar.classList.add('ps-mobile-open');
      S.els.input.focus();
    });
    form.querySelector('.ps-close').addEventListener('click', () => {
      clearSearch();
      bar.classList.remove('ps-mobile-open');
    });
    backdrop.addEventListener('click', closePanel);
    panel.addEventListener('click', e => {
      const more = e.target.closest('.ps-more');
      if (more) { S.expanded[more.dataset.group] = true; run(); return; }
      const share = e.target.closest('.ps-share');
      if (share) { shareResult(share); return; }
      // "Show folder" to the address the visitor is already on (only the
      // #section differs, or nothing does): a normal link would only jump
      // within the page, so load the page again to find the file.
      const folder = e.target.closest('.ps-folder');
      if (folder && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
        const to = new URL(folder.href);
        if (to.origin + to.pathname + to.search === location.origin + location.pathname + location.search) {
          e.preventDefault();
          history.replaceState(null, '', to.href);
          location.reload();
        }
      }
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        if (S.open) { closePanel(); S.els.input.focus(); }
        else if (S.query) clearSearch();
        bar.classList.remove('ps-mobile-open');
      } else if (e.key === '/' && !/^(input|textarea|select)$/i.test((e.target.tagName || ''))) {
        e.preventDefault();
        S.els.input.focus();
      }
    });
    window.addEventListener('resize', () => { if (S.open) positionPanel(); });
    window.addEventListener('scroll', () => { if (S.open) positionPanel(); }, { passive: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();

/* ---------- Top bar logo: both lines the same width ----------
   "Town of Winchester" gets just enough letter spacing to run exactly as
   wide as "Records Portal" above it. shared.css has close starting values;
   this measures the real text once the fonts load (and when the phone /
   computer size of the logo switches) and corrects for small differences
   between browsers. */
(function () {
  function textWidth(el) {
    const r = document.createRange();
    r.selectNodeContents(el);
    return r.getBoundingClientRect().width;
  }
  function fit() {
    const name = document.querySelector('.portal-brand-name');
    const sub = document.querySelector('.portal-brand-sub');
    if (!name || !sub) return;
    sub.style.letterSpacing = '';
    const chars = sub.textContent.trim().length;
    if (chars < 2) return;
    const ls = parseFloat(getComputedStyle(sub).letterSpacing) || 0;
    const nls = parseFloat(getComputedStyle(name).letterSpacing) || 0;
    // Widths include the spacing after the last letter; leave that out
    const nameInk = textWidth(name) - nls;
    const subInk = textWidth(sub) - ls;
    const fixed = ls + (nameInk - subInk) / (chars - 1);
    if (isFinite(fixed) && fixed > -1 && fixed < 6) sub.style.letterSpacing = fixed.toFixed(3) + 'px';
  }
  function start() {
    fit();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
    window.addEventListener('load', fit);
    const phone = window.matchMedia('(max-width: 700px)');
    if (phone.addEventListener) phone.addEventListener('change', fit);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();

/* ---------- Whole document row opens the file ----------
   Clicking anywhere on a document row (the icon, the title, the date)
   does the same as its View / Watch button. Other links and buttons
   inside a row (e.g. the meeting link on All Agendas & Minutes) keep
   working on their own, and selecting text in a row does not open it.
   Keyboard users still Tab to the View / Watch button as before. */
(function () {
  document.addEventListener('click', e => {
    if (e.defaultPrevented || e.button !== 0) return;
    const row = e.target.closest && e.target.closest('.file-row, .quick-row');
    if (!row) return;
    if (e.target.closest('a, button, input, select, textarea, label, summary')) return;
    const link = row.querySelector('a.file-view, a.quick-view');
    if (!link) return;
    const sel = window.getSelection && window.getSelection();
    if (sel && !sel.isCollapsed && row.contains(sel.anchorNode)) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey) {
      window.open(link.href, '_blank', 'noopener');
    } else {
      link.click();   // same as clicking View, so analytics still count it
    }
  });
})();

/* ---------- "More" menus (the three-dot buttons) ----------
   Rows: every View / Watch button gets a three-dot button just to its
   left (same size, colors and height, so rows stay the same height).
   Documents:  Share (phones), Copy link, Download, Open in new tab, Email link
   Recordings: Share (phones), Copy link, Open on YouTube, Email link
   "Download" only shows for SharePoint files: SharePoint sends the file
   as a download when ?download=1 is added to its link.

   Page: a three-dot button for the page itself, in the top-right corner of
   the page header wherever it fits without touching the title or anything
   else there, and otherwise in the top bar (right of search):
   Share (phones), Copy page link, Email link, Print this page, Show QR code.
   The QR code library (qrcode.js, in the same folder as this file) is
   only downloaded the first time someone opens a QR code.

   Menus are as wide as their longest item. On phones they open as a
   sheet from the bottom of the screen. "Copy link" shows a short
   "Link copied" message at the bottom of the screen for 2 seconds.
   Nothing here shows in the Town Hall kiosk (kiosk-panel class).

   To add, remove or rename a menu item: edit rowItems() or pageItems(). */
(function () {
  const BASE = (document.currentScript && document.currentScript.src) || location.href;
  const PHONE = window.matchMedia('(max-width: 700px)');
  const COARSE = window.matchMedia('(pointer: coarse)');
  const REDUCE = window.matchMedia('(prefers-reduced-motion: reduce)');

  const svg = (paths, fill) => fill
    ? `<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">${paths}</svg>`
    : `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
  const ICON = {
    dots: svg('<circle cx="5" cy="12" r="1.9"/><circle cx="12" cy="12" r="1.9"/><circle cx="19" cy="12" r="1.9"/>', true),
    share: svg('<path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><path d="M16 6l-4-4-4 4"/><path d="M12 2v13"/>'),
    link: svg('<path d="M9 15l6-6"/><path d="M11 6l.46-.54a5 5 0 0 1 7.07 7.07L18 13"/><path d="M13 18l-.4.53a5.07 5.07 0 0 1-7.12 0 4.97 4.97 0 0 1 0-7.07L6 11"/>'),
    download: svg('<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/><path d="M7 11l5 5 5-5"/><path d="M12 4v12"/>'),
    external: svg('<path d="M12 6H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/><path d="M11 13l9-9"/><path d="M15 4h5v5"/>'),
    video: svg('<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="M10 9.5v5l4.5-2.5z"/>'),
    mail: svg('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>'),
    print: svg('<path d="M17 17h2a2 2 0 0 0 2-2v-4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v4a2 2 0 0 0 2 2h2"/><path d="M17 9V5a2 2 0 0 0-2-2H9a2 2 0 0 0-2 2v4"/><rect x="7" y="13" width="10" height="8" rx="2"/>'),
    qr: svg('<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h3v3h-3z"/><path d="M20 14v.01"/><path d="M14 20h.01"/><path d="M17 20h3v-3"/>'),
    check: svg('<path d="M5 12l5 5L20 7"/>')
  };
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const clean = t => String(t || '').replace(/\s+/g, ' ').trim();

  // ---- Analytics: shares, copies and downloads show up in GoatCounter ----
  function count(name) {
    try {
      if (window.goatcounter && typeof window.goatcounter.count === 'function') {
        window.goatcounter.count({ path: clean(name).slice(0, 200), title: document.title, event: true });
      }
    } catch (e) { /* analytics must never break the page */ }
  }

  // ---- "Link copied" message at the bottom of the screen ----
  let toast, toastTimer;
  function makeToast() {
    if (toast) return;
    toast = document.createElement('div');
    toast.className = 'more-toast';
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');
    document.body.appendChild(toast);
  }
  function showToast(msg) {
    makeToast();
    clearTimeout(toastTimer);
    toast.innerHTML = ICON.check + '<span>' + esc(msg) + '</span>';
    toast.classList.add('is-shown');
    toastTimer = setTimeout(() => {
      toast.classList.remove('is-shown');
      toastTimer = setTimeout(() => { toast.textContent = ''; }, 250);
    }, 2000);
  }

  // ---- Actions ----
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (err) { /* older browsers below */ }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed'; ta.style.top = '0'; ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }
  async function copyLink(url, what) {
    if (await copyText(url)) { showToast('Link copied'); count('Link copied: ' + what); }
    else window.prompt('Copy this link:', url);
  }
  const canShare = () => !!navigator.share && COARSE.matches;
  async function nativeShare(title, url, what) {
    try { await navigator.share({ title, url }); count('Shared: ' + what); }
    catch (err) { if (err && err.name !== 'AbortError') copyLink(url, what); }
  }
  function emailLink(subject, lines, url, what) {
    const body = lines.filter(Boolean).concat(['', url]).join('\r\n');
    count('Emailed: ' + what);
    followLink('mailto:?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(body));
  }
  function downloadUrl(href) {
    try {
      const u = new URL(href, location.href);
      if (!/(^|\.)sharepoint\.com$/i.test(u.hostname)) return null;
      u.searchParams.set('download', '1');
      return u.href;
    } catch (e) { return null; }
  }
  // Opens a link the same way clicking one would (downloads, email)
  function followLink(href) {
    const a = document.createElement('a');
    a.href = href;
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  function startDownload(href, what) {
    count('Download: ' + what);
    followLink(href);
  }

  // ---- What each menu holds ----
  function rowName(row) {
    const el = row && row.querySelector('.file-name, .quick-name');
    if (!el) return 'Town record';
    const c = el.cloneNode(true);
    c.querySelectorAll('.file-tag, .body-chip, .tag-group').forEach(n => n.remove());
    return clean(c.textContent) || 'Town record';
  }
  function rowItems(link) {
    const row = link.closest('.file-row, .quick-row');
    const url = link.href;
    const name = rowName(row);
    const dateEl = row && row.querySelector('.file-date, .am-date');
    const date = dateEl ? clean(dateEl.textContent) : '';
    const isYouTube = /(^|\.)(youtube\.com|youtu\.be)$/i.test((() => { try { return new URL(url).hostname; } catch (e) { return ''; } })());
    const isRec = isYouTube || (row && row.dataset.tag === 'recording') || /^watch/i.test(clean(link.textContent));
    const what = (isRec ? 'Recording: ' : 'Document: ') + name;
    const items = [];
    if (canShare()) items.push({ icon: ICON.share, label: 'Share', run: () => nativeShare(name, url, what) });
    items.push({ icon: ICON.link, label: 'Copy link', run: () => copyLink(url, what) });
    const dl = isRec ? null : downloadUrl(url);
    if (dl) {
      const kind = clean((row && row.querySelector('.file-icon') || {}).textContent).toUpperCase();
      const label = kind === 'PDF' ? 'Download PDF'
        : kind === 'DOC' ? 'Download Word file'
        : kind === 'XLS' ? 'Download Excel file'
        : 'Download';
      items.push({ icon: ICON.download, label, run: () => startDownload(dl, name) });
    }
    items.push(isRec && isYouTube
      ? { icon: ICON.video, label: 'Open on YouTube', run: () => window.open(url, '_blank', 'noopener') }
      : { icon: ICON.external, label: 'Open in new tab', run: () => window.open(url, '_blank', 'noopener') });
    items.push({ icon: ICON.mail, label: 'Email link', run: () => emailLink(name, [name, date, 'Town of Winchester Public Records Portal'], url, what) });
    return { title: name, items };
  }

  function pageName() {
    const h1 = document.querySelector('.hero h1');
    const t = clean(h1 ? h1.textContent : document.title);
    return /records portal/i.test(t) ? t : t + ' – Town of Winchester Records Portal';
  }
  function pageItems() {
    const url = location.href;
    const name = pageName();
    const what = 'Page: ' + name;
    const items = [];
    if (canShare()) items.push({ icon: ICON.share, label: 'Share', run: () => nativeShare(name, url, what) });
    items.push({ icon: ICON.link, label: 'Copy page link', run: () => copyLink(url, what) });
    items.push({ icon: ICON.mail, label: 'Email link', run: () => emailLink(name, [name], url, what) });
    items.push({ icon: ICON.print, label: 'Print this page', run: () => { count('Printed: ' + name); setTimeout(() => window.print(), 50); } });
    items.push({ icon: ICON.qr, label: 'Show QR code', run: () => showQR(url, name) });
    return { title: name, items };
  }

  // ---- Opening and closing a menu ----
  let open = null;   // { trigger, el, backdrop, sheet }

  function closeMenu(returnFocus) {
    if (!open) return;
    const { trigger, el, backdrop } = open;
    open = null;
    trigger.setAttribute('aria-expanded', 'false');
    document.documentElement.classList.remove('more-sheet-open');
    const parts = [el, backdrop].filter(Boolean);
    parts.forEach(p => p.classList.remove('is-open'));
    setTimeout(() => parts.forEach(p => p.remove()), REDUCE.matches ? 0 : 260);
    if (returnFocus) trigger.focus({ preventScroll: true });
  }

  function itemButtons(list) {
    return list.map((it, i) =>
      `<button type="button" class="more-item" role="menuitem" data-i="${i}">${it.icon}<span>${esc(it.label)}</span></button>`).join('');
  }

  function openMenu(trigger, spec) {
    closeMenu(false);
    const sheet = PHONE.matches;
    const el = document.createElement('div');
    let backdrop = null;
    if (sheet) {
      backdrop = document.createElement('div');
      backdrop.className = 'more-backdrop';
      el.className = 'more-sheet';
      el.setAttribute('role', 'dialog');
      el.setAttribute('aria-modal', 'true');
      el.setAttribute('aria-label', spec.title);
      el.innerHTML = `<div class="more-sheet-grip" aria-hidden="true"></div>
        <div class="more-sheet-title" aria-hidden="true">${esc(spec.title)}</div>
        <div role="menu" aria-label="${esc(spec.title)}">${itemButtons(spec.items)}</div>
        <button type="button" class="more-cancel">Cancel</button>`;
      document.body.appendChild(backdrop);
      document.body.appendChild(el);
      document.documentElement.classList.add('more-sheet-open');
    } else {
      el.className = 'more-menu';
      el.setAttribute('role', 'menu');
      el.setAttribute('aria-label', spec.title);
      el.innerHTML = itemButtons(spec.items);
      document.body.appendChild(el);
      // Right edge lines up with the button; opens upward if there is no
      // room below. The menu is placed in the page, so it scrolls with it.
      const r = trigger.getBoundingClientRect();
      const w = el.offsetWidth, h = el.offsetHeight;
      const below = r.bottom + 6 + h <= window.innerHeight - 8;
      const above = r.top - 6 - h >= 8;
      const up = !below && above;
      const left = Math.max(8, Math.min(r.right - w, document.documentElement.clientWidth - w - 8));
      el.style.left = (left + window.scrollX) + 'px';
      el.style.top = ((up ? r.top - 6 - h : r.bottom + 6) + window.scrollY) + 'px';
      if (up) el.classList.add('opens-up');
    }
    open = { trigger, el, backdrop, items: spec.items };
    trigger.setAttribute('aria-expanded', 'true');
    // Next frame, so the opening animation runs
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (!open || open.el !== el) return;
      el.classList.add('is-open');
      if (backdrop) backdrop.classList.add('is-open');
    }));
    const first = el.querySelector('.more-item');
    if (first) first.focus({ preventScroll: true });

    el.addEventListener('click', e => {
      if (e.target.closest('.more-cancel')) { closeMenu(true); return; }
      const b = e.target.closest('.more-item');
      if (!b) return;
      const item = spec.items[Number(b.dataset.i)];
      closeMenu(true);
      if (item) item.run();
    });
    el.addEventListener('keydown', e => {
      const btns = Array.from(el.querySelectorAll('.more-item, .more-cancel'));
      const i = btns.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
      else if (e.key === 'Home') { e.preventDefault(); btns[0].focus(); }
      else if (e.key === 'End') { e.preventDefault(); btns[btns.length - 1].focus(); }
      else if (e.key === 'Tab') { e.preventDefault(); closeMenu(true); }
    });
    if (backdrop) backdrop.addEventListener('click', () => closeMenu(true));
  }

  document.addEventListener('click', e => {
    const t = e.target.closest && e.target.closest('.row-more, .page-more');
    if (t) {
      e.preventDefault();
      if (open && open.trigger === t) { closeMenu(true); return; }
      if (t.classList.contains('page-more')) { openMenu(t, pageItems()); return; }
      const link = t.parentElement && t.parentElement.querySelector('a.file-view, a.quick-view');
      if (link) openMenu(t, rowItems(link));
    }
  });
  document.addEventListener('pointerdown', e => {
    if (!open) return;
    if (open.el.contains(e.target) || open.trigger.contains(e.target)) return;
    if (open.backdrop) return;   // the sheet's backdrop closes on its own click
    closeMenu(false);
  }, true);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && open) { e.preventDefault(); closeMenu(true); }
  });
  window.addEventListener('resize', () => { if (open && !open.backdrop) closeMenu(false); });

  // ---- QR code ----
  let qrLoading = null;
  function loadQR() {
    if (window.qrcode) return Promise.resolve(window.qrcode);
    if (!qrLoading) {
      qrLoading = new Promise((resolve, reject) => {
        const s = document.createElement('script');
        s.src = new URL('qrcode.js', BASE).href;
        s.onload = () => window.qrcode ? resolve(window.qrcode) : reject(new Error('qrcode missing'));
        s.onerror = () => { qrLoading = null; reject(new Error('qrcode failed to load')); };
        document.head.appendChild(s);
      });
    }
    return qrLoading;
  }
  function qrImage(qrcode, text) {
    const qr = qrcode(0, 'M');
    qr.addData(text);
    qr.make();
    const n = qr.getModuleCount(), quiet = 4, scale = 10;
    const size = (n + quiet * 2) * scale;
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff';
    g.fillRect(0, 0, size, size);
    g.fillStyle = '#193C3C';
    for (let r = 0; r < n; r++) {
      for (let col = 0; col < n; col++) {
        if (qr.isDark(r, col)) g.fillRect((col + quiet) * scale, (r + quiet) * scale, scale, scale);
      }
    }
    return c.toDataURL('image/png');
  }
  async function showQR(url, name) {
    const trigger = document.querySelector('.page-more');
    let qrcode;
    try { qrcode = await loadQR(); }
    catch (e) { showToast('The QR code didn’t load. Try again.'); return; }
    count('QR code: ' + name);
    const png = qrImage(qrcode, url);
    const slug = clean(name.split(' – ')[0]).replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'page';
    const modal = document.createElement('div');
    modal.className = 'more-modal';
    modal.innerHTML = `
      <div class="more-dialog" role="dialog" aria-modal="true" aria-labelledby="more-qr-title" aria-describedby="more-qr-desc">
        <h2 id="more-qr-title">Scan to open this page</h2>
        <p id="more-qr-desc">${esc(name)}</p>
        <img src="${png}" alt="QR code that opens this page" width="220" height="220">
        <div class="more-qr-url">${esc(url)}</div>
        <div class="more-dialog-actions">
          <a class="more-dialog-btn more-dialog-primary" href="${png}" download="Winchester-QR-${slug}.png">${ICON.download}<span>Download image</span></a>
          <button type="button" class="more-dialog-btn more-dialog-close">Close</button>
        </div>
      </div>`;
    document.body.appendChild(modal);
    document.documentElement.classList.add('more-sheet-open');
    requestAnimationFrame(() => requestAnimationFrame(() => modal.classList.add('is-open')));
    const focusables = () => Array.from(modal.querySelectorAll('a, button'));
    const done = () => {
      modal.classList.remove('is-open');
      document.documentElement.classList.remove('more-sheet-open');
      setTimeout(() => modal.remove(), REDUCE.matches ? 0 : 200);
      if (trigger) trigger.focus({ preventScroll: true });
    };
    modal.querySelector('.more-dialog-close').addEventListener('click', done);
    modal.querySelector('.more-dialog-primary').addEventListener('click', () => count('QR image downloaded: ' + name));
    modal.addEventListener('click', e => { if (e.target === modal) done(); });
    modal.addEventListener('keydown', e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(); return; }
      if (e.key !== 'Tab') return;
      const f = focusables(), i = f.indexOf(document.activeElement);
      e.preventDefault();
      f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
    });
    modal.querySelector('.more-dialog-close').focus({ preventScroll: true });
  }

  // ---- Adding the buttons ----
  function addRowButtons() {
    document.querySelectorAll('.file-row a.file-view, .quick-row a.quick-view').forEach(link => {
      if (link.dataset.more) return;
      link.dataset.more = '1';
      let host;
      try { host = new URL(link.href, location.href).hostname; } catch (e) { return; }
      if (host === location.hostname) return;   // buttons that go to another portal page
      const row = link.closest('.file-row, .quick-row');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'row-more';
      btn.setAttribute('aria-haspopup', 'menu');
      btn.setAttribute('aria-expanded', 'false');
      btn.setAttribute('aria-label', 'More options for ' + rowName(row));
      btn.innerHTML = ICON.dots;
      // Same color as this row's View button (some pages color it, e.g. gold on Elections)
      const c = getComputedStyle(link).borderTopColor;
      if (c) btn.style.setProperty('--more-c', c);
      // The three-dot button and View sit side by side in one group,
      // three-dot button first so View stays at the far right
      const holder = document.createElement('span');
      holder.className = 'row-actions';
      link.parentNode.insertBefore(holder, link);
      holder.appendChild(btn);
      holder.appendChild(link);
    });
  }

  // ---- Page button placement ----
  // Preferred spot: the top-right corner of the page header (the colored
  // band with the title), level with the small label above the title, in
  // an outline color picked from the header's background (white on dark
  // headers, dark teal on light ones). On Committees it sits above the
  // committee pages box, which lines up with the bottom of the header.
  // The homepage always uses the top bar (see placePageButton).
  // The title is never moved or rewrapped for it: if the button would touch
  // any text or box in the header at the current screen width, it goes in
  // the top bar instead (right of search). Rechecked on every resize.
  function solidBg(el) {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const m = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+%?))?/.exec(getComputedStyle(n).backgroundColor);
      if (!m) continue;
      const a = m[4] == null ? 1 : (m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]));
      if (a > 0.5) return [Number(m[1]), Number(m[2]), Number(m[3])];
    }
    return [255, 255, 255];
  }
  function luminance(rgb) {
    const ch = rgb.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }
  const contrast = (a, b) => { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

  let pageBtn = null;
  function makePageButton() {
    if (pageBtn) return pageBtn;
    pageBtn = document.createElement('button');
    pageBtn.type = 'button';
    pageBtn.className = 'page-more';
    pageBtn.setAttribute('aria-haspopup', 'menu');
    pageBtn.setAttribute('aria-expanded', 'false');
    pageBtn.setAttribute('aria-label', 'Share or print this page');
    pageBtn.innerHTML = ICON.dots;
    return pageBtn;
  }
  // Everything in the header the button must stay clear of: every line of
  // text, plus boxes, buttons, links and pictures.
  function heroObstacles(hero) {
    const rects = [];
    const walker = document.createTreeWalker(hero, NodeFilter.SHOW_TEXT, {
      acceptNode: n => (n.nodeValue.trim() && !(pageBtn && pageBtn.contains(n))) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT
    });
    const range = document.createRange();
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      range.selectNodeContents(n);
      for (const r of range.getClientRects()) if (r.width && r.height) rects.push(r);
    }
    hero.querySelectorAll('.hero-request, .hero-pages, a, button, img, svg, input').forEach(el => {
      if (pageBtn && (el === pageBtn || pageBtn.contains(el))) return;
      const r = el.getBoundingClientRect();
      if (r.width && r.height) rects.push(r);
    });
    return rects;
  }
  function fitsInHero(hero) {
    const b = pageBtn.getBoundingClientRect();
    const h = hero.getBoundingClientRect();
    if (b.left < h.left || b.right > h.right || b.top < h.top || b.bottom > h.bottom) return false;
    const pad = 12;   // clear space around the button
    return !heroObstacles(hero).some(r =>
      r.left < b.right + pad && r.right > b.left - pad && r.top < b.bottom + pad && r.bottom > b.top - pad);
  }
  function putInTopBar() {
    const links = document.querySelector('.topbar-portal .topbar-links');
    const hero = document.querySelector('.hero');
    if (hero) hero.classList.remove('pm-hero');
    pageBtn.classList.remove('pm-in-hero');
    pageBtn.style.top = pageBtn.style.right = '';
    if (links && (pageBtn.parentElement !== links || links.firstChild !== pageBtn)) links.insertBefore(pageBtn, links.firstChild);
    return !!links;
  }
  function placePageButton() {
    makePageButton();
    if (open && open.trigger === pageBtn) return;   // don't move it while its menu is open
    const hero = document.querySelector('.hero');
    // Homepage: always in the top bar, between search and the town seal
    // (Luke's choice, 2026-12-04), so the records request box has the
    // right side of the header to itself.
    if (hero && hero.classList.contains('hero-home')) { putInTopBar(); return; }
    if (hero) {
      const s = getComputedStyle(hero);
      if (pageBtn.parentElement !== hero) hero.appendChild(pageBtn);
      hero.classList.add('pm-hero');
      pageBtn.classList.add('pm-in-hero');
      pageBtn.style.top = s.paddingTop;
      pageBtn.style.right = s.paddingRight;
      const bg = solidBg(hero);
      const WHITE = [255, 255, 255], TEAL = [25, 60, 60];   // #193C3C
      const fg = contrast(WHITE, bg) >= contrast(TEAL, bg) ? WHITE : TEAL;
      pageBtn.style.setProperty('--pm-fg', `rgb(${fg.join(',')})`);
      pageBtn.style.setProperty('--pm-on', `rgb(${bg.join(',')})`);
      if (fitsInHero(hero)) return;
    }
    putInTopBar();
  }

  let placing = false;
  function queuePlace() {
    if (placing) return;
    placing = true;
    requestAnimationFrame(() => { placing = false; placePageButton(); });
  }

  let queued = false;
  function queue() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; addRowButtons(); });
    queuePlace();
  }
  function mount() {
    makeToast();
    placePageButton();
    addRowButtons();
    window.addEventListener('resize', queuePlace);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(queuePlace);
    window.addEventListener('load', queuePlace);
    // Rows are drawn after data.json loads (and redrawn by filters and
    // "See all"), so watch for new rows.
    // (Moves of the page button itself are ignored, so placing it can't loop.)
    new MutationObserver(records => {
      const own = n => n === pageBtn || n === toast || (n.classList && /\bmore-(menu|sheet|backdrop|modal)\b/.test(n.className));
      if (records.every(r => [...r.addedNodes, ...r.removedNodes].every(own))) return;
      queue();
    }).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();

/* ---------- Folder view (Governance, Elections, Records Archive) ----------
   Clicking a folder tile opens that folder on its own: the page swaps
   its landing content for one folder's documents, with a button back to
   all folders, a row of buttons to jump to the other folders, and a box
   to filter the list. Each folder has its own link
   (e.g. governance.html#lib-ordinances), so Back/Forward, bookmarks,
   shared links and search "Show folder" links all open the right folder.

   Files in a SharePoint subfolder (doc.folder from sync.py, e.g.
   "Superseded") show as closed sections under the main list. Files whose
   folder is "General" or matches the folder's own name count as main files.

   Use on a page:
     <main> ...landing content...  <div id="folder-view" hidden></div> </main>
     initFolderView({ section: 'Governance', libraries, tileText: 'Governance library' })
   Folder tiles link to '#lib-' + folderSlug(name). */
function folderSlug(name) {
  return String(name || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
}

// "Partisan-Primary_20260811" -> "Partisan Primary · Aug 11, 2026"
function prettyFolderName(name) {
  let n = String(name || '').trim();
  let when = '';
  const m = /^(.*?)[_\s-]+(\d{4})(\d{2})(\d{2})$/.exec(n);
  if (m) { n = m[1]; when = formatDateShort(`${m[2]}-${m[3]}-${m[4]}`); }
  if (!/\s/.test(n)) n = n.replace(/[-_]+/g, ' ');
  return when ? `${n} · ${when}` : n;
}

function folderYears(docs) {
  const ys = docs.map(d => String(d.date || '').slice(0, 4)).filter(y => /^\d{4}$/.test(y)).sort();
  if (!ys.length) return '';
  return ys[0] === ys[ys.length - 1] ? ys[0] : `${ys[0]}–${ys[ys.length - 1]}`;
}

function initFolderView(opts) {
  const libraries = (opts.libraries || []).filter(l => l && l.name);
  const view = document.getElementById(opts.containerId || 'folder-view');
  const main = view && view.closest('main');
  const hero = document.querySelector('.hero');
  if (!view || !main || !hero) return;

  const heroEls = {
    label: hero.querySelector('.hero-label'),
    h1: hero.querySelector('h1'),
    p: hero.querySelector('p'),
    crumbs: hero.querySelector('.breadcrumb')
  };
  const original = {
    title: document.title,
    label: heroEls.label ? heroEls.label.innerHTML : '',
    h1: heroEls.h1 ? heroEls.h1.innerHTML : '',
    p: heroEls.p ? heroEls.p.innerHTML : '',
    crumbs: heroEls.crumbs ? heroEls.crumbs.innerHTML : ''
  };
  const pageFile = location.pathname.split('/').pop() || 'index.html';
  const landingKids = Array.from(main.children).filter(el => el !== view);
  const wasHidden = new Map(landingKids.map(el => [el, el.hidden]));
  const bySlug = {};
  libraries.forEach(l => { bySlug[folderSlug(l.name)] = l; });

  const BACK_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/></svg>';
  const SEARCH_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>';
  const CHEV_SVG = '<svg class="fv-chev" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';

  function currentLib() {
    const h = decodeURIComponent(location.hash.slice(1));
    return h.indexOf('lib-') === 0 ? bySlug[h.slice(4)] || null : null;
  }

  // Sort menu: one remembered choice per folder ("Number" only where the
  // files are numbered, e.g. Ordinances). Files whose name has only a
  // year show that year instead of the day they were put on SharePoint.
  // Folders listed in NUMBER_FIRST open in number order (Luke, Jan 2027:
  // Ordinances by number); other numbered folders open newest first.
  const NUMBER_FIRST = ['Ordinances'];
  function sortChoices(lib) {
    if (!hasDocNumbers(lib.documents)) return DOC_SORTS;
    return NUMBER_FIRST.indexOf(lib.name) !== -1 ? ['number'].concat(DOC_SORTS) : DOC_SORTS.concat('number');
  }
  function sortKey(lib) { return pageFile + ':' + folderSlug(lib.name); }
  function sortedDocs(list, order) {
    return sortDocs(list, order).map(d => {
      const t = docDateInfo(d).text;
      return t ? Object.assign({}, d, { dateText: t }) : d;
    });
  }

  function renderFolder(lib) {
    const docs = lib.documents || [];
    const choices = sortChoices(lib);
    const order = sortPref(sortKey(lib), choices);
    const isMain = d => !d.folder || d.folder === 'General' || d.folder === lib.name;
    const mainDocs = sortedDocs(docs.filter(isMain), order);
    const groups = [];
    docs.filter(d => !isMain(d)).forEach(d => {
      let g = groups.find(x => x.name === d.folder);
      if (!g) { g = { name: d.folder, docs: [] }; groups.push(g); }
      g.docs.push(d);
    });
    // Superseded files always go last.
    groups.sort((a, b) => (/supersed/i.test(a.name) - /supersed/i.test(b.name)) || a.name.localeCompare(b.name));
    const openGroups = !mainDocs.length;   // nothing else to show: open them

    const noun = lib.name.toLowerCase();
    const chips = libraries.map(l => {
      const n = (l.documents || []).length;
      const on = l === lib;
      return `<a class="fv-chip${on ? ' active' : ''}" href="#lib-${folderSlug(l.name)}"${on ? ' aria-current="page"' : ''}>${escHtml(l.name)}<span class="fv-chip-count">${n}</span></a>`;
    }).join('');

    const mainLabel = groups.some(g => /supersed/i.test(g.name)) ? 'Current documents' : 'Documents';
    // The Sort menu sits at the right end of the list heading (Luke, Jan
    // 2027); with no main list it goes beside the filter box instead.
    const sortHtml = docs.length > 1 ? sortControlHtml('fv-sort', choices, order, noun) : '';
    const mainHtml = mainDocs.length
      ? `<div class="fv-list-head${sortHtml ? ' has-sort' : ''}">
           <div class="fv-list-title">
             <div class="section-label">${mainLabel}</div>
             <div class="fv-list-note">${docCountText(mainDocs.length)}</div>
           </div>
           ${sortHtml}
         </div>
         <div class="file-list fv-main">${mainDocs.map(d => renderFileRow(d)).join('')}</div>`
      : (groups.length ? '' : '<div class="file-list"><div class="no-docs">No documents posted yet.</div></div>');

    const groupsHtml = groups.map(g => `
      <details class="fv-group"${openGroups ? ' open' : ''}>
        <summary>
          <span class="fv-group-left">${CHEV_SVG}<span class="fv-group-name">${escHtml(prettyFolderName(g.name))}</span><span class="fv-group-count">${docCountText(g.docs.length)}</span></span>
          <span class="fv-group-toggle" aria-hidden="true"></span>
        </summary>
        <div class="file-list">${sortedDocs(g.docs, order).map(d => renderFileRow(d)).join('')}</div>
      </details>`).join('');

    view.innerHTML = `
      <div class="page-body fv" id="lib-${folderSlug(lib.name)}">
        <div class="fv-toolbar">
          <div class="fv-nav">
            <a class="fv-back" href="#folders">${BACK_SVG}All ${escHtml(opts.section)} folders</a>
            <span class="fv-divider" aria-hidden="true"></span>
            <nav class="fv-chips" aria-label="${escHtml(opts.section)} folders">${chips}</nav>
          </div>
          ${docs.length ? `<div class="fv-tools">
            <label class="fv-filter">
              <span class="fv-filter-icon">${SEARCH_SVG}</span>
              <input type="search" placeholder="Filter ${escHtml(noun)}" aria-label="Filter ${escHtml(noun)}" autocomplete="off">
            </label>
            ${mainDocs.length ? '' : sortHtml}
          </div>` : ''}
        </div>
        ${mainHtml}
        <div class="fv-groups">${groupsHtml}</div>
        <div class="file-list fv-nomatch" hidden><div class="no-docs">No documents match your filter.</div></div>
        <p class="fv-status sr-only" aria-live="polite"></p>
      </div>`;

    const input = view.querySelector('.fv-filter input');
    if (input) input.addEventListener('input', () => applyFilter(input.value));
    // A new order redraws the folder, keeping the filter text, the open
    // groups and the focus on the menu.
    wireSort('fv-sort', sortKey(lib), () => {
      const q = input ? input.value : '';
      const open = Array.from(view.querySelectorAll('details.fv-group')).map(d => d.dataset.wasOpen !== undefined ? d.dataset.wasOpen === '1' : d.open);
      renderFolder(lib);
      view.querySelectorAll('details.fv-group').forEach((d, i) => { if (i < open.length) d.open = open[i]; });
      const inp = view.querySelector('.fv-filter input');
      if (inp && q) { inp.value = q; applyFilter(q); }
      const sel = document.getElementById('fv-sort');
      if (sel) sel.focus({ preventScroll: true });
    });
    const active = view.querySelector('.fv-chip.active');
    if (active && active.scrollIntoView) {
      const chipsEl = view.querySelector('.fv-chips');
      if (chipsEl && chipsEl.scrollWidth > chipsEl.clientWidth) {
        chipsEl.scrollLeft = active.offsetLeft - chipsEl.offsetLeft - 16;
      }
    }
  }

  function applyFilter(q) {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    view.querySelectorAll('.file-row').forEach(row => {
      const text = row.textContent.toLowerCase();
      const hit = terms.every(t => text.indexOf(t) !== -1);
      row.hidden = !hit;
      if (hit) shown++;
    });
    view.querySelectorAll('.file-list').forEach(list => {
      if (list.classList.contains('fv-nomatch')) return;
      const any = list.querySelector('.file-row:not([hidden])');
      const box = list.closest('details') || list;
      if (terms.length) box.hidden = !any; else box.hidden = false;
    });
    const head = view.querySelector('.fv-list-head');
    if (head) head.hidden = terms.length > 0 && !view.querySelector('.fv-main .file-row:not([hidden])');
    view.querySelectorAll('details.fv-group').forEach(d => {
      if (terms.length) {
        if (d.dataset.wasOpen === undefined) d.dataset.wasOpen = d.open ? '1' : '';
        d.open = true;
      } else if (d.dataset.wasOpen !== undefined) {
        d.open = d.dataset.wasOpen === '1';
        delete d.dataset.wasOpen;
      }
    });
    view.querySelector('.fv-nomatch').hidden = !terms.length || shown > 0;
    view.querySelector('.fv-status').textContent = terms.length ? `${shown} document${shown === 1 ? '' : 's'} shown` : '';
  }

  function setHero(lib) {
    if (lib) {
      const docs = lib.documents || [];
      const yrs = folderYears(docs);
      if (heroEls.label) heroEls.label.textContent = opts.section;
      if (heroEls.h1) heroEls.h1.textContent = lib.name;
      if (heroEls.p) heroEls.p.innerHTML = docs.length ? `${docCountText(docs.length)}${yrs ? ' &middot; ' + yrs : ''}` : 'No documents posted yet.';
      if (heroEls.crumbs) heroEls.crumbs.innerHTML =
        `<a href="index.html">Home</a><span>/</span><a href="${pageFile}#folders">${escHtml(opts.section)}</a><span>/</span><span class="crumb-current">${escHtml(lib.name)}</span>`;
      document.title = `${lib.name} — ${opts.section} — Town of Winchester, WI`;
    } else {
      if (heroEls.label) heroEls.label.innerHTML = original.label;
      if (heroEls.h1) heroEls.h1.innerHTML = original.h1;
      if (heroEls.p) heroEls.p.innerHTML = original.p;
      if (heroEls.crumbs) heroEls.crumbs.innerHTML = original.crumbs;
      document.title = original.title;
    }
  }

  let shownSlug = null;
  function route(fromUser) {
    const lib = currentLib();
    const slug = lib ? folderSlug(lib.name) : null;
    if (lib) {
      if (slug !== shownSlug) renderFolder(lib);
      landingKids.forEach(el => { el.hidden = true; });
      view.hidden = false;
    } else {
      view.hidden = true;
      view.innerHTML = '';
      landingKids.forEach(el => { el.hidden = wasHidden.get(el); });
    }
    setHero(lib);
    shownSlug = slug;
    if (!fromUser) return;
    if (lib) {
      window.scrollTo(0, 0);
      // Visitor analytics: count each folder opened as its own page view.
      try {
        if (window.goatcounter && typeof window.goatcounter.count === 'function')
          window.goatcounter.count({ path: location.pathname + location.hash, title: document.title });
      } catch (e) { /* ignore */ }
      if (heroEls.h1) { heroEls.h1.setAttribute('tabindex', '-1'); heroEls.h1.focus({ preventScroll: true }); }
    } else {
      const id = decodeURIComponent(location.hash.slice(1));
      const target = id === 'folders' ? document.querySelector('.folder-grid, .ecat-grid') : (id ? document.getElementById(id) : null);
      if (target) {
        target.scrollIntoView({ block: 'start' });   // instant, like opening a page
      } else window.scrollTo(0, 0);
    }
  }

  window.addEventListener('hashchange', () => route(true));
  route(false);
}

/* ---------- Jump to a file (from search "Show folder") ----------
   When a page is opened with ?doc=<file link>, this waits for the page
   to draw its file list, then:
     - opens "See all meetings" in that section if the file is older
       than the recent meetings shown,
     - opens the agenda item folder the file is in,
     - scrolls the file into the middle of the screen, highlights it for
       a few seconds, and puts keyboard focus on its View button.
   If the file can't be found (e.g. it was removed since the search
   index was built), the page just scrolls to the section instead. */
(function () {
  const target = new URLSearchParams(location.search).get('doc');
  if (!target) return;
  let want;
  try { want = new URL(target, location.href).href; } catch (err) { return; }

  const REDUCE = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const HOLD_MS = 3000;      // how long the highlight stays
  const FADE_MS = 400;       // how long it takes to fade away
  const GIVE_UP_MS = 10000;  // stop looking after this long
  const started = Date.now();
  let dataAt = 0;            // when data.json finished loading
  const tried = new Set();

  function section() {
    const id = decodeURIComponent(location.hash.slice(1));
    return id ? document.getElementById(id) : null;
  }

  function findLink() {
    return Array.from(document.querySelectorAll('a.file-view, a.quick-view')).find(a => a.href === want);
  }

  function reveal(row, link) {
    let wait = 0;
    const group = row.closest('details');
    if (group && !group.open) group.open = true;   // folder view subfolder
    const item = row.closest('.agenda-item');
    if (item && !item.classList.contains('open')) {
      item.dataset.userOpen = 'true';
      setAgendaItemOpen(item, true);
      updateAgendaToggleAll();
      wait = REDUCE ? 0 : 240;   // let the folder finish opening first
    }
    setTimeout(() => {
      row.scrollIntoView({ block: 'center', behavior: REDUCE ? 'auto' : 'smooth' });
      row.classList.add('doc-target');
      link.focus({ preventScroll: true });
      setTimeout(() => {
        row.classList.add('doc-target-out');
        row.classList.remove('doc-target');
        setTimeout(() => row.classList.remove('doc-target-out'), FADE_MS);
      }, HOLD_MS);
    }, wait);
  }

  function tick() {
    const link = findLink();
    if (link) { reveal(link.closest('.file-row, .quick-row') || link, link); return; }

    // Once data.json has loaded, the file may be past the most recent
    // meetings: open "See all" (in the linked section first).
    let more = null;
    if (window.__portalData) {
      if (!dataAt) dataAt = Date.now();
      const scope = section() || document;
      const key = b => (b.closest('[id]') ? b.closest('[id]').id : b);
      more = Array.from(scope.querySelectorAll('.see-all[aria-expanded="false"]'))
        .find(b => !b.hidden && !tried.has(key(b)));
      if (more && tried.size < 10) {
        tried.add(key(more));
        more.click();
      }
    }

    // Not on the page: settle for the section (2 seconds after the page
    // has its data, or 10 seconds if the data never loads).
    if ((dataAt && !more && Date.now() - dataAt > 2000) || Date.now() - started > GIVE_UP_MS) {
      const sec = section();
      if (sec) sec.scrollIntoView({ block: 'start' });
      return;
    }
    setTimeout(tick, 120);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tick);
  else tick();
})();

/* ---------- Visitor analytics (GoatCounter) ----------
   Counts page views on every portal page that loads shared.js, plus
   clicks on documents, recordings, the next-meeting agenda link and
   search results. Counts show up at the GoatCounter dashboard
   (https://<GC_CODE>.goatcounter.com). No cookies, no personal data.

   Clicks are recorded as GoatCounter "events" named by kind and label,
   e.g. "Document: Agenda – October 14, 2026 Regular Meeting", so the
   dashboard lists which files are opened most. */
(function () {
  const GC_CODE = 'winchester';
  const host = location.hostname;
  if (!host || host === 'localhost' || host === '127.0.0.1') return;
  // The clerk's Portal Traffic page (traffic.html, served at /traffic) is not counted.
  // A browser left out there (localStorage "skipgc" = "t") is skipped by count.js itself.
  if (/^\/traffic(\.html)?\/?$/.test(location.pathname)) return;
  // The records request confirm page (request-check.html) isn't counted either: its links carry
  // a one-time code that shouldn't end up in the visit counts.
  if (/^\/request-check(\.html)?\/?$/.test(location.pathname)) return;

  // Town Hall kiosk: the kiosk shows the portal inside winchesterwi.com, and GoatCounter
  // skips pages shown inside another page unless allow_frame is set. Kiosk visits are
  // real use, so they are always counted, with "Town Hall kiosk" as the referrer so
  // the dashboard's Referrers list shows how often the kiosk is used.
  const inKiosk = (function () {
    if (window.top === window.self) return false;
    const a = window.location.ancestorOrigins;
    const top = a && a.length ? a[a.length - 1] : '';
    return /^https:\/\/(www\.)?winchesterwi\.com$/.test(top);
  })();

  if (!document.querySelector('script[data-goatcounter]')) {
    const s = document.createElement('script');
    s.async = true;
    s.src = 'https://gc.zgo.at/count.js';
    s.setAttribute('data-goatcounter', `https://${GC_CODE}.goatcounter.com/count`);
    if (inKiosk) s.setAttribute('data-goatcounter-settings', JSON.stringify({ allow_frame: true, referrer: 'Town Hall kiosk' }));
    document.head.appendChild(s);
  }

  const clean = t => String(t || '').replace(/\s+/g, ' ').trim().slice(0, 200);

  function describe(a) {
    if (a.matches('.file-view')) {
      const row = a.closest('.file-row');
      const name = row && row.querySelector('.file-name');
      const kind = row && row.dataset.tag === 'recording' ? 'Recording' : 'Document';
      return `${kind}: ${clean(name ? name.textContent : a.href)}`;
    }
    if (a.matches('.ps-result-title')) return `Document: ${clean(a.textContent)}`;
    if (a.matches('.next-link')) return 'Document: Next meeting agenda (banner)';
    return null;
  }

  function track(e) {
    if (e.type === 'auxclick' && e.button !== 1) return;
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    const name = describe(a);
    if (!name || !window.goatcounter || typeof window.goatcounter.count !== 'function') return;
    try {
      window.goatcounter.count({ path: name, title: document.title, event: true });
    } catch (err) { /* analytics must never break the page */ }
  }

  document.addEventListener('click', track, true);
  document.addEventListener('auxclick', track, true);
})();

/* ===== Town Hall kiosk panel =====
   Runs only when the portal is shown inside the Records Portal panel of the Town Hall kiosk
   (the kiosk iMac shows this site inside winchesterwi.com). Everywhere else it does nothing.
   - Documents, recordings and any link that leaves the portal open full screen in the kiosk,
     because SharePoint and YouTube can't be shown inside another site's page. The kiosk's
     Back button returns to the website + portal view.
   - Tells the kiosk which portal page is showing, so the panel reopens on the same page. */
(function () {
  if (window.top === window.self) return;
  const ancestors = window.location.ancestorOrigins;
  const kioskOrigin = ancestors && ancestors.length ? ancestors[ancestors.length - 1] : '';
  if (!/^https:\/\/(www\.)?winchesterwi\.com$/.test(kioskOrigin)) return;

  // Hides things a kiosk visitor can't use (share, download and email menus)
  document.documentElement.classList.add('kiosk-panel');

  function leavesPortal(a) {
    try {
      const u = new URL(a.href, location.href);
      return /^https?:$/.test(u.protocol) && u.hostname !== location.hostname;
    } catch (e) { return false; }
  }

  document.addEventListener('click', function (e) {
    const a = e.target.closest && e.target.closest('a[href]');
    if (a && leavesPortal(a)) a.setAttribute('target', '_top');
  }, true);

  window.open = function (url) {
    try { window.top.location.href = new URL(url, location.href).href; } catch (e) { /* ignore */ }
    return null;
  };

  const report = () => {
    try { window.parent.postMessage({ wkPortalUrl: location.href }, kioskOrigin); } catch (e) { /* ignore */ }
  };
  report();
  window.addEventListener('hashchange', report);   // folder view: reopen on the same folder
})();
