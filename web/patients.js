import { html, $, icon, api, toast, confirmBox, menu, nice, about, day, debounce, prose, formBox } from './ui.js';
import { S, pages, acts, inputs, go, show, head, avatar, example, empty, editPatient, desk as atDesk, own } from './core.js';
import { padText } from './rx.js';

const row = p => html`<a class="prow2" href="#/patient/${p.id}">${avatar(p.name)}<span><b>${p.name}</b><small>${[about(p), p.phone, p.code].filter(Boolean).join(' · ')}</small></span>${example(p)}${p.history.allergies?.length ? html`<span class="tag bad">Allergy</span>` : ''}<span class="dim">${p.last_visit ? `${p.visits} visit${p.visits > 1 ? 's' : ''}, last ${nice(p.last_visit)}` : 'No visits yet'}</span>${icon('right')}</a>`;
const list = async term => { const got = await api('GET', '/patients?search=' + encodeURIComponent(term)); const box = $('#plist'); if (box) box.innerHTML = got.length ? html`${got.map(row)}` : term ? empty('search', 'No patient found', 'Check the spelling, or search by mobile number.') : empty('people', 'No patients yet', 'Patients are added when you check them in.', html`<button class="primary" data-act="newPatient">Add a patient</button>`); };

pages.patients = async () => {
  show(html`${head('Patients', html`<button class="primary" data-act="newPatient">${icon('plus')} Add patient</button>`)}<input type="search" class="wide" data-input="pFind" placeholder="Search by name, mobile or ID" aria-label="Search patients"><div class="card flush" id="plist"></div>`);
  await list('');
};
const findSoon = debounce(term => list(term), 180);
inputs.pFind = el => findSoon(el.value);
acts.newPatient = async () => { const p = await editPatient(); if (p) go('/patient/' + p.id); };

