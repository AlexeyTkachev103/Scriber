from io import BytesIO
import re
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from scriber.ocr import local_ocr
from scriber.providers import local_ollama
from scriber.ocr.ocr_jobs import check_cancelled
from scriber.documents.pdf_import import PdfSource
from .helpers import choose_engine, open_app, pdf_book, photo, save_file, shot


def test_text_pdf_page_range_can_be_copied_and_exported_without_an_engine(browser, base_url, tmp_path):
    with browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                          permissions=["clipboard-read", "clipboard-write"], accept_downloads=True) as page:
        calls = []

        def no_ocr(route):
            calls.append(route.request.url)
            route.abort()

        page.route("**/api/ocr", no_ocr)
        open_app(page, base_url)
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Import PDF", exact=True).click()
        picker.value.set_files(pdf_book("book.pdf", "FIRST CHAPTER", "SECOND CHAPTER", "THIRD CHAPTER"))
        dialog = page.get_by_role("dialog", name="Choose PDF pages")
        expect(dialog.get_by_text("book.pdf · 3 pages in the PDF")).to_be_visible()
        dialog.get_by_label("First page").fill("3")
        dialog.get_by_label("Last page").fill("2")
        expect(dialog.get_by_text("Choose a page range from 1 to 3.")).to_be_visible()
        dialog.get_by_label("First page").fill("2")
        dialog.get_by_label("Last page").fill("3")
        shot(page, "pdf-page-range")
        dialog.get_by_label("Last page").press("Enter")
        expect(page.get_by_text("2 pages imported.")).to_be_visible()
        expect(page.get_by_role("button", name="01 book.pdf · page 2 Selectable text")).to_be_visible()
        expect(page.get_by_label("Page transcript")).to_have_value("SECOND CHAPTER")
        expect(page.locator("#engine")).to_have_value("")
        page.get_by_role("button", name="Copy all text").click()
        expect(page.get_by_text("All transcript text copied.")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == "SECOND CHAPTER\n\nTHIRD CHAPTER"
        exported = save_file(page, "txt", tmp_path).read_text()
        assert exported == "SECOND CHAPTER\n\f\nTHIRD CHAPTER\n"
        assert not calls



def test_mixed_pdf_and_force_ocr_reuse_the_normal_ocr_queue(browser, base_url):
    with browser.new_page() as page:
        open_app(page, base_url)
        choose_engine(page, "local")
        mixed = pdf_book("mixed.pdf", "SELECTABLE FIRST", photo("scan.png", "SCANNED SECOND", "PNG"), "SELECTABLE THIRD")
        page.locator("#files").set_input_files(mixed)
        page.get_by_role("button", name="Import pages").click()
        expect(page.locator("#status")).to_have_text("3 pages imported. 1 page ready for OCR.")
        expect(page.locator("#ready-count")).to_have_text("0 of 3 pages transcribed · 2 with PDF text")
        page.get_by_role("button", name="02 mixed.pdf · page 2 Ready to scan").click()
        expect(page.get_by_alt_text("Original PDF page: mixed.pdf · page 2")).to_be_visible()
        page.get_by_role("button", name="Transcribe", exact=True).click()
        page.get_by_role('dialog', name='Replace existing text?').get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator("#ready-count")).to_have_text("3 of 3 pages transcribed")
        expect(page.get_by_label("Page transcript")).to_have_value(re.compile("SCANNED SECOND"))
        page.locator("#files").set_input_files(pdf_book("force.pdf", "RECOGNIZE AGAIN"))
        page.get_by_label("Force OCR").check()
        page.get_by_role("button", name="Import pages").click()
        page.get_by_role('navigation', name='Queued documents').get_by_role('button', name=re.compile('force.pdf')).click()
        expect(page.get_by_role("button", name="01 force.pdf · page 1 Ready to scan")).to_be_visible()
        expect(page.locator("#ready-count")).to_have_text("0 of 1 page transcribed")



