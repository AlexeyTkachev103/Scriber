// Image uploads, PDF ranges, and bundled examples.

import {activity} from './activity.mjs';
import {options, json, request} from './api.mjs';
import {openSettings, settingsOpen} from './navigation.mjs';
import {importedPage, isPdf, pdfEvents, pdfRange} from './pdf-import.mjs';
import {rememberRecentFiles} from './recent-files.mjs';
import {recentState, updateRecents} from './recent.mjs';
import {paint, paintControls} from './redraw.mjs';
import {engine, languageCodes, provider} from './settings.mjs';
import {readyTranslationFields} from './translation.mjs';
import {$, element, hideProgress, info, log, pageCount, startProgress, status, updateProgress} from './ui.mjs';
import {buttonFor} from './workspace-view.mjs';
import {activeDocument, appendPage, newDocument, nextPageId, pageLimit, workspaceState} from './workspace.mjs';

const MAX_FILE = 20 * 1024 * 1024;

const EXAMPLE_FILES = ['structure-demo-en.png', 'structure-demo-en-2.png', 'structure-demo-en-3.png'];

const imageExtension = /\.(?:png|jpe?g|bmp|webp|tiff?|hei[cf])$/i;

const imageMime = /^image\/(?:png|jpeg|bmp|webp|tiff|hei[cf])$/i;

export const canLoadExample = () => !activity.busy && !activity.addingFiles && !activity.loadingExample && workspaceState.pages.length + EXAMPLE_FILES.length <= pageLimit();

function choosePdfRange(file, total, limit) {
  const dialog = $('#pdf-dialog'), first = $('#pdf-first'), last = $('#pdf-last'), hint = $('#pdf-range-hint');
  const totalLabel = `${pageCount(total)} in the PDF`;
  $('#pdf-document').textContent = `${file.name} · ${totalLabel}`;
  first.max = last.max = total;
  first.value = 1; last.value = Math.min(total, limit);
  $('#pdf-force').checked = false;
  function validate() {
    try {
      const range = pdfRange(first.valueAsNumber, last.valueAsNumber, total, limit);
      last.setCustomValidity('');
      const capacity = total > limit ? ` This workspace has room for ${pageCount(limit)}.` : '';
      info(hint, `${pageCount(range.last - range.first + 1)} selected.${capacity}`);
    } catch (error) { last.setCustomValidity(error.message); info(hint, error.message, true); }
  }
  first.oninput = last.oninput = validate;
  first.onkeydown = last.onkeydown = event => {
    if (event.key === 'Enter') { event.preventDefault(); $('#pdf-range-form').requestSubmit($('#pdf-import')); }
  };
  validate(); dialog.returnValue = 'cancel'; dialog.showModal();
  return new Promise(resolve => dialog.addEventListener('close', () => {
    const range = dialog.returnValue === 'import'
      ? {first:first.valueAsNumber, last:last.valueAsNumber, force:$('#pdf-force').checked} : null;
    resolve(range);
  }, {once:true}));
}

