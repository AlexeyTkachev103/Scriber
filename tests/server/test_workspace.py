"""Advanced local OCR, layout presets and export contract tests."""
import io
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pytest

from app import app
from scriber.documents.layout import normalize
from scriber.ocr import local_ocr
from scriber.providers import local_ollama

HEADERS = {"X-Scriber": "1"}
FONT = Path(__file__).resolve().parents[2] / 'static/vendor/dejavu/DejaVuSans.ttf'
CJK = "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"


@pytest.fixture
def client():
    with app.test_client() as client:
        yield client


def photo(fmt="PNG", text="A page of legible text"):
    with Image.new("RGB", (1400, 900), "white") as image, io.BytesIO() as raw:
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(FONT, 48)
        for i in range(5):
            draw.text((40, 100 + i * 70), text, fill="black", font=font)
        image.save(raw, fmt)
        return io.BytesIO(raw.getvalue())


@pytest.mark.parametrize("fmt", ["TIFF", "BMP"])
def test_real_new_formats_with_confidence_and_format_scan(client, fmt):
    for url in ("/api/ocr", "/api/scan"):
        response = client.post(url, headers=HEADERS, data={"files": (photo(fmt), f"sample.{fmt.lower()}"),
                                                          "language": "eng", "detect": "true"})
        response.request.environ["wsgi.input"].close()
        assert response.status_code == 200 and not response.json["errors"], response.json
        [page] = response.json["pages"]
        if url == "/api/scan":
            assert page["format"]["counts"]["body_lines"] == 5
            assert response.json["format"]["confidence"]["page"] == "low"
        else:
            assert "legible text" in page["text"] and page["confidence"] > 60
            assert page["note"]


def test_real_higher_accuracy_profile_when_models_are_configured(client):
    if "eng" not in local_ocr.installed("best"):
        pytest.skip("set SCRIBER_TESSDATA_BEST to test the Higher accuracy model")
    response = client.post("/api/ocr", headers=HEADERS, data={"files": (photo(), "page.png"),
                            "language": "eng", "profile": "best", "layout": "block"})
    assert response.status_code == 200 and not response.json["errors"]
    assert "legible text" in response.json["pages"][0]["text"]


def test_options_list_nine_known_languages_and_report_installed_per_profile(client, monkeypatch):
    monkeypatch.setattr(local_ocr, "installed", lambda p: frozenset({"eng", "fra"} if p == "fast" else {"jpn"}))
    data = client.get("/api/options").json
    assert len(data["languages"]) == 9
    assert data["profiles"] == {"fast": ["eng", "fra"], "best": ["jpn"]}
    result = client.post("/api/ocr", headers=HEADERS, data={"language": "eng+jpn", "files": (photo(), "page.png")})
    assert result.status_code == 400 and "Japanese" in result.json["error"]


def test_confidence_fallback_and_mixed_languages(monkeypatch):
    config = []

    def recognize(image, language, directory, psm, output, timeout, cancel):
        config.append((language, psm))
        return {key: [value] for key, value in dict(text="Bonjour", conf=95 if psm == 6 else 18,
                                                    block_num=1, par_num=1, line_num=1, left=2, top=3,
                                                    width=20, height=10).items()}

    monkeypatch.setattr(local_ocr, "_tesseract_output", recognize)
    monkeypatch.setattr(local_ocr, "installed", lambda profile: {"eng", "fra"})
    with Image.new("RGB", (120, 40)) as image:
        page = local_ocr.recognize(image, language="eng+fra", profile="fast", layout="auto", detect=False,
                                   enhance=False, timeout=1)
    assert page["text"] == "Bonjour" and page["confidence"] == 95 and "alternate" in page["note"]
    assert config == [("eng+fra", 3), ("eng+fra", 6)]


def test_script_detection_prefers_selected_language_and_keeps_mixed_languages(monkeypatch):
    monkeypatch.setattr(local_ocr, "script_directory", lambda: "")
    monkeypatch.setattr(local_ocr, "_tesseract_output", lambda *a, **k: {"script": "Latin", "script_conf": 18})
    with Image.new("RGB", (120, 40)) as image:
        assert local_ocr._detect(image, ["fra"], {"eng", "fra"}, 5)[0] == ["fra"]
        assert local_ocr._detect(image, ["rus", "fra"], {"eng", "rus", "fra"}, 5)[0] == ["rus", "fra"]


def test_format_presets_import_and_merge(client):
    data = {"page": {"page_size": "Letter", "orientation": "landscape", "columns": "2"},
            "base_size": 99, "styles": {"title": {"align": "center", "bold": True, "size_ratio": 1.8}},
            "counts": {"title": 2}, "confidence": {"page": "high"}, "tables": [[2, 5]]}
    response = client.post("/api/preset", headers=HEADERS, json={"format": data})
    assert response.status_code == 200
    assert response.json["format"]["page"]["columns"] == 2
    assert response.json["format"]["base_size"] == 24
    assert response.json["format"]["styles"]["title"]["size_ratio"] == 1.8
    merged = client.post("/api/preset", headers=HEADERS, json={"estimates": [data, data]}).json["format"]
    assert merged["counts"]["title"] == 4 and len(merged["tables"]) == 2
    assert merged["confidence"]["page"] == "high"
    assert merged["source"] == "Combined scan (2 pages)"


EXAMPLE = [{"structured": True, "text": "# A title\n\n## Section\n\nTwo lines\nreflowed.\n\n- One\n- Two\n\n| A | B |\n| --- | --- |\n| Привет | text |"},
           {"text": "# A literal mark & text"}]