def test_transcribe_reads_selectable_pdf_and_can_rerun_with_new_ocr_settings(browser, base_url, monkeypatch):
    recognized_sizes, layouts, rendered = [], [], []
    recognize, read_page = local_ocr.recognize, PdfSource.read_page

    def record_size(image, **settings):
        recognized_sizes.append(max(image.size))
        layouts.append(settings['layout'])
        return recognize(image, **settings)

    def record_order(source, number, **settings):
        if settings['force_ocr']:
            rendered.append(number)
        return read_page(source, number, **settings)

    monkeypatch.setattr(local_ocr, 'recognize', record_size)
    monkeypatch.setattr(PdfSource, 'read_page', record_order)
    with BytesIO() as raw:
        canvas = Canvas(raw, pagesize=(600, 800))
        for number in ('FIRST', 'SECOND'):
            visible = photo('scan.png', f'VISIBLE {number}', 'PNG')
            canvas.drawImage(ImageReader(BytesIO(visible['buffer'])), 45, 445, 510, 250)
            hidden = canvas.beginText(55, 705)
            hidden.setTextRenderMode(3)
            hidden.textLine(f'BAD TEXT LAYER {number}')
            canvas.drawText(hidden)
            canvas.showPage()
        canvas.save()
        book = {'name':'bad-layer.pdf', 'mimeType':'application/pdf', 'buffer':raw.getvalue()}

    with browser.new_page(viewport={'width': 1280, 'height': 850}) as page:
        imports = []
        page.on('request', lambda request: imports.append(request.url) if request.url.endswith('/api/pdf/import') else None)
        open_app(page, base_url)
        choose_engine(page, 'local')
        page.locator('#files').set_input_files(book)
        page.get_by_role('button', name='Import pages').click()
        expect(page.locator('#ready-count')).to_have_text('0 of 2 pages transcribed · 2 with PDF text')
        expect(page.get_by_role('button', name='Transcribe', exact=True)).to_be_enabled()
        expect(page.locator('#page-note')).to_contain_text('existing text without OCR')
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value('BAD TEXT LAYER FIRST')
        page.get_by_role('button', name='Move page down').click()
        transcript.fill('Edited text to replace.')
        run = page.get_by_role('button', name='Transcribe', exact=True)
        confirm = page.get_by_role('dialog', name='Replace existing text?')
        expect(page.get_by_role('button', name=re.compile('Re-transcribe'))).to_have_count(0)
        run.click()
        expect(confirm.get_by_text('existing text and edits', exact=False)).to_be_visible()
        confirm.get_by_role('button', name='Cancel', exact=True).click()
        expect(transcript).to_have_value('Edited text to replace.')
        assert len(imports) == 1 and not recognized_sizes
        run.click()
        confirm.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#status')).to_have_text('2 pages transcribed.')
        assert len(imports) == 2 and rendered == [2, 1]
        assert recognized_sizes == [2400, 2400]
        pages = page.locator('#pages')
        first = pages.get_by_role('button', name='01 bad-layer.pdf · page 2 Transcribed')
        second = pages.get_by_role('button', name='02 bad-layer.pdf · page 1 Transcribed')
        expect(second).to_have_attribute('aria-current', 'true')
        expect(transcript).to_have_value(re.compile('VISIBLE FIRST'))
        first.click()
        expect(transcript).to_have_value(re.compile('VISIBLE SECOND'))
        shot(page, 'transcribe-existing-pdf-1280')
        page.locator('#layout').select_option('block')
        run.click()
        with page.expect_response('**/api/ocr'):
            confirm.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#status')).to_have_text('2 pages transcribed.')
        assert rendered == [2, 1, 2, 1] and recognized_sizes == [2400] * 4
        assert layouts == ['auto', 'auto', 'block', 'block']



