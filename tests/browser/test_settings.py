from playwright.sync_api import expect, sync_playwright
import pytest
from scriber.ocr import local_ocr
from .helpers import choose_engine, open_app, pdf_book, photo, running_server, shot


def test_save_ocr_settings_are_private_and_restored_only_after_save(browser, base_url, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "configured-fake-key")
    with browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True) as page:
        calls = []
        page.on("request", lambda request: calls.append(request.url) if request.method == "POST" else None)
        open_app(page, base_url)
        page.get_by_role("button", name="App settings").click()
        engine = page.get_by_role("combobox", name="OCR engine", exact=True)
        save = page.get_by_role("button", name="Save settings", exact=True)
        engine.select_option("openai")
        save.click()
        expect(page.locator('#ocr-save-status')).to_have_text('OCR settings saved in this browser.')
        engine.select_option('ollama_local')
        expect(page.locator('#ocr-save-status')).to_contain_text('Save your OCR settings')
        page.reload()
        expect(engine).to_have_value("openai")

        with browser.new_page() as other_profile:
            open_app(other_profile, base_url)
            expect(other_profile.locator("#engine")).to_have_value("")

        page.get_by_role("button", name="Back to pages").click()
        expect(page.get_by_role("heading", name="Add pages to transcribe")).to_be_visible()
        page.locator("#files").set_input_files(photo("photo.png", "PRIVATE PAGE", "PNG"))
        page.get_by_role("button", name="Transcribe", exact=True).click()
        expect(page.get_by_role("dialog", name="Send these images to OpenAI (GPT)?")).to_be_visible()
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert not calls

        page.get_by_role("button", name="App settings").click()
        engine.select_option("")
        save.click()
        expect(page.locator('#ocr-save-status')).to_have_text('OCR settings saved without a default engine.')
        open_app(page, base_url)
        expect(page.locator("#engine")).to_have_value("")



def test_ocr_engine_choice_still_works_with_blocked_storage(browser, base_url):
    with browser.new_page() as page:
        page.add_init_script("""Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Storage blocked', 'SecurityError'); }
        });""")
        open_app(page, base_url)
        page.get_by_role("button", name="App settings").click()
        page.get_by_role("combobox", name="OCR engine", exact=True).select_option("ollama_local")
        page.get_by_role("button", name="Save settings").click()
        expect(page.locator('#ocr-save-status')).to_have_text('Could not save OCR settings in this browser.')
        page.get_by_role("button", name="Back to pages").click()
        expect(page.get_by_role("heading", name="Add pages to transcribe")).to_be_visible()
        open_app(page, base_url)



def test_saved_ocr_defaults_survive_server_restart_on_same_origin(browser):
    with browser.new_page() as page:
        with running_server() as origin:
            open_app(page, origin)
            choose_engine(page, 'local', extra_languages=('Russian',))
            page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
            page.get_by_label('Page layout').select_option('sparse')
            page.get_by_label('Print quality').select_option('best')
            page.get_by_role('checkbox', name='Improve photo contrast').uncheck()
            for name in ('Join words split at line ends', 'Keep original line breaks', 'Flow text across pages',
                         'Headings and page headers', 'Detect writing system'):
                page.get_by_role('checkbox', name=name, exact=True).check()
            page.get_by_role('checkbox', name='Try another layout if confidence is low').uncheck()
            page.get_by_role('button', name='Save as defaults').click()
            expect(page.locator('#scan-save-status')).to_have_text('OCR settings saved in this browser.')
            page.get_by_label('Page layout').select_option('block')  # Unsaved one-off change.
            page.goto('about:blank')
        with running_server(int(origin.rsplit(':', 1)[1])) as restarted:
            assert origin == restarted
            page.goto(restarted, wait_until='networkidle')
            expect(page.locator('#engine')).to_have_value('local')
            expect(page.get_by_role('heading', name='Add pages to transcribe')).to_be_visible()
            expect(page.locator('#scan-settings')).to_be_hidden()
            page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
            expect(page.get_by_label('Page layout')).to_have_value('sparse')
            expect(page.get_by_label('Print quality')).to_have_value('best')
            for name in ('English', 'Russian', 'Join words split at line ends', 'Keep original line breaks',
                         'Flow text across pages', 'Headings and page headers', 'Detect writing system'):
                expect(page.get_by_role('checkbox', name=name, exact=True)).to_be_checked()
            for name in ('Improve photo contrast', 'Try another layout if confidence is low'):
                expect(page.get_by_role('checkbox', name=name, exact=True)).not_to_be_checked()



