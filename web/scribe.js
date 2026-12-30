// Recording, notes and the sessions page. The same panel is used beside the pad, on its own page and in the browser extension.
import { html, $, $$, icon, api, toast, fail, dialog, formBox, confirmBox, menu, clock, day, time, about, debounce, prose, copyText, save } from './ui.js';
import { S, set, pages, acts, changes, inputs, forms, leaving, go, show, head, avatar, empty, pickList, patchSet, choosePatient, doctor, panelMode, hasPage } from './core.js';
import { PARTS, rowText, noteText, noteDoc, printDoc, vitalsText } from './rx.js';
import { Recorder, splitFile } from './recorder.js';
import { addToPad, current as openVisit } from './visit.js';

const P = { visit: null, session: null, view: 'start', tab: '', patient: null, before: {}, chat: null }; // what the panel shows
const WAIT = s => s.status === 'processing' || s.notes.some(n => n.status === 'writing');
const here = sid => P.session?.id === sid;
const onPage = () => location.hash.startsWith('#/scribe');
const STATUS = { draft: 'Not recorded', recording: 'Not finished', processing: 'Writing', ready: 'Ready', failed: 'Needs attention' };

export function useVisit(v, keep) {
  P.visit = v;
  if (keep && v) return;
  P.session = null; P.view = 'start'; P.tab = ''; P.edits = null; P.before = {}; P.patient = v?.patient || null;
  const sid = v && (v.sessions.find(s => s.id === S.rec?.sid) || v.sessions[0])?.id;
  if (sid) load(sid).catch(fail);
  drawFloat();
}
async function load(sid) {
  const s = await api('GET', '/sessions/' + sid);
  if (P.visit && s.visit_id !== P.visit.id) return;
  P.session = s; P.view = 'session'; P.edits = null; P.patient = s.patient;
  if (!s.notes.some(n => n.id === P.tab)) P.tab = s.notes[0]?.id || 'transcript';
  drawScribe();
  if (WAIT(s) || S.rec?.sid === sid) watch(sid);
}

/* ---------- Recording ---------- */

/** Sends pieces one at a time and keeps trying, so a hiccup never loses speech. */
function sender(sid) {
  const s = { stuck: false, chain: Promise.resolve() };
  s.send = (seq, wav, speech) => { s.chain = s.chain.then(async () => {
    for (let wait = 1000; ; wait = Math.min(wait * 2, 15000)) {
      try { await api('POST', `/sessions/${sid}/audio?seq=${seq}&speech=${speech}&live=true`, wav); break; } catch (e) {
        if (e.status && e.status < 500 && e.kind !== 'locked') { fail(e); break; } // refused, so trying again will not help
        s.stuck = true; await new Promise(r => setTimeout(r, wait));
      }
    }
    s.stuck = false;
  }); };
  return s;
}

async function create() {
  const b = P.before, s = await api('POST', '/sessions', { visit_id: P.visit?.id || null, patient_id: P.visit ? null : P.patient?.id || null, options: set().defaults });
  return b.context || b.jotted || b.linked?.length ? api('PATCH', '/sessions/' + s.id, { context: b.context || '', jotted: b.jotted || '', linked: b.linked || [] }) : s;
}

/** Asked once for each patient. Without a patient chosen yet, nothing can be noted, so it is not asked. */
async function agreed() {
  const p = P.patient;
  if (!set().consent || !p?.id || p.consent) return true;
  const got = await dialog(html`<h2>Does ${p.name} agree to be recorded?</h2><p>Read this to the patient:</p><blockquote>“I would like to record our talk so that a computer can help me write your prescription. The sound goes to outside AI services over the internet. Is that all right?”</blockquote><blockquote lang="hi">“मैं हमारी बातचीत रिकॉर्ड करना चाहता/चाहती हूँ, ताकि कंप्यूटर आपका पर्चा लिखने में मदद करे। आवाज़ इंटरनेट से बाहर की AI सेवाओं को जाती है। क्या यह ठीक है?”</blockquote><p class="fine">For a child, ask the parent. BolRx notes the time and asks only once for each patient.</p><div class="row end"><button value="">No, do not record</button><button value="yes" class="primary">Yes, start recording</button></div>`);
  if (!got) return false;
  p.consent = (await api('POST', `/patients/${p.id}/consent`, { given: true })).consent;
  return true;
}
export async function recordNow(session = null) {
  if (S.rec) return toast('A recording is already running.');
  if (!await agreed()) return;
  if (S.rec) return;
  const r = { sid: session?.id, visit: P.visit?.id, name: P.patient?.name || '', levels: [], seq: session ? Math.max(-1, ...session.chunks.map(c => c.seq)) + 1 : 0, before: session ? session.chunks.reduce((n, c) => n + c.ms, 0) : 0 };
  const early = [];
  r.mic = new Recorder({
    onlevel: l => { r.levels.push(l); if (r.levels.length > 600) r.levels.shift(); },
    onpiece: (wav, speech) => { const a = [r.seq++, wav, speech]; r.out ? r.out.send(...a) : early.push(a); },
    onlost: () => { r.mic.paused = true; r.lost = true; drawScribe(); toast('The microphone was disconnected. Everything so far is safe.'); },
  });
  await r.mic.start(set().mic);
  S.rec = r;
  try { session ||= await create(); } catch (e) { r.mic.stop(); S.rec = null; throw e; }
  r.sid = session.id;
  r.out = sender(r.sid); early.forEach(a => r.out.send(...a));
  r.lock = await navigator.wakeLock?.request('screen').catch(() => null);
  if (P.visit ? P.visit.id === r.visit : true) { P.session = session; P.view = 'session'; P.before = {}; }
  if (onPage() && location.hash !== '#/scribe/' + r.sid) go('/scribe/' + r.sid);
  drawScribe(); watch(r.sid);
}
async function stop() {
  const r = S.rec;
  r.mic.stop(); r.lock?.release(); r.ending = true; drawScribe();
  await jot.now();
  await r.out.chain;
  S.rec = null;
  return r.sid;
}
async function finish() {
  const sid = await stop();
  const s = await api('POST', `/sessions/${sid}/finish`);
  if (here(sid)) P.session = s;
  drawScribe(); watch(sid);
}
const running = () => S.rec && here(S.rec.sid);
const jot = debounce(() => { const s = P.session; return s && api('PATCH', '/sessions/' + s.id, { jotted: s.jotted, context: s.context }).catch(fail); }, 700);
const saveNote = debounce(() => { const n = P.session?.notes.find(x => x.id === P.tab); return n && api('PATCH', '/notes/' + n.id, { sections: n.sections }).catch(fail); }, 600);
leaving.push(() => Promise.all([jot.now(), saveNote.now()]));

