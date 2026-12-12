// Document list, original image and editable transcript.

import {activity} from './activity.mjs';
import {options} from './api.mjs';
import {queueDocumentPreview, switchDocumentFormat} from './format.mjs';
import {outputPage, outputText} from './output-text.mjs';
import {paint, paintControls} from './redraw.mjs';
import {updateJoins} from './transcript.mjs';
import {renderTranscriptPreview} from './transcript-preview.mjs';
import {hasCurrentTranslation, queuedTranslations, readyTranslationFields, translationFields, translationKey} from './translation.mjs';
import {$, confirmAction, element, info, status} from './ui.mjs';
import {activeDocument, activePages, completed, groupedDocuments, moveActivePage, ocrFailed, pageLimit, queuedOcr, removeActivePage, resetTranslationLanguages, resetWorkspace, selected, selectPageId, translationMode, workspaceState} from './workspace.mjs';

let previewKey = '';

let previewData = '';

let previewUrl = '';

let editableId = null;

let previewOpen = false;

const nativePreview = /\.(?:png|jpe?g|bmp|webp)$/i;

const stateLabels = {ready: 'Ready to scan', running: 'Transcribing…', done: 'Transcribed', failed: 'Retry available'};

function selectPage(page, previous = activeDocument()) {
  selectPageId(page, previous);
  switchDocumentFormat(previous, page?.document);
}

export function paintDocuments() {
  const groups = groupedDocuments(), root = $('#documents'), current = activeDocument();
  $('#document-queue').hidden = groups.length < 2;
  if (groups.length < 2) { root.replaceChildren(); return; }
  $('#queue-capacity').textContent = `${workspaceState.pages.length} of ${pageLimit()} pages in this workspace`;
  const focusId = root.contains(document.activeElement) && document.activeElement.dataset.document;
  const top = root.scrollTop, fields = readyTranslationFields(), key = fields ? translationKey(fields) : '';
  root.replaceChildren(...groups.map(([doc, items]) => {
    const failed = items.some(ocrFailed), results = completed(items);
    const pdfText = results.filter(page => page.sourceText).length, count = results.length - pdfText;
    const untranslated = key ? queuedTranslations(key, items) : [];
    const working = activity.batchJob?.current === doc || (items.some(page => page.state === 'running') || items.includes(activity.activeTranslation?.page));
    const state = working ? (activity.busy === 'translate' ? 'Translating…' : 'Transcribing…') :
      failed || untranslated.some(page => page.translationFailure === key) ? 'Retry available' :
      queuedOcr(items).length ? 'Queued' : untranslated.length ? 'Ready to translate' : key ? 'Done' : 'Transcribed';
    const button = element('button', undefined, 'quiet document-item');
    button.dataset.document = doc.id; button.type = 'button';
    button.disabled = activity.busy === 'scan' || activity.busy === 'export' || activity.addingFiles;
    button.setAttribute('aria-current', doc === current ? 'true' : 'false');
    button.append(element('strong', doc.name), element('small', `${state} · ${count}/${items.length} transcribed` +
      (pdfText ? ` · ${pdfText} with PDF text` : '')));
    button.onclick = () => {
      selectPage(items.find(item => item.id === doc.selectedId) || items[0]);
      paint(); root.querySelector(`[data-document="${doc.id}"]`)?.focus({preventScroll:true});
    };
    return button;
  }));
  root.scrollTop = top;
  if (focusId) root.querySelector(`[data-document="${focusId}"]`)?.focus({preventScroll:true});
}

