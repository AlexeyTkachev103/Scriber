"""Short-lived capabilities for cancelling a single Tesseract request."""
from dataclasses import dataclass, field
from threading import Event, Lock
from time import monotonic
from uuid import uuid4


class OcrCancelled(Exception):
    """The owner of an OCR request cancelled it."""


def check_cancelled(event):
    if event is not None and event.is_set():
        raise OcrCancelled()


@dataclass
class Job:
    expires: float
    event: Event = field(default_factory=Event)
    finished: Event = field(default_factory=Event)
    started: bool = False


class OcrJobs:
    def __init__(self):
        self._jobs = {}
        self._lock = Lock()

    def _expire(self):
        now = monotonic()
        for key in [key for key, job in self._jobs.items() if not job.started and job.expires < now]:
            del self._jobs[key]

    def reserve(self):
        with self._lock:
            self._expire()
            if len(self._jobs) >= 64:
                raise RuntimeError('Too many pending OCR requests. Try again shortly.')
            key = uuid4().hex
            self._jobs[key] = Job(monotonic() + 180)
            return key

    def claim(self, key):
        with self._lock:
            self._expire()
            job = self._jobs.get(key)
            if job is None or job.started:
                raise ValueError('This OCR request has expired or already started. Try again.')
            if job.event.is_set():
                del self._jobs[key]
                raise OcrCancelled()
            if any(other.started and not other.event.is_set() for other in self._jobs.values()):
                del self._jobs[key]
                raise RuntimeError('Tesseract is working on another page. Try again shortly.')
            job.started = True
            return job.event

    def cancel(self, key):
        with self._lock:
            self._expire()
            job = self._jobs.get(key)
            if job is None:
                return
            job.event.set()
            # Keep a not-yet-started job cancelled if its upload is still in flight.
            if not job.started:
                job.expires = min(job.expires, monotonic() + 15)
                return
        job.finished.wait(timeout=.8)

    def finish(self, key):
        with self._lock:
            job = self._jobs.pop(key, None)
            if job is not None:
                job.finished.set()