const watching = new Set();
async function watch(sid) {
  if (watching.has(sid)) return;
  watching.add(sid);
  try {
    for (;;) {
      await new Promise(r => setTimeout(r, S.rec?.sid === sid ? 2500 : 900));
      const s = await api('GET', '/sessions/' + sid).catch(e => e.status === 404 ? 'gone' : null);
      if (s === 'gone') return;
      if (!s) continue;
      if (S.rec?.sid === sid) { if (here(sid)) { P.session.chunks = s.chunks; const box = $('#livetext'); if (box) box.innerHTML = liveText(s); } continue; }
      const was = here(sid) ? P.session : null, busy = WAIT(s);
      if (was && JSON.stringify([was.status, was.stage, was.notes]) !== JSON.stringify([s.status, s.stage, s.notes])) {
        P.session = s;
        if (!s.notes.some(n => n.id === P.tab) && s.status === 'ready') P.tab = s.notes[0]?.id || 'transcript';
        drawScribe();
      }
      if (!busy) { announce(s, was); if (onPage()) drawList(); return; }
    }
  } finally { watching.delete(sid); }
}
function announce(s, seen) {
  const ok = s.status === 'ready';
  if (set().chime) try { const c = new AudioContext(), g = c.createGain(); g.gain.value = 0.06; g.connect(c.destination); (ok ? [660, 880] : [330]).forEach((f, i) => { const o = c.createOscillator(); o.frequency.value = f; o.connect(g); o.start(c.currentTime + i * 0.14); o.stop(c.currentTime + i * 0.14 + 0.12); }); setTimeout(() => c.close(), 700); } catch { /* no sound is fine */ }
  const text = `${s.patient?.name ? `The note for ${s.patient.name}` : 'Your note'} ${ok ? 'is ready' : 'needs attention'}.`;
  if (!seen || !$('#scribe')) toast(text, () => go(s.visit_id ? '/visit/' + s.visit_id : '/scribe/' + s.id), 'Open');
  if (set().notify && document.hidden && window.Notification?.permission === 'granted') new Notification('BolRx', { body: ok ? 'A note is ready to review.' : 'A note needs attention.', icon: '/icon.svg' }).onclick = () => focus();
}

function paint() {
  const r = S.rec;
  if (r) {
    const ms = r.before + r.mic.ms, m = Math.floor(ms / 60000), s = Math.floor(ms / 1000) % 60;
    $$('.t-m').forEach(e => { e.textContent = String(m).padStart(2, '0'); }); $$('.t-s').forEach(e => { e.textContent = String(s).padStart(2, '0'); });
    for (const c of $$('canvas.wave')) {
      const d = devicePixelRatio || 1, w = c.width = c.clientWidth * d, h = c.height = c.clientHeight * d, g = c.getContext('2d'), n = Math.floor(w / (6 * d)), show = r.levels.slice(-n);
      g.fillStyle = r.mic.paused ? '#a9b7b2' : '#d2452f';
      show.forEach((l, i) => { const k = Math.max(3 * d, Math.min(h, Math.sqrt(l) * h * 2.3)); g.beginPath(); g.roundRect((n - show.length + i) * 6 * d, (h - k) / 2, 3 * d, k, 2 * d); g.fill(); });
    }
    const st = $('#stuck'); if (st) st.hidden = !r.out?.stuck;
  }
  requestAnimationFrame(paint);
}
paint();
addEventListener('beforeunload', e => { if (S.rec) e.preventDefault(); });

/* ---------- The panel ---------- */

const langName = c => S.boot.languages.find(l => l.code === c)?.name;
const fmt = id => S.boot.templates.find(t => t.id === id);
const spoken = o => o.languages.length ? o.languages.map(langName).join(' and ') : 'Detect automatically';
const summary = o => [spoken(o), o.templates.map(t => fmt(t)?.name).filter(Boolean).join(', '), o.quality === 'best' ? 'Best' : 'Fast', o.mode === 'dictation' ? 'Dictation' : 'Conversation'].join(' · ');

export function drawScribe() {
  const el = $('#scribe');
  drawFloat();
  if (!el) return;
  const s = P.session;
  el.innerHTML = P.view === 'edit' ? editView() : P.view === 'recent' ? recentView() : running() ? liveView(s) : P.view === 'session' && s ? sessionView(s) : startView();
  if ($('#mics')) listMics();
}
const bar = (title, back) => html`<div class="phead">${back ? html`<button class="icon" data-act="sBack" aria-label="Back">${icon('back')}</button>` : ''}<h2>${title}</h2><span class="grow"></span>${panelMode ? '' : html`<button class="icon" data-act="sFloat" title="Float over the app" aria-label="Float over the app">${icon('pop')}</button>`}<button class="icon" data-act="sMore" aria-label="More">${icon('more')}</button></div>`;

