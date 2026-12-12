"""Loopback-only, single-worker local production server."""
import os

bind = f"127.0.0.1:{int(os.environ.get('PORT', '8782'))}"
workers = 1
# A separate request must be able to cancel an active Tesseract page.
threads = 4
# Twenty images may each consume the 45-second OCR deadline.
timeout = 1000
graceful_timeout = 1000
accesslog = None
errorlog = "-"
