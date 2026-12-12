"""Spool uploads privately and decode only supported, bounded images."""
from tempfile import SpooledTemporaryFile

from flask import Request, current_app
from PIL import Image, ImageOps

from .settings import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS

FORMATS = {"JPEG", "PNG", "HEIF", "WEBP", "BMP", "TIFF"}


class UploadRequest(Request):
    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        # Match Werkzeug's in-memory threshold, but keep larger uploads under private/tmp.
        stream = SpooledTemporaryFile(max_size=500 * 1024, mode="w+b", dir=current_app.config["UPLOAD_TMP"])
        self._parsing_uploads.append(stream)
        return stream

    def _load_form_data(self):
        self._parsing_uploads = []
        try:
            super()._load_form_data()
        finally:
            # Requests close their completed uploads; a malformed multipart can leave others behind.
            files = self.__dict__.get("files")
            completed = {upload.stream for _, upload in files.items(multi=True)} if files is not None else set()
            for stream in self._parsing_uploads:
                if stream not in completed:
                    stream.close()
            self._parsing_uploads.clear()


def open_image(upload):
    upload.stream.seek(0, 2)
    if upload.stream.tell() > MAX_IMAGE_BYTES:
        raise ValueError("Maximum 20 MB per file")
    upload.stream.seek(0)
    with Image.open(upload.stream) as source:
        if source.format not in FORMATS:
            raise ValueError("Use JPEG, PNG, HEIC, WebP, BMP or TIFF images")
        if source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError("Maximum 40 million pixels per image")
        with ImageOps.exif_transpose(source) as oriented:
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                with oriented.convert("RGBA") as rgba, Image.new("RGBA", rgba.size, "white") as background:
                    with Image.alpha_composite(background, rgba) as composited:
                        return composited.convert("RGB")
            return oriented.convert("RGB")
