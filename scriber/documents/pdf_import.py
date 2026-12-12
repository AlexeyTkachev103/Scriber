"""Read text and render pages from PDFs locally. No OCR or providers are called here."""
import base64
from contextlib import closing
from io import BytesIO
from math import isfinite
import re
from threading import Lock

import pypdfium2 as pdfium
from pypdfium2 import raw

MAX_PDF_BYTES = 80 * 1024 * 1024
PREVIEW_SIDE = 1600
OCR_SIDE = 3200
# PDFium is not thread-safe, including calls on separate documents.
_NATIVE = Lock()
_PAGE_NUMBER = re.compile(r"[1-9][0-9]{0,8}\Z")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ufeff]")


class PdfImportError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class PdfSource:
    def __init__(self, stream):
        stream.seek(0, 2)
        if stream.tell() > MAX_PDF_BYTES:
            raise PdfImportError("PDFs must be at most 80 MB.", 413)
        stream.seek(0)
        if b"%PDF-" not in stream.read(1024):
            raise PdfImportError("This file is not a readable PDF.")
        stream.seek(0)
        with _NATIVE:
            try:
                self._document = pdfium.PdfDocument(stream, autoclose=True)
            except pdfium.PdfiumError as exc:
                if exc.err_code in {raw.FPDF_ERR_PASSWORD, raw.FPDF_ERR_SECURITY}:
                    raise PdfImportError("Password-protected or encrypted PDFs are not supported.") from None
                raise PdfImportError("This file is not a readable PDF.") from None
            try:
                if raw.FPDF_GetSecurityHandlerRevision(self._document) >= 0:
                    raise PdfImportError("Password-protected or encrypted PDFs are not supported.")
                self.pages = len(self._document)
                if self.pages < 1:
                    raise PdfImportError("This PDF contains no pages.")
            except Exception:
                self._document.close()
                raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        with _NATIVE:
            if self._document is not None:
                self._document.close()
                self._document = None

    def range(self, first, last, limit):
        if not (_PAGE_NUMBER.fullmatch(first) and _PAGE_NUMBER.fullmatch(last)):
            raise PdfImportError("Enter whole PDF page numbers greater than zero.")
        first, last = int(first), int(last)
        if not 1 <= first <= last <= self.pages:
            raise PdfImportError(f"Choose a page range from 1 to {self.pages}.")
        if last - first + 1 > limit:
            raise PdfImportError(f"Choose up to {limit} PDF pages per import.")
        return range(first, last + 1)

    def selection(self, page_numbers, limit):
        if len(page_numbers) > limit * 10:
            raise PdfImportError(f"Choose up to {limit} PDF pages per import.")
        values = page_numbers.split(",")
        if len(values) > limit:
            raise PdfImportError(f"Choose up to {limit} PDF pages per import.")
        if not all(_PAGE_NUMBER.fullmatch(value) for value in values):
            raise PdfImportError("Enter whole PDF page numbers greater than zero.")
        numbers = [int(value) for value in values]
        if len(set(numbers)) != len(numbers) or max(numbers) > self.pages:
            raise PdfImportError(f"Choose distinct page numbers from 1 to {self.pages}.")
        return numbers

    def read_page(self, number, *, force_ocr, text_limit):
        try:
            with _NATIVE, closing(self._document[number - 1]) as page:
                text = None if force_ocr else _read_text(page, text_limit)
                preview = _render(page, OCR_SIDE if text is None else PREVIEW_SIDE)
        except (pdfium.PdfiumError, OSError, RuntimeError, MemoryError, ValueError):
            raise PdfImportError("This page could not be rendered.") from None
        return {"page": number, "text": text, "preview": preview}


def _read_text(page, limit):
    try:
        with closing(page.get_textpage()) as text_page:
            if text_page.count_chars() > limit:
                return None
            text = text_page.get_text_bounded()
    except pdfium.PdfiumError:
        return None
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    return text if text and len(text) <= limit else None


def _render(page, max_side):
    width, height = page.get_size()
    if not all(isfinite(dimension) and dimension > 0 for dimension in (width, height)):
        raise ValueError("Invalid page dimensions")
    scale = min(3.0, (max_side - 1) / max(width, height))
    with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False, limit_image_cache=True)) as bitmap:
        with bitmap.to_pil() as image, BytesIO() as raw_image:
            image.save(raw_image, "JPEG", quality=88)
            return "data:image/jpeg;base64," + base64.b64encode(raw_image.getvalue()).decode("ascii")
