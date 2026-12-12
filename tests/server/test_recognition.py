"""Language-specific setup, English-only OCR, and Tesseract recognition options."""
import io
import os
from pathlib import Path
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont
import pytest

from app import app
from scriber.ocr import local_ocr

HEADERS = {"X-Scriber": "1"}


def photo(*labels):
    with Image.new("RGB", (1500, 900), "white") as image, io.BytesIO() as raw:
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=60)
        for position, text in labels:
            draw.text(position, text, fill="black", font=font)
        image.save(raw, "PNG")
        return io.BytesIO(raw.getvalue())


def post_ocr(client, image, **settings):
    response = client.post("/api/ocr", headers=HEADERS, data={"files": (image, "page.png"), **settings})
    response.request.environ["wsgi.input"].close()
    return response


@pytest.fixture
def debian_english_only(monkeypatch):
    monkeypatch.setattr(local_ocr, "which", lambda cmd: "/usr/bin/tesseract")
    monkeypatch.setattr(local_ocr, "installed", lambda profile: {"eng"} if profile == "fast" else set())
    monkeypatch.setattr(local_ocr, "script_directory", lambda: None)
    monkeypatch.setattr(local_ocr.platform, "system", lambda: "Linux")
    monkeypatch.setattr(local_ocr.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu"})
    monkeypatch.delenv("SCRIBER_TESSDATA_FAST", raising=False)
    monkeypatch.delenv("SCRIBER_TESSDATA_BEST", raising=False)


@pytest.mark.parametrize("language,package", [("eng+fra", "tesseract-ocr-fra"), ("eng+rus", "tesseract-ocr-rus"),
    ("eng+jpn", "tesseract-ocr-jpn"), ("eng+chi_sim", "tesseract-ocr-chi-sim")])
def test_guide_lists_only_selected_missing_language(debian_english_only, language, package):
    with app.test_client() as client:
        response = client.get("/api/tesseract/setup", query_string={"language": language})
        assert response.status_code == 200 and not response.json["ready"]
        assert re.findall(r"`([^`]+)`", response.json["message"]) == [f"sudo apt install {package}"]
        probe = client.post("/api/engine/test", headers=HEADERS, json={"engine": "local", "language": language})
        assert probe.json == {"status": "not_working", "error": response.json["message"]}


def test_best_data_has_separate_instructions_not_package_install(debian_english_only):
    with app.test_client() as client:
        response = client.get("/api/tesseract/setup", query_string={"language": "fra", "profile": "best"})
    message = response.json["message"]
    assert not response.json["ready"] and "fra.traineddata" in message and "SCRIBER_TESSDATA_BEST" in message
    assert "apt install" not in message and "rus.traineddata" not in message and "eng.traineddata" not in message


def test_custom_fast_data_dir_guides_the_selected_files(debian_english_only, monkeypatch):
    monkeypatch.setenv("SCRIBER_TESSDATA_FAST", "/some/configured/path")
    status = local_ocr.setup_state("eng+fra", "fast")
    assert not status["ready"] and "fra.traineddata" in status["message"]
    assert "SCRIBER_TESSDATA_FAST" in status["message"] and "apt install" not in status["message"]


def test_optional_script_detection_suggests_only_osd_and_does_not_block_ocr(debian_english_only):
    ready = local_ocr.setup_state("eng", "fast")
    script = local_ocr.setup_state("eng", "fast", detect=True)
    assert ready["ready"] and "apt install" not in ready["message"]
    assert script["ready"] and re.findall(r"`([^`]+)`", script["message"]) == ["sudo apt install tesseract-ocr-osd"]


def test_binary_setup_defaults_to_english_only(debian_english_only, monkeypatch):
    monkeypatch.setattr(local_ocr, "which", lambda cmd: None)
    with app.test_client() as client:
        data = client.get("/api/tesseract/setup").json
        assert not data["ready"] and "Tesseract is not installed" in data["message"]
        assert re.findall(r"`([^`]+)`", data["message"]) == ["sudo apt install tesseract-ocr tesseract-ocr-eng"]
        probe = client.post("/api/engine/test", headers=HEADERS, json={"engine": "local"})
        assert probe.json["error"] == data["message"]


def test_tessdata_path_with_windows_separators_stays_one_argument(monkeypatch):
    path = r'C:\Program Files\Tesseract-OCR\tessdata'

    def list_languages(command, **kwargs):
        assert command[1:] == ['--list-langs', '--tessdata-dir', path]
        return subprocess.CompletedProcess(command, 0, stdout='List of available languages (2):\r\neng\r\nosd\r\n')

    monkeypatch.setattr(local_ocr, 'run', list_languages)
    local_ocr._installed.cache_clear()
    try:
        assert local_ocr._installed('fast', path, '') == {'eng', 'osd'}
    finally:
        local_ocr._installed.cache_clear()


def test_real_defaults_work_with_only_english_installed(tmp_path, monkeypatch):
    native_data = local_ocr.data_dir("fast") or os.getenv("TESSDATA_PREFIX")
    if not native_data:
        # Tesseract reports the active system data directory when no override is set.
        result = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=5, check=True)
        native_data = result.stdout.split('"')[1]
    (tmp_path / "eng.traineddata").symlink_to(Path(native_data) / "eng.traineddata")
    monkeypatch.delenv("SCRIBER_TESSDATA_FAST", raising=False)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    with app.test_client() as client:
        assert client.get("/api/options").json["profiles"]["fast"] == ["eng"]
        assert client.get("/api/tesseract/setup").json["ready"]
        result = post_ocr(client, photo(((80, 90), "TEST PAGE IN ENGLISH")))
        assert result.status_code == 200 and not result.json["errors"], result.json
        assert "TEST PAGE IN ENGLISH" in result.json["pages"][0]["text"]
        probe = client.post("/api/engine/test", headers=HEADERS, json={"engine": "local"})
        assert probe.json["status"] == "working", probe.json


