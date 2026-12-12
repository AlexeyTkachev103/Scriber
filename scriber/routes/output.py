"""Layout preset and document download endpoints."""
import io

from flask import Blueprint, jsonify, request, send_file
from PIL import Image
from reportlab.platypus.doctemplate import LayoutError

from ..documents.layout import consensus, normalize
from ..documents.pdf_export import formatted_pdf, text_pdf, searchable_pdf
from ..documents.transcript import flowing_text, plain_text
from ..documents.word_export import word_document
from ..settings import MAX_BATCH, MAX_DOCUMENT, MAX_DOCUMENT_TEXT, MAX_PAGE_TEXT

routes = Blueprint("output", __name__)

@routes.post("/api/preset")
def preset():
    if request.content_length and request.content_length > 512_000:
        return jsonify(error="Expected a format preset under 512 KB"), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Expected a JSON format preset"), 400
    if "estimates" in payload:
        estimates = payload["estimates"]
        if not isinstance(estimates, list) or not 1 <= len(estimates) <= MAX_DOCUMENT or any(not isinstance(item, dict) for item in estimates):
            return jsonify(error=f"Expected 1 to {MAX_DOCUMENT} scan estimates"), 400
        return jsonify(format=consensus(estimates))
    value = payload.get("format")
    if not isinstance(value, dict) or not any(isinstance(value.get(key), dict) for key in ("page", "styles")):
        return jsonify(error="Choose a JSON format preset with page or style settings"), 400
    return jsonify(format=normalize(value))


@routes.post("/api/export")
def export():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Expected a JSON object"), 400
    pages = payload.get("pages")
    title = payload.get("title", "Scriber document")
    mode = payload.get("mode")
    if mode not in ("text", "searchable", "txt", "docx"):
        return jsonify(error="Mode must be text, searchable, txt or docx"), 400
    if not isinstance(title, str) or len(title) > 300:
        return jsonify(error="Title must be text, up to 300 characters"), 400
    limit = MAX_BATCH if mode == "searchable" else MAX_DOCUMENT
    if not isinstance(pages, list) or not 1 <= len(pages) <= limit:
        return jsonify(error=f"Provide 1 to {limit} pages for this format"), 400
    if any(not isinstance(page, dict) or not isinstance(page.get("text"), str)
           or len(page["text"]) > MAX_PAGE_TEXT for page in pages):
        return jsonify(error=f"Each page requires text up to {MAX_PAGE_TEXT} characters"), 400
    if sum(len(page["text"]) for page in pages) > MAX_DOCUMENT_TEXT:
        return jsonify(error="Document text is too long. Export it in smaller parts."), 400
    if mode == "searchable" and any(not isinstance(page.get("preview"), str)
                                    or not page["preview"].startswith("data:image/jpeg;base64,") for page in pages):
        return jsonify(error="Searchable pages require JPEG data URL previews"), 400
    use_format = payload.get("format") if mode in ("text", "docx") else None
    if use_format is not None and not isinstance(use_format, dict):
        return jsonify(error="Format preset must be an object"), 400
    spec = normalize(use_format) if isinstance(use_format, dict) else None
    keep = payload.get("keep_breaks", mode in ("text", "searchable")) is True
    flow = payload.get("flow_pages") is True
    suffix, mime = "pdf", "application/pdf"
    try:
        if mode == "txt":
            suffix, mime = "txt", "text/plain"
            text = (flowing_text(pages, keep_breaks=keep) if flow else
                    "\n\f\n".join(plain_text(page, keep_breaks=keep) for page in pages))
            output = io.BytesIO((text + "\n").encode("utf-8"))
        elif mode == "docx":
            suffix, mime = "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            output = word_document(pages, title, keep_breaks=keep, preset=spec, flow_pages=flow)
        elif mode == "searchable":
            output = searchable_pdf(pages, title)
        elif spec:
            output = formatted_pdf(pages, title, spec, keep_breaks=keep, flow_pages=flow)
        else:
            output = text_pdf(pages, title, keep_breaks=keep, flow_pages=flow)
    except (ValueError, OSError, LayoutError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return jsonify(error="Invalid image preview or document content. Check the page and layout settings."), 400
    return send_file(output, mimetype=mime, as_attachment=True, download_name="scriba." + suffix)
