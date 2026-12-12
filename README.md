# Scriber

Turn photos, scans, and PDF pages into editable text. Use local Tesseract without an account, or configure a vision provider. Copy the text or download it as TXT, Word, or PDF. Translation is optional and uses a separate engine.

## Start on Ubuntu or Debian

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from the `Scriber` directory:

```sh
sudo apt install fonts-dejavu-core tesseract-ocr tesseract-ocr-eng
uv sync --locked --no-dev
uv run --locked --no-dev python app.py
```

Open <http://127.0.0.1:8782>. Press `Ctrl+C` to stop the server. You can open Scriber and import selectable PDF text without installing Tesseract, but you need an OCR engine to read page images.

## Try it

1. Open **App settings** and choose **Tesseract (local)**. English is selected by default. Choose **Test engine**, then **Back to pages**.
2. Choose **Document** and click **Load example**. Scriber loads three sample pages. Click **Transcribe** to read them.
3. Edit a page in **Transcript**, then copy the text or choose **Download**. Use **Document output** to change the Word or Text PDF layout.

## Work with your files

- **PDFs:** Choose a page range for each file before importing. If a PDF already has selectable text, it appears immediately; **Transcribe** still runs OCR on the page images. When it replaces existing text, Scriber asks first and keeps edits on failed or cancelled pages.
- **Multiple documents:** Use **Documents** to switch between files. **Transcribe this document** processes the selected file. **Transcribe all documents** runs the queue in order. **Stop after this page** keeps the current result; **Cancel now** discards unfinished work. Leave the tab open and the computer awake for long runs.
- **Translation:** Select **Transcribe and Translate** before adding files. Set a translation engine in **App settings**, then choose the target language. **Translate pages** uses existing text without rerunning OCR. OCR still works if translation isn’t configured.
- **Text and layout:** Open **This scan** to change recognition settings. **Photo and text → See examples** shows how options affect the output. See the [recognition guide](docs/recognition.md) for examples, including the Russian sample and layout presets.

## Privacy and configuration

Scriber is designed for one trusted user. Keep it on localhost unless you put it behind an authenticated access layer. Remote OCR and translation each ask for approval before sending data.

The server creates `private/` for private configuration and temporary processing files. If you use an API, put its key in `private/.env`, not in `.env.example` or Git. See [server setup and troubleshooting](docs/operations.md).

Copy or download work before closing or reloading the tab. Scriber does not save transcripts or queues. Saved defaults and opt-in recent originals stay in the browser, not in `private/`.

## Reference

- [Setup and troubleshooting](docs/operations.md)
- [Recognition options and examples](docs/recognition.md)
- [API reference](docs/api.md)
- [Code map and tests](docs/development.md)