function startView() {
  const o = set().defaults, b = P.before, past = P.visit?.past || [];
  return html`${bar(P.visit ? 'Scribe' : P.patient ? P.patient.name : 'New recording')}
    <div class="pbody start"><button class="rec" data-act="sRecord" ${S.rec ? 'disabled' : ''}><span>${icon('mic')}</span><b>Start recording</b><small>${S.rec ? 'Another recording is running' : 'Talk to your patient as usual'}</small></button>
    ${P.visit ? '' : html`<button class="soft wide" data-act="sWho">${icon('people')} ${P.patient ? html`For ${P.patient.name}. Change` : 'Choose the patient, or do it later'}</button>`}
    <div class="setcard"><div class="row"><b>How it writes</b><span class="grow"></span><button class="link" data-act="sEdit">Change</button></div>
      <dl><dt>Spoken language</dt><dd>${spoken(o)}</dd><dt>Writes</dt><dd>${o.templates.map(t => fmt(t)?.name).filter(Boolean).join(', ')}</dd><dt>Quality</dt><dd>${o.quality === 'best' ? 'Best, tells speakers apart' : 'Fast'}</dd><dt>You are</dt><dd>${o.mode === 'dictation' ? 'Dictating the note' : 'Talking with a patient'}</dd></dl></div>
    <label>Microphone<span class="row tight"><select id="mics" data-change="mic" class="grow"><option value="">Computer's default</option></select><button data-act="sMicTest">Test</button></span></label>
    <details ${b.context || b.linked?.length ? 'open' : ''}><summary>Add background for this note</summary><p class="fine">${P.visit ? 'History, earlier visits and reports read by AI are already included.' : 'Anything the note should take into account.'}</p><textarea rows="3" data-input="sContext" placeholder="e.g. referred by Dr Mehta for an uncontrolled BP" aria-label="Background">${b.context}</textarea></details>
    <div class="row tight"><button class="link" data-act="sUpload">${icon('up')} Use an audio file</button><button class="link" data-act="sRecent">${icon('clock')} Recent recordings</button></div></div>`;
}
function editView() {
  const o = set().defaults, lib = S.boot.templates.filter(t => t.saved || o.templates.includes(t.id));
  return html`${bar('How it writes', true)}<div class="pbody"><fieldset><legend>Languages spoken, up to 2</legend><div class="chips"><button aria-pressed="${!o.languages.length}" data-act="sLang" data-v="">Detect automatically</button>${S.boot.languages.map(l => html`<button aria-pressed="${o.languages.includes(l.code)}" data-act="sLang" data-v="${l.code}">${l.name}</button>`)}</div></fieldset>
    <fieldset><legend>What to write, up to 4</legend><div class="chips">${lib.map(t => html`<button aria-pressed="${o.templates.includes(t.id)}" data-act="sFormat" data-v="${t.id}">${t.name}</button>`)}</div><a class="link" href="#/templates">See all formats</a></fieldset>
    <label>Write in<select data-change="sNoteLang">${S.boot.languages.map(l => html`<option ${l.name === o.note_language ? 'selected' : ''}>${l.name}</option>`)}</select></label>
    <fieldset><legend>Quality</legend><div class="opts">${[['best', 'Best', 'Listens again after the visit and tells the doctor and patient apart'], ['fast', 'Fast', 'Quicker, good for short visits and dictation']].map(([v, n, d]) => html`<button aria-pressed="${o.quality === v}" data-act="sSet" data-k="quality" data-v="${v}"><b>${n}</b><small>${d}</small></button>`)}</div></fieldset>
    <fieldset><legend>You are</legend><div class="opts">${[['consultation', 'Talking with a patient', 'Leaves out small talk'], ['dictation', 'Dictating', 'Everything you say goes in the note']].map(([v, n, d]) => html`<button aria-pressed="${o.mode === v}" data-act="sSet" data-k="mode" data-v="${v}"><b>${n}</b><small>${d}</small></button>`)}</div></fieldset>
    <button class="primary wide" data-act="sBack">Done</button></div>`;
}
const recentView = () => html`${bar('Recent recordings', true)}<div class="pbody" id="recent"><p class="dim">Loading</p></div>`;

const liveText = s => {
  const said = s.chunks.map(c => c.text).filter(Boolean).join(' '), err = s.chunks.findLast(c => c.speech)?.error;
  return html`${said ? html`<p>${said}</p>` : html`<p class="dim">${set().live_text ? 'Words appear here about half a minute after they are spoken.' : 'Live text is off. The full transcript is made when you finish.'}</p>`}${err ? html`<p class="warns care">${icon('warn')}<span>${err} The recording is still being saved.</span></p>` : ''}`;
};
const timer = () => html`<div class="timer"><b class="t-m">00</b><i>:</i><b class="t-s">00</b></div>`;
const controls = r => r.ending ? html`<p class="dim center">Saving the last part</p>` : html`<div class="recbtns">${r.lost ? '' : html`<button data-act="sPause">${icon(r.mic.paused ? 'play' : 'pause')} ${r.mic.paused ? 'Continue' : 'Pause'}</button>`}<button class="stop" data-act="sFinish">${icon('check')} Stop and write</button></div>`;
function liveView(s) {
  const r = S.rec;
  return html`<div class="pbody live"><p class="state ${r.mic.paused || r.ending ? '' : 'on'}"><i></i>${r.ending ? 'Finishing' : r.lost ? 'Microphone disconnected' : r.mic.paused ? 'Paused' : 'Recording'}${s.patient ? html` · ${s.patient.name}` : ''}</p>${timer()}<canvas class="wave" aria-hidden="true"></canvas>${controls(r)}
    <p id="stuck" class="warns care" hidden>${icon('warn')}<span>BolRx stopped responding. Keep this page open and start it again. The recording will catch up.</span></p>
    <label>Your notes<textarea rows="3" data-input="sJot" placeholder="Type anything you want in the note while you talk">${s.jotted}</textarea></label><p class="lab">What was said</p><div id="livetext" class="livetext">${liveText(s)}</div><button class="link bad" data-act="sDiscard">Discard this recording</button></div>`;
}