def test_saved_local_ollama_model_and_prompts_are_revalidated(browser, base_url):
    models = ['first:local', 'second:local']
    with browser.new_page() as page:
        calls = []
        page.on('request', lambda request: calls.append(request.url) if request.method == 'POST' else None)
        page.route('**/api/ollama/models', lambda route: route.fulfill(json={'models':models}))
        open_app(page, base_url)
        choose_engine(page, 'ollama_local')
        page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
        page.get_by_label('Structured transcription').fill('Read the original chart carefully.')
        page.get_by_role('checkbox', name='Tables', exact=True).check()
        page.get_by_role('button', name='App settings').click()
        page.get_by_role('button', name='Load models').click()
        page.get_by_label('Installed vision model').select_option('second:local')
        page.get_by_role('button', name='Save settings', exact=True).click()
        expect(page.locator('#ocr-save-status')).to_have_text('OCR settings saved in this browser.')
        calls.clear()
        page.reload()
        expect(page.get_by_label('Installed vision model')).to_have_value('second:local')
        assert calls == [f'{base_url}/api/ollama/models']
        page.get_by_role('button', name='Back to pages').click()
        page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
        expect(page.get_by_label('Structured transcription')).to_have_value('Read the original chart carefully.')
        expect(page.get_by_role('checkbox', name='Tables', exact=True)).to_be_checked()
        models.remove('second:local')
        page.goto(base_url + '/#settings')
        page.reload()
        expect(page.get_by_label('Installed vision model')).to_have_value('')
        expect(page.get_by_text('Saved model second:local is not installed.', exact=False)).to_be_visible()



