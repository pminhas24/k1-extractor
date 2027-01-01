// Runs the real page (templates/index.html) and static/js/app.js under Node.
// stdin:  {html, preview: [...], files: [...], failing: {url: status | "offline"}, steps: [[action, ...args]]}
// stdout: the state of the page after the steps (see `report` below).
//
// The fake server applies /edit the way app.py does for plain values, so what
// the page shows after a save really comes back from /preview.
// Steps:  ["start"] choose the files and read them;  ["edit", id, text] focus a
// field, type (null = nothing) and click away;  ["type", id, text] the same
// without leaving;  ["blur", id];  ["key", id, key];  ["click", id];  ["check", id, on];  ["pick", id] tick or choose;
// (stopWaiting: report at once, with a save still unfinished.)
// ["choose", [files]];  ["drop", [files]];  ["remove", index];  ["pointer", "down" | "up"];  ["settle"].
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { openPage } = require('./fake_page.js');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const files = (input.files || ['demo.pdf']).map(f => (typeof f === 'string' ? { name: f } : f))
  .map(f => ({ size: 2048, lastModified: 1, ...f }));
const preview = input.preview || [];
const failing = input.failing || {};
const posts = [], requests = [];
let uploads = 0;

const page = openPage(input.html);
const { document } = page;
const $ = id => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`No element #${id}`);
  return element;
};

function applyEdit({ file_id, field_key, code, occurrence = 0, value }) {
  const k1 = preview.find(k => k.file_id === file_id);
  let fv = k1.fields[field_key];
  if (code) {
    if (!Array.isArray(fv)) fv = k1.fields[field_key] = [];
    let target = fv.filter(mc => mc.code === code)[occurrence];
    if (!target) fv.push(target = { code, confidence: 'high' });
    fv = target;
  }
  const before = { fv, old: { ...fv }, notes: k1.notes, field_key };
  Object.assign(fv, { value, corrected: true, original: fv.original ?? fv.value });
  k1.notes = k1.notes.filter(n => n.field !== field_key);
  (undos[file_id] ||= []).push(before);
  Object.assign(k1, { can_undo: true, reviewed: false });
}

const undos = {};
function applyUndo({ file_id }) {
  const k1 = preview.find(k => k.file_id === file_id);
  const { fv, old, notes, field_key } = undos[file_id].pop();
  for (const key of Object.keys(fv)) delete fv[key];
  Object.assign(fv, old);
  Object.assign(k1, { notes, can_undo: undos[file_id].length > 0, reviewed: false });
  return { field_key };
}

async function fetch(url, opts = {}) {
  requests.push(url);
  if (failing[url] === 'offline') throw new TypeError('Failed to fetch');
  const status = failing[url] || 200;
  let body = {};
  if (url === '/preview') body = preview;
  if (url === '/upload') { uploads++; body = { file_ids: files.map((_, i) => `f${i + 1}`) }; }
  if (url.startsWith('/export/counts')) body = input.counts || { shown: 0, hidden: 0, kept: [], left_out: [] };
  if (url === '/compare') {
    return { ok: status === 200, status, json: async () => (status === 200
      ? (opts.method === 'DELETE' ? null : input.comparison ?? null) : { error: 'This saved-work file is damaged.' }) };
  }
  if (url === '/open') {
    return { ok: status === 200, status, json: async () => (status === 200
      ? { files: { f1: 'saved.pdf' } } : { error: 'This saved-work file is damaged.' }) };
  }
  if (url === '/status') body = Object.fromEntries(files.map((_, i) => [`f${i + 1}`, 'done']));
  if (url === '/edit') {
    posts.push(JSON.parse(opts.body));
    if (status === 200) applyEdit(posts.at(-1));
  }
  if (url === '/undo' && status === 200) body = applyUndo(JSON.parse(opts.body));
  if (url === '/reviewed' && status === 200) {
    const { file_id, reviewed } = JSON.parse(opts.body);
    preview.find(k => k.file_id === file_id).reviewed = reviewed;
  }
  const text = JSON.stringify(body);
  return { ok: status === 200, status, json: async () => JSON.parse(text) };
}

const context = vm.createContext({
  document, fetch, console, window: {},
  FormData: class { append() {} },
  setTimeout: fn => setTimeout(fn, 0),
});
context.window = context;
for (const script of page.scripts) vm.runInContext(script, context);
vm.runInContext(
  fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'js', 'app.js'), 'utf8'), context);

async function settle() {
  while (page.pending.length) await Promise.all(page.pending.splice(0));
}
const tick = () => new Promise(resolve => setTimeout(resolve, 20));

