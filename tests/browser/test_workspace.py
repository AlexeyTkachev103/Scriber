import re
from docx import Document
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
import pytest
from .helpers import choose_engine, clear_workspace, open_app, pdf_book, photo, save_file, shot


def test_real_review_copy_format_and_export(browser, base_url, tmp_path):
    context = browser.new_context(viewport={"width": 1280, "height": 870}, accept_downloads=True,
                                  permissions=["clipboard-read", "clipboard-write"])
    with context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        open_app(page, base_url)
        shot(page, "welcome")
        choose_engine(page, "local", extra_languages=("Russian",))
        page.locator("#files").set_input_files([photo("first.heic", "FIRST PAGE Hello", "HEIF"),
                                               photo("book.tiff", "SECOND PAGE Привет", "TIFF")])
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.locator("#ready-count")).to_have_text("2 of 2 pages transcribed")
        expect(page.get_by_label("Page transcript")).to_have_value(re.compile("FIRST PAGE"))
        page.get_by_role("button", name="02 book.tiff Transcribed").click()
        expect(page.get_by_label("Page transcript")).to_have_value(re.compile("Привет"))
        page.get_by_label("Page transcript").fill("Исправлено\nwith corrected text.")
        page.get_by_role("button", name="Move page up").click()
        page.get_by_role("button", name="App settings").click()
        expect(page.get_by_role("heading", name="App settings")).to_be_focused()
        expect(page.locator("#drop")).to_be_hidden()
        page.evaluate("history.back()")
        expect(page.get_by_role("button", name="App settings")).to_be_focused()
        expect(page.get_by_role("button", name="01 book.tiff Transcribed")).to_have_attribute("aria-current", "true")
        expect(page.get_by_label("Page transcript")).to_have_value("Исправлено\nwith corrected text.")
        page.evaluate("history.forward()")
        expect(page.get_by_role("heading", name="App settings")).to_be_visible()
        page.get_by_role("button", name="Back to pages").click()
        expect(page.get_by_label("Page transcript")).to_have_value("Исправлено\nwith corrected text.")
        page.get_by_role("button", name="Copy page").click()
        expect(page.get_by_text("Page text copied.")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == "Исправлено with corrected text."
        page.get_by_role("button", name="Copy all text").click()
        expect(page.get_by_text("All transcript text copied.")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()").startswith("Исправлено with corrected text.\n\nFIRST PAGE")
        expect(page.get_by_alt_text("Original photo: book.tiff")).to_be_visible()
        shot(page, "desktop")
        assert save_file(page, "txt", tmp_path).read_text().startswith("Исправлено with corrected text.\n\f\nFIRST PAGE")
        doc = Document(save_file(page, "docx", tmp_path))
        assert doc.paragraphs[0].text == "Исправлено with corrected text."
        for mode in ("text", "searchable"):
            pdf = PdfReader(save_file(page, mode, tmp_path))
            assert len(pdf.pages) == 2 and "Исправлено" in pdf.pages[0].extract_text()
            assert "FIRST PAGE" in pdf.pages[1].extract_text()
            assert len(pdf.pages[0].images) == (1 if mode == "searchable" else 0)
        page.get_by_role("button", name="Document output", exact=True).click()
        expect(page.get_by_role("heading", name="Document output")).to_be_focused()
        expect(page.get_by_role('heading', name='Document preview')).to_be_visible()
        page.get_by_role("button", name="Scan format", exact=True).click()
        expect(page.locator("#format-status")).to_contain_text("Layout estimate applied")
        expect(page.get_by_text("Layout confidence: low", exact=False)).to_be_visible()
        with page.expect_download() as preset:
            page.get_by_role("button", name="Save preset").click()
        page.locator("#preset-file").set_input_files(preset.value.path())
        expect(page.get_by_text("Preset loaded.")).to_be_visible()
        expect(page.get_by_label("Page transcript")).to_have_value("Исправлено\nwith corrected text.")
        assert not errors, errors



def test_phone_review_tabs_dark_theme_and_no_overflow(browser, base_url):
    context = browser.new_context(viewport={"width": 375, "height": 812}, is_mobile=True,
                                  has_touch=True, reduced_motion="reduce")
    with context:
        page = context.new_page()
        open_app(page, base_url)
        page.get_by_role("button", name="Choose engine", exact=True).click()
        page.get_by_role("combobox", name="OCR engine", exact=True).select_option("local")
        page.get_by_label("Theme").select_option("dark")
        page.get_by_role("button", name="Back to pages").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.locator("#files").set_input_files([photo("photo.webp", "MOBILE PAGE", "WEBP"),
                                                photo("phone.jpg", "ANOTHER PHOTO", "JPEG")])
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.locator("#ready-count")).to_have_text("2 of 2 pages transcribed")
        expect(page.get_by_label("Page transcript")).to_be_visible()
        shot(page, "phone-transcript")
        page.get_by_role("button", name="Photo", exact=True).click()
        expect(page.get_by_alt_text("Original photo: photo.webp")).to_be_visible()
        expect(page.get_by_label("Page transcript")).to_be_hidden()
        shot(page, "phone-photo")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("button", name="Zoom").click()
        expect(page.get_by_role("dialog", name="Original photo")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog", name="Original photo")).to_be_hidden()
        page.get_by_role("button", name="Transcript", exact=True).click()
        expect(page.get_by_label("Page transcript")).to_have_value(re.compile("MOBILE PAGE"))
        page.set_viewport_size({"width": 812, "height": 375})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")



@pytest.mark.parametrize('width', [375, 1280])
def test_text_only_and_flow_across_three_scanned_images(browser, base_url, tmp_path, width):
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720, accept_downloads=True,
                          permissions=['clipboard-read', 'clipboard-write']) as page:
        calls = []
        page.on('request', lambda request: calls.append(request.url) if request.url.endswith('/api/ocr') else None)
        open_app(page, base_url)
        expect(page.get_by_role('heading', name='This scan')).to_have_count(0)
        expect(page.get_by_role('region', name='Document output')).to_have_count(0)
        expect(page.get_by_text('See document preview', exact=True)).to_have_count(0)
        mode = page.get_by_role('group', name='Transcribe as')
        document = mode.get_by_role('radio', name='Document', exact=True)
        image = mode.get_by_role('radio', name='Image to text', exact=True)
        expect(document).to_be_checked()
        expect(image).to_be_visible()
        document.press('ArrowLeft')
        expect(image).to_be_checked()
        expect(image).to_be_focused()
        choose_engine(page, 'local')
        expect(page.get_by_role('heading', name='This scan')).to_have_count(0)
        expect(page.locator('#welcome-mode').get_by_role('radio', name='Image to text')).to_be_checked()
        upload = page.get_by_role('button', name='Choose files', exact=True)
        assert mode.bounding_box()['y'] < upload.bounding_box()['y']
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        shot(page, f'welcome-modes-{width}', full_page=False)
        page.locator('#files').set_input_files([photo(f'page-{i}.png', 'Hello', 'PNG', lines=1) for i in range(1, 4)])
        expect(page.get_by_role('heading', name='This scan')).to_be_visible()
        expect(mode).to_have_count(0)
        expect(page.locator('#document-output')).to_be_hidden()
        expect(page.get_by_role('button', name='Document output')).to_have_count(0)
        page.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#ready-count')).to_have_text('3 of 3 pages transcribed')
        assert len(calls) == 3
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value('Hello')
        page.get_by_role('button', name='Copy all text').click()
        expect(page.get_by_text('All transcript text copied.')).to_be_visible()
        assert page.evaluate('navigator.clipboard.readText()') == 'Hello\n\nHello\n\nHello'
        flow = page.get_by_role('checkbox', name='Flow text across pages')
        flow.check()
        page.get_by_role('button', name='Copy all text').click()
        page.wait_for_function("async () => (await navigator.clipboard.readText()) === 'Hello Hello Hello'")
        page.get_by_role('button', name='Copy page').click()
        expect(page.get_by_text('Page text copied.')).to_be_visible()
        assert page.evaluate('navigator.clipboard.readText()') == 'Hello'
        page.get_by_role('button', name='Download…').click()
        expect(page.get_by_role('combobox', name='File type')).to_have_count(0)
        expect(page.get_by_text('Plain text (.txt) from 3 pages', exact=False)).to_be_visible()
        with page.expect_download() as downloaded:
            page.get_by_role('button', name='Download', exact=True).click()
        path = tmp_path / downloaded.value.suggested_filename
        downloaded.value.save_as(path)
        assert path.suffix == '.txt' and path.read_text() == 'Hello Hello Hello\n'
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.locator('#toolbar').scroll_into_view_if_needed()
        shot(page, f'text-only-{width}', full_page=False)

        transcript.fill('Edited')
        page.get_by_role('button', name='Move page down').click()
        page.get_by_role('button', name='Copy all text').click()
        page.wait_for_function("async () => (await navigator.clipboard.readText()) === 'Hello Edited Hello'")
        assert len(calls) == 3
        clear_workspace(page)
        expect(page.locator('#scan-settings')).to_be_hidden()
        expect(page.locator('#document-output')).to_be_hidden()
        expect(page.locator('#document-preview')).to_be_empty()
        expect(image).to_be_checked()



def test_english_example_flows_across_pages_and_keeps_edits(browser, base_url):
    with browser.new_page(permissions=['clipboard-read', 'clipboard-write']) as page:
        calls = []
        page.on('request', lambda request: calls.append(request.url) if request.method == 'POST' else None)
        open_app(page, base_url)
        page.get_by_role('button', name='Load example', exact=True).click()
        row = page.get_by_role('button', name='01 structure-demo-en.png Ready to scan')
        expect(row).to_be_focused()
        expect(page.get_by_alt_text('Original photo: structure-demo-en.png')).to_be_visible()
        expect(page.get_by_role('button', name='02 structure-demo-en-2.png Ready to scan')).to_be_visible()
        expect(page.get_by_role('button', name='03 structure-demo-en-3.png Ready to scan')).to_be_visible()
        expect(page.locator('#ready-count')).to_have_text('0 of 3 pages transcribed')
        expect(page.get_by_role('group', name='Transcribe as')).to_have_count(0)
        expect(page.locator('#engine')).to_have_value('')
        assert not calls
        choose_engine(page, 'local')
        page.get_by_role('checkbox', name='Headings and page headers').check()
        page.get_by_role('button', name='Transcribe', exact=True).click()
        expect(page.locator('#ready-count')).to_have_text('3 of 3 pages transcribed')
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value(re.compile('Garden field notes.*Bring a tape measure.*Lettuce', re.DOTALL))
        proof = page.get_by_role('region', name='Document preview', exact=True)
        expect(proof).to_have_attribute('data-source', 'transcript')
        expect(page.locator('#document-preview-source')).to_have_text('Page 1 · structure-demo-en.png')
        transcript.fill('## Edited field notes\n\nA correction to the garden measurements.')
        expect(proof.get_by_role('heading', name='Edited field notes')).to_be_visible()
        expect(proof.get_by_text('A correction to the garden measurements.')).to_be_visible()

        head, tail = 'To compare the two beds, measure', 'both from the inside edge of the frame.'
        copy = page.get_by_role('button', name='Copy all text')
        copy.click()
        expect(page.get_by_text('All transcript text copied.')).to_be_visible()
        assert f'{head}\n\n{tail}' in page.evaluate('navigator.clipboard.readText()')
        flow = page.get_by_role('checkbox', name='Flow text across pages')
        flow.check()
        copy.click()
        joined = f'{head} {tail}'
        page.wait_for_function('async sentence => (await navigator.clipboard.readText()).includes(sentence)', arg=joined)
        expect(proof).to_have_attribute('data-source', 'flow')
        expect(proof.get_by_text(joined, exact=False)).to_be_visible()
        expect(proof.get_by_role('heading', name='Edited field notes')).to_be_visible()
        expect(transcript).to_have_value('## Edited field notes\n\nA correction to the garden measurements.')

        page.get_by_role('button', name='Load example', exact=True).click()
        expect(page.get_by_role('button', name='04 structure-demo-en.png Ready to scan')).to_be_focused()
        expect(page.locator('#ready-count')).to_have_text('3 of 6 pages transcribed')
        expect(transcript).to_have_value('## Edited field notes\n\nA correction to the garden measurements.')
        assert len([url for url in calls if url.endswith('/api/ocr')]) == 3



def test_no_meta_hides_recognition_notes_in_preview_copy_and_download(browser, base_url, tmp_path):
    with browser.new_page(permissions=['clipboard-read', 'clipboard-write'], accept_downloads=True) as page:
        original = 'See [1]. The path ends [unreadable] near the gate.'
        cleaned = 'See [1]. The path ends near the gate.'
        open_app(page, base_url)
        page.locator('#pdf-file').set_input_files(pdf_book('notes.pdf', original))
        page.get_by_role('button', name='Import pages').click()
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value(original)
        page.get_by_role('button', name='See examples', exact=True).click()
        example = page.get_by_role('region', name='No meta', exact=True)
        expect(example.get_by_text('[unreadable]', exact=False)).to_be_visible()
        expect(example.get_by_text('The path ends near the gate.', exact=False)).to_be_visible()
        page.get_by_role('dialog', name='Photo and text examples').get_by_role('button', name='Close').click()
        option = page.get_by_role('checkbox', name='No meta', exact=True)
        expect(option).not_to_be_checked()
        option.check()
        expect(transcript).to_have_value(original)
        page.get_by_role('button', name='Preview', exact=True).click()
        preview = page.get_by_role('region', name='Formatted transcript preview')
        expect(preview).to_have_text(cleaned)
        page.get_by_role('button', name='Copy all text').click()
        assert page.evaluate('navigator.clipboard.readText()') == cleaned
        assert save_file(page, 'txt', tmp_path).read_text().strip() == cleaned
        option.uncheck()
        expect(preview).to_have_text(original)
