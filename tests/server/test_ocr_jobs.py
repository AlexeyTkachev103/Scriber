"""Exercise the local page cancellation API and actual subprocess cleanup."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
import sys
from time import monotonic, sleep

from PIL import Image, ImageDraw, ImageFont
import pytest

from app import app
from scriber.ocr import local_ocr
from scriber.ocr.ocr_jobs import OcrCancelled, OcrJobs

HEADERS = {'X-Scriber': '1'}


def photo():
    with Image.new('RGB', (1100, 360), 'white') as image, BytesIO() as raw:
        draw = ImageDraw.Draw(image)
        draw.text((50, 95), 'CANCELLABLE PAGE', fill='black', font=ImageFont.load_default(size=60))
        image.save(raw, 'PNG')
        return raw.getvalue()


def send_page(job_id, image, endpoint='/api/ocr'):
    with app.test_client() as client:
        return client.post(endpoint, headers=HEADERS, data={
            'job_id':job_id, 'engine':'local', 'layout':'block', 'files':(BytesIO(image), 'page.png'),
        })


def test_job_can_be_claimed_once_and_cancelled_before_the_upload():
    jobs = OcrJobs()
    cancelled = jobs.reserve()
    jobs.cancel(cancelled)
    with pytest.raises(OcrCancelled):
        jobs.claim(cancelled)
    live = jobs.reserve()
    assert not jobs.claim(live).is_set()
    with pytest.raises(ValueError, match='already started'):
        jobs.claim(live)
    jobs.finish(live)
    with pytest.raises(ValueError, match='expired'):
        jobs.claim(live)


@pytest.mark.parametrize('endpoint', ['/api/ocr', '/api/scan'])
def test_cancel_routes_require_guard_and_local_job_id(endpoint):
    with app.test_client() as client:
        assert client.post('/api/ocr/jobs').status_code == 403
        assert client.post('/api/ocr/cancel', json={'job_id': 'a' * 32}).status_code == 403
        assert client.post('/api/ocr/cancel', headers=HEADERS, json={'job_id':'bad'}).status_code == 400
        job = client.post('/api/ocr/jobs', headers=HEADERS).json['job_id']
        assert client.post(endpoint, headers=HEADERS, data={'engine':'ollama_local', 'job_id':job}).status_code == 400
        assert client.post('/api/ocr/cancel', headers=HEADERS, json={'job_id':job}).status_code == 204
        response = send_page(job, photo(), endpoint)
        assert response.status_code == 409 and response.json['status'] == 'cancelled'


def test_reserved_job_reads_real_tesseract_output():
    with app.test_client() as client:
        job = client.post('/api/ocr/jobs', headers=HEADERS).json['job_id']
    response = send_page(job, photo())
    assert response.status_code == 200 and not response.json['errors']
    assert 'CANCELLABLE PAGE' in response.json['pages'][0]['text']


@pytest.mark.skipif(sys.platform == 'win32', reason='Uses a Unix test executable')
@pytest.mark.parametrize('endpoint', ['/api/ocr', '/api/scan'])
def test_cancelling_running_page_terminates_and_reaps_tesseract(tmp_path, monkeypatch, endpoint):
    pid_path = tmp_path / 'tesseract.pid'
    executable = tmp_path / 'stub-tesseract'
    executable.write_text(f'''#!{sys.executable}
import os
from pathlib import Path
from threading import Event
Path({str(pid_path)!r}).write_text(str(os.getpid()))
Event().wait()
''')
    executable.chmod(0o700)
    monkeypatch.setattr(local_ocr.pytesseract.pytesseract, 'tesseract_cmd', str(executable))
    monkeypatch.setattr(local_ocr, 'installed', lambda profile: {'eng'})
    monkeypatch.setitem(app.config, 'OCR_TIMEOUT', 8)
    with app.test_client() as client, ThreadPoolExecutor(max_workers=1) as pool:
        job = client.post('/api/ocr/jobs', headers=HEADERS).json['job_id']
        running = pool.submit(send_page, job, photo(), endpoint)
        try:
            end = monotonic() + 4
            while monotonic() < end and (not pid_path.exists() or not pid_path.stat().st_size):
                sleep(.02)
            pid = int(pid_path.read_text())
            assert not running.done()
        finally:
            assert client.post('/api/ocr/cancel', headers=HEADERS, json={'job_id':job}).status_code == 204
        response = running.result(timeout=3)
        assert response.status_code == 409 and response.json['status'] == 'cancelled'
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
