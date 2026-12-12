import re
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
from scriber.providers import local_ollama
from scriber.providers import ocr_providers
from .helpers import open_app, pdf_book, photo, shot


def test_transcribe_then_translate_with_separate_cloud_model(browser, base_url, monkeypatch, tmp_path):
    seen_ocr, seen_translation = [], []
    pending_ocr = iter(["FIRST", "SECOND", None, "THIRD"])
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-translation-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "ocr/default")
    monkeypatch.setattr(local_ollama, 'models', lambda: ['vision:local'])
    monkeypatch.setattr(local_ollama, 'check_model', lambda model, *, vision: None)

    def fake_ocr(image, model, prompt, hint):
        assert model == 'vision:local'
        text = next(pending_ocr)
        seen_ocr.append(text)
        if text is None:
            raise RuntimeError('Simulated OCR failure')
        return text

    def fake_translation(config, prompt, text, *, model):
        assert config.label == 'OpenRouter' and config.model == 'ocr/default'
        assert model == 'text/translation-model' and 'English' in prompt and 'Spanish' in prompt
        seen_translation.append(text.strip())
        return {'FIRST':'Primera', 'SECOND':'Segunda', 'THIRD':'Tercera', 'UPDATED':'Actualizada'}[text.strip()]

    monkeypatch.setattr(local_ollama, 'transcribe', fake_ocr)
    monkeypatch.setattr(ocr_providers, 'translate', fake_translation)
    with browser.new_context(viewport={'width': 1280, 'height': 850}, accept_downloads=True,
                             permissions=['clipboard-read', 'clipboard-write']) as context:
        page = context.new_page()
        open_app(page, base_url)
        page.get_by_role('radio', name='Transcribe and Translate').check()
        expect(page.get_by_role('region', name='Translation', exact=True)).to_have_count(0)
        page.get_by_role('button', name='App settings').click()
        page.get_by_role('combobox', name='OCR engine', exact=True).select_option('ollama_local')
        page.get_by_role('button', name='Load models', exact=True).click()
        expect(page.get_by_label('Installed vision model')).to_have_value('vision:local')
        page.get_by_label('Translation provider').select_option('openrouter')
        page.get_by_label('Translation model ID').fill('text/translation-model')
        page.get_by_role('button', name='Save translation settings').click()
        expect(page.locator('#translation-save-status')).to_have_text('Translation settings saved in this browser.')
        expect(page.get_by_role('combobox', name='OCR engine', exact=True)).to_have_value('ollama_local')
        assert page.evaluate('JSON.parse(localStorage.getItem("scriber-translation-settings-v1"))') == {
            'engine':'openrouter', 'model':'text/translation-model'}
        assert not page.evaluate('localStorage.getItem("scriber-ocr-settings-v1")')
        shot(page, 'translation-settings-1280')
        page.get_by_role('button', name='Back to pages').click()
        scan = photo('scan.png', 'PHOTO', 'PNG')
        page.locator('#files').set_input_files(pdf_book('chapter.pdf', 'WRONG PDF TEXT', scan, scan))
        page.get_by_role('button', name='Import pages').click()
        expect(page.locator('#ready-count')).to_have_text('0 of 3 pages transcribed · 1 with PDF text')
        expect(page.get_by_role('group', name='Transcribe as')).to_have_count(0)
        page.get_by_label('Translate from').select_option('en')
        page.get_by_label('Translate to').select_option('es')
        start = page.get_by_role('button', name='Transcribe and Translate', exact=True)
        start.click()
        page.get_by_role('dialog', name='Replace existing text?').get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#ready-count')).to_have_text('2 of 3 pages transcribed')
        expect(start).to_be_enabled()
        assert not seen_translation and seen_ocr == ['FIRST', 'SECOND', None]
        start.click()
        consent = page.get_by_role('dialog', name='Send transcript text to OpenRouter?')
        expect(consent).to_be_visible()
        expect(consent.get_by_text('No images or PDFs will be sent.', exact=False)).to_be_visible()
        assert not seen_translation and seen_ocr == ['FIRST', 'SECOND', None, 'THIRD']
        consent.get_by_role('button', name='Cancel', exact=True).click()
        expect(page.locator('#ready-count')).to_have_text('3 of 3 pages transcribed')
        assert not seen_translation
        page.get_by_role('button', name='Translate pages', exact=True).click()
        consent.get_by_role('button', name='Send and translate').click()
        expect(page.locator('#translation-count')).to_have_text('3 of 3 pages with text translated')
        assert seen_translation == ['FIRST', 'SECOND', 'THIRD']
        expect(page.get_by_label('Page transcript')).to_have_value(re.compile('FIRST'))
        editable = page.get_by_label('Page translation')
        expect(editable).to_have_value('Primera')
        editable.fill('Primera revisada')
        page.get_by_role('button', name='Copy all translations').click()
        assert page.evaluate('navigator.clipboard.readText()') == 'Primera revisada\n\nSegunda\n\nTercera'
        with page.expect_download() as downloaded:
            page.get_by_role('button', name='Download translation TXT').click()
        path = tmp_path / downloaded.value.suggested_filename
        downloaded.value.save_as(path)
        assert path.name == 'scriber-translation-es.txt' and path.read_text() == 'Primera revisada\n\nSegunda\n\nTercera'
        page.get_by_label('Page transcript').fill('UPDATED')
        expect(page.get_by_text('The transcript or settings changed.', exact=False)).to_be_visible()
        expect(page.locator('#translation-count')).to_have_text('2 of 3 pages with text translated')
        page.get_by_role('button', name='Translate pages', exact=True).click()
        consent.get_by_role('button', name='Send and translate').click()
        expect(editable).to_have_value('Actualizada')
        assert seen_translation[-1] == 'UPDATED' and len(seen_translation) == 4 and len(seen_ocr) == 4
        shot(page, 'translation-review-1280')



