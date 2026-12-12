import re
from playwright.sync_api import expect, sync_playwright
import pytest
from .helpers import clear_workspace, open_app, pdf_book, photo, shot


@pytest.mark.parametrize('width', [375, 1280])
def test_recent_originals_reopen_and_can_be_removed(browser, base_url, width):
    with browser.new_page(viewport={'width':width, 'height':815}, is_mobile=width < 720) as page:
        open_app(page, base_url)
        recents = page.get_by_role('region', name='Recent files')
        remember = recents.get_by_role('checkbox', name='Remember recent files')
        expect(remember).not_to_be_checked()
        page.locator('#files').set_input_files(photo('not-saved.png', 'PRIVATE', 'PNG'))
        clear_workspace(page)
        expect(recents.get_by_role('button', name='Reopen not-saved.png')).to_have_count(0)
        remember.check()
        expect(recents.get_by_text('New files will be remembered in this browser.')).to_be_visible()
        page.locator('#files').set_input_files([photo(f'page-{i}.png', f'PAGE {i}', 'PNG') for i in range(6)])
        clear_workspace(page)
        expect(recents.get_by_role('button', name=re.compile('^Reopen '))).to_have_count(5)
        page.reload()
        expect(remember).to_be_checked()
        buttons = recents.get_by_role('button', name=re.compile('^Reopen '))
        expect(buttons.first).to_have_accessible_name('Reopen page-5.png')
        expect(recents.get_by_role('button', name='Reopen page-0.png')).to_have_count(0)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        shot(page, f'recent-files-{width}')
        buttons.last.click()
        if width < 720:
            page.get_by_role('button', name='Photo', exact=True).click()
        expect(page.get_by_alt_text('Original photo: page-1.png')).to_be_visible()
        clear_workspace(page)
        expect(buttons.first).to_have_accessible_name('Reopen page-1.png')
        recents.get_by_role('button', name='Remove page-1.png from recent files').click()
        expect(buttons).to_have_count(4)
        recents.get_by_role('button', name='Clear recent files').click()
        expect(recents.get_by_text('No recent files yet.')).to_be_visible()
        expect(remember).to_be_checked()
        page.locator('#files').set_input_files(photo('later.png', 'LATER', 'PNG'))
        clear_workspace(page)
        expect(buttons).to_have_count(1)
        remember.uncheck()
        expect(recents.get_by_text('Recent files turned off and cleared.')).to_be_visible()
        page.reload()
        expect(remember).not_to_be_checked()
        expect(buttons).to_have_count(0)



def test_blocked_recent_storage_does_not_block_uploads(browser, base_url):
    with browser.new_page() as page:
        page.add_init_script("""Object.defineProperty(window, 'indexedDB', {
            get() { throw new DOMException('Storage blocked', 'SecurityError'); }
        });""")
        open_app(page, base_url)
        expect(page.get_by_role('checkbox', name='Remember recent files')).to_be_disabled()
        expect(page.get_by_text('Recent files could not be updated in this browser.')).to_be_visible()
        page.locator('#files').set_input_files(photo('still-works.png', 'STILL WORKS', 'PNG'))
        expect(page.get_by_role('button', name='01 still-works.png Ready to scan')).to_be_visible()



def test_recent_pdf_remembers_original_not_old_range_or_edits(browser, base_url):
    with browser.new_page() as page:
        open_app(page, base_url)
        remember = page.get_by_role('checkbox', name='Remember recent files')
        remember.check()
        expect(page.get_by_text('New files will be remembered in this browser.')).to_be_visible()
        page.locator('#pdf-file').set_input_files(pdf_book('sample.pdf', 'PAGE ONE', 'PAGE TWO'))
        dialog = page.get_by_role('dialog', name='Choose PDF pages')
        dialog.get_by_label('Last page').fill('1')
        dialog.get_by_role('button', name='Import pages').click()
        expect(page.get_by_label('Page transcript')).to_have_value('PAGE ONE')
        page.get_by_label('Page transcript').fill('UNSAVED EDIT')
        clear_workspace(page)
        expect(page.get_by_role('button', name='Reopen sample.pdf')).to_be_visible()
        page.reload()
        page.get_by_role('button', name='Reopen sample.pdf').click()
        expect(dialog.get_by_label('Last page')).to_have_value('2')
        dialog.get_by_label('First page').fill('2')
        dialog.get_by_role('button', name='Import pages').click()
        expect(page.get_by_label('Page transcript')).to_have_value('PAGE TWO')
        expect(page.locator('#ready-count')).to_have_text('0 of 1 page transcribed · 1 with PDF text')
