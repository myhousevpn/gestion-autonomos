"""File storage for invoice documents.

* Files live OUTSIDE ``/static`` (in ``UPLOAD_FOLDER/<user_id>/``) and are only
  served through an authenticated route that checks ownership.
* The real content type is detected from the file's magic bytes; the
  extension/declared MIME type is never trusted.
* Stored names are random UUIDs; the original name is kept in the DB.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import Document

MAGIC = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"RIFF", "image/webp", "webp"),  # + 'WEBP' at offset 8, checked below
]


class UploadError(ValueError):
    pass


def detect_type(head: bytes) -> tuple[str, str] | None:
    for sig, mime, ext in MAGIC:
        if head.startswith(sig):
            if mime == "image/webp" and head[8:12] != b"WEBP":
                continue
            return mime, ext
    return None


def user_dir(user_id: int) -> Path:
    path = Path(current_app.config["UPLOAD_FOLDER"]) / str(int(user_id))
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_bytes(user_id: int, data: bytes, original_name: str, *, invoice_id=None, filing_id=None,
               kind: str = "factura", generated: bool = False) -> Document:
    if not data:
        raise UploadError("El fichero está vacío.")
    if len(data) > current_app.config["MAX_CONTENT_LENGTH"]:
        raise UploadError("El fichero supera el tamaño máximo permitido.")
    detected = detect_type(data[:16])
    if not detected:
        raise UploadError("Formato no admitido. Sube un PDF o una imagen (PNG, JPG, WEBP).")
    mime, ext = detected
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = user_dir(user_id) / stored
    with open(path, "wb") as fh:
        fh.write(data)
    os.chmod(path, 0o600)
    doc = Document(user_id=user_id, invoice_id=invoice_id, filing_id=filing_id, kind=kind,
                   original_name=(secure_filename(original_name) or f"documento.{ext}")[:255],
                   stored_name=stored, mime_type=mime, size_bytes=len(data),
                   sha256=hashlib.sha256(data).hexdigest(), generated=generated)
    db.session.add(doc)
    db.session.flush()  # assign id (needed to build URLs right away)
    return doc


def save_upload(user_id: int, file: FileStorage, **kwargs) -> Document:
    if not file or not file.filename:
        raise UploadError("No se ha seleccionado ningún fichero.")
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in current_app.config["ALLOWED_UPLOAD_EXTENSIONS"]:
        raise UploadError("Extensión no permitida. Usa PDF, PNG, JPG o WEBP.")
    return save_bytes(user_id, file.read(), file.filename, **kwargs)


def document_path(doc: Document) -> Path:
    return user_dir(doc.user_id) / doc.stored_name


def delete_document(doc: Document) -> None:
    try:
        document_path(doc).unlink(missing_ok=True)
    finally:
        db.session.delete(doc)
