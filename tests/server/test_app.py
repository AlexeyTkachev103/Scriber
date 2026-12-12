import base64
import importlib.util
import io
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont
from pillow_heif import register_heif_opener
from pypdf import PdfReader

register_heif_opener()
HEADERS = {"X-Scriber": "1"}
FONT = Path(__file__).resolve().parents[2] / 'static/vendor/dejavu/DejaVuSans.ttf'


@pytest.fixture
def app():
    assert importlib.util.find_spec("app") is not None, "Flask backend is missing"
    from app import app
    app.config.update(TESTING=True)
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def image_bytes(text="HELLO WORLD", fmt="PNG"):
    image = Image.new("RGB", (1600, 400), "white")
    ImageDraw.Draw(image).text((70, 120), text, font=ImageFont.truetype(FONT, 76), fill="black")
    result = io.BytesIO()
    image.save(result, format=fmt)
    return result.getvalue()


@pytest.mark.parametrize("fmt,language,text,expected", [
    ("PNG", "eng", "HELLO WORLD", "HELLO WORLD"),
    ("JPEG", "rus", "Привет мир", "Привет мир"),
    ("HEIF", "eng+rus", "Hello Привет", "Привет"),
    ("WEBP", "eng", "HELLO WORLD", "HELLO WORLD"),
])
def test_real_ocr(client, fmt, language, text, expected):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "language": language, "files": (io.BytesIO(image_bytes(text, fmt)), "scan." + fmt.lower())
    })
    assert response.status_code == 200
    assert response.json["errors"] == []
    page = response.json["pages"][0]
    assert expected in page["text"]
    assert page["id"]
    assert page["filename"] == "scan." + fmt.lower()
    assert page["preview"].startswith("data:image/jpeg;base64,")
    Image.open(io.BytesIO(base64.b64decode(page["preview"].split(",")[1]))).verify()


@pytest.mark.parametrize("endpoint", ["/api/ocr", "/api/export"])
def test_mutations_require_header(client, endpoint):
    response = client.post(endpoint, json={})
    assert response.status_code == 403
    assert response.is_json


def test_ocr_partial_failures_preserve_order(client):
    response = client.post("/api/ocr", headers=HEADERS, data={"language": "eng", "files": [
        (io.BytesIO(image_bytes("FIRST PAGE")), "first.png"),
        (io.BytesIO(b"not an image"), "bad.png"),
        (io.BytesIO(image_bytes("SECOND PAGE")), "second.png"),
    ]})
    assert response.status_code == 200
    assert [p["filename"] for p in response.json["pages"]] == ["first.png", "second.png"]
    assert len({p["id"] for p in response.json["pages"]}) == 2
    assert response.json["errors"][0]["filename"] == "bad.png"
    assert response.json["errors"][0]["error"]


@pytest.mark.parametrize("data", [{}, {"language": "fra"}, {"language": "eng;echo bad"}])
def test_ocr_rejects_invalid_request(client, data):
    response = client.post("/api/ocr", headers=HEADERS, data=data)
    assert response.status_code == 400
    assert response.json["error"]


def test_ocr_file_count_limit(client):
    response = client.post("/api/ocr", headers=HEADERS, data={"files": [
        (io.BytesIO(b"bad"), f"{i}.png") for i in range(21)
    ]})
    assert response.status_code == 400
    assert "20" in response.json["error"]


def test_ocr_file_size_limit(client):
    response = client.post("/api/ocr", headers=HEADERS, data={"files": (
        io.BytesIO(b"x" * (20 * 1024 * 1024 + 1)), "large.png")})
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert "20 MB" in response.json["errors"][0]["error"]
    # Werkzeug's test multipart builder owns this transient spool, not Flask.
    response.request.environ["wsgi.input"].close()
    response.close()


def test_request_size_limit(client):
    response = client.post("/api/ocr", headers=HEADERS,
                           data=b"x" * (100 * 1024 * 1024 + 1), content_type="application/octet-stream")
    assert response.status_code == 413
    assert response.json["error"]


@pytest.mark.parametrize("width,height", [(10000, 10000), (10000, 5000)])
def test_pixel_limit_before_decode(client, width, height):
    import struct
    import zlib
    raw = bytearray(image_bytes())
    raw[16:24] = struct.pack(">II", width, height)
    raw[29:33] = struct.pack(">I", zlib.crc32(raw[12:29]))
    response = client.post("/api/ocr", headers=HEADERS, data={"files": (io.BytesIO(raw), "bomb.png")})
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert "pixel" in response.json["errors"][0]["error"].lower()


