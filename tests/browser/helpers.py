"""Synthetic inputs and common browser interactions."""
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
from threading import Event, Thread
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from werkzeug.serving import make_server
from app import app

FONT = Path(__file__).resolve().parents[2] / 'static/vendor/dejavu/DejaVuSans.ttf'
STRUCTURE_SAMPLE = Path(__file__).resolve().parents[2] / "static" / "examples" / "structure-demo.png"
VISION_TRANSCRIPT = r"""[header] Учебный пример

## **Практическое занятие**

Для тех, кто желает самостоятельно получить психолого-педагогическую под-
готовку. Здесь собраны простые примеры по теме занятия, а также научно-
технический текст для чтения.

| **Раздел** | _Страницы_ |
| --- | --- |
| Введение | 12 |
| Упражнения | 24 |

$$ x^2 + y^2 = r^2 $$
$$ \frac{1}{2} + \sqrt{x_1} = 1 $$
$$ \frac{1}{ $$
$$ x² + y² = r² $$"""


@contextmanager
def running_server(port=0):
    server = make_server('127.0.0.1', port, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def photo(name, text, fmt, *, lines=3):
    with Image.new("RGB", (1400, 900), "white") as image, BytesIO() as raw:
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(FONT, 62)
        for i in range(lines):
            draw.text((110, 150 + i * 95), text, font=font, fill="black")
        image.save(raw, fmt)
        return {"name": name, "mimeType": "application/octet-stream", "buffer": raw.getvalue()}


def pdf_book(name, *contents):
    with BytesIO() as raw:
        canvas = Canvas(raw, pagesize=(600, 800))
        for content in contents:
            if isinstance(content, str):
                canvas.setFont("Helvetica", 22)
                canvas.drawString(55, 705, content)
            else:
                canvas.drawImage(ImageReader(BytesIO(content["buffer"])), 45, 445, 510, 250)
            canvas.showPage()
        canvas.save()
        return {"name": name, "mimeType": "application/pdf", "buffer": raw.getvalue()}


def shot(page, name, *, full_page=True):
    dest = os.environ.get("SCRIBER_TEST_SCREENSHOTS")
    if dest:
        path = Path(dest)
        path.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path / f"{name}.png"), full_page=full_page)


def open_app(page, base_url):
    page.goto(base_url, wait_until="networkidle")
    expect(page.locator("#engine")).to_be_enabled()
    expect(page.get_by_role("heading", name="Choose OCR engine")).to_be_visible()
    expect(page.locator("#status")).to_be_empty()


def choose_engine(page, value, *, extra_languages=()):
    if page.locator('#scan-settings').is_visible():
        for name in extra_languages:
            page.get_by_role('checkbox', name=name, exact=True).check()
        page.get_by_role('button', name='Choose engine', exact=True).click()
    else:
        page.get_by_role('button', name='Choose engine', exact=True).click()
        for name in extra_languages:
            page.get_by_role('checkbox', name=name, exact=True).check()
    page.get_by_role("combobox", name="OCR engine", exact=True).select_option(value)
    page.get_by_role("button", name="Back to pages").click()
    expect(page.locator("#drop")).to_be_visible()


def save_file(page, mode, directory):
    page.get_by_role("button", name="Download…").click()
    page.get_by_label("File type").select_option(mode)
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Download", exact=True).click()
    path = directory / downloaded.value.suggested_filename
    downloaded.value.save_as(path)
    return path


def clear_workspace(page):
    page.get_by_role('button', name='Clear', exact=True).click()
    page.get_by_role('button', name='Clear pages', exact=True).click()
    expect(page.locator('#welcome')).to_be_visible()
