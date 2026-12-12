// Translation setup and per-page translation.

import {activity, batchPrefix, newJob} from './activity.mjs';
import {options, json} from './api.mjs';
import {outputText} from './output-text.mjs';
import {paint, paintControls} from './redraw.mjs';
import {testPending} from './settings.mjs';
import {$, hideProgress, info, log, pageCount, setupInfo, startProgress, status, updateProgress} from './ui.mjs';
import {completed, translationMode} from './workspace.mjs';

let translationModelsPending = false;

let translationLocalPreference = '';

const translationApiModels = new Map(), TRANSLATION_SETTINGS_KEY = 'scriber-translation-settings-v1';

const translationModelId = /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$/;

const translationEngine = () => $('#translation-engine').value;

export const translationProvider = () => options?.providers?.[translationEngine()];

export function translationFields() {
  const engine = translationEngine();
  const model = engine === 'ollama_local' ? $('#translation-local-model').value :
    $('#translation-api-model').value.trim() || translationProvider()?.model || '';
  return {engine, model, source:$('#translation-source').value, target:$('#translation-target').value};
}

export const translationKey = fields => JSON.stringify([fields.engine, fields.model, fields.source, fields.target]);

export const hasCurrentTranslation = (page, key) => page.translation?.key === key && page.translation.sourceText === page.text;

export const translationPages = items => completed(items).filter(page => page.text.trim());

export const queuedTranslations = (key, items) => translationPages(items).filter(page => !hasCurrentTranslation(page, key));

export function translationIssue(fields) {
  if (!translationProvider()?.configured) return 'Choose a configured translation provider in App settings.';
  if (fields.engine === 'ollama_local' && !fields.model) return 'Choose an installed translation model in App settings.';
  if (!translationModelId.test(fields.model)) return 'Enter a valid translation model ID in App settings.';
  if (!fields.target) return 'Choose a target language.';
  if (fields.source === fields.target) return 'Choose different source and target languages.';
  return '';
}

export function readyTranslationFields() {
  if (!translationMode()) return null;
  const fields = translationFields();
  return translationIssue(fields) ? null : fields;
}

export function paintTranslationControls(items, running) {
  const open = items.length > 0 && translationMode(), provider = translationProvider(), fields = translationFields();
  const local = fields.engine === 'ollama_local';
  $('#translation-engine-controls').disabled = !options || running;
  $('#translation-engine').disabled = translationModelsPending;
  $('#translation-local-picker').hidden = !local;
  $('#translation-api-picker').hidden = !provider || local;
  $('#translation-api-model').placeholder = provider?.model || '';
  $('#load-translation-models').disabled = translationModelsPending;
  $('#save-translation-settings').disabled = translationModelsPending ||
    (!local && !!fields.model && !translationModelId.test(fields.model));
  const invalidModel = !local && !!fields.model && !translationModelId.test(fields.model);
  setupInfo($('#translation-setup'), !provider ? '' : local ? 'The translation model does not need vision support.' :
    !provider.configured ? provider.setup : invalidModel ? 'Enter a valid translation model ID.' :
    'Leave the model ID blank to use the server default. Credentials stay on the server.',
    !!provider && (!provider.configured || invalidModel));
  $('#translation-workspace').hidden = $('#translation-output').hidden = !open;
  $('#translation-languages').disabled = !options || running || activity.addingFiles || activity.loadingExample;
  if (!open) return;
  const key = translationKey(fields), candidates = translationPages(items);
  const translated = candidates.filter(page => hasCurrentTranslation(page, key));
  const queue = candidates.filter(page => !hasCurrentTranslation(page, key));
  const issue = translationIssue(fields);
  $('#open-translation-settings').hidden = !issue.includes('App settings') || running;
  const modelLabel = provider?.configured && fields.model ? `${provider.label}: ${fields.model}.` : '';
  const canTranslateExisting = items.every(page => page.state === 'done') && queue.length > 0;
  info($('#translation-hint'), issue ? `${issue} You can still transcribe without translating.` : [modelLabel, canTranslateExisting ?
    'Translate pages uses the existing text without running OCR again.' :
    'Transcribe and Translate runs OCR first. Pages without text are skipped.'].filter(Boolean).join(' '));
  $('#translation-count').textContent = `${translated.length} of ${candidates.length} ${candidates.length === 1 ? 'page with text' : 'pages with text'} translated`;
  $('#copy-translations').disabled = $('#download-translation').disabled = !translated.some(page => outputText(page.translation.text).trim());
  $('#translate-only').hidden = !canTranslateExisting;
  $('#translate-only').disabled = !!issue || running || activity.addingFiles || activity.loadingExample || testPending;
  $('#translate-only').textContent = queue.some(page => page.translationFailure === key) ? 'Retry translation' : 'Translate pages';
}

