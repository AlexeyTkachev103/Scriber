# Run and troubleshoot Scriber

Start with the [README](../README.md) for normal use. Scriber is intended for a trusted, single-user machine; it has no authentication or user accounts.

## Server and security

The local server binds `127.0.0.1:8782`, with debug off. To change the port, set `PORT` before launching it. In macOS/Linux shells, use `PORT=8783 uv run --locked --no-dev python app.py`; in PowerShell, run `$env:PORT = '8783'` before the usual launch command.

Gunicorn is optional on Unix and does not run on Windows. On macOS or Linux:

```sh
uv run --locked --extra server --no-dev gunicorn -c gunicorn.conf.py app:app
```

Gunicorn also binds only to localhost. Use the supplied single worker with multiple threads so **Cancel now** and **Cancel layout scan** can notify the active Tesseract job while its page request is running. The browser sends one page per request; the API still accepts bounded batches without job IDs. The worker timeout is 1000 seconds. Keep batches small for AI (especially Cloud or two-pass layout scans) because deadlines are per request or connection, not per document. An interrupted cloud request may still be billable.

Do **not** expose Scriber directly to a network. For private access from a phone, use an authenticated HTTPS reverse proxy or other private access layer with matching upload and timeout limits. `X-Scriber: 1` is a cross-origin request guard, not authentication. Browsers can restrict clipboard access on insecure origins; use localhost/HTTPS or the TXT download.

## OCR engines and privacy

- Tesseract is optional and uses the Scriber server's installed language data (or the `SCRIBER_TESSDATA_FAST` / `SCRIBER_TESSDATA_BEST` directory overrides). If both spellings are set, `SCRIBER_TESSDATA_*` takes precedence over the old `SCRIBA_TESSDATA_*`. Choose **Text languages** under **This scan**. **App settings** shows that selection above **OCR engine**. Selecting Tesseract shows the setup needed for the chosen profile and missing languages. Use **Copy install command** where available; Scriber does not install anything. Start with English alone. Restart after changing models so cached discovery refreshes. If you enable writing-system detection, Tesseract uses `osd.traineddata`; if absent, it falls back to your selected languages.
- Local Ollama is fixed to `127.0.0.1:11434` on the **Scriber server**, not the browser device. Scriber lists installed models, rejects known cloud tags and remote-model metadata, and does not auto-download models. Disable cloud features in the daemon (`OLLAMA_NO_CLOUD=1`) for offline use.
- Every **Test engine** action uses a server-generated image of a random number. A working result means the current engine read that image correctly; it does not guarantee accuracy on book pages. API tests require live inference when you click **Run API test**, and may incur a charge. No documents from the workspace are used. Missing Tesseract setup is reported for the Scriber server’s OS.
- Images are orientation-corrected and stripped of original metadata when re-encoded for API OCR. Local OCR uses the Scriber machine. A remote browser still uploads images to that machine. Larger uploads and Tesseract use temporary files in `private/tmp/`. Scriber closes them when the request finishes or is cancelled. It does not keep a persistent workspace. OCR defaults and optional recent-file copies stay in the current browser profile and URL. Clearing recent files removes the browser copies, not the originals on disk. This is not secure deletion. Read your provider’s privacy and billing terms before transmitting sensitive documents. Scriber asks before any remote document batch. There are no automatic retries, redirects, or fallback; review AI output for errors.

## Configure an API engine

Set only the variables for the provider you use. Scriber creates `private/` and `private/tmp/` on startup. To set up keys before the first run on Linux, use:

```sh
mkdir -p -m 700 private
test -e private/.env || install -m 600 .env.example private/.env
```

Fill in `private/.env` and restart Scriber. Existing environment variables take precedence. The old root `.env` is not loaded. Never paste a key into the browser or save it in Git. Keep `private/` owner-only (`chmod 700 private private/tmp` if needed).

