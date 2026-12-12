// Shared DOM, status, progress, and clipboard helpers.

export const $ = selector => document.querySelector(selector);

export const $$ = selector => [...document.querySelectorAll(selector)];

export function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function info(node, text, error = false) { node.textContent = text; node.classList.toggle('error', error); }

export function setupInfo(node, text, error = false) {
  node.classList.toggle('error', error);
  node.replaceChildren(...text.split(/`([^`]+)`/).map((part, index) =>
    index % 2 ? element('code', part) : document.createTextNode(part)));
}

export function status(text) { $('#status').textContent = text; }

let progressUnits = ['page','pages'];

export function startProgress(total, units = ['page','pages']) {
  progressUnits = units;
  $('#progress').max = Math.max(1, total);
  updateProgress(0);
  $('#progress-panel').hidden = false;
}

export function updateProgress(done) {
  const bar = $('#progress');
  bar.value = done;
  const percent = Math.floor(100 * bar.value / bar.max);
  $('#progress-count').textContent = `${bar.value} of ${bar.max} ${progressUnits[bar.max === 1 ? 0 : 1]} · ${percent}%`;
}

export function hideProgress() { $('#progress-panel').hidden = true; }

export function log(text) {
  const el = $('#log'); el.prepend(element('li', text));
  if (el.children.length > 100) el.lastElementChild.remove();
  $('#show-job-details').hidden = false;
}

export const pageCount = count => `${count} ${count === 1 ? 'page' : 'pages'}`;

export async function confirmAction(title, text, action) {
  const dialog = $('#confirm');
  $('#confirm-title').textContent = title; $('#confirm-text').textContent = text; $('#confirm-action').textContent = action;
  dialog.returnValue = 'cancel'; dialog.showModal();
  await new Promise(resolve => dialog.addEventListener('close', resolve, {once:true}));
  return dialog.returnValue === 'ok';
}

export function download(blob, filename) {
  const url = URL.createObjectURL(blob), anchor = element('a');
  anchor.href = url; anchor.download = filename; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export async function writeClipboard(text) {
  try { await navigator.clipboard.writeText(text); return true; }
  catch {
    const oldFocus = document.activeElement, field = element('textarea', undefined, 'sr-only');
    document.body.append(field); field.value = text; field.select();
    try { return document.execCommand('copy'); }
    catch { return false; }
    finally { field.remove(); oldFocus?.focus({preventScroll:true}); }
  }
}

export function jumpTo(id) {
  const target = document.getElementById(id);
  target.focus({preventScroll:true}); target.scrollIntoView({block:'start'});
}
