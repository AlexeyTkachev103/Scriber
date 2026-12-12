const JPEG_PREFIX = 'data:image/jpeg;base64,';

export const isPdf = file => file.type === 'application/pdf' || /\.pdf$/i.test(file.name);

export function pdfRange(first, last, total, limit) {
  if (!Number.isInteger(first) || !Number.isInteger(last) || first < 1 || last < first || last > total) {
    throw new Error(`Choose a page range from 1 to ${total}.`);
  }
  if (last - first + 1 > limit) throw new Error(`Choose up to ${limit} more pages for this workspace.`);
  return {first, last};
}

function renderedImage(record) {
  if (!Number.isInteger(record.page) || record.page < 1 || typeof record.preview !== 'string' ||
      !record.preview.startsWith(JPEG_PREFIX)) throw new Error('Invalid PDF page response.');
  const bytes = Uint8Array.from(atob(record.preview.slice(JPEG_PREFIX.length)), char => char.charCodeAt(0));
  return new File([bytes], `pdf-page-${record.page}.jpg`, {type:'image/jpeg'});
}

export function importedPage(id, name, record) {
  if (record.text !== null && typeof record.text !== 'string') throw new Error('Invalid PDF page response.');
  const existingText = record.text !== null;
  return {id, filename:`${name} · page ${record.page}`, pdfPage:record.page, sourceText:existingText,
    file:renderedImage(record), state:existingText ? 'done' : 'ready', text:record.text ?? '',
    preview:existingText ? record.preview : ''};
}

export async function* pdfEvents(response) {
  const decoder = new TextDecoder(), reader = response.body.getReader();
  let pending = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      pending += decoder.decode(value, {stream:true});
      let start = 0, end;
      while ((end = pending.indexOf('\n', start)) !== -1) {
        if (end > start) yield JSON.parse(pending.slice(start, end));
        start = end + 1;
      }
      pending = pending.slice(start);
    }
    pending += decoder.decode();
    if (pending.trim()) throw new Error('The PDF import ended partway through a page.');
  } finally {
    try { await reader.cancel(); } catch { /* The request may already have stopped. */ }
    reader.releaseLock();
  }
}

// Read one OCR-size page at a time in workspace order. Keep at most one PDF stream open,
// and reuse it for adjacent pages from the same import even if they have been reordered.
export function ocrPageFiles(queue, open) {
  let batch;
  async function close() {
    const pending = batch;
    batch = null;
    pending?.controller.abort();
    try { await pending?.events?.return(); } catch { /* The stream may have been aborted. */ }
  }
  async function get(index, signal) {
    if (batch && index >= batch.end) await close();
    signal.throwIfAborted();
    const page = queue[index], original = page.pdfOriginal;
    if (!original || !page.pdfNeedsRender) return page.file;
    if (!batch) {
      let end = index + 1;
      while (queue[end]?.pdfOriginal === original) end++;
      const numbers = queue.slice(index, end).filter(item => item.pdfNeedsRender).map(item => item.pdfPage);
      batch = {end, numbers, remaining:numbers.length, controller:new AbortController()};
    }
    const current = batch;
    if (current.failure) throw current.failure;
    const abort = () => current.controller.abort();
    signal.addEventListener('abort', abort, {once:true});
    let event;
    try {
      if (!current.events) {
        const body = new FormData();
        body.append('file', original.file);
        body.append('page_numbers', current.numbers.join(','));
        body.append('force_ocr', 'true');
        current.events = pdfEvents(await open(body, current.controller.signal));
      }
      ({value:event} = await current.events.next());
      if (event?.page !== page.pdfPage) throw new Error('The PDF did not return this page for OCR.');
      if (--current.remaining === 0) {
        if ((await current.events.next()).value?.done !== true) throw new Error('The PDF render did not finish.');
        await close();
      }
    } catch (error) {
      current.failure = error;
      current.controller.abort();
      try { await current.events?.return(); } catch { /* The stream may have been aborted. */ }
      throw error;
    } finally { signal.removeEventListener('abort', abort); }
    if (event.error) throw new Error(event.error);
    if (event.text !== null) throw new Error('Expected an OCR-ready PDF image.');
    return renderedImage(event);
  }
  return {get, close};
}
