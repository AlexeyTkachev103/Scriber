"""Capture two representative transcript previews without calling an OCR provider."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from app import app

OUT = ROOT / 'static' / 'examples' / 'option-effects'
PLAIN = '''Bed measurements

Bed       Width (m)
Basil     1.2
Lettuce   1.1

A = L × W

Label each bed.
Check the width.'''
STRUCTURED = r'''## Bed measurements

| Bed | Width (m) |
| --- | --- |
| Basil | 1.2 |
| Lettuce | 1.1 |

$$ A = L \times W $$

- Label each bed.
- Check the width.'''
MARKUP = '''<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="/static/fonts.css">
<link rel="stylesheet" href="/static/style.css">
<style>
  :root {background:#fff}
  #capture {padding:8px}
  #capture .preview-markers {display:none}
  #capture .preview-sheet {font-size:15px; padding:6px 10px; gap:7px}
  #capture .preview-table table {width:100%}
  #capture .preview-formula {padding:4px 10px}
  #capture .preview-formula figcaption {display:none}
</style>
<div id="capture"></div>'''


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f'http://127.0.0.1:{server.server_port}/capture-example'
        with sync_playwright() as playwright, playwright.chromium.launch() as browser:
            for checked, text in ((False, PLAIN), (True, STRUCTURED)):
                with browser.new_page(viewport={'width': 416, 'height': 312}, device_scale_factor=2) as page:
                    page.route(url, lambda route: route.fulfill(content_type='text/html', body=MARKUP))
                    page.goto(url, wait_until='networkidle')
                    page.evaluate('''async ([text, structured]) => {
                        const {renderTranscriptPreview} = await import('/static/js/transcript-preview.mjs');
                        renderTranscriptPreview(document.getElementById('capture'), {text, structured}, true, () => {});
                    }''', [text, checked])
                    if checked:
                        page.locator('#capture math').wait_for()
                    page.screenshot(path=str(OUT / ('elements-on.png' if checked else 'elements-off.png')))
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


if __name__ == '__main__':
    main()
