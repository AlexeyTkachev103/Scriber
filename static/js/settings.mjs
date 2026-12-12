// OCR engine, languages, and preference controls.

import {activity} from './activity.mjs';
import {options, json} from './api.mjs';
import {OCR_CHECKS, OCR_PROMPTS, OCR_SELECTS, OCR_SETTINGS_KEY, readOcrPreferences, validateOcrPreferences} from './ocr-preferences.mjs';
import {paintControls} from './redraw.mjs';
import {$, $$, confirmAction, element, info, setupInfo, status, writeClipboard} from './ui.mjs';
import {workspaceState} from './workspace.mjs';

export let loadPending = false;

export let testPending = false;

let ollamaModelPreference = '';

export let languageCodes = ['eng'];

let setupVersion = 0;

let tesseractReady = null;

let setupCommand = '';

const testResults = new Map();

const qualityHelp = {fast:'Start here for sharp, evenly lit print.',
  best:'Uses separate model files and takes longer. Try it on small or difficult print if Standard misses words.'};

const layoutHelp = {auto:'Let Tesseract find columns and sections on a full page.',
  block:'Treat the image as one block. Good for a cropped excerpt or a single uniform column.',
  sparse:'Look for text anywhere on the image. Good for labels and captions; reading order may vary.'};

function providerSetup(text, error = false) {
  const node = $('#provider-setup');
  setupInfo(node, text, error);
  const command = engine() === 'local' ? [...node.querySelectorAll('code')].map(code => code.textContent)
    .find(text => /^(?:sudo (?:apt|dnf) install|brew install) [a-z0-9][a-z0-9+._ -]*$/.test(text)) : '';
  if ((command || '') !== setupCommand) info($('#setup-copy-status'), '');
  setupCommand = command || '';
  $('#copy-setup-command').hidden = !setupCommand;
}

export const engine = () => $('#engine').value;

export const provider = () => options?.providers?.[engine()];

const apiEngine = () => !!provider() && !['local','ollama_local'].includes(engine());

export const scanEngine = () => ['local','ollama_local'].includes(engine());

const installedLanguages = () => options?.profiles?.[$('#profile').value] ?? [];

function languageIssue() {
  if (!languageCodes.length) return 'Choose at least one text language.';
  if (engine() === 'local' && languageCodes.includes('auto')) return 'Choose specific text languages for Tesseract.';
  if (engine() === 'ollama' && languageCodes.some(code => !['eng','rus'].includes(code))) {
    return 'Ollama Cloud in Scriber supports English, Russian, or both. Change the text languages or choose another engine.';
  }
  return '';
}

export function ocrSetupIssue() {
  const current = provider();
  const settings = message => ({message, action:'OCR setup', target:'engine'});
  if (!options) return {message:'OCR settings have not loaded. Reload Scriber if this message persists.'};
  if (!current) return {message:'Choose an OCR engine before transcribing.', action:'Choose engine', target:'engine'};
  const language = languageIssue();
  if (language) return {message:language, action:'Change text languages', target:'scan-languages-title'};
  if (engine() === 'local') {
    const missing = languageCodes.filter(code => !installedLanguages().includes(code));
    if (missing.length) {
      const names = missing.map(code => options.languages[code] ?? code).join(', ');
      return settings(`Tesseract needs language data for the selected profile: ${names}. See App settings.`);
    }
    if (tesseractReady === false) return settings('Tesseract is not ready. See App settings for setup instructions.');
  } else if (engine() === 'ollama_local') {
    if (loadPending) return {message:'Loading local Ollama models…'};
    if (!$('#model').value) return {message:'Choose an installed Ollama vision model in App settings.',
      action:'OCR setup', target:$('#model').disabled ? 'load-models' : 'model'};
  } else if (!current.configured) return settings(`${current.label} is not configured for OCR. See App settings.`);
  return null;
}

export function canRun() { return !activity.busy && !activity.loadingExample && !testPending && !ocrSetupIssue(); }

function languageChoices() {
  const entries = Object.entries(options.languages);
  return [['eng', options.languages.eng], ...entries.filter(([code]) => code !== 'eng'), ['auto', 'Automatic (AI)']];
}

function updateLanguages(codes) {
  languageCodes = codes;
  paintLanguages(); refreshSetup(); paintControls();
}

