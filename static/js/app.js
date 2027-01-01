const $ = id => document.getElementById(id);

const SCREENS = ['upload', 'review', 'export'];

let screen = 'upload';

function showScreen(name) {
  screen = name;
  [...SCREENS, 'compare'].forEach(s => { $(`screen-${s}`).hidden = s !== name; });
  renderSteps();
  $(`screen-${name}`).querySelector('h1').focus();
}

// Finished steps are buttons. From Upload, Review is one while there are K-1s to go back to.
function renderSteps() {
  const at = screen === 'compare' ? 'review' : screen;      // a side room of Review
  SCREENS.forEach(s => {
    const step = $(`step-${s}`);
    const done = SCREENS.indexOf(s) < SCREENS.indexOf(at)
      || (screen === 'upload' && s === 'review' && filesRead !== null && (selectedFiles.length > 0 || openedWork));
    if (s === at) step.setAttribute('aria-current', 'step');
    else step.removeAttribute('aria-current');
    step.classList.toggle('done', done);
    step.disabled = !done || reading;
  });
}

// PDF text and filenames are data: escape them before they go into innerHTML.
const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, c => HTML_ESCAPES[c]);
}

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function showMessage(id, text) {
  $(id).textContent = text;
  $(id).hidden = !text;
}

// ── Upload ─────────────────────────────────────────────────────
let selectedFiles = [];
let filesRead = null;    // the files behind the K-1s on Review; null when there are none
let reading = false;
let openedWork = false;  // the K-1s on Review come from a saved-work file, so there are no PDFs
let fileNames = {};  // upload id -> the name the user knows the file by

function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function renderFileList() {
  $('file-list').innerHTML = selectedFiles.map((f, i) => `
    <li>
      <span class="file-name">${escapeHtml(f.name)}</span>
      <span class="file-size">${formatSize(f.size)}</span>
      <button type="button" class="btn-link" data-remove="${i}" aria-label="Remove ${escapeHtml(f.name)}">Remove</button>
    </li>`).join('');
  $('drop-zone').classList.toggle('has-files', selectedFiles.length > 0);
  $('btn-process').hidden = selectedFiles.length === 0;
  $('btn-process').textContent = filesChanged() ? `Read ${plural(selectedFiles.length, 'PDF')}` : 'Continue to review';
  renderSteps();
}

// Same name, size and date: the same file chosen twice. Two different K-1s that
// share only a name (from different folders) are both kept.
const isSameFile = (a, b) =>
  a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

const filesChanged = () => filesRead === null || filesRead.length !== selectedFiles.length
  || !filesRead.every(f => selectedFiles.some(g => isSameFile(f, g)));

function addFiles(files) {
  const notes = [];
  let duplicates = 0, others = 0;
  for (const file of Array.from(files)) {
    if (!file.name.toLowerCase().endsWith('.pdf')) others++;
    else if (selectedFiles.some(f => isSameFile(f, file))) duplicates++;
    else selectedFiles.push(file);
  }
  if (duplicates) notes.push(`Skipped ${plural(duplicates, 'file')} already in the list.`);
  if (others) notes.push(`Skipped ${plural(others, 'file')} that ${others === 1 ? "isn't a PDF" : "aren't PDFs"}.`);
  showMessage('upload-note', notes.join(' '));
  showMessage('upload-error', '');
  renderFileList();
}

for (const id of ['file-input', 'folder-input']) {
  $(id).addEventListener('change', e => {
    addFiles(e.target.files);
    e.target.value = '';  // so a removed file can be chosen again
  });
}
$('drop-zone').addEventListener('click', () => $('file-input').click());
$('btn-folder').addEventListener('click', () => $('folder-input').click());

$('file-list').addEventListener('click', e => {
  const button = e.target.closest('[data-remove]');
  if (!button) return;
  selectedFiles.splice(Number(button.dataset.remove), 1);
  showMessage('upload-note', '');
  renderFileList();
  $('drop-zone').focus();
});

// Files may be dropped anywhere on the page; missing the box must not make the
// browser open the PDF and lose the list.
let dragDepth = 0;
const canDrop = () => !$('screen-upload').hidden && !$('upload-picker').hidden;
function setDragging(on) { $('drop-zone').classList.toggle('drag-over', on && canDrop()); }
document.addEventListener('dragenter', () => { dragDepth++; setDragging(true); });
document.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; setDragging(false); } });
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => {
  e.preventDefault();
  dragDepth = 0;
  setDragging(false);
  if (canDrop() && e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
});

const NOT_RESPONDING = "The app isn't responding. Check that its window is still open, then try again.";

async function request(url, options) {
  let resp;
  try {
    resp = await fetch(url, options);
  } catch {
    throw new Error(NOT_RESPONDING);
  }
  if (!resp.ok) throw new Error('Something went wrong while reading the PDFs. Please try again.');
  return resp.json();
}

