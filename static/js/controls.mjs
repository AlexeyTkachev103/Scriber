// Toolbar and availability of workspace actions.

import {activity} from './activity.mjs';
import {options} from './api.mjs';
import {preset} from './format.mjs';
import {canLoadExample} from './imports.mjs';
import {outputText} from './output-text.mjs';
import {paintRecentControls} from './recent.mjs';
import {canRun, engine, loadPending, ocrSetupIssue, paintEngineLabel, paintEngineTest, provider, scanEngine, testPending} from './settings.mjs';
import {paintTranslationControls, queuedTranslations, readyTranslationFields, translationKey} from './translation.mjs';
import {$} from './ui.mjs';
import {activePages, completed, documentOutput, groupedDocuments, ocrFailed, pageLimit, queuedOcr, selected, workspaceState} from './workspace.mjs';

export function paintControls() {
  const items = activePages(), hasPages = items.length > 0, page = selected(), running = !!activity.busy, results = completed(items);
  const groups = groupedDocuments(), multiple = groups.length > 1;
  $('#welcome').hidden = hasPages; $('#toolbar').hidden = !hasPages && !activity.pdfController;
  $('#workspace').hidden = !hasPages; $('#output').hidden = !hasPages;
  $('#scan-settings').hidden = $('#view-scan').hidden = !hasPages;
  $('#document-output').hidden = $('#view-output').hidden = !hasPages || !documentOutput();
  const languages = $('#language-choice'), slot = hasPages ? $('#scan-languages') : $('#settings-languages');
  if (languages.parentElement !== slot) slot.append(languages);
  $('#scan-language-summary').hidden = !hasPages;
  $('#settings-languages').hidden = hasPages;
  $('#count').textContent = `(${items.length})`;
  const pdfText = results.filter(item => item.sourceText).length;
  $('#ready-count').textContent = `${results.length - pdfText} of ${items.length} ${items.length === 1 ? 'page' : 'pages'} transcribed` +
    (pdfText ? ` · ${pdfText} with PDF text` : '');
  const ocrIssue = ocrSetupIssue(), showOcrIssue = !!ocrIssue && hasPages && !running && !activity.addingFiles && !testPending;
  const setupButton = $('#choose-scan-engine');
  setupButton.hidden = !showOcrIssue || !ocrIssue?.action;
  setupButton.textContent = ocrIssue?.action || 'Choose engine';
  const hint = $('#ocr-blocked');
  hint.hidden = !showOcrIssue;
  if (hint.textContent !== (ocrIssue?.message ?? '')) hint.textContent = ocrIssue?.message ?? '';
  const ocrReady = !ocrIssue && !running && !activity.addingFiles && !activity.loadingExample && !testPending;
  const fields = readyTranslationFields();
  $('#transcribe').hidden = !provider();
  $('#transcribe').disabled = !hasPages || !ocrReady;
  $('#transcribe').textContent = fields ? 'Transcribe and Translate' : multiple ? 'Transcribe this document' : 'Transcribe';
  paintTranslationControls(items, running);
  $('#transcribe').classList.toggle('quiet', multiple);
  const pending = multiple && queuedOcr(workspaceState.pages).length;
  const translationsOnly = fields && !pending && queuedTranslations(translationKey(fields), workspaceState.pages).length > 0;
  $('#run-documents').hidden = !multiple;
  $('#run-documents').textContent = fields ? 'Transcribe and Translate all documents' : 'Transcribe all documents';
  $('#run-documents').disabled = running || activity.addingFiles || activity.loadingExample || testPending || !options || (!translationsOnly && !ocrReady);
  $('#add').disabled = running || activity.addingFiles || activity.loadingExample || workspaceState.pages.length >= pageLimit();
  $('#load-example').disabled = $('#add-example').disabled = !canLoadExample();
  $('#choose').disabled = $('#choose-pdf').disabled = running || activity.loadingExample;
  $('#scan-controls').disabled = languages.disabled = !options || running || testPending;
  $('#format-controls').disabled = $('#passes').disabled = !preset || running || testPending;
  $('#output-type').disabled = running || activity.loadingExample;
  $('#open-settings').disabled = running || activity.loadingExample;
  $('#go-home').disabled = running || activity.addingFiles || activity.loadingExample || testPending;
  paintEngineLabel();
  $('#engine').disabled = !options || running || testPending;
  $('#save-ocr-settings').disabled = $('#save-scan-defaults').disabled = !options || running || testPending || loadPending;
  $('#load-models').disabled = running || loadPending || testPending;
  paintEngineTest();
  $('#open-export').disabled = running || !results.length;
  $('#copy-all').disabled = !results.some(item => outputText(item.text).trim());
  $('#copy-page').disabled = page?.state !== 'done' || !outputText(page.text).trim();
  $('#clear').disabled = $('#remove').disabled = running || activity.addingFiles || !hasPages;
  const index = items.indexOf(page);
  $('#up').disabled = running || activity.addingFiles || index < 1;
  $('#down').disabled = running || activity.addingFiles || index < 0 || index >= items.length - 1;
  $('#retry').hidden = !ocrFailed(page); $('#retry').disabled = !canRun() || activity.addingFiles;
  $('#stop').hidden = !['ocr', 'scan', 'translate'].includes(activity.busy) && !activity.pdfController;
  $('#stop').textContent = activity.pdfController ? 'Stop PDF import' : 'Stop after this page';
  $('#stop').disabled = activity.stop || (activity.busy === 'scan' && !activity.activeScan?.page);
  $('#cancel-ocr').hidden = !['ocr','translate'].includes(activity.busy);
  const cancellablePage = activity.activeOcr ?? activity.activeTranslation;
  $('#cancel-ocr').disabled = !cancellablePage || cancellablePage.cancelled;
  $('#cancel-scan').hidden = !activity.activeScan;
  $('#cancel-scan').disabled = !activity.activeScan || activity.activeScan.cancelled;
  paintRecentControls();
  $('#scan').disabled = !preset || !canRun() || !hasPages || !scanEngine();
  $('#scan-help').textContent = !scanEngine() ? 'Available with Tesseract or local Ollama.' :
    !hasPages ? 'Add pages to scan their layout.' : engine() === 'ollama_local' && !$('#model').value ?
      'Choose a local Ollama model in App settings first.' : '';
}
