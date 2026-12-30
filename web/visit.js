// One visit: the prescription pad with its tabs, the side panel and the finish bar.
import { html, $, $$, icon, api, toast, fail, dialog, formBox, confirmBox, menu, money, nice, plus, iso, time, day, dayIn, about, initials, debounce, prose, copyText } from './ui.js';
import { S, set, pages, acts, changes, inputs, forms, leaving, go, show, avatar, example, empty, pickList, editPatient, speakInto } from './core.js';
import { PARTS, rowText, padText, vitalsText, bmi, rxDoc, dietDoc, noteDoc, printDoc, patientTexts, BOTH, otherLang, shareText, waNumber, drawing, bodyShape } from './rx.js';
import { vitalInputs, payBox, pickFiles, sendFile } from './queue.js';
import { drawScribe, useVisit, recordNow } from './scribe.js';

let V = null, tab = 'pad', side = 'scribe', proposal = null;
export const current = () => V;
const locked = () => V.status === 'done' || V.status === 'cancelled';
const KIND = { conditions: 'Conditions', medications: 'Regular medicines', allergies: 'Allergies', surgeries: 'Operations', family: 'Family history', lifestyle: 'Habits' };

/* ---------- Saving ---------- */

const say = t => { const el = $('#saved'); if (el) el.textContent = t; };
const saving = fn => { let id; const d = debounce(async () => { const v = id; try { await fn(v); if (V === v) say('Saved'); } catch (e) { if (V === v) { say('Not saved'); setTimeout(() => { if (V === v) { id = v; d(); } }, 4000); } if (!e.offline) throw e; } }, 500); const go = () => { id = V; say('Saving'); d(); }; go.now = () => d.now(); return go; };
/* Reception may add vitals, or a second computer may have this visit open. So only what changed here is sent,
   and what changed elsewhere is taken in when nobody is typing in this window. */
const flat = p => { const { vitals, ...rest } = p, out = {}; for (const [k, x] of Object.entries(rest)) out[k] = JSON.stringify(x); for (const [k, x] of Object.entries(vitals || {})) out['vitals.' + k] = JSON.stringify(x); return out; };
const nested = o => { const out = {}; for (const [k, x] of Object.entries(o)) if (k.startsWith('vitals.')) (out.vitals ||= {})[k.slice(7)] = JSON.parse(x); else out[k] = JSON.parse(x); return out; };
const settle = v => { v.base = flat(v.pad); v.seen = { ...v.base }; };
const typing = () => document.activeElement?.matches('#work input, #work textarea, #work select') || $('#dialog').open;
function takeIn(v, theirs) {
  const mine = flat(v.pad), got = flat(theirs), fresh = Object.keys(got).filter(k => got[k] !== v.seen[k] && mine[k] === v.base[k]);
  if (!fresh.length || V !== v || typing()) return;
  for (const k of fresh) { v.base[k] = v.seen[k] = got[k]; if (k.startsWith('vitals.')) v.pad.vitals[k.slice(7)] = JSON.parse(got[k]); else v.pad[k] = JSON.parse(got[k]); }
  if (['pad', 'overview'].includes(tab)) drawWork();
}
const savePad = saving(async v => {
  const now = flat(v.pad), changed = Object.fromEntries(Object.entries(now).filter(([k, x]) => x !== v.base[k]));
  const r = await api('PATCH', '/visits/' + v.id, { pad: nested(changed) }), saved = flat(r.pad);
  for (const k in changed) { v.base[k] = changed[k]; v.seen[k] = saved[k] ?? changed[k]; }
  takeIn(v, r.pad);
  if (V === v) { V.warnings = r.warnings; V.generics = r.generics; warn(r.warnings); }
});
setInterval(async () => { const v = V; if (!v || document.hidden || typing()) return; try { const r = await api('GET', `/visits/${v.id}/pad`); if (V !== v || typing()) return; if (r.status !== v.status && !S.rec) return reload(); takeIn(v, r.pad); } catch { /* tried again soon */ } }, 12000);
const saveHistory = saving(async v => { v.patient.history = (await api('PUT', `/patients/${v.patient_id}/history`, v.patient.history)).history; const r = await api('PATCH', '/visits/' + v.id, {}); if (V === v) { warn(r.warnings); drawHead(); } });
const saveDiet = saving(v => api('PATCH', '/visits/' + v.id, { diet: v.diet }));
const saveInk = saving(v => api('PATCH', '/visits/' + v.id, { canvas: v.canvas }));
export const flush = () => Promise.all([savePad, saveHistory, saveDiet, saveInk].map(f => f.now()));
leaving.push(() => V && flush());

/* ---------- Page ---------- */

pages.visit = async (id, current, sub) => {
  if (V) await flush();
  const got = await api('GET', '/visits/' + id);
  if (!current()) return;
  if (got.shared) return show(html`<header class="top"><a class="icon" href="#/patient/${got.patient_id}" aria-label="Back to the patient">${icon('back')}</a><div class="ident">${avatar(got.patient.name, 'big')}<div><h1>${got.patient.name}</h1><p>${nice(got.day)}. Shared by ${got.doctor?.name}. You can read it but not change it.</p></div></div></header><div class="paper">${rxDoc(got)}</div>`);
  V = got; settle(V); proposal = null; tab = sub || 'pad';
  useVisit(V);
  document.body.classList.add('desk');
  draw();
  if (S.startVoice === id) { S.startVoice = ''; side = 'scribe'; drawSide(); recordNow().catch(fail); }
  return () => { document.body.classList.remove('desk'); V = null; useVisit(null); };
};
export async function reload() { const id = V?.id; if (!id) return; await flush(); const v = await api('GET', '/visits/' + id); if (V?.id === id) { V = v; settle(V); useVisit(V, true); draw(); } }

