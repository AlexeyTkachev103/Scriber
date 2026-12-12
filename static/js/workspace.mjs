// Documents, page selection, and queue eligibility.

import {options} from './api.mjs';
import {$} from './ui.mjs';

export const workspaceState = {
  pages: [],
  activeId: null,
};

let documentSerial = 0, pageSerial = 0;

export const nextPageId = () => `p${++pageSerial}`;

export const selected = () => workspaceState.pages.find(page => page.id === workspaceState.activeId);

export const activeDocument = () => selected()?.document;

export const activePages = () => { const doc = activeDocument(); return doc ? workspaceState.pages.filter(page => page.document === doc) : []; };

export const completed = (items = activePages()) => items.filter(page => page.state === 'done');

export function groupedDocuments() {
  const groups = new Map();
  for (const page of workspaceState.pages) {
    if (!groups.has(page.document)) groups.set(page.document, []);
    groups.get(page.document).push(page);
  }
  return [...groups];
}

export const newDocument = (name, kind) => ({id:`d${++documentSerial}`, name, kind});

export const documentOutput = () => $('#output-document').checked;

export const translationMode = () => $('#output-translate').checked;

export const ocrFailed = page => page?.state === 'failed' || !!page?.ocrFailed;

export const queuedOcr = (items = activePages()) => items.filter(page => page.sourceText || page.ocrPending || ['ready','failed'].includes(page.state));

export function transcriptionQueue(items = activePages()) {
  const pending = queuedOcr(items);
  return pending.length ? pending : items;
}

export const markOcrPending = items => { for (const page of items) page.ocrPending = true; };

export const pageLimit = () => options?.limits.pages ?? 200;

export function appendPage(page, doc) {
  page.document = doc;
  const last = workspaceState.pages.findLastIndex(item => item.document === doc);
  if (last < 0) workspaceState.pages.push(page);
  else workspaceState.pages.splice(last + 1, 0, page);
  workspaceState.activeId ||= page.id;
}

export function resetTranslationLanguages() {
  $('#translation-source').value = 'auto'; $('#translation-target').value = '';
}

export function movePage(pages, id, delta) {
  const result = [...pages];
  const from = result.findIndex(page => page.id === id);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= result.length) return result;
  [result[from], result[to]] = [result[to], result[from]];
  return result;
}
export function removePage(pages, id) { return pages.filter(page => page.id !== id); }

export function selectPageId(page, previous) {
  if (previous) previous.selectedId = workspaceState.activeId;
  workspaceState.activeId = page?.id ?? null;
}

export function moveActivePage(delta) {
  const page = selected(), index = workspaceState.pages.indexOf(page);
  if (!page || workspaceState.pages[index + delta]?.document !== page.document) return false;
  workspaceState.pages = movePage(workspaceState.pages, page.id, delta);
  return true;
}

export function removeActivePage() {
  const items = activePages(), index = items.indexOf(selected());
  workspaceState.pages = removePage(workspaceState.pages, workspaceState.activeId);
  return items[index + 1] ?? items[index - 1] ?? workspaceState.pages[0];
}

export function resetWorkspace() {
  workspaceState.pages = [];
  workspaceState.activeId = null;
}