def test_settings_diagnostic_and_host_setup_are_not_on_main_page(browser, base_url, monkeypatch):
    monkeypatch.setattr(local_ocr, "which", lambda command: None)
    monkeypatch.setattr(local_ocr.platform, "system", lambda: "Linux")
    monkeypatch.setattr(local_ocr.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu"})
    with browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                          permissions=["clipboard-read", "clipboard-write"]) as page:
        open_app(page, base_url)
        expect(page.get_by_role("button", name="Choose images")).to_have_count(0)
        expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/static/favicon.svg")
        page.get_by_role("button", name="Choose engine").click()
        engine = page.get_by_role("combobox", name="OCR engine", exact=True)
        expect(engine).to_have_value("")
        engine.select_option("local")
        expect(page.locator("#test-state")).to_have_text("Not tested")
        page.get_by_role("button", name="Test engine").click()
        expect(page.locator("#test-state")).to_have_text("Not working")
        command = "sudo apt install tesseract-ocr tesseract-ocr-eng"
        expect(page.locator("#provider-setup code")).to_have_text(command)
        expect(page.locator("#settings").get_by_text("tesseract-ocr-rus", exact=False)).to_have_count(0)
        page.get_by_role("button", name="Copy install command").click()
        expect(page.get_by_text("Install command copied.")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == command
        shot(page, "engine-setup")
        page.get_by_role("button", name="Back to pages").click()
        expect(page.locator("#drop").get_by_text("sudo apt install", exact=False)).to_have_count(0)
        expect(page.get_by_role("heading", name="Add pages to transcribe")).to_be_visible()
        open_app(page, base_url)



def test_api_test_checks_per_engine_and_never_uses_pending_upload(browser, base_url, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "configured-fake-key")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with browser.new_page() as page:
        calls = []
        def test_api(route):
            value = route.request.post_data_json
            calls.append(value)
            if value["engine"] == "openai":
                route.fulfill(json={"status": "working", "message": "Generated image passed."})
            else:
                route.fulfill(status=503, json={"status": "not_working", "error": "Set ANTHROPIC_API_KEY."})
        page.route("**/api/engine/test", test_api)
        open_app(page, base_url)
        choose_engine(page, "openai")
        page.locator("#files").set_input_files(photo("pending.png", "Private test fixture", "PNG"))
        page.get_by_role("button", name="App settings").click()
        expect(page.get_by_label("Print quality")).to_be_hidden()
        page.get_by_role("button", name="Test engine").click()
        expect(page.get_by_text("one generated test image", exact=False)).to_be_visible()
        assert calls == []
        page.get_by_role("button", name="Run API test").click()
        expect(page.locator("#test-state")).to_have_text("Working")
        assert calls == [{"engine": "openai", "language": "eng", "enhance": "true", "test_consent": True}]
        engine = page.get_by_role("combobox", name="OCR engine", exact=True)
        engine.select_option("anthropic")
        expect(page.locator("#test-state")).to_have_text("Not tested")
        page.get_by_role("button", name="Test engine").click()
        expect(page.locator("#test-state")).to_have_text("Not working")
        expect(page.locator("#test-message")).to_have_text("Set ANTHROPIC_API_KEY.")
        engine.select_option("openai")
        expect(page.locator("#test-state")).to_have_text("Working")



def test_local_ollama_model_picker_is_above_test_engine(browser, base_url):
    with browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True) as page:
        tests = []
        page.route("**/api/ollama/models", lambda route: route.fulfill(json={"models": ["gemma4:12b", "vision:demo"]}))

        def test_api(route):
            tests.append(route.request.post_data_json)
            route.fulfill(json={"status": "working", "message": "Generated image passed."})

        page.route("**/api/engine/test", test_api)
        open_app(page, base_url)
        page.get_by_role("button", name="Choose engine", exact=True).click()
        engine = page.get_by_role("combobox", name="OCR engine", exact=True)
        model = page.get_by_label("Installed vision model", exact=True)
        test = page.get_by_role("button", name="Test engine", exact=True)
        expect(model).to_be_hidden()
        engine.select_option("ollama_local")
        expect(model).to_be_visible()
        expect(model).to_be_disabled()
        assert model.bounding_box()["y"] < test.bounding_box()["y"]
        test.click()
        expect(page.get_by_role("button", name="Load models")).to_be_focused()
        expect(page.locator("#test-state")).to_have_text("Not working")
        assert not tests
        page.get_by_role("button", name="Load models").click()
        model.select_option("vision:demo")
        test.click()
        expect(page.locator("#test-state")).to_have_text("Working")
        assert tests[0]["model"] == "vision:demo"
        page.get_by_role("button", name="Back to pages").click()
        page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
        expect(page.get_by_role("group", name="OCR prompts")).to_be_visible()
        expect(page.get_by_label("Plain transcription")).to_be_editable()
        page.get_by_role("button", name="App settings").click()
        expect(model).to_have_value("vision:demo")
        engine.select_option("local")
        expect(model).to_be_hidden()
        expect(test).to_be_visible()