const postJson = (url, body) => request(url, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

const STATUS_TEXT = {
  pending: 'Waiting', extracting: 'Reading', done: 'Done',
  warning: 'Needs review', error: 'Could not be read',
};

function renderProgress(ids, statuses) {
  const finished = ids.filter(id => !['pending', 'extracting'].includes(statuses[id])).length;
  $('progress-text').textContent = `Reading PDFs: ${finished} of ${ids.length} done`;
  $('progress-bar').max = ids.length;
  $('progress-bar').value = finished;
  $('progress-list').innerHTML = ids.map(id => `
    <li>
      <span class="file-name">${escapeHtml(fileNames[id])}</span>
      <span class="chip chip-${statuses[id]}">${STATUS_TEXT[statuses[id]] || 'Waiting'}</span>
    </li>`).join('');
  return finished === ids.length;
}

async function waitUntilRead(ids) {
  let failures = 0;
  for (;;) {
    try {
      if (renderProgress(ids, await request('/status'))) return;
      failures = 0;
    } catch (error) {
      if (++failures === 5) throw error;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

const countCorrections = () => k1s.flatMap(k => Object.values(k.fields).flat()).filter(fv => fv.corrected).length;

// Replacing the K-1s on Review never happens without asking, once there is work in them.
let afterConfirm = null;
function askBeforeClearing(why, action) {
  const corrections = countCorrections();
  const ticked = k1s.filter(k => k.reviewed).length;
  if (!corrections && !ticked) return action();
  const work = [corrections && `the ${plural(corrections, 'correction')} you made`,
    ticked && `${plural(ticked, 'reviewed mark')}`].filter(Boolean).join(' and ');
  $('confirm-text').textContent = `${why} That clears ${work}.`;
  afterConfirm = action;
  return $('confirm-clear').showModal();
}

// Forward from Upload. Files that were already read are not read again, so
// corrections stay; new files replace them, but never without asking.
function goForward() {
  if (reading) return null;
  if (openedWork && !selectedFiles.length) return showScreen('review');
  if (!selectedFiles.length) return null;
  if (!filesChanged()) return showScreen('review');
  return askBeforeClearing(openedWork ? 'The PDFs will take the place of the work you opened.'
    : 'The files changed, so they need to be read again.', readPdfs);
}

// ── Saved work ──
async function openSavedWork(file) {
  showMessage('upload-error', '');
  showMessage('upload-note', '');
  let answer;
  try {
    const resp = await fetch('/open', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    answer = await resp.json();
    if (!resp.ok) return showMessage('upload-error', `${file.name}: ${answer.error}`);
    await loadPreview();
  } catch {
    return showMessage('upload-error', NOT_RESPONDING);
  }
  fileNames = answer.files;
  selectedFiles = [];
  filesRead = [];
  openedWork = true;
  showPdfPane(false);      // there is no PDF to show
  drawnId = null;
  renderFileList();
  openReview();
  return null;
}
$('btn-open-saved').addEventListener('click', () => $('saved-input').click());
$('saved-input').addEventListener('change', e => {
  const file = e.target.files[0];
  e.target.value = '';
  if (file) return askBeforeClearing('The saved work will take the place of the K-1s that are open now.', () => openSavedWork(file));
  return null;
});

async function readPdfs() {
  reading = true;
  renderSteps();
  showMessage('upload-error', '');
  showMessage('upload-note', '');
  $('upload-picker').hidden = true;
  $('upload-progress').hidden = false;
  $('progress-text').textContent = 'Opening the PDFs';
  $('progress-list').innerHTML = '';
  $('progress-bar').value = 0;
  try {
    await request('/reset', { method: 'POST' });
    filesRead = null;
    if (openedWork) showPdfPane(true);
    openedWork = false;
    k1s = [];
    const formData = new FormData();
    selectedFiles.forEach(f => formData.append('files', f));
    const { file_ids: ids } = await request('/upload', { method: 'POST', body: formData });
    fileNames = Object.fromEntries(ids.map((id, i) => [id, selectedFiles[i].name]));
    renderProgress(ids, {});
    await postJson('/extract', { file_ids: ids });
    await waitUntilRead(ids);
    await loadPreview();
    if (k1s.every(k => k.problems.length)) {
      showMessage('upload-error', k1s.map(k => `${fileName(k)}: ${k.problems[0]}`).join('\n'));
    } else {
      filesRead = [...selectedFiles];
      openReview();
    }
  } catch (error) {
    showMessage('upload-error', error.message);
  }
  reading = false;
  $('upload-progress').hidden = true;
  $('upload-picker').hidden = false;
  renderFileList();
}

$('btn-process').addEventListener('click', goForward);
$('btn-keep').addEventListener('click', () => $('confirm-clear').close());
$('btn-clear').addEventListener('click', () => {
  $('confirm-clear').close();
  return afterConfirm();
});

async function goBackTo(name) {
  await saves;   // the count of corrections must include the last one
  if (name === 'upload') renderFileList();
  showScreen(name);
}
$('step-upload').addEventListener('click', () => goBackTo('upload'));
$('step-review').addEventListener('click', () => (screen === 'upload' ? goForward() : goBackTo('review')));
$('btn-review-back').addEventListener('click', () => goBackTo('upload'));

// ── Review ─────────────────────────────────────────────────────
// Fields and groups come from the server, so the screen can't drift from what
// the extractor produces.
const FIELDS = window.FIELD_OPTIONS || [];
const GROUPS = window.FIELD_GROUPS || [];

// Typing the blank mark is never a value of its own.
const BLANK = '—';

const VALUE_NOTES = {
  corrected: 'Corrected by hand',
  rejected: 'Not saved. The earlier value is shown.',
};

let k1s = [];
let selectedId = null;
let onlyReview = false;
let addingCode = new Set();   // boxes whose "Add a code" form is open
let currentWarning = null;    // the warning last jumped to: { key, index }
let outcomes = new Map();     // input id -> 'saved' | 'rejected', for the selected K-1

// A K-1 a person has ticked off no longer needs review, also with warnings left.
const OTHER_FORMS = ['1120-S', '1041'];
const needsReview = k => !k.reviewed && (k.notes.length > 0 || k.problems.length > 0);
const selectedK1 = () => k1s.find(k => k.file_id === selectedId);

function fileName(k) {
  return fileNames[k.file_id.split(':')[0]] || (k.source_file || '').split(/[\\/]/).pop() || 'Unknown file';
}
const partnerTitle = k => k.partner_name || (k.problems.length ? fileName(k) : 'Partner name missing');

function statusOf(k) {
  if (k.problems.length) return { text: OTHER_FORMS.includes(k.form) ? 'Not supported' : 'Could not be read', kind: 'error' };
  if (k.reviewed) return { text: 'Reviewed', kind: 'reviewed' };
  if (k.notes.length) return { text: 'Needs review', kind: 'warning' };
  return { text: 'No warnings', kind: 'done' };
}

async function loadPreview() {
  k1s = await request('/preview');
}

function openReview() {
  onlyReview = false;
  $('k1-search').value = '';
  sortList('file');
  $('show-empty').checked = false;
  selectK1(k1s[0].file_id);
  const failed = k1s.filter(k => k.problems.length);
  showMessage('opened-note', openedWork
    ? 'This is saved work. The PDFs are not in the file, so they can\'t be shown here. Keep them open beside the app.' : '');
  showMessage('review-alert', failed.length
    ? `${plural(failed.length, 'K-1')} ${failed.length === 1 ? 'was' : 'were'} not read: ${[...new Set(failed.map(fileName))].join(', ')}` : '');
  showScreen('review');
}

function selectK1(id) {
  // Leave the open field first, so its text is saved to the K-1 it belongs to.
  if ($('k1-detail').contains(document.activeElement)) document.activeElement.blur();
  selectedId = id;
  addingCode = new Set();
  outcomes = new Map();
  currentWarning = null;
  renderList();
  renderDetail();
  $('k1-detail').scrollTop = 0;
  const pages = selectedK1().pages || [];
  shownPage = (pages.find(p => p.is_form) || pages[0] || {}).number || 0;
  place = null;
  renderPage();
}

// ── The PDF beside the values ──
const ZOOMS = [1, 1.5, 2, 3];
let zoom = ZOOMS[0];
let shownPage = 0;       // page number in the PDF; 0 when there is no page to show
let place = null;        // where the chosen value was read: { page, box } or null
let chosenField = null;  // the chosen field's row, by K-1 and key

const pageOf = (k, number) => (k.pages || []).find(p => p.number === number);

function pageHint(k, page) {
  if (!page) return '';
  if (place) return place.page === shownPage ? '' : `The chosen value was read on page ${place.page}.`;
  if (chosenField) return 'The place of this value on the page isn\'t known.';
  return page.is_form ? 'Choose a value to see where it was read.' : 'Nothing was read from this page.';
}

function renderPage() {
  const k = selectedK1();
  const pages = k.pages || [];
  const at = pages.findIndex(p => p.number === shownPage);
  const page = pages[at];
  $('page-label').textContent = page
    ? `Page ${page.number}${page.is_form ? ' (K-1)' : ''}, ${at + 1} of ${pages.length}` : 'No page';
  $('page-prev').disabled = at <= 0;
  $('page-next').disabled = at < 0 || at === pages.length - 1;
  $('zoom-out').disabled = zoom === ZOOMS[0];
  $('zoom-in').disabled = zoom === ZOOMS.at(-1);
  $('page-hint').textContent = pageHint(k, page);
  if (!page || page.problem) {
    $('page-view').innerHTML = `<p class="nothing">${escapeHtml(page ? page.problem : openedWork ? SAVED_NO_PAGE : NO_PAGE)}</p>`;
    return;
  }
  let mark = '';
  if (place && place.page === page.number) {
    const [x0, top, x1, bottom] = place.box;
    const percent = (n, of) => `${(100 * n / of).toFixed(2)}%`;
    mark = `<div id="page-mark" style="left:${percent(x0, page.width)};top:${percent(top, page.height)};width:${
      percent(x1 - x0, page.width)};height:${percent(bottom - top, page.height)}"></div>`;
  }
  const src = `/page/${encodeURIComponent(k.file_id)}/${page.number}`;
  $('page-view').innerHTML = `<div class="sheet" style="width:${zoom * 100}%;aspect-ratio:${page.width}/${page.height}">
    <img src="${escapeHtml(src)}" alt="Page ${page.number} of ${escapeHtml(fileName(k))}" />${mark}</div>`;
  const view = $('page-view'), box = $('page-mark');
  if (box) {
    view.scrollTop = box.offsetTop - view.clientHeight / 2;
    view.scrollLeft = box.offsetLeft - view.clientWidth / 2;
  }
}

const SAVED_NO_PAGE = 'The PDF is not part of a saved-work file. Open the PDF itself to compare.';
const NO_PAGE = 'There is no page to show for this K-1.';

function choosePlace(input) {
  const [page, ...box] = (input.dataset.place || '').split(',').map(Number);
  place = page && pageOf(selectedK1(), page) ? { page, box } : null;
  chosenField = input.id;
  if (place) shownPage = place.page;
  renderPage();
}

function turnPage(step) {
  const pages = selectedK1().pages || [];
  const next = pages[pages.findIndex(p => p.number === shownPage) + step];
  if (next) { shownPage = next.number; renderPage(); $('page-view').scrollTop = 0; }
}
$('page-prev').addEventListener('click', () => turnPage(-1));
$('page-next').addEventListener('click', () => turnPage(1));
function setZoom(next) { zoom = next; renderPage(); }
$('zoom-in').addEventListener('click', () => setZoom(ZOOMS[Math.min(ZOOMS.indexOf(zoom) + 1, ZOOMS.length - 1)]));
$('zoom-out').addEventListener('click', () => setZoom(ZOOMS[Math.max(ZOOMS.indexOf(zoom) - 1, 0)]));
$('zoom-fit').addEventListener('click', () => setZoom(ZOOMS[0]));
function showPdfPane(on) {
  $('show-pdf').checked = on;
  $('page-pane').hidden = !on;
  $('review-panes').classList.toggle('without-pdf', !on);
}
$('show-pdf').addEventListener('change', () => showPdfPane($('show-pdf').checked));

// ── Going from warning to warning ──
const warningKey = n => `${n.field}|${n.group}|${n.message}`;

// The selected K-1's warnings in the order they appear on the screen.
function orderedWarnings(k) {
  const of = test => k.notes.filter(test);
  return [
    ...of(n => !n.field && !n.group),
    ...GROUPS.flatMap(g => [
      ...of(n => !n.field && n.group === g.id),
      ...FIELDS.filter(f => f.group === g.id).flatMap(f => of(n => n.field === f.key)),
    ]),
  ];
}

function warningIndex(warnings) {
  return currentWarning ? warnings.findIndex(n => warningKey(n) === currentWarning.key) : -1;
}

// step 0 goes to the first warning. After a fix, "next" is the one that took its place.
async function goToWarning(step) {
  await saves;   // a warning just fixed must be gone before counting
  const warnings = orderedWarnings(selectedK1());
  if (!warnings.length) return;
  const at = warningIndex(warnings);
  let index = 0;
  if (step && at >= 0) index = at + step;
  else if (step && currentWarning) index = currentWarning.index + (step > 0 ? 0 : -1);
  else if (step < 0) index = -1;
  index = (index + warnings.length) % warnings.length;
  currentWarning = { key: warningKey(warnings[index]), index };
  renderDetail();
  const pane = $('k1-detail');
  const note = [...pane.querySelectorAll('[data-warning]')]
    .find(el => el.dataset.warning === currentWarning.key);
  const row = note.closest('[data-field]') || note;
  row.scrollIntoView({ block: 'center' });
  (note.closest('[data-field]')?.querySelector('[data-key]') || row.querySelector('button') || note)
    .focus({ preventScroll: true });
}

function warningNavHtml(k) {
  if (!k.notes.length) return '';
  const warnings = orderedWarnings(k);
  const at = warningIndex(warnings);
  return `<div class="warning-nav">
    <button type="button" class="btn-link" id="warning-first" data-warning-step="0">${plural(warnings.length, 'warning')}</button>
    ${warnings.length > 1 || currentWarning ? `
      <button type="button" class="btn btn-small" id="warning-prev" data-warning-step="-1" aria-label="Previous warning">Previous</button>
      <button type="button" class="btn btn-small" id="warning-next" data-warning-step="1" aria-label="Next warning">Next</button>` : ''}
    ${at >= 0 ? `<span>${at + 1} of ${warnings.length}</span>` : ''}
  </div>`;
}

// ── Finding a K-1 ──
// The order is worked out when it is chosen, so a K-1 doesn't jump away when one of
// its warnings is fixed.
let listOrder = [];
const SORTS = {
  file: () => 0,
  partner: (a, b) => partnerTitle(a).localeCompare(partnerTitle(b)),
  partnership: (a, b) => (a.partnership_name || '').localeCompare(b.partnership_name || '')
    || partnerTitle(a).localeCompare(partnerTitle(b)),
  warnings: (a, b) => (b.notes.length + b.problems.length) - (a.notes.length + a.problems.length),
};
function sortList(by) {
  $('k1-sort').value = by;
  listOrder = [...k1s].sort(SORTS[by]).map(k => k.file_id);
}

function listedK1s() {
  const wanted = $('k1-search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const found = k => wanted.every(w => `${k.partner_name} ${k.partnership_name} ${k.problems.length ? fileName(k) : ''}`
    .toLowerCase().includes(w));
  // The open K-1 stays listed after its last warning is fixed, until another is opened.
  return listOrder.map(id => k1s.find(k => k.file_id === id))
    .filter(k => k && found(k) && (!onlyReview || needsReview(k) || k.file_id === selectedId));
}

function openNeighbour(step) {
  const listed = listedK1s();
  if (!listed.length) return;
  const at = listed.findIndex(k => k.file_id === selectedId);
  const next = listed[at < 0 ? 0 : at + step];
  if (!next) return;
  selectK1(next.file_id);
  $(`k1-${next.file_id}`).focus();
}

function renderList() {
  $('filter-all').textContent = `All (${k1s.length})`;
  $('filter-review').textContent = `Needs review (${k1s.filter(needsReview).length})`;
  $('filter-all').setAttribute('aria-pressed', String(!onlyReview));
  $('filter-review').setAttribute('aria-pressed', String(onlyReview));
  const readable = k1s.filter(k => !k.problems.length);
  $('reviewed-progress').textContent = `${readable.filter(k => k.reviewed).length} of ${readable.length} reviewed`;
  const listed = listedK1s();
  $('k1-list').innerHTML = listed.map(k => {
    const status = statusOf(k);
    const count = k.notes.length ? `<button type="button" class="btn-link k1-count" id="count-${escapeHtml(k.file_id)}"
        data-warnings-of="${escapeHtml(k.file_id)}" aria-label="Go to the first of ${plural(k.notes.length, 'warning')} for ${escapeHtml(partnerTitle(k))}">${plural(k.notes.length, 'warning')}</button>` : '';
    return `
    <li class="k1-item ${k.file_id === selectedId ? 'selected' : ''}"><button type="button" class="k1-open" id="k1-${escapeHtml(k.file_id)}" data-id="${escapeHtml(k.file_id)}"
        ${k.file_id === selectedId ? 'aria-current="true"' : ''}>
      <span class="k1-partner">${escapeHtml(partnerTitle(k))}</span>
      <span class="k1-partnership">${escapeHtml(k.partnership_name || (k.problems.length ? '' : fileName(k)))}</span>
      <span class="k1-status"><span class="chip chip-${status.kind}">${status.text}</span>${
  k.form ? `<span class="k1-form">Form ${escapeHtml(k.form)}</span>` : ''}</span>
    </button> ${count}</li>`;
  }).join('') || `<li class="nothing">${$('k1-search').value.trim() ? 'No K-1 matches your search.' : 'No K-1s need review.'}</li>`;
}

const noteHtml = n => `<p class="note" tabindex="-1" data-warning="${escapeHtml(warningKey(n))}">${escapeHtml(n.message)}</p>`;

// One editable value. data-shown is what the server holds: only a real change
// from it is ever saved.
function valueHtml(field, fv, id, extra = '', label = '') {
  const value = String(fv.value || '').trim();
  const outcome = outcomes.get(id);
  const state = outcome === 'rejected' ? 'rejected'
    : fv.corrected ? 'corrected' : fv.confidence === 'low' ? 'check' : '';
  const place = fv.box ? `data-place="${escapeHtml([fv.page, ...fv.box].join(','))}"` : '';
  const attrs = `id="${id}" data-key="${field.key}" data-shown="${escapeHtml(value)}" ${extra} ${place}
    class="value ${field.text ? '' : 'amount'} ${state} ${outcome === 'saved' ? 'saved' : ''}"
    aria-label="${escapeHtml(label)}" placeholder="${BLANK}" autocomplete="off" spellcheck="false"`;
  const input = field.text
    ? `<textarea rows="1" ${attrs}>${escapeHtml(value)}</textarea>`
    : `<input type="text" ${attrs} value="${escapeHtml(value)}" />`;
  const original = !fv.corrected ? '' : `<span class="original">${fv.original == null ? 'Added by hand'
    : `Read from the PDF: ${escapeHtml(String(fv.original).trim() || 'blank')}`}</span>`;
  return input + (VALUE_NOTES[state] ? `<span class="value-note ${state}">${VALUE_NOTES[state]}</span>` : '') + original;
}

function addCodeHtml(field, label) {
  const key = field.key;
  if (!addingCode.has(key)) {
    return `<button type="button" class="btn-link" id="open-${key}" data-open-code="${key}"
      aria-label="Add a code to ${escapeHtml(label)}">Add a code</button>`;
  }
  return `<div class="value-line add-code" data-add-key="${key}">
    <input type="text" id="code-${key}" class="value code-input" data-shown="" maxlength="2" placeholder="Code"
      aria-label="New code for ${escapeHtml(label)}" autocomplete="off" />
    <input type="text" id="amount-${key}" class="value amount" data-shown="" placeholder="Amount"
      aria-label="Amount for the new code" autocomplete="off" />
    <button type="button" class="btn btn-small" id="add-${key}" data-add-code="${key}">Add</button>
    <span class="value-note rejected" id="code-error-${key}" role="alert"></span>
  </div>`;
}

// An unreadable PDF has no field for the year, only the year itself.
const fieldOf = (k, field) => k.fields[field.key]
  || (field.key === 'tax_year' ? { value: k.tax_year === 'unknown' ? '' : k.tax_year } : undefined);

function fieldHtml(k, field, showEmpty) {
  const fv = fieldOf(k, field);
  const notes = k.notes.filter(n => n.field === field.key);
  const values = Array.isArray(fv) ? fv : [fv || { value: '' }];
  const filled = values.some(v => v.value || v.corrected);
  if (!filled && !notes.length && !showEmpty && field.key !== 'tax_year') return '';

  const label = `${field.item} ${field.name}`.trim();
  let lines;
  if (field.multi && (Array.isArray(fv) || !filled)) {
    const seen = {};
    lines = (Array.isArray(fv) ? fv : []).map((mc, i) => {
      const occurrence = seen[mc.code] = (seen[mc.code] ?? -1) + 1;
      const code = escapeHtml(mc.code);
      return `<div class="value-line"><span class="code">${code}</span>${valueHtml(field, mc, `v-${field.key}-${i}`,
        `data-code="${code}" data-occurrence="${occurrence}"`, `${label}, code ${mc.code}`)}</div>`;
    }).join('') + addCodeHtml(field, label);
  } else {
    lines = `<div class="value-line">${valueHtml(field, values[0], `v-${field.key}`, '', label)}</div>`;
  }
  return `<div class="field ${notes.length ? 'flagged' : ''}" data-field="${field.key}">
    <div class="field-label"><span class="item">${escapeHtml(field.item)}</span> <span>${escapeHtml(field.name)}</span></div>
    <div class="field-values">${lines}</div>
    <div class="field-notes">${notes.map(noteHtml).join('')}</div>
  </div>`;
}

function detailHtml(k) {
  const status = statusOf(k);
  const facts = [k.partnership_name, fileName(k)].filter(Boolean).map(escapeHtml).join(' · ');
  const head = `<header class="detail-head">
    <h2>${escapeHtml(partnerTitle(k))}</h2>
    <p>${facts}</p>
    <span class="chip chip-${status.kind}">${status.text}</span>
    ${k.problems.length ? '' : `<div class="detail-actions">
      <button type="button" class="btn btn-small" id="btn-reviewed" data-review="${k.reviewed ? '' : 'on'}">${
        k.reviewed ? 'Not reviewed yet' : 'Mark as reviewed'}</button>
      <button type="button" class="btn btn-small" id="btn-undo" ${k.can_undo ? '' : 'disabled'}>Undo last correction</button>
    </div>`}
  </header>${warningNavHtml(k)}`;
  if (k.problems.length) return head + k.problems.map(p => `<p class="message message-error">${escapeHtml(p)}</p>`).join('');

  // A scan has to be typed in, so all its boxes are there from the start.
  const isScan = (k.warnings || []).some(w => w.startsWith('scan: This looks like a scan.'));
  const showEmpty = $('show-empty').checked || isScan;
  const general = k.notes.filter(n => !n.field && !n.group).map(noteHtml).join('');
  const sections = GROUPS.map(g => {
    const rows = FIELDS.filter(f => f.group === g.id).map(f => fieldHtml(k, f, showEmpty)).join('');
    const notes = k.notes.filter(n => !n.field && n.group === g.id).map(noteHtml).join('');
    return `<section class="group" aria-labelledby="group-${g.id}">
      <h3 id="group-${g.id}">${escapeHtml(g.title)}</h3>
      ${notes ? `<div class="group-notes">${notes}</div>` : ''}
      ${rows || '<p class="nothing">Nothing filled in on this K-1.</p>'}
    </section>`;
  });
  // Side by side on a wide screen. The split is fixed, so a section never
  // changes sides while someone is typing in it.
  return `${head}${general ? `<div class="group-notes">${general}</div>` : ''}
    <div class="columns"><div>${sections.slice(0, 3).join('')}</div><div>${sections.slice(3).join('')}</div></div>`;
}

let drawnId = null;      // the K-1 the pane is showing now
let rendering = false;   // replacing a focused input fires its own focusout

// Draws the selected K-1. Text being typed in other fields, the focus and the
// scroll position survive, because a save finishes while the user has moved on.
function renderDetail(savedInput = null) {
  const pane = $('k1-detail');
  const focused = document.activeElement;
  // Text typed for one K-1 must never turn up in another.
  const sameK1 = drawnId === selectedId;
  const drafts = [...(sameK1 ? pane.querySelectorAll('[data-shown]') : [])]
    .filter(el => el.value.trim() !== el.dataset.shown
      && !(savedInput && el.id === savedInput.id && el.value.trim() === savedInput.text))
    .map(el => ({ id: el.id, text: el.value }));
  const focus = sameK1 && focused && focused.id && pane.contains(focused)
    ? { id: focused.id, start: focused.selectionStart, end: focused.selectionEnd } : null;
  const scroll = pane.scrollTop;

  drawnId = selectedId;
  rendering = true;
  pane.innerHTML = detailHtml(selectedK1());
  drafts.forEach(d => { if ($(d.id)) $(d.id).value = d.text; });
  // A finished "Add a code" form is replaced by the button that opens it.
  const target = focus && ($(focus.id) || $(focus.id.replace(/^(code|amount|add)-/, 'open-')));
  if (target) {
    target.focus({ preventScroll: true });
    if (focus.start != null && target.id === focus.id) target.setSelectionRange(focus.start, focus.end);
  }
  pane.scrollTop = scroll;
  rendering = false;
}

// A save must not redraw between mouse down and mouse up, or the click that
// ended the edit (on a K-1 in the list, on a button) would be lost.
let pointerIsDown = false;
let afterPointerUp = [];
document.addEventListener('pointerdown', () => { pointerIsDown = true; }, true);
for (const type of ['pointerup', 'pointercancel']) {
  document.addEventListener(type, () => {
    pointerIsDown = false;
    const waiting = afterPointerUp;
    afterPointerUp = [];
    setTimeout(() => waiting.forEach(resolve => resolve()), 0);
  }, true);
}
const pointerReleased = () => pointerIsDown
  ? new Promise(resolve => afterPointerUp.push(resolve)) : Promise.resolve();

let saves = Promise.resolve();   // edits are saved one at a time, in order

function save(edit, inputId, text) {
  saves = saves.then(async () => {
    let message = '';
    try {
      const resp = await fetch('/edit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(edit),
      });
      if (!resp.ok) message = VALUE_NOTES.rejected;
      // Always redraw from the server, so the screen shows exactly what it
      // holds: a rejected edit visibly reverts.
      await loadPreview();
    } catch {
      message = `Not saved. ${NOT_RESPONDING}`;
    }
    await pointerReleased();
    $('save-status').textContent = message || 'Saved';
    if (edit.file_id === selectedId) {
      outcomes.set(inputId, message ? 'rejected' : 'saved');
      if (!message && inputId.startsWith('code-')) addingCode.delete(edit.field_key);
    } else if (message) {
      const k = k1s.find(k => k.file_id === edit.file_id);
      showMessage('review-alert', `A change to ${k ? partnerTitle(k) : 'a K-1'} was not saved: ${text}`);
    }
    renderListKeepingFocus();
    if (selectedK1()) renderDetail(edit.file_id === selectedId ? { id: inputId, text } : null);
    return message;
  });
  return saves;
}

// Something done to the open K-1 that isn't typing a value. It waits its turn
// behind the edits, so "reviewed" never overtakes the value that was just typed.
function act(url, body, done, failed) {
  const id = selectedId;
  saves = saves.then(async () => {
    let message = failed;
    let answer = null;
    try {
      const resp = await fetch(url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file_id: id, ...body }),
      });
      if (resp.ok) { answer = await resp.json(); message = done(answer); }
      await loadPreview();
    } catch {
      message = NOT_RESPONDING;
      answer = null;
    }
    await pointerReleased();
    $('save-status').textContent = message;
    showMessage('review-alert', answer ? '' : message);
    renderListKeepingFocus();
    if (selectedK1()) renderDetail();
    return answer;
  });
  return saves;
}

const setReviewed = on => act('/reviewed', { reviewed: on },
  () => (on ? 'Marked as reviewed' : 'Not marked as reviewed any more'), 'The mark was not saved.');

async function undo() {
  await saves;
  if (!selectedK1().can_undo) return;
  const id = selectedId;
  outcomes = new Map();
  const answer = await act('/undo', {}, a => {
    const field = FIELDS.find(f => f.key === a.field_key);
    return `Undone: ${`${field.item} ${field.name}`.trim()}`;
  }, 'The correction was not undone.');
  const row = answer && id === selectedId && $('k1-detail').querySelector(`[data-field="${answer.field_key}"]`);
  if (row) row.scrollIntoView({ block: 'nearest' });
}

function renderListKeepingFocus() {
  const focused = document.activeElement;
  const id = focused && $('k1-list').contains(focused) ? focused.id : null;
  const scroll = $('k1-list').scrollTop;
  renderList();
  if (id && $(id)) $(id).focus({ preventScroll: true });
  $('k1-list').scrollTop = scroll;
}

function commitValue(input) {
  const shown = input.dataset.shown;
  const text = input.value.replace(/\s+/g, ' ').trim();
  // Clicking away without a change is not a correction: saving it would clear
  // the field's warning although nobody checked the value.
  if (input.readOnly || text === shown || text === BLANK) {
    input.value = shown;
    return null;
  }
  const edit = { file_id: selectedId, field_key: input.dataset.key, value: text };
  if (input.dataset.code) {
    edit.code = input.dataset.code;
    if (input.dataset.occurrence !== '0') edit.occurrence = Number(input.dataset.occurrence);
  }
  return save(edit, input.id, input.value.trim());
}

async function addCode(key) {
  const code = $(`code-${key}`).value.trim().toUpperCase();
  const amount = $(`amount-${key}`).value.trim();
  const existing = selectedK1().fields[key];
  let problem = '';
  if (!/^[A-Z]{1,2}$/.test(code)) problem = 'Enter the letter code, such as A or ZZ.';
  else if (!amount || amount === BLANK) problem = 'Enter the amount.';
  else if (Array.isArray(existing) && existing.some(mc => mc.code === code)) problem = `Code ${code} is already listed. Change it there.`;
  $(`code-error-${key}`).textContent = problem;
  if (problem) return;
  const failed = await save({ file_id: selectedId, field_key: key, code, value: amount }, `code-${key}`, '');
  if (failed && $(`code-error-${key}`)) $(`code-error-${key}`).textContent = failed;
}

const detail = $('k1-detail');

detail.addEventListener('focusin', e => {
  if (!rendering && e.target.dataset.key) choosePlace(e.target);
});

detail.addEventListener('focusout', e => {
  if (!rendering && e.target.dataset.key) return commitValue(e.target);
});

detail.addEventListener('keydown', e => {
  const input = e.target;
  const adding = input.closest('[data-add-key]');
  if (e.key === 'Enter' && adding && input.dataset.shown !== undefined) {
    e.preventDefault();
    return addCode(adding.dataset.addKey);
  }
  if (!input.dataset.key) return;
  if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
  if (e.key === 'Escape') { input.value = input.dataset.shown; input.blur(); }
});

detail.addEventListener('click', e => {
  const mark = e.target.closest('[data-review]');
  if (mark) return setReviewed(mark.dataset.review === 'on');
  if (e.target.closest('#btn-undo')) return undo();
  const jump = e.target.closest('[data-warning-step]');
  if (jump) return goToWarning(Number(jump.dataset.warningStep));
  const open = e.target.closest('[data-open-code]');
  if (open) {
    addingCode.add(open.dataset.openCode);
    renderDetail();
    $(`code-${open.dataset.openCode}`).focus();
    return;
  }
  const add = e.target.closest('[data-add-code]');
  if (add) return addCode(add.dataset.addCode);
});

$('k1-list').addEventListener('click', e => {
  const count = e.target.closest('[data-warnings-of]');
  if (count) {
    if (count.dataset.warningsOf !== selectedId) selectK1(count.dataset.warningsOf);
    return goToWarning(0);
  }
  const item = e.target.closest('[data-id]');
  if (!item) return;
  selectK1(item.dataset.id);
  $(`k1-${selectedId}`).focus({ preventScroll: true });
});

function setFilter(review) {
  onlyReview = review;
  const first = k1s.find(needsReview);
  if (review && first && !needsReview(selectedK1())) selectK1(first.file_id);
  else renderList();
  $('k1-list').scrollTop = 0;
}
$('filter-all').addEventListener('click', () => setFilter(false));
$('filter-review').addEventListener('click', () => setFilter(true));
$('show-empty').addEventListener('change', () => renderDetail());

// The last edit must be in the file, also one still being typed.
async function saveWork() {
  const typing = document.activeElement;
  if (typing && typing.dataset.key) typing.blur();
  await saves;
  $('save-link').click();
  $('save-status').textContent = 'Your work was sent to the browser\'s downloads.';
}
$('btn-save-work').addEventListener('click', saveWork);
$('k1-search').addEventListener('input', () => renderList());
$('k1-sort').addEventListener('change', () => { sortList($('k1-sort').value); renderList(); });
$('btn-shortcuts').addEventListener('click', () => $('shortcuts').showModal());
$('btn-close-shortcuts').addEventListener('click', () => $('shortcuts').close());

document.addEventListener('keydown', e => {
  if (screen !== 'review' || $('shortcuts').open) return null;
  const run = action => { e.preventDefault(); return action(); };
  if (e.altKey && !e.ctrlKey && !e.metaKey) {
    if (e.key === 'ArrowDown') return run(() => openNeighbour(1));
    if (e.key === 'ArrowUp') return run(() => openNeighbour(-1));
    if (e.code === 'KeyW') return run(() => goToWarning(1));
    if (e.code === 'KeyR' && !selectedK1().problems.length) return run(() => {
      // Leave the open field first, so its text is saved before the mark is set.
      if (document.activeElement && document.activeElement.dataset.key) document.activeElement.blur();
      return setReviewed(!selectedK1().reviewed);
    });
  }
  const ctrl = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase();
  if (ctrl === 's') return run(saveWork);
  if (ctrl === 'z') {
    // Text still being typed has its own undo in the browser.
    const typing = document.activeElement;
    const isText = typing && ['INPUT', 'TEXTAREA'].includes(typing.tagName) && !typing.readOnly;
    if (isText && (typing.dataset.shown === undefined || typing.value.trim() !== typing.dataset.shown)) return null;
    return run(undo);
  }
  return null;
});

$('btn-to-export').addEventListener('click', async () => {
  await saves;   // the last edit must be in the file
  const readable = k1s.filter(k => !k.problems.length).length;
  const open = k1s.filter(needsReview).length;
  $('export-summary').textContent = `${plural(readable, 'K-1')} ready to export.`;
  showMessage('export-warning', open
    ? `${plural(open, 'K-1')} still ${open === 1 ? 'needs' : 'need'} review. The Warnings sheet lists what to check.` : '');
  if (exportChoice.picked === null) {
    // "Let me choose" starts from what the default shows; ID numbers start
    // ticked, because leaving them out has to be a decision.
    exportChoice.picked = new Set(FIELDS.filter(f => f.is_id || k1s.some(k => {
      return [fieldOf(k, f) || {}].flat().some(v => v.value);
    })).map(f => f.key));
  }
  renderExport();
  showScreen('export');
});

// ── Compare with last year ──
let comparison = null;

function compareRowsHtml(pair) {
  const rows = pair.rows.filter(r => !$('compare-changes').checked || !r.same);
  if (!rows.length) return '<p class="nothing">Nothing is different.</p>';
  return `<table><thead><tr><th>On the form</th><th>Field</th><th class="amount">Last year ${escapeHtml(pair.last_year)}</th>
    <th class="amount">This year ${escapeHtml(pair.year)}</th><th class="amount">Change</th><th>Note</th></tr></thead><tbody>${
  rows.map(r => `<tr${r.note ? ' class="noted"' : ''}><td>${escapeHtml(r.item)}</td><td>${escapeHtml(r.name)}</td>
    <td class="amount">${escapeHtml(r.last || BLANK)}</td><td class="amount">${escapeHtml(r.now || BLANK)}</td>
    <td class="amount">${escapeHtml(r.change)}</td><td>${escapeHtml(r.note)}</td></tr>`).join('')}</tbody></table>`;
}

function unmatchedHtml(title, list) {
  return !list.length ? '' : `<section class="unmatched"><h2>${title} (${list.length})</h2><ul>${list.map(k => `<li>
    <strong>${escapeHtml(k.partner || 'Partner name missing')}</strong>, ${escapeHtml(k.partnership || 'partnership name missing')}${
    k.year ? `, ${escapeHtml(k.year)}` : ''}. ${escapeHtml(k.reason)}</li>`).join('')}</ul></section>`;
}

function renderCompare() {
  const c = comparison;
  $('btn-compare-close').hidden = !c;
  $('compare-switch').hidden = !c || !c.pairs.length;
  $('btn-compare-open').textContent = c ? 'Open another file' : "Open last year's saved work";
  $('compare-summary').textContent = !c
    ? 'Open the file you saved with "Save my work" last year. K-1s are matched by partnership EIN and partner SSN or TIN, never by name alone.'
    : `${plural(c.pairs.length, 'K-1')} matched, ${c.only_now.length} only this year, ${c.only_last.length} only last year.${
      c.pairs.length ? ' The Excel file now gets a Compare tab.' : ''}`;
  $('compare-list').innerHTML = !c ? '' : unmatchedHtml("Only in this year's K-1s", c.only_now)
    + unmatchedHtml("Only in last year's file", c.only_last)
    + c.pairs.map(p => `<section class="pair"><h2>${escapeHtml(p.partner || 'Partner name missing')}</h2>
      <p class="pair-from">${escapeHtml(p.partnership || 'Partnership name missing')}
        <button type="button" class="btn-link" data-show="${escapeHtml(p.id)}">Show this K-1</button></p>
      ${p.notes.map(n => `<p class="note">${escapeHtml(n)}</p>`).join('')}${compareRowsHtml(p)}</section>`).join('');
}

async function askCompare(options) {
  showMessage('compare-error', '');
  try {
    const resp = await fetch('/compare', options);
    const answer = await resp.json();
    if (resp.ok) comparison = answer;
    else showMessage('compare-error', answer.error);
  } catch {
    showMessage('compare-error', NOT_RESPONDING);
  }
  renderCompare();
}
$('btn-to-compare').addEventListener('click', async () => {
  await saves;
  await askCompare();      // worked out again, so corrections count
  showScreen('compare');
});
$('btn-compare-back').addEventListener('click', () => showScreen('review'));
$('btn-compare-open').addEventListener('click', () => $('compare-input').click());
$('btn-compare-close').addEventListener('click', () => askCompare({ method: 'DELETE' }));
$('compare-changes').addEventListener('change', renderCompare);
$('compare-input').addEventListener('change', e => {
  const file = e.target.files[0];
  e.target.value = '';
  return file && askCompare({ method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
});
$('compare-list').addEventListener('click', e => {
  const button = e.target.closest('[data-show]');
  if (!button) return;
  showScreen('review');
  setFilter(false);
  selectK1(button.dataset.show);
});

// ── Export ─────────────────────────────────────────────────────
// Kept until "Start over", also while going back and reading other files.
const freshChoice = () => ({ layout: 'sheet', show: 'filled', picked: null });
let exportChoice = freshChoice();
let countsAsked = 0;

async function renderExport() {
  const { layout, show, picked } = exportChoice;
  for (const value of ['sheet', 'tabs', 'files']) $(`layout-${value}`).checked = value === layout;
  for (const value of ['filled', 'all', 'choose']) $(`show-${value}`).checked = value === show;
  FIELDS.forEach(f => { $(`pick-${f.key}`).checked = picked.has(f.key); });
  $('field-picker').hidden = show !== 'choose';

  const query = `?layout=${layout}&show=${show}`
    + (show === 'choose' ? `&fields=${FIELDS.filter(f => picked.has(f.key)).map(f => f.key).join(',')}` : '');
  $('download-link').setAttribute('href', `/export${query}`);
  $('csv-link').setAttribute('href', `/export/csv${query}`);
  $('print-link').setAttribute('href', `/print${query}`);
  $('download-link').textContent = layout === 'files' ? 'Download zip' : 'Download Excel';

  const asked = ++countsAsked;
  let counts;
  try {
    counts = await request(`/export/counts${query}`);
  } catch {
    counts = null;
  }
  if (asked !== countsAsked) return;   // a newer choice is on its way
  $('export-counts').textContent = counts
    ? `${plural(counts.shown, 'field')} visible, ${counts.hidden} hidden` : NOT_RESPONDING;
  $('export-notes').textContent = !counts ? '' : [
    counts.kept.length ? `Still visible because of a warning: ${counts.kept.join(', ')}.` : '',
    counts.left_out.length ? `Left out of the file completely: ${counts.left_out.join(', ')}.` : '',
  ].filter(Boolean).join(' ');
}

$('export-form').addEventListener('change', e => {
  const { name, value, checked, dataset } = e.target;
  if (dataset.pick) exportChoice.picked[checked ? 'add' : 'delete'](dataset.pick);
  else exportChoice[name] = value;
  return renderExport();
});
$('btn-select-all').addEventListener('click', () => {
  exportChoice.picked = new Set(FIELDS.map(f => f.key));
  return renderExport();
});
$('btn-clear-fields').addEventListener('click', () => {
  exportChoice.picked = new Set();
  return renderExport();
});

$('btn-back').addEventListener('click', () => showScreen('review'));

$('btn-start-over').addEventListener('click', async () => {
  try {
    await request('/reset', { method: 'POST' });
  } catch { /* the next upload resets again and reports any problem */ }
  selectedFiles = [];
  filesRead = null;
  if (openedWork) showPdfPane(true);
  openedWork = false;
  exportChoice = freshChoice();
  fileNames = {};
  k1s = [];
  selectedId = null;
  drawnId = null;
  for (const id of ['page-view', 'k1-detail', 'k1-list']) $(id).innerHTML = '';
  $('k1-search').value = '';
  comparison = null;
  renderCompare();
  place = null;
  showMessage('upload-error', '');
  showMessage('upload-note', '');
  renderFileList();
  showScreen('upload');
});
