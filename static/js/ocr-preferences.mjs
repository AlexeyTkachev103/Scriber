export const OCR_SETTINGS_KEY = 'scriber-ocr-settings-v1';
export const OCR_CHECKS = ['enhance', 'join-words', 'keep-breaks', 'flow-pages', 'no-meta', 'detect', 'retry-layout'];
export const OCR_SELECTS = ['profile', 'layout', 'passes'];
export const OCR_PROMPTS = ['plain', 'structured', 'scan'];

export function readOcrPreferences(storage) {
  const saved = storage.getItem(OCR_SETTINGS_KEY);
  if (saved === null) return {};
  try { return JSON.parse(saved); } catch { return {}; }
}

export function validateOcrPreferences(value, allowed) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  const result = {checks:{}, selects:{}, prompts:{}};
  if (allowed.engines.includes(value.engine)) result.engine = value.engine;
  if (Array.isArray(value.languages)) {
    const filtered = [...new Set(value.languages.filter(code => allowed.languages.includes(code)))];
    if (filtered.length || !value.languages.length) result.languages = filtered.includes('auto') ? ['auto'] : filtered;
  }
  if (Array.isArray(value.elements)) result.elements = value.elements.filter(code => allowed.elements.includes(code));
  for (const key of OCR_CHECKS) if (typeof value.checks?.[key] === 'boolean') result.checks[key] = value.checks[key];
  for (const key of OCR_SELECTS) if (allowed.selects[key].includes(value.selects?.[key])) result.selects[key] = value.selects[key];
  for (const key of OCR_PROMPTS) {
    const prompt = value.prompts?.[key];
    if (typeof prompt === 'string' && prompt.length <= 4000) result.prompts[key] = prompt;
  }
  const model = value.model;
  if (typeof model === 'string' && /^[a-z0-9][a-z0-9_.\-/]{0,180}(?::[a-z0-9][a-z0-9_.-]{0,100})?$/i.test(model) &&
      !/\s|(?:^|[:/.-])cloud(?:$|[:/.-])/i.test(model)) result.model = model;
  return result;
}
