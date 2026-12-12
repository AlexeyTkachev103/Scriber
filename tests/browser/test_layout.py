import re
from threading import Event, Thread
from docx import Document
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
import pytest
from app import app
from scriber.ocr import local_ocr
from scriber.providers import local_ollama
from scriber.providers import ocr_providers
from scriber.ocr.ocr_jobs import check_cancelled
from .helpers import STRUCTURE_SAMPLE, VISION_TRANSCRIPT, choose_engine, open_app, pdf_book, photo, save_file, shot


@pytest.mark.parametrize('engine,width', [('local', 1280), ('ollama_local', 375)])
def test_cancel_layout_scan_preserves_transcript_and_preset_then_can_restart(browser, base_url, monkeypatch, engine, width):
    entered, release, completed = Event(), Event(), Event()
    calls = []
    estimate = {'page':{'margins':'narrow', 'columns':2}}

    def estimate_page(cancel=None):
        calls.append('scan')
        if len(calls) != 2:
            return estimate
        entered.set()
        try:
            if cancel is None:
                assert release.wait(10)
                return {'page':{'margins':'wide', 'columns':3}}
            assert cancel.wait(10)
            check_cancelled(cancel)
        finally:
            completed.set()

    def fake_tesseract(image, *, cancel, **settings):
        estimate_page(cancel)
        return {'text':'Unused recognition', 'confidence':96, 'note':''}

    monkeypatch.setattr(local_ocr, 'recognize', fake_tesseract)
    monkeypatch.setattr(local_ocr, 'estimate_layout', lambda result: estimate)
    monkeypatch.setattr(local_ollama, 'check_model', lambda *args, **kwargs: None)
    monkeypatch.setattr(local_ollama, 'scan_format', lambda *args: estimate_page())
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720) as page:
        page.route('**/api/ollama/models', lambda route: route.fulfill(json={'models':['vision:demo']}))
        try:
            open_app(page, base_url)
            choose_engine(page, engine)
            if engine == 'ollama_local':
                page.get_by_role('button', name='App settings').click()
                page.get_by_role('button', name='Load models').click()
                page.get_by_label('Installed vision model').select_option('vision:demo')
                page.get_by_role('button', name='Back to pages').click()
            page.locator('#files').set_input_files(pdf_book('notes.pdf', 'FIRST', 'SECOND', 'THIRD'))
            page.get_by_role('button', name='Import pages').click()
            expect(page.locator('#ready-count')).to_have_text('0 of 3 pages transcribed · 3 with PDF text')
            transcript = page.get_by_label('Page transcript')
            transcript.fill('Keep this edited text.')
            output = page.get_by_role('region', name='Document output')
            output.get_by_label('Margins', exact=True).select_option('wide')
            layout = output.get_by_role('group', name='Scan a layout')
            scan = layout.get_by_role('button', name='Scan format', exact=True)
            cancel = layout.get_by_role('button', name='Cancel layout scan', exact=True)
            expect(cancel).to_have_count(0)
            scan.click()
            expect(page.locator('#status')).to_have_text('Scanning format 2 of 3: notes.pdf · page 2')
            assert entered.wait(5)
            expect(cancel).to_be_focused()
            expect(scan).to_be_disabled()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            shot(page, f'cancel-layout-{width}', full_page=False)
            cancel.press('Enter')
            message = 'Layout scan cancelled. No layout changes applied.'
            if engine == 'ollama_local':
                message += ' The engine may still finish the request.'
            expect(layout.get_by_role('status')).to_have_text(message)
            expect(cancel).to_have_count(0)
            expect(scan).to_be_focused()
            expect(output.get_by_label('Margins', exact=True)).to_have_value('wide')
            expect(page.get_by_role('navigation', name='Document pages').get_by_text('Format estimated')).to_have_count(0)
            expect(page.locator('#ready-count')).to_have_text('0 of 3 pages transcribed · 3 with PDF text')
            expect(transcript).to_have_value('Keep this edited text.')
            assert len(calls) == 2
            if engine == 'ollama_local':
                assert not completed.is_set()
            else:
                assert completed.wait(3)
            scan.click()
            expect(layout.get_by_role('status')).to_contain_text('Layout estimate applied')
            expect(output.get_by_label('Margins', exact=True)).to_have_value('narrow')
            release.set()
            assert completed.wait(3) and len(calls) == 5
            expect(transcript).to_have_value('Keep this edited text.')
        finally:
            release.set()



