// Runs in the patient record page. Types the text where the cursor was last placed.
export function insertText(text) {
  let el = document.activeElement;
  while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
  if (!el || el.disabled || el.readOnly) return false;
  if (el.isContentEditable) { el.focus(); return document.execCommand('insertText', false, text); }
  const typed = el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && ['text', 'search'].includes(el.type));
  if (!typed) return false;
  const value = el instanceof HTMLInputElement ? text.replace(/\s*\n\s*/g, '; ') : text;
  const from = el.selectionStart ?? el.value.length, to = el.selectionEnd ?? from;
  const next = el.value.slice(0, from) + value + el.value.slice(to);
  // The built-in setter is used so that sites made with React and similar notice the change.
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, next);
  el.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  el.setSelectionRange(from + value.length, from + value.length);
  return true;
}
