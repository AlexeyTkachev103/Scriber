"""Shared engine IDs, provider configuration, and remote OCR dispatch."""
import os

from PIL import ImageOps

from . import ocr_providers, ollama_ocr

CLOUD_LANGUAGES = ["eng", "rus", "eng+rus"]
LOCAL_ENGINES = {"local", "ollama_local"}
API_ENGINES = {"ollama", *ocr_providers.LABELS}
ENGINES = LOCAL_ENGINES | API_ENGINES


def api_config(engine, consent, *, probe=False):
    missing_consent = "Explicit cloud consent required (cloud_consent=true)"
    if not probe and engine != "custom" and not consent:
        raise ValueError(missing_consent)
    if engine == "ollama":
        config = os.environ.get("OLLAMA_API_KEY", "").strip()
        if not config:
            raise ocr_providers.ProviderError("Ollama Cloud is not configured on this server. Set OLLAMA_API_KEY in private/.env and restart.")
        if len(config) > 4000 or any(not 33 <= ord(char) <= 126 for char in config):
            raise ocr_providers.ProviderError("OLLAMA_API_KEY is not valid. Check the server setting.")
        remote = True
    else:
        config = ocr_providers.configure(engine)
        remote = config.remote
    if remote and not consent:
        raise ValueError("Confirm before running the API test" if probe else missing_consent)
    return config


def api_transcription(engine, image, config, settings, *, probe=False, structure=""):
    extras = {"structure": structure} if structure else {}
    with (ImageOps.autocontrast(image, cutoff=1) if settings["enhance"] else image.copy()) as working:
        if engine == "ollama":
            return ollama_ocr.transcribe(working, settings["language"], config, **extras)
        return ocr_providers.transcribe(config, working, settings["language_hint"], probe=probe, **extras)
