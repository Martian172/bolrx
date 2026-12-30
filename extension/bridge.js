// Runs only inside the BolRx window. Passes "put this in the page" requests to the extension.
if (location.port === '4800' && new URLSearchParams(location.search).has('panel')) {
  document.documentElement.dataset.bolrxPage = '1';
  dispatchEvent(new Event('bolrx-page'));
  addEventListener('message', async e => {
    if (e.source !== window || e.data?.from !== 'bolrx' || typeof e.data.insert !== 'string') return;
    let text;
    try { text = (await chrome.runtime.sendMessage({ insert: e.data.insert })).text; }
    catch { text = 'The extension was updated. Close this window and open it again.'; }
    postMessage({ to: 'bolrx', text }, location.origin);
  });
}