const TABS = [['overview', 'Overview', 'heart'], ['pad', 'Pad', 'edit'], ['canvas', 'Drawing', 'draw'], ['diet', 'Diet plan', 'food'], ['records', 'Reports', 'file'], ['scores', 'Scores', 'list']];
function draw() {
  show(html`<header class="vhead" id="vhead"></header>
    <nav class="tabs vtabs" role="tablist" aria-label="Visit">${TABS.map(([k, n, i]) => html`<button role="tab" aria-selected="${tab === k}" data-act="vTab" data-v="${k}">${icon(i)} ${n}${k === 'records' && V.records.length ? html` <b>${V.records.length}</b>` : ''}</button>`)}<span class="grow"></span><span id="saved" class="dim" role="status"></span></nav>
    <div class="vbody"><div id="work"></div><aside id="aside"></aside></div><div class="finish" id="finish"></div>`);
  drawHead(); drawWork(); drawSide(); drawBar();
}
function drawHead() {
  const p = V.patient, h = p.history, el = $('#vhead'); if (!el) return;
  el.innerHTML = html`<a class="icon" href="#/queue" aria-label="Back to the queue">${icon('back')}</a>${avatar(p.name, 'big')}<div class="ident"><h1>${p.name} ${example(p)}</h1><p>${[about(p), p.code, p.phone, V.token && 'Token ' + V.token].filter(Boolean).join(' · ')}</p></div>
    <div class="flags">${h.allergies.length ? html`<span class="tag bad">${icon('warn')} Allergy: ${h.allergies.map(a => a.name).join(', ')}</span>` : ''}${h.conditions.filter(c => c.status === 'Y').slice(0, 4).map(c => html`<span class="tag">${c.name}</span>`)}</div>
    <div class="row"><button class="icon" data-act="vPatient" aria-label="Edit patient" title="Edit patient">${icon('edit')}</button>${p.phone ? html`<a class="btn icon" href="tel:${p.phone}" aria-label="Call" title="Call">${icon('phone')}</a>` : ''}<button class="icon" data-act="vShare" aria-label="Send on WhatsApp" title="Send on WhatsApp">${icon('wa')}</button><button class="icon" data-act="vMore" aria-label="More">${icon('more')}</button></div>`;
}
const drawWork = () => { const el = $('#work'); if (el) { el.innerHTML = { overview, pad: padView, canvas: canvasView, diet: dietView, records: recordsView, scores: scoresView }[tab](); if (tab === 'canvas') wireInk(); if (tab === 'pad') warn(V.warnings); } };

/* ---------- The pad ---------- */

const COLS = {
  symptoms: { ic: 'heart', add: 'Add a symptom', code: true, cols: [['name', 'Symptom', 'grow2', 'symptoms'], ['since', 'Since', 'w7', 'since'], ['severity', 'Severity', 'w7'], ['details', 'Details', 'grow2']] },
  exam: { add: 'Add a finding, e.g. Throat', cols: [['name', 'Examined', 'grow1', 'exam'], ['details', 'Finding', 'grow3']] },
  diagnosis: { add: 'Add a diagnosis', code: true, cols: [['name', 'Diagnosis', 'grow2', 'diagnosis'], ['status', 'Status', 'w7'], ['details', 'Details', 'grow1']] },
  meds: { add: 'Add a medicine', cols: [['name', 'Medicine', 'grow3', 'meds'], ['dose', 'Dose', 'w7', 'dose'], ['frequency', 'When', 'w7', 'frequency'], ['timing', 'Food', 'w7', 'timing'], ['duration', 'For', 'w6', 'duration'], ['notes', 'Notes', 'grow1']] },
  tests: { add: 'Add a test', cols: [['name', 'Test', 'grow2', 'tests'], ['details', 'Note', 'grow2']] },
  advice: { add: 'Add advice', cols: [['name', 'Advice', 'grow3', 'advice']] },
};
const CHOICES = { severity: ['', 'Mild', 'Moderate', 'Severe'], status: ['', 'Confirmed', 'Suspected'] };

function padView() {
  return html`${locked() ? html`<div class="note-bar">${V.no_rx ? 'Ended without a prescription' : 'Finished'} at ${time(V.ended_at)}. <button class="link" data-act="vReopen">Make changes</button></div>` : html`<form class="anything" data-form="fill">${icon('spark')}<input id="anything" name="text" placeholder="Type anything: fever 3 days, BP 130/80, Dolo 650 twice a day for 3 days" aria-label="Type anything to fill the pad" maxlength="4000" autocomplete="off"><button type="button" class="icon" data-act="speak" data-into="#anything" aria-label="Speak instead">${icon('mic')}</button><button class="primary">Fill</button></form>`}
    <fieldset class="pad" ${locked() ? 'disabled' : ''}><div id="p-history">${historyView()}</div><div id="p-symptoms">${part('symptoms')}</div><div id="p-vitals">${vitalsView()}</div>
      ${['exam', 'diagnosis', 'meds', 'tests', 'advice'].map(k => html`<div id="p-${k}">${part(k)}</div>`)}
      <section class="sec"><h2>Next visit</h2><div class="secbody"><div class="row tight">${[['3 days', 3], ['1 week', 7], ['2 weeks', 14], ['1 month', 30], ['3 months', 90]].map(([n, d]) => html`<button type="button" class="mini" data-act="fDays" data-n="${d}">${n}</button>`)}</div>
        <div class="two"><label>Date<input type="date" id="fdate" data-input="fDate" value="${V.pad.followup.date}"><small id="fsay">${nice(V.pad.followup.date, true)}</small>${V.pad.followup.unsure ? html`<p class="why" id="funsure">${icon('warn')} ${V.pad.followup.unsure} <button type="button" class="link" data-act="fOk">It is right</button></p>` : ''}</label><label>Note<input data-input="fNote" value="${V.pad.followup.note}" placeholder="What to bring, when to come sooner" maxlength="500"></label></div><label>Refer to<input data-input="refer" value="${V.pad.refer}" placeholder="Doctor or speciality" maxlength="500"></label></div></section>
      <section class="sec"><h2>Private note</h2><div class="secbody"><textarea data-input="private" rows="2" placeholder="Only for you. Never printed or shared." maxlength="5000">${V.pad.private}</textarea></div></section></fieldset>`;
}
function part(k) {
  const c = COLS[k], rows = V.pad[k];
  return html`<section class="sec" data-part="${k}"><h2>${PARTS[k]}${rows.length ? html` <small>${rows.length}</small>` : ''}</h2><div class="secbody">
    ${k === 'meds' ? html`<div id="warns"></div>` : ''}
    ${rows.length && k !== 'advice' ? html`<div class="cols-h" aria-hidden="true"><i></i>${c.cols.map(([, n, w]) => html`<span class="${w}">${n}</span>`)}<i></i></div>` : ''}
    ${rows.map((r, i) => html`<div class="r ${r.unsure ? 'unsure' : ''} ${r.absent ? 'absent' : ''}" data-i="${i}"><button type="button" class="grip" draggable="true" aria-label="Move ${r.name}. Use the up and down arrow keys" title="Drag to reorder">${icon('grip')}</button>
      ${c.cols.map(([f, n, w, s]) => CHOICES[f] ? html`<select class="${w}" data-change="cell" data-f="${f}" aria-label="${n}">${CHOICES[f].map(o => html`<option value="${o}" ${o === (r[f] || '') ? 'selected' : ''}>${o || '–'}</option>`)}</select>`
        : f === 'name' ? html`<span class="cell ${w}">${k === 'symptoms' ? html`<button type="button" class="has" data-act="absent" title="Switch between has and does not have" aria-label="${r.absent ? 'Does not have' : 'Has'}">${r.absent ? 'No' : 'Has'}</button>` : ''}<input data-input="cell" data-f="name" data-suggest="${s}" value="${r.name}" aria-label="${n}" autocomplete="off">${c.code && r.code ? html`<code title="ICD-10">${r.code}</code>` : ''}</span>`
        : html`<input class="${w}" data-input="cell" data-f="${f}" ${s ? html`data-suggest="${s}"` : ''} value="${r[f]}" aria-label="${n}" placeholder="${n}" autocomplete="off">`)}
      <button type="button" class="icon x" data-act="rowDel" aria-label="Remove ${r.name}">${icon('x')}</button>
      ${r.unsure ? html`<p class="why">${icon('warn')} ${r.unsure} <button type="button" class="link" data-act="rowOk">It is right</button></p>` : r.said && r.show ? html`<p class="heard">Heard: “${r.said}”</p>` : ''}
      ${r.said && !r.unsure ? html`<button type="button" class="icon q" data-act="rowSaid" aria-label="Show the words this came from" title="Show the words this came from">${icon('quote')}</button>` : html`<i class="q"></i>`}</div>`)}
    ${locked() ? (rows.length ? '' : html`<p class="dim">Nothing added.</p>`) : html`<div class="adder">${icon('plus')}<input data-add="${k}" data-suggest="${k}" placeholder="${c.add}" aria-label="${c.add}" autocomplete="off"></div>`}</div></section>`;
}
const redraw = k => { const el = $('#p-' + k); if (!el) return; el.innerHTML = k === 'history' ? historyView() : k === 'vitals' ? vitalsView() : part(k); if (k === 'meds') warn(V.warnings); };

