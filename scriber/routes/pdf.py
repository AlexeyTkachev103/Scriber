"""Inspect PDFs and stream imported pages in the selected order."""
import io
import json

from flask import Blueprint, Response, jsonify, request

from ..documents.pdf_import import PdfImportError, PdfSource
from ..settings import MAX_DOCUMENT, MAX_PAGE_TEXT

routes = Blueprint("pdf", __name__)

def uploaded_pdf():
    uploads = request.files.getlist("file")
    if len(uploads) != 1 or not uploads[0].filename:
        raise PdfImportError("Choose one PDF file.")
    upload = uploads[0]
    source = PdfSource(upload.stream)
    # PDFium retains the original stream. Hand it off before Flask closes the upload.
    upload.stream = io.BytesIO()
    return source


@routes.post("/api/pdf/info")
def pdf_info():
    try:
        with uploaded_pdf() as source:
            return jsonify(pages=source.pages)
    except PdfImportError as exc:
        return jsonify(error=str(exc)), exc.status


@routes.post("/api/pdf/import")
def pdf_import():
    source = None
    try:
        source = uploaded_pdf()
        if "page_numbers" in request.form:
            if "first" in request.form or "last" in request.form:
                raise PdfImportError("Choose a page range or list of page numbers, not both.")
            selected = source.selection(request.form["page_numbers"], MAX_DOCUMENT)
        else:
            selected = source.range(request.form.get("first", "1"), request.form.get("last", str(source.pages)), MAX_DOCUMENT)
    except PdfImportError as exc:
        if source is not None:
            source.close()
        return jsonify(error=str(exc)), exc.status
    force_ocr = request.form.get("force_ocr") == "true"

    def pages():
        with source:
            for number in selected:
                try:
                    event = source.read_page(number, force_ocr=force_ocr, text_limit=MAX_PAGE_TEXT)
                except PdfImportError as exc:
                    event = {"page": number, "error": str(exc)}
                yield json.dumps(event) + "\n"
        yield '{"done":true}\n'

    response = Response(pages(), mimetype="application/x-ndjson",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    response.call_on_close(source.close)
    return response
