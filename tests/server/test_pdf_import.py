"""Import synthetic text PDFs, scans and mixed documents without contacting a provider."""
import base64
import io
import json
from contextlib import contextmanager

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app import app
from scriber.ocr import recognition
from scriber.routes import pdf
from scriber.documents import pdf_import as pdf_module

HEADERS = {"X-Scriber": "1"}


def book(*entries, page_size=(600, 800)):
    """Strings become selectable text; tuples become raster-only scanned pages."""
    with io.BytesIO() as raw:
        canvas = Canvas(raw, pagesize=page_size)
        for entry in entries:
            if isinstance(entry, tuple):
                with Image.new("RGB", (1400, 560), "white") as image:
                    ImageDraw.Draw(image).text((40, 100), entry[0], fill="black", font=ImageFont.load_default(size=76))
                    canvas.drawImage(ImageReader(image), 45, 445, 510, 204)
            else:
                canvas.setFont("Helvetica", 22)
                canvas.drawString(55, 705, entry)
            canvas.showPage()
        canvas.save()
        return raw.getvalue()


@pytest.fixture
def client():
    return app.test_client()


@contextmanager
def pdf_request(client, endpoint, data, **fields):
    response = client.post("/api/pdf/" + endpoint, headers=HEADERS,
                           data={"file": (io.BytesIO(data), "book.pdf"), **fields})
    try:
        yield response
    finally:
        response.request.environ["wsgi.input"].close()
        response.close()


def records(response):
    assert response.status_code == 200 and response.mimetype == "application/x-ndjson"
    frames = [json.loads(line) for line in response.data.splitlines()]
    assert frames[-1] == {"done": True}
    return frames[:-1]


def decode_image(frame):
    prefix, data = frame["preview"].split(",", 1)
    assert prefix == "data:image/jpeg;base64"
    return base64.b64decode(data, validate=True)


def test_selectable_text_can_copy_or_export_with_no_ocr_engine(client, monkeypatch):
    def no_ocr(*args, **kwargs):
        pytest.fail("Reading a PDF must not contact an OCR engine")

    monkeypatch.setattr(recognition, "api_transcription", no_ocr)
    monkeypatch.setattr(recognition.local_ocr, "recognize", no_ocr)
    monkeypatch.setattr(recognition.local_ollama, "transcribe", no_ocr)
    source = book("CHAPTER ONE", "CHAPTER TWO", "CHAPTER THREE")
    with pdf_request(client, "info", source) as response:
        assert response.json == {"pages": 3}
    # Browser-supplied engine values do not apply to PDF import.
    with pdf_request(client, "import", source, first="2", last="3", engine="openai", cloud_consent="true") as response:
        pages = records(response)
    assert [(page["page"], page["text"]) for page in pages] == [(2, "CHAPTER TWO"), (3, "CHAPTER THREE")]
    for page in pages:
        with Image.open(io.BytesIO(decode_image(page))) as preview:
            assert preview.format == "JPEG" and max(preview.size) <= pdf_module.PREVIEW_SIDE
    exported = client.post("/api/export", headers=HEADERS, json={"mode": "txt", "pages": pages})
    assert exported.text.index("CHAPTER TWO") < exported.text.index("CHAPTER THREE")
    assert "CHAPTER ONE" not in exported.text


def test_mixed_book_gives_scanned_page_at_ocr_resolution(client):
    source = book("SELECTABLE FIRST", ("SCANNED SECOND",), "SELECTABLE THIRD")
    with pdf_request(client, "import", source) as response:
        pages = records(response)
    assert [page["page"] for page in pages] == [1, 2, 3]
    assert [page["text"] for page in pages] == ["SELECTABLE FIRST", None, "SELECTABLE THIRD"]
    raster = decode_image(pages[1])
    with Image.open(io.BytesIO(raster)) as preview:
        assert pdf_module.PREVIEW_SIDE < max(preview.size) <= pdf_module.OCR_SIDE
    response = client.post("/api/ocr", headers=HEADERS,
                           data={"files": (io.BytesIO(raster), "pdf-page-2.jpg"), "language": "eng"})
    assert response.json["errors"] == []
    assert "SCANNED SECOND" in response.json["pages"][0]["text"]
    response.request.environ["wsgi.input"].close()
    response.close()


def test_force_ocr_defers_even_embedded_text(client):
    with pdf_request(client, "import", book("EXISTING LAYER"), force_ocr="true") as response:
        [result] = records(response)
    assert result["text"] is None and result["page"] == 1
    assert decode_image(result).startswith(b"\xff\xd8")


