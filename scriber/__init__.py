"""Build the Flask app and register feature routes."""
import warnings

from flask import Flask, jsonify, request
from PIL import Image
from pillow_heif import register_heif_opener

from .ocr.ocr_jobs import OcrJobs
from .routes import ocr, output, pdf, setup, translation
from .settings import LEGACY_MUTATION_HEADER, MAX_IMAGE_PIXELS, MAX_REQUEST_BYTES, MUTATION_HEADER, OCR_TIMEOUT, ROOT, private_tmp
from .uploads import UploadRequest


def create_app():
    register_heif_opener()
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    app = Flask(__name__, static_folder=ROOT / "static")
    app.request_class = UploadRequest
    app.config.update(MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES, OCR_TIMEOUT=OCR_TIMEOUT, UPLOAD_TMP=private_tmp())
    app.extensions["ocr_jobs"] = OcrJobs()

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(error="Maximum 100 MB per request"), 413

    @app.before_request
    def protect_mutations():
        if request.content_length and request.content_length > MAX_REQUEST_BYTES:
            return too_large(None)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            value = request.headers.get(MUTATION_HEADER, request.headers.get(LEGACY_MUTATION_HEADER))
            if value != "1":
                return jsonify(error=f"{MUTATION_HEADER}: 1 header required"), 403

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    for feature in (ocr, output, pdf, setup, translation):
        app.register_blueprint(feature.routes)
    return app