function warn(list) {
  V.warnings = list;
  const el = $('#warns'); if (el) el.innerHTML = list.length ? html`<div class="warns">${list.map(w => html`<p class="${w.level}">${icon('warn')}<span>${w.text}</span></p>`)}<small>Checks common allergies, interactions and age limits only. It does not replace your judgement.</small></div>` : '';
}

const HIGH = { temp: v => v >= 100.4, pulse: v => v > 100, spo2: () => false, rr: v => v > 20, sugar: v => v >= 200 }, LOW = { temp: v => v < 95, pulse: v => v < 50, spo2: v => v < 94, rr: v => v < 10, sugar: v => v < 70 };
const adult = () => { const a = V.patient.age; return !/^\d+$/.test(a) || Number(a) >= 16; };
function level(k, value) {
  if (!value) return '';
  if (k === 'bp') { const [s, d] = value.split('/').map(Number); return !adult() ? '' : s >= 140 || d >= 90 ? 'High' : s && s < 90 ? 'Low' : ''; }
  const n = parseFloat(value); if (Number.isNaN(n) || (['pulse', 'rr'].includes(k) && !adult())) return '';
  return HIGH[k]?.(n) ? 'High' : LOW[k]?.(n) ? 'Low' : '';
}
const vitalsView = () => html`<section class="sec"><h2>Vitals</h2><div class="secbody"><div class="vit">${S.boot.vitals.filter(x => set().vitals.includes(x.key) || V.pad.vitals[x.key]).map(x => { const l = level(x.key, V.pad.vitals[x.key]); return html`<label class="${l ? 'off' : ''}">${x.name}<span class="unit"><input data-input="vital" data-k="${x.key}" value="${V.pad.vitals[x.key]}" placeholder="–" maxlength="12"><small>${x.unit}</small></span><em>${l}</em>${V.heard?.[x.key] ? html`<button type="button" class="link" data-act="useHeard" data-k="${x.key}" title="The recording says something different. Press to use it.">Heard ${V.heard[x.key]}. Use it</button>` : ''}</label>`; })}<label>BMI<span class="unit"><output id="bmi">${bmi(V.pad.vitals) || '–'}</output></span></label></div></div></section>`;

function historyView() {
  const h = V.patient.history, list = [...new Set([...set().conditions, ...h.conditions.map(c => c.name)])];
  const st = n => h.conditions.find(c => c.name.toLowerCase() === n.toLowerCase());
  return html`<section class="sec"><h2>Medical history</h2><div class="secbody">
    <div class="conds">${list.map(n => { const c = st(n); return html`<div class="cond ${c ? (c.status === 'Y' ? 'yes' : 'no') : ''}"><button type="button" data-act="cond" data-n="${n}" aria-label="${n}: ${c ? (c.status === 'Y' ? 'yes' : 'no') : 'not asked'}"><b>${c ? (c.status === 'Y' ? 'Yes' : 'No') : '–'}</b> ${n}</button>${c?.status === 'Y' ? html`<input data-input="condSince" data-n="${n}" data-suggest="since" value="${c.since}" placeholder="Since" aria-label="${n} since">` : ''}</div>`; })}</div>
    ${Object.entries(KIND).filter(([k]) => k !== 'conditions' && h[k].length).map(([k, n]) => html`<div class="hrow"><span class="lab">${n}</span><div>${h[k].map((r, i) => html`<span class="tag ${k === 'allergies' ? 'bad' : ''}">${r.name}${r.details ? html` <small>${r.details}</small>` : ''}<button type="button" data-act="hDel" data-k="${k}" data-i="${i}" aria-label="Remove ${r.name}">${icon('x')}</button></span>`)}</div></div>`)}
    ${h.none ? html`<p class="dim">No known medical history.</p>` : ''}
    <div class="row tight">${Object.entries(KIND).map(([k, n]) => html`<button type="button" class="mini" data-act="hAdd" data-k="${k}">${icon('plus')} ${n}</button>`)}<label class="tick"><input type="checkbox" data-change="hNone" ${h.none ? 'checked' : ''}>No known history</label></div></div></section>`;
}