def test_layout_can_cancel_during_merge_or_stop_and_apply_finished_pages(browser, base_url, monkeypatch):
    entered, release = Event(), Event()
    merge = app.view_functions['output.preset']

    def hold_first_merge():
        if not entered.is_set():
            entered.set()
            assert release.wait(10)
        return merge()

    monkeypatch.setitem(app.view_functions, 'output.preset', hold_first_merge)
    with browser.new_page() as page:
        scans = []
        page.route('**/api/scan', lambda route: scans.append(route))
        open_app(page, base_url)
        choose_engine(page, 'local')
        page.locator('#files').set_input_files([photo(f'{name}.png', name.upper(), 'PNG') for name in ('one', 'two')])
        scan = page.get_by_role('button', name='Scan format', exact=True)
        stop = page.get_by_role('button', name='Stop after this page')
        cancel = page.get_by_role('button', name='Cancel layout scan')
        margins = page.get_by_label('Margins', exact=True)
        margins.select_option('wide')
        try:
            for should_cancel in (True, False):
                with page.expect_request('**/api/scan'):
                    scan.click()
                stop.click()
                with page.expect_request('**/api/preset') as request:
                    scans.pop().fulfill(json={'pages':[{'format':{'page':{'margins':'narrow'}}}]})
                assert len(request.value.post_data_json['estimates']) == 1
                assert not scans
                if should_cancel:
                    assert entered.wait(5)
                    cancel.click()
                    expect(page.locator('#format-status')).to_have_text('Layout scan cancelled. No layout changes applied.')
                    release.set()
                    expect(margins).to_have_value('wide')
                    expect(page.get_by_role('button', name='01 one.png Ready to scan')).to_be_visible()
                else:
                    expect(page.locator('#status')).to_have_text('Stopped. 1 page scanned.')
                    expect(page.locator('#format-status')).to_contain_text('Layout estimate applied')
                    expect(margins).to_have_value('narrow')
                    expect(page.get_by_role('button', name='01 one.png Format estimated')).to_be_visible()
                    expect(page.get_by_role('button', name='02 two.png Ready to scan')).to_be_visible()
        finally:
            release.set()



def test_open_output_controls_keep_preset_errors_in_job_details(browser, base_url):
    with browser.new_page() as page:
        open_app(page, base_url)
        page.get_by_role('button', name='Load example').click()
        output = page.get_by_role("region", name="Document output")
        expect(output.get_by_role('heading', name='Document preview')).to_be_visible()
        expect(output.get_by_role('group', name='Text styles')).to_be_visible()
        expect(output.get_by_role("combobox", name="Page size")).to_have_value("A4")
        page.locator("#preset-file").set_input_files({"name": "bad.json", "mimeType": "application/json", "buffer": b"bad"})
        expect(page.get_by_role("dialog", name="Job details").get_by_text("This file is not valid JSON.")).to_be_visible()
        expect(output.get_by_text("This file is not valid JSON.")).to_have_count(0)
        page.get_by_role("button", name="Close", exact=True).click()
        expect(output.get_by_role("combobox", name="Page size")).to_have_value("A4")



def test_layout_options_use_real_ocr_without_examples_panel(browser, base_url, monkeypatch):
    seen = []
    recognize = local_ocr.recognize

    def record_settings(image, **settings):
        seen.append(settings)
        return recognize(image, **settings)

    monkeypatch.setattr(local_ocr, "recognize", record_settings)
    with browser.new_page(viewport={"width": 1200, "height": 900}) as page:
        open_app(page, base_url)
        choose_engine(page, "local")
        page.locator("#files").set_input_files(photo("sparse.jpg", "LABEL 16", "JPEG"))
        expect(page.get_by_role("heading", name="Recognition options", exact=True)).to_be_visible()
        assert page.evaluate("document.querySelector('.scan-quick').compareDocumentPosition(document.querySelector('#recognition')) & Node.DOCUMENT_POSITION_FOLLOWING")
        expect(page.locator("#profile")).to_have_value("fast")
        expect(page.locator("#quality-help")).to_contain_text("sharp, evenly lit print")
        page.get_by_role("combobox", name="Print quality").select_option("best")
        expect(page.locator("#quality-help")).to_contain_text("takes longer")
        page.get_by_role("combobox", name="Print quality").select_option("fast")
        page.get_by_role("combobox", name="Page layout").select_option("block")
        expect(page.locator("#layout-help")).to_contain_text("cropped excerpt")
        page.get_by_role('combobox', name='Page layout').select_option('sparse')
        expect(page.get_by_role('combobox', name='Page layout')).to_have_value('sparse')
        expect(page.locator('#layout-help')).to_contain_text('reading order may vary')
        page.get_by_role("checkbox", name="Try another layout if confidence is low").uncheck()
        expect(page.get_by_role('heading', name='Recognition examples')).to_have_count(0)
        expect(page.get_by_role('link', name='Download the Russian OCR sample')).to_have_count(0)
        assert page.locator('#scan-settings details').count() == 0
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.get_by_label("Page transcript")).to_have_value(re.compile("LABEL 16"))
        [settings] = seen
        assert (settings["language"], settings["layout"], settings["retry_layout"]) == ("eng", "sparse", False)



