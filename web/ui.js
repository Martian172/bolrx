// Small helpers: safe HTML, server calls, messages and dialogs.
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const put = v => v instanceof Safe ? v.s : Array.isArray(v) ? v.map(put).join('') : v === null || v === undefined || v === false ? '' : String(v).replace(/[&<>"']/g, c => ESC[c]);
/** Everything placed in the template is escaped unless it came from html`` itself. */
export const html = (parts, ...vals) => new Safe(parts.reduce((out, p, i) => out + put(vals[i - 1]) + p));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const PATHS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>', people: '<circle cx="9" cy="8" r="3.500"/><path d="M2.500 20a6.500 6.500 0 0 1 13 0M16 4.800a3.500 3.500 0 0 1 0 6.400M18 14.200a6.500 6.500 0 0 1 3.500 5.800"/>',
  page: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/>', gear: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>', edit: '<path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4"/>',
  rx: '<path d="M4 12h13M12 6l6 6-6 6"/>', print: '<path d="M7 9V3h10v6M7 18H4v-8h16v8h-3M7 14h10v7H7z"/>', chat: '<path d="M4 5h16v11H10l-5 4v-4H4z"/>',
  bin: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', plus: '<path d="M12 5v14M5 12h14"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', send: '<path d="M4 12l16-8-6 16-3-6z"/>',
  down: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>', up: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>', check: '<path d="M5 12l5 5 9-10"/>', pause: '<path d="M8 5v14M16 5v14"/>', play: '<path d="M7 5l12 7-12 7z"/>', redo: '<path d="M19 12a7 7 0 1 1-2-5l2 2M19 4v5h-5"/>', insert: '<path d="M14 4h6v16h-6M4 12h10M10 8l4 4-4 4"/>',
  search: '<circle cx="11" cy="11" r="6.500"/><path d="M16 16l4.500 4.500"/>', queue: '<circle cx="8" cy="7" r="3"/><path d="M2.500 19a5.500 5.500 0 0 1 11 0M16 7h5M16 12h5M17 17h4"/>', more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>', lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  warn: '<path d="M12 4L2.500 20h19zM12 10v4.500M12 17.200h.01"/>', money: '<path d="M7 4h11M7 8.500h11M7 4h3.500a4.500 4.500 0 0 1 0 9H7l7.500 7.500"/>', chart: '<path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>', bed: '<path d="M3 5v14M3 15h18v4M21 15v-2a3 3 0 0 0-3-3h-7v5"/><circle cx="7" cy="11" r="1.800"/>',
  left: '<path d="M14.500 6l-6 6 6 6"/>', right: '<path d="M9.500 6l6 6-6 6"/>', down: '<path d="M6 9.500l6 6 6-6"/>', back: '<path d="M10 6l-6 6 6 6M4 12h16"/>', cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>', clock: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>',
  phone: '<path d="M5 4h4l2 5-2.500 1.500a11 11 0 0 0 5 5L15 13l5 2v4a1.500 1.500 0 0 1-1.600 1.500A16 16 0 0 1 3.500 5.600 1.500 1.500 0 0 1 5 4z"/>', heart: '<path d="M12 20S3.500 15 3.500 9A4.500 4.500 0 0 1 12 7a4.500 4.500 0 0 1 8.500 2c0 6-8.500 11-8.500 11z"/><path d="M6.500 12H10l1.500-3 2 5 1-2h3"/>',
  file: '<path d="M20 11.500l-8 8a5 5 0 0 1-7-7l8.500-8.500a3.300 3.300 0 0 1 4.700 4.700L10 17a1.700 1.700 0 0 1-2.400-2.400l7-7"/>', draw: '<path d="M3 17c3-8 6-10 7-8s-4 8-1 8 4-6 7-6 0 6 5 5"/>', food: '<path d="M7 3v18M4 3v5a3 3 0 0 0 6 0V3M17 21v-7M17 14c-2.500 0-3.500-2-3.500-5S15 3 17 3z"/>', star: '<path d="M12 3.500l2.600 5.500 6 .8-4.400 4.200 1.100 6L12 17l-5.300 3 1.100-6L3.400 9.800l6-.8z"/>',
  up1: '<path d="M7 11v9H4v-9zM7 11l4-7.500a2.200 2.200 0 0 1 2.200 2.700L12.500 9H18a2 2 0 0 1 2 2.400l-1.300 7A2 2 0 0 1 16.700 20H7"/>', down1: '<path d="M17 13V4h3v9zM17 13l-4 7.500a2.200 2.200 0 0 1-2.200-2.700l.7-2.800H6a2 2 0 0 1-2-2.400l1.300-7A2 2 0 0 1 7.300 4H17"/>',
  quote: '<path d="M10 7c-3.500 1-5 3-5 6.500V17h5v-5H7.500M20 7c-3.500 1-5 3-5 6.500V17h5v-5h-2.500"/>', pop: '<rect x="3.500" y="5" width="17" height="14" rx="2"/><rect x="12" y="12" width="6" height="4.500" rx="1"/>', grip: '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" stroke-width="2.600"/>', help: '<circle cx="12" cy="12" r="8.500"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.7.300-1 .8-1 1.700M12 16.500h.01"/>',
  spark: '<path d="M11 4l1.800 5.200L18 11l-5.200 1.800L11 18l-1.800-5.200L4 11l5.200-1.800zM19 15.500v5M16.500 18h5"/>', wa: '<path d="M4 20l1.200-4A8.500 8.500 0 1 1 8.500 19zM9 8.500c0 4 2.500 6.500 6.500 6.500v-2l-2-1-1 1a5 5 0 0 1-2-2l1-1-1-2z"/>',
};
export const icon = name => new Safe(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${PATHS[name] || ''}</svg>`);

export async function api(method, path, body) {
  const audio = body instanceof Blob, text = body && !audio ? JSON.stringify(body) : undefined;
  let res;
  try {
    res = await fetch('/api' + path, { method, headers: { 'x-bolrx': '1', ...(body && !audio ? { 'content-type': 'application/json' } : {}) }, body: audio ? body : text, keepalive: !!text && text.length < 50000 });
  } catch { throw Object.assign(new Error(location.hostname === 'localhost' ? 'BolRx is not running. Start it again; what you typed is still here.' : 'BolRx could not be reached. Check your internet; what you typed is still here.'), { offline: true }); }
  const data = await res.json().catch(() => null);
  if (res.ok) return data;
  const d = data?.detail;
  if (data?.kind === 'locked') dispatchEvent(new Event('locked'));
  throw Object.assign(new Error(typeof d === 'string' ? d : Array.isArray(d) ? 'Please check what you entered.' : 'Something went wrong in the app. Try again.'), { kind: data?.kind, status: res.status });
}

let hide;
export function toast(text, undo, label = 'Undo') {
  const el = $('#toast');
  el.innerHTML = html`<span>${text}</span>${undo ? html`<button class="link">${label}</button>` : ''}`;
  if (undo) $('button', el).onclick = () => { el.hidePopover(); Promise.resolve(undo()).catch(fail); };
  if (el.matches(':popover-open')) el.hidePopover();
  el.showPopover(); // the top layer, so it is seen above open dialogs too
  clearTimeout(hide);
  hide = setTimeout(() => el.hidePopover(), undo ? 8000 : 3800);
}
export const fail = e => { console.error(e); toast(e.message); };

/** Opens a dialog. Resolves with the pressed button's value, or '' when dismissed. `ready` can wire up the contents. */
export function dialog(content, ready) {
  const d = $('#dialog');
  d.innerHTML = html`<form method="dialog">${content}</form>`;
  d.returnValue = '';
  d.showModal();
  ready?.(d);
  return new Promise(done => { d.onclose = () => done(d.returnValue); d.onclick = e => { if (e.target === d) d.close(''); }; });
}
export const confirmBox = (title, text, yes) => dialog(html`<h2>${title}</h2><p>${text}</p><div class="row end"><button value="">Cancel</button><button value="yes" class="danger">${yes}</button></div>`).then(v => v === 'yes');

/** Typed value from a small form dialog, or null when dismissed. */
export const formBox = (content, ready) => dialog(content, ready).then(v => v === 'ok' ? Object.fromEntries(new FormData($('#dialog form'))) : null);

/* One small floating list, used for menus and for suggestions while typing. */
const pop = () => $('#pop');
let popFor = null;
export function closePop() { popFor = null; const p = pop(); if (p.matches(':popover-open')) p.hidePopover(); }
function openPop(at, content) {
  const p = pop(), r = at.getBoundingClientRect();
  p.innerHTML = content;
  if (!p.matches(':popover-open')) p.showPopover();
  const w = Math.max(p.offsetWidth, at.matches('input') ? Math.min(r.width, 420) : 0), h = p.offsetHeight;
  p.style.minWidth = at.matches('input') ? Math.min(r.width, 420) + 'px' : '';
  p.style.left = Math.max(8, Math.min(at.matches('input') ? r.left : r.right - w, innerWidth - w - 8)) + 'px';
  p.style.top = (r.bottom + h + 8 > innerHeight && r.top > h ? r.top - h - 4 : r.bottom + 4) + 'px';
  popFor = at;
}
export function menu(at, items) {
  if (popFor === at) return closePop();
  items = items.filter(Boolean);
  openPop(at, html`${items.map((x, i) => html`<button type="button" role="menuitem" data-i="${i}" class="${x.danger ? 'bad' : ''}">${icon(x.icon)} ${x.name}</button>`)}`);
  pop().onclick = e => { const b = e.target.closest('button'); if (!b) return; closePop(); Promise.resolve(items[b.dataset.i].run()).catch(fail); };
  $('button', pop()).focus();
}
const units = q => { const m = q.match(/^(\d+)\s*([a-z]*)$/i); return m ? ['days', 'weeks', 'months', 'years'].map(u => `${m[1]} ${m[1] === '1' ? u.slice(0, -1) : u}`).filter(x => x.toLowerCase().includes(m[2].toLowerCase())) : null; };
const LOCAL = {
  dose: ['1 tablet', '½ tablet', '2 tablets', '1 capsule', '5 ml', '10 ml', '2 puffs', '2 drops', '1 sachet', 'Apply thin layer'],
  frequency: ['1-0-1', '1-1-1', '1-0-0', '0-0-1', '0-1-0', '1-1-1-1', 'Every 6 hours', 'Every 8 hours', 'Once a week', 'Alternate days', 'Only if needed'],
  timing: ['After food', 'Before food', 'With food', 'Empty stomach', 'At bedtime'], duration: ['3 days', '5 days', '7 days', '10 days', '14 days', '1 month', '3 months', 'Continue'],
  since: ['Today', '2 days', '3 days', '1 week', '2 weeks', '1 month', '6 months', '1 year'],
};
let asked = 0, items = [], at = -1;
/** Suggestions for any input with data-suggest. Picking sends a "pick" event with the row. */
export async function suggest(el) {
  const kind = el.dataset.suggest, q = el.value.trim(), me = ++asked;
  if (LOCAL[kind]) {
    const all = (['duration', 'since'].includes(kind) && units(q)) || LOCAL[kind];
    items = (all.some(x => x === q) ? [] : all.filter(x => x.toLowerCase().includes(q.toLowerCase()) || units(q))).map(name => ({ name }));
  } else {
    await new Promise(r => setTimeout(r, q ? 90 : 0));
    if (me !== asked) return;
    const got = await api('GET', `/suggest?kind=${kind}&q=${encodeURIComponent(q)}`).catch(() => []);
    if (me !== asked || document.activeElement !== el) return;
    items = got.filter(x => x.name !== q).slice(0, q ? 12 : 5);
  }
  at = -1;
  if (!items.length) return closePop();
  openPop(el, html`${items.map((x, i) => html`<button type="button" tabindex="-1" data-i="${i}">${x.name}${x.code || x.what ? html`<small>${x.code || x.what}</small>` : ''}${x.mine && x.frequency ? html`<small>${[x.frequency, x.duration].filter(Boolean).join(', ')}</small>` : ''}</button>`)}`);
  pop().onpointerdown = e => { const b = e.target.closest('button'); if (!b) return; e.preventDefault(); pick(el, items[b.dataset.i]); };
  pop().onclick = null;
}
function pick(el, item) { closePop(); el.value = item.name; el.dispatchEvent(new CustomEvent('pick', { bubbles: true, detail: item })); }
addEventListener('keydown', e => {
  if (!popFor || !pop().matches(':popover-open')) return;
  const input = popFor.matches('input'), list = $$('button', pop());
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); popFor.focus(); return closePop(); }
  if (e.key === 'Tab') return closePop();
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    if (!input) at = list.indexOf(document.activeElement);
    at = (at + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length;
    if (input) { list.forEach((b, i) => b.classList.toggle('on', i === at)); list[at].scrollIntoView({ block: 'nearest' }); } else list[at].focus();
  } else if (e.key === 'Enter' && input && at >= 0) { e.preventDefault(); e.stopImmediatePropagation(); pick(popFor, items[at]); }
}, true);
addEventListener('focusin', e => { if (e.target.dataset?.suggest) suggest(e.target).catch(fail); else if (popFor && !pop().contains(e.target)) closePop(); });
addEventListener('pointerdown', e => { if (popFor && !pop().contains(e.target) && !popFor.contains(e.target)) closePop(); }, true);
addEventListener('scroll', e => { if (popFor && !pop().contains(e.target)) closePop(); }, true);

/** Shows note text: "- " lines become a list, **bold** becomes bold. */
export function prose(text) {
  const bold = line => line.split(/\*\*(.+?)\*\*/g).map((x, i) => i % 2 ? html`<b>${x}</b>` : x);
  const out = []; let items = [];
  const close = () => { if (items.length) out.push(html`<ul>${items}</ul>`); items = []; };
  for (const line of text.split('\n')) {
    const m = line.match(/^\s*[-*•]\s+(.*)/);
    if (m) items.push(html`<li>${bold(m[1])}</li>`); else { close(); if (line.trim()) out.push(html`<p>${bold(line)}</p>`); }
  }
  close();
  return out;
}

export const clock = ms => { const s = Math.floor(ms / 1000), h = Math.floor(s / 3600); return `${h ? h + ':' : ''}${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
export const day = t => {
  const d = new Date(t), gap = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(t).setHours(0, 0, 0, 0)) / 864e5);
  return gap === 0 ? 'Today' : gap === 1 ? 'Yesterday' : d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', ...(gap > 300 ? { year: 'numeric' } : {}) });
};
/** The same, for use inside a sentence: "added today". */
export const dayIn = t => day(t).replace(/^(Today|Yesterday)/, x => x.toLowerCase());
/** The real date, for anything printed: a paper must never say "today". */
export const dated = t => nice(new Date(t).toLocaleDateString('en-CA'));
export const time = t => new Date(t).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
export const money = n => '₹' + Number(n || 0).toLocaleString('en-IN');
export const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const plus = (day, n) => { const d = new Date(day + 'T12:00'); d.setDate(d.getDate() + n); return iso(d); };
export const nice = (day, long) => day ? new Date(day + 'T12:00').toLocaleDateString('en-IN', long ? { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' } : { day: 'numeric', month: 'short', year: 'numeric' }) : '';
export const slot = t => t ? new Date('2000-01-01T' + t).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '';
export const initials = n => (n || '?').replace(/^dr\.?\s+/i, '').split(/\s+/).slice(0, 2).map(x => x[0]?.toUpperCase()).join('');
export const about = p => [p.age && (/\D/.test(p.age) ? p.age : p.age + ' yrs'), p.sex].filter(Boolean).join(', ');
export async function copyText(text) { try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Copying was blocked by the browser. Select the text and press Ctrl+C.'); } }
export function save(name, blob) { const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
export const debounce = (fn, ms) => { let t, last; const f = (...a) => { last = a; clearTimeout(t); t = setTimeout(() => { t = null; fn(...last); }, ms); }; f.now = () => { if (t) { clearTimeout(t); t = null; return fn(...last); } }; return f; };
