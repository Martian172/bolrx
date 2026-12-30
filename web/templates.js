// Note formats and saved prescription sets.
import { html, $, icon, api, toast, confirmBox, formBox, prose } from './ui.js';
import { S, set, pages, acts, changes, inputs, forms, go, show, head, empty, patchSet } from './core.js';
import { padText } from './rx.js';

let view = 'mine', find = '', F = null;
const reload = async () => { S.boot = await api('GET', '/boot'); };

pages.templates = async (sub, current) => {
  if (['mine', 'all', 'sets'].includes(sub)) view = sub;
  const sets = await api('GET', '/sets');
  if (!current()) return;
  S.sets = sets; draw();
};
function draw() {
  show(html`${head('Formats and sets', html`<button data-act="tDraft">${icon('spark')} Describe it, AI drafts it</button><a class="btn primary" href="#/format/new">${icon('plus')} New format</a>`)}
    <div class="bar"><div class="seg">${[['mine', 'My formats'], ['all', 'All formats'], ['sets', 'Prescription sets']].map(([k, n]) => html`<button aria-pressed="${view === k}" data-act="tView" data-v="${k}">${n}</button>`)}</div>${view === 'sets' ? '' : html`<input type="search" data-input="tFind" value="${find}" placeholder="Search formats" aria-label="Search formats">`}</div><div id="tcards">${cards()}</div>`);
}
function cards() {
  if (view === 'sets') return S.sets.length ? html`<div class="tcards">${S.sets.map(s => html`<article class="card tcard"><h3>${s.name}</h3><div class="peek">${prose(padText(s.pad))}</div><div class="row"><span class="grow"></span><button class="icon" data-act="setDel" data-id="${s.id}" aria-label="Delete ${s.name}">${icon('bin')}</button></div></article>`)}</div>` : empty('star', 'No saved sets yet', 'Fill a pad once for a common problem, then press Saved sets and Save this pad. Next time it takes one click.');
  const main = set().defaults.templates, list = S.boot.templates.filter(t => (view === 'all' || t.saved) && `${t.name} ${t.about} ${t.group}`.toLowerCase().includes(find.toLowerCase()));
  return list.length ? html`<div class="tcards">${list.map(t => html`<article class="card tcard"><div class="row"><h3>${t.name}</h3>${main.includes(t.id) ? html`<span class="tag go">Used by default</span>` : ''}</div><p class="dim">${t.about}</p>
    <div class="peek">${t.kind === 'pad' ? html`<ul>${['Symptoms and history', 'Vitals and examination', 'Diagnosis with ICD-10 code', 'Medicines', 'Tests, advice and next visit'].map(x => html`<li>${x}</li>`)}</ul>` : t.kind === 'raw' ? html`<p>${t.instructions}</p>` : html`<ul>${t.sections.map(s => html`<li>${s.title}</li>`)}</ul>`}</div>
    <div class="row">${t.kind === 'pad' ? html`<span class="fine">Always available</span>` : t.mine ? html`<a class="btn" href="#/format/${t.id}">${icon('edit')} Edit</a><button class="icon" data-act="tDel" data-id="${t.id}" aria-label="Delete ${t.name}">${icon('bin')}</button>` : html`<a class="btn" href="#/format/${t.id}">${icon('copy')} Copy and edit</a>`}<span class="grow"></span>${t.kind === 'pad' || t.mine ? '' : html`<label class="switch"><input type="checkbox" role="switch" data-change="tSave" data-id="${t.id}" ${t.saved ? 'checked' : ''}><i></i>In my formats</label>`}<button class="link" data-act="tMain" data-id="${t.id}">${main.includes(t.id) ? 'Stop using by default' : 'Use by default'}</button></div></article>`)}</div>` : empty('search', 'No format found', 'Look in All formats, or make your own.');
}
inputs.tFind = el => { find = el.value; $('#tcards').innerHTML = cards(); };
changes.tSave = async el => { const lib = set().library.filter(x => x !== el.dataset.id); await patchSet({ library: el.checked ? [...lib, el.dataset.id] : lib }); await reload(); draw(); toast(el.checked ? 'Added to My formats' : 'Removed from My formats'); };