async function chooseBatchPdfs(files, capacity) {
  const ready = [], failed = new Map(), maxSize = options?.limits.pdf_bytes ?? 80 * 1024 * 1024;
  const dialog = $('#batch-pdf-dialog'), root = $('#batch-pdf-rows');
  activity.busy = 'pdf'; startProgress(files.length, ['PDF checked','PDFs checked']); paintControls();
  try {
    for (const [index, file] of files.entries()) {
      status(`Checking PDF ${index + 1} of ${files.length}: ${file.name}`);
      try {
        if (file.size > maxSize) throw new Error('PDFs must be at most 80 MB.');
        const body = new FormData(); body.append('file', file);
        const {pages:total} = await json('/api/pdf/info', 'POST', body);
        if (!Number.isInteger(total) || total < 1) throw new Error('No pages found in this PDF.');
        ready.push({file, total});
      } catch (error) { failed.set(file, error.message); log(`${file.name}: ${error.message}`); }
      updateProgress(index + 1);
    }
    hideProgress(); status('');
    const inputLabel = (label, input) => { const node = element('label', label); node.append(input); return node; };
    root.replaceChildren(...files.map(file => {
      const row = element('fieldset', undefined, 'batch-pdf-row');
      row.append(element('legend', file.name));
      if (failed.has(file)) { row.append(element('p', failed.get(file), 'hint')); return row; }
      const item = ready.find(candidate => candidate.file === file);
      const number = value => Object.assign(element('input'), {type:'number', value, min:1, max:item.total, step:1, required:true});
      const check = () => Object.assign(element('input'), {type:'checkbox'});
      const include = item.include = check(), force = item.force = check(), first = item.first = number(1), last = item.last = number(item.total);
      include.checked = true;
      include.setAttribute('aria-label', `Include ${file.name}`);
      const includeLabel = element('label', undefined, 'check'), forceLabel = element('label', undefined, 'check');
      includeLabel.append(include, document.createTextNode(`Include · ${pageCount(item.total)}`));
      forceLabel.append(force, document.createTextNode('Force OCR'));
      const range = element('div', undefined, 'form-grid');
      range.append(inputLabel('First page', first), inputLabel('Last page', last));
      row.append(includeLabel, range, forceLabel);
      return row;
    }));
    function validate() {
      const chosen = new Map(); let count = 0, invalid = false;
      for (const {file, total, include, first, last, force} of ready) {
        first.disabled = last.disabled = force.disabled = !include.checked;
        if (!include.checked) continue;
        try {
          const range = pdfRange(first.valueAsNumber, last.valueAsNumber, total, pageLimit());
          chosen.set(file, {...range, force:force.checked}); count += range.last - range.first + 1;
        } catch { invalid = true; }
      }
      const overflow = count > capacity;
      info($('#batch-pdf-capacity'), invalid ? 'Enter a valid range for each included PDF.' :
        `${pageCount(count)} selected · ${pageCount(capacity)} available for PDFs.${overflow ? ' Shorten the ranges or deselect a PDF.' : ''}`, invalid || overflow);
      $('#batch-pdf-import').disabled = invalid || overflow || !count;
      return chosen;
    }
    const form = $('#batch-pdf-form');
    form.oninput = validate;
    form.onkeydown = event => {
      if (event.key === 'Enter' && event.target.type === 'number') {
        event.preventDefault(); if (!$('#batch-pdf-import').disabled) form.requestSubmit($('#batch-pdf-import'));
      }
    };
    form.onsubmit = event => {
      if (event.submitter?.value !== 'cancel') {
        validate(); if ($('#batch-pdf-import').disabled) event.preventDefault();
      }
    };
    validate(); dialog.returnValue = 'cancel'; dialog.showModal();
    await new Promise(resolve => dialog.addEventListener('close', resolve, {once:true}));
    return dialog.returnValue === 'import' ? validate() : null;
  } finally { activity.busy = ''; hideProgress(); root.replaceChildren(); }
}

async function importPdf(file, limit, rangeChoice = null) {
  const maxSize = options?.limits.pdf_bytes ?? 80 * 1024 * 1024;
  if (file.size > maxSize) { log(`${file.name}: PDFs must be at most ${maxSize / (1024 * 1024)} MB.`); return; }
  const form = new FormData(), original = {file}, doc = newDocument(file.name, 'pdf');
  form.append('file', file);
  let added = 0, queued = 0;
  activity.busy = 'pdf'; activity.stop = false; status(`Reading ${file.name}…`); paintControls();
  try {
    const choice = rangeChoice ?? await choosePdfRange(file, (await json('/api/pdf/info', 'POST', form)).pages, limit);
    if (!choice) { status(''); return 0; }
    form.append('first', choice.first); form.append('last', choice.last); form.append('force_ocr', choice.force);
    activity.pdfController = new AbortController(); startProgress(choice.last - choice.first + 1); paintControls();
    status(`Importing PDF pages ${choice.first}–${choice.last}…`);
    const response = await request('/api/pdf/import', 'POST', form, activity.pdfController.signal);
    let next = choice.first, finished = false;
    for await (const event of pdfEvents(response)) {
      if (activity.stop) break;
      if (event.done === true) { finished = next === choice.last + 1; break; }
      if (event.page !== next || next > choice.last) throw new Error('The PDF import returned pages out of order.');
      next++;
      if (event.error) log(`${file.name}, page ${event.page}: ${event.error}`);
      else {
        const page = importedPage(nextPageId(), file.name, event);
        page.pdfOriginal = original;
        page.pdfNeedsRender = page.sourceText;
        appendPage(page, doc); added++; if (page.state === 'ready') queued++;
      }
      updateProgress(next - choice.first); paint();
    }
    if (!finished && !activity.stop) throw new Error('The PDF import ended before all selected pages were received.');
  } catch (error) {
    if (!activity.stop && error.name !== 'AbortError') log(`${file.name}: ${error.message}`);
  } finally {
    if (added || activity.stop) status(`${activity.stop ? 'Stopped. ' : ''}${pageCount(added)} imported.${queued ? ` ${pageCount(queued)} ready for OCR.` : ''}`);
    else status('');
    activity.busy = ''; activity.stop = false; activity.pdfController = null; hideProgress(); paint();
  }
  return added;
}

