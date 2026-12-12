import test from 'node:test';
import assert from 'node:assert/strict';
import {movePage, removePage} from '../../static/js/workspace.mjs';
import { exportPayload, plainText, flowingText, serializePages, transcriptBlocks, updateJoins } from '../../static/js/transcript.mjs';

test('movePage reorders without changing originals and ignores boundaries', () => {
  const pages = [{id:'a'}, {id:'b'}, {id:'c'}];
  assert.deepEqual(movePage(pages, 'b', -1).map(p => p.id), ['b','a','c']);
  assert.deepEqual(movePage(pages, 'a', -1), pages);
  assert.deepEqual(pages.map(p => p.id), ['a','b','c']);
});
test('removePage removes only selected page', () => {
  assert.deepEqual(removePage([{id:'a'},{id:'b'}], 'a'), [{id:'b'}]);
});
test('exportPayload preserves corrected text and selected order', () => {
  const pages = [{id:'b',filename:'2.heic',text:'Исправлено',preview:'data:image/jpeg;base64,abc'}];
  assert.deepEqual(exportPayload(pages, ' Notes ', 'text'), {title:'Notes',mode:'text',pages});
  assert.throws(() => exportPayload([], '', 'text'), /Add/);
});
test('clean copy keeps meaningful content and only interprets markup for structured pages', () => {
  const text = '# Title\n\nFirst line\nmore text\n\n- list\n3. item\n\n| A | B |\n| --- | --- |\n| Привет | text |\n\n$$ a + b $$';
  assert.equal(plainText({text, structured:true}), 'Title\n\nFirst line more text\n\n• list\n3. item\n\nA\tB\nПривет\ttext\n\na + b');
  assert.match(plainText({text, structured:true}, true), /First line\nmore text/);
  assert.equal(plainText({text:'# literal\r\nline'}), '# literal line');
});
test('flow joins across source boundaries without changing paragraphs or mixing markup rules', () => {
  const pages = [
    {text:'# Notes\n\nOne paragraph.\n\nHello', structured:true},
    {text:'  '}, {text:'**Hello**', structured:true}, {text:'Hello **literal**'},
    {text:'| A | B |\n| --- | --- |\n| 1 | 2 |', structured:true},
  ];
  assert.equal(flowingText(pages), 'Notes\n\nOne paragraph.\n\nHello Hello Hello **literal**\n\nA\tB\n1\t2');
  assert.match(flowingText(pages, true), /Hello\nHello\nHello \*\*literal\*\*/);
  assert.equal(flowingText([{text:'**unfinished', structured:true}, {text:'still literal**', structured:true}]),
    '**unfinished still literal**');
  assert.equal(flowingText([{text:''}, {text:'   '}]), '');
});
test('preview blocks retain kinds, all table cells and literal formula text', () => {
  const text = '[header] Unit 2\n## Практика\n\n| Раздел | Часть |\n| --- | --- |\n| Вводная | |\n\n$$ x² + y² = r² $$';
  assert.deepEqual(transcriptBlocks({text, structured:true}), [
    {kind:'header', text:'Unit 2'}, {kind:'heading', level:2, text:'Практика'},
    {kind:'table', header:true, rows:[['Раздел', 'Часть'], ['Вводная', '']]},
    {kind:'formula', text:'x² + y² = r²'},
  ]);
  assert.deepEqual(transcriptBlocks({text}).map(block => block.kind), ['body', 'body', 'body']);
});
test('structured copy cleans emphasis, fences and multiline equations without losing literal text', () => {
  const page = {structured:true, text:'```markdown\n### Heading ###\n\n**bold** and _italic_; `**literal**`\n\n$$\nx^2 + y^2 = r^2\n$$\n```'};
  assert.deepEqual(transcriptBlocks(page).map(block => block.kind), ['heading', 'body', 'formula']);
  assert.equal(plainText(page), 'Heading\n\nbold and italic; **literal**\n\nx^2 + y^2 = r^2');
  assert.equal(plainText({text:'### Literal **stars** and _underscores_'}), '### Literal **stars** and _underscores_');
});
test('join checkpoints follow unrelated edits and are removed after the source word changes', () => {
  const before = '📚 подготовка и научнотехнический';
  const joins = [{offset:before.indexOf('готовка'), left:'под', right:'готовка', mark:'-'},
    {offset:before.indexOf('технический'), left:'научно', right:'технический', mark:'-'}];
  const shifted = updateJoins(joins, before, `Новая строка\n${before}`);
  assert.deepEqual(shifted.map(join => join.offset), joins.map(join => join.offset + 13));
  assert.deepEqual(updateJoins(joins, before, before.replace('научнотехнический', 'научно-технический')), [joins[0]]);
});
test('export serializes only transcribed pages and includes previews only when needed', () => {
  const pages = [{id:'a', state:'failed', text:'x'}, {id:'b', state:'done', text:'Привет', preview:'preview'}];
  assert.deepEqual(serializePages(pages, 'txt'), [{text:'Привет', structured:false}]);
  assert.deepEqual(serializePages(pages, 'searchable'), [{text:'Привет', structured:false, preview:'preview'}]);
});