@pytest.mark.parametrize('width', [375, 1280])
def test_stacked_settings_and_live_document_preview(browser, base_url, width):
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720) as page:
        open_app(page, base_url)
        expect(page.locator('#scan-settings')).to_be_hidden()
        expect(page.locator('#document-output')).to_be_hidden()
        expect(page.get_by_text('See document preview', exact=True)).to_have_count(0)
        page.get_by_role('button', name='Load example').click()
        page.get_by_role('button', name='Document output', exact=True).click()
        expect(page.get_by_role('heading', name='Document output')).to_be_focused()
        proof = page.get_by_role('region', name='Document preview', exact=True)
        expect(proof).to_have_attribute('data-source', 'example')
        expect(proof.get_by_role('heading', name='Garden field notes')).to_be_visible()
        expect(proof.get_by_role('cell', name='Lettuce')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        shot(page, f'document-preview-{width}')
        expect(page.locator('#scan-settings')).to_be_visible()
        scan, output = page.locator('#scan-settings').bounding_box(), page.locator('#document-output').bounding_box()
        assert abs(scan['x'] - output['x']) < 1 and output['y'] >= scan['y'] + scan['height']

        margins = proof.locator('.output-paper-body')
        before_padding = margins.evaluate('node => parseFloat(getComputedStyle(node).paddingInlineStart)')
        page.get_by_label('Margins', exact=True).select_option('wide')
        expect(page.locator('#page-margins')).to_have_value('wide')
        page.wait_for_function("n => parseFloat(getComputedStyle(document.querySelector('.output-paper-body')).paddingInlineStart) > n", arg=before_padding)
        page.get_by_label('Orientation', exact=True).select_option('landscape')
        page.get_by_label('Columns', exact=True).select_option('2')
        expect(proof.locator('.output-paper-columns')).to_have_css('column-count', '2')
        page.get_by_label('Font family', exact=True).select_option('serif')
        sample = proof.locator('.preview-body').first
        expect(sample).to_have_css('font-family', re.compile('Liberation Serif'))
        assert page.evaluate('async () => (await document.fonts.load(\'16px "Liberation Serif"\')).length') == 1
        before_font = sample.evaluate('node => parseFloat(getComputedStyle(node).fontSize)')
        page.get_by_label('Body size (pt)', exact=True).fill('18')
        page.wait_for_function("n => parseFloat(getComputedStyle(document.querySelector('.output-paper .preview-body')).fontSize) > n", arg=before_font)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')



@pytest.mark.parametrize('width', [375, 1280])
def test_preset_examples_gap_ruler_and_scan_control_alignment(browser, base_url, tmp_path, width):
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720, accept_downloads=True) as page:
        open_app(page, base_url)
        page.get_by_role('button', name='Load example').click()
        page.get_by_role('button', name='Document output', exact=True).click()
        output = page.get_by_role('region', name='Document output')
        chooser = output.get_by_role('group', name='Try a preset')
        scan_layout = output.get_by_role('group', name='Scan a layout')
        expect(scan_layout.get_by_text('It doesn’t transcribe pages or change your text.', exact=False)).to_be_visible()
        assert scan_layout.bounding_box()['y'] < chooser.bounding_box()['y']
        gap = output.get_by_label('Column gap', exact=True)
        columns = output.get_by_label('Columns', exact=True)
        expect(gap).to_be_disabled()
        expect(output.get_by_text('Available with two or three columns.')).to_be_visible()
        ruler = output.locator('.output-column-ruler')
        expect(ruler).to_have_count(0)
        article = chooser.get_by_role('button', name='Two-column article', exact=True)
        article.click()
        expect(article).to_have_attribute('aria-pressed', 'true')
        expect(columns).to_have_value('2')
        expect(gap).to_have_value('large')
        expect(gap).to_be_enabled()
        expect(output.locator('.output-paper-columns')).to_have_css('column-count', '2')
        expect(ruler.locator('span')).to_have_count(2)
        expect(output.get_by_text('36 pt between columns.', exact=False)).to_be_visible()
        largest = ruler.evaluate('ruler => parseFloat(getComputedStyle(ruler).gap)')
        assert largest > 12
        gap.select_option('small')
        expect(article).to_have_attribute('aria-pressed', 'false')
        expect(output.get_by_text('12 pt between columns.', exact=False)).to_be_visible()
        ruler_geometry = """ruler => {
          const [a,b] = [...ruler.children].map(element => element.getBoundingClientRect());
          const columns = ruler.nextElementSibling;
          return [b.left - a.right, parseFloat(getComputedStyle(columns).columnGap)];
        }"""
        page.wait_for_function("n => parseFloat(getComputedStyle(document.querySelector('.output-column-ruler')).gap) < n * .5", arg=largest)
        visual, computed = ruler.evaluate(ruler_geometry)
        assert visual < largest * .5 and visual == pytest.approx(computed, abs=.2)
        columns.select_option('3')
        expect(ruler.locator('span')).to_have_count(3)
        gap.select_option('large')
        page.wait_for_function("n => Math.abs(parseFloat(getComputedStyle(document.querySelector('.output-column-ruler')).gap) - n) < .2", arg=largest)
        shot(page, f'column-gap-{width}')

        with page.expect_download() as downloaded:
            output.get_by_role('button', name='Save preset', exact=True).click()
        path = tmp_path / 'saved-preset.json'
        downloaded.value.save_as(path)
        chooser.get_by_role('button', name='Wide-margin notes', exact=True).click()
        expect(columns).to_have_value('1')
        expect(gap).to_be_disabled()
        expect(ruler).to_have_count(0)
        page.locator('#preset-file').set_input_files(path)
        expect(columns).to_have_value('3')
        expect(gap).to_have_value('large')
        expect(ruler.locator('span')).to_have_count(3)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')

        choose_engine(page, 'ollama_local')
        scan_box = output.get_by_role('button', name='Scan format').bounding_box()
        passes_box = output.get_by_role('combobox', name='Scan passes').bounding_box()
        assert abs(scan_box['y'] + scan_box['height'] - passes_box['y'] - passes_box['height']) < 1



