import {inlineRuns, transcriptBlocks} from './transcript.mjs';

const labels = {title:'Title', heading:'Heading', header:'Page header', footer:'Page footer', table:'Table', formula:'Formula'};
const MAX_MARKERS = 50;
const MAX_FORMULA_LENGTH = 2000;
let mathRenderer;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function renderFormula(text, {deferMath, showFormulaLabel = true}) {
  const figure = node('figure', undefined, 'preview-formula');
  const caption = node('figcaption', 'Formula');
  const content = node('div', undefined, 'formula-content');
  const source = node('code', text);
  content.dir = 'ltr';
  content.append(source);
  if (showFormulaLabel) figure.append(caption);
  figure.append(content);

  const showSource = () => {
    content.replaceChildren(source);
    caption.textContent = 'Formula · source text';
  };
  if (!text || text.length > MAX_FORMULA_LENGTH || /\[unreadable\]/i.test(text)) showSource();
  else {
    const typeset = () => {
      mathRenderer ??= import('../vendor/katex/katex.mjs');
      mathRenderer.then(({default: katex}) => {
        if (!content.isConnected) return;
        katex.render(text, content, {
          output:'mathml', displayMode:true, trust:false, strict:'error', maxExpand:100, maxSize:10,
        });
        if (content.scrollWidth > content.clientWidth) content.tabIndex = 0;
      }).catch(showSource);
    };
    if (deferMath) deferMath(content, typeset);
    else typeset();
  }
  return figure;
}

function appendInline(target, text, structured, runs = inlineRuns(text, structured)) {
  for (const run of runs) {
    let content = run.code ? node('code', run.text) : document.createTextNode(run.text);
    for (const [enabled, tag] of [[run.italic, 'em'], [run.bold, 'strong']]) {
      if (!enabled) continue;
      const wrapper = node(tag);
      wrapper.append(content);
      content = wrapper;
    }
    target.append(content);
  }
}

export function renderTranscriptBlock(block, structured, options = {}) {
  const {kind, text} = block;
  if (kind === 'table') {
    const wrapper = node('div', undefined, 'preview-table');
    const table = node('table');
    table.append(node('caption', 'Recognized table', 'sr-only'));
    const head = block.header && table.createTHead(), body = table.createTBody();
    block.rows.forEach((row, i) => {
      const header = i === 0 && head;
      const tr = (header || body).insertRow();
      for (const cell of row) {
        const value = node(header ? 'th' : 'td');
        appendInline(value, cell, structured);
        if (header) value.scope = 'col';
        tr.append(value);
      }
    });
    wrapper.tabIndex = 0;
    wrapper.append(table);
    return wrapper;
  }
  if (kind === 'formula') return renderFormula(text, options);
  if (kind === 'code') {
    const pre = node('pre', undefined, 'preview-code');
    pre.append(node('code', text));
    return pre;
  }
  const tag = block.level ? `h${Math.min(6, 2 + block.level)}` : kind === 'quote' ? 'blockquote' : 'p';
  const element = node(tag, block.marker ? `${block.marker} ` : undefined, `preview-${kind}`);
  appendInline(element, text, structured, block.runs);
  return element;
}

function checkpoint(label, item) {
  const button = node('button', label, 'quiet');
  button.type = 'button';
  button.onclick = () => { item.focus({preventScroll:true}); item.scrollIntoView({block:'nearest'}); };
  return button;
}

export function renderTranscriptPreview(root, page, keepBreaks, restoreJoin) {
  const sheet = node('article', undefined, 'preview-sheet');
  sheet.dir = 'auto';
  const markers = node('nav', undefined, 'preview-markers');
  markers.setAttribute('aria-label', 'Detected fragments');
  const buttons = node('div', undefined, 'row');
  markers.append(node('h3', 'Detected fragments'), buttons);
  const counts = {};
  let marked = 0;
  for (const block of transcriptBlocks(page, keepBreaks)) {
    const item = renderTranscriptBlock(block, page.structured), label = labels[block.kind];
    sheet.append(item);
    if (!label) continue;
    counts[label] = (counts[label] ?? 0) + 1;
    if (++marked > MAX_MARKERS) continue;
    item.classList.add('preview-fragment');
    if (block.kind !== 'table') item.tabIndex = -1;
    buttons.append(checkpoint(`${label} ${counts[label]}`, item));
  }
  if (marked > MAX_MARKERS) markers.append(node('p', `Showing checkpoints for the first ${MAX_MARKERS} fragments.`, 'hint'));
  if (!marked && page.structured) markers.append(node('p', 'No marked fragments on this page.', 'hint'));

  const scroll = node('div', undefined, 'preview-scroll');
  const offset = root.querySelector('.preview-scroll')?.scrollTop ?? 0;
  scroll.append(sheet);
  const review = node('section', undefined, 'join-review');
  review.setAttribute('aria-label', 'Joined words to check');
  if (page.joins?.length) {
    const count = page.joins.length;
    review.tabIndex = -1;
    buttons.append(checkpoint(`Joined words (${count})`, review));
    review.append(node('h3', `${count} ${count === 1 ? 'joined word' : 'joined words'} to check`),
      node('p', 'If the source uses a real hyphen, put it back without restoring the line break.', 'hint'));
    const items = node('ul');
    for (const join of page.joins.slice(0, MAX_MARKERS)) {
      const label = `${join.left}${join.mark}${join.right}`;
      const item = node('li'), restore = node('button', 'Keep hyphen', 'quiet');
      restore.type = 'button';
      restore.setAttribute('aria-label', `Keep hyphen in ${label}`);
      restore.onclick = () => restoreJoin(join);
      item.append(node('span', `Joined as ${join.left}${join.right}`, 'join-word'), restore);
      items.append(item);
    }
    review.append(items);
    if (count > MAX_MARKERS) review.append(node('p', `Showing the first ${MAX_MARKERS} joins. Check the rest in the transcript.`, 'hint'));
    scroll.append(review);
  }
  root.replaceChildren(...(page.structured || marked || page.joins?.length ? [markers] : []), scroll);
  scroll.scrollTop = offset;
}
