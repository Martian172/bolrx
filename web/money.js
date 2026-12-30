// Payments and analytics.
import { html, $, $$, icon, api, toast, money, nice, iso, plus, save, about } from './ui.js';
import { S, pages, acts, changes, go, show, head, example, empty, manager } from './core.js';
import { payBox } from './queue.js';
import { receiptDoc, printDoc } from './rx.js';

const today = () => iso(new Date()), R = { range: 'week', start: '', end: '', doctor: '', table: false };
const RANGES = { today: 'Today', week: 'Last 7 days', month: 'Last 30 days', year: 'Last 12 months', own: 'Choose dates' };
const span = () => { const t = today(); if (R.range !== 'own') { R.end = t; R.start = { today: t, week: plus(t, -6), month: plus(t, -29), year: plus(t, -364) }[R.range]; } return `start=${R.start}&end=${R.end}`; };
const filters = html => html`<div class="bar"><select data-change="mRange" aria-label="Dates">${Object.entries(RANGES).map(([k, n]) => html`<option value="${k}" ${R.range === k ? 'selected' : ''}>${n}</option>`)}</select>${R.range === 'own' ? html`<input type="date" data-change="mStart" value="${R.start}" max="${R.end}" aria-label="From"><span class="dim">to</span><input type="date" data-change="mEnd" value="${R.end}" min="${R.start}" aria-label="To">` : ''}
  ${S.boot.doctors.length > 1 && S.boot.me?.role !== 'doctor' ? html`<select data-change="mDoctor" aria-label="Doctor"><option value="">All doctors</option>${S.boot.doctors.map(d => html`<option value="${d.id}" ${R.doctor === d.id ? 'selected' : ''}>${d.name}</option>`)}</select>` : ''}</div>`;
const again = () => dispatchEvent(new HashChangeEvent('hashchange'));
Object.assign(changes, { mRange: el => { R.range = el.value; again(); }, mStart: el => { if (el.value) { R.start = el.value; again(); } }, mEnd: el => { if (el.value) { R.end = el.value; again(); } }, mDoctor: el => { R.doctor = el.value; again(); } });

let rows = [];
pages.payments = async (_, current) => {
  const got = await api('GET', '/payments?' + span());
  if (!current()) return;
  rows = got.filter(v => !R.doctor || v.doctor_id === R.doctor);
  const real = rows.filter(v => !v.sample), paid = real.filter(v => v.paid), sum = l => l.reduce((n, v) => n + v.amount, 0), modes = Object.entries(Object.groupBy(paid, v => v.pay_mode)).map(([m, l]) => `${m} ${money(sum(l))}`);
  show(html`${head('Payments', rows.length ? html`<button data-act="mCsv">${icon('down')} Download list</button>` : '')}${filters(html)}
    <div class="stats"><div><span>Collected</span><b>${money(sum(paid))}</b><small>${modes.join(' · ') || 'Nothing yet'}</small></div><div><span>Due</span><b>${money(sum(real) - sum(paid))}</b><small>${real.length - paid.length} ${real.length - paid.length === 1 ? 'visit' : 'visits'}</small></div></div>
    ${rows.length ? html`<div class="card flush scrollx"><table class="data"><thead><tr><th>Date</th><th>Patient</th><th>Service</th><th class="num">Amount</th><th>Status</th><th></th></tr></thead><tbody>${rows.map(v => html`<tr><td>${nice(v.day)}</td><td><a href="#/patient/${v.patient_id}">${v.name}</a> ${example(v)}</td><td>${v.service}</td><td class="num">${money(v.amount)}</td><td>${v.paid ? html`<span class="tag go">Paid, ${v.pay_mode}</span>` : html`<span class="tag next">Due</span>`}</td><td class="num"><button class="mini" data-act="mPay" data-id="${v.id}">${v.paid ? 'Change' : 'Record payment'}</button>${v.paid ? html` <button class="mini" data-act="mReceipt" data-id="${v.id}">${icon('print')} Receipt</button>` : ''}</td></tr>`)}</tbody></table></div>` : empty('money', 'No payments in these dates', 'Fees you add at check-in appear here.')}
    ${rows.some(v => v.sample) ? html`<p class="fine">Example patients are listed but not counted in the totals.</p>` : ''}`);
};
Object.assign(acts, {
  mPay: async el => { if (await payBox(rows.find(v => v.id === el.dataset.id))) again(); }, mReceipt: el => printDoc(receiptDoc(rows.find(v => v.id === el.dataset.id))),
  mCsv: () => { const q = s => { s = String(s ?? ''); return `"${(/^[=+\-@\t]/.test(s) ? "'" + s : s).replaceAll('"', '""')}"`; }; save(`payments ${R.start} to ${R.end}.csv`, new Blob(['\ufeff' + [['Date', 'Patient', 'ID', 'Doctor', 'Service', 'Amount', 'Status', 'Paid by'], ...rows.filter(v => !v.sample).map(v => [v.day, v.name, v.code, v.doctor, v.service, v.amount, v.paid ? 'Paid' : 'Due', v.paid ? v.pay_mode : ''])].map(r => r.map(q).join(',')).join('\r\n')], { type: 'text/csv' })); },
});

