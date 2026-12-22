const $ = id => document.getElementById(id);

const SCREENS = ['upload', 'review', 'export'];

function showScreen(name) {
  SCREENS.forEach(s => {
    $(`screen-${s}`).hidden = s !== name;
    const step = $(`step-${s}`);
    if (s === name) step.setAttribute('aria-current', 'step');
    else step.removeAttribute('aria-current');
    step.classList.toggle('done', SCREENS.indexOf(s) < SCREENS.indexOf(name));
  });
  $(`screen-${name}`).querySelector('h1').focus();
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
  $('btn-process').textContent = `Read ${plural(selectedFiles.length, 'PDF')}`;
}

// Same name, size and date: the same file chosen twice. Two different K-1s that
// share only a name (from different folders) are both kept.
const isSameFile = (a, b) =>
  a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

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

async function readPdfs() {
  showMessage('upload-error', '');
  showMessage('upload-note', '');
  $('upload-picker').hidden = true;
  $('upload-progress').hidden = false;
  $('progress-text').textContent = 'Opening the PDFs';
  $('progress-list').innerHTML = '';
  $('progress-bar').value = 0;
  try {
    await request('/reset', { method: 'POST' });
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
      openReview();
    }
  } catch (error) {
    showMessage('upload-error', error.message);
  }
  $('upload-progress').hidden = true;
  $('upload-picker').hidden = false;
}

$('btn-process').addEventListener('click', readPdfs);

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
let outcomes = new Map();     // input id -> 'saved' | 'rejected', for the selected K-1

const needsReview = k => k.notes.length > 0 || k.problems.length > 0;
const selectedK1 = () => k1s.find(k => k.file_id === selectedId);

function fileName(k) {
  return fileNames[k.file_id.split(':')[0]] || (k.source_file || '').split(/[\\/]/).pop() || 'Unknown file';
}
const partnerTitle = k => k.partner_name || (k.problems.length ? fileName(k) : 'Partner name missing');

function statusOf(k) {
  if (k.problems.length) return { text: 'Could not be read', kind: 'error' };
  if (k.notes.length) return { text: 'Needs review', kind: 'warning' };
  return { text: 'No warnings', kind: 'done' };
}

async function loadPreview() {
  k1s = await request('/preview');
}

function openReview() {
  onlyReview = false;
  $('show-empty').checked = false;
  selectK1(k1s[0].file_id);
  const failed = k1s.filter(k => k.problems.length);
  showMessage('review-alert', failed.length
    ? `${plural(failed.length, 'K-1')} could not be read: ${[...new Set(failed.map(fileName))].join(', ')}` : '');
  $('check-banner').hidden = !k1s.some(k => k.calibrated === false);
  showScreen('review');
}

function selectK1(id) {
  // Leave the open field first, so its text is saved to the K-1 it belongs to.
  if ($('k1-detail').contains(document.activeElement)) document.activeElement.blur();
  selectedId = id;
  addingCode = new Set();
  outcomes = new Map();
  renderList();
  renderDetail();
  $('k1-detail').scrollTop = 0;
}

function renderList() {
  $('filter-all').textContent = `All (${k1s.length})`;
  $('filter-review').textContent = `Needs review (${k1s.filter(needsReview).length})`;
  $('filter-all').setAttribute('aria-pressed', String(!onlyReview));
  $('filter-review').setAttribute('aria-pressed', String(onlyReview));
  // The open K-1 stays listed after its last warning is fixed, until another is opened.
  const listed = k1s.filter(k => !onlyReview || needsReview(k) || k.file_id === selectedId);
  $('k1-list').innerHTML = listed.map(k => {
    const status = statusOf(k);
    const count = k.notes.length ? `<span class="k1-count">${plural(k.notes.length, 'warning')}</span>` : '';
    return `
    <li><button type="button" class="k1-item" id="k1-${escapeHtml(k.file_id)}" data-id="${escapeHtml(k.file_id)}"
        ${k.file_id === selectedId ? 'aria-current="true"' : ''}>
      <span class="k1-partner">${escapeHtml(partnerTitle(k))}</span>
      <span class="k1-partnership">${escapeHtml(k.partnership_name || (k.problems.length ? '' : fileName(k)))}</span>
      <span class="k1-status"><span class="chip chip-${status.kind}">${status.text}</span> ${count}</span>
    </button></li>`;
  }).join('') || '<li class="nothing">No K-1s need review.</li>';
}

