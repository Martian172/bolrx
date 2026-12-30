// The shell: menu, routing, search and what every button press goes through.
import { html, $, $$, icon, api, toast, fail, dialog, closePop, menu, about, suggest } from './ui.js';
import { S, set, pages, acts, changes, inputs, forms, leaving, go, show, avatar, doctor, panelMode, example, desk, manager } from './core.js';
import './queue.js';
import './patients.js';
import './visit.js';
import { drawFloat } from './scribe.js';
import './templates.js';
import './money.js';
import './ward.js';
import { welcome, lockScreen } from './settings.js';
import { signIn, signUp, joinPage, signInAgain } from './online.js';

const MENU = [['queue', 'Queue', 'queue'], ['scribe', 'Scribe', 'mic'], ['patients', 'Patients', 'people'], ['payments', 'Payments', 'money'], ['analytics', 'Analytics', 'chart'], ['ward', 'Ward', 'bed'], ['templates', 'Formats', 'page'], ['settings', 'Settings', 'gear']];
const FOR_DESK = ['queue', 'patients', 'payments', 'settings'], forDesk = () => manager() ? [...FOR_DESK, 'analytics'] : FOR_DESK, menuFor = () => desk() ? MENU.filter(m => forDesk().includes(m[0])) : MENU, myName = () => S.boot.me?.name || doctor().name;
const PARENT = { visit: 'queue', patient: 'patients', format: 'templates' };
function rail(at) {
  at = PARENT[at] || at;
  $('#rail').innerHTML = html`<a class="logo" href="#/queue" aria-label="BolRx, go to the queue"><img src="/icon.svg" alt="" width="38" height="38"><b>BolRx</b></a>${menuFor().map(([k, n, i], j) => html`<a href="#/${k}" class="${j > 3 ? 'rest' : ''}" aria-current="${at === k ? 'page' : 'false'}">${icon(i)}<span>${n}</span></a>`)}<button class="more" data-act="railMore">${icon('more')}<span>More</span></button><span class="grow"></span>${S.boot.passcode || S.boot.online ? html`<button class="foot" data-act="lockNow">${icon('lock')}<span>${S.boot.online ? 'Sign out' : 'Lock'}</span></button>` : ''}<a class="foot me" href="#/settings/${S.boot.online ? 'account' : 'clinic'}" title="${myName()}">${avatar(myName())}</a>`;
}
acts.railMore = el => menu(el, [...menuFor().slice(4).map(([k, n, i]) => ({ name: n, icon: i, run: () => go('/' + k) })), (S.boot.passcode || S.boot.online) && { name: S.boot.online ? 'Sign out' : 'Lock', icon: 'lock', run: () => acts.lockNow() }]);

let turn = 0, close = null;
async function route() {
  const me = ++turn, now = () => me === turn;
  await Promise.all(leaving.map(f => f())).catch(fail);
  if (!now()) return;
  close?.(); close = null; closePop();
  const [name, id, sub] = (panelMode && !location.hash.startsWith('#/scribe') ? '#/scribe' : location.hash || '#/queue').slice(2).split('/').map(decodeURIComponent);
  if (desk() && ![...forDesk(), 'patient'].includes(name)) return go('/queue');
  const page = pages[name] || pages.queue;
  if (!panelMode) rail(pages[name] ? name : 'queue');
  $('#main').dataset.page = name;
  try { const done = await page(id, now, sub); if (now()) close = done || null; else done?.(); } catch (e) {
    if (now() && e.kind !== 'locked') show(html`<div class="empty">${icon('warn')}<h3>${e.status === 404 ? 'This is not here any more' : 'This page could not open'}</h3><p>${e.message}</p><a class="btn" href="#/queue">Go to the queue</a></div>`);
  }
  if (now()) { drawFloat(); if (route.last !== location.hash) { scrollTo(0, 0); route.last = location.hash; } }
}

/* ---------- Every click, change and form ---------- */

const run = (fn, el, e) => { try { const r = fn(el, e); if (r?.then) { if (el.matches?.('button')) { if (el.dataset.wait) return; el.dataset.wait = '1'; r.finally(() => delete el.dataset.wait); } r.catch(fail); } } catch (err) { fail(err); } };
document.addEventListener('click', e => { const el = e.target.closest('[data-act]'); if (el && !el.disabled && !el.dataset.wait && acts[el.dataset.act]) run(acts[el.dataset.act], el, e); });
document.addEventListener('change', e => { const f = changes[e.target.dataset?.change]; if (f) run(f, e.target, e); });
document.addEventListener('input', e => { const f = inputs[e.target.dataset?.input]; if (f) run(f, e.target, e); if (e.target.dataset?.suggest) suggest(e.target).catch(fail); });
document.addEventListener('submit', e => { const f = forms[e.target.dataset?.form]; if (!f) return; e.preventDefault(); const b = $('button.primary', e.target); if (b?.dataset.wait) return; if (b) b.dataset.wait = '1'; Promise.resolve().then(() => f(e.target)).catch(fail).finally(() => { if (b) delete b.dataset.wait; }); });

