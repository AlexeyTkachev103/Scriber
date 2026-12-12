"""Validate recognition settings and process ordered batches of uploaded images."""
import base64
import io
from uuid import uuid4

import pytesseract
from PIL import Image, ImageOps

from ..documents.layout import consensus, normalize
from ..providers import local_ollama
from ..providers.dispatch import API_ENGINES, CLOUD_LANGUAGES, ENGINES, LOCAL_ENGINES, api_config, api_transcription
from ..settings import MAX_BATCH, MAX_PAGE_TEXT, OCR_TIMEOUT
from ..uploads import open_image
from . import local_ocr
from .ocr_jobs import check_cancelled
from .recognition_text import join_wrapped_words, selected_elements, structure_instructions

DEFAULT_LANGUAGE = "eng"


def ai_language_hint(language):
    if language == "auto":
        return ""
    if not language:
        raise ValueError("Choose a text language or use Automatic (AI).")
    return ", ".join(local_ocr.LANGUAGES[code] for code in local_ocr.language_codes(language))


def validated_options(engine, scan, form, *, elements=(), timeout=OCR_TIMEOUT):
    if engine in API_ENGINES:
        language = form.get("language", DEFAULT_LANGUAGE if engine == "ollama" else "auto")
        if engine == "ollama":
            if language == "rus+eng":
                language = "eng+rus"
            if language not in CLOUD_LANGUAGES:
                raise ValueError("Choose English, Russian, or both for Ollama Cloud.")
        return dict(language=language, language_hint=ai_language_hint(language), enhance=form.get("enhance") == "true")
    if engine == "local":
        language = form.get("language", DEFAULT_LANGUAGE)
        profile, layout = form.get("profile", "fast"), form.get("layout", "auto")
        if profile not in {"fast", "best"} or layout not in local_ocr.LAYOUTS:
            raise ValueError("Unsupported OCR profile or page layout")
        return dict(language=language, profile=profile, layout=layout, detect=form.get("detect") == "true",
                    enhance=form.get("enhance", "true") == "true", timeout=timeout,
                    retry_layout=form.get("retry_layout", "true") == "true")
    model = form.get("model", local_ollama.MODEL)
    if not local_ollama.valid_name(model):
        raise ValueError("Choose an installed, non-cloud Ollama model")
    structured = bool(elements) or form.get("structured") == "true"
    kind = "scan" if scan else "structured" if structured else "plain"
    custom = form.get("prompt", "").strip()
    if len(custom) > 4000:
        raise ValueError("OCR prompt must be 4000 characters or fewer")
    passes = form.get("passes", "1")
    if scan and passes not in ("1", "2"):
        raise ValueError("Scan passes must be 1 or 2")
    if kind == "structured" and not elements:
        prompt = custom or local_ollama.LEGACY_STRUCTURED_PROMPT
    else:
        prompt = (custom or local_ollama.PROMPTS[kind]) + structure_instructions(elements)
    if not scan and form.get("hint"):
        prompt += "\nPage layout estimate: " + form["hint"][:180]
    return dict(model=model, prompt=prompt, structured=structured,
                language_hint=ai_language_hint(form.get("language", "auto")), passes=int(passes) if scan else 1,
                enhance=form.get("enhance", "true") == "true")


def recognize_uploads(form, uploads, *, timeout=OCR_TIMEOUT, scan=False, cancel=None):
    check_cancelled(cancel)
    engine = form.get("engine", "local")
    if engine not in ENGINES:
        raise ValueError("Unsupported engine")
    if scan and engine not in LOCAL_ENGINES:
        raise ValueError("Format scanning is only available with Tesseract or local Ollama")
    config = api_config(engine, form.get("cloud_consent") == "true") if engine in API_ENGINES else None
    if not uploads:
        raise ValueError("Select at least one image")
    if len(uploads) > MAX_BATCH:
        raise ValueError("Maximum 20 files per request")
    elements = () if scan else selected_elements(form.get("elements"), engine)
    settings = validated_options(engine, scan, form, elements=elements, timeout=timeout)
    if engine == "local":
        local_ocr.choose_languages(settings["language"], local_ocr.installed(settings["profile"]))
    elif engine == "ollama_local":
        local_ollama.check_model(settings["model"], vision=True)

    structure = structure_instructions(elements) if engine in API_ENGINES else ""
    join_words = not scan and form.get("join_words") == "true"
    pages, errors = [], []
    for upload in uploads:
        try:
            check_cancelled(cancel)
            with open_image(upload) as image:
                structured, extra = bool(elements), {}
                if engine == 'local':
                    kwargs = {'cancel': cancel} if cancel is not None else {}
                    result = local_ocr.recognize(image, **settings, **kwargs)
                    check_cancelled(cancel)
                    text = result["text"]
                    extra = {"confidence": round(result["confidence"]), "note": result["note"]}
                    if scan:
                        pages.append(dict(filename=upload.filename, format=normalize(local_ocr.estimate_layout(result), fill=False)))
                        continue
                    if structured:
                        text = local_ocr.mark_headings(result)
                elif engine in API_ENGINES:
                    text = api_transcription(engine, image, config, settings, structure=structure)
                else:
                    with (ImageOps.autocontrast(image, cutoff=1) if settings["enhance"] else image.copy()) as working:
                        if scan:
                            estimate = local_ollama.scan_format(working, settings["model"], settings["prompt"], settings["passes"])
                            pages.append(dict(filename=upload.filename, format=estimate))
                            continue
                        text = local_ollama.transcribe(working, settings["model"], settings["prompt"], settings["language_hint"])
                        structured = settings["structured"]
                if len(text) > MAX_PAGE_TEXT:
                    raise ValueError(f"Transcript exceeds {MAX_PAGE_TEXT} characters")
                if join_words:
                    text, joins = join_wrapped_words(text)
                    if joins:
                        extra["joins"] = joins
                with io.BytesIO() as preview:
                    image.thumbnail((2000, 2000))
                    image.save(preview, "JPEG", quality=85)
                    pages.append(dict(id=uuid4().hex, filename=upload.filename, text=text,
                                      preview="data:image/jpeg;base64," + base64.b64encode(preview.getvalue()).decode("ascii"),
                                      structured=structured, **extra))
        except pytesseract.TesseractError:
            errors.append(dict(filename=upload.filename, error="Tesseract could not read this image. Check the image or OCR settings."))
        except (OSError, ValueError, RuntimeError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            errors.append(dict(filename=upload.filename, error="Image could not be processed: " + str(exc)))
    check_cancelled(cancel)
    if scan:
        return dict(pages=pages, errors=errors, format=consensus([page["format"] for page in pages]) if pages else None)
    return dict(pages=pages, errors=errors)
