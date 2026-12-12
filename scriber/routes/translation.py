"""Transcript-only translation endpoint."""
from flask import Blueprint, jsonify, request

from ..translation import translate

routes = Blueprint("translation", __name__)

@routes.post("/api/translate")
def translate_page():
    request.max_content_length = 3 * 1024 * 1024  # One page, including escaped Unicode.
    if request.content_length and request.content_length > request.max_content_length:
        return jsonify(error="Translation requests are limited to one page and 3 MB."), 413
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) - {"engine", "model", "text", "source", "target", "cloud_consent"}:
        return jsonify(error="Send one transcript page as JSON. Translation does not accept images or files."), 400
    try:
        translated = translate(payload)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503
    return jsonify(text=translated)
