// In-patients: admissions, ward rounds and the discharge summary.
import { html, $, icon, api, toast, formBox, confirmBox, day, dayIn, dated, time, about, prose, debounce } from './ui.js';
import { S, pages, acts, inputs, forms, leaving, go, show, head, avatar, empty, pickList, choosePatient, doctor, own } from './core.js';
import { noteDoc, printDoc } from './rx.js';

let W = null, checks = [];
const stayed = s => { const n = Math.max(1, Math.ceil(((s.discharged_at || Date.now()) - s.admitted_at) / 864e5)); return `Day ${n}`; };
pages.ward = async (id, current) => {
  if (id) { const s = await api('GET', '/stays/' + id); if (!current()) return; W = s; checks = []; return draw(); }
  const list = await api('GET', '/stays'); if (!current()) return;
  const now = list.filter(s => !s.discharged_at), gone = list.filter(s => s.discharged_at), row = s => html`<a class="prow2" href="#/ward/${s.id}">${avatar(s.name)}<span><b>${s.name}</b><small>${[about(s), s.reason].filter(Boolean).join(' · ')}</small></span><span class="tag">${[s.ward, s.bed && 'Bed ' + s.bed].filter(Boolean).join(', ') || 'No bed set'}</span><span class="dim">${s.discharged_at ? 'Left ' + dayIn(s.discharged_at) : stayed(s)}</span>${icon('right')}</a>`;
  show(html`${head('Ward', html`<button class="primary" data-act="wAdmit">${icon('plus')} Admit a patient</button>`)}${now.length ? html`<div class="card flush">${now.map(row)}</div>` : empty('bed', 'Nobody is admitted', 'Admit a patient to keep daily notes and write the discharge summary from them.')}${gone.length ? html`<h2 class="gap">Discharged</h2><div class="card flush">${gone.map(row)}</div>` : ''}`);
};
function draw() {
  if (!location.hash.startsWith('#/ward/' + W?.id)) return; // Undo was pressed after leaving the page
  const s = W, read = !own(s), out = read || !!s.discharged_at;
  show(html`<header class="top"><a class="icon" href="#/ward" aria-label="Back to the ward">${icon('back')}</a><div class="ident">${avatar(s.name, 'big')}<div><h1>${s.name}</h1><p>${[about(s), s.ward, s.bed && 'Bed ' + s.bed, 'Admitted ' + dayIn(s.admitted_at), s.doctor].filter(Boolean).join(' · ')}</p></div></div>
    ${read ? html`<p class="dim">Shared by ${s.doctor}. You can read it but not change it.</p>` : html`<div class="row"><button data-act="wEdit">${icon('edit')} Edit</button>${out ? html`<button data-act="wBack">Undo discharge</button>` : html`<button class="primary" data-act="wOut">Discharge</button>`}<button class="icon" data-act="wDel" aria-label="Delete this admission">${icon('bin')}</button></div>`}</header>
    ${s.history.allergies?.length ? html`<p><span class="tag bad">${icon('warn')} Allergy: ${s.history.allergies.map(a => a.name).join(', ')}</span></p>` : ''}
    <div class="cols"><div><section class="card"><h2>Ward notes</h2>${out ? '' : html`<form data-form="wRound"><textarea id="round" name="text" rows="3" required placeholder="Today's progress, findings and changes" aria-label="Ward note" maxlength="5000"></textarea><div class="row"><input class="grow" name="vitals" placeholder="Vitals, e.g. BP 124/80, pulse 82, 98.6 °F" aria-label="Vitals" maxlength="200"><button type="button" class="icon" data-act="speak" data-into="#round" aria-label="Speak instead">${icon('mic')}</button><button class="primary">Add note</button></div></form>`}
      <ol class="time">${s.rounds.map((r, i) => html`<li><div class="row"><b>${day(r.at)}, ${time(r.at)}</b><span class="grow"></span>${out ? '' : html`<button class="icon" data-act="wCut" data-i="${i}" aria-label="Delete this note">${icon('x')}</button>`}</div>${r.vitals ? html`<p class="dim">${r.vitals}</p>` : ''}${prose(r.text)}</li>`)}<li><b>${day(s.admitted_at)}, ${time(s.admitted_at)}</b><p>Admitted. ${s.reason}</p></li></ol></section></div>
    <div><section class="card"><div class="row"><h2>Discharge summary</h2><span class="grow"></span>${read ? '' : html`<button class="soft" data-act="wWrite">${icon('spark')} ${s.sections.length ? 'Write again' : 'Write from the notes'}</button>`}</div>${checks.length ? html`<div class="warns">${checks.map(c => html`<p class="care">${icon('warn')}<span>${c}</span></p>`)}</div>` : ''}
      ${s.sections.length ? html`${s.sections.map((x, i) => html`<label>${x.title}<textarea rows="1" data-input="wSec" data-i="${i}" ${read ? 'readonly' : ''}>${x.content}</textarea></label>`)}<div class="row end"><button class="primary" data-act="wPrint">${icon('print')} Print</button></div>` : html`<p class="dim">BolRx turns the ward notes into a summary that you can edit and print.</p>`}</section></div></div>`);
}
const patch = async p => { const id = W.id, s = await api('PATCH', '/stays/' + id, p); if (W?.id === id) W = s; };
const saveSecs = debounce(() => W && patch({ sections: W.sections }), 600);
leaving.push(() => saveSecs.now());
inputs.wSec = el => { W.sections[el.dataset.i].content = el.value; saveSecs(); };
forms.wRound = async f => { await patch({ rounds: [{ at: Date.now(), text: f.text.value.trim(), vitals: f.vitals.value.trim() }, ...W.rounds] }); draw(); };
const fields = (s = {}) => html`<div class="fields"><label>Ward<input name="ward" value="${s.ward}" maxlength="80"></label><label>Bed<input name="bed" value="${s.bed}" maxlength="40"></label>${s.id || S.boot.me ? '' : html`<label class="wide">Doctor${pickList('doctor_id', S.boot.doctors.map(d => [d.id, d.name]), doctor().id, 'Doctor')}</label>`}<label class="wide">Reason for admission<textarea name="reason" rows="3" maxlength="2000">${s.reason}</textarea></label></div><div class="row end"><button value="">Cancel</button><button value="ok" class="primary">Save</button></div>`;
Object.assign(acts, {
  wAdmit: async () => { const p = await choosePatient('Who is being admitted?'); if (!p) return; const got = await formBox(html`<h2>Admit ${p.name}</h2>${fields()}`); if (got) go('/ward/' + (await api('POST', '/stays', { patient_id: p.id, ...got })).id); },
  wEdit: async () => { const got = await formBox(html`<h2>Edit admission</h2>${fields(W)}`); if (got) { await patch(got); draw(); } },
  wCut: async el => { const before = W.rounds; await patch({ rounds: before.filter((_, i) => i !== Number(el.dataset.i)) }); draw(); toast('Note deleted', async () => { await patch({ rounds: before }); draw(); }); },
  wWrite: async el => { if (W.sections.length && !await confirmBox('Write the summary again?', 'Your changes to the summary will be replaced.', 'Write again')) return; el.classList.add('busy'); try { const id = W.id, r = await api('POST', `/stays/${id}/summary`); if (W?.id === id) { W = r; checks = r.checks; if (location.hash.startsWith('#/ward/')) draw(); } } finally { el.classList.remove('busy'); } },
  wPrint: async () => { await saveSecs.now(); return printDoc(noteDoc('Discharge summary', [['Stay', html`<p>Admitted ${dated(W.admitted_at)}${W.discharged_at ? `, discharged ${dated(W.discharged_at)}` : ''}${W.ward ? `, ${W.ward}` : ''}${W.bed ? `, bed ${W.bed}` : ''}</p>`], ...W.sections.filter(x => x.content.trim()).map(x => [x.title, html`${prose(x.content)}`])], W, S.boot.doctors.find(d => d.id === W.doctor_id), new Date(W.discharged_at || Date.now()).toLocaleDateString('en-CA'))); },
  wOut: async () => { await patch({ discharged: true }); draw(); toast(`${W.name} is discharged`, async () => { await patch({ discharged: false }); draw(); }); }, wBack: async () => { await patch({ discharged: false }); draw(); },
  wDel: async () => { if (await confirmBox('Delete this admission?', 'The ward notes and summary are deleted. The patient record stays. This cannot be undone.', 'Delete')) { await api('DELETE', '/stays/' + W.id); W = null; go('/ward'); } },
});
