# Scriber API and tests

`GET /api/options` returns installed languages by profile, `providers` (labels, configuration status, remote/local flag, and model IDs where set), and format, prompt, and workspace defaults. It never returns keys or URLs. `GET /api/health` retains the legacy Tesseract and Ollama Cloud status and language choices.

`GET /api/tesseract/setup` accepts `language`, `profile`, and `detect`, and returns `{ "ready": …, "message": "…" }` for that selection. It only reports setup instructions for the Scriber host. It does not install or download anything.

On all `POST` requests include **`X-Scriber: 1`**. The old `X-Scriba: 1` header is still accepted if the new header is absent. Missing/wrong headers return 403. No permissive CORS headers are sent. Server errors use `{ "error": "…" }`.

## OCR and format scans

`POST /api/ocr` and `POST /api/scan` use `multipart/form-data`:

- `files` (or `files[]`): repeated image upload. JPEG, PNG, HEIF, WebP, BMP and TIFF are accepted. Transparency goes onto a white background.
- `engine`: `local` (legacy API default, Tesseract), `ollama_local`, `ollama` (Ollama Cloud), `openai`, `anthropic`, `openrouter`, or `custom`. New browser profiles start with no engine selected.
- `language`: on Tesseract, one or more installed codes separated by `+`, e.g. `eng+fra` (`eng` if omitted). Ollama Cloud accepts `eng` (default), `rus`, or both. Local Ollama and other API engines use `auto` if omitted, or accept one or more known codes as hints. The UI starts with English selected.
- `enhance=true|false` adjusts only OCR input, never the preview. Legacy requests default to `true` for Tesseract and local Ollama, `false` for API engines. The browser sends the user’s selection explicitly.
- Tesseract options: `profile=fast|best`, `layout=auto|block|sparse` (full page, one continuous block, or scattered text), `detect=true` (optional script estimate), and `retry_layout=false` to turn off the default low-confidence alternate pass.
- OCR-only `join_words=true` joins likely hyphenated word wraps in prose. A page with uncertain joins includes `joins: [{offset, left, right, mark}]`, where `offset` is a UTF-16 insertion index into the returned `text` and `mark` is the removed hyphen. The browser uses these records for review, not export.
- OCR-only `elements` is a comma-separated subset of `headings,tables,formulas,lists`. Tesseract supports `headings` as a geometry-based suggestion. Vision engines get prompt instructions for the chosen elements and may still misread or miss them. Formats support `#` through `######` headings, inline bold/italic and backticks, bulleted or numbered lists, pipe-delimited table rows, `>` quotes, `$$` formula blocks, and `[caption]`, `[footnote]`, `[header]` and `[footer]` prefixes. Only structured pages interpret these conventions. The OCR response retains the original editable markup; Preview typesets formula blocks in the browser.
- Local Ollama options: `model` (installed vision model), `prompt` (optional, at most 4000 characters), `passes=1|2` for layout scans. Legacy `structured=true` remains supported without `elements`.
- API engines require server-side configuration. A remote provider also requires `cloud_consent=true` on each OCR request. A custom provider on loopback does not need remote consent. Rejected configuration or consent requests do not decode the images. Browser fields cannot override API hosts, keys, or model IDs.

`/api/ocr` success is `{ "pages": [{ "id", "filename", "text", "preview", "structured" }], "errors": [{ "filename", "error" }] }`. Tesseract pages also report `confidence` and `note`. Successful pages keep request order; errors are per-file, and do not discard results. `preview` is an inline JPEG data URL. `/api/scan` returns page-specific `format` objects, a merged `format`, and per-file errors. Format scans only support Tesseract and local Ollama.

For cancellable Tesseract work, reserve a short-lived `{ "job_id": "…" }` with `POST /api/ocr/jobs` and include it as `job_id` in one Tesseract `/api/ocr` or `/api/scan` request. `POST /api/ocr/cancel` with `{ "job_id": "…" }` signals the running page (204); a cancelled request returns 409. Hold the job ID privately; it can only be claimed once. Clients that omit it keep the original synchronous API behavior. The supplied server configuration runs a single worker with multiple threads for cancellation.

`POST /api/engine/test` takes JSON with `engine`, optional string recognition settings (such as `language`, `profile`, or local Ollama `model`), and `test_consent: true` for remote inference. It tests a server-generated image; it does not use any browser-supplied image. A pass returns `{ "status": "working", "message": "…" }`; a failure returns a 4xx or 5xx with `{ "status": "not_working", "error": "…" }`.