acts.search = async () => {
  if ($('#dialog').open) return;
  let found = [], at = 0;
  const paint = d => { $('#sfound', d).innerHTML = found.length ? html`${found.map((x, i) => html`<button value="${x.to}" class="${i === at ? 'on' : ''}">${x.p ? avatar(x.name) : html`<span class="avatar plain">${icon(x.icon)}</span>`}<span><b>${x.name}</b><small>${x.sub}</small></span>${example(x.p)}</button>`)}` : html`<p class="dim">Nothing found.</p>`; };
  const to = await dialog(html`<input type="search" id="sbox" placeholder="Find a patient by name, mobile or ID, or a page" aria-label="Search" autocomplete="off"><div id="sfound" class="picks"></div>`, d => {
    const box = $('#sbox', d); let n = 0;
    const list = async () => { const me = ++n, q = box.value.trim(), ps = await api('GET', '/patients?search=' + encodeURIComponent(q)).catch(() => []); if (me !== n) return; at = 0; found = [...ps.slice(0, 8).map(p => ({ p, name: p.name, sub: [about(p), p.phone, p.code].filter(Boolean).join(' · '), to: '/patient/' + p.id })), ...menuFor().filter(m => !q || m[1].toLowerCase().includes(q.toLowerCase())).map(m => ({ name: m[1], sub: 'Page', icon: m[2], to: '/' + m[0] }))]; paint(d); };
    box.oninput = list; box.onkeydown = e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : -1) + found.length) % (found.length || 1); paint(d); $('.on', d)?.scrollIntoView({ block: 'nearest' }); } else if (e.key === 'Enter') { e.preventDefault(); if (found[at]) d.close(found[at].to); } };
    list(); box.focus();
  });
  if (to) go(to);
};
addEventListener('keydown', e => {
  if (document.body.classList.contains('bare')) return;
  const k = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && k === 'k') { e.preventDefault(); acts.search().catch(fail); }
  if ((e.ctrlKey || e.metaKey) && k === 'p' && location.hash.startsWith('#/visit/')) { e.preventDefault(); run(acts.vPrint, document.body); }
  if (e.altKey && k === 'r') { e.preventDefault(); if (S.rec?.ending) return; run(S.rec ? acts.sFinish : acts.sRecord, document.body); }
  if (e.altKey && k === 'p' && S.rec) { e.preventDefault(); acts.sPause(); }
});

/* ---------- Locking ---------- */

let touched = Date.now();
for (const t of ['pointerdown', 'keydown', 'pointermove']) addEventListener(t, () => { touched = Date.now(); }, { passive: true });
acts.lockNow = async () => { if (S.rec) return toast('Finish the recording first.'); await Promise.all(leaving.map(f => f())); await api('POST', S.boot.online ? '/signout' : '/lock/close'); location.reload(); };
setInterval(() => { if ((S.boot?.passcode || S.boot?.me) && !S.rec && set().lock_minutes && Date.now() - touched > set().lock_minutes * 60000) acts.lockNow().catch(() => {}); }, 10000);
// While recording, stay on the page so nothing is lost; the unlock box appears on top.
addEventListener('locked', () => { if (!S.rec && S.boot && !document.body.classList.contains('bare')) location.reload(); else if (S.rec && !$('#dialog').open) relock(); });
async function relock() { if (S.boot.online) return signInAgain().catch(fail); const got = await dialog(html`<h2>Enter your passcode</h2><p>The recording is still running and is safe.</p><label>Passcode<input type="password" name="passcode" autocomplete="current-password"></label><div class="row end"><button value="ok" class="primary">Unlock</button></div>`); if (got) await api('POST', '/lock/open', { passcode: new FormData($('#dialog form')).get('passcode') }).catch(fail); }

async function start() {
  if (panelMode) document.body.classList.add('panel');
  S.boot = await api('GET', '/boot');
  const invited = location.hash.match(/^#\/join\/([\w-]+)$/);
  if (S.boot.online && (invited || !S.boot.me)) { addEventListener('hashchange', () => location.reload()); return invited ? joinPage(invited[1]) : location.hash === '#/new' && S.boot.signup ? signUp() : signIn(); }
  if (S.boot.locked) return lockScreen(S.boot.clinic);
  if (!set().onboarded) return welcome();
  addEventListener('hashchange', () => route());
  addEventListener('shell', () => rail(location.hash.slice(2).split('/')[0]));
  await route();
}
start().catch(e => { $('#main').innerHTML = html`<div class="empty">${icon('warn')}<h3>BolRx could not start</h3><p>${e.message}</p><button data-act="again">Try again</button></div>`; });
acts.again = () => location.reload();