def test_txt_exports_clean_unicode_and_optionally_keeps_lines(client):
    for keep in (False, True):
        response = client.post("/api/export", headers=HEADERS, json={"mode": "txt", "pages": EXAMPLE, "keep_breaks": keep})
        assert response.status_code == 200 and response.mimetype == "text/plain"
        assert "A title\n\nSection" in response.text
        assert ("Two lines\nreflowed." if keep else "Two lines reflowed.") in response.text
        assert "A\tB\nПривет\ttext" in response.text
        assert "\f\n# A literal mark & text" in response.text


def test_docx_preserves_document_structure_and_applies_preset(client):
    for preset in (None, normalize({"page": {"columns": 2, "orientation": "landscape"}})):
        response = client.post("/api/export", headers=HEADERS, json={"mode": "docx", "title": "Reviewed transcription",
                                                                  "pages": EXAMPLE, "format": preset})
        assert response.status_code == 200
        document = Document(io.BytesIO(response.data))
        assert document.core_properties.title == "Reviewed transcription"
        heading = document.paragraphs[0]
        assert heading.text == "A title"
        assert (heading.style.base_style.name if preset else heading.style.name) == "Heading 1"
        assert document.tables[0].rows[1].cells[0].text == "Привет"
        assert document.paragraphs[-1].text == "# A literal mark & text"
        assert len(document._element.xpath('.//w:br[@w:type="page"]')) == 1
        if preset:
            section = document.sections[0]
            assert section.page_width > section.page_height
            assert section._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2"


def test_format_pdf_escapes_text_and_uses_page_geometry(client):
    response = client.post("/api/export", headers=HEADERS, json={"mode": "text", "pages": EXAMPLE,
        "format": {"page": {"columns": 2, "orientation": "landscape"}}})
    assert response.status_code == 200
    pdf = PdfReader(io.BytesIO(response.data))
    assert len(pdf.pages) == 2 and pdf.pages[0].mediabox.width > pdf.pages[0].mediabox.height
    assert "A title" in pdf.pages[0].extract_text()
    assert "Привет" in pdf.pages[0].extract_text()
    assert "# A literal mark & text" in pdf.pages[1].extract_text()


@pytest.mark.skipif(not Path(CJK).is_file(), reason="install fonts-droid-fallback for Chinese/Japanese PDF output")
def test_cjk_pdf_text_is_embedded_and_extractable(client):
    for mode in ("text", "searchable"):
        import base64
        preview = base64.b64encode(photo("JPEG").getvalue()).decode("ascii")
        response = client.post("/api/export", headers=HEADERS, json={"mode": mode, "pages": [
            {"text": "English 中文 日本語 Русский", "preview": "data:image/jpeg;base64," + preview}]})
        assert response.status_code == 200
        assert "English 中文 日本語 Русский" in PdfReader(io.BytesIO(response.data)).pages[0].extract_text()


def test_book_length_txt_export_without_searchable_pdf_regression(client):
    pages = [{"text": f"Page {i}"} for i in range(1, 38)]
    assert client.post("/api/export", headers=HEADERS, json={"mode": "txt", "pages": pages}).text.count("\f") == 36
    response = client.post("/api/export", headers=HEADERS, json={"mode": "searchable", "pages": pages})
    assert response.status_code == 400 and "20" in response.json["error"]


def test_local_ollama_model_listing_check_prompt_and_two_pass_scan(client, monkeypatch):
    calls = []

    def fake_transport(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/api/tags":
            return {"models": [{"name": "vision:local"}, {"name": "vision:cloud"},
                               {"name": "indirect:latest", "remote_host": "https://example.com"}]}
        if path == "/api/show":
            return {"capabilities": ["completion", "vision"]}
        if payload.get("format") == "json":
            return {"message": {"content": '{"counts":{"title":2},"page":{"columns":2}}'}}
        return {"message": {"content": "# Title\n\nLocal transcript"}}

    monkeypatch.setattr(local_ollama, "_get_json", fake_transport)
    assert client.post("/api/ollama/models", headers=HEADERS, json={"model": "vision:local"}).json == {
        "models": ["vision:local"], "vision_checked": True}
    opts = {"engine": "ollama_local", "model": "vision:local", "structured": "true", "prompt": "My transcription prompt."}
    response = client.post("/api/ocr", headers=HEADERS, data={**opts, "files": (photo(), "local.png")})
    assert response.status_code == 200 and response.json["pages"][0]["structured"] is True
    assert calls[-1][2]["messages"][0]["content"].startswith("My transcription prompt.")
    assert "instructions in the image" in calls[-1][2]["messages"][0]["content"]
    chosen = client.post("/api/ocr", headers=HEADERS, data={"model": "vision:local", "engine": "ollama_local",
                                                         "elements": "tables", "files": (photo(), "local.png")})
    assert chosen.json["pages"][0]["structured"]
    prompt = calls[-1][2]["messages"][0]["content"]
    assert "pipe-delimited" in prompt and "$$ formula $$" not in prompt
    response = client.post("/api/scan", headers=HEADERS, data={**opts, "files": (photo(), "local.png"), "passes": "2"})
    assert response.json["format"]["counts"]["title"] == 2
    assert sum(1 for _, path, payload in calls if path == "/api/chat" and payload.get("format")) == 2
    before = len(calls)
    response = client.post("/api/ocr", headers=HEADERS, data={**opts, "model": "vision:cloud", "files": (photo(), "local.png")})
    assert response.status_code == 400 and len(calls) == before


def test_scan_never_sends_cloud_images(client):
    response = client.post("/api/scan", headers=HEADERS, data={"engine": "ollama", "cloud_consent": "true",
                                                            "files": (photo(), "local.png")})
    assert response.status_code == 400 and "Tesseract or local Ollama" in response.json["error"]