def test_local_translation_can_cancel_retry_and_keep_completed_pages_on_mobile(browser, base_url, monkeypatch):
    entered, release, completed = Event(), Event(), Event()
    seen = []
    monkeypatch.setattr(local_ollama, 'models', lambda: ['small:text'])

    def fake_translation(model, prompt, text):
        assert model == 'small:text' and 'French' in prompt and 'Detect the source language' in prompt
        text = text.strip()
        seen.append(text)
        if len(seen) == 2:
            entered.set()
            try:
                assert release.wait(12)
                return 'Résultat tardif'
            finally:
                completed.set()
        if text == 'THIRD' and seen.count('THIRD') == 1:
            raise RuntimeError('Simulated translation failure')
        return {'FIRST':'Premier', 'SECOND':'Deuxième', 'THIRD':'Troisième'}[text]

    monkeypatch.setattr(local_ollama, 'translate', fake_translation)
    with browser.new_page(viewport={'width': 375, 'height': 820}, is_mobile=True, has_touch=True) as page:
        try:
            open_app(page, base_url)
            group = page.get_by_role('group', name='Transcribe as')
            assert len(set(group.get_by_role('radio').evaluate_all('(nodes) => nodes.map(n => n.closest("label").offsetTop)'))) == 1
            shot(page, 'translation-home-375')
            page.get_by_role('button', name='App settings').click()
            page.get_by_label('Translation provider').select_option('ollama_local')
            page.get_by_role('button', name='Load translation models').click()
            expect(page.get_by_label('Installed translation model')).to_have_value('small:text')
            page.get_by_role('button', name='Save translation settings').click()
            page.reload(wait_until='networkidle')
            expect(page.get_by_label('Translation provider')).to_have_value('ollama_local')
            expect(page.get_by_label('Installed translation model')).to_have_value('small:text')
            expect(page.get_by_role('combobox', name='OCR engine', exact=True)).to_have_value('')
            page.get_by_role('button', name='Back to pages').click()
            page.get_by_role('radio', name='Transcribe and Translate').check()
            page.locator('#files').set_input_files(pdf_book('chapter.pdf', 'FIRST', 'SECOND', 'THIRD'))
            page.get_by_role('button', name='Import pages').click()
            expect(page.locator('#ready-count')).to_have_text('0 of 3 pages transcribed · 3 with PDF text')
            expect(page.get_by_label('Translate from')).to_have_value('auto')
            page.get_by_label('Translate to').select_option('fr')
            start = page.get_by_role('button', name='Translate pages', exact=True)
            start.click()
            expect(page.locator('#status')).to_contain_text('Step 2 of 2 · Translating 2 of 3')
            assert entered.wait(4)
            expect(page.get_by_label('Translate to')).to_be_disabled()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.get_by_role('button', name='Cancel now').click()
            expect(page.locator('#status')).to_contain_text('Translation cancelled. 1 page translated.')
            expect(page.get_by_label('Page translation')).to_have_value('Premier')
            assert not completed.is_set()
            start.click()
            expect(page.locator('#translation-count')).to_have_text('2 of 3 pages with text translated')
            release.set()
            assert completed.wait(4)
            page.get_by_role('button', name='02 chapter.pdf · page 2 Translated').click()
            expect(page.get_by_label('Page translation')).to_have_value('Deuxième')
            page.get_by_role('button', name='Retry translation', exact=True).click()
            expect(page.locator('#translation-count')).to_have_text('3 of 3 pages with text translated')
            assert seen == ['FIRST', 'SECOND', 'SECOND', 'THIRD', 'THIRD']
            expect(page.get_by_label('Page transcript')).to_have_value(re.compile('SECOND'))
            shot(page, 'translation-review-375')
        finally:
            release.set()



