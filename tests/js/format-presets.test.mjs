import test from 'node:test';
import assert from 'node:assert/strict';
import {FORMAT_EXAMPLES, examplePreset} from '../../static/js/format-presets.mjs';

const defaults = {page:{columns:1,margins:'normal',column_gap:'medium'},
  styles:{body:{font_category:'sans'}, title:{align:'center'}, subtitle:{bold:true}}, base_size:11, source:'Default'};

test('built-in presets supply distinct styles without changing the defaults or each other', () => {
  const article = examplePreset(defaults, 'article');
  assert.deepEqual(article.page, {columns:2, margins:'narrow', column_gap:'large'});
  assert.equal(article.styles.body.align, 'justify');
  article.page.columns = 3;
  assert.equal(examplePreset(defaults, 'article').page.columns, 2);
  const book = examplePreset(defaults, 'book');
  assert.equal(book.styles.body.font_category, 'serif');
  assert.equal(defaults.styles.body.font_category, 'sans');
  assert.equal(defaults.source, 'Default');
  assert.equal(examplePreset(defaults, 'notes').page.margins, 'wide');
  assert.equal(new Set(FORMAT_EXAMPLES.map(example => example.id)).size, FORMAT_EXAMPLES.length);
  assert.equal(examplePreset(defaults, 'missing'), null);
});