const cellOf = el => { const r = el.closest('.r'); return [el.closest('[data-part]').dataset.part, Number(r.dataset.i)]; };
Object.assign(inputs, {
  cell: el => { const [k, i] = cellOf(el), r = V.pad[k][i]; r[el.dataset.f] = el.value; if (el.dataset.f === 'name' && k === 'diagnosis') r.code = ''; savePad(); },
  vital: el => { V.pad.vitals[el.dataset.k] = el.value; const l = level(el.dataset.k, el.value), box = el.closest('label'); box.classList.toggle('off', !!l); $('em', box).textContent = l; $('#bmi').textContent = bmi(V.pad.vitals) || '–'; savePad(); },
  condSince: el => { V.patient.history.conditions.find(c => c.name === el.dataset.n).since = el.value; saveHistory(); },
  fDate: el => { sureDate(); V.pad.followup.date = el.value; $('#fsay').textContent = nice(el.value, true); savePad(); }, fNote: el => { V.pad.followup.note = el.value; savePad(); }, refer: el => { V.pad.refer = el.value; savePad(); }, private: el => { V.pad.private = el.value; savePad(); },
});
changes.cell = el => inputs.cell(el);
changes.hNone = el => { V.patient.history.none = el.checked; saveHistory(); redraw('history'); };
function addRow(k, row) {
  const c = COLS[k], clean = { ...Object.fromEntries(c.cols.map(([f]) => [f, ''])), ...row, name: row.name.trim() };
  delete clean.mine;
  if (!clean.name) return;
  V.pad[k].push(clean); savePad(); redraw(k);
  const blank = c.cols.length > 1 && !(k === 'meds' && clean.frequency) && k !== 'tests' ? $('input:not([data-f=name])', $$(`#p-${k} .r`).at(-1)) : null;
  (blank || $(`#p-${k} .adder input`)).focus();
}
addEventListener('pick', e => {
  const el = e.target, item = e.detail;
  if (el.dataset.add) return addRow(el.dataset.add, item);
  if (el.dataset.input === 'cell') {
    const [k, i] = cellOf(el), r = V.pad[k][i]; r[el.dataset.f] = item.name;
    if (el.dataset.f === 'name') { if (item.code !== undefined) r.code = item.code; redraw(k); }
    savePad();
    const all = $$('input, select', $(`#p-${k} .r[data-i="${i}"]`)), j = all.findIndex(x => x.dataset.f === el.dataset.f);
    (all[j + 1] || $(`#p-${k} .adder input`))?.focus();
  } else if (el.dataset.input) inputs[el.dataset.input]?.(el);
});
addEventListener('keydown', e => {
  const el = e.target;
  if (e.key === 'Enter' && el.dataset?.add && el.value.trim()) { e.preventDefault(); addRow(el.dataset.add, { name: el.value }); }
  else if (e.key === 'Enter' && el.dataset?.input === 'cell') { e.preventDefault(); $('.adder input', el.closest('.sec'))?.focus(); }
  if (el.classList?.contains('grip') && ['ArrowUp', 'ArrowDown'].includes(e.key)) { e.preventDefault(); const [k, i] = cellOf(el); move(k, i, i + (e.key === 'ArrowUp' ? -1 : 1)); }
});
function move(k, from, to) {
  const rows = V.pad[k]; if (to < 0 || to >= rows.length || from === to) return;
  rows.splice(to, 0, rows.splice(from, 1)[0]); savePad(); redraw(k); $(`#p-${k} .r[data-i="${to}"] .grip`)?.focus();
}
let drag = null;
addEventListener('dragstart', e => { if (!e.target.classList?.contains('grip')) return; drag = cellOf(e.target); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setDragImage(e.target.closest('.r'), 10, 10); });
addEventListener('dragover', e => { const r = drag && e.target.closest?.('.r'); if (r && cellOf(r)[0] === drag[0]) { e.preventDefault(); $$('.r.over').forEach(x => x.classList.remove('over')); r.classList.add('over'); } });
addEventListener('drop', e => { const r = drag && e.target.closest?.('.r'); if (r) { e.preventDefault(); const [k, i] = cellOf(r); if (k === drag[0]) move(k, drag[1], i); } });
addEventListener('dragend', () => { drag = null; $$('.r.over').forEach(x => x.classList.remove('over')); });

/** Adds rows from the AI, an earlier visit or a saved set, and offers to undo. */
export async function addToPad(body, words = 'Added to the pad', before = null, heardIn = null) {
  await flush();
  const id = V.id, r = await api('POST', `/visits/${id}/add`, body);
  if (V?.id !== id) return r;
  V.pad = r.pad; settle(V); V.patient.history = r.history; V.warnings = r.warnings; V.generics = r.generics;
  const said = V.sessions.concat(heardIn || []).flatMap(s => s.notes || []).find(n => n.id === body.note_id)?.pad?.pad.vitals || body.pad?.vitals || {};
  V.heard = Object.fromEntries(Object.entries(said).filter(([k, v]) => v && r.pad.vitals[k] && v !== r.pad.vitals[k])); // typed values win, but the difference is shown
  if (tab !== 'pad') { tab = 'pad'; draw(); } else drawWork();
  drawHead();
  const n = Object.values(r.added).flat().length;
  toast(n ? `${words}: ${n} ${n === 1 ? 'item' : 'items'}` : before ? words : 'Everything was already on the pad.', n || before ? async () => {
    V.pad = before || r.before.pad; V.patient.history = r.before.history; savePad(); saveHistory(); drawWork(); drawHead();
  } : null);
  $('.r.unsure')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  return r;
}
forms.fill = async f => {
  const text = f.text.value.trim(); if (!text) return;
  const id = V.id, b = $('button.primary', f), before = structuredClone(V.pad); b.classList.add('busy');
  try { const r = await api('POST', `/visits/${id}/fill`, { text }); if (V?.id === id) {
    // The doctor typed these just now, so they replace what was there.
    for (const [k, v] of Object.entries(r.pad.vitals)) if (v) V.pad.vitals[k] = v;
    for (const k of ['date', 'note']) if (r.pad.followup[k]) V.pad.followup[k] = r.pad.followup[k]; if (r.pad.followup.unsure) V.pad.followup.unsure = r.pad.followup.unsure;
    if (r.pad.refer) V.pad.refer = r.pad.refer;
    savePad(); await addToPad(r, 'Added to the pad', before); $('#anything').focus(); } } finally { b.classList.remove('busy'); }
};

/* ---------- Other tabs ---------- */

