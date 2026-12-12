"""Capture the Photo and text examples with real local OCR output."""
from base64 import b64encode
from difflib import SequenceMatcher
from html import escape
from io import BytesIO
from pathlib import Path
from random import Random
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from scriber.ocr.local_ocr import recognize
from scriber.ocr.recognition_text import join_wrapped_words
from scriber.documents.transcript import plain_text

OUT = ROOT / 'static' / 'examples' / 'option-effects'
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def ocr(image, contrast):
    return recognize(image, language='eng', profile='fast', layout='block', detect=False,
                     enhance=contrast, timeout=15, retry_layout=False)['text']


def faded_line():
    width, height = 820, 250
    noise = Random(42).choices(range(222, 229), k=width * height)
    with Image.new('L', (width, height)) as ink:
        draw = ImageDraw.Draw(ink)
        font = ImageFont.truetype(FONT, 43)
        draw.text((42, 52), 'CHECK THE EAST GATE', font=font, fill=255)
        draw.text((42, 118), 'RETURN BEFORE DUSK', font=font, fill=255)
        return Image.frombytes('L', ink.size, bytes(a - b * 3 // 255 for a, b in zip(noise, ink.tobytes())))


def cropped_input(image):
    with image.crop((37, 122, 575, 167)) as crop, BytesIO() as raw:
        crop.save(raw, 'PNG')
        return 'data:image/png;base64,' + b64encode(raw.getvalue()).decode('ascii')


def screenshot(browser, name, label, value, image=None):
    height = 140 if image else 88
    with browser.new_page(viewport={'width': 416, 'height': height}, device_scale_factor=2) as page:
        picture = f'<img src="{image}" alt="">' if image else ''
        page.set_content(f'''<!doctype html><meta charset="utf-8"><style>
            * {{box-sizing:border-box}} body {{font:14px/1.35 system-ui;color:#243140;background:#fff;margin:0;padding:10px 12px}}
            p {{margin:0 0 4px;color:#4a5967;font-weight:650;font-size:13px}}
            img {{display:block;width:100%;height:43px;object-fit:contain;background:#eef2f4;border-radius:4px;margin-bottom:8px}}
            pre {{font:16px/1.4 ui-monospace,monospace;white-space:pre-wrap;margin:0;overflow-wrap:anywhere}}
          </style>{'<p>OCR input</p>' if image else ''}{picture}<p>{label}</p><pre>{escape(value)}</pre>''')
        page.screenshot(path=str(OUT / (name + '.png')))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    target = 'RETURN BEFORE DUSK'
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        with faded_line() as photo, ImageOps.autocontrast(photo, cutoff=1) as processed:
            for checked, image in ((False, photo), (True, processed)):
                lines = ocr(photo, checked).splitlines()
                line = max(lines, key=lambda value: SequenceMatcher(None, value.upper(), target).ratio(), default='No text recognized')
                screenshot(browser, f'contrast-{"on" if checked else "off"}', 'OCR transcript excerpt', line, cropped_input(image))
        with Image.new('L', (950, 225), 'white') as photo:
            draw = ImageDraw.Draw(photo)
            font = ImageFont.truetype(FONT, 53)
            draw.text((61, 31), 'Measure the gar-', font=font, fill='black')
            draw.text((61, 104), 'den bed before dusk.', font=font, fill='black')
            raw = ocr(photo, True)
        screenshot(browser, 'join-off', 'Transcribed text', raw)
        screenshot(browser, 'join-on', 'Transcribed text', join_wrapped_words(raw)[0])
        original = {'text': 'Follow the path.\nKeep left at the gate.'}
        screenshot(browser, 'breaks-off', 'Copied text', plain_text(original))
        screenshot(browser, 'breaks-on', 'Copied text', plain_text(original, keep_breaks=True))


if __name__ == '__main__':
    main()