function paintLanguages() {
  if (!options) return;
  const choices = languageChoices(), group = $('#languages');
  if (!group.childElementCount) {
    for (const [code, name] of choices) {
      const label = element('label', undefined, 'check');
      const box = element('input'); box.type = 'checkbox'; box.value = code;
      box.onchange = () => {
        const additions = code === 'auto' ? ['auto'] : [...languageCodes.filter(item => item !== 'auto'), code];
        updateLanguages(box.checked ? additions : languageCodes.filter(item => item !== code));
      };
      label.append(box, document.createTextNode(name)); group.append(label);
    }
  }
  for (const box of group.querySelectorAll('input')) box.checked = languageCodes.includes(box.value);
  const labels = Object.fromEntries(choices);
  $('#language-summary').textContent = languageCodes.map(code => labels[code]).join(' + ') || 'None selected';
}

async function refreshSetup() {
  const serial = ++setupVersion, current = provider();
  const issue = languageIssue(); tesseractReady = null;
  if (!current) { providerSetup(''); return; }
  if (engine() !== 'local') {
    const guide = current.configured === false ? (current.setup || 'Test the engine for setup instructions.') :
      engine() === 'ollama_local' ? 'Start Ollama on the server, then load and choose an installed vision model.' :
        current.remote ? `Images go to ${engine() === 'custom' ? 'your configured server' : current.label}. API usage may incur charges.` :
          'Images go to your configured API on the Scriber server.';
    providerSetup([issue, guide].filter(Boolean).join(' '), !!issue || current.configured === false);
    return;
  }
  if (issue) { providerSetup(issue, true); return; }
  providerSetup('Checking the selected Tesseract language data…');
  try {
    const query = new URLSearchParams({language: languageCodes.join('+'), profile: $('#profile').value,
      detect: String($('#detect').checked)});
    const data = await json('/api/tesseract/setup?' + query);
    if (serial !== setupVersion) return;
    tesseractReady = data.ready;
    providerSetup(data.message, !data.ready);
  } catch (error) {
    if (serial !== setupVersion) return;
    providerSetup(`Could not check the local setup. ${error.message}`, true);
  }
  paintControls();
}

function engineUI() {
  const current = provider(), isLocalAi = engine() === 'ollama_local';
  const tesseract = engine() === 'local';
  $('#engine-check').hidden = !current;
  $('#recognition').hidden = !tesseract && !isLocalAi;
  $('#ollama-model-picker').hidden = !isLocalAi;
  $('#tesseract-settings').hidden = !tesseract;
  $('#local-ai-settings').hidden = !isLocalAi;
  $('#api-recognition').hidden = !apiEngine();
  for (const box of $$('#recognition-elements input')) box.disabled = !current || (tesseract && box.value !== 'headings');
  $('#elements-hint').textContent = !current ? 'Choose an OCR engine to mark document elements.' : tesseract ?
    'Tesseract can suggest headings. Use a vision engine for page headers, tables, formulas, and lists.' :
    'Choose what to mark in the transcript, then check it against the original in Preview.';
  $('#tesseract-advanced').hidden = !tesseract;
  $('#passes-label').hidden = !isLocalAi;
  $('#provider-model').textContent = current?.model ? `Vision model: ${current.model} (configured on server)` : '';
  $('#welcome-title').textContent = current ? 'Add pages to transcribe' : 'Choose OCR engine';
  $('#welcome-description').textContent = current ? 'Add photos or a PDF. Review each page, then copy the text.' :
    'Choose an engine for photos and scans, or import text from a PDF.';
  $('#choose').textContent = current ? 'Choose files' : 'Choose engine';
  $('#choose-pdf').hidden = !!current;
  $('#upload-formats').hidden = !current;
  if (!workspaceState.pages.length) status('');
  paintLanguages(); refreshSetup(); paintControls();
}

export function paintEngineLabel() {
  const chip = $('#active-engine'), current = provider();
  const model = engine() === 'ollama_local' ? $('#model').value : current?.configured ? current.model : '';
  const label = current ? [current.label, model].filter(Boolean).join(': ') : '';
  chip.hidden = !label;
  if (chip.textContent !== label) chip.textContent = label;
}

export function jobOptions(kind) {
  const values = {engine:engine(), enhance:$('#enhance').checked, language:languageCodes.join('+')};
  if (engine() === 'local') Object.assign(values, {profile:$('#profile').value,
    layout:$('#layout').value, detect:$('#detect').checked, retry_layout:$('#retry-layout').checked});
  const elements = kind === 'ocr' ? $$('#recognition-elements input:checked:not(:disabled)').map(box => box.value) : [];
  if (elements.length) values.elements = elements.join(',');
  if (kind === 'ocr' && $('#join-words').checked) values.join_words = true;
  if (engine() === 'ollama_local') {
    Object.assign(values, {model:$('#model').value, passes:$('#passes').value,
      prompt: $(`#prompt-${kind === 'scan' ? 'scan' : elements.length ? 'structured' : 'plain'}`).value});
  }
  return values;
}