def test_real_tesseract_timeout_is_per_file(client, app):
    old = app.config.get("OCR_TIMEOUT", 45)
    app.config["OCR_TIMEOUT"] = 0.000001
    try:
        response = client.post("/api/ocr", headers=HEADERS, data={
            "files": (io.BytesIO(image_bytes()), "timeout.png")})
    finally:
        app.config["OCR_TIMEOUT"] = old
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert "timeout" in response.json["errors"][0]["error"].lower()


def test_text_pdf_corrected_unicode_order_and_literal_markup(client):
    texts = ["Second corrected Привет мир <b>literal</b> & safe", "First corrected Страница"]
    response = client.post("/api/export", headers=HEADERS, json={
        "title": "Мои страницы", "mode": "text", "pages": [
            {"id": str(i), "filename": "scan.png", "text": text} for i, text in enumerate(texts)
        ]})
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert "attachment" in response.headers["Content-Disposition"]
    pdf = PdfReader(io.BytesIO(response.data))
    assert len(pdf.pages) == 2
    assert pdf.metadata.title == "Мои страницы"
    for page, expected in zip(pdf.pages, texts):
        assert expected in page.extract_text()


@pytest.mark.parametrize("payload", [None, [], {}, {"mode": "wrong", "pages": [{"text": "x"}]},
    {"mode": "text", "pages": []}, {"mode": "text", "pages": ["bad"]},
    {"mode": "text", "pages": [{"text": 42}]}, {"mode": "text", "title": [], "pages": [{"text": "x"}]},
    {"mode": "text", "pages": [{"text": "x"}] * 201},
    {"mode": "text", "pages": [{"text": "x" * 200001}]},
])
def test_export_validation(client, payload):
    response = client.post("/api/export", headers=HEADERS, json=payload)
    assert response.status_code == 400
    assert response.json["error"]


def test_searchable_pdf_corrected_layer_and_original_images(client):
    import pymupdf
    response = client.post("/api/ocr", headers=HEADERS, data={"files": [
        (io.BytesIO(image_bytes("HELLO Привет", "HEIF")), "first.heic"),
        (io.BytesIO(image_bytes("SECOND PAGE", "JPEG")), "second.jpg"),
    ], "language": "eng+rus"})
    pages = response.json["pages"]
    assert len(pages) == 2
    pages.reverse()
    pages[0]["text"] = "Corrected second Исправлено"
    pages[1]["text"] = "Corrected first Привет"
    response = client.post("/api/export", headers=HEADERS, json={
        "mode": "searchable", "title": "Searchable", "pages": pages})
    assert response.status_code == 200
    pdf = PdfReader(io.BytesIO(response.data))
    assert len(pdf.pages) == 2
    rendered = pymupdf.open(stream=response.data, filetype="pdf")
    for page, expected, visible in zip(pdf.pages, pages, rendered):
        assert expected["text"] in page.extract_text()
        assert len(page.images) == 1
        assert visible.get_texttrace()[0]["type"] == 3  # invisible text rendering
        preview = Image.open(io.BytesIO(base64.b64decode(expected["preview"].split(",")[1])))
        assert abs(float(page.mediabox.width) / float(page.mediabox.height) - preview.width / preview.height) < 0.01


@pytest.mark.parametrize("preview", [None, 7, "", "file:///etc/passwd", "https://example.com/image.jpg",
    "data:image/jpeg;base64,%%%", "data:image/jpeg;base64," + base64.b64encode(b"bad").decode(),
    "data:image/png;base64," + base64.b64encode(image_bytes()).decode()])
def test_searchable_rejects_invalid_preview(client, preview):
    response = client.post("/api/export", headers=HEADERS, json={
        "mode": "searchable", "pages": [{"text": "corrected", "preview": preview}]})
    assert response.status_code == 400
    assert response.json["error"]


