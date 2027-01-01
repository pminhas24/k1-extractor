// A small page for running static/js/app.js under Node with nothing installed:
// it parses the real template and supports only what app.js uses (selectors made
// of a tag, #id, .class and [attr="value"]; bubbling events; focus).
const VOID = new Set(['meta', 'link', 'input', 'br', 'path', 'rect', 'img']);
const ENTITIES = { '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&#34;': '"', '&amp;': '&' };
const decode = s => s.replace(/&(?:lt|gt|quot|amp|#39|#34);/g, m => ENTITIES[m]);
const camel = s => s.replace(/-(\w)/g, (_, c) => c.toUpperCase());

class Element {
  constructor(page, tag) {
    this.page = page; this.tag = tag; this.attrs = {}; this.nodes = []; this.parent = null;
    this.listeners = {}; this.scrollTop = 0; this.checked = false; this.clicks = 0;
    this.open = false; this.scrolledTo = 0;
    this.selectionStart = null; this.selectionEnd = null;
    const own = this;
    this.classList = {
      toggle(name, on) {
        const names = new Set((own.attrs.class || '').split(/\s+/).filter(Boolean));
        if (on) names.add(name); else names.delete(name);
        own.attrs.class = [...names].join(' ');
      },
      contains: name => (own.attrs.class || '').split(/\s+/).includes(name),
    };
  }
  get id() { return this.attrs.id || ''; }
  get tagName() { return this.tag.toUpperCase(); }
  get hidden() { return 'hidden' in this.attrs; }
  set hidden(on) { if (on) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get disabled() { return 'disabled' in this.attrs; }
  set disabled(on) { if (on) this.attrs.disabled = ''; else delete this.attrs.disabled; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  scrollIntoView() { this.scrolledTo++; }
  get readOnly() { return 'readonly' in this.attrs; }
  get dataset() {
    return Object.fromEntries(Object.entries(this.attrs)
      .filter(([k]) => k.startsWith('data-')).map(([k, v]) => [camel(k.slice(5)), v]));
  }
  get value() { return this.typed ?? (this.tag === 'textarea' ? this.textContent : this.attrs.value ?? ''); }
  set value(text) { this.typed = String(text); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  removeAttribute(name) { delete this.attrs[name]; }
  get children() { return this.nodes.filter(n => n instanceof Element); }
  get textContent() { return this.nodes.map(n => (n instanceof Element ? n.textContent : n)).join(''); }
  set textContent(text) { this.nodes = [String(text)]; }
  get innerHTML() { return this.html || ''; }
  set innerHTML(html) {
    // Like Chrome: removing the focused element fires its focusout.
    const active = this.page.document.activeElement;
    if (active && this.contains(active)) active.blur();
    this.html = html; this.nodes = [];
    parse(this.page, html, this);
  }
  contains(other) { for (let e = other; e; e = e.parent) if (e === this) return true; return false; }
  all() { return this.children.flatMap(c => [c, ...c.all()]); }
  matches(selector) {
    const parts = selector.match(/\[[^\]]+\]|[#.]?[\w-]+/g);
    return parts.every(p => {
      if (p[0] === '#') return this.id === p.slice(1);
      if (p[0] === '.') return this.classList.contains(p.slice(1));
      if (p[0] !== '[') return this.tag === p;
      const [, name, value] = p.match(/^\[([\w-]+)(?:="([^"]*)")?\]$/);
      return name in this.attrs && (value === undefined || this.attrs[name] === value);
    });
  }
  querySelectorAll(selector) { return this.all().filter(e => e.matches(selector)); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  closest(selector) { for (let e = this; e; e = e.parent) if (e.matches(selector)) return e; return null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type, event = {}) {
    const full = { target: this, preventDefault() {}, ...event };
    const waiting = [];
    for (let e = this; e; e = e.parent) for (const fn of e.listeners[type] || []) waiting.push(fn(full));
    for (const fn of this.page.document.listeners[type] || []) waiting.push(fn(full));
    return Promise.all(waiting);
  }
  click() { if (this.disabled) return null; this.clicks++; return this.fire('click'); }
  focus() {
    const active = this.page.document.activeElement;
    if (active === this) return;
    if (active) active.blur();
    this.page.document.activeElement = this;
    this.page.pending.push(this.fire('focusin'));
  }
  blur() {
    if (this.page.document.activeElement !== this) return;
    this.page.document.activeElement = null;
    this.page.pending.push(this.fire('focusout'));
  }
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
}

function parse(page, html, root) {
  let parent = root;
  const tokens = /<!--[\s\S]*?-->|<!DOCTYPE[^>]*>|<script[^>]*>([\s\S]*?)<\/script>|<\/([\w-]+)>|<([\w-]+)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*\/?>|([^<]+)/gi;
  let at = 0;
  for (const m of html.matchAll(tokens)) {
    if (m.index !== at) throw new Error(`Bad HTML near: ${html.slice(at, at + 80)}`);
    at = m.index + m[0].length;
    if (m[1] !== undefined) { if (m[1].trim()) page.scripts.push(m[1]); continue; }
    if (m[2]) {
      if (parent.tag !== m[2]) throw new Error(`</${m[2]}> closes <${parent.tag}>`);
      parent = parent.parent;
    } else if (m[3]) {
      const element = new Element(page, m[3]);
      for (const [, name, value] of m[4].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
        element.attrs[name] = decode(value || '');
      }
      element.parent = parent;
      parent.nodes.push(element);
      if (!VOID.has(m[3])) parent = element;
    } else if (m[5]) parent.nodes.push(decode(m[5]));
  }
  if (at !== html.length || parent !== root) throw new Error('Unclosed HTML');
}

function openPage(html) {
  const page = { scripts: [], pending: [] };
  const root = new Element(page, 'root');
  page.document = {
    listeners: {}, activeElement: null,
    getElementById: id => root.all().find(e => e.id === id) || null,
    querySelectorAll: s => root.querySelectorAll(s),
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    fire(type, event = {}) {
      return Promise.all((this.listeners[type] || []).map(fn => fn({ preventDefault() {}, ...event })));
    },
  };
  parse(page, html, root);
  return page;
}

module.exports = { openPage };
