"""OCR, layout scans, and cancellation endpoints."""
import re

from flask import Blueprint, current_app, jsonify, request

from ..ocr.ocr_jobs import OcrCancelled
from ..ocr.recognition import recognize_uploads

routes = Blueprint("ocr", __name__)

JOB_ID = re.compile(r'[a-f0-9]{32}')


def _jobs():
    return current_app.extensions["ocr_jobs"]


def process_images(*, scan=False, cancel=None):
    uploads = request.files.getlist("files") or request.files.getlist("files[]")
    try:
        return jsonify(recognize_uploads(request.form, uploads, timeout=current_app.config["OCR_TIMEOUT"],
                                         scan=scan, cancel=cancel))
    except OcrCancelled:
        raise
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503


@routes.post('/api/ocr/jobs')
def reserve_ocr_job():
    try:
        return jsonify(job_id=_jobs().reserve())
    except RuntimeError as error:
        return jsonify(error=str(error)), 503


@routes.post('/api/ocr/cancel')
def cancel_ocr_job():
    payload = request.get_json(silent=True)
    key = payload.get('job_id') if isinstance(payload, dict) else None
    if not isinstance(key, str) or not JOB_ID.fullmatch(key):
        return jsonify(error='Invalid OCR job ID'), 400
    _jobs().cancel(key)
    return ('', 204)


def process_cancellable_images(*, scan=False):
    key = request.form.get('job_id')
    if key is None:
        return process_images(scan=scan)
    if not JOB_ID.fullmatch(key) or request.form.get('engine', 'local') != 'local':
        return jsonify(error='Use a Tesseract job ID only for local Tesseract requests'), 400
    try:
        cancel = _jobs().claim(key)
        try:
            return process_images(scan=scan, cancel=cancel)
        finally:
            _jobs().finish(key)
    except OcrCancelled:
        return jsonify(status='cancelled', error='This page was cancelled'), 409
    except ValueError as error:
        return jsonify(error=str(error)), 409
    except RuntimeError as error:
        return jsonify(error=str(error)), 503


@routes.post('/api/ocr')
def ocr():
    return process_cancellable_images()


@routes.post('/api/scan')
def scan():
    return process_cancellable_images(scan=True)