`POST /api/ollama/models` with `{}` lists installed local models. Supplying `{ "model": "name:tag" }` checks the model metadata without inference. `POST /api/preset` with `{ "format": { "page": {}, "styles": {} } }` validates or normalizes a preset; `{ "estimates": […] }` merges page estimates. Use `/api/options` for allowed style and layout controls.

## Translate a transcript page

`POST /api/translate` takes JSON with `engine`, `source`, `target`, and `text`, plus an optional `model` and `cloud_consent`. Translation engines are `ollama_local`, `ollama`, `openai`, `anthropic`, `openrouter`, and `custom`. Local Ollama requires an installed, non-cloud text-capable model ID. API engines use the server-configured endpoint and key. For translation only, clients may choose a model ID; omitting it uses the provider’s configured default. Use `translation_languages` from `/api/options` for language codes (for example `en` or `es`); `source` also accepts `auto`.

Remote translation requires JSON `cloud_consent: true`, separate from OCR consent. The body accepts one nonempty transcript page (up to 200,000 characters and a 3 MiB JSON body), with no files, links to fetch, endpoint overrides, or credentials. Success returns `{ "text": "…" }`. The browser does not call translation until all pages are transcribed, then sends one text request at a time in workspace order. Stopping waits for the current page; cancelling stops browser waiting but does not guarantee that the provider stopped inference or billing.

## Import PDFs

Both endpoints take one PDF in the multipart `file` field and require `X-Scriber: 1`. They use local PDFium only and do not call OCR providers.

- `POST /api/pdf/info` returns `{ "pages": 123 }`, the page count of an unencrypted PDF.
- `POST /api/pdf/import` accepts optional `first` and `last` (inclusive, one-based page numbers; default: whole document) or `page_numbers` (comma-separated, distinct one-based pages returned in the supplied order). `force_ocr=true` skips existing text and returns OCR-size images; the workspace uses this to re-render PDF pages at OCR quality when the user chooses **Transcribe**, even if PDF text was already extracted. It streams `application/x-ndjson`: `{ "page": 12, "text": "…", "preview": "data:image/jpeg;base64,…" }`. A `null` text value indicates a rendered page to send to `/api/ocr` as a JPEG when the user requests OCR. Render failures are `{ "page": 12, "error": "…" }`; other pages can still be imported. The last line is `{ "done": true }`.

PDF file limit: 80 MiB (100 MiB request envelope). Up to 200 pages per range. Rendered longest edge: 1600 px for selectable-text previews, up to 3200 px for OCR images. Encrypted files are not accepted. The upload is not retained between the inspection and import requests; the browser sends it again when the range is confirmed.

## Export

`POST /api/export` uses JSON. The `pages` array is authoritative for order; supply `{ "text": "…", "structured": false }` for each page. Optional: `title`, `keep_breaks`, `flow_pages`, and `format` (page/style settings for **text PDF** or **Word**). `mode` selects the output:

- `txt`: UTF-8, with form-feed separators between pages by default. Structured pages produce clean text with tabs between table cells.
- `docx`: Word document with native headings, emphasis, lists, and tables. Supported formulas are editable Word equations.
- `text`: Reflowed selectable PDF with optional document styling. Supported formulas are typeset as text and vector strokes.
- `searchable`: JPEG page images with a clean, invisible, non-word-aligned text layer. Requires each page's inline JPEG `preview`. URLs and filesystem paths are not accepted.

Word and Text PDF support common formulas with powers, subscripts, fractions, and square roots. The original formula source is used without its `$$` fences when notation isn’t supported, and in TXT and photo-PDF text layers. Non-structured pages preserve literal Markdown symbols.

Returns an attachment with the corresponding media type. For old API clients, omitting `keep_breaks` retains line breaks in PDF output. Set `flow_pages: true` to omit forced source page breaks in TXT, Word, and text PDF. Adjacent body text across source pages joins with a space (or a line break when `keep_breaks` is true); marked elements such as headings and tables stay separate. Searchable PDF always retains source pages and line breaks.

## Limits

- OCR/scan: 20 files per request, 20 MiB per file, 40 million decoded pixels per image, 100 MiB request body. Invalid or oversized images appear in the `errors` list. Body limit returns 413.
- Tesseract: default 45-second per-page budget for recognition and any layout retry. Ollama and other API inference use 120-second socket timeouts; tests for OpenAI, Claude, OpenRouter, and custom endpoints use 40-second socket timeouts. API response reads are bounded and errors are sanitized.
- Export: 200 pages for TXT, Word or Text PDF, 20 for PDF with photos. Each page has a 200,000-character limit, with up to 2 million characters per export. Titles: 300 characters on the API. Format preset request limit: 512 KB.

See [Development](development.md) for the code map and test commands.
