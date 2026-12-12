"""Paths, local configuration and shared API limits."""
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private"
MAX_REQUEST_BYTES = 100 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
OCR_TIMEOUT = 45
MUTATION_HEADER = "X-Scriber"
LEGACY_MUTATION_HEADER = "X-Scriba"

MAX_BATCH = 20
MAX_DOCUMENT = 200
MAX_PAGE_TEXT = 200_000
MAX_DOCUMENT_TEXT = 2_000_000


def private_tmp():
    """Keep temporary inputs in the project's non-public, owner-only directory."""
    scratch = PRIVATE / "tmp"
    for directory in (PRIVATE, scratch):
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or (os.name == "posix" and directory.stat().st_mode & 0o077):
            raise RuntimeError("Private storage must be a real directory with owner-only permissions (chmod 700).")
    return scratch


def load_settings():
    private_tmp()
    load_dotenv(PRIVATE / ".env", override=False)
