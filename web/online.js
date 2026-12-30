// Only for the online version: signing in, invitation links, staff and your own account.
import { html, $, icon, api, toast, dialog, formBox, confirmBox, menu, day, time, copyText } from './ui.js';
import { S, acts, forms, show, avatar } from './core.js';

export const ROLE = { owner: 'Owner', doctor: 'Doctor', reception: 'Reception' };
const CAN = { owner: 'Staff, clinic settings, backups, and the queue and payments of every doctor. Reads prescriptions only of their own patients', doctor: 'Their own patients, prescriptions, recordings and notes. Not those of other doctors, unless shared', reception: 'Queue, bookings, vitals and payments. Cannot read prescriptions or notes' };
const box = inner => { document.body.classList.add('bare'); show(html`<div class="lockpage">${inner}</div>`); };
const start = () => { location.hash = '#/queue'; location.reload(); };
const problem = e => { const m = $('#lockmsg'); m.textContent = e.message; };

/* ---------- Signing in ---------- */

export function signIn(said = '') {
  box(html`<form data-form="signIn"><img src="/icon.svg" alt="" width="56" height="56"><h1>Sign in to BolRx</h1>${said ? html`<p class="dim">${said}</p>` : ''}
    <label>Email or mobile number<input name="login" required maxlength="120" autocomplete="username" autocapitalize="none" spellcheck="false"></label><label>Password<input type="password" name="password" required maxlength="200" autocomplete="current-password"></label>
    <button class="primary big">Sign in</button><p id="lockmsg" class="bad" role="alert"></p>${S.boot.signup ? html`<a class="btn wide" href="#/new">Create your clinic</a>` : ''}<p class="fine">Forgot your password? Ask the owner of your clinic for a new link. Owners can ask BolRx support.</p></form>`);
  $('input[name=login]').focus();
}
const codeBox = () => html`<label id="codebox">6-digit code from your authenticator app<input name="code" required inputmode="numeric" maxlength="7" autocomplete="one-time-code"></label>`;
forms.signIn = async f => {
  try {
    const r = await api('POST', '/signin', { login: f.login.value, password: f.password.value, code: f.code?.value || '' });
    if (!r.need_code) { location.hash = '#/queue'; return location.reload(); }
    f.password.parentElement.insertAdjacentHTML('afterend', codeBox()); problem({ message: '' }); f.code.focus();
  } catch (e) { problem(e); (f.code || f.password).select(); }
};

/** Only when the server has a sign-up code. Every new clinic starts empty and apart from all others. */
export function signUp() {
  box(html`<form data-form="signUp"><img src="/icon.svg" alt="" width="56" height="56"><h1>Create your clinic</h1><p class="dim">For a doctor who is new to BolRx. If your clinic already uses BolRx, ask its owner to invite you instead.</p>
    <label>Sign-up code<input name="code" required maxlength="100" autocomplete="off" autocapitalize="none" spellcheck="false"></label><label>Your name<input name="name" required minlength="2" maxlength="120" autocomplete="name" placeholder="Dr Asha Rao"></label><label>Clinic name<input name="clinic" required minlength="2" maxlength="120" autocomplete="organization"></label>
    <label>Email or mobile number<input name="login" required minlength="3" maxlength="120" autocomplete="username" autocapitalize="none" spellcheck="false"></label><label>Password<input type="password" name="password" required minlength="10" maxlength="200" autocomplete="new-password"></label><label>The same password again<input type="password" name="again" required maxlength="200" autocomplete="new-password"></label>
    <p class="fine">At least 10 characters. A few words in a row are easy to remember. BolRx support gives you the sign-up code.</p><button class="primary big">Create my clinic</button><p id="lockmsg" class="bad" role="alert"></p><a class="fine" href="#/">I already have a sign-in</a></form>`);
  $('input[name=code]').focus();
}
forms.signUp = async f => {
  if (f.password.value !== f.again.value) return problem({ message: 'The two passwords are not the same.' });
  const { again, ...d } = Object.fromEntries(new FormData(f));
  try { await api('POST', '/signup', d); start(); } catch (e) { problem(e); }
};