| Engine | Server key | Vision model |
| --- | --- | --- |
| OpenAI (GPT) | `OPENAI_API_KEY` | `OPENAI_MODEL` (default `gpt-4.1-mini`) |
| Claude (Anthropic) | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` (default `claude-haiku-4-5`) |
| Ollama Cloud | `OLLAMA_API_KEY` | `gemma4:31b` (English and Russian only in Scriber) |
| OpenRouter | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` (default `openai/gpt-4.1-mini`) |
| Custom (OpenAI-compatible) | `CUSTOM_OPENAI_API_KEY` (optional) | `CUSTOM_OPENAI_MODEL` (required; no default) |

OpenAI and Claude use their developer APIs, not consumer chat subscriptions. A configured key is not proof of API access. Select the engine and use **Test engine** in **App settings** to check your account, endpoint, and vision model.

For **Custom (OpenAI-compatible)**, also set the base URL. For example, on the host running Scriber:

```dotenv
CUSTOM_OPENAI_BASE_URL=http://127.0.0.1:8000/v1
CUSTOM_OPENAI_MODEL=your-vision-model
```

Scriber appends `/chat/completions`. Custom OCR requires multimodal Chat Completions with a base64 JPEG in `image_url`. A text-only endpoint or model can be used for translation instead. Remote URLs require HTTPS and certificate verification; `http://` is allowed only on loopback. URLs cannot contain credentials, query strings, or fragments. Choose a server you trust; local services that relay requests can still send data elsewhere.

Translation can use a separate provider and model from OCR, including a text-only local Ollama model. API keys and endpoint URLs still use the server settings above. **App settings → Translation engine** lets you override the API model ID for translation without changing OCR; only the provider choice and model ID are saved in the browser. Scriber asks before each remote translation batch and sends transcript text only. If a translation fails, check model access and context limits, then open **Job details** and retry.

## Common problems

| Problem | What to check |
| --- | --- |
| Selected Tesseract language is missing | Use the install instructions in **App settings**, then restart. For **Best language models**, download only the needed `tessdata_best` files. |
| A language selection does not work for this engine | **App settings** explains the limit. Choose another engine or change the language under **This scan**. Switching engines keeps your language selection. |
| Text is out of order or incomplete | Try a clearer crop or better lighting, then compare the [illustrated layout options](recognition.md). Rotate the source if its orientation is wrong. Format scans are approximate. |
| Can't see a HEIC or TIFF before OCR | Some browsers cannot display these natively. Scriber creates a JPEG preview after recognition; HEIC/TIFF containers use the first image or frame. |
| Can't find a local Ollama model | Run Ollama on the Scriber host and install a vision model. Choose **Ollama (local)** in **App settings**, then **Load models** and select an **Installed vision model** above **Test engine**. |
| Test or transcription reports an API problem | Check the selected model, key, API credits, and endpoint. Test results are in **App settings**; transcription details are in **Job details**. |
| PDF glyphs are missing | Scriber bundles Liberation and a DejaVu symbol fallback. For additional Chinese or Japanese coverage, put a compatible TrueType font at `private/fonts/cjk.ttf` and restart. Scriber can also use Ubuntu/Debian’s `fonts-droid-fallback` when it is installed. Exact coverage depends on the font. Searchable PDF uses a reduced-size JPEG preview (up to 2000 px on its longest edge), not the full-resolution original or a word-aligned, archival text layer. |
| Stop doesn't end OCR immediately | **Stop after this page** lets the current page finish. Use **Cancel now** to discard it and stop the batch. It also stops the Tesseract subprocess; an Ollama or remote provider request already sent may finish or incur charges. |
| Saved defaults are missing | Check that you clicked **Save settings** or **Save as defaults**. Use the same browser profile and address, including hostname and port. Private browsing and clearing site data can remove saved choices. |
| Need text from a long PDF book | Import a chapter or range, review the extracted or recognized text, then export it before clearing the workspace for the next range. The PDF file limit is 80 MiB; the workspace limit is 200 pages. |
| Want a searchable PDF with more than 20 pages | TXT, Word, and Text PDF support up to 200 pages. PDFs with page images are limited to 20; export smaller groups for that format. |