def test_multi_pdf_ocr_stays_available_in_translation_mode_without_translation_setup(browser, base_url, monkeypatch):
    recognized, translations = [], []
    monkeypatch.setenv('OPENROUTER_API_KEY', 'configured-fake-translation-key')
    monkeypatch.setattr(local_ollama, 'models', lambda: ['vision:local'])
    monkeypatch.setattr(local_ollama, 'check_model', lambda model, *, vision: None)

    def recognize(image, model, prompt, hint):
        recognized.append(model)
        return f'New OCR text {len(recognized)}'

    monkeypatch.setattr(local_ollama, 'transcribe', recognize)
    with browser.new_page(viewport={'width': 375, 'height': 850}, is_mobile=True) as page:
        page.on('request', lambda request: translations.append(request.url) if request.url.endswith('/api/translate') else None)
        open_app(page, base_url)
        page.get_by_role('radio', name='Transcribe and Translate').check()
        page.locator('#pdf-file').set_input_files([pdf_book('alpha.pdf', 'PREVIEW ALPHA'), pdf_book('beta.pdf', 'PREVIEW BETA')])
        page.get_by_role('button', name='Import selected PDFs').click()
        expect(page.locator('#status')).to_have_text('2 of 2 PDFs imported.')
        batch = page.get_by_role('button', name='Transcribe all documents', exact=True)
        expect(batch).to_be_disabled()
        expect(page.locator('#ocr-blocked')).to_have_text('Choose an OCR engine before transcribing.')
        page.get_by_role('button', name='Choose engine', exact=True).click()
        page.get_by_role('combobox', name='OCR engine').select_option('ollama_local')
        page.get_by_role('button', name='Back to pages').click()
        expect(batch).to_be_disabled()
        expect(page.locator('#ocr-blocked')).to_have_text('Choose an installed Ollama vision model in App settings.')
        page.get_by_role('button', name='OCR setup', exact=True).click()
        expect(page.get_by_role('button', name='Load models', exact=True)).to_be_focused()
        page.get_by_role('button', name='Load models', exact=True).click()
        expect(page.get_by_label('Installed vision model')).to_have_value('vision:local')
        page.get_by_role('button', name='Back to pages').click()
        expect(page.locator('#ocr-blocked')).to_be_hidden()
        expect(page.locator('#translation-hint')).to_contain_text('You can still transcribe without translating.')
        one = page.get_by_role('button', name='Transcribe this document', exact=True)
        expect(one).to_be_enabled()
        expect(batch).to_be_enabled()
        replace = page.get_by_role('dialog', name='Replace existing text?')
        one.click()
        replace.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.get_by_label('Page transcript')).to_have_value('New OCR text 1')
        assert recognized == ['vision:local'] and not translations

        page.get_by_role('button', name='Configure translation engine').click()
        page.get_by_label('Translation provider').select_option('openrouter')
        page.get_by_role('button', name='Back to pages').click()
        expect(page.locator('#translation-hint')).to_contain_text('Choose a target language.')
        expect(batch).to_be_enabled()
        batch.click()
        replace.get_by_role('button', name='Transcribe all documents', exact=True).click()
        expect(page.locator('#status')).to_have_text('1 of 1 document finished.')
        page.get_by_role('navigation', name='Queued documents').get_by_role('button', name=re.compile('beta.pdf')).click()
        expect(page.get_by_label('Page transcript')).to_have_value('New OCR text 2')
        assert recognized == ['vision:local', 'vision:local'] and not translations
        page.get_by_label('Translate to').select_option('es')
        expect(page.get_by_role('button', name='Transcribe and Translate all documents', exact=True)).to_be_enabled()