async function loadModels() {
  loadPending = true; $('#load-models').disabled = true; paintControls();
  const select = $('#model'), prior = select.value || ollamaModelPreference;
  info($('#model-status'), 'Looking for local models…');
  try {
    const data = await json('/api/ollama/models', 'POST', {});
    select.replaceChildren(new Option('Choose a vision model', ''), ...data.models.map(model => new Option(model, model)));
    if (data.models.includes(prior)) select.value = prior;
    else if (!prior && data.models.includes(options.model)) select.value = options.model;
    else if (!prior && data.models.length === 1) select.value = data.models[0];
    select.disabled = !data.models.length;
    if (prior && !data.models.includes(prior)) info($('#model-status'), `Saved model ${prior} is not installed. Choose another vision model.`, true);
    else info($('#model-status'), data.models.length ? 'Select an installed model with vision support.' :
      'No local models found. Download a vision model in Ollama.');
  } catch (error) {
    info($('#model-status'), error.message, true);
    select.replaceChildren(new Option('Load models first', '')); select.disabled = true;
  } finally { loadPending = false; $('#load-models').disabled = false; paintControls(); }
}

function testOptions() {
  const {engine, model, language, profile, layout, detect, enhance, retry_layout} = jobOptions('ocr');
  return Object.fromEntries(Object.entries({engine, model, language, profile, layout, detect, enhance, retry_layout})
    .filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)]));
}

export function paintEngineTest() {
  const result = provider() ? testResults.get(JSON.stringify(testOptions())) : null;
  const state = result?.state ?? 'idle';
  const node = $('#test-state');
  node.dataset.state = state;
  info(node, {idle:'Not tested', pending:'Testing…', working:'Working', error:'Not working'}[state], state === 'error');
  const message = result?.message ?? '';
  const repeatsSetup = message.replace(/`([^`]+)`/g, '$1') === $('#provider-setup').textContent;
  setupInfo($('#test-message'), repeatsSetup ? '' : message, state === 'error');
  $('#test-engine').disabled = !provider() || !!activity.busy || testPending || loadPending;
}

async function testCurrentEngine() {
  const current = provider();
  if (!current || testPending || loadPending) return;
  const fields = testOptions(), key = JSON.stringify(fields), issue = languageIssue();
  if (issue) { testResults.set(key, {state:'error', message:issue}); paintEngineTest(); return; }
  if (fields.engine === 'ollama_local' && !fields.model) {
    testResults.set(key, {state:'error', message:'Load the list of local Ollama models and select a vision model first.'});
    paintEngineTest(); $('#load-models').focus(); return;
  }
  if (current.remote && current.configured && !await confirmAction(`Test ${current.label}?`,
    'Scriber will send one generated test image, not your documents. API usage may incur charges.', 'Run API test')) return;
  testResults.set(key, {state:'pending', message:''}); testPending = true; paintControls();
  try {
    const result = await json('/api/engine/test', 'POST', {...fields, test_consent: current.remote && current.configured});
    if (result.status !== 'working') throw new Error(result.error || 'The engine did not pass the test.');
    testResults.set(key, {state:'working', message:result.message});
  } catch (error) {
    testResults.set(key, {state:'error', message:error.message});
  } finally { testPending = false; paintControls(); }
}

const ocrSaveHint = $('#ocr-save-status').textContent;

const reportOcrSave = (message, error = false) => {
  for (const id of ['#ocr-save-status', '#scan-save-status']) info($(id), message, error);
};

function trySavedLocalModel() {
  if (engine() === 'ollama_local' && ollamaModelPreference && $('#model').disabled && !loadPending) loadModels();
}

function saveOcrSettings() {
  const preferences = {engine:engine(), model:$('#model').value || ollamaModelPreference, languages:languageCodes,
    elements:$$('#recognition-elements input:checked').map(box => box.value),
    checks:Object.fromEntries(OCR_CHECKS.map(key => [key, $(`#${key}`).checked])),
    selects:Object.fromEntries(OCR_SELECTS.map(key => [key, $(`#${key}`).value])),
    prompts:Object.fromEntries(OCR_PROMPTS.map(key => [key, $(`#prompt-${key}`).value]))};
  try {
    localStorage.setItem(OCR_SETTINGS_KEY, JSON.stringify(preferences));
    reportOcrSave(engine() ? 'OCR settings saved in this browser.' : 'OCR settings saved without a default engine.');
  } catch { reportOcrSave('Could not save OCR settings in this browser.', true); }
}