/* ---------- Analytics ---------- */

const steps = max => { const raw = Math.max(1, max) / 4, p = 10 ** Math.floor(Math.log10(raw)), s = Math.max(1, [1, 2, 5, 10].find(x => x * p >= raw) * p); return Array.from({ length: Math.ceil(Math.max(1, max) / s) + 1 }, (_, i) => i * s); };
const short = n => n >= 1e7 ? n / 1e7 + ' Cr' : n >= 1e5 ? n / 1e5 + ' L' : n >= 1e4 ? n / 1e3 + 'K' : n.toLocaleString('en-IN');
/** One measure over time as columns, with a tooltip on every column. */
function columns(points, label, show) {
  const W = 640, H = 210, L = 46, B = 26, T = 14, max = Math.max(...points.map(p => p.v)), ticks = steps(max), top = ticks.at(-1), bw = (W - L - 6) / points.length, w = Math.min(24, Math.max(2, bw - 2)), y = v => T + (H - T - B) * (1 - v / top), best = points.findIndex(p => p.v === max), every = Math.ceil(points.length / 7);
  return html`<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">${ticks.map(t => html`<line x1="${L}" x2="${W}" y1="${y(t)}" y2="${y(t)}"/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${short(t)}</text>`)}
    ${points.map((p, i) => { const x = L + 4 + i * bw + (bw - w) / 2, h = y(0) - y(p.v), r = Math.min(4, w / 2, h); return html`${p.v ? html`<path d="M${x} ${y(0)}v${-(h - r)}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${h - r}z"/>` : ''}<rect class="hit" x="${L + 4 + i * bw}" y="${T}" width="${bw}" height="${H - T - B}" data-tip="${p.name}: ${show(p.v)}"/>${i % every === 0 ? html`<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${p.tick}</text>` : ''}${i === best && max ? html`<text class="val" x="${x + w / 2}" y="${y(p.v) - 5}" text-anchor="middle">${short(p.v)}</text>` : ''}`; })}</svg>`;
}
const bars = (list, none) => list.length ? html`<div class="hbars">${list.map(([n, c]) => html`<div data-tip="${n}: ${c} ${c === 1 ? 'visit' : 'visits'}"><span>${n}</span><i style="width:${c / list[0][1] * 100}%"></i><b>${c}</b></div>`)}</div>` : html`<p class="dim">${none}</p>`;

