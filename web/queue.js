// Today's patients: check-in, waiting list, bookings and follow-ups.
import { html, $, $$, icon, api, toast, fail, dialog, formBox, confirmBox, menu, money, iso, plus, nice, slot, about, time } from './ui.js';
import { S, set, pages, acts, changes, inputs, forms, go, show, head, avatar, example, empty, pickList, choosePatient, editPatient, desk, doctor, owner } from './core.js';
import { vitalsText, waNumber } from './rx.js';

const Q = { day: '', view: 'list', doctor: null, side: 'new', tab: 'open', find: '', sort: 'token', who: null, data: null };
const today = () => iso(new Date());
const mins = ms => { const m = Math.max(0, Math.round(ms / 60000)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

pages.queue = async (_, current) => {
  Q.day ||= today();
  Q.doctor ??= S.boot.me?.role === 'doctor' ? S.boot.me.doctor_id : ''; // a doctor first sees their own patients
  await load(current);
  const tick = setInterval(() => { if (location.hash === '#/queue' && !document.hidden && !$('#dialog').open && !$('#float:focus-within, #main input:focus, #main select:focus')) load(() => location.hash === '#/queue').catch(() => {}); }, 30000);
  return () => clearInterval(tick);
};
async function load(current = () => location.hash === '#/queue') {
  const data = Q.view === 'list' ? await api('GET', '/queue?day=' + Q.day) : await api('GET', `/calendar?start=${Q.day}&end=${plus(Q.day, 6)}`);
  if (!current()) return;
  Q.data = data;
  draw();
}

const mine = v => !Q.doctor || v.doctor_id === Q.doctor;
function draw() {
  const isToday = Q.day === today(), docs = S.boot.doctors;
  const all = (Q.view === 'list' ? Q.data.visits : Q.data);
  const bar = html`<div class="bar"><div class="step"><button data-act="qDay" data-n="${Q.view === 'list' ? -1 : -7}" aria-label="Earlier">${icon('left')}</button><label>${isToday ? 'Today, ' : ''}${nice(Q.day)}<input type="date" data-change="qDate" value="${Q.day}" aria-label="Choose a day"></label><button data-act="qDay" data-n="${Q.view === 'list' ? 1 : 7}" aria-label="Later">${icon('right')}</button></div>
    ${isToday ? '' : html`<button data-act="qToday">Today</button>`}
    <div class="seg" role="group" aria-label="View"><button aria-pressed="${Q.view === 'list'}" data-act="qView" data-v="list">${icon('list')} List</button><button aria-pressed="${Q.view === 'week'}" data-act="qView" data-v="week">${icon('cal')} Week</button></div>
    ${docs.length > 1 && S.boot.me?.role !== 'doctor' ? html`<div class="chips"><button aria-pressed="${!Q.doctor}" data-act="qDoctor" data-id="">All doctors <b>${all.length}</b></button>${docs.map(d => html`<button aria-pressed="${Q.doctor === d.id}" data-act="qDoctor" data-id="${d.id}">${d.name} <b>${all.filter(v => v.doctor_id === d.id).length}</b></button>`)}</div>` : ''}</div>`;
  if (Q.view === 'week') return show(html`${head('Queue')}${bar}${week()}`);
  const visits = Q.data.visits.filter(mine), open = visits.filter(v => ['waiting', 'ongoing'].includes(v.status)), done = visits.filter(v => v.status === 'done'), booked = visits.filter(v => v.status === 'booked'), due = Q.data.due.filter(mine);
  const keep = $('#checkin') && Object.fromEntries(new FormData($('#checkin')));
  show(html`${head('Queue')}${bar}<div class="split">
    <section class="card side"><div class="tabs" role="tablist">${[['new', 'Check in', ''], ['booked', 'Booked', booked.length], ['due', 'Follow-ups due', due.length]].map(([k, n, c]) => html`<button role="tab" aria-selected="${Q.side === k}" data-act="qSide" data-v="${k}">${n}${c ? html` <b>${c}</b>` : ''}</button>`)}</div>
      ${Q.side === 'new' ? checkIn(keep || {}) : Q.side === 'booked' ? sideList(booked, 'No bookings for this day', 'Book a patient from the Check in tab by choosing a later time or day.') : sideList(due, 'No follow-ups due', 'When you set a follow-up date on a prescription, the patient appears here on that day.')}</section>
    <section class="line"><div class="tabs big" role="tablist"><button role="tab" aria-selected="${Q.tab === 'open'}" data-act="qTab" data-v="open">Waiting <b>${open.length}</b></button><button role="tab" aria-selected="${Q.tab === 'done'}" data-act="qTab" data-v="done">Finished <b>${done.length}</b></button>
      <span class="grow"></span><input type="search" data-input="qFind" value="${Q.find}" placeholder="Filter by name or tag" aria-label="Filter by name or tag"><select data-change="qSort" aria-label="Sort by">${[['token', 'Token order'], ['wait', 'Longest wait'], ['name', 'Name']].map(([v, n]) => html`<option value="${v}" ${Q.sort === v ? 'selected' : ''}>${n}</option>`)}</select></div>
      <div id="cards">${cards(Q.tab === 'open' ? open : done)}</div></section></div>`);
}
inputs.qFind = el => { Q.find = el.value; const v = Q.data.visits.filter(mine); $('#cards').innerHTML = cards(v.filter(x => Q.tab === 'open' ? ['waiting', 'ongoing'].includes(x.status) : x.status === 'done')); };

function cards(list) {
  const term = Q.find.trim().toLowerCase();
  if (term) list = list.filter(v => [v.name, v.phone, v.code, ...v.tags].join(' ').toLowerCase().includes(term));
  if (Q.sort === 'wait') list = [...list].sort((a, b) => a.arrived_at - b.arrived_at);
  if (Q.sort === 'name') list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  if (Q.sort === 'token') list = [...list].sort((a, b) => (b.status === 'ongoing') - (a.status === 'ongoing') || a.token - b.token);
  if (!list.length) return term ? empty('search', 'Nobody matches', 'Try another name or tag.') : Q.tab === 'done' ? empty('check', 'No finished visits yet', 'Finished prescriptions for this day appear here.') : empty('queue', 'Nobody is waiting', desk() ? 'Check in a patient on the left.' : 'Check in a patient on the left, or start talking and add the patient later.', desk() ? '' : html`<a class="btn" href="#/scribe">${icon('mic')} Start with voice</a>`);
  const next = list.find(v => v.status === 'waiting')?.id;
  return html`${list.map(v => card(v, v.id === next))}`;
}

function card(v, next) {
  const allergy = v.history.allergies?.length ? html`<span class="tag bad">Allergy: ${v.history.allergies.map(a => a.name).join(', ')}</span>` : '';
  const vit = vitalsText(v.pad.vitals), since = v.status === 'waiting' ? `Waiting ${mins(Date.now() - v.arrived_at)}` : v.status === 'ongoing' ? `Started ${time(v.started_at)}` : v.ended_at ? `Finished ${time(v.ended_at)}` : '';
  return html`<article class="visit ${v.status}" data-id="${v.id}"><div class="token"><small>Token</small>${v.token}</div>
    <div class="vmain"><div class="vtop"><button class="name" data-act="qOpen" data-id="${v.id}">${v.name}</button><span>${about(v)}</span>
      ${v.status === 'ongoing' ? html`<span class="tag go">With doctor</span>` : next ? html`<span class="tag next">Up next</span>` : ''}${v.no_rx ? html`<span class="tag">No prescription</span>` : ''}${example(v)}${allergy}${v.tags.map(t => html`<span class="tag">${t}</span>`)}</div>
      <p class="dim">${[since, v.slot && 'Booked ' + slot(v.slot), v.code, v.phone, S.boot.doctors.length > 1 && v.doctor, v.earlier ? `${v.earlier} earlier visit${v.earlier > 1 ? 's' : ''}` : 'First visit'].filter(Boolean).join(' · ')}</p>
      ${v.desk_note ? html`<p class="desknote">${v.desk_note}</p>` : ''}
      <div class="row tight"><button class="mini" data-act="qVitals" data-id="${v.id}">${icon('heart')} ${vit.length ? vit.slice(0, 3).join(', ') : 'Add vitals'}</button>
        <button class="mini ${v.amount ? (v.paid ? 'paid' : 'due') : ''}" data-act="qPay" data-id="${v.id}">${icon('money')} ${v.amount ? html`${money(v.amount)} ${v.paid ? `paid, ${v.pay_mode}` : 'due'}` : 'Add fee'}</button>
        <button class="mini" data-act="qFile" data-id="${v.id}">${icon('file')} ${v.file_count ? `${v.file_count} file${v.file_count > 1 ? 's' : ''}` : 'Add report'}</button></div></div>
    <div class="vgo">${desk() || v.other ? '' : v.status === 'done' ? html`<button data-act="qOpen" data-id="${v.id}">Open</button>` : html`<button class="primary" data-act="qStart" data-id="${v.id}">${v.status === 'ongoing' ? 'Continue' : 'Start visit'}</button><button class="icon voice" data-act="qVoice" data-id="${v.id}" title="Start and record" aria-label="Start visit and record">${icon('mic')}</button>`}<button class="icon" data-act="qMore" data-id="${v.id}" aria-label="More for ${v.name}">${icon('more')}</button></div></article>`;
}

const sideList = (list, title, text) => list.length ? html`<ul class="people">${list.map(v => html`<li>${avatar(v.name)}<span><b>${v.name}</b><small>${[v.status === 'booked' ? slot(v.slot) || 'Any time' : 'Seen ' + nice(v.day), about(v), v.phone].filter(Boolean).join(' · ')}</small></span>${v.status === 'booked' ? html`<button data-act="qArrive" data-id="${v.id}">Arrived</button><button class="icon" data-act="qMore" data-id="${v.id}" aria-label="More for ${v.name}">${icon('more')}</button>` : html`${waNumber(v.phone) ? html`<button class="icon" data-act="qRemind" data-id="${v.id}" aria-label="Remind ${v.name} on WhatsApp" title="Remind on WhatsApp">${icon('wa')}</button>` : ''}<button data-act="qAgain" data-id="${v.id}">Check in</button>`}</li>`)}</ul>` : empty('cal', title, text);

function checkIn(f) {
  const st = set(), who = Q.who, times = []; for (let m = 8 * 60; m < 21 * 60; m += 15) times.push(`${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`);
  const taken = new Set(Q.data.visits.filter(v => v.slot && v.status !== 'done' && v.doctor_id === (f.doctor || Q.doctor || doctor().id)).map(v => v.slot)), late = Q.day > today();
  const service = st.services.find(x => x.name === f.service) || st.services[0];
  return html`<form id="checkin" data-form="checkIn" autocomplete="off">
    ${who ? html`<div class="chosen">${avatar(who.name)}<span><b>${who.name}</b><small>${[about(who), who.phone, who.code].filter(Boolean).join(' · ')}</small></span><button type="button" class="icon" data-act="qClear" aria-label="Choose someone else">${icon('x')}</button></div>`
      : html`<button type="button" class="soft wide" data-act="qFindWho">${icon('search')} Find an existing patient</button><p class="or"><span>or add a new one</span></p>
        <label>Name<input name="name" value="${f.name}" maxlength="120" required></label><div class="two"><label>Age<input name="age" value="${f.age}" maxlength="20" placeholder="42"></label><label>Sex${pickList('sex', [['', 'Not set'], 'Female', 'Male', 'Other'], f.sex || '', 'Sex')}</label></div><label>Mobile<input name="phone" value="${f.phone}" inputmode="tel" maxlength="20"></label>`}
    ${S.boot.doctors.length > 1 ? html`<label>Doctor${pickList('doctor', S.boot.doctors.map(d => [d.id, d.name]), f.doctor || Q.doctor || doctor().id, 'Doctor')}</label>` : ''}
    <div class="two"><label>Time${pickList('slot', [['', late ? 'Any time' : 'Now'], ...times.filter(t => late || t > new Date().toTimeString().slice(0, 5)).map(t => [t, slot(t) + (taken.has(t) ? ' (taken)' : '')])], f.slot || '', 'Time')}</label>
    <label>Fee<input name="amount" type="number" min="0" step="1" value="${f.amount ?? service?.price ?? 0}"></label></div>
    <label>Service<select name="service" data-change="qService" aria-label="Service">${st.services.map(x => html`<option ${x.name === (f.service || service?.name) ? 'selected' : ''}>${x.name}</option>`)}<option value="" ${f.service === '' ? 'selected' : ''}>Other</option></select></label>
    ${st.tags.length ? html`<fieldset class="ticks"><legend>Tags</legend>${st.tags.map((t, i) => html`<label class="tick"><input type="checkbox" name="tag${i}" ${f['tag' + i] ? 'checked' : ''}>${t}</label>`)}</fieldset>` : ''}
    <label>Note for the doctor<input name="desk" value="${f.desk}" maxlength="1000"></label>
    <button class="primary wide">${late ? 'Book' : 'Check in'}</button></form>`;
}
changes.qService = el => { const s = set().services.find(x => x.name === el.value); if (s) el.form.amount.value = s.price; };
forms.checkIn = async f => {
  const d = Object.fromEntries(new FormData(f)), late = Q.day > today();
  const v = await api('POST', '/visits', { ...(Q.who ? { patient_id: Q.who.id } : { patient: { name: d.name, age: d.age, sex: d.sex, phone: d.phone } }), doctor_id: d.doctor || doctor().id, day: Q.day, slot: d.slot, service: d.service, amount: Math.round(Number(d.amount) || 0),
    kind: d.slot || late ? 'booked' : 'walkin', status: d.slot || late ? 'booked' : 'waiting', tags: set().tags.filter((_, i) => d['tag' + i]), desk_note: d.desk });
  Q.who = null; $('#checkin').remove();
  toast(v.status === 'booked' ? `${v.patient.name} is booked for ${nice(v.day)}${v.slot ? ', ' + slot(v.slot) : ''}.` : `${v.patient.name} is checked in. Token ${v.token}.`);
  await load();
};

function week() {
  const days = Array.from({ length: 7 }, (_, i) => plus(Q.day, i)), list = Q.data.filter(mine);
  return html`<div class="week">${days.map(d => { const got = list.filter(v => v.day === d); return html`<section class="${d === today() ? 'now' : ''}"><h3>${new Date(d + 'T12:00').toLocaleDateString('en-IN', { weekday: 'short' })} <b>${Number(d.slice(8))}</b></h3>
    ${got.map(v => html`<button class="slot ${v.status}" data-act="qMore" data-id="${v.id}"><small>${slot(v.slot) || (v.token ? 'Token ' + v.token : 'Any time')}</small>${v.name}</button>`)}${d >= today() ? html`<button class="link" data-act="qBook" data-day="${d}">${icon('plus')} Book</button>` : got.length ? '' : html`<small class="dim">No visits</small>`}</section>`; })}</div>`;
}

const find = id => (Q.view === 'list' ? [...Q.data.visits, ...Q.data.due] : Q.data).find(v => v.id === id);
const patch = async (id, p) => { await api('PATCH', '/visits/' + id, p); await load(); };
Object.assign(acts, {
  qDay: el => { Q.day = plus(Q.day, Number(el.dataset.n)); return load(); }, qToday: () => { Q.day = today(); return load(); },
  qView: el => { Q.view = el.dataset.v; return load(); }, qDoctor: el => { Q.doctor = el.dataset.id; draw(); }, qSide: el => { Q.side = el.dataset.v; draw(); }, qTab: el => { Q.tab = el.dataset.v; draw(); },
  qBook: el => { Q.day = el.dataset.day; Q.view = 'list'; Q.side = 'new'; return load(); },
  qFindWho: async () => { const p = await choosePatient('Who is here?'); if (p) { Q.who = p; draw(); } }, qClear: () => { Q.who = null; draw(); },
  qOpen: el => go(desk() || find(el.dataset.id).other ? '/patient/' + find(el.dataset.id).patient_id : '/visit/' + el.dataset.id), qArrive: async el => { await patch(el.dataset.id, { status: 'waiting', day: today() }); Q.side = 'new'; draw(); toast('Added to the waiting list'); },
  qAgain: async el => { const v = find(el.dataset.id); Q.who = { id: v.patient_id, name: v.name, age: v.age, sex: v.sex, phone: v.phone, code: v.code }; Q.side = 'new'; draw(); },
  qRemind: async el => {
    const v = find(el.dataset.id), c = set().clinic, from = c.name || v.doctor, on = Q.day === today() ? ['today', 'आज'] : [`on ${nice(Q.day)}`, `${nice(Q.day)} को`];
    const texts = [`Hello ${v.name}, this is a reminder from ${from}. Your follow-up visit with ${v.doctor} is due ${on[0]}.${c.phone ? ` To change the time, call ${c.phone}.` : ''}`, `नमस्ते ${v.name}, ${from} की ओर से याद दिला रहे हैं। ${v.doctor} के साथ आपकी अगली जाँच ${on[1]} है।${c.phone ? ` समय बदलने के लिए ${c.phone} पर फ़ोन करें।` : ''}`];
    const got = await dialog(html`<h2>Remind ${v.name}</h2><div class="chips">${['English', 'हिन्दी'].map((n, i) => html`<label class="chip"><input type="radio" name="lang" value="${i}" ${i ? '' : 'checked'}>${n}</label>`)}</div><textarea id="rmsg" rows="5" aria-label="Message">${texts[0]}</textarea><p class="fine">This opens WhatsApp. You press Send there.</p><div class="row end"><button value="">Cancel</button><button value="go" class="primary">${icon('wa')} Open WhatsApp</button></div>`, d => { $('form', d).onchange = e => { if (e.target.name === 'lang') $('#rmsg', d).value = texts[e.target.value]; }; });
    if (got) open(`https://wa.me/${waNumber(v.phone)}?text=${encodeURIComponent($('#rmsg').value)}`, '_blank', 'noopener');
  },
  qStart: el => startVisit(el.dataset.id), qVoice: el => startVisit(el.dataset.id, true),
  qVitals: async el => { const v = find(el.dataset.id), got = await vitalsBox(v.pad.vitals || {}, v.name); if (got) await patch(v.id, { pad: { vitals: got } }); },
  qPay: async el => { if (await payBox(find(el.dataset.id))) await load(); },
  qFile: el => pickFiles(async files => { const v = find(el.dataset.id); for (const f of files) await sendFile(v.patient_id, f, v.id); toast('Report added'); await load(); }),
  qMore: el => { const v = find(el.dataset.id), done = v.status === 'done'; menu(el, [
    !desk() && !v.other && { name: 'Open', icon: 'page', run: () => go('/visit/' + v.id) }, { name: 'Patient record', icon: 'people', run: () => go('/patient/' + v.patient_id) },
    v.status === 'booked' && { name: 'Arrived', icon: 'check', run: () => patch(v.id, { status: 'waiting', day: today() }) },
    !done && { name: 'Edit visit', icon: 'edit', run: () => editVisit(v) },
    v.status === 'ongoing' && { name: 'Back to waiting', icon: 'back', run: () => patch(v.id, { status: 'waiting' }) },
    !done && { name: 'Leave without a prescription', icon: 'right', run: async () => { await patch(v.id, { status: 'done', no_rx: true }); toast(`${v.name} is marked as finished.`, () => patch(v.id, { status: 'waiting' })); } },
    !done && { name: 'Remove from the list', icon: 'bin', danger: true, run: async () => { await patch(v.id, { status: 'cancelled' }); toast(`${v.name} was removed.`, () => patch(v.id, { status: v.status })); } }]); },
});
changes.qDate = el => { if (el.value) { Q.day = el.value; return load(); } };
changes.qSort = el => { Q.sort = el.value; draw(); };

async function startVisit(id, voice) {
  if (find(id).status !== 'ongoing') await api('PATCH', '/visits/' + id, { status: 'ongoing' });
  S.startVoice = voice ? id : '';
  go('/visit/' + id);
}
async function editVisit(v) {
  const got = await formBox(html`<h2>Edit visit</h2><div class="fields"><label>Day<input type="date" name="day" value="${v.day}" required></label><label>Time<input type="time" name="slot" value="${v.slot}"></label>
    <label>Doctor${pickList('doctor_id', S.boot.doctors.map(d => [d.id, d.name]), v.doctor_id, 'Doctor')}</label><label>Service<input name="service" value="${v.service}"></label>
    <label class="wide">Tags, separated by commas<input name="tags" value="${v.tags.join(', ')}"></label><label class="wide">Note for the doctor<input name="desk_note" value="${v.desk_note}"></label></div>
    <div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Save</button></div>`);
  if (got) await patch(v.id, { ...got, tags: got.tags.split(',').map(t => t.trim()).filter(Boolean), ...(got.day > today() ? { status: 'booked' } : {}) });
}

/* ---------- Used on other pages too ---------- */

export const vitalInputs = v => S.boot.vitals.filter(x => set().vitals.includes(x.key)).map(x => html`<label>${x.name}<span class="unit"><input name="${x.key}" value="${v[x.key]}" inputmode="${x.key === 'bp' ? 'text' : 'decimal'}" placeholder="${x.key === 'bp' ? '120/80' : ''}" maxlength="12"><small>${x.unit}</small></span></label>`);
export const vitalsBox = async (v, name) => { const got = await formBox(html`<h2>Vitals for ${name}</h2><div class="fields">${vitalInputs(v)}</div><div class="row end"><button value="">Cancel</button><button value="ok" class="primary">Save</button></div>`); return got && { ...v, ...got }; };
export async function payBox(v) {
  const got = await dialog(html`<h2>Fee for ${v.name || v.patient?.name}</h2><label>Amount in rupees<input name="amount" type="number" min="0" step="1" value="${v.amount}"></label><p class="lab">Paid by</p><div class="chips">${['Cash', 'UPI', 'Card', 'Insurance', 'Other'].map(m => html`<label class="chip"><input type="radio" name="mode" value="${m}" ${v.pay_mode === m ? 'checked' : ''}>${m}</label>`)}</div><div id="upi"></div>
    <p class="fine">BolRx keeps the record. It does not move any money.</p><div class="row end"><button value="">Cancel</button><button value="due">${v.paid ? 'Mark as not paid' : 'Save as due'}</button><button value="paid" class="primary">Mark as paid</button></div>`, d => {
    let n = 0;
    const show = async () => {
      const me = ++n, f = new FormData($('form', d)), sum = Math.round(Number(f.get('amount')) || 0), at = $('#upi', d);
      if (f.get('mode') !== 'UPI' || sum <= 0) { at.innerHTML = ''; return; }
      if (!set().clinic.upi) { at.innerHTML = owner() ? html`<p class="fine">Add your UPI ID under Settings, Clinic, and a QR code for the exact amount appears here.</p>` : ''; return; }
      try { const r = await api('GET', `/upi?amount=${sum}&about=${encodeURIComponent(v.code || v.patient?.code || '')}`); if (me === n) at.innerHTML = html`<img class="qr" src="${r.qr}" alt="UPI QR code for ${money(sum)}" width="190" height="190"><p class="fine">Scan with any UPI app to pay ${money(sum)} to ${r.to}. BolRx cannot see if the money arrived, so check your own app before you press Mark as paid.</p>`; } catch (e) { if (me === n) at.innerHTML = html`<p class="bad">${e.message}</p>`; }
    };
    $('form', d).addEventListener('input', show); show();
  });
  if (!got) return false;
  const f = new FormData($('#dialog form'));
  await api('PATCH', '/visits/' + v.id, { amount: Math.max(0, Math.round(Number(f.get('amount')) || 0)), pay_mode: f.get('mode') || 'Cash', paid: got === 'paid' });
  toast(got === 'paid' ? 'Marked as paid' : 'Saved as due');
  return true;
}
export function pickFiles(then, accept = 'image/png,image/jpeg,image/webp,application/pdf') {
  const i = Object.assign(document.createElement('input'), { type: 'file', multiple: true, accept });
  i.onchange = () => then([...i.files]).catch(fail);
  i.click();
}
export const sendFile = (pid, file, vid = '') => api('POST', `/patients/${pid}/records?name=${encodeURIComponent(file.name)}&visit=${vid}`, file);