function sessionView(s) {
  const n = s.notes.find(x => x.id === P.tab), pad = s.notes.find(x => x.pad), secs = s.chunks.reduce((t, c) => t + c.ms, 0);
  const title = bar(P.visit ? 'Scribe' : s.patient?.name || 'Recording');
  if (s.status === 'processing') return html`${title}<div class="pbody center"><div class="spin"></div><h3>${s.stage === 'writing' ? 'Writing the note' : 'Listening again carefully'}</h3><p class="dim">You can keep working. It will say when it is ready.</p></div>`;
  if (s.status === 'failed') return html`${title}<div class="pbody"><div class="warns"><p class="stop">${icon('warn')}<span>${s.error}</span></p></div><p>The recording is safe.</p><button class="primary wide" data-act="sRetry">${icon('redo')} Try again</button><button class="wide" data-act="sMoreAudio">${icon('mic')} Record more</button><button class="link bad" data-act="sDelete">Delete this recording</button></div>`;
  if (['draft', 'recording'].includes(s.status)) return html`${title}<div class="pbody"><h3>This recording was not finished</h3><p class="dim">${s.chunks.length ? `${clock(secs)} is saved.` : 'Nothing was recorded.'}</p>${s.chunks.length ? html`<button class="primary wide" data-act="sRetry">${icon('check')} Write the note now</button>` : ''}<button class="wide" data-act="sMoreAudio">${icon('mic')} ${s.chunks.length ? 'Continue recording' : 'Start recording'}</button><button class="link bad" data-act="sDelete">Delete</button></div>`;
  return html`${title}<div class="tabs scrolls" role="tablist">${s.notes.map(x => html`<button role="tab" aria-selected="${P.tab === x.id}" data-act="sTab" data-v="${x.id}">${x.name}</button>`)}<button role="tab" aria-selected="${P.tab === 'transcript'}" data-act="sTab" data-v="transcript">Transcript</button><button data-act="sAddNote" aria-label="Write another format" title="Write another format">${icon('plus')}</button></div>
    <div class="pbody result"><div class="meta">${s.sound ? html`<span class="tag ${s.sound === 'Good' ? 'go' : 'next'}">Sound: ${s.sound}</span>` : ''}<span class="dim">${[day(s.created_at), time(s.created_at), secs && clock(secs)].filter(Boolean).join(' · ')}</span><span class="grow"></span><button class="icon ${s.rating > 0 ? 'on' : ''}" data-act="sRate" data-v="1" aria-label="Good note" title="Good note">${icon('up1')}</button><button class="icon ${s.rating < 0 ? 'on' : ''}" data-act="sRate" data-v="-1" aria-label="Needs work" title="Needs work">${icon('down1')}</button></div>
      ${s.sound && s.sound !== 'Good' ? html`<p class="fine">${s.sound === 'Too quiet' ? 'Move the microphone closer next time.' : 'Move the microphone a little further away next time.'}</p>` : ''}
      ${P.tab === 'transcript' ? transcriptView(s) : n ? noteView(n) : ''}</div>
    <div class="pfoot">${pad?.status === 'ready' ? html`<button class="primary wide" data-act="sToPad">${icon('rx')} Copy to Rx pad</button>` : ''}${panelMode && hasPage() && n ? html`<button class="wide" data-act="sInsert">${icon('insert')} Put in the page</button>` : ''}
      <div class="quick"><button data-act="sAddNote">${icon('plus')}<span>Add format</span></button><button data-act="sPrint">${icon('print')}<span>Print</span></button><button data-act="sRecent">${icon('clock')}<span>Recent</span></button><button class="bad" data-act="sDelete">${icon('bin')}<span>Delete</span></button><button data-act="sNew">${icon('mic')}<span>New</span></button></div></div>`;
}

