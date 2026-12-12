# Development

Start with the [README](../README.md) to run Scriber. The app uses Flask and browser JavaScript modules; there is no frontend build step.

## Find the code

| To change… | Start here |
| --- | --- |
| App startup, request guard, or private storage | [`app.py`](../app.py), [`scriber/__init__.py`](../scriber/__init__.py), [`settings.py`](../scriber/settings.py), [`uploads.py`](../scriber/uploads.py) |
| An HTTP endpoint | [`scriber/routes/`](../scriber/routes/) — PDF import, OCR jobs, translation, exports, or setup |
| OCR options, cancellation, or Tesseract | [`scriber/ocr/`](../scriber/ocr/) |
| Ollama or a remote API | [`scriber/providers/`](../scriber/providers/) |
| Translation validation and processing | [`scriber/translation.py`](../scriber/translation.py) |
| PDF import, export, transcript parsing, or layout | [`scriber/documents/`](../scriber/documents/) |
| Browser uploads, pages, or job controls | [`imports.mjs`](../static/js/imports.mjs), [`workspace.mjs`](../static/js/workspace.mjs), [`workspace-view.mjs`](../static/js/workspace-view.mjs), [`ocr-jobs.mjs`](../static/js/ocr-jobs.mjs) |
| Browser engines, settings, translation, or output | [`settings.mjs`](../static/js/settings.mjs), [`translation.mjs`](../static/js/translation.mjs), [`output.mjs`](../static/js/output.mjs), [`format.mjs`](../static/js/format.mjs) |
| Labels, styles, or sample assets | [`static/index.html`](../static/index.html), [`static/style.css`](../static/style.css), [`static/examples/`](../static/examples/). Sample generators are in [`scripts/`](../scripts/). |

`static/js/app.mjs` connects the browser workflows. `workspace.mjs` owns page order and selection, `activity.mjs` holds the active job and import state, and `controls.mjs` renders which actions are available. PDF preview text can be edited before OCR; it is not an OCR result. The browser and server transcript parsers should agree on how text is copied, formatted, and exported.

## Run the tests

Install Node.js 22+, Tesseract, and the English and Russian OCR data from your platform’s package manager or installer. On Ubuntu/Debian, Russian data comes from `tesseract-ocr-rus`. Then run:

```sh
uv sync --locked
uv run --locked playwright install chromium
uv run --locked pytest -q -rs -W error
node --test tests/js/*.test.mjs
```

Run only `tests/server/` for Python and API checks, or `tests/browser/` for Playwright. The browser suite starts its own localhost server. It uses bundled or generated documents and mocked cloud responses. Set `SCRIBER_TEST_SCREENSHOTS` to a local directory (for example `private/test-screenshots`) to save captures. The higher-accuracy Tesseract test needs `SCRIBER_TESSDATA_BEST`; other optional language/font tests may skip if those files are absent.

The portability workflow checks server startup and PDF export on Linux, macOS, and Windows without Tesseract. To run the optional Gunicorn tests on Unix, sync with `uv sync --locked --extra server` first.

The `private/` directory, local credentials, and runtime artifacts do not belong in source control. The vendored libraries and fonts in `static/vendor/` retain their upstream license notices.
