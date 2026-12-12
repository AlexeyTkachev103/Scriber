// Recognition, layout scans, document batches, and cancellation.

import {activity, batchPrefix, newJob} from './activity.mjs';
import {json, request} from './api.mjs';
import {applyLayoutEstimate, paintFormat} from './format.mjs';
import {settingsOpen} from './navigation.mjs';
import {ocrPageFiles} from './pdf-import.mjs';
import {paint, paintControls} from './redraw.mjs';
import {canRun, engine, jobOptions, provider} from './settings.mjs';
import {queuedTranslations, readyTranslationFields, runTranslation, translationFields, translationIssue, translationKey, translationPages, translationProvider} from './translation.mjs';
import {$, confirmAction, hideProgress, info, log, pageCount, startProgress, status, updateProgress} from './ui.mjs';
import {activePages, groupedDocuments, markOcrPending, queuedOcr, selected, transcriptionQueue, workspaceState} from './workspace.mjs';

const replacingText = 'New OCR text replaces the existing text and edits on successful pages. Failed or cancelled pages keep their previous text.';

async function run(kind, queue, {batch = null, withTranslation = false} = {}) {
  if ((!batch && (!canRun() || activity.addingFiles)) || !queue.length || $('#confirm').open) return;
  const current = provider(), values = batch?.ocr ?? jobOptions(kind), scanning = kind === 'scan';
  if (!batch) {
    const replacing = !scanning && queue.some(page => page.state === 'done');
    if (replacing || current.remote) {
      const destination = engine() === 'custom' ? 'your custom OCR server' : current.label;
      const sharing = current.remote ? ` ${pageCount(queue.length)} will be sent as images to ${destination}. API usage may incur charges.` : '';
      const title = replacing ? 'Replace existing text?' : `Send these images to ${destination}?`;
      const detail = replacing ? replacingText + sharing :
        `${pageCount(queue.length)} will be sent to this API for OCR. Usage may incur charges.`;
      if (!await confirmAction(title, detail, current.remote ? 'Send and transcribe' : 'Transcribe')) return;
      if (!canRun() || activity.addingFiles || settingsOpen) return;
      if (current.remote) values.cloud_consent = true;
    }
    if (!scanning) markOcrPending(queue);
  }
  const files = !scanning && queue.some(page => page.pdfNeedsRender) ?
    ocrPageFiles(queue, (body, signal) => request('/api/pdf/import', 'POST', body, signal)) : null;
  const scanTask = scanning ? {...newJob(), page:null, estimates:new Map()} : null;
  activity.activeScan = scanTask;
  if (scanning) info($('#format-status'), 'Estimating page layout…');
  activity.busy = kind; if (!batch) { activity.stop = false; startProgress(queue.length); }
  let good = 0, retained = 0, ended = 0, mergeError = '', cancelled = false;
  const verb = scanning ? 'Scanning format' : withTranslation ? 'Step 1 of 2 · Transcribing' : 'Transcribing';
  for (const [index, page] of queue.entries()) {
    if (activity.stop) break;
    const task = scanTask ?? newJob(), signal = task.controller.signal;
    const previousState = page.state, previousScanState = page.scanState;
    if (scanTask) scanTask.page = page;
    else { activity.activeOcr = task; page.state = 'running'; page.scanState = ''; }
    status(`${batchPrefix(batch)}${verb} ${index + 1} of ${queue.length}: ${page.filename}`); paint();
    try {
      const form = new FormData();
      form.append('files', files ? await files.get(index, signal) : page.file);
      signal.throwIfAborted();
      for (const [key, value] of Object.entries(values)) form.append(key, value);
      if (!scanning && values.engine === 'ollama_local' && page.format?.counts) {
        const counts = Object.entries(page.format.counts).filter(([,n]) => n).map(([name,n]) => `${name}: ${n}`);
        if (counts.length) form.append('hint', 'Layout estimates (verify against photo): ' + counts.join(', '));
      }
      if (values.engine === 'local') {
        const {job_id: jobId} = await json('/api/ocr/jobs', 'POST', undefined, signal);
        task.jobId = jobId;
        form.append('job_id', jobId);
      }
      const data = await json(scanning ? '/api/scan' : '/api/ocr', 'POST', form, signal);
      signal.throwIfAborted();
      const item = data.pages?.[0];
      if (!item) throw new Error(data.errors?.[0]?.error || 'No result was returned for this page.');
      if (scanTask) scanTask.estimates.set(page, item.format);
      else {
        const text = (item.text ?? '').replace(/\r\n?/g, '\n');
        if (previousState === 'done' && page.text.trim() && !text.trim()) throw new Error('OCR returned no text.');
        if (page.text !== text) page.translationFailure = '';
        Object.assign(page, {state:'done', text, preview:item.preview ?? page.preview, sourceText:false,
          ocrPending:false, ocrFailed:false, structured:item.structured, joins:item.joins, scanState:''});
        if (item.note) log(`${page.filename}: ${item.note}`);
        if (typeof item.confidence === 'number' && item.confidence < 70) log(`${page.filename}: OCR confidence ${item.confidence}%.`);
      }
      good++;
    } catch (error) {
      const keep = !scanning && previousState === 'done';
      if (keep) retained++;
      if (!scanning) {
        page.state = keep || task.cancelled ? previousState : 'failed';
        if (keep) {
          page.scanState = previousScanState;
          if (!task.cancelled) page.ocrFailed = true;
        }
      }
      if (task.cancelled) {
        cancelled = true;
        await task.notice;
      } else log(`${page.filename}: ${error.message}${keep ? ' Previous text kept.' : ''}`);
    } finally {
      if (scanTask) { scanTask.jobId = ''; scanTask.page = null; }
      else activity.activeOcr = null;
    }
    if (cancelled) break;
    updateProgress(batch ? ++batch.done : ++ended); paint();
  }
  if (files) await files.close();
  if (scanTask && good && !cancelled) {
    info($('#format-status'), 'Combining page estimates…');
    try {
      const estimates = queue.map(page => scanTask.estimates.get(page) ?? page.format).filter(Boolean);
      const signal = scanTask.controller.signal;
      const data = await json('/api/preset', 'POST', {estimates}, signal);
      signal.throwIfAborted();
      applyLayoutEstimate(data.format);
    } catch (error) {
      if (scanTask.cancelled) cancelled = true;
      else { mergeError = error.message; log(`Could not combine page estimates: ${mergeError}`); }
    }
    if (!cancelled) for (const [page, format] of scanTask.estimates) {
      page.format = format; page.scanState = 'Format estimated';
    }
  }
  const complete = !cancelled && !activity.stop && good === queue.length;
  const prefix = cancelled ? 'Cancelled. ' : activity.stop ? 'Stopped. ' : '';
  const tail = cancelled && values.engine !== 'local' ? ' The engine may still finish the request.' : '';
  const summary = scanning && cancelled ? `Layout scan cancelled. No layout changes applied.${tail}` :
    `${prefix}${pageCount(good)} ${scanning ? 'scanned' : 'transcribed'}.` +
    (retained ? ` Previous text kept on ${pageCount(retained)}.` : '') + tail;
  if (!batch) { log(summary); status(summary); }
  const focusScan = scanning && (document.activeElement === $('#cancel-scan') ||
    (scanTask.returnFocus && document.activeElement === document.body));
  activity.activeScan = null;
  if (batch) activity.busy = 'batch';
  else { activity.busy = ''; activity.stop = false; hideProgress(); }
  paint();
  if (scanning) {
    if (cancelled) info($('#format-status'), summary);
    else if (good && !mergeError) {
      paintFormat(); info($('#format-status'), 'Layout estimate applied. Review the settings below.');
    } else { info($('#format-status'), 'No change to the layout preset.'); }
    if (focusScan && !$('#scan').disabled) $('#scan').focus({preventScroll:true});
  }
  return complete;
}