const copyBtn = i => html`<button class="icon" data-act="sCopy" data-i="${i}" aria-label="Copy this part">${icon('copy')}</button>`;
function noteView(n) {
  if (n.status === 'writing') return html`<div class="center"><div class="spin"></div><p>Writing ${n.name}</p></div>`;
  if (n.status === 'failed') return html`<div class="warns"><p class="stop">${icon('warn')}<span>${n.error}</span></p></div><button data-act="sRedo">${icon('redo')} Try again</button>`;
  const checks = n.checks.length ? html`<div class="warns"><p class="care">${icon('warn')}<span>Please check: ${n.checks.length > 1 ? html`<ul>${n.checks.map(c => html`<li>${c}</li>`)}</ul>` : n.checks[0]}</span></p></div>` : '';
  if (n.pad) return html`${checks}${padCards(n).map(([t, rows], i) => html`<section class="ncard"><div class="row"><h3>${t}</h3><span class="grow"></span>${copyBtn(i)}</div>${rows.map(r => html`<div class="nrow ${r.unsure ? 'unsure' : ''}"><b>${r.a}</b>${r.b ? html`<span>${r.b}</span>` : ''}${r.unsure ? html`<small>${icon('warn')} ${r.unsure}</small>` : ''}</div>`)}</section>`)}<p class="fine">Nothing changes on the pad until you copy it. Edit it there.</p>`;
  return html`${checks}${n.sections.map((x, i) => html`<section class="ncard"><div class="row"><h3>${x.title}</h3><span class="grow"></span>${copyBtn(i)}</div>${x.type === 'meds' ? html`${x.meds.map((m, j) => html`<div class="nmed">${[['name', 'Medicine'], ['dose', 'Dose'], ['frequency', 'When'], ['timing', 'Food'], ['duration', 'For'], ['notes', 'Notes']].map(([f, l]) => html`<input data-input="sMed" data-i="${i}" data-j="${j}" data-f="${f}" value="${m[f]}" placeholder="${l}" aria-label="${l}">`)}</div>`)}${x.meds.length ? '' : html`<p class="dim">None</p>`}` : html`<textarea data-input="sText" data-i="${i}" rows="1" aria-label="${x.title}" placeholder="Not discussed">${x.content}</textarea>`}</section>`)}
    ${P.edits?.note === n.id ? P.edits.list.map((e, i) => html`<div class="offer"><b>${{ replace: 'Change', add: 'Add', remove: 'Remove' }[e.action]} ${e.title || n.sections[e.index]?.title}</b>${e.action === 'remove' ? '' : prose(e.meds.length ? e.meds.map(m => '- ' + rowText('meds', m)).join('\n') : e.content)}<div class="row"><button class="primary" data-act="sTake" data-i="${i}">Use it</button><button data-act="sDrop" data-i="${i}">Dismiss</button></div></div>`) : ''}
    ${P.edits?.note === n.id && P.edits.reply ? html`<div class="msg">${prose(P.edits.reply)}</div>` : ''}<form class="askbar" data-form="sAsk"><textarea id="sasktext" name="text" rows="1" placeholder="Ask, or say what to change" aria-label="Ask about this note" maxlength="4000"></textarea><button type="button" class="icon" data-act="speak" data-into="#sasktext" aria-label="Speak instead">${icon('mic')}</button><button class="primary icon" aria-label="Send">${icon('send')}</button></form>`;
}
function padCards(n) {
  const p = n.pad.pad, h = n.pad.history, out = [];
  const known = Object.values(h).filter(Array.isArray).flat();
  if (known.length) out.push(['Medical history', known.map(r => ({ a: r.status === 'N' ? 'No ' + r.name : r.name, b: [r.since && 'since ' + r.since, r.details].filter(Boolean).join(', ') }))]);
  for (const k of Object.keys(PARTS)) {
    if (k === 'exam' && vitalsText(p.vitals).length) out.push(['Vitals', vitalsText(p.vitals).map(a => ({ a }))]);
    if (p[k].length) out.push([PARTS[k], p[k].map(r => ({ a: k === 'symptoms' && r.absent ? 'No ' + r.name.toLowerCase() : r.name, b: k === 'meds' ? [r.dose, r.frequency, r.timing, r.duration, r.notes].filter(Boolean).join(' · ') : [r.since && 'Since ' + r.since, r.severity, r.status, r.details].filter(Boolean).join(' · '), unsure: r.unsure }))]);
  }
  if (p.followup.date || p.followup.note || p.refer) out.push(['Next steps', [p.followup.date && { a: 'Come back on ' + new Date(p.followup.date + 'T12:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'long' }), b: p.followup.note, unsure: p.followup.unsure }, p.refer && { a: 'Refer to ' + p.refer }].filter(Boolean)]);
  return out;
}
const transcriptView = s => html`${s.has_audio ? html`<audio controls preload="none" src="/api/sessions/${s.id}/audio"></audio>` : html`<p class="fine">The recording was deleted, as set in Settings. The transcript is kept.</p>`}<div class="says">${s.transcript.map((t, i) => html`<div class="${t.speaker === 'Doctor' ? 'doc' : ''}">${t.speaker ? html`<b>${t.speaker}</b>` : ''}<textarea rows="1" data-input="sTurn" data-i="${i}" aria-label="${t.speaker || 'Transcript'}">${t.text}</textarea></div>`)}</div>
  <div class="row"><button data-act="sCopyAll">${icon('copy')} Copy</button><button data-act="sRewrite">${icon('redo')} Write the notes again</button></div>${s.jotted ? html`<p class="lab">Your notes</p><p>${s.jotted}</p>` : ''}`;

/* ---------- Floating recorder ---------- */

let spot = null;
export function drawFloat() {
  const el = $('#float'), r = S.rec, away = r && !($('#scribe') && here(r.sid) && P.view === 'session');
  el.hidden = panelMode || !(away || S.float);
  if (el.hidden) return;
  if (spot) Object.assign(el.style, { left: Math.min(spot[0], innerWidth - 300) + 'px', top: Math.min(spot[1], innerHeight - 120) + 'px', right: 'auto', bottom: 'auto' });
  el.className = r ? 'on' : '';
  el.innerHTML = html`<div class="fhead"><span>${icon('grip')}</span><b>${r ? (r.name || 'Recording') : 'Ready to record'}</b><span class="grow"></span>${r ? html`<button class="icon" data-act="fOpen" aria-label="Open the recording">${icon('pop')}</button>` : html`<button class="icon" data-act="sFloat" aria-label="Close">${icon('x')}</button>`}</div>
    ${r ? html`<div class="row">${timer()}<canvas class="wave" aria-hidden="true"></canvas></div>${controls(r)}` : html`<p class="fine">${summary(set().defaults)}</p><button class="stop wide" data-act="sRecord">${icon('mic')} Start recording${P.patient ? ' ' + P.patient.name.split(' ')[0] : ''}</button>`}`;
}
addEventListener('pointerdown', e => {
  const h = e.target.closest?.('.fhead'); if (!h || e.target.closest('button')) return;
  const el = $('#float'), b = el.getBoundingClientRect(), dx = e.clientX - b.left, dy = e.clientY - b.top; e.preventDefault();
  const mv = m => { spot = [Math.max(0, Math.min(m.clientX - dx, innerWidth - b.width)), Math.max(0, Math.min(m.clientY - dy, innerHeight - b.height))]; Object.assign(el.style, { left: spot[0] + 'px', top: spot[1] + 'px', right: 'auto', bottom: 'auto' }); };
  const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); };
  addEventListener('pointermove', mv); addEventListener('pointerup', up);
});

/* ---------- Sessions page ---------- */

const L = { side: 'sessions', find: '', list: [], queue: [] };
pages.scribe = async (id, current) => {
  P.visit = null; P.before = {};
  if (panelMode) show(html`<div id="scribe" class="solo"></div>`);
  else show(html`${head('Scribe', html`<button class="primary" data-act="sNew">${icon('plus')} New recording</button>`)}<div class="split scribepage"><section class="card side" id="slist"></section><section class="card flush"><div id="scribe" class="widepanel"></div></section></div>`);
  if (id) await load(id); else { P.session = null; P.view = 'start'; P.tab = ''; if (S.rec) return go('/scribe/' + S.rec.sid); drawScribe(); }
  if (!panelMode && current()) { await refreshList(); }
};
async function refreshList() { [L.list, L.queue] = await Promise.all([api('GET', '/sessions?search=' + encodeURIComponent(L.find)), api('GET', '/queue').then(q => q.visits.filter(v => ['waiting', 'ongoing'].includes(v.status)))]); paintList(); }
const drawList = () => refreshList().catch(() => {});
function paintList() {
  const el = $('#slist'); if (!el) return;
  const typing = document.activeElement?.dataset?.input === 'sFind', groups = Object.groupBy(L.list, s => day(s.created_at));
  el.innerHTML = html`<div class="tabs" role="tablist">${[['sessions', 'Recordings', 0], ['queue', 'Queue', L.queue.length]].map(([k, n, c]) => html`<button role="tab" aria-selected="${L.side === k}" data-act="sSide" data-v="${k}">${n}${c ? html` <b>${c}</b>` : ''}</button>`)}</div>
    ${L.side === 'queue' ? (L.queue.length ? html`<ul class="people">${L.queue.map(v => html`<li>${avatar(v.name)}<span><b>${v.name}</b><small>${about(v)} · Token ${v.token}</small></span><button data-act="qGo" data-id="${v.id}">${icon('mic')} Record</button></li>`)}</ul>` : empty('queue', 'Nobody is waiting', 'Patients you check in appear here.'))
    : html`<input type="search" data-input="sFind" value="${L.find}" placeholder="Search names and notes" aria-label="Search recordings">${L.list.length ? Object.entries(groups).map(([d, list]) => html`<p class="lab">${d}</p><ul class="sess">${list.map(s => html`<li><a href="#/scribe/${s.id}" aria-current="${P.session?.id === s.id}"><i class="st ${S.rec?.sid === s.id ? 'rec' : s.status}"></i><span><b>${s.name || 'No patient yet'}</b><small>${time(s.created_at)}${s.ms ? ' · ' + clock(s.ms) : ''} · ${S.rec?.sid === s.id ? 'Recording' : STATUS[s.status]}</small></span></a></li>`)}</ul>`) : empty('mic', L.find ? 'Nothing found' : 'No recordings yet', L.find ? 'Try another word.' : 'Press Start recording to make your first one.')}`}`;
  if (typing) { const i = $('[data-input=sFind]'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
}
const findSoon = debounce(() => refreshList(), 200);

/* ---------- Buttons ---------- */

async function listMics() {
  const list = await navigator.mediaDevices?.enumerateDevices().catch(() => []) || [], sel = $('#mics');
  if (sel) sel.innerHTML = html`<option value="">Computer's default</option>${list.filter(x => x.kind === 'audioinput' && x.deviceId && x.deviceId !== 'default' && x.label).map(x => html`<option value="${x.deviceId}" ${x.deviceId === set().mic ? 'selected' : ''}>${x.label}</option>`)}`;
}
export async function testMic() {
  let heard = 0; const m = new Recorder({ onlevel: l => { const b = $('#vu'); if (b) b.style.width = Math.min(100, Math.sqrt(l) * 260) + '%'; if (l > 0.012 && ++heard === 6) $('#micsay').textContent = 'Working. It can hear you clearly.'; } });
  const closed = dialog(html`<h2>Test your microphone</h2><p id="micsay" role="status">Say a sentence at your normal volume.</p><div class="vu"><i id="vu"></i></div><p class="fine">If the bar does not move, choose another microphone, or check that it is not muted.</p><div class="row end"><button value="" class="primary">Done</button></div>`);
  try { await m.start(set().mic); listMics(); await closed; } catch (e) { $('#dialog').close(''); throw e; } finally { m.stop(); }
}
const defaults = p => patchSet({ defaults: p }).then(drawScribe);
const freshNote = async () => { await Promise.all([jot.now(), saveNote.now()]); return P.session.notes.find(n => n.id === P.tab); };
async function removeSession(sid) {
  await api('DELETE', '/sessions/' + sid);
  if (openVisit()) openVisit().sessions = openVisit().sessions.filter(s => s.id !== sid);
  if (here(sid)) { P.session = null; P.view = 'start'; }
  if (onPage()) go('/scribe'); else drawScribe();
}
Object.assign(acts, {
  sRecord: () => recordNow(), sPause: () => { S.rec.mic.paused = !S.rec.mic.paused; drawScribe(); }, sFinish: finish,
  sDiscard: async () => { if (!await confirmBox('Discard this recording?', 'What was said so far will be deleted. This cannot be undone.', 'Discard')) return; const sid = await stop(); await removeSession(sid); },
  sMoreAudio: () => recordNow(P.session), sRetry: async () => { P.session = await api('POST', `/sessions/${P.session.id}/finish`); drawScribe(); watch(P.session.id); },
  sEdit: () => { P.back = P.view; P.view = 'edit'; drawScribe(); }, sBack: () => { P.view = P.session && P.back !== 'start' ? 'session' : 'start'; drawScribe(); },
  sFloat: () => { S.float = !S.float; drawFloat(); if (S.float) toast('The recorder now floats over the app. Drag it by its top edge.'); },
  sNew: async () => { if (S.rec) return toast('Finish the current recording first.'); P.session = null; P.view = 'start'; P.before = {}; if (!P.visit) P.patient = null; if (onPage()) go('/scribe'); else drawScribe(); if (!$('#scribe')) go('/scribe'); },
  sWho: async () => { const p = await choosePatient(); if (p) { P.patient = p; drawScribe(); } },
  sLang: el => { const c = el.dataset.v, l = set().defaults.languages; return defaults({ languages: !c ? [] : l.includes(c) ? l.filter(x => x !== c) : [...l, c].slice(-2) }); },
  sFormat: el => { const c = el.dataset.v, t = set().defaults.templates; if (t.length === 1 && t[0] === c) return toast('Keep at least one format.'); return defaults({ templates: t.includes(c) ? t.filter(x => x !== c) : [...t, c].slice(-4) }); },
  sSet: el => defaults({ [el.dataset.k]: el.dataset.v }), sMicTest: testMic, sTab: async el => { await Promise.all([jot.now(), saveNote.now()]); P.tab = el.dataset.v; drawScribe(); },
  sRecent: async () => {
    if (onPage() && !panelMode) { $('[data-input=sFind]')?.focus(); return; }
    P.back = P.view; P.view = 'recent'; drawScribe();
    const list = await api('GET', '/sessions' + (P.visit ? '?patient=' + P.visit.patient_id : '')), el = $('#recent');
    if (el) el.innerHTML = list.length ? html`<ul class="sess">${list.slice(0, 40).map(s => html`<li><button data-act="sPick" data-id="${s.id}" data-visit="${s.visit_id}"><i class="st ${s.status}"></i><span><b>${s.name || 'No patient yet'}</b><small>${day(s.created_at)}, ${time(s.created_at)} · ${STATUS[s.status]}</small></span></button></li>`)}</ul>` : empty('mic', 'No recordings yet', 'They appear here after you record.');
  },
  sPick: el => P.visit && el.dataset.visit === P.visit.id || panelMode ? load(el.dataset.id) : go('/scribe/' + el.dataset.id),
  sSide: el => { L.side = el.dataset.v; paintList(); }, qGo: async el => { await api('PATCH', '/visits/' + el.dataset.id, { status: 'ongoing' }); S.startVoice = el.dataset.id; go('/visit/' + el.dataset.id); },
  sCopy: async el => { const n = await freshNote(), i = Number(el.dataset.i); if (n.pad) { const [t, rows] = padCards(n)[i]; return copyText(`${t}\n${rows.map(r => '- ' + r.a + (r.b ? ': ' + r.b : '')).join('\n')}`); } return copyText(noteText({ sections: [n.sections[i]] })); },
  sCopyAll: () => copyText(P.session.transcript.map(t => (t.speaker ? t.speaker + ': ' : '') + t.text).join('\n')),
  sInsert: async () => { const n = await freshNote(); postMessage({ from: 'bolrx', insert: P.tab === 'transcript' || !n ? P.session.transcript.map(t => t.text).join('\n') : noteText(n) }, location.origin); },
  sPrint: async () => {
    const s = P.session, n = await freshNote();
    const parts = !n ? [['Transcript', html`${s.transcript.map(t => html`<p>${t.speaker ? html`<b>${t.speaker}:</b> ` : ''}${t.text}</p>`)}`]] : n.pad ? padCards(n).map(([t, rows]) => [t, html`<ul>${rows.map(r => html`<li>${r.a}${r.b ? ': ' + r.b : ''}</li>`)}</ul>`]) : n.sections.filter(x => x.content || x.meds.length).map(x => [x.title, html`${prose(x.type === 'meds' ? x.meds.map(m => '- ' + rowText('meds', m)).join('\n') : x.content)}`]);
    return printDoc(noteDoc(n?.name || 'Transcript', parts, s.patient, P.visit?.doctor || doctor(), new Date(s.created_at).toLocaleDateString('en-CA')));
  },
  sDelete: async () => { if (await confirmBox('Delete this recording?', 'The recording, transcript and its notes will be deleted. Anything already copied to the pad stays there.', 'Delete')) { await removeSession(P.session.id); toast('Recording deleted'); } },
  sToPad: async () => {
    const s = P.session, n = s.notes.find(x => x.pad);
    if (openVisit() && s.visit_id === openVisit().id) return openVisit().status === 'done' ? toast('This visit is finished. Press Make changes on the pad first.') : addToPad({ note_id: n.id }, 'Copied to the pad', null, s);
    let body = {};
    if (!s.visit_id && !s.patient_id) { const p = await choosePatient('Who was this visit with?', s.suggested); if (!p) return; body = { patient_id: p.id }; }
    const r = await api('POST', `/sessions/${s.id}/pad`, body);
    if (panelMode) return toast('Copied to the Rx pad in BolRx.');
    go('/visit/' + r.visit_id); toast('Copied to the pad');
  },
  sAddNote: async el => { const have = P.session.notes.map(n => n.template_id); menu(el, [...S.boot.templates.filter(t => t.saved && !have.includes(t.id)).slice(0, 12).map(t => ({ name: t.name, icon: 'page', run: async () => { P.session = await api('POST', `/sessions/${P.session.id}/notes`, { template_id: t.id }); P.tab = P.session.notes.at(-1).id; drawScribe(); watch(P.session.id); } })), { name: 'All formats', icon: 'list', run: () => go('/templates') }]); },
  sRedo: async () => { P.session = await api('POST', `/notes/${P.tab}/redo`); drawScribe(); watch(P.session.id); },
  sRewrite: async () => { if (!await confirmBox('Write the notes again?', 'The notes are written again from the transcript as it is now. Changes you typed in the notes are replaced.', 'Write again')) return; await jotTurn.now(); const sid = P.session.id; for (const n of P.session.notes) P.session = await api('POST', `/notes/${n.id}/redo`); P.tab = P.session.notes[0]?.id || 'transcript'; drawScribe(); watch(sid); },
  sRate: async el => {
    const v = Number(el.dataset.v), s = P.session; s.rating = s.rating === v ? 0 : v; await api('PATCH', '/sessions/' + s.id, { rating: s.rating }); drawScribe();
    if (s.rating >= 0) return s.rating && toast('Thanks. Noted.');
    const got = await formBox(html`<h2>What should it do differently?</h2><p class="dim">BolRx follows this in every note from now on. You can change it in Settings.</p><textarea name="text" rows="3" placeholder="e.g. Write the duration of every symptom. Do not include advice I did not give." aria-label="What should it do differently?"></textarea><div class="row end"><button value="">Skip</button><button value="ok" class="primary">Remember this</button></div>`);
    if (got?.text.trim()) { await patchSet({ style: `${set().style}\n${got.text}`.trim() }); toast('It will follow this from the next note.'); }
  },
  sTake: async el => {
    const n = P.session.notes.find(x => x.id === P.tab), [e] = P.edits.list.splice(el.dataset.i, 1), sec = { title: e.title, rx: n.sections[e.index]?.rx || '', type: e.meds.length ? 'meds' : n.sections[e.index]?.type === 'meds' && e.action === 'replace' ? 'meds' : 'text', content: e.content, meds: e.meds };
    if (e.action === 'remove') n.sections.splice(e.index, 1); else if (e.action === 'add') n.sections.splice(e.index + 1, 0, { ...sec, rx: '' }); else n.sections[e.index] = sec;
    saveNote(); await saveNote.now(); drawScribe();
  }, sDrop: el => { P.edits.list.splice(el.dataset.i, 1); drawScribe(); },
  fOpen: () => { const r = S.rec; if (r.visit) go('/visit/' + r.visit); else go('/scribe/' + r.sid); },
  sUpload: () => { const i = Object.assign(document.createElement('input'), { type: 'file', accept: 'audio/*,video/mp4,video/webm' }); i.onchange = () => useFile(i.files[0]).catch(fail); i.click(); },
  sMore: el => menu(el, [P.session && !running() && { name: 'New recording', icon: 'mic', run: () => acts.sNew() }, { name: 'How it writes', icon: 'gear', run: () => acts.sEdit() }, { name: 'Test microphone', icon: 'mic', run: testMic }, { name: 'Recent recordings', icon: 'clock', run: () => acts.sRecent() },
    { name: set().chime ? 'Turn off the ready sound' : 'Turn on the ready sound', icon: 'check', run: async () => { await patchSet({ chime: !set().chime }); toast(set().chime ? 'You will hear a sound when a note is ready.' : 'Sound is off.'); } }, P.session?.transcript.length && { name: 'Download as text', icon: 'page', run: () => save('note.txt', new Blob([[...P.session.notes.map(n => `${n.name.toUpperCase()}\n\n${noteText(n)}`), 'TRANSCRIPT\n\n' + P.session.transcript.map(t => (t.speaker ? t.speaker + ': ' : '') + t.text).join('\n')].join('\n\n\n')], { type: 'text/plain' })) }, !panelMode && { name: 'How to use it', icon: 'help', run: () => go('/settings/help') }]),
});
async function useFile(file) {
  if (file && !await agreed()) return;
  if (!file) return;
  const vis = P.visit; let s, seq = 0; toast('Reading the file');
  for await (const { wav, speech } of splitFile(file)) { s ||= await create(); await api('POST', `/sessions/${s.id}/audio?seq=${seq++}&speech=${speech}&live=false`, wav); }
  if (!s) throw new Error('This file has no sound in it.');
  const done = await api('POST', `/sessions/${s.id}/finish`);
  if (vis === P.visit) { P.session = done; P.view = 'session'; if (onPage()) return go('/scribe/' + s.id); drawScribe(); }
  watch(s.id);
}
const jotTurn = debounce(() => P.session && api('PATCH', '/sessions/' + P.session.id, { transcript: P.session.transcript }).catch(fail), 600);
leaving.push(() => jotTurn.now());
Object.assign(inputs, {
  sContext: el => { P.before.context = el.value; }, sJot: el => { P.session.jotted = el.value; jot(); }, sFind: el => { L.find = el.value; findSoon(); },
  sText: el => { P.session.notes.find(n => n.id === P.tab).sections[el.dataset.i].content = el.value; saveNote(); }, sMed: el => { P.session.notes.find(n => n.id === P.tab).sections[el.dataset.i].meds[el.dataset.j][el.dataset.f] = el.value; saveNote(); },
  sTurn: el => { P.session.transcript[el.dataset.i].text = el.value; jotTurn(); },
});
changes.mic = el => patchSet({ mic: el.value }); changes.sNoteLang = el => defaults({ note_language: el.value });
forms.sAsk = async f => {
  const message = f.text.value.trim(), note = P.tab, sid = P.session.id; if (!message) return;
  await saveNote.now(); const b = $('button.primary', f); b.classList.add('busy');
  try { const r = await api('POST', `/sessions/${sid}/ask`, { note_id: note, message }); if (here(sid)) { P.edits = { note, reply: r.reply, list: r.edits }; drawScribe(); $('#scribe .offer, #scribe .msg')?.scrollIntoView({ block: 'center', behavior: 'smooth' }); } } finally { b.classList.remove('busy'); }
};
addEventListener('message', e => { if (e.source === window && e.data?.to === 'bolrx') toast(String(e.data.text)); });
