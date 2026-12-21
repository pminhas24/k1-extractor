// Runs static/js/app.js in a minimal fake page (Node built-ins only).
// stdin:  {preview: [...], options: [...], files: ["a.pdf"], edits: [{key, rid, text}], rejectEdits}
// stdout: {tableHtml, cells: [{key, rid, text, style}], posts: [...], fileList: [...], progressHtml}
// Each edit focuses a cell, optionally replaces its text (text: null = click away
// without typing) and blurs it. The fake /edit applies nothing; it only records.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const posts = [];

const unescape = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>')
  .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');

class Element {
  constructor(id) {
    this.id = id; this.dataset = {}; this.style = {}; this.children = [];
    this.listeners = {}; this.html = ''; this.textContent = ''; this.cells = [];
    this.classList = { add() {}, remove() {} };
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  async fire(type, event = {}) { for (const fn of this.listeners[type] || []) await fn(event); }
  appendChild(child) { this.children.push(child); }
  get innerHTML() { return this.html; }
  set innerHTML(html) {
    this.html = html; this.children = [];
    this.cells = [...html.matchAll(/<td ([^>]*)>([\s\S]*?)<\/td>/g)].map(([, attrs, body]) => {
      const cell = new Element();
      cell.editable = attrs.includes('contenteditable="true"');
      cell.dataset.rid = attrs.match(/data-rid="([^"]*)"/)[1];
      cell.dataset.key = attrs.match(/data-key="([^"]*)"/)[1];
      cell.textContent = unescape(body);
      return cell;
    });
  }
  querySelectorAll() { return this.cells.filter(c => c.editable); }
  querySelector(sel) {
    const [, rid, key] = sel.match(/data-rid="([^"]*)"\]\[data-key="([^"]*)"/);
    return this.cells.find(c => c.dataset.rid === rid && c.dataset.key === key);
  }
}

const elements = {};
const document = {
  getElementById: id => (elements[id] ||= new Element(id)),
  createElement: () => new Element(),
  querySelector: () => null,      // no filter checkbox: every column is visible
  querySelectorAll: () => [],
};

async function fetch(url, opts = {}) {
  let body = {};
  if (url === '/preview') body = input.preview || [];
  if (url === '/upload') body = { file_ids: (input.files || []).map((_, i) => `f${i}`) };
  if (url === '/edit') posts.push(JSON.parse(opts.body));
  const ok = !(url === '/edit' && input.rejectEdits);
  return { ok, json: async () => JSON.parse(JSON.stringify(body)) };
}

const context = vm.createContext({
  document, fetch, console, window: { FIELD_OPTIONS: input.options || [] },
  FormData: class { append() {} }, setInterval: () => 0, clearInterval() {},
});
vm.runInContext(
  fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'js', 'app.js'), 'utf8'), context);

(async () => {
  if (input.files) {
    await elements['file-input'].fire('change', { target: { files: input.files.map(name => ({ name })) } });
    await elements['btn-process'].fire('click');
  }
  await elements['btn-to-preview'].fire('click');
  const table = elements['table-container'];
  for (const { key, rid = 0, text } of input.edits || []) {
    const cell = table.querySelector(`[data-rid="${rid}"][data-key="${key}"]`);
    await cell.fire('focus');
    if (text !== null) cell.textContent = text;
    await cell.fire('blur');
  }
  console.log(JSON.stringify({
    posts,
    tableHtml: table.innerHTML,
    cells: table.cells.map(c => ({ key: c.dataset.key, rid: c.dataset.rid, text: c.textContent, style: c.style })),
    fileList: elements['file-list'].children.map(c => c.textContent),
    progressHtml: elements['progress-list'].children.map(c => c.innerHTML),
  }));
})();