function cancelJob(task) {
  if (!task || task.cancelled) return;
  task.cancelled = true; activity.stop = true;
  if (activity.batchJob) {
    activity.batchJob.cancelled = true;
    activity.batchJob.mayContinue = task === activity.activeTranslation || activity.batchJob.ocr?.engine !== 'local';
  }
  if (task === activity.activeScan) {
    task.returnFocus = document.activeElement === $('#cancel-scan');
    info($('#format-status'), 'Cancelling layout scan…');
    status('Cancelling layout scan…');
  } else status('Cancelling this page…');
  paintControls();
  if (task.jobId) {
    const notice = new AbortController(), timer = setTimeout(() => notice.abort(), 2500);
    task.notice = request('/api/ocr/cancel', 'POST', {job_id:task.jobId}, notice.signal).catch(error => {
      log(`Could not notify Tesseract of the cancellation: ${error.message}`);
    }).finally(() => clearTimeout(timer));
  }
  task.controller.abort();
}

const documentCount = count => `${count} ${count === 1 ? 'document' : 'documents'}`;

async function runAllDocuments() {
  if ($('#run-documents').disabled || $('#confirm').open) return;
  const fields = readyTranslationFields();
  const key = fields ? translationKey(fields) : '';
  const fullRun = !queuedOcr(workspaceState.pages).length && !(fields && queuedTranslations(key, workspaceState.pages).length);
  const jobs = groupedDocuments().flatMap(([doc, items]) => {
    const ocr = fullRun ? items : queuedOcr(items), planned = new Set(ocr);
    const withText = fields ? queuedTranslations(key, items).filter(page => !planned.has(page)) : [];
    const translationSteps = fields ? ocr.length + withText.length : 0;
    return ocr.length || translationSteps ? [{doc, items, ocr, translationSteps}] : [];
  });
  if (!jobs.length) return;
  const ocrQueue = jobs.flatMap(job => job.ocr), ocrPages = ocrQueue.length;
  const replacing = ocrQueue.some(page => page.state === 'done');
  const translationPages = jobs.reduce((sum, job) => sum + job.translationSteps, 0);
  const batch = {ocr:ocrPages ? jobOptions('ocr') : null, index:0, size:jobs.length, done:0, cancelled:false};
  const sourceProvider = provider(), translator = translationProvider();
  let finished = 0, issues = 0, accounted = 0;
  activity.batchJob = batch; activity.busy = 'batch'; activity.stop = false; paint();
  try {
    if (ocrPages && sourceProvider.remote) {
      const target = batch.ocr.engine === 'custom' ? 'your custom OCR server' : sourceProvider.label;
      if (!await confirmAction(`Send page images to ${target}?`,
        `${pageCount(ocrPages)} in the queued documents will be sent as images for OCR. No PDFs will be sent. API usage may incur charges.` +
          (replacing ? ' ' + replacingText : ''),
        'Allow OCR')) { status('Batch not started.'); return; }
      batch.ocr.cloud_consent = true;
    } else if (replacing && !await confirmAction('Replace existing text?', replacingText, 'Transcribe all documents')) {
      status('Batch not started.'); return;
    }
    if (translationPages && translator.remote) {
      const target = fields.engine === 'custom' ? 'your custom translation server' : translator.label;
      if (!await confirmAction(`Send transcript text to ${target}?`,
        `Scriber will send only the text from up to ${pageCount(translationPages)} in the queued documents after OCR. No images or PDFs will be sent. API usage may incur charges.`,
        'Allow translation')) { status('Batch not started.'); return; }
      fields.cloud_consent = true;
    }
    markOcrPending(ocrQueue);
    startProgress(ocrPages + translationPages, fields ? ['step handled','steps handled'] : ['page handled','pages handled']);
    for (const [index, job] of jobs.entries()) {
      if (activity.stop) break;
      batch.index = index + 1; batch.current = job.doc;
      const recognized = !job.ocr.length || await run('ocr', job.ocr, {batch, withTranslation:!!fields});
      if (!activity.stop && recognized && fields) {
        const queue = queuedTranslations(key, job.items);
        if (queue.length) await runTranslation(queue, fields, key, batch);
      }
      const remaining = queuedOcr(job.items).length || (fields && queuedTranslations(key, job.items).length);
      if (!remaining) finished++;
      else if (!activity.stop) issues++;
      if (activity.stop) break;
      // A blank or failed page can leave a reserved translation step unused.
      accounted += job.ocr.length + job.translationSteps;
      batch.done = accounted; updateProgress(batch.done);
    }
    const prefix = batch.cancelled ? 'Batch cancelled. ' : activity.stop ? 'Batch stopped. ' : '';
    const attention = issues ? ` ${documentCount(issues)} ${issues === 1 ? 'needs' : 'need'} attention.` : '';
    const tail = batch.mayContinue ? ' The engine may still finish the active request.' : '';
    const summary = `${prefix}${finished} of ${documentCount(jobs.length)} finished.${attention}${tail}`;
    status(summary); log(summary);
  } catch (error) {
    log(`Document batch: ${error.message}`); status('Batch stopped. See Job details.');
  } finally { activity.batchJob = null; activity.busy = ''; activity.stop = false; hideProgress(); paint(); }
}

