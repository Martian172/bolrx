// The prescription as a document: used for the preview, printing and sharing, and as plain text.
import { html, $, icon, nice, about, money, time } from './ui.js';
import { S, set } from './core.js';

export const PARTS = { symptoms: 'Symptoms', exam: 'Examination', diagnosis: 'Diagnosis', meds: 'Medicines', tests: 'Tests', advice: 'Advice' };
const low = s => s.charAt(0).toLowerCase() + s.slice(1);

export function rowText(part, r) {
  if (part === 'symptoms' && r.absent) return 'No ' + low(r.name);
  if (part === 'meds') return [r.name, r.dose, r.frequency, r.timing, r.duration && 'for ' + r.duration, r.notes].filter(Boolean).join(', ');
  if (part === 'exam' && r.details) return `${r.name}: ${r.details}`;
  const more = [r.since && 'since ' + r.since, r.severity && r.severity.toLowerCase(), r.status && r.status.toLowerCase(), r.details].filter(Boolean).join(', ');
  return r.name + (more ? ` (${more})` : '');
}
export const vitalsText = v => S.boot.vitals.filter(x => v?.[x.key]).map(x => `${x.name} ${v[x.key]} ${x.unit}`);
export function bmi(v) { const w = parseFloat(v?.weight), h = parseFloat(v?.height) / 100; return w > 0 && h > 0.3 ? (w / h / h).toFixed(1) : ''; }

export function padText(p, order = Object.keys(PARTS)) {
  const out = [];
  for (const part of order) {
    if (part === 'exam' && vitalsText(p.vitals).length) out.push('Vitals: ' + vitalsText(p.vitals).join(', '));
    if (p[part]?.length) out.push(`${PARTS[part]}:\n` + p[part].map(r => '- ' + rowText(part, r)).join('\n'));
  }
  if (p.refer) out.push('Refer to: ' + p.refer);
  if (p.followup?.date || p.followup?.note) out.push('Follow-up: ' + [nice(p.followup.date), p.followup.note].filter(Boolean).join('. '));
  return out.join('\n\n');
}
export const noteText = n => n.pad ? padText(n.pad.pad) : n.sections.filter(x => x.content || x.meds.length).map(x => `${x.title}\n${x.type === 'meds' ? x.meds.map(m => '- ' + rowText('meds', m)).join('\n') : x.content}`).join('\n\n');

const LABELS = ['Medicine', 'Dose', 'When', 'For', 'Notes', 'Advice', 'Next visit', 'Morning - afternoon - night', 'Morning - afternoon - evening - night'];
/** Everything a patient needs to read. Medicine names stay in English. */
export const patientTexts = p => [...LABELS, ...p.meds.flatMap(m => [m.dose, m.frequency, m.timing, m.duration, m.notes]).filter(x => /[a-z]/i.test(x)), ...p.advice.map(a => a.name), p.followup.note].filter(Boolean);