function overview() {
  const p = V.patient, s = p.summary, seen = [V, ...V.past].filter(v => vitalsText(v.pad.vitals).length).slice(0, 6);
  return html`<section class="card"><div class="row"><h2>Patient summary</h2><span class="grow"></span><button class="soft" data-act="oSummary">${icon('spark')} ${s ? 'Refresh' : 'Write a summary'}</button></div>
      ${s ? html`<ul>${s.points.map(x => html`<li>${x}</li>`)}</ul>${s.alerts.length ? html`<div class="warns">${s.alerts.map(x => html`<p class="care">${icon('warn')}<span>${x}</span></p>`)}</div>` : ''}<p class="fine">Written by AI from this patient's records (${dayIn(s.at)}). Check it before relying on it.</p>` : html`<p class="dim">Get the main points from earlier visits, reports and history in a few lines.</p>`}</section>
    <section class="card"><h2>Vitals over time</h2>${seen.length ? html`<div class="scrollx"><table class="data"><thead><tr><th></th>${seen.map(v => html`<th>${v === V ? 'Today' : nice(v.day)}</th>`)}</tr></thead><tbody>${S.boot.vitals.filter(x => seen.some(v => v.pad.vitals?.[x.key])).map(x => html`<tr><td>${x.name} <small>${x.unit}</small></td>${seen.map(v => { const l = level(x.key, v.pad.vitals?.[x.key]); return html`<td class="${l ? 'off' : ''}">${v.pad.vitals?.[x.key] || '–'}${l ? html` <small>${l}</small>` : ''}</td>`; })}</tr>`)}</tbody></table></div>` : html`<p class="dim">No vitals recorded yet.</p>`}</section>
    <section class="card"><h2>Earlier visits</h2>${pastList()}</section>`;
}
const pastList = () => V.past.length ? html`<ol class="time">${V.past.map(v => html`<li><div class="row"><b>${nice(v.day)}</b>${v.doctor ? html`<span class="dim">${v.doctor}</span>` : ''}<span class="grow"></span>${locked() ? '' : html`<button class="mini" data-act="copyPast" data-id="${v.id}">${icon('copy')} Copy to pad</button>`}</div><div class="note">${prose(padText(v.pad, ['diagnosis', 'symptoms', 'exam', 'meds', 'tests', 'advice']) || 'Nothing written.')}</div></li>`)}</ol>` : html`<p class="dim">This is the first visit.</p>`;

let pen = { c: '#13231f', w: 5 };
const canvasView = () => html`<div class="row inkbar">${[['#13231f', 'Black'], ['#c8372d', 'Red'], ['#1f5fbf', 'Blue']].map(([c, n]) => html`<button class="dotb" style="--c:${c}" aria-pressed="${pen.c === c}" data-act="iColor" data-c="${c}" aria-label="${n}"></button>`)}<span class="seg">${[[3, 'Thin'], [5, 'Normal'], [11, 'Thick']].map(([w, n]) => html`<button aria-pressed="${pen.w === w}" data-act="iWidth" data-w="${w}">${n}</button>`)}</span>
  <button data-act="iBody" aria-pressed="${V.canvas.some(s => s.bg)}">${icon('people')} Body outline</button><span class="grow"></span><button data-act="iUndo">${icon('back')} Undo</button><button data-act="iClear">Clear</button></div><div class="inkbox" id="ink">${drawing(V.canvas)}</div><p class="fine">Draw with a mouse, finger or pen. The drawing is printed on the prescription.</p>`;
function wireInk() {
  const box = $('#ink'); if (locked()) return;
  const at = e => { const r = $('svg', box).getBoundingClientRect(); return [Math.round((e.clientX - r.left) / r.width * 1000), Math.round((e.clientY - r.top) / r.height * 620)]; };
  let line = null, el;
  box.onpointerdown = e => { e.preventDefault(); box.setPointerCapture(e.pointerId); line = { c: pen.c, w: pen.w, p: [at(e)] }; el = document.createElementNS('http://www.w3.org/2000/svg', 'polyline'); for (const [k, v] of Object.entries({ fill: 'none', stroke: line.c, 'stroke-width': line.w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) el.setAttribute(k, v); $('svg', box).append(el); };
  box.onpointermove = e => { if (!line) return; const q = at(e), l = line.p.at(-1); if (Math.hypot(q[0] - l[0], q[1] - l[1]) < 3) return; line.p.push(q); el.setAttribute('points', line.p.map(x => x.join(',')).join(' ')); };
  box.onpointerup = box.onpointercancel = () => { if (!line) return; if (line.p.length === 1) line.p.push([line.p[0][0] + 1, line.p[0][1]]); el.setAttribute('points', line.p.map(x => x.join(',')).join(' ')); V.canvas.push(line); line = null; saveInk(); };
}

function dietView() {
  const d = V.diet;
  return html`<form class="card" data-form="diet"><h2>Diet plan</h2><p class="dim">A draft suited to this patient's conditions and allergies. Change anything before you print it.</p><div class="row"><input class="grow" name="text" placeholder="Anything special? e.g. vegetarian, 1500 kcal, soft food" aria-label="Wishes for the diet plan" maxlength="1000"><button class="primary">${icon('spark')} ${d ? 'Write again' : 'Write a plan'}</button>${d ? '' : html`<button type="button" data-act="dBlank">Start empty</button>`}</div></form>
  ${d ? html`<section class="card"><input class="title" data-input="dTitle" value="${d.title}" aria-label="Title"><div class="meals">${d.meals.map((m, i) => html`<div data-i="${i}"><input data-input="meal" data-f="time" value="${m.time}" aria-label="Time" placeholder="Time"><input data-input="meal" data-f="name" value="${m.name}" aria-label="Meal" placeholder="Meal"><textarea data-input="meal" data-f="items" rows="2" aria-label="Foods" placeholder="Foods">${m.items}</textarea><button class="icon" data-act="mealDel" aria-label="Remove ${m.name}">${icon('x')}</button></div>`)}</div><button data-act="mealAdd">${icon('plus')} Add a meal</button>
    <div class="two"><label>Avoid, one per line<textarea data-input="dList" data-f="avoid" rows="5">${d.avoid.join('\n')}</textarea></label><label>Good to know, one per line<textarea data-input="dList" data-f="tips" rows="5">${d.tips.join('\n')}</textarea></label></div>
    <div class="row end"><button data-act="dPrint" class="primary">${icon('print')} Print diet plan</button></div></section>` : ''}`;
}
Object.assign(inputs, { dTitle: el => { V.diet.title = el.value; saveDiet(); }, dList: el => { V.diet[el.dataset.f] = el.value.split('\n').map(x => x.trim()).filter(Boolean); saveDiet(); }, meal: el => { V.diet.meals[el.closest('[data-i]').dataset.i][el.dataset.f] = el.value; saveDiet(); } });
forms.diet = async f => { const id = V.id, b = $('button.primary', f); b.classList.add('busy'); try { await flush(); const d = await api('POST', `/visits/${id}/diet`, { text: f.text.value }); if (V?.id === id) { V.diet = d; if (tab === 'diet') drawWork(); } } finally { b.classList.remove('busy'); } };

const recordsView = () => html`<button class="drop" data-act="recAdd" id="drop">${icon('file')}<b>Add a report or photo</b><span>JPG, PNG, WebP or PDF up to 14 MB. You can also drop files here.</span></button>
  ${V.records.map(r => { const s = r.summary, odd = s?.values?.filter(x => x.flag) || []; return html`<section class="card rec" data-id="${r.id}"><div class="row">${r.mime.startsWith('image') ? html`<img src="/api/records/${r.id}/file" alt="">` : html`<span class="pdf">PDF</span>`}<div class="grow"><b>${s?.title || r.name}</b><small>${[s?.date, 'added ' + dayIn(r.created_at)].filter(Boolean).join(', ')}</small></div>
    <a class="btn" href="/api/records/${r.id}/file" target="_blank" rel="noopener">Open</a><button class="soft" data-act="recRead">${icon('spark')} ${s ? 'Read again' : 'Read with AI'}</button><button class="icon" data-act="recDel" aria-label="Delete ${r.name}">${icon('bin')}</button></div>
    ${s ? html`${s.patient && !s.patient.toLowerCase().includes(V.patient.name.toLowerCase().split(' ')[0]) ? html`<p class="warns care">${icon('warn')} The name on this report is ${s.patient}. Check that it belongs to ${V.patient.name}.</p>` : ''}<p>${s.summary}</p>${s.values.length ? html`<div class="scrollx"><table class="data"><thead><tr><th>Test</th><th>Result</th><th>Normal range</th></tr></thead><tbody>${s.values.map(x => html`<tr><td>${x.name}</td><td class="${x.flag ? 'off' : ''}">${x.value} ${x.unit}${x.flag ? html` <small>${x.flag}</small>` : ''}</td><td>${x.range}</td></tr>`)}</tbody></table></div>` : ''}<div class="row">${odd.length && !locked() ? html`<button data-act="recPad">${icon('plus')} Add ${odd.length} abnormal result${odd.length > 1 ? 's' : ''} to the pad</button>` : ''}<span class="fine">Read by AI. Compare with the report before using it.</span></div>` : ''}</section>`; })}
  ${V.records.length ? '' : empty('file', 'No reports yet', 'Add a lab report or an old prescription, and BolRx can read it for you.')}`;
const recOf = el => V.records.find(r => r.id === el.closest('[data-id]').dataset.id);
async function addFiles(files) { const v = V; for (const f of files) v.records.unshift(await sendFile(v.patient_id, f, v.id)); if (V === v && files.length) { tab = 'records'; draw(); toast(files.length > 1 ? 'Reports added' : 'Report added'); } }
addEventListener('dragover', e => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); $('#drop')?.classList.add('over'); } });
addEventListener('drop', e => { if (e.dataTransfer?.files.length) { e.preventDefault(); $('#drop')?.classList.remove('over'); if (V && $('#drop')) addFiles([...e.dataTransfer.files]).catch(fail); } });

const scoresView = () => html`<div class="tiles">${S.boot.assessments.map(a => html`<button class="tile" data-act="scoreAsk" data-id="${a.id}"><b>${a.name}</b><span>${a.about}</span></button>`)}</div>
  ${V.assessments.length ? html`<section class="card"><h2>Results</h2><ul class="plain">${V.assessments.map(a => html`<li class="row"><div class="grow"><b>${a.name}</b> ${a.result}<br><small>${day(a.created_at)}</small>${a.alert ? html`<div class="warns"><p class="stop">${icon('warn')}<span>${a.alert} This line is not copied to the pad.</span></p></div>` : ''}</div>${locked() ? '' : html`<button class="mini" data-act="scorePad" data-id="${a.id}">${icon('plus')} Add to pad</button>`}<button class="icon" data-act="scoreDel" data-id="${a.id}" aria-label="Delete this result">${icon('bin')}</button></li>`)}</ul></section>` : ''}`;

/* ---------- Side panel ---------- */

function drawSide() {
  const el = $('#aside'); if (!el) return;
  el.innerHTML = html`<div class="tabs" role="tablist">${[['scribe', 'Scribe', 'mic'], ['past', 'Past visits', 'clock'], ['ask', 'Ask', 'chat']].map(([k, n, i]) => html`<button role="tab" aria-selected="${side === k}" data-act="vSide" data-v="${k}">${icon(i)} ${n}${k === 'past' && V.past.length ? html` <b>${V.past.length}</b>` : ''}</button>`)}</div>
    ${side === 'scribe' ? html`<div id="scribe"></div>` : side === 'past' ? html`<div class="sidebody"><button class="soft wide" data-act="oSummary">${icon('spark')} Write a patient summary</button>${pastList()}</div>` : askView()}`;
  drawScribe();
}
const askView = () => html`<div class="sidebody chat" id="chat">${V.chat.length ? V.chat.map(c => html`<div class="msg ${c.role === 'Doctor' ? 'me' : ''}">${prose(c.text)}</div>`) : html`<div class="empty">${icon('chat')}<h3>Ask about this patient</h3><p>It reads the pad, history, reports and past visits.</p>${['What should I know before I start?', 'Is anything on this pad unsafe for this patient?', 'Add advice for this diagnosis'].map(q => html`<button data-act="askTry">${q}</button>`)}</div>`}
  ${proposal ? html`<div class="offer"><b>Suggested change</b>${proposal.remove.map(x => html`<p class="minus">Remove ${x.name}</p>`)}${prose(padText(proposal.add || {}))}<div class="row"><button class="primary" data-act="askYes">Add to pad</button><button data-act="askNo">Dismiss</button></div></div>` : ''}</div>
  <form class="askbar" data-form="askPad"><textarea id="asktext" name="text" rows="2" placeholder="Ask a question, or ask for a change" aria-label="Ask about this patient" maxlength="4000"></textarea><button type="button" class="icon" data-act="speak" data-into="#asktext" aria-label="Speak instead">${icon('mic')}</button><button class="primary icon" aria-label="Send">${icon('send')}</button></form>`;
forms.askPad = async f => {
  const text = f.text.value.trim(), v = V; if (!text) return;
  await flush(); f.text.value = ''; proposal = null;
  v.chat.push({ role: 'Doctor', text }); drawSide(); $('#chat').insertAdjacentHTML('beforeend', '<div class="msg wait">Thinking</div>');
  try { const r = await api('POST', `/visits/${v.id}/ask`, { text }); v.chat.push({ role: 'Assistant', text: r.reply }); if (V === v) proposal = r.add ? r : null; } catch (e) { v.chat.pop(); if (V === v && side === 'ask') { drawSide(); $('#asktext').value = text; } throw e; }
  if (V === v && side === 'ask') { drawSide(); $('#chat').scrollTop = 1e6; }
};

/* ---------- Preview, sharing, finishing ---------- */

function drawBar() {
  const el = $('#finish'); if (!el) return;
  const langs = [BOTH, 'English', ...S.boot.languages.map(l => l.name).filter(n => n !== 'English')];
  el.innerHTML = html`${locked() ? '' : html`<button class="ghost" data-act="vClear">Clear</button><button class="ghost" data-act="vSets">${icon('star')} Saved sets</button>`}<label class="ghost">Patient's language ${html`<select data-change="lang" aria-label="Patient's language">${langs.map(l => html`<option ${l === V.lang ? 'selected' : ''}>${l}</option>`)}</select>`}</label><span class="grow"></span>
    <button class="ghost" data-act="vPreview">${icon('page')} Preview</button><button class="ghost" data-act="vPrint">${icon('print')} Print</button>${locked() ? html`<a class="btn light" href="#/queue">Back to queue</a>` : html`<button class="light" data-act="vFinish">${icon('check')} Finish</button>`}`;
}
const asked = {};
async function translated() {
  await flush();
  if (V.lang === 'English') return;
  const v = V, to = otherLang(v.lang), known = v.tr?.[to] || {}, tried = asked[v.id + to] ??= {};
  const need = patientTexts(v).filter(t => !known[t] && !(Date.now() - tried[t] < 60000));  // a line that just failed is not asked for again at once
  if (!need.length) return;
  toast(`Translating into ${to}`);
  const got = await api('POST', `/visits/${v.id}/translate`, { language: to, texts: need });
  v.tr = { ...v.tr, [to]: got };
  const left = need.filter(t => !got[t]);
  for (const t of left) tried[t] = Date.now();
  if (left.length) toast(`Some lines could not be put into ${to} safely, so they stay in English.`);
}
/** If translating fails, the English prescription is still available. */
const ready = () => translated().catch(e => { toast(`${e.message} Showing English for now.`); });

const sureDate = () => { delete V.pad.followup.unsure; $('#funsure')?.remove(); };
async function preview(finishing) {
  await ready();
  const v = V, doubts = Object.keys(PARTS).flatMap(k => v.pad[k]).filter(r => r.unsure).concat(v.pad.followup.unsure ? [{ name: 'Next visit date' }] : []), stop = v.warnings.filter(w => w.level === 'stop');
  const got = await dialog(html`<div class="row"><h2>${finishing ? 'Check and finish' : 'Prescription'}</h2><span class="grow"></span><button value="" class="icon" aria-label="Close">${icon('x')}</button></div>
    ${doubts.length ? html`<div class="warns"><p class="care">${icon('warn')}<span>Not yet confirmed: ${doubts.map(d => d.name).join(', ')}</span></p></div>` : ''}${stop.length ? html`<div class="warns">${stop.map(w => html`<p class="stop">${icon('warn')}<span>${w.text}</span></p>`)}</div>` : ''}
    <div class="paper">${rxDoc(v)}</div>
    <div class="row end sticky">${finishing ? html`<button value="norx" class="link bad">End without prescription</button><span class="grow"></span><button value="">Go back</button><button value="print">${icon('print')} Finish and print</button><button value="finish" class="primary">${icon('check')} Finish</button>` : html`<button value="share">${icon('wa')} WhatsApp</button><button value="printonly" class="primary">${icon('print')} Print or save PDF</button>`}</div>`, d => d.classList.add('wide'));
  $('#dialog').classList.remove('wide');
  if (V !== v || !got) return;
  if (got === 'share') return acts.vShare();
  if (got === 'printonly') return printDoc(rxDoc(v));
  await api('PATCH', '/visits/' + v.id, { status: 'done', no_rx: got === 'norx' });
  if (got === 'print') await printDoc(rxDoc(v));
  await reload();
  const waiting = (await api('GET', '/queue')).visits.filter(x => ['waiting', 'ongoing'].includes(x.status) && x.doctor_id === v.doctor_id), next = waiting.find(x => x.status === 'waiting');
  const then = await dialog(html`<div class="done">${icon('check')}<h2>${v.patient.name} is done</h2><p>${waiting.length ? `${waiting.length} still waiting` : 'Nobody else is waiting'}</p></div>
    ${V.amount && !V.paid ? html`<div class="note-bar">${money(V.amount)} is due. <button value="pay" class="link">Record payment</button></div>` : ''}
    <div class="stack">${next ? html`<button value="next" class="primary">Start ${next.name}${icon('right')}</button>` : ''}${got === 'norx' ? '' : html`<button value="share">${icon('wa')} Send on WhatsApp</button><button value="printonly">${icon('print')} Print or save PDF</button>`}<button value="queue">Back to queue</button></div>`);
  if (then === 'share') return acts.vShare();
  if (then === 'printonly') return printDoc(rxDoc(V));
  if (then === 'pay') { if (await payBox(V)) await reload(); return; }
  if (then === 'next') { await api('PATCH', '/visits/' + next.id, { status: 'ongoing' }); return go('/visit/' + next.id); }
  if (then === 'queue') go('/queue');
}

Object.assign(acts, {
  vTab: el => { tab = el.dataset.v; draw(); }, vSide: el => { side = el.dataset.v; drawSide(); },
  vPatient: async () => { await flush(); if (await editPatient(V.patient)) await reload(); },
  vReopen: async () => { await api('PATCH', '/visits/' + V.id, { status: 'ongoing' }); await reload(); },
  vPreview: () => preview(false), vFinish: () => preview(true), vPrint: async () => { await ready(); return printDoc(rxDoc(V)); },
  vMore: el => menu(el, [{ name: 'Patient record', icon: 'people', run: () => go('/patient/' + V.patient_id) }, { name: 'Fee and payment', icon: 'money', run: async () => { if (await payBox(V)) await reload(); } }, { name: 'Copy as text', icon: 'copy', run: () => copyText(padText(V.pad)) },
    !locked() && { name: 'Leave for later', icon: 'clock', run: async () => { await flush(); await api('PATCH', '/visits/' + V.id, { status: 'waiting' }); go('/queue'); } }, { name: 'Change what the pad shows', icon: 'gear', run: () => go('/settings/pad') }]),
  vShare: async () => {
    await ready();
    const text = shareText(V), n = waNumber(V.patient.phone);
    const got = await dialog(html`<h2>Send on WhatsApp</h2><p class="dim">${n ? `This opens WhatsApp with a message to ${V.patient.phone}. You press Send there.` : 'No mobile number is saved for this patient. WhatsApp will ask you who to send it to.'}</p><textarea id="wmsg" rows="12" aria-label="Message">${text}</textarea><div class="row end"><button value="">Cancel</button><button value="copy">${icon('copy')} Copy</button><button value="go" class="primary">${icon('wa')} Open WhatsApp</button></div>`);
    if (got === 'copy') return copyText($('#wmsg').value);
    if (got === 'go') open(`https://wa.me/${n}?text=${encodeURIComponent($('#wmsg').value)}`, '_blank', 'noopener');
  },
  vClear: async () => {
    const before = structuredClone(V.pad), blank = Object.fromEntries(Object.keys(PARTS).map(k => [k, []]));
    Object.assign(V.pad, blank, { followup: { date: '', note: '' }, refer: '' }); savePad(); drawWork();
    toast('The pad was cleared. Vitals and history are kept.', () => { V.pad = before; savePad(); drawWork(); });
  },
  vSets: async el => {
    const sets = await api('GET', '/sets');
    menu(el, [...sets.map(s => ({ name: s.name, icon: 'star', run: () => addToPad({ pad: s.pad }, s.name) })), { name: 'Save this pad as a set', icon: 'plus', run: async () => {
      const got = await formBox(html`<h2>Save as a set</h2><p class="dim">Use it again for the next patient with the same problem. Vitals and dates are left out.</p><label>Name<input name="name" required maxlength="80" value="${V.pad.diagnosis[0]?.name}"></label><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Save</button></div>`);
      if (got) { await api('POST', '/sets', { name: got.name, pad: V.pad }); toast(`Saved as ${got.name}`); }
    } }, sets.length && { name: 'Manage saved sets', icon: 'gear', run: () => go('/templates/sets') }]);
  },
  rowDel: el => { const [k, i] = cellOf(el), [row] = V.pad[k].splice(i, 1); savePad(); redraw(k); toast(`${row.name} removed`, () => { V.pad[k].splice(i, 0, row); savePad(); redraw(k); }); },
  rowOk: el => { const [k, i] = cellOf(el); delete V.pad[k][i].unsure; savePad(); redraw(k); }, rowSaid: el => { const [k, i] = cellOf(el), r = V.pad[k][i]; r.show = !r.show; redraw(k); },
  useHeard: el => { const k = el.dataset.k; V.pad.vitals[k] = V.heard[k]; delete V.heard[k]; savePad(); redraw('vitals'); },
  absent: el => { const [k, i] = cellOf(el), r = V.pad[k][i]; if (r.absent) delete r.absent; else r.absent = true; savePad(); redraw(k); },
  fOk: () => { sureDate(); savePad(); }, fDays: el => { sureDate(); V.pad.followup.date = plus(iso(new Date()), Number(el.dataset.n)); $('#fdate').value = V.pad.followup.date; $('#fsay').textContent = nice(V.pad.followup.date, true); savePad(); },
  cond: el => { const h = V.patient.history, i = h.conditions.findIndex(c => c.name.toLowerCase() === el.dataset.n.toLowerCase()); if (i < 0) { h.conditions.push({ name: el.dataset.n, status: 'Y', since: '', details: '' }); h.none = false; } else if (h.conditions[i].status === 'Y') h.conditions[i].status = 'N'; else h.conditions.splice(i, 1); saveHistory(); redraw('history'); drawHead(); $(`[data-act=cond][data-n="${CSS.escape(el.dataset.n)}"]`)?.focus(); },
  hDel: el => { V.patient.history[el.dataset.k].splice(el.dataset.i, 1); saveHistory(); redraw('history'); drawHead(); },
  hAdd: async el => {
    const k = el.dataset.k, got = await formBox(html`<h2>${KIND[k]}</h2><label>Name<input name="name" data-suggest="${k}" required maxlength="200" autocomplete="off"></label><label>${k === 'conditions' ? 'Since' : k === 'medications' ? 'Dose and how often' : 'Details'}<input name="details" maxlength="300" autocomplete="off"></label><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Add</button></div>`);
    if (!got?.name.trim()) return;
    V.patient.history[k].push(k === 'conditions' ? { name: got.name, status: 'Y', since: got.details, details: '' } : { name: got.name, details: got.details }); V.patient.history.none = false; saveHistory(); redraw('history'); drawHead();
  },
  oSummary: async el => { el.classList.add('busy'); const v = V; try { await flush(); v.patient.summary = await api('POST', `/patients/${v.patient_id}/summary`); if (V === v) { tab = 'overview'; draw(); } } finally { el.classList.remove('busy'); } },
  copyPast: el => { const p = structuredClone(V.past.find(v => v.id === el.dataset.id).pad); delete p.vitals; delete p.followup; delete p.private; Object.keys(PARTS).forEach(k => (p[k] || []).forEach(r => { delete r.said; delete r.unsure; })); return addToPad({ pad: p }, 'Copied'); },
  iColor: el => { pen.c = el.dataset.c; drawWork(); }, iWidth: el => { pen.w = Number(el.dataset.w); drawWork(); }, iUndo: () => { V.canvas.pop(); saveInk(); drawWork(); },
  iClear: () => { const before = V.canvas; V.canvas = []; saveInk(); drawWork(); toast('Drawing cleared', () => { V.canvas = before; saveInk(); drawWork(); }); }, iBody: () => { V.canvas = V.canvas.some(s => s.bg) ? V.canvas.filter(s => !s.bg) : [{ bg: 'body' }, ...V.canvas]; saveInk(); drawWork(); },
  dBlank: () => { V.diet = { title: 'Diet plan', meals: ['Breakfast', 'Lunch', 'Evening', 'Dinner'].map(name => ({ time: '', name, items: '' })), avoid: [], tips: [] }; saveDiet(); drawWork(); }, dPrint: () => printDoc(dietDoc(V)),
  mealAdd: () => { V.diet.meals.push({ time: '', name: '', items: '' }); saveDiet(); drawWork(); }, mealDel: el => { V.diet.meals.splice(el.closest('[data-i]').dataset.i, 1); saveDiet(); drawWork(); },
  recAdd: () => pickFiles(addFiles), recRead: async el => { const r = recOf(el), v = V; el.classList.add('busy'); try { Object.assign(r, await api('POST', `/records/${r.id}/read`)); if (V === v && tab === 'records') drawWork(); } finally { el.classList.remove('busy'); } },
  recDel: async el => { const r = recOf(el); if (!await confirmBox('Delete this report?', `${r.summary?.title || r.name} will be deleted from the patient's record. This cannot be undone.`, 'Delete')) return; await api('DELETE', '/records/' + r.id); V.records = V.records.filter(x => x !== r); draw(); },
  recPad: el => { const s = recOf(el).summary; return addToPad({ pad: { exam: s.values.filter(x => x.flag).map(x => ({ name: x.name, details: `${x.value} ${x.unit} (${x.flag.toLowerCase()})${s.date ? ', ' + s.date : ''}` })) } }); },
  scoreAsk: async el => {
    const a = S.boot.assessments.find(x => x.id === el.dataset.id);
    const got = await formBox(html`<h2>${a.name}</h2><p class="dim">${a.about}</p>${a.questions.map((q, i) => html`<fieldset class="qa"><legend>${i + 1}. ${q.text}</legend>${q.options.map(([n], j) => html`<label class="chip"><input type="radio" name="q${i}" value="${j}" required>${n}</label>`)}</fieldset>`)}<div class="row end sticky"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Work out the score</button></div>`);
    if (!got) return;
    const r = await api('POST', `/patients/${V.patient_id}/assessments`, { id: a.id, picks: a.questions.map((_, i) => Number(got['q' + i])), visit_id: V.id }); V.assessments.unshift(r); drawWork(); toast(`${r.name}: ${r.result}${r.alert ? '. ' + r.alert : ''}`);
  },
  scorePad: el => { const a = V.assessments.find(x => x.id === el.dataset.id); return addToPad({ pad: { exam: [{ name: a.name, details: a.result }] } }); }, scoreDel: async el => { await api('DELETE', '/assessments/' + el.dataset.id); V.assessments = V.assessments.filter(x => x.id !== el.dataset.id); drawWork(); },
  askTry: el => { $('#asktext').value = el.textContent; $('.askbar').requestSubmit(); }, askNo: () => { proposal = null; drawSide(); },
  askYes: async () => { const p = proposal, before = structuredClone(V.pad); proposal = null; for (const x of p.remove) V.pad[x.part] = V.pad[x.part].filter(r => r.name.toLowerCase() !== x.name.toLowerCase()); if (p.remove.length) { savePad(); drawWork(); } await addToPad({ pad: p.add, history: p.history }, 'Pad updated', before); drawSide(); },
});
changes.lang = async el => { const old = V.lang; V.lang = el.value; el.disabled = true; try { await api('PATCH', '/visits/' + V.id, { lang: V.lang }); await translated(); if (V.lang !== 'English') toast(`Instructions will print in ${V.lang}. Medicine names stay in English.`); } catch (e) { V.lang = old; await api('PATCH', '/visits/' + V.id, { lang: old }).catch(() => {}); fail(e); } drawBar(); };