@pytest.mark.parametrize('width', [375, 1280])
def test_header_shows_selected_model_and_home_confirms_clear(browser, base_url, width):
    models = ['book-vision:12b', 'long-model-name-for-document-recognition-v2:12b']
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720) as page:
        page.route('**/api/ollama/models', lambda route: route.fulfill(json={'models':models}))
        open_app(page, base_url)
        home = page.get_by_role('button', name='Scriber home')
        engine_chip = page.locator('#active-engine')
        expect(engine_chip).to_be_hidden()
        page.get_by_role('button', name='App settings').click()
        home.click()
        expect(page.get_by_role('heading', name='Choose OCR engine')).to_be_focused()
        expect(page.get_by_role('dialog')).to_have_count(0)

        page.get_by_role('button', name='App settings').click()
        page.get_by_role('combobox', name='OCR engine', exact=True).select_option('ollama_local')
        expect(engine_chip).to_have_text('Ollama (local)')
        page.get_by_role('button', name='Load models').click()
        picker = page.get_by_label('Installed vision model')
        for model in models:
            picker.select_option(model)
            expect(engine_chip).to_have_text(f'Ollama (local): {model}')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert engine_chip.evaluate('chip => chip.scrollWidth <= chip.clientWidth')
        page.get_by_role('button', name='Save settings', exact=True).click()
        page.get_by_role('button', name='Back to pages').click()
        expect(page.locator('#scan-settings')).to_be_hidden()
        page.get_by_role('checkbox', name='Remember recent files').check()
        expect(page.get_by_text('New files will be remembered in this browser.')).to_be_visible()
        page.locator('#files').set_input_files(pdf_book('notes.pdf', 'ORIGINAL NOTES'))
        page.get_by_role('button', name='Import pages').click()
        transcript = page.get_by_label('Page transcript')
        expect(transcript).to_have_value('ORIGINAL NOTES')
        expect(page.get_by_role('group', name='Identify document elements').get_by_role('checkbox', name='Tables')).to_be_enabled()
        transcript.fill('Keep this edit until I confirm.')
        home.click()
        confirm = page.get_by_role('dialog', name='Start over?')
        confirm.get_by_role('button', name='Cancel').click()
        expect(transcript).to_have_value('Keep this edit until I confirm.')
        page.get_by_role('button', name='App settings').click()
        home.click()
        confirm.get_by_role('button', name='Start over').click()
        expect(page.get_by_role('heading', name='Add pages to transcribe')).to_be_focused()
        expect(page.get_by_role('button', name='Choose files', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Load example', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Reopen notes.pdf')).to_be_visible()
        expect(page.locator('#workspace')).to_be_hidden()
        expect(page.locator('#scan-settings')).to_be_hidden()
        expect(page.locator('#document-output')).to_be_hidden()
        expect(page.locator('#document-preview')).to_be_empty()
        expect(page.locator('#welcome-mode').get_by_role('radio', name='Document', exact=True)).to_be_checked()
        expect(engine_chip).to_have_text(f'Ollama (local): {models[-1]}')
        assert page.evaluate('window.scrollY') == 0
        shot(page, f'home-model-{width}')



