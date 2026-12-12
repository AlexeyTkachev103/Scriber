import re
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
import pytest
from scriber.ocr import local_ocr
from scriber.providers import ocr_providers
from scriber.ocr.ocr_jobs import check_cancelled
from .helpers import choose_engine, open_app, pdf_book, photo, save_file, shot


def test_batch_stops_after_current_page_and_retries_only_failed_pages(browser, base_url):
    with browser.new_page() as page:
        pending = []
        page.route("**/api/ocr", lambda route: pending.append(route))
        open_app(page, base_url)
        choose_engine(page, "local")
        page.locator("#files").set_input_files([photo("one.png", "FIRST", "PNG"), photo("two.png", "SECOND", "PNG")])
        with page.expect_request(lambda request: request.url.endswith('/api/ocr')):
            page.get_by_role('button', name='Transcribe', exact=True).click()
        page.get_by_role('button', name='Stop after this page').click()
        pending.pop(0).fulfill(json={"pages": [{"text": "First successful page"}], "errors": []})
        expect(page.locator("#status")).to_have_text("Stopped. 1 page transcribed.")
        expect(page.locator("#ready-count")).to_have_text("1 of 2 pages transcribed")
        assert not pending
        with page.expect_request(lambda request: request.url.endswith('/api/ocr')):
            page.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.get_by_text('Transcribing 1 of 1: two.png', exact=True)).to_be_visible()
        page.wait_for_function("document.getElementById('progress').hidden === false")
        pending.pop(0).fulfill(json={"pages": [], "errors": [{"error": "Temporary failure"}]})
        expect(page.locator("#status")).to_have_text("0 pages transcribed.")
        expect(page.locator("#drop").get_by_text("Temporary failure")).to_have_count(0)
        page.get_by_role("button", name="Job details").click()
        expect(page.get_by_role("dialog", name="Job details").get_by_text("two.png: Temporary failure")).to_be_visible()
        page.get_by_role("button", name="Close", exact=True).click()
        page.get_by_role("button", name="02 two.png Retry available").click()
        with page.expect_request(lambda request: request.url.endswith('/api/ocr')):
            page.get_by_role('button', name='Retry this page').click()
        expect(page.get_by_text('Transcribing 1 of 1: two.png', exact=True)).to_be_visible()
        page.wait_for_function("document.getElementById('progress').hidden === false")
        assert b'two.png' in pending[0].request.post_data_buffer and b'one.png' not in pending[0].request.post_data_buffer
        pending.pop(0).fulfill(json={"pages": [{"text": "Recovered second page"}], "errors": []})
        expect(page.locator("#ready-count")).to_have_text("2 of 2 pages transcribed")
        expect(page.get_by_label("Page transcript")).to_have_value("Recovered second page")



@pytest.mark.parametrize('engine', ['local', 'openai'])
def test_cancel_now_keeps_completed_pages_and_never_starts_the_next_page(browser, base_url, monkeypatch, engine):
    entered, release, completed = Event(), Event(), Event()
    calls = []

    def fake_tesseract(image, *, cancel, **settings):
        calls.append('local')
        if len(calls) == 1:
            return {'text':'First page stays', 'confidence':96, 'note':''}
        entered.set()
        try:
            assert cancel.wait(10)
            check_cancelled(cancel)
        finally:
            completed.set()

    def fake_cloud(config, image, hint, *, probe):
        calls.append('cloud')
        if len(calls) == 1:
            return 'First page stays'
        entered.set()
        try:
            assert release.wait(10)
            return 'Late result must be ignored'
        finally:
            completed.set()

    monkeypatch.setattr(local_ocr, 'recognize', fake_tesseract)
    monkeypatch.setattr(ocr_providers, 'transcribe', fake_cloud)
    monkeypatch.setenv('OPENAI_API_KEY', 'configured-fake-key')
    with browser.new_page() as page:
        try:
            open_app(page, base_url)
            choose_engine(page, engine)
            page.locator('#files').set_input_files([photo(f'{name}.png', name.upper(), 'PNG') for name in ('one','two','three')])
            page.get_by_role('button', name='Transcribe', exact=True).click()
            if engine == 'openai':
                page.get_by_role('button', name='Send and transcribe').click()
            expect(page.locator('#status')).to_have_text('Transcribing 2 of 3: two.png')
            assert entered.wait(5)
            expect(page.get_by_role('button', name='Stop after this page')).to_be_visible()
            page.get_by_role('button', name='Cancel now').click()
            suffix = ' The engine may still finish the request.' if engine == 'openai' else ''
            expect(page.locator('#status')).to_have_text(f'Cancelled. 1 page transcribed.{suffix}')
            expect(page.locator('#ready-count')).to_have_text('1 of 3 pages transcribed')
            expect(page.get_by_role('button', name='02 two.png Ready to scan')).to_be_visible()
            expect(page.get_by_role('button', name='03 three.png Ready to scan')).to_be_visible()
            expect(page.get_by_role('button', name='Transcribe', exact=True)).to_be_enabled()
            expect(page.get_by_label('Page transcript')).to_have_value('First page stays')
            if engine == 'openai':
                assert not completed.is_set()
                release.set()
            assert completed.wait(3) and len(calls) == 2
        finally:
            release.set()