const actions = {
  choose: chosen => $('file-input').fire('change', {
    target: { value: 'x', files: chosen.map(f => ({ size: 2048, lastModified: 1, ...f })) } }),
  openSaved: async name => { await $('saved-input').fire('change', { target: { value: 'x', files: [{ name }] } }); await settle(); },
  openLastYear: async name => { await $('compare-input').fire('change', { target: { value: 'x', files: [{ name }] } }); await settle(); },
  remove: i => $('file-list').querySelectorAll('[data-remove]')[i].click(),
  drop: dropped => document.fire('drop', {
    dataTransfer: { files: dropped.map(f => ({ size: 2048, lastModified: 1, ...f })) } }),
  start: async () => { await actions.choose(files); await $('btn-process').click(); },
  type: (id, text) => { $(id).focus(); if (text !== null) $(id).value = text; },
  edit: async (id, text) => { actions.type(id, text); $(id).blur(); await settle(); },
  blur: id => $(id).blur(),
  key: async (id, key) => { await $(id).fire('keydown', { key }); await settle(); },
  click: id => $(id).click(),
  press: async e => { await document.fire('keydown', { key: '', code: '', ...e }); await settle(); },
  search: async text => { $('k1-search').value = text; await $('k1-search').fire('input'); },
  sort: async by => { $('k1-sort').value = by; await $('k1-sort').fire('change'); },
  pick: async id => {
    const { name, type, value } = $(id).attrs;
    const e = $(id);
    if (type === 'checkbox') e.checked = !e.checked;
    await e.fire('change', { target: { name, value, checked: e.checked, dataset: e.dataset } });
  },
  check: (id, on) => { $(id).checked = on; return $(id).fire('change'); },
  pointer: async way => { await document.fire(`pointer${way}`); await tick(); },
  settle: async () => { await tick(); await settle(); },
};

const isShown = e => { for (; e; e = e.parent) if (e.hidden) return false; return true; };

function report() {
  const detail = $('k1-detail');
  const text = e => e.textContent.replace(/\s+/g, ' ').trim();
  return {
    posts, requests, uploads,
    steps: ['upload', 'review', 'export'].filter(s => !$(`step-${s}`).disabled),
    dialog: $('confirm-clear').open ? text($('confirm-text')) : null,
    processText: text($('btn-process')),
    download: [text($('download-link')), $('download-link').attrs.href],
    exportCounts: [text($('export-counts')), text($('export-notes'))],
    pickerOpen: !$('field-picker').hidden,
    picked: document.querySelectorAll('[data-pick]').filter(e => e.checked).map(e => e.dataset.pick),
    chosen: document.querySelectorAll('[type="radio"]').filter(e => e.checked).map(e => e.id),
    columns: detail.querySelectorAll('.columns').flatMap(c => c.children.map(d => d.querySelectorAll('h3').map(text))),
    warningNav: detail.querySelectorAll('.warning-nav').map(text)[0] || null,
    screen: ['upload', 'review', 'export', 'compare'].find(s => !$(`screen-${s}`).hidden),
    step: document.querySelectorAll('[aria-current="step"]').map(e => e.id),
    focus: document.activeElement && document.activeElement.id,
    messages: Object.fromEntries(['upload-error', 'upload-note', 'check-banner', 'review-alert', 'opened-note',
      'save-status', 'export-summary', 'export-warning'].map(id => [id, isShown($(id)) ? $(id).textContent : null])),
    compare: [$('compare-summary').textContent, $('compare-list').innerHTML, $('compare-error').textContent],
    links: [$('csv-link').attrs.href, $('print-link').attrs.href],
    savesAsked: $('save-link').clicks,
    pickerClicks: $('file-input').clicks,
    fileList: $('file-list').children.map(text),
    fileListHtml: $('file-list').innerHTML,
    progressHtml: $('progress-list').innerHTML,
    list: $('k1-list').children.map(li => ({
      text: text(li), id: li.children[0]?.dataset.id, current: li.children[0]?.attrs['aria-current'] === 'true' })),
    reviewed: text($('reviewed-progress')),
    originals: detail.querySelectorAll('.original').map(text),
    actions: detail.querySelectorAll('.detail-actions').flatMap(d => d.children.map(b => [text(b), b.disabled])),
    filters: [text($('filter-all')), text($('filter-review'))],
    listHtml: $('k1-list').innerHTML,
    detailHtml: detail.innerHTML,
    detailText: text(detail),
    page: { label: text($('page-label')), hint: text($('page-hint')), text: text($('page-view')),
      shown: isShown($('page-view')), src: $('page-view').querySelectorAll('img').map(e => e.attrs.src)[0] || null,
      width: $('page-view').querySelectorAll('.sheet').map(e => e.attrs.style)[0] || null,
      mark: ($('page-view').querySelector('#page-mark') || { attrs: {} }).attrs.style || null },
    groups: detail.querySelectorAll('h3').map(text),
    fields: Object.fromEntries(detail.querySelectorAll('[data-field]').map(row => [row.dataset.field, {
      label: text(row.querySelector('.field-label')),
      flagged: row.classList.contains('flagged'),
      notes: row.querySelectorAll('.note').map(text),
      values: row.querySelectorAll('[data-key]').map(e => ({
        id: e.id, value: e.value, code: e.dataset.code, readOnly: e.readOnly,
        state: ['saved', 'rejected', 'corrected', 'check'].filter(c => e.classList.contains(c)) })),
      valueNotes: row.querySelectorAll('.value-note').map(text).filter(Boolean),
    }])),
  };
}

(async () => {
  for (const [action, ...args] of input.steps || [['start']]) await actions[action](...args);
  if (!input.stopWaiting) await settle();
  console.log(JSON.stringify(report()));
})().catch(error => { console.error(error); process.exit(1); });
