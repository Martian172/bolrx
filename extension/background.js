import { insertText } from './insert.js';
const APP = 'http://localhost:4800/';

// Clicking the icon remembers the page and opens BolRx beside it.
chrome.action.onClicked.addListener(async tab => {
  const { panel } = await chrome.storage.session.get('panel');
  if (tab.url?.startsWith(APP)) return;
  await chrome.storage.session.set({ target: tab.id });
  if (panel && await chrome.windows.update(panel, { focused: true }).catch(() => null)) return;
  const win = await chrome.windows.create({ url: APP + '?panel=1', type: 'popup', width: 480, height: 820 });
  await chrome.storage.session.set({ panel: win.id });
});

async function insert(text) {
  const { target } = await chrome.storage.session.get('target');
  if (!target) return 'Click the BolRx icon on the page you want to fill first.';
  try {
    const done = await chrome.scripting.executeScript({ target: { tabId: target, allFrames: true }, func: insertText, args: [text] });
    return done.some(r => r.result) ? 'Put in the page' : 'Click inside a text box on that page, then try again.';
  } catch { return 'Go to that page, click the BolRx icon again, then try once more.'; }
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!sender.url?.startsWith(APP) || typeof msg.insert !== 'string') return;
  insert(msg.insert).then(text => reply({ text }));
  return true;
});