def test_real_tesseract_can_review_hyphens_and_suggest_headings(browser, base_url):
    with browser.new_page() as page:
        open_app(page, base_url)
        choose_engine(page, 'local', extra_languages=('Russian',))
        page.locator('#files').set_input_files(STRUCTURE_SAMPLE)
        page.get_by_role('checkbox', name='English', exact=True).uncheck()
        page.get_by_role('checkbox', name='Join words split at line ends').check()
        page.get_by_role('checkbox', name='Headings and page headers').check()
        expect(page.get_by_role('checkbox', name='Tables', exact=True)).to_be_disabled()
        expect(page.get_by_role('checkbox', name='Formulas')).to_be_disabled()
        page.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.get_by_label('Page transcript')).to_have_value(re.compile('психолого-педагогическую подготовку'))
        page.get_by_role('button', name='Preview', exact=True).click()
        preview = page.get_by_role('region', name='Formatted transcript preview')
        expect(preview.get_by_role('heading', name='Практическое занятие')).to_be_visible()
        preview.get_by_role('button', name='Joined words (2)', exact=True).click()
        expect(preview.get_by_role('region', name='Joined words to check')).to_be_focused()
        expect(preview.get_by_role('heading', name='2 joined words to check')).to_be_visible()
        preview.get_by_role('button', name='Keep hyphen in научно-технический').click()
        expect(preview.get_by_text('научно-технический текст', exact=False)).to_be_visible()
        expect(preview.get_by_role('heading', name='1 joined word to check')).to_be_visible()
        page.get_by_role('button', name='Preview', exact=True).click()
        expect(page.get_by_label('Page transcript')).to_have_value(re.compile('научно-технический текст'))