def test_translation_batch_asks_both_remote_approvals_before_first_page(browser, base_url, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'configured-fake-ocr-key')
    monkeypatch.setenv('OPENROUTER_API_KEY', 'configured-fake-translation-key')
    with browser.new_page(viewport={'width': 1280, 'height': 840}) as page:
        calls = []
        responses = iter(['FIRST', 'SECOND', 'THIRD'])

        def ocr(route):
            assert b'cloud_consent"\r\n\r\ntrue' in route.request.post_data_buffer
            text = next(responses)
            calls.append(('ocr', text))
            route.fulfill(json={'pages': [{'text':text}]})

        def translate(route):
            body = route.request.post_data_json
            assert body['cloud_consent'] is True and not {'files', 'image', 'pdf'} & body.keys()
            calls.append(('translate', body['text']))
            route.fulfill(json={'text':f"Translated {body['text']}"})

        page.route('**/api/ocr', ocr)
        page.route('**/api/translate', translate)
        open_app(page, base_url)
        page.get_by_role('radio', name='Transcribe and Translate').check()
        page.get_by_role('button', name='App settings').click()
        page.get_by_role('combobox', name='OCR engine').select_option('openai')
        page.get_by_label('Translation provider').select_option('openrouter')
        page.get_by_role('button', name='Back to pages').click()
        page.locator('#files').set_input_files([pdf_book('first.pdf', 'One', 'Two'), pdf_book('second.pdf', 'Three')])
        review = page.get_by_role('dialog', name='Review PDF imports')
        for name in ('first.pdf', 'second.pdf'):
            review.get_by_role('group', name=name).get_by_label('Force OCR').check()
        review.get_by_role('button', name='Import selected PDFs').click()
        expect(page.locator('#status')).to_have_text('2 of 2 PDFs imported.')
        page.get_by_label('Translate to').select_option('es')
        start = page.get_by_role('button', name='Transcribe and Translate all documents', exact=True)
        start.click()
        page.get_by_role('button', name='Allow OCR').click()
        consent = page.get_by_role('dialog', name='Send transcript text to OpenRouter?')
        expect(consent).to_be_visible()
        assert calls == []
        consent.get_by_role('button', name='Cancel', exact=True).click()
        expect(page.locator('#status')).to_have_text('Batch not started.')
        assert calls == []
        start.click()
        page.get_by_role('button', name='Allow OCR').click()
        consent.get_by_role('button', name='Allow translation').click()
        expect(page.locator('#status')).to_have_text('2 of 2 documents finished.')
        assert calls == [('ocr','FIRST'), ('ocr','SECOND'), ('translate','FIRST'), ('translate','SECOND'),
                         ('ocr','THIRD'), ('translate','THIRD')]
        expect(page.get_by_label('Page translation')).to_have_value('Translated FIRST')
        page.get_by_role('navigation', name='Queued documents').get_by_role('button', name=re.compile('second.pdf')).click()
        expect(page.get_by_label('Page translation')).to_have_value('Translated THIRD')