export async function runTranslation(queue, fields, key, batch = null) {
  activity.busy = 'translate';
  if (!batch) { activity.stop = false; startProgress(queue.length); }
  let done = 0, failures = 0, cancelled = false;
  for (const [index, page] of queue.entries()) {
    if (activity.stop) break;
    const text = page.text, task = activity.activeTranslation = {...newJob(), page};
    status(`${batchPrefix(batch)}Step 2 of 2 · Translating ${index + 1} of ${queue.length}: ${page.filename}`);
    paint();
    try {
      const signal = task.controller.signal;
      const result = await json('/api/translate', 'POST', {...fields, text}, signal);
      signal.throwIfAborted();
      if (typeof result.text !== 'string' || !result.text.trim()) throw new Error('No translation was returned.');
      page.translation = {key, sourceText:text, target:fields.target, text:result.text.replace(/\r\n?/g, '\n')};
      page.translationFailure = '';
      done++;
    } catch (error) {
      if (task.cancelled) { cancelled = true; break; }
      page.translationFailure = key; failures++;
      log(`${page.filename}: Translation failed: ${error.message}`);
    } finally { activity.activeTranslation = null; }
    updateProgress(batch ? ++batch.done : index + 1);
  }
  const prefix = cancelled ? 'Translation cancelled. ' : activity.stop ? 'Translation stopped. ' : '';
  const tail = cancelled ? ' The engine may still finish the active request.' : '';
  const summary = `${prefix}${pageCount(done)} translated.${failures ? ` Retry ${pageCount(failures)}.` : ''}${tail}`;
  if (batch) activity.busy = 'batch';
  else { log(summary); status(summary); activity.busy = ''; activity.stop = false; hideProgress(); }
  paint();
}

async function loadTranslationModels() {
  if (translationModelsPending || activity.busy) return;
  translationModelsPending = true; paintControls();
  const select = $('#translation-local-model'), prior = select.value || translationLocalPreference;
  const feedback = $('#translation-model-status');
  info(feedback, 'Looking for local models…');
  try {
    const {models} = await json('/api/ollama/models', 'POST', {});
    select.replaceChildren(new Option('Choose a translation model', ''), ...models.map(model => new Option(model, model)));
    select.disabled = !models.length;
    if (models.includes(prior)) select.value = prior;
    else if (!prior && models.length === 1) select.value = models[0];
    info(feedback, prior && !models.includes(prior) ? 'Saved translation model is not installed. Choose another model.' :
      models.length ? '' : 'No local models found. Install a text-capable model in Ollama.');
  } catch (error) {
    select.replaceChildren(new Option('Load models first', '')); select.disabled = true;
    info(feedback, error.message, true);
  } finally { translationModelsPending = false; paint(); }
}

function changeTranslationProvider() {
  $('#translation-api-model').value = translationApiModels.get(translationEngine()) ?? '';
  info($('#translation-save-status'), '');
  if (translationEngine() === 'ollama_local' && translationLocalPreference && $('#translation-local-model').disabled) {
    loadTranslationModels();
  } else paint();
}

export function initTranslationSettings() {
  const select = $('#translation-engine');
  for (const engineOption of $('#engine').options) {
    if (engineOption.value && engineOption.value !== 'local' && Object.hasOwn(options.providers, engineOption.value)) {
      select.add(new Option(engineOption.text, engineOption.value));
    }
  }
  for (const [code, language] of Object.entries(options.translation_languages)) {
    $('#translation-source').add(new Option(language, code)); $('#translation-target').add(new Option(language, code));
  }
  let saved;
  try { saved = JSON.parse(localStorage.getItem(TRANSLATION_SETTINGS_KEY)); } catch {}
  if (!saved || typeof saved.engine !== 'string' || ![...select.options].some(option => option.value === saved.engine)) return;
  select.value = saved.engine;
  if (typeof saved.model === 'string' && translationModelId.test(saved.model)) {
    if (saved.engine === 'ollama_local') translationLocalPreference = saved.model;
    else translationApiModels.set(saved.engine, saved.model);
  }
  changeTranslationProvider();
}

export function bindTranslation() {
  $('#translation-source').onchange = $('#translation-target').onchange = paint;
  $('#translation-engine').onchange = changeTranslationProvider;
  $('#translation-local-model').onchange = () => {
    translationLocalPreference = $('#translation-local-model').value;
    info($('#translation-save-status'), ''); paint();
  };
  $('#translation-api-model').oninput = event => {
    translationApiModels.set(translationEngine(), event.target.value.trim());
    info($('#translation-save-status'), ''); paint();
  };
  $('#load-translation-models').onclick = loadTranslationModels;
  $('#save-translation-settings').onclick = () => {
    const engine = translationEngine(), model = engine === 'ollama_local' ? $('#translation-local-model').value :
      (translationApiModels.get(engine) ?? '');
    try {
      localStorage.setItem(TRANSLATION_SETTINGS_KEY, JSON.stringify({engine, model}));
      info($('#translation-save-status'), 'Translation settings saved in this browser.');
    } catch { info($('#translation-save-status'), 'Could not save translation settings in this browser.', true); }
  };
}
