// Copy text and download transcripts.

import {activity} from './activity.mjs';
import {options, request} from './api.mjs';
import {preset} from './format.mjs';
import {outputPage, outputText} from './output-text.mjs';
import {paintControls} from './redraw.mjs';
import {exportPayload, flowingText, plainText, serializePages} from './transcript.mjs';
import {hasCurrentTranslation, translationFields, translationKey, translationPages} from './translation.mjs';
import {$, download, info, log, pageCount, status, writeClipboard} from './ui.mjs';
import {activeDocument, activePages, completed, documentOutput, groupedDocuments, selected} from './workspace.mjs';

const fileType = () => documentOutput() ? $('#mode').value : 'txt';

async function copy(items, all = false) {
  const keepBreaks = $('#keep-breaks').checked, sources = items.map(outputPage);
  const text = all && $('#flow-pages').checked ? flowingText(sources, keepBreaks) :
    sources.map(page => plainText(page, keepBreaks)).filter(Boolean).join('\n\n');
  if (!text) return;
  if (!await writeClipboard(text)) {
    log('Clipboard unavailable. Use Download… to save a plain-text file instead.');
    $('#job-details').showModal(); return;
  }
  status(items.length === 1 ? 'Page text copied.' : 'All transcript text copied.');
}

function allTranslatedText() {
  const key = translationKey(translationFields());
  return translationPages().filter(page => hasCurrentTranslation(page, key))
    .map(page => outputText(page.translation.text).trim()).filter(Boolean).join('\n\n');
}

async function copyTranslation(text, all = false) {
  if (!text) return;
  if (await writeClipboard(text)) status(all ? 'Translations copied.' : 'Page translation copied.');
  else { log('Clipboard unavailable. Use Download translation TXT to save your translations.'); $('#job-details').showModal(); }
}

const documentTitle = fallback => groupedDocuments().length > 1 ? activeDocument().name.replace(/\.pdf$/i, '') : fallback;

const safeFilename = title => title.replace(/[<>:"/\\|?*\p{Cc}]/gu, '_').slice(0, 100);

function exportControls() {
  const mode = fileType(), searchable = mode === 'searchable', count = completed().length, limit = options?.limits.searchable ?? 20;
  $('#export-type-label').hidden = !documentOutput();
  $('#use-format-label').hidden = !['docx','text'].includes(mode);
  const disabled = searchable && count > limit;
  const hint = disabled ? `PDFs with photos are limited to ${limit} pages. Choose Text PDF, Word, or TXT.` :
    searchable ? 'Keeps page images with clean searchable text. Selections may not line up with the photo.' :
    mode === 'text' ? `${pageCount(count)}. Formats headings, tables, and supported formulas.` :
    mode === 'docx' ? `${pageCount(count)}. Keeps headings, tables, and supported equations editable.` :
    `Plain text (.txt) from ${pageCount(count)} in document order.`;
  const flow = $('#flow-pages').checked && !searchable ? ' Text flows across source pages.' : '';
  info($('#export-hint'), hint + flow, disabled);
  $('#download').disabled = disabled || activity.busy === 'export';
}

export function bindOutput() {
  $('#copy-page').onclick = () => selected() && copy([selected()]);
  $('#copy-all').onclick = () => copy(completed(), true);
  $('#copy-page-translation').onclick = () => copyTranslation(outputText(selected()?.translation?.text ?? ''));
  $('#copy-translations').onclick = () => copyTranslation(allTranslatedText(), true);
  $('#download-translation').onclick = () => {
    const text = allTranslatedText();
    if (!text) return;
    download(new Blob([text], {type:'text/plain;charset=utf-8'}), `${safeFilename(documentTitle('scriber'))}-translation-${$('#translation-target').value}.txt`);
    status('Translation download ready.');
  };
  $('#open-export').onclick = () => {
    $('#title').placeholder = documentTitle('Scriber transcript');
    exportControls(); $('#export-dialog').showModal();
  };
  $('#mode').onchange = exportControls;
  $('#export-form').onsubmit = async event => {
    event.preventDefault();
    if (activity.busy) return;
    activity.busy = 'export'; exportControls(); paintControls();
    const mode = fileType(), title = ($('#title').value.trim() || documentTitle('Scriber transcript')).slice(0, 300);
    const payload = {...exportPayload(serializePages(activePages().map(outputPage), mode), title, mode),
      keep_breaks:$('#keep-breaks').checked, flow_pages:mode !== 'searchable' && $('#flow-pages').checked};
    if (!$('#use-format-label').hidden && $('#use-format').checked) payload.format = preset;
    try {
      const response = await request('/api/export', 'POST', payload);
      const name = safeFilename(title);
      download(await response.blob(), `${name}.${({txt:'txt', docx:'docx'})[mode] || 'pdf'}`);
      $('#export-dialog').close(); status('Download ready.');
    } catch (error) { info($('#export-hint'), error.message, true); }
    finally { activity.busy = ''; paintControls(); $('#download').disabled = false; }
  };
}