def test_retranscribe_keeps_text_and_translations_on_failure_and_cancel_on_mobile(browser, base_url, monkeypatch):
    entered, stopped = Event(), Event()
    calls = []

    def ocr(image, *, cancel, **settings):
        calls.append(max(image.size))
        if len(calls) == 2:
            raise RuntimeError('Test OCR failed')
        if len(calls) == 4:
            entered.set()
            try:
                assert cancel.wait(10)
                check_cancelled(cancel)
            finally:
                stopped.set()
        return {'text':'New first page' if len(calls) == 1 else '', 'confidence':96, 'note':''}

    monkeypatch.setattr(local_ocr, 'recognize', ocr)
    monkeypatch.setattr(local_ollama, 'models', lambda: ['small:text'])
    monkeypatch.setattr(local_ollama, 'translate', lambda model, prompt, text: f'Translated {text}')
    with browser.new_page(viewport={'width': 375, 'height': 840}, is_mobile=True, has_touch=True) as page:
        open_app(page, base_url)
        page.get_by_role('radio', name='Transcribe and Translate').check()
        page.get_by_role('button', name='App settings').click()
        page.get_by_role('combobox', name='OCR engine').select_option('local')
        page.get_by_label('Translation provider').select_option('ollama_local')
        page.get_by_role('button', name='Load translation models').click()
        expect(page.get_by_label('Installed translation model')).to_have_value('small:text')
        page.get_by_role('button', name='Back to pages').click()
        page.locator('#files').set_input_files(pdf_book('book.pdf', 'FIRST', 'SECOND', 'THIRD', 'FOURTH'))
        page.get_by_role('button', name='Import pages').click()
        expect(page.locator('#ready-count')).to_have_text('0 of 4 pages transcribed · 4 with PDF text')
        transcript = page.get_by_label('Page transcript')
        pages = page.locator('#pages')
        pages.get_by_role('button', name='02 book.pdf · page 2 Selectable text').click()
        transcript.fill('Edited second page')
        page.get_by_label('Translate to').select_option('es')
        page.get_by_role('button', name='Translate pages', exact=True).click()
        expect(page.locator('#translation-count')).to_have_text('4 of 4 pages with text translated')
        assert not calls
        run = page.get_by_role('button', name='Transcribe and Translate', exact=True)
        run.click()
        page.get_by_role('dialog', name='Replace existing text?').get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#status')).to_contain_text('Transcribing 4 of 4')
        assert entered.wait(4)
        page.get_by_role('button', name='Cancel now').click()
        expect(page.locator('#status')).to_have_text('Cancelled. 1 page transcribed. Previous text kept on 3 pages.')
        assert stopped.wait(4)
        expect(page.locator('#ready-count')).to_have_text('1 of 4 pages transcribed · 3 with PDF text')
        expect(page.locator('#translation-count')).to_have_text('3 of 4 pages with text translated')
        expect(transcript).to_have_value('Edited second page')
        expect(page.get_by_label('Page translation')).to_have_value('Translated Edited second page')
        for number, name, label in [(3, 'THIRD', 'OCR retry available'), (4, 'FOURTH', 'Translated')]:
            pages.get_by_role('button', name=f'0{number} book.pdf · page {number} {label}').click()
            expect(transcript).to_have_value(name)
        pages.get_by_role('button', name='01 book.pdf · page 1 Translation needs update').click()
        expect(transcript).to_have_value('New first page')
        expect(page.get_by_label('Page translation')).to_have_value('Translated FIRST')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        shot(page, 'retranscribe-375')



def test_remote_retranscribe_asks_before_sending_page_images(browser, base_url, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'configured-fake-key')
    with browser.new_page() as page:
        calls = []

        def ocr(route):
            calls.append(route.request.post_data_buffer)
            route.fulfill(json={'pages':[{'text':'New transcript'}]})

        page.route('**/api/ocr', ocr)
        open_app(page, base_url)
        choose_engine(page, 'openai')
        page.locator('#files').set_input_files(pdf_book('book.pdf', 'EMBEDDED TEXT'))
        page.get_by_role('button', name='Import pages').click()
        run = page.get_by_role('button', name='Transcribe', exact=True)
        run.click()
        dialog = page.get_by_role('dialog', name='Replace existing text?')
        expect(dialog.get_by_text('OpenAI (GPT)', exact=False)).to_be_visible()
        assert not calls
        dialog.get_by_role('button', name='Send and transcribe', exact=True).click()
        expect(page.get_by_label('Page transcript')).to_have_value('New transcript')
        [body] = calls
        assert b'filename="pdf-page-1.jpg"' in body and b'Content-Type: image/jpeg' in body
        assert b'%PDF-' not in body and b'filename="book.pdf"' not in body
        assert b'cloud_consent"\r\n\r\ntrue' in body