export function paintList() {
  const root = $('#pages'), focusId = root.contains(document.activeElement) && document.activeElement.dataset.page;
  const key = translationMode() ? translationKey(translationFields()) : '';
  const left = root.scrollLeft, top = root.scrollTop;
  root.replaceChildren(...activePages().map((page, index) => {
    const button = element('button', undefined, 'page-item');
    button.type = 'button'; button.dataset.page = page.id; button.title = page.filename;
    button.setAttribute('aria-current', page.id === workspaceState.activeId ? 'true' : 'false');
    const content = element('span');
    const translated = key && (activity.activeTranslation?.page === page ? 'Translating…' :
      hasCurrentTranslation(page, key) ? 'Translated' : page.translationFailure === key ? 'Retry translation' :
      page.translation ? 'Translation needs update' : '');
    const label = page.state === 'running' ? stateLabels.running : page.ocrFailed ? 'OCR retry available' : translated ||
      (activity.activeScan?.page === page ? 'Scanning format…' : activity.activeScan?.estimates.has(page) ? 'Format estimated' :
        page.scanState || (page.sourceText ? 'Selectable text' : stateLabels[page.state]));
    content.append(element('span', page.filename, 'page-file'), element('small', label, 'page-state'));
    button.append(element('span', String(index + 1).padStart(2, '0'), 'index'), content);
    button.onclick = () => { selectPage(page); paint(); buttonFor(page.id)?.focus({preventScroll:true}); };
    return button;
  }));
  root.scrollLeft = left; root.scrollTop = top;
  if (focusId) buttonFor(focusId)?.focus({preventScroll:true});
}

export function buttonFor(id) { return $('#pages').querySelector(`[data-page="${id}"]`); }

function imagePlaceholder(text, hidden = false) {
  $('#image').hidden = !hidden; $('#image-placeholder').hidden = hidden; $('#zoom').hidden = !hidden;
  $('#image-placeholder').textContent = text;
}

function setPageText(page, text) {
  page.joins = updateJoins(page.joins, page.text, text);
  page.text = text;
}

function paintTranscriptView(page) {
  const toggle = $('#toggle-preview'), root = $('#transcript-preview');
  toggle.hidden = page?.state !== 'done' || !page.text.trim();
  const open = previewOpen && !toggle.hidden;
  toggle.setAttribute('aria-pressed', String(open));
  $('#transcript').hidden = open;
  root.hidden = !open;
  if (!open) { root.replaceChildren(); return; }
  renderTranscriptPreview(root, outputPage(page), $('#keep-breaks').checked, join => {
    const {offset, left, right, mark} = join;
    if (activity.batchJob || activity.busy === 'translate' || selected() !== page || page.text.slice(offset - left.length, offset + right.length) !== left + right) return;
    setPageText(page, page.text.slice(0, offset) + mark + page.text.slice(offset));
    if (translationMode()) paintList();
    paintPage(); paintControls();
    (root.querySelector('.join-review button') || toggle).focus({preventScroll:true});
    status('Hyphen restored.');
  });
}

function paintPageTranslation(page) {
  const result = page?.translation;
  $('#translation-editor').hidden = !translationMode() || !result;
  if (!result) return;
  const current = hasCurrentTranslation(page, translationKey(translationFields()));
  const text = $('#translated-text'), language = options.translation_languages[result.target];
  $('#translation-page-title').textContent = `Translation: ${language}`;
  text.lang = result.target;
  if (text.value !== result.text) text.value = result.text;
  text.readOnly = !!activity.batchJob || activity.busy === 'translate';
  $('#copy-page-translation').disabled = !outputText(result.text).trim();
  $('#translation-page-note').hidden = current;
  info($('#translation-page-note'), current ? '' : 'The transcript or settings changed. Translate again to update this page.');
}

