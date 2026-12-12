from playwright.sync_api import expect, sync_playwright
import pytest
from .helpers import running_server


@pytest.fixture(scope="session")
def base_url():
    with running_server() as url:
        yield url



@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright, playwright.chromium.launch(headless=True) as browser:
        yield browser
