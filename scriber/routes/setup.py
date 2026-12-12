"""Engine discovery, setup guidance and the generated test image."""
import os
from secrets import randbelow

from flask import Blueprint, current_app, jsonify, request
from PIL import Image, ImageDraw, ImageFont
import pytesseract

from ..documents.layout import KINDS, PAGE_OPTIONS, STYLE_OPTIONS, TOGGLES, normalize
from ..documents.pdf_import import MAX_PDF_BYTES
from ..ocr import local_ocr
from ..ocr.recognition import validated_options
from ..providers import local_ollama, ocr_providers
from ..providers.dispatch import CLOUD_LANGUAGES, ENGINES, api_config, api_transcription
from ..providers.ollama_ocr import MODEL
from ..settings import MAX_BATCH, MAX_DOCUMENT
from ..translation import TRANSLATION_LANGUAGES

routes = Blueprint("setup", __name__)

@routes.get("/api/tesseract/setup")
def tesseract_setup():
    try:
        settings = validated_options("local", False, request.args)
        return jsonify(local_ocr.setup_state(settings["language"], settings["profile"], settings["detect"]))
    except ValueError as exc:
        return jsonify(ready=False, message=str(exc))


@routes.post("/api/engine/test")
def test_engine():
    if request.content_length and request.content_length > 12_000:
        return jsonify(status="not_working", error="Expected OCR test settings, not an uploaded image"), 400
    value = request.get_json(silent=True)
    engine = value.get("engine") if isinstance(value, dict) else None
    if not isinstance(engine, str) or engine not in ENGINES:
        return jsonify(status="not_working", error="Choose an OCR engine to test"), 400
    # Only small settings are accepted. Test images always originate here, never from a browser upload.
    fields = {key: value[key] for key in ("language", "profile", "layout", "model", "enhance", "detect", "retry_layout")
              if isinstance(value.get(key), str)}
    try:
        settings = validated_options(engine, False, fields)
        config, setup_note = None, ""
        if engine == "local":
            setup_note = local_ocr.check_test_settings(settings["language"], settings["profile"], settings["detect"])
            settings["timeout"] = min(current_app.config["OCR_TIMEOUT"], 15)
        elif engine == "ollama_local":
            local_ollama.check_model(settings["model"], vision=True)
        else:
            config = api_config(engine, value.get("test_consent") is True, probe=True)
        code = str(randbelow(900000) + 100000)
        with Image.new("RGB", (640, 180), "white") as image:
            ImageDraw.Draw(image).text((40, 35), code, fill="black", font=ImageFont.load_default(size=80))
            if engine == "local":
                text = local_ocr.recognize(image, **settings)["text"]
            elif engine == "ollama_local":
                text = local_ollama.transcribe(image, settings["model"], local_ollama.PLAIN_PROMPT, settings["language_hint"])
            else:
                text = api_transcription(engine, image, config, settings, probe=True)
        if code not in "".join(text.split()):
            raise RuntimeError("The result did not match the test image. Check that the selected model can read images.")
    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError):
        return jsonify(status="not_working", error="Tesseract could not read the generated test image. "
                       "Check Tesseract and the selected language models on the server."), 503
    except (ValueError, RuntimeError) as exc:
        return jsonify(status="not_working", error=str(exc)), 400 if isinstance(exc, ValueError) else 503
    message = "The engine read the generated test image correctly."
    return jsonify(status="working", message=f"{message} {setup_note}" if setup_note else message)


@routes.get("/api/options")
def options():
    profiles = {profile: [key for key in local_ocr.LANGUAGES if key in local_ocr.installed(profile)]
                for profile in ("fast", "best")}
    providers = ocr_providers.options()
    providers.update(local=dict(label="Tesseract (local)", configured=any(profiles.values()), remote=False),
                     ollama_local=dict(label="Ollama (local)", configured=True, remote=False),
                     ollama=dict(label="Ollama Cloud", configured=bool(os.environ.get("OLLAMA_API_KEY", "").strip()),
                                 remote=True, model=MODEL, setup="Set OLLAMA_API_KEY on the server and restart Scriber."))
    return jsonify(languages=local_ocr.LANGUAGES, profiles=profiles, cloud_languages=CLOUD_LANGUAGES, providers=providers,
                   translation_languages=TRANSLATION_LANGUAGES, script_detection=local_ocr.script_directory() is not None,
                   prompts=local_ollama.PROMPTS, model=local_ollama.MODEL, format=normalize(),
                   kinds=KINDS, page_options=PAGE_OPTIONS, style_options=STYLE_OPTIONS, toggles=TOGGLES,
                   limits={"pages": MAX_DOCUMENT, "searchable": MAX_BATCH, "pdf_bytes": MAX_PDF_BYTES})


@routes.post("/api/ollama/models")
def ollama_models():
    payload = request.get_json(silent=True)
    model = payload.get("model") if isinstance(payload, dict) else None
    try:
        if model:
            local_ollama.check_model(model, vision=True)
        return jsonify(models=local_ollama.models(), vision_checked=bool(model))
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503


@routes.get("/api/health")
def health():
    local_ready = any(local_ocr.installed(profile).intersection(local_ocr.LANGUAGES) for profile in ("fast", "best"))
    return jsonify(status="ok", languages=CLOUD_LANGUAGES, engines={
        "local": {"available": local_ready},
        "ollama": {"available": bool(os.environ.get("OLLAMA_API_KEY", "").strip()), "model": MODEL},
    })