export function paintPage() {
  const page = selected();
  const input = $('#transcript');
  if (editableId !== page?.id || page?.state !== 'done' || page.text !== input.value) {
    input.value = page?.text ?? ''; editableId = page?.id;
  }
  input.readOnly = !!activity.batchJob || page?.state !== 'done' || activity.busy === 'translate';
  paintPageTranslation(page);
  const note = page?.state === 'done' ? [
    page.sourceText ? 'Scriber copied the PDF’s existing text without OCR. Choose Transcribe to read the page image with your OCR engine.' : '',
    !page.text.trim() ? 'You can type or paste text for this page.' : '',
    page.structured ? 'Check recognized fragments in Preview.' : '',
    page.joins?.length ? 'Check joined words in Preview.' : '',
  ].filter(Boolean).join(' ') : '';
  $('#page-note').hidden = !note; $('#page-note').textContent = note;
  if (!page) previewOpen = false;
  const root = $('#transcript-preview'), pageId = page?.id ?? '';
  if (root.dataset.page !== pageId) { root.dataset.page = pageId; root.replaceChildren(); }
  paintTranscriptView(page);
  queueDocumentPreview();
  const sourceLabel = page?.pdfPage ? 'Original PDF page' : 'Original photo';
  $('#source-title').textContent = $('#zoom-title').textContent = sourceLabel;
  const image = $('#image'), key = page?.id ?? '', data = page?.preview ?? '';
  if (key !== previewKey || data !== previewData) {
    previewKey = key; previewData = data;
    image.removeAttribute('src');
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = '';
    imagePlaceholder('Preview will appear after transcription.');
    if (page) {
      image.alt = `${sourceLabel}: ${page.filename}`;
      if (!page.preview && nativePreview.test(page.file.name)) previewUrl = URL.createObjectURL(page.file);
      if (page.preview || previewUrl) image.src = page.preview || previewUrl;
    }
  }
}

function move(delta) {
  if (moveActivePage(delta)) paint();
}

export function clearWorkspace() {
  resetWorkspace(); mobilePane('text'); resetTranslationLanguages();
  status('Workspace cleared.'); paint();
}

function mobilePane(pane) {
  $('#review').dataset.pane = pane;
  $('#show-source').setAttribute('aria-pressed', pane === 'source');
  $('#show-text').setAttribute('aria-pressed', pane === 'text');
}

export function bindWorkspace() {
  $('#image').onload = () => imagePlaceholder('', true);
  $('#image').onerror = () => imagePlaceholder('Preview will appear after transcription.');
  $('#zoom').onclick = () => {
    $('#zoom-image').src = $('#image').src;
    $('#zoom-dialog').showModal();
  };
  $('#zoom-dialog').onclose = () => $('#zoom-image').removeAttribute('src');
  $('#up').onclick = () => move(-1);
  $('#down').onclick = () => move(1);
  $('#remove').onclick = () => {
    const doc = activeDocument();
    selectPage(removeActivePage(), doc);
    if (!workspaceState.activeId) resetTranslationLanguages();
    paint(); if (!workspaceState.activeId) $('#choose').focus();
  };
  $('#clear').onclick = async () => {
    if (!await confirmAction('Clear the workspace?', 'All pages, transcripts, and translations in this tab will be removed.', 'Clear pages')) return;
    clearWorkspace(); $('#choose').focus();
  };
  $('#transcript').oninput = event => {
    const page = selected();
    if (page?.state === 'done' && !activity.batchJob && activity.busy !== 'translate') setPageText(page, event.target.value);
    if (translationMode()) { paintDocuments(); paintList(); }
    paintPage(); paintControls();
  };
  $('#toggle-preview').onclick = () => {
    previewOpen = !previewOpen;
    paintTranscriptView(selected());
  };
  $('#keep-breaks').onchange = () => { paintTranscriptView(selected()); queueDocumentPreview(); };
  $('#no-meta').onchange = () => { paintTranscriptView(selected()); paintPageTranslation(selected()); paintControls(); queueDocumentPreview(); };
  $('#flow-pages').onchange = queueDocumentPreview;
  $('#output-type').onchange = () => { paintControls(); queueDocumentPreview(); };
  $('#show-source').onclick = () => mobilePane('source');
  $('#show-text').onclick = () => mobilePane('text');
  $('#translated-text').oninput = event => {
    const result = selected()?.translation;
    if (!result || activity.batchJob || activity.busy === 'translate') return;
    result.text = event.target.value;
    paintPageTranslation(selected()); paintControls();
  };
}