export async function joinPage(token) {
  let who;
  try { who = await api('POST', '/join/look', { token }); } catch (e) { return signIn(e.message); }
  box(html`<form data-form="join" data-token="${token}"><img src="/icon.svg" alt="" width="56" height="56"><h1>${who.again ? 'Choose a new password' : `Welcome, ${who.name}`}</h1><p class="dim">${who.clinic}. You will sign in with <b>${who.login}</b>.</p>
    <input type="text" name="username" value="${who.login}" autocomplete="username" hidden><label>Password<input type="password" name="password" required minlength="10" maxlength="200" autocomplete="new-password"></label><label>The same password again<input type="password" name="again" required maxlength="200" autocomplete="new-password"></label>
    <p class="fine">At least 10 characters. A few words in a row are easy to remember.</p><button class="primary big">Save and open BolRx</button><p id="lockmsg" class="bad" role="alert"></p></form>`);
  $('input[name=password]').focus();
}
forms.join = async f => {
  if (f.password.value !== f.again.value) return problem({ message: 'The two passwords are not the same.' });
  try { const r = await api('POST', '/join', { token: f.dataset.token, password: f.password.value }); if (r.sign_in) return signIn('Your new password is saved. Now sign in with it and your code.'); start(); } catch (e) { problem(e); }
};
/** While recording, signing in again happens on top of the page so nothing is lost. */
export async function signInAgain() {
  const got = await formBox(html`<h2>Sign in again</h2><p>The recording is still running and is safe.</p><label>Password for ${S.boot.me.login}<input type="password" name="password" required autocomplete="current-password"></label>${S.boot.me.second ? codeBox() : ''}<div class="row end"><button value="ok" class="primary">Sign in</button></div>`);
  if (got) await api('POST', '/signin', { login: S.boot.me.login, password: got.password, code: got.code || '' });
}

/* ---------- Staff ---------- */

let people = [], log = [];
export const loadStaff = async () => { [people, log] = await Promise.all([api('GET', '/staff'), api('GET', '/log')]); };
export const staffView = () => html`<section class="card"><div class="row"><h2>People who can sign in</h2><span class="grow"></span><button class="primary" data-act="stAdd">${icon('plus')} Invite someone</button></div>
    <ul class="people" id="staff">${people.map(p => html`<li>${avatar(p.name)}<span><b>${p.name} <span class="tag">${ROLE[p.role]}</span>${!p.active ? html` <span class="tag bad">No access</span>` : !p.joined ? html` <span class="tag next">Has not joined yet</span>` : ''}</b><small>${[p.login, p.last && `Last signed in ${day(p.last)}`, p.second && 'Uses sign-in codes'].filter(Boolean).join(' · ')}</small></span>${p.id === S.boot.me.id ? html`<small class="dim">You</small>` : html`<button class="icon" data-act="stMore" data-id="${p.id}" aria-label="More for ${p.name}">${icon('more')}</button>`}</li>`)}</ul>
    <p class="fine">Give each person their own sign-in. Then you can see who did what, and stop one person without changing it for everyone.</p></section>
  <section class="card"><h2>What each person can do</h2><dl class="faq">${Object.entries(ROLE).map(([k, n]) => html`<dt>${n}</dt><dd>${CAN[k]}.</dd>`)}</dl></section>
  <section class="card"><h2>Recent activity</h2>${log.length ? html`<ul class="plain" id="activity">${log.map(x => html`<li><b>${x.who}</b> ${x.what.charAt(0).toLowerCase() + x.what.slice(1)}${x.about ? html`: ${x.about}` : ''} <small>${day(x.at)}, ${time(x.at)}</small></li>`)}</ul>${log.length % 100 === 0 ? html`<button data-act="stOlder">Show older</button>` : ''}` : html`<p class="dim">Nothing yet.</p>`}</section>`;
const redraw = () => dispatchEvent(new HashChangeEvent('hashchange'));