@pytest.mark.parametrize("engine,label", [("ollama", "Ollama Cloud"), ("openai", "OpenAI (GPT)"),
    ("anthropic", "Claude (Anthropic)"), ("openrouter", "OpenRouter"), ("custom", "your custom OCR server")])
def test_cloud_confirmation_is_required_per_batch(browser, base_url, monkeypatch, engine, label):
    for key in ("OPENAI", "ANTHROPIC", "OPENROUTER", "OLLAMA"):
        monkeypatch.setenv(key + "_API_KEY", "configured-fake-key")
    monkeypatch.setenv("CUSTOM_OPENAI_BASE_URL", "https://ocr.example.test/v1")
    monkeypatch.setenv("CUSTOM_OPENAI_MODEL", "vision-stub")
    with browser.new_page() as page:
        calls = []

        def ocr(route):
            calls.append(route.request.post_data_buffer)
            route.fulfill(json={"pages": [{"text": "Mock cloud transcript"}], "errors": []})

        page.route("**/api/ocr", ocr)
        open_app(page, base_url)
        choose_engine(page, engine)
        page.locator("#files").set_input_files(photo("photo.png", "CLOUD", "PNG"))
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.get_by_role("dialog", name=f"Send these images to {label}?")).to_be_visible()
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert not calls
        page.get_by_role("button", name="Transcribe", exact=True).click()
        page.get_by_role("button", name="Send and transcribe").click()
        expect(page.get_by_label("Page transcript")).to_have_value("Mock cloud transcript")
        assert len(calls) == 1 and b'cloud_consent"\r\n\r\ntrue' in calls[0]
        page.locator("#files").set_input_files(photo("next.png", "CLOUD NEXT", "PNG"))
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.get_by_role("dialog", name=f"Send these images to {label}?")).to_be_visible()
        assert len(calls) == 1