export function letterhead(doc, hint = '') {
  const c = set().clinic, p = set().print;
  if (!p.header) return html`<div style="height:${p.top}mm"></div>`;
  return html`<header class="lh ${p.style}"><div class="who">${c.logo ? html`<img src="${c.logo}" alt="">` : ''}<div><b>${doc?.name || hint}</b><span>${[doc?.qualification, doc?.speciality].filter(Boolean).join(', ')}</span>${doc?.reg_no ? html`<span>Reg. No. ${doc.reg_no}</span>` : ''}</div></div>
    <div class="where"><b>${c.name}</b><span>${c.address}</span><span>${c.phone}</span></div></header>`;
}
const page = (inner, doc, sign = true, after = '') => {
  const p = set().print;
  return html`<article class="sheet ${p.size}" style="--accent:${p.color};--pt:${p.text}pt">${letterhead(doc)}${inner}
    ${sign ? html`<div class="sign">${doc?.signature ? html`<img src="${doc.signature}" alt="">` : html`<i></i>`}<b>${doc?.name}</b><span>${doc?.qualification}</span></div>` : ''}${after}<footer>${p.footer}</footer></article>`;
};
const patientBar = (p, day) => html`<div class="pbar"><span><b>${p.name}</b>${about(p) ? ', ' + about(p) : ''}</span><span>${p.code}${p.phone ? ' · ' + p.phone : ''}</span><span>${nice(day)}</span></div>`;
const strokes = v => v.canvas?.length ? html`<section class="sketch"><h4>Drawing</h4>${drawing(v.canvas)}</section>` : '';
export const drawing = list => html`<svg class="ink" viewBox="0 0 1000 620">${bodyShape(list)}${list.filter(s => s.p).map(s => html`<polyline points="${s.p.map(q => q.join(',')).join(' ')}" fill="none" stroke="${s.c}" stroke-width="${s.w}" stroke-linecap="round" stroke-linejoin="round"/>`)}</svg>`;
const figure = x => html`<g transform="translate(${x} 30)"><circle cx="0" cy="42" r="36"/><path d="M-14 76v18c-34 6-62 14-68 44l-22 140c-2 14 16 18 21 5l31-108-4 118-14 236c0 18 28 20 32 2l28-210h20l28 210c4 18 32 16 32-2l-14-236-4-118 31 108c5 13 23 9 21-5l-22-140c-6-30-34-38-68-44V76"/></g>`;
export const bodyShape = list => list.some(s => s.bg === 'body') ? html`<g fill="none" stroke="#b9c8c3" stroke-width="3">${figure(290)}${figure(710)}</g><g fill="#7c8f89" font-size="24" text-anchor="middle"><text x="290" y="612">Front</text><text x="710" y="612">Back</text></g>` : '';

export function rxDoc(v, lang = v.lang) {
  const p = v.pad, hide = set().print.hide, tr = lang && lang !== 'English' ? v.tr?.[lang] || {} : {}, t = s => tr[s] || s;
  const h = v.patient.history, has = part => !hide.includes(part);
  const block = (title, inner) => html`<section><h4>${title}</h4>${inner}</section>`;
  const list = part => has(part) && p[part].length ? block(PARTS[part], html`<p>${p[part].filter(r => set().print.said_no || !r.absent).map((r, i) => html`${i ? '; ' : ''}${rowText(part, r)}`)}</p>`) : '';
  const known = has('history') ? [['Known conditions', h.conditions.filter(c => c.status === 'Y')], ['Takes', h.medications]].filter(x => x[1].length) : [];
  const vit = has('vitals') ? [...vitalsText(p.vitals), ...(bmi(p.vitals) ? ['BMI ' + bmi(p.vitals)] : [])] : [];
  const pattern = p.meds.some(m => /^[\d½¼]+(-[\d½¼]+){2}$/.test(m.frequency)) ? LABELS[7] : p.meds.some(m => /^[\d½¼]+(-[\d½¼]+){3}$/.test(m.frequency)) ? LABELS[8] : '';
  return page(html`${patientBar(v.patient, v.day)}
    ${h.allergies.length ? html`<p class="allergy">Allergies: ${h.allergies.map(a => a.name).join(', ')}</p>` : ''}
    ${known.map(([n, rows]) => block(n, html`<p>${rows.map(r => r.name + (r.since ? ` (${r.since})` : '')).join(', ')}</p>`))}
    ${list('symptoms')}${vit.length ? block('Vitals', html`<p>${vit.join(', ')}</p>`) : ''}${list('exam')}${list('diagnosis')}
    ${p.meds.length ? html`<div class="rxmark">℞</div><table><thead><tr><th></th><th>${t('Medicine')}</th><th>${t('Dose')}</th><th>${t('When')}</th><th>${t('For')}</th><th>${t('Notes')}</th></tr></thead><tbody>${p.meds.map((m, i) => html`<tr><td>${i + 1}</td><td><b>${m.name}</b>${set().print.generic && v.generics?.[m.name] ? html`<small class="generic">${v.generics[m.name]}</small>` : ''}</td><td>${t(m.dose)}</td><td>${t(m.frequency)}${m.timing ? html`<small>${t(m.timing)}</small>` : ''}</td><td>${t(m.duration)}</td><td>${t(m.notes)}</td></tr>`)}</tbody></table>${pattern ? html`<p class="key">${t(pattern)}</p>` : ''}` : ''}
    ${has('tests') && p.tests.length ? block('Tests', html`<p>${p.tests.map(r => rowText('tests', r)).join('; ')}</p>`) : ''}
    ${has('advice') && p.advice.length ? block(t('Advice'), html`<ul>${p.advice.map(a => html`<li>${t(a.name)}</li>`)}</ul>`) : ''}
    ${p.refer ? block('Refer to', html`<p>${p.refer}</p>`) : ''}
    ${p.followup.date || p.followup.note ? block(t('Next visit'), html`<p><b>${nice(p.followup.date)}</b> ${t(p.followup.note)}</p>`) : ''}`, v.doctor, true, has('canvas') ? strokes(v) : '');
}