export async function addFiles(incoming, {remember = true} = {}) {
  if (activity.busy || activity.addingFiles || !incoming.length) return;
  const max = pageLimit(), files = Array.from(incoming).slice(0, max), opened = [];
  const pdfs = files.filter(isPdf), imageCount = files.filter(file => !isPdf(file) && file.size <= MAX_FILE).length;
  let imageDoc = activeDocument()?.kind === 'images' ? activeDocument() : null;
  activity.addingFiles = true; activity.stopImports = false; let images = 0, imported = 0;
  paintControls();
  try {
    if (files.length < incoming.length) log(`Select up to ${max} files at a time.`);
    const choices = pdfs.length > 1 ? await chooseBatchPdfs(pdfs, Math.max(0, max - workspaceState.pages.length - imageCount)) : null;
    if (pdfs.length > 1 && !choices) return;
    for (const file of files) {
      if (activity.stopImports) break;
      if (choices && isPdf(file) && !choices.has(file)) continue;
      if (workspaceState.pages.length >= max) { log(`Only ${max} pages fit in one workspace.`); break; }
      if (isPdf(file)) {
        if (await importPdf(file, max - workspaceState.pages.length, choices?.get(file))) { opened.push(file); imported++; }
        continue;
      }
      if (file.size > MAX_FILE) { log(`${file.name}: images must be at most 20 MB.`); continue; }
      imageDoc ??= newDocument(`Images · ${file.name}`, 'images');
      appendPage({id:nextPageId(), file, filename:file.name, state:'ready', text:''}, imageDoc); images++;
      if (imageExtension.test(file.name) || imageMime.test(file.type)) opened.push(file);
    }
    if (choices && !activity.stopImports && imported) status(`${imported} of ${choices.size} PDFs imported.${images ? ` ${pageCount(images)} added from images.` : ''}`);
    else if (images && !activity.stopImports) status(`${pageCount(images)} added.`);
  } finally {
    activity.addingFiles = false; activity.stopImports = false; paint();
    if (remember && opened.length && recentState.remember) updateRecents(() => rememberRecentFiles(opened));
  }
}

async function loadExample() {
  if (!canLoadExample()) return;
  activity.loadingExample = true; status('Loading the three English example pages…'); paintControls();
  try {
    const files = await Promise.all(EXAMPLE_FILES.map(async name => {
      const response = await request(`/static/examples/${name}`);
      return new File([await response.blob()], name, {type:'image/png'});
    }));
    const before = new Set(workspaceState.pages);
    await addFiles(files, {remember:false});
    const example = workspaceState.pages.find(page => !before.has(page));
    if (example) {
      const languageReady = languageCodes.includes('eng') || (engine() !== 'local' && languageCodes.includes('auto'));
      const action = readyTranslationFields() ? 'Transcribe and Translate' : 'Transcribe';
      const next = !provider() ? 'Choose an OCR engine to transcribe them.' : languageReady ?
        `Select ${action} when you’re ready.` : 'Select English under This scan before transcribing.';
      status(`Three English example pages added. ${next}`);
      if (!settingsOpen && example.document === activeDocument()) buttonFor(example.id)?.focus();
    } else status('');
  } catch (error) {
    status('Could not load the example. Try again or choose a file.');
    log(`English example: ${error.message}`);
  } finally { activity.loadingExample = false; paintControls(); }
}

export function bindImports() {
  $('#load-example').onclick = $('#add-example').onclick = loadExample;
  $('#add').onclick = () => $('#files').click();
  $('#choose').onclick = () => provider() ? $('#files').click() : openSettings();
  $('#choose-pdf').onclick = () => $('#pdf-file').click();
  for (const selector of ['#files', '#pdf-file']) $(selector).onchange = event => {
    addFiles(event.target.files); event.target.value = '';
  };
  for (const name of ['dragenter', 'dragover', 'dragleave', 'drop']) $('#drop').addEventListener(name, event => {
    if (!event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    if (name === 'dragleave' && $('#drop').contains(event.relatedTarget)) return;
    $('#drop').classList.toggle('drag', !activity.busy && (name === 'dragenter' || name === 'dragover'));
    if (name === 'drop' && !activity.loadingExample) addFiles(event.dataTransfer.files);
  });
}