def test_multi_pdf_batch_keeps_documents_separate_and_retries_only_the_failure(browser, base_url, monkeypatch, tmp_path):
    entered, release = Event(), Event()
    results = iter(['Alpha first', None, 'Beta only', 'Alpha second recovered'])
    calls = []

    def recognize(image, *, cancel, **settings):
        value = next(results)
        calls.append(value)
        if len(calls) == 2:
            entered.set()
            assert release.wait(10)
        if value is None:
            raise RuntimeError('Simulated page failure')
        return {'text': value, 'confidence': 98, 'note': ''}

    monkeypatch.setattr(local_ocr, 'recognize', recognize)
    with browser.new_page(viewport={'width': 375, 'height': 850}, is_mobile=True,
                          permissions=['clipboard-read', 'clipboard-write'], accept_downloads=True) as page:
        try:
            open_app(page, base_url)
            choose_engine(page, 'local')
            page.locator('#files').set_input_files([pdf_book('alpha.pdf', 'A1', 'A2'), pdf_book('beta.pdf', 'B1', 'B2')])
            review = page.get_by_role('dialog', name='Review PDF imports')
            alpha = review.get_by_role('group', name='alpha.pdf')
            beta = review.get_by_role('group', name='beta.pdf')
            expect(alpha.get_by_label('Last page')).to_have_value('2')
            expect(beta.get_by_label('Last page')).to_have_value('2')
            beta.get_by_label('Last page').fill('1')
            expect(review.get_by_text('3 pages selected', exact=False)).to_be_visible()
            shot(page, 'multi-pdf-review-375', full_page=False)
            review.get_by_role('button', name='Import selected PDFs').click()
            expect(page.locator('#status')).to_have_text('2 of 2 PDFs imported.')
            start = page.get_by_role('button', name='Transcribe all documents', exact=True)
            expect(page.get_by_role('navigation', name='Queued documents').get_by_role('button')).to_have_count(2)
            expect(page.get_by_role('button', name='Transcribe this document', exact=True)).to_be_enabled()
            confirm = page.get_by_role('dialog', name='Replace existing text?')
            start.click()
            confirm.get_by_role('button', name='Transcribe all documents', exact=True).click()
            assert entered.wait(4)
            expect(page.locator('#status')).to_contain_text('Document 1 of 2 · Transcribing 2 of 2')
            expect(page.locator('#progress-count')).to_have_text('1 of 3 pages handled · 33%')
            bar = page.get_by_role('progressbar', name='Overall progress')
            assert bar.bounding_box()['height'] >= 16 and bar.bounding_box()['width'] > 320
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            shot(page, 'batch-progress-375', full_page=False)
            release.set()
            expect(page.locator('#status')).to_have_text('1 of 2 documents finished. 1 document needs attention.')
            nav = page.get_by_role('navigation', name='Queued documents')
            expect(nav.get_by_role('button', name=re.compile('alpha.pdf.*Retry available'))).to_be_visible()
            nav.get_by_role('button', name=re.compile('beta.pdf')).click()
            expect(page.get_by_label('Page transcript')).to_have_value('Beta only')
            expect(page.locator('#pages button')).to_have_count(1)
            export = save_file(page, 'txt', tmp_path)
            assert export.name == 'beta.txt' and export.read_text().strip() == 'Beta only'
            page.get_by_role('checkbox', name='Flow text across pages').check()
            page.get_by_role('button', name='Copy all text').click()
            assert page.evaluate('navigator.clipboard.readText()') == 'Beta only'
            start.click()
            confirm.get_by_role('button', name='Transcribe all documents', exact=True).click()
            expect(page.locator('#status')).to_have_text('1 of 1 document finished.')
            assert calls == ['Alpha first', None, 'Beta only', 'Alpha second recovered']
            nav.get_by_role('button', name=re.compile('alpha.pdf')).click()
            expect(page.locator('#ready-count')).to_have_text('2 of 2 pages transcribed')
            page.get_by_role('button', name='Copy all text').click()
            assert page.evaluate('navigator.clipboard.readText()') == 'Alpha first Alpha second recovered'
        finally:
            release.set()



def test_stopping_document_batch_preserves_current_result_and_does_not_start_next_document(browser, base_url, monkeypatch):
    entered, release = Event(), Event()
    recognized = []

    def recognize(image, *, cancel, **settings):
        recognized.append(len(recognized) + 1)
        if len(recognized) == 1:
            entered.set()
            assert release.wait(10)
        return {'text': f'Recognized page {len(recognized)}', 'confidence':98, 'note':''}

    monkeypatch.setattr(local_ocr, 'recognize', recognize)
    with browser.new_page() as page:
        try:
            open_app(page, base_url)
            choose_engine(page, 'local')
            page.locator('#files').set_input_files([pdf_book('one.pdf', 'ONE'), pdf_book('two.pdf', 'TWO')])
            review = page.get_by_role('dialog', name='Review PDF imports')
            expect(review).to_be_visible()
            for checkbox in review.get_by_label('Force OCR').all():
                checkbox.check()
            review.get_by_role('button', name='Import selected PDFs').click()
            start = page.get_by_role('button', name='Transcribe all documents', exact=True)
            start.click()
            assert entered.wait(4)
            page.get_by_role('button', name='Stop after this page', exact=True).click()
            release.set()
            expect(page.locator('#status')).to_have_text('Batch stopped. 1 of 2 documents finished.')
            expect(page.get_by_label('Page transcript')).to_have_value('Recognized page 1')
            assert recognized == [1]
            start.click()
            expect(page.locator('#status')).to_have_text('1 of 1 document finished.')
            assert recognized == [1, 2]
        finally:
            release.set()
