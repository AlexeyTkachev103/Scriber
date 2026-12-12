// Parse and serialize editable transcripts for preview, copy, and export.
import MarkdownIt from '../vendor/markdown-it/markdown-it.mjs';

const inlineParser = MarkdownIt('zero').enable(['emphasis', 'backticks', 'escape']);

export function inlineRuns(text, structured) {
  if (!structured || !/[*_`\\]/.test(text)) return [{text}];
  const runs = [];
  let bold = 0, italic = 0;
  for (const token of inlineParser.parseInline(text, {})[0].children) {
    if (token.type.startsWith('strong_')) bold += token.nesting;
    else if (token.type.startsWith('em_')) italic += token.nesting;
    else if (token.content && ['text', 'code_inline'].includes(token.type)) {
      runs.push({text:token.content, bold:bold > 0, italic:italic > 0, code:token.type === 'code_inline'});
    } else if (['hardbreak', 'softbreak'].includes(token.type)) runs.push({text:'\n', bold:bold > 0, italic:italic > 0});
  }
  return runs;
}

export function exportPayload(pages, title, mode) {
  if (!pages.length) throw new Error('Add at least one page first.');
  return { title: title.trim() || 'Scriber document', mode, pages };
}

// Keep in sync with transcript.py's small block grammar. No HTML is interpreted.
export function transcriptBlocks(page, keepBreaks = false) {
  const blocks = [];
  let body = [], rows = [], header = false;
  function flush() {
    if (body.length) blocks.push({kind:'body', text:body.join(keepBreaks ? '\n' : ' ')});
    if (rows.length) blocks.push({kind:'table', rows, header});
    body = []; rows = []; header = false;
  }
  let lines = page.text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/);
  const closers = {'$$': [], '```': []}, seen = {'$$':0, '```':0};
  if (page.structured) {
    const first = lines.findIndex(line => line.trim());
    const last = lines.findLastIndex(line => line.trim());
    if (first < last && lines[last].trim() === '```') {
      const start = lines[first].trim(), inner = lines.slice(first + 1, last);
      if (/^```(?:markdown|md)$/i.test(start) || (start === '```' && inner.some(line => /^(?:#{1,6}[ \t]+.+|\$\$|\|)/.test(line.trim())))) {
        lines = inner;
      }
    }
    lines.forEach((line, i) => { if (Object.hasOwn(closers, line.trim())) closers[line.trim()].push(i); });
  }
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i], line = raw.trim();
    if (!line) { flush(); continue; }
    if (page.structured) {
      if (line === '$$' || /^```[\w+-]*$/.test(line)) {
        const fence = line === '$$' ? '$$' : '```', ends = closers[fence];
        while (ends[seen[fence]] <= i) seen[fence]++;
        const end = ends[seen[fence]];
        if (end !== undefined) {
          flush();
          const text = lines.slice(i + 1, end).join('\n');
          blocks.push(fence === '$$' ? {kind:'formula', text:text.trim()} : {kind:'code', text});
          i = end;
          continue;
        }
      }
      if (line.startsWith('|') && line.endsWith('|') && (line.match(/\|/g) || []).length >= 3) {
        if (body.length) flush();
        const row = line.slice(1, -1).split('|').map(cell => cell.trim());
        if (row.length > 12) { flush(); body.push(keepBreaks ? raw : line); }
        else if (row.every(cell => /^:?-{2,}:?$/.test(cell))) header ||= rows.length === 1 && row.length === rows[0].length;
        else rows.push(row);
        continue;
      }
      const list = /^(?:[-*•]|(\d{1,4})[.)]) +(.+)$/.exec(line);
      const heading = /^(#{1,6})[ \t]+(.+)$/.exec(line);
      const tag = /^\[(caption|footnote|header|footer)\] +(.+)$/i.exec(line);
      const formula = line.length > 4 && line.startsWith('$$') && line.endsWith('$$');
      let block;
      if (heading) block = {kind:heading[1] === '#' ? 'title' : 'heading',
        level:heading[1].length, text:heading[2].replace(/[ \t]+#+[ \t]*$/, '')};
      else if (list) block = {kind:'list', marker:list[1] ? `${list[1]}.` : '•', text:list[2]};
      else if (tag) block = {kind:tag[1].toLowerCase(), text:tag[2]};
      else if (line.startsWith('> ')) block = {kind:'quote', text:line.slice(2)};
      else if (formula) block = {kind:'formula', text:line.slice(2, -2).trim()};
      if (block) { flush(); blocks.push(block); continue; }
    }
    if (rows.length) flush();
    body.push(keepBreaks ? raw : line);
  }
  flush();
  return blocks;
}

export function* flowingBlocks(pages, keepBreaks = false) {
  const pending = [], separator = {text:keepBreaks ? '\n' : ' '};
  const joinBody = () => pending.length === 1 ? pending[0] : {kind:'body', runs:pending.flatMap(
    (block, i) => [...(i ? [separator] : []), ...inlineRuns(block.text, block.structured)])};
  for (const page of pages) {
    const blocks = transcriptBlocks(page, keepBreaks);
    for (const [index, block] of blocks.entries()) {
      if (pending.length && (index || block.kind !== 'body')) {
        yield joinBody(); pending.length = 0;
      }
      block.structured = page.structured;
      if (block.kind === 'body') pending.push(block);
      else yield block;
    }
  }
  if (pending.length) yield joinBody();
}

function plainBlocks(blocks) {
  const result = [];
  let previous;
  for (const {kind, text, rows, marker, structured, runs} of blocks) {
    const clean = value => inlineRuns(value, structured).map(run => run.text).join('');
    if (previous) result.push(kind === 'list' && previous === 'list' ? '\n' : '\n\n');
    const content = rows ? rows.map(row => row.map(clean).join('\t')).join('\n') :
      ['formula', 'code'].includes(kind) ? text : runs ? runs.map(run => run.text).join('') : clean(text);
    result.push(marker ? `${marker} ${content}` : content);
    previous = kind;
  }
  return result.join('');
}

export function plainText(page, keepBreaks = false) {
  return plainBlocks(transcriptBlocks(page, keepBreaks).map(block => ({...block, structured:page.structured})));
}

export function flowingText(pages, keepBreaks = false) {
  return plainBlocks(flowingBlocks(pages, keepBreaks));
}

export function updateJoins(joins, before, after) {
  if (!joins?.length || before === after) return joins;
  let first = 0, oldEnd = before.length, newEnd = after.length;
  while (first < oldEnd && first < newEnd && before[first] === after[first]) first++;
  while (oldEnd > first && newEnd > first && before[oldEnd - 1] === after[newEnd - 1]) { oldEnd--; newEnd--; }
  return joins.flatMap(join => {
    const {offset, left, right} = join;
    if (oldEnd <= offset - left.length) return [{...join, offset:offset + newEnd - oldEnd}];
    return first >= offset + right.length ? [join] : [];
  });
}

export function serializePages(pages, mode) {
  return pages.filter(page => page.state === 'done').map(page => ({
    text: page.text, structured: page.structured === true, ...(mode === 'searchable' ? {preview: page.preview} : {})
  }));
}