async function giveLink(token, name) {
  const link = `${location.origin}/#/join/${token}`;
  await dialog(html`<h2>Send this link to ${name}</h2><p>They open it and choose their own password. It works once, for 3 days. Send it only to them.</p><input class="wide" readonly value="${link}" aria-label="Link" id="thelink">
    <div class="row end"><a class="btn" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent(`Your BolRx sign-in link. It works once, for 3 days: ${link}`)}">${icon('wa')} Open WhatsApp</a><button type="button" class="primary" id="copylink">Copy link</button><button value="">Done</button></div>`, d => { $('#copylink', d).onclick = () => copyText(link); $('#thelink', d).onfocus = e => e.target.select(); });
}
Object.assign(acts, {
  stAdd: async () => {
    const taken = new Set(people.filter(p => p.active).map(p => p.doctor_id)), free = S.boot.doctors.filter(d => !taken.has(d.id));
    for (let typed = { role: 'reception' }; ;) {
      const got = await formBox(html`<h2>Invite someone</h2><div class="fields"><label class="wide">Name<input name="name" value="${typed.name}" required maxlength="120"></label><label class="wide">Email or mobile number<input name="login" value="${typed.login}" required minlength="3" maxlength="120" autocomplete="off" autocapitalize="none"></label></div>
        <fieldset class="ticks col"><legend>What they can do</legend>${Object.entries(ROLE).reverse().map(([k, n]) => html`<label class="tick"><input type="radio" name="role" value="${k}" ${typed.role === k ? 'checked' : ''}><span><b>${n}</b> <small>${CAN[k]}.</small></span></label>`)}</fieldset>
        ${free.length ? html`<label id="whichdoc" ${typed.role === 'doctor' ? '' : 'hidden'}>Name on prescriptions<select name="doctor_id"><option value="">New doctor, as typed above</option>${free.map(d => html`<option value="${d.id}">${d.name}</option>`)}</select></label>` : ''}
        <div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Make the link</button></div>`, d => { d.onchange = e => { const w = $('#whichdoc', d); if (e.target.name === 'role' && w) w.hidden = e.target.value !== 'doctor'; }; });
      if (!got) return;
      try { const r = await api('POST', '/staff', got); S.boot.doctors = r.doctors; await giveLink(r.token, got.name); return redraw(); } catch (e) { toast(e.message); typed = got; }
    }
  },
  stMore: el => { const p = people.find(x => x.id === el.dataset.id), save = async (x, said) => { const r = await api('PATCH', '/staff/' + p.id, x); S.boot.doctors = r.doctors; toast(said); redraw(); };
    menu(el, p.active ? [{ name: p.joined ? 'Forgot password: new link' : 'Make a new invitation link', icon: 'copy', run: async () => giveLink((await api('POST', `/staff/${p.id}/link`)).token, p.name) },
      ...Object.keys(ROLE).filter(r => r !== p.role).map(r => ({ name: `Change to ${ROLE[r].toLowerCase()}`, icon: 'people', run: async () => { if (r !== 'owner' || await confirmBox(`Make ${p.name} an owner?`, 'Owners can invite and remove people, change the clinic and see all payments. They can also download a backup, and that file holds the records of every doctor.', 'Make owner')) await save({ role: r }, `${p.name} is now ${ROLE[r].toLowerCase()}`); } })),
      { name: 'Remove access', icon: 'x', danger: true, run: async () => { if (await confirmBox(`Remove access for ${p.name}?`, 'They are signed out at once and cannot sign in. What they wrote is kept. You can give access back later, or give their patients to a colleague.', 'Remove access')) await save({ active: false }, `${p.name} can no longer sign in`); } }]
      : [{ name: 'Give access back', icon: 'check', run: () => save({ active: true }, `${p.name} can sign in again`) }, p.doctor_id && S.boot.doctors.some(d => d.id !== p.doctor_id) && { name: 'Give their patients to a colleague', icon: 'people', run: async () => {
        const got = await formBox(html`<h2>Give the patients of ${p.name} to a colleague</h2><p>The colleague can then read everything ${p.name} wrote about them. This is noted in the activity list.</p><label>Colleague<select name="doctor_id">${S.boot.doctors.filter(d => d.id !== p.doctor_id).map(d => html`<option value="${d.id}">${d.name}</option>`)}</select></label><div class="row end"><button value="">Cancel</button><button value="ok" class="primary">Give the patients</button></div>`);
        if (got) { const r = await api('POST', `/doctors/${p.doctor_id}/handover`, got); toast(`${r.patients} ${r.patients === 1 ? 'patient' : 'patients'} given`); redraw(); } } }]); },
  stOlder: async () => { const more = await api('GET', '/log?before=' + log.at(-1).id); log = [...log, ...more]; $('.setbody').innerHTML = staffView(); if (!more.length) toast('That is everything.'); },
  signOut: async () => { if (S.rec) return toast('Finish the recording first.'); await acts.lockNow(); },
  passChange: async () => {
    const got = await formBox(html`<h2>Change password</h2><label>Current password<input type="password" name="current" required autocomplete="current-password"></label><label>New password<input type="password" name="password" required minlength="10" maxlength="200" autocomplete="new-password"></label><p class="fine">At least 10 characters. Every other computer where you are signed in is signed out.</p><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Save</button></div>`);
    if (got) { await api('PUT', '/me/password', got); toast('Password changed'); }
  },
  codesOn: async () => {
    const made = await api('POST', '/me/second');
    for (let typed = {}; ;) {
      const got = await formBox(html`<h2>Turn on sign-in codes</h2><ol class="how"><li>Install an authenticator app on your phone, such as Google Authenticator.</li><li>In the app, add an account and scan this picture.</li><li>Type the 6 digits the app shows.</li></ol><img class="qr" src="${made.qr}" alt="QR code for the authenticator app" width="190" height="190"><p class="fine">Cannot scan? Type this key in the app: <code>${made.secret.match(/.{4}/g).join(' ')}</code></p>
        ${codeBox()}<label>Your BolRx password<input type="password" name="password" required value="${typed.password}" autocomplete="current-password"></label><p class="fine">If you lose this phone, BolRx support has to help you to sign in.</p><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="primary">Turn on</button></div>`);
      if (!got) return;
      try { await api('PUT', '/me/second', { ...got, secret: made.secret }); S.boot.me.second = 1; toast('Sign-in codes are on'); return redraw(); } catch (e) { toast(e.message); typed = got; }
    }
  },
  codesOff: async () => {
    const got = await formBox(html`<h2>Turn off sign-in codes?</h2><p>Anyone who learns your password could then sign in.</p><label>Your BolRx password<input type="password" name="password" required autocomplete="current-password"></label><div class="row end"><button value="" formnovalidate>Cancel</button><button value="ok" class="danger">Turn off</button></div>`);
    if (got) { await api('POST', '/me/second/off', got); S.boot.me.second = 0; toast('Sign-in codes are off'); redraw(); }
  },
});
export const accountView = () => { const m = S.boot.me; return html`<section class="card"><h2>${m.name}</h2><p>${ROLE[m.role]} at ${m.clinic}. You sign in with <b>${m.login}</b>.</p><div class="row"><button data-act="passChange">${icon('lock')} Change password</button><button data-act="signOut">Sign out</button></div>
  <p class="fine">Sign out when you leave a shared computer. BolRx also signs you out after 12 hours without use.</p></section>
  <section class="card"><h2>Sign-in codes</h2><p>${m.second ? 'On. Signing in needs your password and a code from your phone.' : 'Off. Turn this on to ask for a code from your phone as well as your password. Then a stolen password is not enough to open your patients.'}</p><button class="${m.second ? '' : 'primary'}" data-act="${m.second ? 'codesOff' : 'codesOn'}">${icon('lock')} ${m.second ? 'Turn off' : 'Turn on'}</button></section>`; };
