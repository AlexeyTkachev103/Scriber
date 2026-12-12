import {flowingBlocks, transcriptBlocks} from './transcript.mjs';
import {renderTranscriptBlock} from './transcript-preview.mjs';

// A reading proof shares the editor's block grammar, not Word/PDF pagination.
const EXCERPT_LIMIT = 5000;
const EXAMPLE_TEXT = `# Garden field notes

[caption] A practical guide to measuring planting beds

## Before you measure

Bring a tape measure, a pencil, and a small notebook. Measure the inside edge of each bed, not the outside of its frame. If a board bows outward, measure at the center as well as at both ends. Record the three readings before rounding anything.

## Measurements from the south beds

Start with the three beds nearest the gate. Use the same unit for every reading so the numbers can be compared later. Leave a note if a path curves or a plant blocks the tape. A sketch is often more useful than a second decimal place.

| Bed | Length (m) | Width (m) |
| --- | --- | --- |
| Basil | 3.2 | 1.2 |
| Lettuce | 2.8 | 1.1 |
| Peas | 3.5 | 1.4 |

## Before the next visit

1. Label each bed on the sketch.
2. Measure the gap between the beds.
3. Compare the measurements with last week.

Multiply the two side lengths to find the area of a rectangular bed. If L is the length and W is the width, use the relation below.

$$ A = L \\times W $$`;

// Keep the paper proportions and spacing scales aligned with layout.py.
const PAPER = {A4:[595.28, 841.89], Letter:[612, 792]};
const MARGINS = {narrow:36, normal:48, wide:72};
export const COLUMN_GAP_POINTS = {small:12, medium:24, large:36};
const SPACING = {none:0, small:.35, medium:.7, large:1.25};
const INDENT = {none:0, small:1, medium:2, large:3};
const FONTS = {sans:'system-ui, sans-serif', serif:'Georgia, serif', mono:'ui-monospace, monospace'};
const KINDS = {heading:'subtitle', header:'header_footer', footer:'header_footer', code:'body'};

function textExcerpt(text, limit) {
  if (text.length <= limit) return text;
  const lineEnd = text.lastIndexOf('\n', limit);
  return text.slice(0, lineEnd > limit / 2 ? lineEnd : limit);
}

export function documentPreviewPage(pages, activeId, limit = EXCERPT_LIMIT, flow = false) {
  const usable = page => page.state === 'done' && page.text.trim();
  if (flow) {
    const sections = [];
    let remaining = limit, truncated = false;
    for (const page of pages) {
      if (!usable(page)) continue;
      const text = textExcerpt(page.text, remaining);
      if (text) sections.push({text, structured:page.structured});
      if (text.length < page.text.length) { truncated = true; break; }
      remaining -= text.length;
    }
    if (sections.length) return {source:'flow', sections, truncated};
  }
  let index = pages.findIndex(page => page.id === activeId && usable(page));
  if (index < 0) index = pages.findIndex(usable);
  if (index < 0) return {source:'example', index, text:EXAMPLE_TEXT, structured:true, truncated:false};
  const {text, structured, filename} = pages[index];
  const excerpt = textExcerpt(text, limit);
  return {source:'transcript', index, text:excerpt, structured, filename, truncated:excerpt.length < text.length};
}

function styleBlock(block, item, preset) {
  const spec = preset.styles[KINDS[block.kind] ?? block.kind] ?? preset.styles.body;
  const size = preset.base_size * spec.size_ratio;
  Object.assign(item.style, {
    fontFamily:FONTS[block.kind === 'code' ? 'mono' : spec.font_category],
    fontSize:`calc(${size} * max(1.12px, var(--proof-unit)))`,
    fontWeight:spec.bold ? 'bold' : 'normal', fontStyle:spec.italic ? 'italic' : 'normal',
    textAlign:spec.align, lineHeight:String(1.15 * Number(spec.line_spacing === 'single' ? 1 : spec.line_spacing)),
    textIndent:['table','formula','code'].includes(block.kind) ? '' : `${INDENT[spec.first_line_indent]}em`,
    marginBlockStart:`${SPACING[spec.space_before]}em`, marginBlockEnd:`${SPACING[spec.space_after]}em`,
    textDecoration:spec.underline ? 'underline' : 'none',
    textTransform:spec.caps && block.kind !== 'formula' ? 'uppercase' : 'none',
  });
}

export function renderDocumentPreview(root, preset, page, keepBreaks) {
  const paper = document.createElement('article'), body = document.createElement('div'), columns = document.createElement('div');
  paper.className = 'output-paper'; body.className = 'output-paper-body'; columns.className = 'output-paper-columns';
  columns.dir = 'auto';
  const {page_size, orientation, margins, columns:count, column_gap} = preset.page;
  const [short, long] = PAPER[page_size];
  const [width, height] = orientation === 'landscape' ? [long, short] : [short, long];
  paper.style.setProperty('--proof-width', `${Math.min(720, width * 1.08)}px`);
  paper.style.setProperty('--proof-unit', `${100 / width}cqw`);
  body.style.setProperty('--proof-height', `${height / width * 100}cqw`);
  body.style.setProperty('--proof-margin', `${MARGINS[margins] / width * 100}cqw`);
  const gap = count > 1 ? COLUMN_GAP_POINTS[column_gap] : 0;
  body.style.setProperty('--proof-columns', count);
  body.style.setProperty('--proof-gap', `${gap / width * 100}cqw`);
  if (count > 1) {
    const ruler = document.createElement('div');
    ruler.className = 'output-column-ruler';
    ruler.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < count; i++) ruler.append(document.createElement('span'));
    body.append(ruler);
  }
  const pending = new Map();
  let observer;
  if ('IntersectionObserver' in window) {
    observer = new IntersectionObserver(entries => {
      for (const {target, isIntersecting} of entries) if (isIntersecting) {
        pending.get(target)?.(); pending.delete(target); observer.unobserve(target);
      }
    });
  }
  const deferMath = observer ? (target, draw) => pending.set(target, draw) : undefined;
  const blocks = page.sections ? flowingBlocks(page.sections, keepBreaks) : transcriptBlocks(page, keepBreaks);
  for (const block of blocks) {
    const item = renderTranscriptBlock(block, block.structured ?? page.structured, {deferMath, showFormulaLabel:false});
    item.classList.add('output-paper-block');
    styleBlock(block, item, preset);
    columns.append(item);
  }
  paper.append(body); body.append(columns);
  root.replaceChildren(paper);
  for (const target of pending.keys()) observer.observe(target);
  return () => { observer?.disconnect(); pending.clear(); };
}
