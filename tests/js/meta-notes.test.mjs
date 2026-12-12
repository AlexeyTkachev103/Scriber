import test from 'node:test';
import assert from 'node:assert/strict';
import {hideMeta, withoutMeta} from '../../static/js/meta-notes.mjs';

test('recognized bracketed notes go away without gaps or stray spaces before punctuation', () => {
  const page = {text:'See [1].\n[UnReAdAbLe]\nRead [illegible]. [OCR note: corner cropped]\n\nТекст [неразборчиво] книги.',
    structured:false, id:'page1'};
  assert.deepEqual(withoutMeta(page), {...page, text:'See [1].\nRead.\n\nТекст книги.'});
  assert.ok(page.text.includes('[illegible]'));
  assert.equal(hideMeta('Wait [text cut off] near the gate.'), 'Wait near the gate.');
});

test('citations, formatting tags, original brackets, and literal code and math stay intact', () => {
  const original = '[caption] See [Figure A] and [12].\nSee [unreadable](guide.md) and `[illegible]` and \\[unreadable].\n```text\n[unreadable]\n```\n$$\n[unclear]\n$$';
  assert.equal(hideMeta(original), original);
  assert.equal(hideMeta('```text\nIncomplete fence\n[unreadable]\nText'), '```text\nIncomplete fence\nText');
});