const blank = { name: '', about: '', kind: 'sections', instructions: '', plain: false, sections: [{ title: 'Complaints', instruction: '', type: 'text', rx: 'complaints' }] };
pages.format = async id => {
  const t = S.boot.templates.find(x => x.id === id);
  F = S.draft || structuredClone(t || blank); S.draft = null;
  if (t && !t.mine) F.name = `${t.name} (mine)`;
  F.id = t?.mine ? t.id : null; drawFormat();
};
function drawFormat() {
  show(html`<header class="top"><a class="icon" href="#/templates" aria-label="Back to formats">${icon('back')}</a><div><h1>${F.id ? 'Edit format' : 'New format'}</h1></div><span class="grow"></span></header>
    <form class="card formatform" data-form="format"><div class="fields"><label>Name<input data-input="fName" value="${F.name}" maxlength="80" required></label><label>What is it for?<input data-input="fAbout" value="${F.about}" maxlength="200"></label></div>
      <div class="seg">${[['sections', 'Build it from sections'], ['raw', 'Describe it in my own words']].map(([k, n]) => html`<button type="button" aria-pressed="${F.kind === k}" data-act="fKind" data-v="${k}">${n}</button>`)}</div>
      ${F.kind === 'raw' ? html`<label>Paste a sample or describe the layout<textarea data-input="fRaw" rows="12" maxlength="8000" placeholder="Dear Dr ...&#10;Thank you for seeing [patient] with ...">${F.instructions}</textarea></label>`
        : html`<ol class="secs">${F.sections.map((s, i) => html`<li data-i="${i}"><div class="grow"><input data-input="fSec" data-f="title" value="${s.title}" placeholder="Section title" aria-label="Section title" maxlength="120" required><textarea data-input="fSec" data-f="instruction" rows="1" placeholder="What belongs here?" aria-label="What belongs here" maxlength="1000">${s.instruction}</textarea></div><label class="tick"><input type="checkbox" data-change="fMeds" ${s.type === 'meds' ? 'checked' : ''}>Medicines table</label><button type="button" class="icon" data-act="fUp" aria-label="Move up" ${i ? '' : 'disabled'}><span class="turn">${icon('down')}</span></button><button type="button" class="icon" data-act="fCut" aria-label="Remove section">${icon('x')}</button></li>`)}</ol><button type="button" data-act="fNew">${icon('plus')} Add a section</button>`}
      <label class="tick"><input type="checkbox" data-change="fPlain" ${F.plain ? 'checked' : ''}>The patient reads this one, so use simple words</label><div class="row end"><a class="btn" href="#/templates">Cancel</a><button class="primary">Save format</button></div></form>`);
}
const at = el => F.sections[el.closest('[data-i]').dataset.i];
Object.assign(inputs, { fName: el => { F.name = el.value; }, fAbout: el => { F.about = el.value; }, fRaw: el => { F.instructions = el.value; }, fSec: el => { at(el)[el.dataset.f] = el.value; } });
changes.fMeds = el => { at(el).type = el.checked ? 'meds' : 'text'; at(el).rx = el.checked ? 'meds' : ''; }; changes.fPlain = el => { F.plain = el.checked; };
forms.format = async () => { const { id, name, about, kind, instructions, plain, sections } = F, body = { name, about, kind, instructions, plain, sections: sections.filter(s => s.title.trim()) }; await api(id ? 'PUT' : 'POST', '/templates' + (id ? '/' + id : ''), body); await reload(); toast('Format saved'); view = 'mine'; go('/templates'); };
Object.assign(acts, {
  tView: el => { view = el.dataset.v; draw(); }, fKind: el => { F.kind = el.dataset.v; drawFormat(); }, fNew: () => { F.sections.push({ title: '', instruction: '', type: 'text', rx: '' }); drawFormat(); $('.secs li:last-child input').focus(); },
  fCut: el => { F.sections.splice(el.closest('[data-i]').dataset.i, 1); drawFormat(); }, fUp: el => { const i = Number(el.closest('[data-i]').dataset.i); F.sections.splice(i - 1, 0, F.sections.splice(i, 1)[0]); drawFormat(); },
  tMain: async el => { const t = set().defaults.templates, id = el.dataset.id; if (t.length === 1 && t[0] === id) return toast('Keep at least one format as the default.'); await patchSet({ defaults: { templates: t.includes(id) ? t.filter(x => x !== id) : [...t, id].slice(-4) } }); draw(); },
  tDel: async el => { const t = S.boot.templates.find(x => x.id === el.dataset.id); if (!await confirmBox(`Delete ${t.name}?`, 'Notes already written with it are kept.', 'Delete')) return; await api('DELETE', '/templates/' + t.id); const left = set().defaults.templates.filter(x => x !== t.id); await patchSet({ defaults: { templates: left.length ? left : ['pad'] } }); await reload(); draw(); },
  setDel: async el => { const s = S.sets.find(x => x.id === el.dataset.id); S.sets = await api('DELETE', '/sets/' + s.id); draw(); toast(`${s.name} deleted`, async () => { S.sets = await api('POST', '/sets', { name: s.name, pad: s.pad }); draw(); }); },
  tDraft: async () => {
    const got = await formBox(html`<h2>Describe the note you want</h2><p class="dim">You can change everything before saving it.</p><textarea name="text" rows="5" required placeholder="e.g. A physiotherapy referral with the injury, what the patient cannot do, exercises to start and when to review" aria-label="Describe the note you want"></textarea><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">${icon('spark')} Draft it</button></div>`);
    if (!got) return; toast('Drafting your format');
    S.draft = { ...blank, ...await api('POST', '/templates/draft', { description: got.text }) }; go('/format/new');
  },
});