const noteHtml = text => `<p class="note">${escapeHtml(text)}</p>`;

// One editable value. data-shown is what the server holds: only a real change
// from it is ever saved.
function valueHtml(field, fv, id, extra = '', label = '') {
  const value = String(fv.value || '').trim();
  const outcome = outcomes.get(id);
  const state = outcome === 'rejected' ? 'rejected'
    : fv.corrected ? 'corrected' : fv.confidence === 'low' ? 'check' : '';
  const attrs = `id="${id}" data-key="${field.key}" data-shown="${escapeHtml(value)}" ${extra}
    class="value ${field.text ? '' : 'amount'} ${state} ${outcome === 'saved' ? 'saved' : ''}"
    aria-label="${escapeHtml(label)}" placeholder="${BLANK}" autocomplete="off" spellcheck="false"`;
  const input = field.text
    ? `<textarea rows="1" ${attrs} ${field.editable ? '' : 'readonly'}>${escapeHtml(value)}</textarea>`
    : `<input type="text" ${attrs} value="${escapeHtml(value)}" />`;
  return input + (VALUE_NOTES[state] ? `<span class="value-note ${state}">${VALUE_NOTES[state]}</span>` : '');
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

function fieldHtml(k, field, showEmpty) {
  const fv = field.key === 'tax_year' ? { value: k.tax_year === 'unknown' ? '' : k.tax_year } : k.fields[field.key];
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
    <div class="field-notes">${notes.map(n => noteHtml(n.message)).join('')}</div>
  </div>`;
}

function detailHtml(k) {
  const status = statusOf(k);
  const facts = [k.partnership_name, fileName(k)].filter(Boolean).map(escapeHtml).join(' · ');
  const head = `<header class="detail-head">
    <h2>${escapeHtml(partnerTitle(k))}</h2>
    <p>${facts}</p>
    <span class="chip chip-${status.kind}">${status.text}</span>
  </header>`;
  if (k.problems.length) return head + k.problems.map(p => `<p class="message message-error">${escapeHtml(p)}</p>`).join('');

  const showEmpty = $('show-empty').checked;
  const general = k.notes.filter(n => !n.field && !n.group).map(n => noteHtml(n.message)).join('');
  return head + (general ? `<div class="group-notes">${general}</div>` : '') + GROUPS.map(g => {
    const rows = FIELDS.filter(f => f.group === g.id).map(f => fieldHtml(k, f, showEmpty)).join('');
    const notes = k.notes.filter(n => !n.field && n.group === g.id).map(n => noteHtml(n.message)).join('');
    return `<section class="group" aria-labelledby="group-${g.id}">
      <h3 id="group-${g.id}">${escapeHtml(g.title)}</h3>
      ${notes ? `<div class="group-notes">${notes}</div>` : ''}
      ${rows || '<p class="nothing">Nothing filled in on this K-1.</p>'}
    </section>`;
  }).join('');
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

$('btn-to-export').addEventListener('click', async () => {
  await saves;   // the last edit must be in the file
  const readable = k1s.filter(k => !k.problems.length).length;
  const open = k1s.filter(needsReview).length;
  $('export-summary').textContent = `${plural(readable, 'K-1')} ready to export.`;
  showMessage('export-warning', open
    ? `${plural(open, 'K-1')} still ${open === 1 ? 'needs' : 'need'} review. The Warnings sheet lists what to check.` : '');
  showScreen('export');
});

// ── Export ─────────────────────────────────────────────────────
$('btn-back').addEventListener('click', () => showScreen('review'));

$('btn-start-over').addEventListener('click', async () => {
  try {
    await request('/reset', { method: 'POST' });
  } catch { /* the next upload resets again and reports any problem */ }
  selectedFiles = [];
  fileNames = {};
  k1s = [];
  selectedId = null;
  drawnId = null;
  showMessage('upload-error', '');
  showMessage('upload-note', '');
  renderFileList();
  showScreen('upload');
});
