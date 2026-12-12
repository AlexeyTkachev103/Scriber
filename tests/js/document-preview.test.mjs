import test from 'node:test';
import assert from 'node:assert/strict';
import {documentPreviewPage} from '../../static/js/document-preview.mjs';

const pages = [
  {id:'pending', state:'ready', text:'', filename:'pending.png'},
  {id:'first', state:'done', text:'First completed page', filename:'first.pdf'},
  {id:'second', state:'done', text:'## Second page', structured:true, filename:'second.pdf'},
];

test('document preview shows a labeled example until an editable transcript exists', () => {
  const preview = documentPreviewPage(pages.slice(0, 1), 'pending');
  assert.equal(preview.source, 'example');
  assert.match(preview.text, /Garden field notes/);
  assert.equal(documentPreviewPage([{state:'done', text:' '}]).source, 'example');
});

test('document preview uses the active finished page or falls back to the first ready transcript', () => {
  assert.equal(documentPreviewPage(pages, 'pending').filename, 'first.pdf');
  assert.deepEqual(documentPreviewPage(pages, 'second'), {source:'transcript', index:2, text:'## Second page',
    structured:true, filename:'second.pdf', truncated:false});
  const next = pages.map(page => page.id === 'second' ? {...page, text:'Edited text'} : page);
  assert.equal(documentPreviewPage(next, 'second').text, 'Edited text');
  assert.equal(pages[2].text, '## Second page');
});

test('long transcript previews take an excerpt without modifying the workspace text', () => {
  const page = {id:'long', state:'done', filename:'long.png', structured:true, text:'First paragraph.\nSecond paragraph that is very long.'};
  const preview = documentPreviewPage([page], 'long', 25);
  assert.equal(preview.text, 'First paragraph.');
  assert.equal(preview.truncated, true);
  assert.match(page.text, /Second paragraph/);
});

test('the flow preview starts in source order and caps the combined excerpt', () => {
  const preview = documentPreviewPage(pages, 'second', 25, true);
  assert.deepEqual(preview, {source:'flow', sections:[{text:'First completed page', structured:undefined},
    {text:'## Se', structured:true}], truncated:true});
  assert.equal(documentPreviewPage(pages.slice(0, 1), 'pending', 25, true).source, 'example');
});
