// Layout controls, presets, and live document preview.

import {activity} from './activity.mjs';
import {options, json} from './api.mjs';
import {COLUMN_GAP_POINTS, documentPreviewPage, renderDocumentPreview} from './document-preview.mjs';
import {FORMAT_EXAMPLES, examplePreset} from './format-presets.mjs';
import {outputPage} from './output-text.mjs';
import {$, $$, download, element, info, log} from './ui.mjs';
import {activeDocument, activePages, documentOutput, workspaceState} from './workspace.mjs';

export let preset;
let activeFormatExample = '';

let proofFrame = 0;

let proofKey = '';

let proofSource = '';

let releaseProof;

const fieldNames = {page_size:'Page size', orientation:'Orientation', margins:'Margins', columns:'Columns',
  column_gap:'Column gap', font_category:'Font family', align:'Alignment', line_spacing:'Line spacing',
  first_line_indent:'First-line indent', space_before:'Space before', space_after:'Space after',
  base_size:'Body size (pt)', size_ratio:'Size × body', bold:'Bold', italic:'Italic', underline:'Underline', caps:'All caps'};

const fieldValues = {sans: 'Sans serif', serif: 'Serif', mono: 'Monospace', none: 'None', small: 'Small',
  medium: 'Medium', large:'Large', normal:'Normal', narrow:'Narrow', wide:'Wide', portrait:'Portrait',
  landscape:'Landscape', left:'Left', right:'Right', center:'Center', justify:'Justified', single:'Single', double:'Double'};

export function initFormat() {
  preset = structuredClone(options.format);
}

export function switchDocumentFormat(previous, next) {
  if (!next || next === previous || !options || !documentOutput()) return;
  if (previous) previous.layout = {preset, activeFormatExample, useFormat:$('#use-format').checked};
  preset = next.layout?.preset ?? structuredClone(options.format);
  activeFormatExample = next.layout?.activeFormatExample ?? '';
  $('#use-format').checked = next.layout?.useFormat ?? false;
  info($('#format-status'), ''); info($('#format-examples-status'), '');
  markFormatExample(); paintFormat();
}

export function applyLayoutEstimate(format) {
  format.page.page_size = preset.page.page_size;
  format.base_size = preset.base_size;
  preset = format;
  $('#use-format').checked = true;
  clearFormatExample();
}

export function queueDocumentPreview() {
  const visible = () => workspaceState.pages.length && documentOutput();
  if (!preset || proofFrame || (!proofKey && !visible())) return;
  proofFrame = requestAnimationFrame(() => {
    proofFrame = 0;
    const stage = $('#document-preview'), label = $('#document-preview-source'), note = $('#document-preview-note');
    if (!visible()) {
      releaseProof?.(); releaseProof = undefined;
      proofKey = proofSource = '';
      stage.replaceChildren(); delete stage.dataset.source;
      label.textContent = '';
      return;
    }
    const items = activePages();
    const page = documentPreviewPage(items.map(outputPage), workspaceState.activeId, undefined, $('#flow-pages').checked), keepBreaks = $('#keep-breaks').checked;
    const key = JSON.stringify([page, keepBreaks, preset.page, preset.styles, preset.base_size]);
    if (key === proofKey) return;
    proofKey = key;
    const identity = page.source === 'transcript' ? items[page.index].id : `${activeDocument()?.id}:${page.source}`;
    const scroll = proofSource === identity ? stage.scrollTop : 0;
    proofSource = identity;
    const caption = page.source === 'flow' ? 'Combined transcript · Text flows across pages' :
      page.source === 'example' ? 'Sample text · No transcript yet' : `Page ${page.index + 1} · ${page.filename}`;
    if (label.textContent !== caption) label.textContent = caption;
    note.textContent = page.truncated ? `Shows the start of ${page.sections ? 'the combined transcript' : 'this page'}. Export includes the complete text.` :
      preset.page.columns > 1 ? 'The ruler marks the column gap and won’t appear in exports. Pagination may differ.' :
        'Scroll to see more. Export pagination may differ.';
    stage.dataset.source = page.source;
    releaseProof?.();
    releaseProof = renderDocumentPreview(stage, preset, page, keepBreaks);
    stage.scrollTop = scroll;
  });
}

function styleField(id, target, key, values, min, max, step) {
  const label = element('label', fieldNames[key]); label.htmlFor = id;
  const input = element(values ? 'select' : 'input'); input.id = id;
  if (values) input.replaceChildren(...values.map(value => new Option(fieldValues[value] ?? value, value)));
  else if (min !== undefined) Object.assign(input, {type:'number', min, max, step, required:true});
  else { input.type = 'checkbox'; label.className = 'check'; }
  const control = input.type === 'checkbox' ? label : element('div', undefined, 'select-control');
  if (input.type === 'checkbox') { input.checked = !!target[key]; label.prepend(input); }
  else { input.value = target[key]; control.append(label, input); }
  input.onchange = () => {
    if (!input.checkValidity()) { input.value = target[key]; return; }
    const value = input.type === 'checkbox' ? input.checked : typeof target[key] === 'number' ? Number(input.value) : input.value;
    if (value === target[key]) return;
    target[key] = value;
    if (activeFormatExample) {
      preset.source = `Based on ${preset.source}`;
      clearFormatExample('Preset adjusted. Save it to reuse your changes.');
      paintFormatSummary();
    }
    if (target === preset.page && (key === 'columns' || key === 'column_gap')) paintGapControl();
    $('#use-format').checked = true;
    queueDocumentPreview();
  };
  if (input.type === 'number') input.oninput = () => { if (input.checkValidity()) input.onchange(); };
  return control;
}