const ocrPreferenceControls = ['#model', '#languages input', '#recognition-elements input', ...OCR_CHECKS.map(id => `#${id}`),
  ...OCR_SELECTS.map(id => `#${id}`), ...OCR_PROMPTS.map(id => `#prompt-${id}`)].join(',');

function paintLayoutChoice() { $('#layout-help').textContent = layoutHelp[$('#layout').value]; }

function defaults() { for (const [key, prompt] of Object.entries(options.prompts)) $(`#prompt-${key}`).value = prompt; }

function restoreOcrSettings() {
  const choices = id => [...$(`#${id}`).options].map(option => option.value);
  const elements = $$('#recognition-elements input');
  let value;
  try { value = readOcrPreferences(localStorage); } catch { return; }
  const preferences = validateOcrPreferences(value, {
    engines:choices('engine').filter(id => !id || Object.hasOwn(options.providers, id)),
    languages:[...Object.keys(options.languages), 'auto'], elements:elements.map(box => box.value),
    selects:Object.fromEntries(OCR_SELECTS.map(id => [id, choices(id)])),
  });
  if (preferences.engine !== undefined) $('#engine').value = preferences.engine;
  if (preferences.languages) languageCodes = preferences.languages;
  for (const box of elements) box.checked = preferences.elements?.includes(box.value) ?? false;
  for (const [id, checked] of Object.entries(preferences.checks ?? {})) $(`#${id}`).checked = checked;
  for (const [id, choice] of Object.entries(preferences.selects ?? {})) $(`#${id}`).value = choice;
  for (const [id, prompt] of Object.entries(preferences.prompts ?? {})) $(`#prompt-${id}`).value = prompt;
  ollamaModelPreference = preferences.model ?? '';
}

export function initOcrSettings() {
  if (!options.script_detection) $('#detect-help').textContent = 'This optional setting needs OSD data. See App settings for setup.';
  if (!options.profiles.fast.length && options.profiles.best.length) $('#profile').value = 'best';
  defaults();
  restoreOcrSettings();
  $('#quality-help').textContent = qualityHelp[$('#profile').value];
  paintLayoutChoice();
  engineUI();
  trySavedLocalModel();
}

export function bindSettings() {
  $('#copy-setup-command').onclick = async () => {
    const command = setupCommand;
    if (!command) return;
    const copied = await writeClipboard(command);
    if (command === setupCommand) info($('#setup-copy-status'), copied ? 'Install command copied.' :
      'Clipboard unavailable. Select and copy the install command above.', !copied);
  };
  $('#load-models').onclick = loadModels;
  $('#test-engine').onclick = testCurrentEngine;
  $('#model').onchange = () => { ollamaModelPreference = $('#model').value; paintControls(); };
  $('#engine').onchange = () => { reportOcrSave(ocrSaveHint); engineUI(); trySavedLocalModel(); };
  $('#save-ocr-settings').onclick = $('#save-scan-defaults').onclick = saveOcrSettings;
  document.addEventListener('change', event => { if (event.target.matches?.(ocrPreferenceControls)) reportOcrSave(ocrSaveHint); });
  $('#profile').onchange = () => {
    $('#quality-help').textContent = qualityHelp[$('#profile').value];
    refreshSetup(); paintControls();
  };
  $('#layout').onchange = () => { paintLayoutChoice(); paintControls(); };
  $('#show-photo-text-examples').onclick = () => $('#photo-text-examples').showModal();
  $('#detect').onchange = () => { refreshSetup(); paintControls(); };
  for (const selector of ['#enhance', '#retry-layout']) $(selector).onchange = paintControls;
  $('#theme').onchange = () => {
    document.documentElement.dataset.theme = $('#theme').value;
    try { localStorage.setItem('scriber-theme', $('#theme').value); } catch {}
  };
  $('#reset-prompts').onclick = () => { defaults(); reportOcrSave(ocrSaveHint); };
  try {
    const theme = localStorage.getItem('scriber-theme');
    if (['light','dark','system'].includes(theme)) document.documentElement.dataset.theme = $('#theme').value = theme;
  } catch {}
}
