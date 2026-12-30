// Shared state and the small framework: pages register themselves, and buttons find their code by data-act.
import { html, $, $$, icon, api, toast, fail, dialog, formBox, about, initials } from './ui.js';

export const S = { boot: null, float: false };
export const set = () => S.boot.settings;
/** An owner who is not a doctor runs the clinic but reads no prescriptions. */
export const manager = () => S.boot.me?.role === 'owner' && !S.boot.me.doctor_id;
/** Reception and managers: no prescriptions, notes or recordings. The server enforces this too. */
export const desk = () => S.boot.me?.role === 'reception' || manager();
/** Is this visit or stay by the doctor who is signed in? Always true on one doctor's own computer. */
export const own = v => !S.boot.me || v.doctor_id === S.boot.me.doctor_id;
export const owner = () => !S.boot.me || S.boot.me.role === 'owner';
export const pages = {}, acts = {}, changes = {}, inputs = {}, forms = {}, leaving = [];
export const go = path => { if (location.hash === '#' + path) dispatchEvent(new HashChangeEvent('hashchange')); else location.hash = '#' + path; };
export const show = content => { $('#main').innerHTML = content; };
export const patchSet = async p => { S.boot.settings = await api('PATCH', '/settings', p); };
export const panelMode = new URLSearchParams(location.search).has('panel');
export const hasPage = () => document.documentElement.dataset.bolrxPage === '1'; // set by the browser extension
export const doctor = () => S.boot.doctors.find(d => d.id === S.boot.me?.doctor_id) ||
   S.boot.doctors[0];
export const avatar = (name, cls = '') => html`<span class="avatar ${cls}" style="--h:${[...(name || '')].reduce((n, c) => n + c.charCodeAt(0) * 7, 0) % 5}" aria-hidden="true">${initials(name)}</span>`;
export const example = p => p?.sample ? html`<span class="tag">Example</span>` : '';
export const empty = (ic, title, text, action = '') => html`<div class="empty">${icon(ic)}<h3>${title}</h3><p>${text}</p>${action}</div>`;
export const head = (title, right = '', sub = '') => html`<header class="top"><div><h1>${title}</h1>${sub ? html`<p>${sub}</p>` : ''}</div><div class="row">${right}<button class="find" data-act="search">${icon('search')} <span>Search</span> <kbd>Ctrl K</kbd></button></div></header>`;
export const pickList = (name, options, value, label) => html`<select name="${name}" aria-label="${label || name}">${options.map(o => { const [v, n] = Array.isArray(o) ? o : [o, o]; return html`<option value="${v}" ${v === value ? 'selected' : ''}>${n}</option>`; })}</select>`;

/* ---------- Choosing and editing a patient ---------- */

const patientFields = (p = {}) => html`
  <label class="wide">Full name<input name="name" value="${p.name}" required maxlength="120" autocomplete="off"></label>
  <label>Age<input name="age" value="${p.dob ? '' : p.age}" maxlength="20" placeholder="${p.dob ? p.age : 'e.g. 42 or 8 months'}"></label>
  <label>Sex${pickList('sex', [['', 'Not set'], 'Female', 'Male', 'Other'], p.sex || '', 'Sex')}</label>
  <label>Mobile<input name="phone" value="${p.phone}" inputmode="tel" maxlength="20"></label>
  <label>Date of birth<input type="date" name="dob" value="${p.dob}"></label>`;

export async function editPatient(p = {}, title = p.id ? 'Edit patient' : 'New patient') {
  for (let typed = p; ;) {
    const got = await formBox(html`<h2>${title}</h2><div class="fields">${patientFields(typed)}
      <label>Blood group${pickList('blood', [['', 'Not set'], 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'], typed.blood || '', 'Blood group')}</label>
      <label>ABHA number<input name="abha" value="${typed.abha}" inputmode="numeric" maxlength="20" placeholder="14 digits, optional"></label>
      <label class="wide">Address<input name="address" value="${typed.address}" maxlength="300"></label></div>
      <div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Save</button></div>`);
    if (!got) return null;
    try { return p.id ? await api('PUT', '/patients/' + p.id, got) : await api('POST', '/patients', got); } catch (e) { fail(e); typed = { ...p, ...got }; }
  }
}

/** Search box that finds a patient or adds a new one. Resolves with the patient, or null. */
export async function choosePatient(title = 'Choose a patient', guess = null) {
  let found = [];
  const pressed = await dialog(html`<h2>${title}</h2><input type="search" id="who" placeholder="Name, mobile or ID" aria-label="Search patients" autocomplete="off" value="${guess?.name}">
    <div id="whos" class="picks"></div><div class="row end"><button value="">Cancel</button><button value="new" class="soft">${icon('plus')} Add new patient</button></div>`, d => {
    const box = $('#who', d), list = async () => {
      found = await api('GET', '/patients?search=' + encodeURIComponent(box.value)).catch(() => []);
      $('#whos', d).innerHTML = found.length ? html`${found.slice(0, 30).map(p => html`<button value="${p.id}">${avatar(p.name)}<span><b>${p.name}</b><small>${[about(p), p.phone, p.code].filter(Boolean).join(' · ')}</small></span>${example(p)}</button>`)}` : html`<p class="dim">No patient found. Add them as a new patient.</p>`;
    };
    box.oninput = list; box.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('#whos button', d)?.click(); } }; list(); box.focus();
  });
  if (pressed === 'new') return editPatient({ ...(guess || {}), name: $('#who')?.value || guess?.name || '' }, 'New patient');
  return found.find(p => p.id === pressed) || null;
}

/** Turns speech into text for any typing box. Call once to start and again to stop. */
let talk = null;
export async function speakInto(btn, box) {
  const { Recorder } = await import('./recorder.js');
  if (talk) { const t = talk; talk = null; return t.stop(); }
  if (S.rec) return toast('Finish the recording first.');
  const wavs = [], m = new Recorder({ onpiece: w => wavs.push(w) });
  await m.start(set().mic);
  btn.classList.add('live');
  toast('Listening. Press the microphone again to stop.');
  talk = { stop: async () => {
    m.stop(); btn.classList.remove('live'); btn.classList.add('busy');
    try {
      let said = '';
      for (const w of wavs) said += ' ' + (await api('POST', '/dictate', w)).text;
      if (!said.trim()) return toast('No speech was heard.');
      box.value = `${box.value} ${said}`.trim();
      box.dispatchEvent(new Event('input', { bubbles: true })); box.focus();
    } finally { btn.classList.remove('busy'); }
  } };
}
acts.speak = el => speakInto(el, $(el.dataset.into));