@pytest.mark.parametrize('width', [375, 1280])
def test_vision_document_preview_and_checkpoints(browser, base_url, tmp_path, monkeypatch, width):
    calls = []
    monkeypatch.setenv('OPENAI_API_KEY', 'configured-fake-key')

    def fake_vision(config, image, hint, *, probe, structure):
        assert not probe
        calls.append((hint, structure, image.size))
        return VISION_TRANSCRIPT

    monkeypatch.setattr(ocr_providers, 'transcribe', fake_vision)
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720,
                          permissions=['clipboard-read', 'clipboard-write'], accept_downloads=True) as page:
        math_requests = []
        page.on('request', lambda request: math_requests.append(request.url) if 'katex' in request.url else None)
        open_app(page, base_url)
        choose_engine(page, 'openai', extra_languages=('Russian',))
        page.locator('#files').set_input_files(STRUCTURE_SAMPLE)
        for name in ('Headings and page headers', 'Tables', 'Formulas', 'Join words split at line ends'):
            page.get_by_role('checkbox', name=name, exact=True).check()
        page.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.get_by_role('dialog', name='Send these images to OpenAI (GPT)?')).to_be_visible()
        assert not calls
        page.get_by_role('button', name='Send and transcribe').click()
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value(re.compile('психолого-педагогическую подготовку'))
        [(hint, instruction, source_size)] = calls
        assert hint == 'English, Russian' and source_size == (1680, 1000)
        assert 'pipe-delimited' in instruction and '## for section headings' in instruction and '$$ formula $$' in instruction
        assert not math_requests

        page.get_by_role('button', name='Preview', exact=True).click()
        preview = page.get_by_role('region', name='Formatted transcript preview')
        markers = preview.get_by_role('navigation', name='Detected fragments')
        markers.get_by_role('button', name='Heading 1').click()
        expect(preview.get_by_role('heading', name='Практическое занятие')).to_be_focused()
        expect(markers.get_by_role('button', name='Page header 1')).to_be_visible()
        expect(preview.get_by_role('columnheader', name='Раздел')).to_be_visible()
        expect(preview.get_by_role('cell', name='Введение')).to_be_visible()
        markers.get_by_role('button', name='Formula 1', exact=True).click()
        formulas = preview.locator('figure.preview-formula')
        expect(formulas.nth(0).locator('math')).to_be_visible()
        expect(formulas.nth(0).locator('math msup')).to_have_count(3)
        expect(formulas.nth(1).locator('math mfrac')).to_be_visible()
        expect(formulas.nth(1).locator('math msqrt msub')).to_be_visible()
        expect(formulas.nth(2).locator('code')).to_have_text(r'\frac{1}{')
        expect(formulas.nth(2).locator('figcaption')).to_have_text('Formula · source text')
        expect(formulas.nth(3).locator('math msup')).to_have_count(3)
        assert math_requests == [f'{base_url}/static/vendor/katex/katex.mjs']
        shot(page, f'structure-preview-{width}')
        if width < 720:
            page.get_by_role('button', name='Photo', exact=True).click()
            expect(preview).to_be_hidden()
            expect(page.get_by_alt_text(f'Original photo: {STRUCTURE_SAMPLE.name}')).to_be_visible()
            page.get_by_role('button', name='Transcript', exact=True).click()
            expect(preview).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')

        preview.get_by_role('button', name='Keep hyphen in научно-технический').click()
        page.get_by_role('button', name='Copy all text').click()
        expect(page.get_by_text('Page text copied.')).to_be_visible()
        copied = page.evaluate('navigator.clipboard.readText()')
        assert 'подготовку' in copied and 'научно-технический' in copied
        assert 'Раздел\tСтраницы' in copied and 'x^2 + y^2 = r^2' in copied and '$$' not in copied
        document = Document(save_file(page, 'docx', tmp_path))
        assert document.tables[0].rows[1].cells[0].text == 'Введение'
        assert len(document._element.xpath('.//m:oMath[1]//m:sSup')) >= 3
        pdf = PdfReader(save_file(page, 'text', tmp_path))
        extracted = pdf.pages[0].extract_text()
        assert all(symbol not in extracted for symbol in ('$$', '##', '**', '\\sqrt'))
        assert 'Практическое занятие' in extracted and 'Введение' in extracted

        page.get_by_role('button', name='Preview', exact=True).click()
        expect(transcript).to_have_value(re.compile(r'\$\$ x\^2 \+ y\^2 = r\^2 \$\$'))
        transcript.fill(transcript.input_value().replace('x^2 + y^2', 'x^3 + y^2', 1))
        page.get_by_role('button', name='Preview', exact=True).click()
        expect(formulas.nth(0).locator('math msup mn').first).to_have_text('3')