def test_root_serves_frontend(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert response.data == (Path(__file__).resolve().parents[2] / "static/index.html").read_bytes()
    assert b'.webp' in response.data and b'image/webp' in response.data
    response.close()
    with client.get("/static/js/app.mjs") as asset:
        assert asset.status_code == 200
        assert asset.mimetype in {"application/javascript", "text/javascript"}
    with client.get("/static/fonts.css") as stylesheet:
        assert stylesheet.status_code == 200
        assert b'font-family: "Liberation Sans"' in stylesheet.data
    with client.get("/static/vendor/liberation/LiberationSans-Regular.ttf") as font:
        assert font.status_code == 200
        assert font.data.startswith(b"\x00\x01\x00\x00")


@pytest.mark.parametrize("command", [
    pytest.param(["app.py"], id="local"),
    pytest.param(["-m", "gunicorn", "-c", "gunicorn.conf.py", "app:app"], id="gunicorn",
                 marks=pytest.mark.skipif(sys.platform == "win32" or importlib.util.find_spec("gunicorn") is None,
                                          reason="Gunicorn is an optional Unix server (install the server extra)")),
])
def test_python_entrypoint_uses_port_environment(command):
    import os
    import socket
    import subprocess
    import time
    import urllib.request
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([sys.executable, *command], cwd=Path(__file__).resolve().parents[2],
                               env={**os.environ, "PORT": str(port)},
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            assert process.poll() is None, "app.py exited instead of serving"
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.2) as response:
                    assert response.status == 200
                    break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("Server did not start")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_ocr_rejects_other_image_formats(client):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "files": (io.BytesIO(image_bytes(fmt="GIF")), "animation.gif")})
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert "JPEG, PNG, HEIC, WebP, BMP or TIFF" in response.json["errors"][0]["error"]


def test_transparent_png_composited_on_white(client):
    image = Image.new("RGBA", (1600, 400), (0, 0, 0, 0))
    ImageDraw.Draw(image).text((70, 120), "HELLO WORLD", font=ImageFont.truetype(FONT, 76), fill=(0, 0, 0, 255))
    output = io.BytesIO()
    image.save(output, "PNG")
    response = client.post("/api/ocr", headers=HEADERS, data={"language": "eng",
        "files": (io.BytesIO(output.getvalue()), "transparent.png")})
    page = response.json["pages"][0]
    assert "HELLO WORLD" in page["text"]
    preview = Image.open(io.BytesIO(base64.b64decode(page["preview"].split(",")[1])))
    assert min(preview.getpixel((0, 0))) > 240


def test_searchable_rejects_disguised_png(client):
    response = client.post("/api/export", headers=HEADERS, json={"mode": "searchable", "pages": [{
        "text": "x", "preview": "data:image/jpeg;base64," + base64.b64encode(image_bytes()).decode()}]})
    assert response.status_code == 400


@pytest.mark.parametrize("mode", [[], {}, 7])
def test_export_rejects_non_string_mode(client, mode):
    response = client.post("/api/export", headers=HEADERS, json={"mode": mode, "pages": [{"text": "x"}]})
    assert response.status_code == 400


@pytest.mark.parametrize("language,text", [("eng", "HELLO WORLD"), ("rus", "Привет мир")])
def test_generated_heic_each_language(client, language, text):
    raw = image_bytes(text, "HEIF")
    assert b"ftypheic" in raw[:32] or b"ftypheix" in raw[:32]
    response = client.post("/api/ocr", headers=HEADERS, data={"language": language,
        "files": (io.BytesIO(raw), "real.heic")})
    assert response.json["errors"] == []
    assert text in response.json["pages"][0]["text"]


def test_text_pdf_long_content_reflows(client):
    response = client.post("/api/export", headers=HEADERS, json={"mode": "text", "pages": [
        {"text": "\n".join(f"Line {i} Привет" for i in range(180))}, {"text": "LAST SOURCE PAGE"}]})
    assert response.status_code == 200
    pdf = PdfReader(io.BytesIO(response.data))
    assert len(pdf.pages) > 2
    assert "LAST SOURCE PAGE" in pdf.pages[-1].extract_text()
    text = "\n".join(p.extract_text() for p in pdf.pages[:-1])
    assert "Line 0 Привет" in text and "Line 179 Привет" in text


def test_no_persistent_uploads_or_tesseract_files(monkeypatch, tmp_path):
    from scriber import create_app, settings
    from scriber.ocr import local_ocr

    private = tmp_path / 'private'
    monkeypatch.setattr(settings, 'PRIVATE', private)
    temp_file = local_ocr.TemporaryFile
    paths = []

    def record(*args, **kwargs):
        paths.append(kwargs['dir'])
        return temp_file(*args, **kwargs)

    monkeypatch.setattr(local_ocr, 'TemporaryFile', record)
    with create_app().test_client() as client:
        response = client.post("/api/ocr", headers=HEADERS, data={"language": "eng", "files": (
            io.BytesIO(image_bytes()), "../../should-not-exist.png")})
        assert response.json["errors"] == []
    assert paths and all(path == private / 'tmp' for path in paths)
    assert not list((private / 'tmp').iterdir())


def test_health(client, monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "languages": ["eng", "rus", "eng+rus"],
                             "engines": {"local": {"available": True},
                                         "ollama": {"available": False, "model": "gemma4:31b"}}}