@pytest.mark.parametrize("width", [375, 1280])
def test_languages_precede_engine_and_setup_keeps_selection(browser, base_url, monkeypatch, width):
    monkeypatch.setattr(local_ocr, "installed", lambda profile: {"eng"} if profile == "fast" else set())
    monkeypatch.setattr(local_ocr, "which", lambda cmd: "/usr/bin/tesseract")
    monkeypatch.setattr(local_ocr.platform, "system", lambda: "Linux")
    monkeypatch.setattr(local_ocr.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu"})
    monkeypatch.delenv("SCRIBER_TESSDATA_FAST", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with browser.new_page(viewport={"width": width, "height": 870}, is_mobile=width < 700) as page:
        open_app(page, base_url)
        page.get_by_role("button", name="Choose engine", exact=True).click()
        engine = page.get_by_role("combobox", name="OCR engine", exact=True)
        expect(engine).to_have_value("")
        languages = page.get_by_role('group', name='Text languages')
        assert languages.bounding_box()['y'] < engine.bounding_box()['y']
        expect(page.locator('#scan-settings')).to_be_hidden()
        page.keyboard.press('Tab')
        expect(page.get_by_role('button', name='Back to pages')).to_be_focused()
        page.keyboard.press('Tab')
        english = page.get_by_role('checkbox', name='English', exact=True)
        french = page.get_by_role('checkbox', name='French', exact=True)
        russian = page.get_by_role('checkbox', name='Russian', exact=True)
        expect(english).to_be_focused()
        expect(english).to_be_checked()
        expect(russian).not_to_be_checked()
        french.check()
        engine.select_option('local')
        expect(page.locator('#provider-setup code')).to_have_text('sudo apt install tesseract-ocr-fra')
        page.get_by_role('button', name='Back to pages').click()
        page.locator('#files').set_input_files(photo('pending.png', 'PENDING', 'PNG'))
        expect(page.locator('#scan-languages').get_by_role('checkbox', name='French')).to_be_checked()
        page.get_by_role('button', name='App settings').click()
        summary = page.locator('#language-summary')
        expect(summary).to_have_text('English + French')
        assert summary.bounding_box()['y'] < engine.bounding_box()['y']
        engine.select_option("openai")
        expect(page.locator("#provider-setup")).to_contain_text("OPENAI_API_KEY")
        expect(page.locator("#provider-setup")).not_to_contain_text("tesseract-ocr")
        expect(summary).to_have_text("English + French")
        engine.select_option("ollama")
        expect(page.locator("#provider-setup")).to_contain_text("supports English, Russian, or both")
        expect(summary).to_have_text("English + French")
        engine.select_option("local")
        page.get_by_role("button", name="Change languages").click()
        expect(page.locator('#scan-languages-title')).to_be_focused()
        french.uncheck(); russian.check()
        page.get_by_role("button", name="App settings").click()
        expect(page.locator("#provider-setup code")).to_have_text("sudo apt install tesseract-ocr-rus")
        page.get_by_role("button", name="Change languages").click()
        russian.uncheck()
        page.get_by_role("button", name="App settings").click()
        expect(page.locator("#provider-setup")).to_have_text("Tesseract has data for the selected languages.")
        expect(summary).to_have_text("English")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        shot(page, f"app-settings-{width}")



@pytest.mark.parametrize('width', [375, 1280])
def test_photo_and_text_explanations_do_not_change_settings(browser, base_url, width):
    with browser.new_page(viewport={'width': width, 'height': 850}, is_mobile=width < 720) as page:
        open_app(page, base_url)
        expect(page.locator('#scan-settings')).to_be_hidden()
        page.get_by_role('button', name='Load example').click()
        photos = page.get_by_role('checkbox', name='Improve photo contrast')
        joins = page.get_by_role('checkbox', name='Join words split at line ends')
        breaks = page.get_by_role('checkbox', name='Keep original line breaks')
        examples = page.get_by_role('button', name='See examples')
        expect(photos).to_be_checked()
        expect(joins).not_to_be_checked()
        expect(breaks).not_to_be_checked()
        examples.click()
        dialog = page.get_by_role('dialog', name='Photo and text examples')
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role('img')).to_have_count(8)
        dialog.locator('img').evaluate_all("images => Promise.all(images.map(img => { img.loading = 'eager'; return img.decode(); }))")
        for name in ('Improve photo contrast', 'Join words split at line ends', 'Keep original line breaks',
                     'Flow text across pages', 'Identify document elements'):
            expect(dialog.get_by_role('heading', name=name, exact=True)).to_be_visible()
        assert dialog.evaluate('element => element.scrollWidth <= element.clientWidth')
        shot(page, f'photo-text-examples-{width}')
        page.keyboard.press('Escape')
        expect(dialog).to_be_hidden()
        expect(examples).to_be_focused()
        expect(photos).to_be_checked()
        expect(joins).not_to_be_checked()
        expect(breaks).not_to_be_checked()
        identify = page.locator('.scan-quick').get_by_role('group', name='Identify document elements')
        expect(identify.get_by_role('checkbox', name='Headings and page headers')).to_be_disabled()
        choose_engine(page, 'local')
        expect(identify.get_by_role('checkbox', name='Headings and page headers')).to_be_enabled()
        expect(identify.get_by_role('checkbox', name='Tables', exact=True)).to_be_disabled()