function paintStyle() {
  const kind = $('#style-kind').value, target = preset.styles[kind];
  const styleSelect = key => styleField(`style-${key}`, target, key, options.style_options[key]);
  $('#style-fields').replaceChildren(styleSelect('font_category'), styleField('size-ratio', target, 'size_ratio', null, .5, 3, .01),
    ...['align', 'line_spacing', 'first_line_indent', 'space_before', 'space_after'].map(styleSelect),
    ...options.toggles.map(key => styleField(`style-${key}`, target, key)));
  const confidence = preset.confidence[kind];
  $('#style-confidence')?.remove();
  if (confidence) $('#style-fields').before(Object.assign(element('p', `Scan confidence: ${confidence}`, 'hint'), {id:'style-confidence'}));
}

function paintGapControl() {
  const gap = $('#page-column_gap'), multi = preset.page.columns > 1;
  gap.disabled = !multi;
  $('#column-gap-help').textContent = multi ? `${COLUMN_GAP_POINTS[preset.page.column_gap]} pt between columns. See the preview ruler.` :
    'Available with two or three columns.';
}

function paintFormatSummary() {
  const counts = Object.entries(preset.counts).filter(([,count]) => count).map(([kind, count]) => `${options.kinds[kind] || 'Body lines'}: ${count}`);
  const tables = preset.tables.map(([rows,cols]) => `${rows} × ${cols}`).join(', ');
  $('#format-summary').textContent = [preset.source, preset.confidence.page ? `Layout confidence: ${preset.confidence.page}` : '',
    counts.join(', '), tables ? `Table dimensions (rows × columns): ${tables}` : ''].filter(Boolean).join(' · ');
}

export function paintFormat() {
  paintFormatSummary();
  const pageSelect = key => styleField(`page-${key}`, preset.page, key, options.page_options[key]);
  const gap = pageSelect('column_gap');
  gap.querySelector('select').setAttribute('aria-describedby', 'column-gap-help');
  gap.append(Object.assign(element('p', '', 'hint'), {id:'column-gap-help'}));
  $('#layout-fields').replaceChildren(...['page_size', 'orientation', 'margins', 'columns'].map(pageSelect),
    gap, styleField('base-size', preset, 'base_size', null, 6, 24, .1));
  paintGapControl();
  const select = $('#style-kind'), prior = select.value;
  select.replaceChildren(...Object.entries(options.kinds).map(([key, label]) => new Option(label, key)));
  select.value = options.kinds[prior] ? prior : 'body'; paintStyle();
  queueDocumentPreview();
}

function markFormatExample() {
  for (const button of $$('#format-examples button')) button.setAttribute('aria-pressed', String(button.dataset.format === activeFormatExample));
}

export function clearFormatExample(message = '') {
  activeFormatExample = ''; markFormatExample();
  info($('#format-examples-status'), message);
}

export function bindFormat() {
  for (const item of FORMAT_EXAMPLES) {
    const button = element('button', undefined, 'quiet format-example'), sketch = element('span', undefined, 'format-sketch');
    const copy = element('span', undefined, 'format-example-text'), detail = element('small', item.description);
    button.type = 'button'; button.dataset.format = sketch.dataset.format = item.id;
    detail.id = `format-${item.id}-help`;
    button.setAttribute('aria-label', item.name);
    button.setAttribute('aria-describedby', detail.id);
    button.setAttribute('aria-pressed', 'false');
    sketch.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < item.page.columns; i++) sketch.append(element('span'));
    copy.append(element('strong', item.name), detail);
    button.append(sketch, copy);
    button.onclick = () => {
      if (!options || activity.busy) return;
      preset = examplePreset(options.format, item.id);
      activeFormatExample = item.id;
      markFormatExample();
      $('#use-format').checked = true;
      paintFormat();
      info($('#format-status'), '');
      info($('#format-examples-status'), `${item.name} applied.`);
    };
    $('#format-examples').append(button);
  }
  $('#style-kind').onchange = paintStyle;
  $('#reset-format').onclick = () => {
    preset = structuredClone(options.format); $('#use-format').checked = false;
    clearFormatExample('Default layout restored.');
    paintFormat(); info($('#format-status'), '');
  };
  $('#save-format').onclick = () => download(new Blob([JSON.stringify(preset, null, 2)], {type:'application/json'}), 'scriber-format.json');
  $('#load-format').onclick = () => $('#preset-file').click();
  $('#preset-file').onchange = async event => {
    const [file] = event.target.files; event.target.value = '';
    if (!file) return;
    try {
      if (file.size > 200_000) throw new Error('Choose a JSON preset smaller than 200 KB.');
      let raw;
      try { raw = JSON.parse(await file.text()); } catch { throw new Error('This file is not valid JSON.'); }
      preset = (await json('/api/preset', 'POST', {format:raw})).format;
      clearFormatExample('Preset loaded.');
      $('#use-format').checked = true; paintFormat(); info($('#format-status'), '');
    } catch (error) {
      info($('#format-examples-status'), 'No change to the layout preset.');
      log(error.message); $('#job-details').showModal();
    }
  };
}
