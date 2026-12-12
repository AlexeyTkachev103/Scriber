import test from 'node:test';
import assert from 'node:assert/strict';
import {OCR_SETTINGS_KEY, readOcrPreferences, validateOcrPreferences} from '../../static/js/ocr-preferences.mjs';
import {recentSelection, reopenRecentFile} from '../../static/js/recent-files.mjs';

const allowed = {engines:['', 'local', 'ollama_local'], languages:['eng','rus','auto'], elements:['tables','headings'],
  selects:{profile:['fast', 'best'], layout:['auto', 'sparse'], passes:['1', '2']}};

test('preferences do not read settings from Scriba', () => {
  const storage = new Map([['scriba-ocr-settings-v1', '{"engine":"local"}']]);
  storage.getItem = key => storage.get(key) ?? null;
  assert.deepEqual(readOcrPreferences(storage), {});
  storage.set(OCR_SETTINGS_KEY, '{"engine":"","checks":{"join-words":true}}');
  assert.deepEqual(readOcrPreferences(storage), {engine:'', checks:{'join-words':true}});
  storage.set(OCR_SETTINGS_KEY, '{bad');
  assert.deepEqual(readOcrPreferences(storage), {});
});

test('invalid preferences cannot enable hidden features or overwrite valid defaults', () => {
  const prefs = validateOcrPreferences({
    engine:'ghost', languages:['rus', 'bogus', 'rus'], model:'gemma4:cloud', elements:['tables','unlisted'],
    selects:{profile:'best', layout:'bad'}, checks:{detect:false, 'retry-layout':'yes', hidden:true},
    prompts:{plain:'My prompt', scan:'x'.repeat(4001)}, cloud_consent:true,
  }, allowed);
  assert.deepEqual(prefs, {languages:['rus'], elements:['tables'], selects:{profile:'best'},
    checks:{detect:false}, prompts:{plain:'My prompt'}});
  assert.deepEqual(validateOcrPreferences({languages:[]}, allowed).languages, []);
  assert.deepEqual(validateOcrPreferences({languages:['rus','auto']}, allowed).languages, ['auto']);
});

test('recent files stay newest first, deduplicate reopens and are capped by count and bytes', async () => {
  const batch = Array.from({length:6}, (_, i) => new File([`file ${i}`], `file${i}.png`, {type:'image/png', lastModified:i}));
  const first = recentSelection([], batch, 10);
  assert.deepEqual(first.map(file => file.name), ['file5.png','file4.png','file3.png','file2.png','file1.png']);
  const reopened = reopenRecentFile(first.at(-1));
  const next = recentSelection(first, [reopened], 90);
  assert.equal(next.length, 5);
  assert.equal(next[0].name, 'file1.png');
  assert.equal(next[0].type, 'image/png');
  assert.equal(await reopenRecentFile(next[0]).text(), 'file 1');
  const large = size => ({name:`${size}.pdf`, size:size*1024**2, type:'application/pdf', lastModified:1});
  assert.deepEqual(recentSelection([], [large(30),large(80)], 100).map(file => file.name), ['80.pdf']);
});