async function transcribeAndTranslate(transcribe = true) {
  const items = activePages(), fields = translationFields();
  if ($(transcribe ? '#transcribe' : '#translate-only').disabled || $('#confirm').open || translationIssue(fields)) return;
  if (transcribe && !await run('ocr', transcriptionQueue(items), {withTranslation:true})) return;
  if (activity.busy || settingsOpen || activity.addingFiles || items.some(page => page.state !== 'done')) return;
  const key = translationKey(fields), queue = queuedTranslations(key, items);
  if (!queue.length) {
    if (!translationPages(items).length) status('No text to translate.');
    return;
  }
  const provider = translationProvider();
  if (provider.remote) {
    const destination = fields.engine === 'custom' ? 'your custom translation server' : provider.label;
    if (!await confirmAction(`Send transcript text to ${destination}?`,
      `Scriber will send only the text from ${pageCount(queue.length)}, one page at a time. No images or PDFs will be sent. API usage may incur charges.`,
      'Send and translate')) {
      status('Translation not started. Transcripts are kept.'); return;
    }
    fields.cloud_consent = true;
  }
  await runTranslation(queue, fields, key);
}

export function bindJobs() {
  $('#transcribe').onclick = () => readyTranslationFields() ? transcribeAndTranslate() : run('ocr', transcriptionQueue());
  $('#translate-only').onclick = () => transcribeAndTranslate(false);
  $('#retry').onclick = () => selected() && run('ocr', [selected()]);
  $('#scan').onclick = () => {
    const focused = document.activeElement === $('#scan');
    run('scan', activePages());
    if (focused && activity.activeScan) $('#cancel-scan').focus({preventScroll:true});
  };
  $('#stop').onclick = () => {
    activity.stop = true; $('#stop').disabled = true;
    if (activity.pdfController) { activity.stopImports = true; activity.pdfController.abort(); }
    else status('Stopping after the current page. Completed pages are kept.');
  };
  $('#cancel-ocr').onclick = () => cancelJob(activity.activeOcr ?? activity.activeTranslation);
  $('#cancel-scan').onclick = () => cancelJob(activity.activeScan);
  $('#run-documents').onclick = runAllDocuments;
}