def test_real_sparse_layout_reads_scattered_labels_without_retry():
    with app.test_client() as client:
        result = post_ocr(client, photo(((80, 80), "LEFT LABEL"), ((960, 340), "RIGHT NOTE"),
                                       ((430, 700), "BOTTOM CODE 42")), layout="sparse", retry_layout="false")
    assert result.status_code == 200 and not result.json["errors"], result.json
    text = result.json["pages"][0]["text"]
    assert all(value in text for value in ("LEFT LABEL", "RIGHT NOTE", "BOTTOM CODE 42")), text


@pytest.mark.parametrize("retry,psms", [("false", [11]), ("true", [11, 3])])
def test_retry_flag_controls_alternate_pass(retry, psms, monkeypatch):
    ran = []

    def fake(image, language, directory, psm, output, timeout, cancel):
        ran.append(psm)
        return {key: [value] for key, value in dict(text="TEST", conf=5 if psm == 11 else 80,
                                                   block_num=1, par_num=1, line_num=1, left=2, top=3,
                                                   width=20, height=10).items()}

    monkeypatch.setattr(local_ocr, "_tesseract_output", fake)
    monkeypatch.setattr(local_ocr, "installed", lambda profile: {"eng"})
    with app.test_client() as client:
        result = post_ocr(client, photo(((90, 90), "FIRST")), layout="sparse", retry_layout=retry)
    assert result.json["pages"][0]["confidence"] == (80 if len(psms) == 2 else 5)
    assert ran == psms


def test_photo_contrast_changes_ocr_input_without_mutating_the_source(monkeypatch):
    seen = []

    def fake(image, *args):
        seen.append(image.getextrema())
        return {"text": ["TEST"], "conf": [99], "block_num": [1], "par_num": [1], "line_num": [1],
                "left": [1], "top": [1], "width": [10], "height": [10]}

    monkeypatch.setattr(local_ocr, "_tesseract_output", fake)
    monkeypatch.setattr(local_ocr, "installed", lambda profile: {"eng"})
    with Image.new("L", (100, 100), 182) as image:
        image.paste(135, (30, 30, 70, 70))
        for enhance in (False, True):
            local_ocr.recognize(image, language="eng", profile="fast", layout="block", detect=False,
                                enhance=enhance, timeout=1)
        assert image.getextrema() == (135, 182)
    assert seen == [(135, 182), (0, 255)]


def test_same_language_choices_work_as_ai_hints_or_show_engine_limit(monkeypatch):
    from scriber.ocr.recognition import validated_options
    assert validated_options("openai", False, {"language": "fra+eng"})["language_hint"] == "French, English"
    assert validated_options("ollama_local", False, {"language": "fra+eng"})["language_hint"] == "French, English"
    assert validated_options("openrouter", False, {"language": "auto"})["language_hint"] == ""
    assert validated_options("ollama", False, {"language": "rus+eng"})["language"] == "eng+rus"
    monkeypatch.setenv("OLLAMA_API_KEY", "configured-fake-key")
    with app.test_client() as client:
        response = post_ocr(client, photo(((80, 80), "FIRST")), engine="ollama", language="eng+fra", cloud_consent="true")
    assert response.status_code == 400 and "English, Russian, or both" in response.json["error"]
