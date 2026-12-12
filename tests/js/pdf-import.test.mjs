import test from 'node:test';
import assert from 'node:assert/strict';
import {importedPage, isPdf, ocrPageFiles, pdfEvents, pdfRange} from '../../static/js/pdf-import.mjs';

test('PDF page ranges keep source page numbers and enforce workspace capacity', () => {
  assert.deepEqual(pdfRange(205, 215, 415, 11), {first:205, last:215});
  assert.throws(() => pdfRange(0, 3, 10, 5), /range from 1 to 10/);
  assert.throws(() => pdfRange(4, 2, 10, 5), /range/);
  assert.throws(() => pdfRange(4, 6, 10, 2), /up to 2 more pages/);
});

test('PDF file detection works for cases with or without a MIME type', () => {
  assert.equal(isPdf(new File([], 'BOOK.PDF')), true);
  assert.equal(isPdf(new File([], 'book', {type:'application/pdf'})), true);
  assert.equal(isPdf(new File([], 'photo.jpg', {type:'image/jpeg'})), false);
});

test('selectable text is ready to copy while a scanned PDF page remains queued', async () => {
  const preview = 'data:image/jpeg;base64,' + btoa('\xff\xd8JPEG');
  const selected = importedPage('p1', 'book.pdf', {page:12, text:'Original text', preview});
  const scanned = importedPage('p2', 'book.pdf', {page:13, text:null, preview});
  assert.equal(selected.filename, 'book.pdf · page 12');
  assert.equal(selected.state, 'done');
  assert.equal(selected.preview, preview);
  assert.equal(scanned.state, 'ready');
  assert.equal(scanned.preview, '');
  assert.equal(scanned.file.name, 'pdf-page-13.jpg');
  assert.deepEqual([...new Uint8Array(await scanned.file.arrayBuffer())].slice(0, 2), [255, 216]);
  assert.throws(() => importedPage('p3', 'book.pdf', {page:14, text:null, preview:'file:///tmp/other'}), /Invalid PDF page response/);
});

test('stream accepts records split across chunks and requires complete lines', async () => {
  const encoder = new TextEncoder();
  const response = new Response(new ReadableStream({start(controller) {
    for (const chunk of ['{"page":', '5,"text":"Привет"}\n{"pa', 'ge":6,"error":"Not readable"}\n{"done":true}\n']) {
      controller.enqueue(encoder.encode(chunk));
    }
    controller.close();
  }}));
  const frames = [];
  for await (const event of pdfEvents(response)) frames.push(event);
  assert.deepEqual(frames, [{page:5, text:'Привет'}, {page:6, error:'Not readable'}, {done:true}]);
  await assert.rejects(async () => {
    for await (const event of pdfEvents(new Response('{"pa'))) assert.fail(event);
  }, /ended partway/);
});

test('rerender streams only needed pages in order and leaves a previously rendered scan alone', async () => {
  const pdfOriginal = {file:new File([], 'book.pdf')}, file = new File([], 'already-rendered.jpg');
  const queue = [{pdfPage:9, pdfOriginal, pdfNeedsRender:true}, {pdfPage:8, pdfOriginal, file},
    {pdfPage:1, pdfOriginal, pdfNeedsRender:true}];
  const preview = 'data:image/jpeg;base64,' + btoa('\xff\xd8JPEG');
  const requests = [], files = ocrPageFiles(queue, async (body, signal) => {
    requests.push(signal);
    assert.equal(body.get('file').name, 'book.pdf');
    assert.equal(body.get('page_numbers'), '9,1');
    assert.equal(body.get('force_ocr'), 'true');
    return new Response([
      {page:9, error:'A page could not render.'}, {page:1, text:null, preview}, {done:true},
    ].map(event => JSON.stringify(event) + '\n').join(''));
  });
  const signal = new AbortController().signal;
  try {
    await assert.rejects(files.get(0, signal), /A page could not render/);
    assert.equal(await files.get(1, signal), file);
    assert.equal((await files.get(2, signal)).name, 'pdf-page-1.jpg');
    assert.equal(requests.length, 1);
    assert.equal(requests[0].aborted, true);
  } finally { await files.close(); }
});

test('cancelling an active PDF rerender aborts the stream before OCR', async () => {
  const page = {pdfPage:1, pdfOriginal:{file:new File([], 'book.pdf')}, pdfNeedsRender:true};
  const task = new AbortController();
  let renderSignal;
  const files = ocrPageFiles([page], (body, signal) => {
    renderSignal = signal;
    return new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason), {once:true}));
  });
  try {
    const pending = files.get(0, task.signal);
    task.abort();
    await assert.rejects(pending, {name:'AbortError'});
    assert.equal(renderSignal.aborted, true);
  } finally { await files.close(); }
});