pages.analytics = async (_, current) => {
  const a = await api('GET', `/analytics?${span()}&doctor=${R.doctor}`);
  if (!current()) return;
  let days = a.days;
  if (days.length > 62) { const m = Object.groupBy(days, d => d.day.slice(0, 7)); days = Object.entries(m).map(([k, l]) => ({ day: k + '-01', month: true, visits: l.reduce((n, d) => n + d.visits, 0), income: l.reduce((n, d) => n + d.income, 0) })); }
  const name = d => d.month ? new Date(d.day + 'T12:00').toLocaleDateString('en-IN', { month: 'long', year: 'numeric' }) : nice(d.day), tick = d => new Date(d.day + 'T12:00').toLocaleDateString('en-IN', d.month ? { month: 'short' } : { day: 'numeric', month: 'short' });
  const per = days[0]?.month ? 'month' : 'day', pts = k => days.map(d => ({ v: d[k], name: name(d), tick: tick(d) }));
  show(html`${head('Analytics')}${filters(html)}
    <div class="stats"><div><span>Finished visits</span><b>${a.visits}</b><small>${a.new} first visit${a.new === 1 ? '' : 's'}</small></div><div><span>Collected</span><b>${money(a.income)}</b><small>${a.due ? money(a.due) + ' due' : 'Nothing due'}</small></div><div><span>Typical wait</span><b>${a.wait === null ? '–' : a.wait + ' min'}</b><small>Half waited less than this</small></div><div><span>Typical visit</span><b>${a.length === null ? '–' : a.length + ' min'}</b><small>Start to finish</small></div></div>
    ${manager() || !a.visits ? '' : S.boot.me?.role === 'owner' && S.boot.doctors.length > 1 ? html`<p class="fine">Diagnoses, medicines, symptoms and tests are counted from your own patients only.</p>` : ''}${a.visits ? html`<div class="row"><span class="grow"></span><button class="link" data-act="aTable">${R.table ? 'Show charts' : 'Show as a table'}</button></div>
    ${R.table ? html`<div class="card flush scrollx"><table class="data"><thead><tr><th>${per === 'day' ? 'Day' : 'Month'}</th><th class="num">Visits</th><th class="num">Collected</th></tr></thead><tbody>${days.map(d => html`<tr><td>${name(d)}</td><td class="num">${d.visits}</td><td class="num">${money(d.income)}</td></tr>`)}</tbody></table></div>`
      : html`<div class="grid2"><section class="card"><h2>Visits per ${per}</h2>${columns(pts('visits'), `Visits per ${per}`, v => `${v} ${v === 1 ? 'visit' : 'visits'}`)}</section><section class="card"><h2>Collected per ${per}, in rupees</h2>${columns(pts('income'), `Collected per ${per}`, money)}</section></div>`}
    ${manager() ? '' : html`<div class="grid2"><section class="card"><h2>Most common diagnoses</h2>${bars(a.top.diagnosis, 'No diagnoses written in these dates.')}</section><section class="card"><h2>Most prescribed medicines</h2>${bars(a.top.meds, 'No medicines written in these dates.')}</section><section class="card"><h2>Most common symptoms</h2>${bars(a.top.symptoms, 'No symptoms written in these dates.')}</section><section class="card"><h2>Most ordered tests</h2>${bars(a.top.tests, 'No tests ordered in these dates.')}</section></div>`}` : empty('chart', 'Nothing to show yet', 'Finish a visit and your numbers appear here. Example patients are not counted.')}`);
};
acts.aTable = () => { R.table = !R.table; again(); };
addEventListener('hashchange', () => $('#tip')?.remove());
addEventListener('pointermove', e => { let t = $('#tip'); const el = e.target.closest?.('[data-tip]'); if (!el) return t?.remove(); if (!t) { t = document.createElement('div'); t.id = 'tip'; document.body.append(t); } t.textContent = el.dataset.tip; t.style.left = Math.min(e.clientX + 12, innerWidth - t.offsetWidth - 8) + 'px'; t.style.top = e.clientY - 36 + 'px'; });