def test_cloud_ocr_of_imported_pdf_only_sends_rendered_pages_after_consent(browser, base_url, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "configured-fake-key")
    with browser.new_page() as page:
        calls = []

        def ocr(route):
            calls.append(route.request.post_data_buffer)
            route.fulfill(json={"pages": [{"text": "Mock OCR transcript"}], "errors": []})

        page.route("**/api/ocr", ocr)
        open_app(page, base_url)
        choose_engine(page, "openai")
        page.locator("#files").set_input_files(pdf_book("book.pdf", "ALREADY SELECTABLE", photo("scan.jpg", "SCAN ONLY", "JPEG")))
        page.get_by_role("button", name="Import pages").click()
        expect(page.locator("#ready-count")).to_have_text("0 of 2 pages transcribed · 1 with PDF text")
        page.get_by_role("button", name="Transcribe", exact=True).click()
        confirm = page.get_by_role('dialog', name='Replace existing text?')
        expect(confirm.get_by_text('2 pages will be sent as images to OpenAI (GPT)', exact=False)).to_be_visible()
        assert not calls
        confirm.get_by_role("button", name="Send and transcribe").click()
        expect(page.locator("#ready-count")).to_have_text("2 of 2 pages transcribed")
        assert len(calls) == 2
        for number, body in enumerate(calls, start=1):
            assert f'filename="pdf-page-{number}.jpg"'.encode() in body and b'Content-Type: image/jpeg' in body
            assert b'%PDF-' not in body and b'filename="book.pdf"' not in body
            assert b'cloud_consent"\r\n\r\ntrue' in body



def test_stopping_pdf_import_keeps_pages_already_received(browser, base_url, monkeypatch):
    resume = Event()
    read_page = PdfSource.read_page

    def slow_second(source, number, **settings):
        if number == 2:
            resume.wait(timeout=10)
        return read_page(source, number, **settings)

    monkeypatch.setattr(PdfSource, "read_page", slow_second)
    try:
        with browser.new_page() as page:
            open_app(page, base_url)
            page.locator("#pdf-file").set_input_files(pdf_book("book.pdf", "KEEP FIRST", "DO NOT KEEP SECOND"))
            page.get_by_role("button", name="Import pages").click()
            expect(page.get_by_role("button", name="01 book.pdf · page 1 Selectable text")).to_be_visible()
            page.get_by_role("button", name="Stop PDF import").click()
            expect(page.locator("#status")).to_have_text("Stopped. 1 page imported.")
            expect(page.get_by_label("Page transcript")).to_have_value("KEEP FIRST")
            expect(page.locator("#pages button")).to_have_count(1)
    finally:
        resume.set()



def test_bad_pdf_reports_details_without_replacing_current_pages(browser, base_url):
    with browser.new_page() as page:
        open_app(page, base_url)
        page.locator("#pdf-file").set_input_files(pdf_book("kept.pdf", "KEEP THIS"))
        page.get_by_role("button", name="Import pages").click()
        expect(page.get_by_label("Page transcript")).to_have_value("KEEP THIS")
        page.locator("#files").set_input_files({"name": "bad.pdf", "mimeType": "application/pdf", "buffer": b"not a PDF"})
        page.get_by_role("button", name="Job details").click()
        expect(page.get_by_role("dialog", name="Job details").get_by_text("bad.pdf: This file is not a readable PDF.")).to_be_visible()
        expect(page.locator("#drop").get_by_text("not a readable PDF", exact=False)).to_have_count(0)
        page.get_by_role("button", name="Close", exact=True).click()
        expect(page.get_by_label("Page transcript")).to_have_value("KEEP THIS")