export const noteDoc = (title, sections, patient, doc, day) => page(html`${patient ? patientBar(patient, day) : ''}<h3>${title}</h3>${sections.map(([n, body]) => html`<section><h4>${n}</h4>${body}</section>`)}`, doc);
export const dietDoc = v => noteDoc(v.diet.title || 'Diet plan', [['Meals', html`<table><tbody>${v.diet.meals.map(m => html`<tr><td>${m.time}</td><td><b>${m.name}</b></td><td>${m.items}</td></tr>`)}</tbody></table>`],
  ...(v.diet.avoid.length ? [['Avoid', html`<ul>${v.diet.avoid.map(x => html`<li>${x}</li>`)}</ul>`]] : []), ...(v.diet.tips.length ? [['Good to know', html`<ul>${v.diet.tips.map(x => html`<li>${x}</li>`)}</ul>`]] : [])], v.patient, v.doctor, v.day);
const ONES = ['', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen'], TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'];
/** 125000 -> one lakh twenty-five thousand */
export function inWords(n) {
  if (n < 20) return ONES[n];
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? '-' + ONES[n % 10] : '');
  const [size, name] = n >= 1e7 ? [1e7, 'crore'] : n >= 1e5 ? [1e5, 'lakh'] : n >= 1000 ? [1000, 'thousand'] : [100, 'hundred'];
  return `${inWords(Math.floor(n / size))} ${name} ${inWords(n % size)}`.trim();
}
export const receiptDoc = v => page(html`${patientBar(v, v.day)}<h3>Receipt</h3><p>Receipt no. ${[v.code, v.day.replaceAll('-', ''), v.token].filter(Boolean).join('-')}</p><table><tbody><tr><td>${v.service || 'Consultation'}</td><td class="num">${money(v.amount)}</td></tr><tr><td><b>Paid by ${v.pay_mode}</b></td><td class="num"><b>${money(v.amount)}</b></td></tr></tbody></table>${v.amount ? html`<p>Rupees ${inWords(v.amount)} only</p>` : ''}`, S.boot.doctors.find(d => d.id === v.doctor_id) || { name: v.doctor });

export function printDoc(doc) {
  const p = set().print;
  $('#print').innerHTML = doc;
  $('#pagesize').textContent = `@page { size: ${p.size}; margin: 12mm; }`;
  const ready = [...document.querySelectorAll('#print img')].map(i => i.decode().catch(() => {}));
  return Promise.all(ready).then(() => print());
}

export function shareText(v, lang = v.lang) {
  const p = v.pad, tr = lang !== 'English' ? v.tr?.[lang] || {} : {}, t = s => tr[s] || s, c = set().clinic;
  const out = [`*${c.name || v.doctor?.name || 'Prescription'}*`, `${v.patient.name}, ${nice(v.day)}`];
  if (p.meds.length) out.push(`*${t('Medicine')}*\n` + p.meds.map((m, i) => `${i + 1}. ${m.name}\n   ` + [m.dose, m.frequency, m.timing, m.duration, m.notes].filter(Boolean).map(t).join(', ')).join('\n'));
  if (p.tests.length) out.push('*Tests*\n' + p.tests.map(x => '- ' + x.name).join('\n'));
  if (p.advice.length) out.push(`*${t('Advice')}*\n` + p.advice.map(x => '- ' + t(x.name)).join('\n'));
  if (p.followup.date) out.push(`*${t('Next visit')}*: ${nice(p.followup.date)} ${t(p.followup.note)}`.trim());
  if (v.doctor?.name) out.push([v.doctor.name, c.phone].filter(Boolean).join(', '));
  return out.join('\n\n');
}
export const waNumber = phone => { const d = (phone || '').replace(/\D/g, '').replace(/^0+/, ''); return d.length === 10 ? '91' + d : d; };