def test_pdf_can_render_selected_pages_in_workspace_order(client):
    with pdf_request(client, "import", book("First", "Removed", "Third"), page_numbers="3,1", force_ocr="true") as response:
        pages = records(response)
    assert [(page["page"], page["text"]) for page in pages] == [(3, None), (1, None)]
    for page in pages:
        with Image.open(io.BytesIO(decode_image(page))) as image:
            assert pdf_module.PREVIEW_SIDE < max(image.size) <= pdf_module.OCR_SIDE


@pytest.mark.parametrize("fields", [
    {"page_numbers": ""}, {"page_numbers": "1,1"}, {"page_numbers": "1,4"}, {"page_numbers": "2,0"},
    {"page_numbers": "x,2"}, {"page_numbers": "3,1", "first": "1"}, {"page_numbers": "1," * 200 + "1"},
])
def test_invalid_pdf_page_selection_is_rejected(client, fields):
    with pdf_request(client, "import", book("One", "Two", "Three"), **fields) as response:
        assert response.status_code == 400 and "page" in response.json["error"].lower()


@pytest.mark.parametrize("first,last", [("0", "1"), ("3", "2"), ("1", "4"), ("NaN", "2"), ("1", "1.5")])
def test_invalid_ranges_are_rejected_before_streaming(client, first, last):
    with pdf_request(client, "import", book("One", "Two", "Three"), first=first, last=last) as response:
        assert response.status_code == 400
        assert "page" in response.json["error"]


def test_book_longer_than_workspace_limit_can_import_a_late_chapter(client):
    data = book(*(str(i) for i in range(1, 205)))
    with pdf_request(client, "info", data) as response:
        assert response.json["pages"] == 204
    with pdf_request(client, "import", data, first="1", last="201") as response:
        assert response.status_code == 400 and "200" in response.json["error"]
    with pdf_request(client, "import", data, first="203", last="204") as response:
        pages = records(response)
        assert [page["page"] for page in pages] == [203, 204]


@pytest.mark.parametrize("data", [b"Invalid data", b"%PDF-1.6\ninvalid PDF structure"])
@pytest.mark.parametrize("endpoint", ["info", "import"])
def test_unreadable_pdf_has_a_readable_error(client, data, endpoint):
    with pdf_request(client, endpoint, data) as response:
        assert response.status_code == 400 and "not a readable PDF" in response.json["error"]


@pytest.mark.parametrize("password", ["fixture-password", ""])
def test_encrypted_pdf_rejected_even_without_user_password(client, password):
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(book("LOCKED CONTENT"))))
    writer.encrypt(password, owner_password="owner-fixture")
    with io.BytesIO() as encrypted:
        writer.write(encrypted)
        data = encrypted.getvalue()
    with pdf_request(client, "info", data) as response:
        assert response.status_code == 400 and "Password-protected or encrypted" in response.json["error"]


def test_pdf_size_limit_and_mutation_header(client, monkeypatch):
    monkeypatch.setattr(pdf_module, "MAX_PDF_BYTES", 4)
    with pdf_request(client, "info", b"%PDF-1.6") as response:
        assert response.status_code == 413 and "80 MB" in response.json["error"]
    assert client.post("/api/pdf/info").status_code == 403
    assert client.post("/api/pdf/import").status_code == 403


def test_stream_keeps_original_page_number_on_render_failure(client, monkeypatch):
    read_page = pdf_module.PdfSource.read_page

    def lose_second(source, number, **settings):
        if number == 2:
            raise pdf_module.PdfImportError("Test page could not render.")
        return read_page(source, number, **settings)

    monkeypatch.setattr(pdf_module.PdfSource, "read_page", lose_second)
    with pdf_request(client, "import", book("First", "Unavailable", "Third")) as response:
        first, failure, third = records(response)
    assert first["page"] == 1 and third["page"] == 3
    assert failure == {"page": 2, "error": "Test page could not render."}


def test_partial_stream_close_releases_the_document(client, monkeypatch):
    sources = []
    pdf_source = pdf.PdfSource

    def track(stream):
        value = pdf_source(stream)
        sources.append(value)
        return value

    monkeypatch.setattr(pdf, "PdfSource", track)
    with pdf_request(client, "import", book("One", "Two", "Three")) as response:
        first = json.loads(next(iter(response.response)))
        assert first["page"] == 1
        assert sources[0]._document is not None
    assert sources[0]._document is None