pages.patient = async (id, current) => {
  const p = await api('GET', '/patients/' + id);
  if (!current()) return;
  S.patient = p;
  const desk = () => atDesk() || p.limited; // an owner, with a colleague's patient
  const h = p.history, facts = [['Allergies', h.allergies, 'bad'], ['Conditions', (h.conditions || []).filter(c => c.status !== 'N')], ['Regular medicines', h.medications], ['Operations', h.surgeries], ['Family history', h.family], ['Habits', h.lifestyle]].filter(x => x[1]?.length);
  show(html`<header class="top"><a class="icon" href="#/patients" aria-label="All patients">${icon('back')}</a><div class="ident">${avatar(p.name, 'big')}<div><h1>${p.name} ${example(p)}</h1><p>${[about(p), p.phone, p.code, p.blood, p.abha && 'ABHA ' + p.abha].filter(Boolean).join(' · ')}</p></div></div>
    <div class="row"><button data-act="pEdit">${icon('edit')} Edit</button>${p.phone ? html`<a class="btn" href="tel:${p.phone}">${icon('phone')} Call</a>` : ''}<button class="primary" data-act="pVisit">${icon('plus')} ${atDesk() ? 'Check in' : 'Start a visit'}</button>${desk() ? '' : html`<button class="icon" data-act="pMore" aria-label="More">${icon('more')}</button>`}</div></header>
    <div class="cols"><div>
      <section class="card"><h2>Visits</h2>${p.visits.length ? html`<ol class="time">${p.visits.map(v => html`<li><a ${desk() ? '' : html`href="#/visit/${v.id}"`}><b>${nice(v.day)}</b> <span class="tag">${{ booked: 'Booked', waiting: 'Waiting', ongoing: 'With doctor', done: v.no_rx ? 'No prescription' : 'Finished' }[v.status]}</span></a>${desk() ? html`<p class="dim">${[v.doctor, v.service].filter(Boolean).join(' · ')}</p>` : padText({ symptoms: [], exam: [], diagnosis: [], meds: [], tests: [], advice: [], ...v.pad }) ? html`${own(v) ? '' : html`<p class="dim">By ${v.doctor}</p>`}<div class="note">${prose(padText({ ...v.pad, vitals: v.pad.vitals || {}, symptoms: v.pad.symptoms || [], exam: v.pad.exam || [] }))}</div>` : html`<p class="dim">Nothing written.</p>`}</li>`)}</ol>` : html`<p class="dim">No visits yet.</p>`}</section></div>
      <div><section class="card"><h2>${desk() ? 'Allergies' : 'Medical history'}</h2>${facts.length ? facts.map(([n, rows, c]) => html`<p class="lab">${n}</p><p>${rows.map(r => html`<span class="tag ${c}">${r.name}${r.since ? `, ${r.since}` : ''}</span>`)}</p>`) : html`<p class="dim">${desk() ? 'No allergies recorded.' : h.none ? 'No known medical history.' : 'Nothing recorded. Add it on the pad during a visit.'}</p>`}</section>
      ${desk() ? '' : html`<section class="card"><h2>Reports</h2>${p.records.length ? html`<ul class="plain">${p.records.map(r => html`<li><a href="/api/records/${r.id}/file" target="_blank" rel="noopener">${r.summary?.title || r.name}</a> <small>${day(r.created_at)}</small></li>`)}</ul>` : html`<p class="dim">No reports.</p>`}</section>`}
      ${p.shared?.length ? html`<section class="card"><h2>Shared with</h2><ul class="people">${p.shared.map(d => html`<li><span><b>${d.name}</b></span><button data-act="pUnshare" data-id="${d.id}">Stop sharing</button></li>`)}</ul></section>` : ''}
      ${p.assessments.length ? html`<section class="card"><h2>Scores</h2><ul class="plain">${p.assessments.map(a => html`<li><b>${a.name}</b> ${a.result} <small>${day(a.created_at)}</small>${a.alert ? html`<p class="bad">${a.alert}</p>` : ''}</li>`)}</ul></section>` : ''}
      ${p.sessions.length ? html`<section class="card"><h2>Recordings</h2><ul class="plain">${p.sessions.map(s => html`<li><a href="#/scribe/${s.id}">${day(s.created_at)}</a></li>`)}</ul></section>` : ''}
      ${p.stays.length ? html`<section class="card"><h2>Admissions</h2><ul class="plain">${p.stays.map(s => html`<li><a href="#/ward/${s.id}">${day(s.admitted_at)}</a> ${s.discharged_at ? 'Discharged' : 'In the ward'}</li>`)}</ul></section>` : ''}</div></div>`);
};
Object.assign(acts, {
  pEdit: async () => { if (await editPatient(S.patient)) go('/patient/' + S.patient.id); },
  pVisit: async () => {
    const open = S.patient.visits.find(v => ['waiting', 'ongoing'].includes(v.status) && (atDesk() || own(v))), first = S.boot.settings.services[0];
    if (atDesk()) { if (open) return toast(`${S.patient.name} is already in the queue.`); await api('POST', '/visits', { patient_id: S.patient.id, status: 'waiting', service: first?.name || '', amount: first?.price || 0 }); toast(`${S.patient.name} is checked in.`); return go('/queue'); }
    if (open) { await api('PATCH', '/visits/' + open.id, { status: 'ongoing' }); return go('/visit/' + open.id); }
    const v = await api('POST', '/visits', { patient_id: S.patient.id, status: 'ongoing', service: first?.name || '', amount: first?.price || 0 }); go('/visit/' + v.id);
  },
  pUnshare: async el => { await api('DELETE', `/patients/${S.patient.id}/share/${el.dataset.id}`); toast('No longer shared'); go('/patient/' + S.patient.id); },
  pMore: el => menu(el, [S.boot.me && S.boot.doctors.length > 1 && { name: 'Share with a colleague', icon: 'people', run: async () => {
    const got = await formBox(html`<h2>Share ${S.patient.name}</h2><p>Your colleague can read everything you wrote about this patient, and what you write later. They cannot change it. You can stop sharing at any time; the medical history they already received stays with them.</p><label>Colleague<select name="doctor_id">${S.boot.doctors.filter(d => d.id !== S.boot.me.doctor_id).map(d => html`<option value="${d.id}">${d.name}</option>`)}</select></label><div class="row end"><button value="">Cancel</button><button value="ok" class="primary">Share</button></div>`);
    if (got) { await api('POST', `/patients/${S.patient.id}/share`, got); toast('Shared'); go('/patient/' + S.patient.id); } } }, { name: 'Delete this patient', icon: 'bin', danger: true, run: async () => {
    if (!await confirmBox(`Delete ${S.patient.name}?`, S.boot.me ? 'This deletes every visit, prescription, recording and report you wrote for this patient. If another doctor here also treats them, that doctor keeps their own part. It cannot be undone.' : 'This deletes the patient with every visit, prescription, recording and report. It cannot be undone.', 'Delete everything')) return;
    await api('DELETE', '/patients/' + S.patient.id); toast('Patient deleted'); go('/patients');
  } }]),
});
