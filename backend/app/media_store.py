"""
Shared PostgreSQL media fallback for ephemeral Render deployments (USE_S3=False).

Both `smart-fyp-management` (User Portal) and `Smart-Fyp-Admin` (Admin Portal)
run as separate Render containers sharing one Neon PostgreSQL database.
When S3 / Cloudflare R2 is not configured (`USE_S3=False`), files saved to
local disk on one container cannot be read by the other container and are wiped
on container restarts. Mirroring uploaded files (<= 15 MB) into
`app_storedmediafile` guarantees reliable cross-portal preview & download.
"""
import io
import logging
import mimetypes
import os

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)

MAX_DB_MEDIA_BYTES = 15 * 1024 * 1024  # 15 MB cap per file in PostgreSQL fallback


def normalize_media_path(raw_path):
    if not raw_path:
        return ""
    text = str(raw_path).replace("\\", "/").strip().lstrip("/")
    if text.startswith("media/"):
        text = text[len("media/"):]
    norm = os.path.normpath(text).replace("\\", "/").lstrip("/")
    if not norm or norm == "." or norm.startswith("..") or os.path.isabs(norm) or ".." in norm.split("/"):
        return ""
    return norm


def _read_bytes(source):
    if source is None:
        return None
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if hasattr(source, "read"):
        pos = None
        try:
            if hasattr(source, "tell"):
                pos = source.tell()
            if hasattr(source, "seek"):
                source.seek(0)
            data = source.read()
        finally:
            if pos is not None and hasattr(source, "seek"):
                try:
                    source.seek(pos)
                except Exception:
                    pass
        if isinstance(data, (bytes, bytearray, memoryview)):
            return bytes(data)
    return None


def persist_media_file_to_db(rel_path, file_source, content_type=None, max_bytes=MAX_DB_MEDIA_BYTES):
    """
    Mirror a saved file into `app_storedmediafile` when cloud storage (S3/R2) is
    not active. Safe inside or outside `transaction.atomic()` (uses a savepoint).
    """
    if getattr(settings, "USE_S3", False) and getattr(settings, "AWS_STORAGE_BUCKET_NAME", ""):
        return False

    norm_path = normalize_media_path(rel_path)
    if not norm_path:
        return False

    try:
        data = _read_bytes(file_source)
        if not data or len(data) > max_bytes:
            return False

        guessed_ct = content_type
        if not guessed_ct:
            guessed_ct = getattr(file_source, "content_type", None)
        if not guessed_ct:
            guessed_ct, _ = mimetypes.guess_type(norm_path)
        guessed_ct = (guessed_ct or "application/octet-stream")[:120]

        from .models import StoredMediaFile

        with transaction.atomic():
            StoredMediaFile.objects.update_or_create(
                path=norm_path,
                defaults={
                    "content": data,
                    "content_type": guessed_ct,
                    "size": len(data),
                },
            )
        return True
    except Exception as exc:
        logger.warning("Could not mirror media '%s' to DB fallback: %s", norm_path, exc)
        return False


def load_media_file_from_db(candidate_paths):
    """
    Load a file from `app_storedmediafile` matching any normalized path in
    `candidate_paths`. Returns `(BytesIO, content_type, matched_path)` or
    `(None, None, None)`.
    """
    normalized = []
    seen = set()
    for raw in candidate_paths or []:
        norm = normalize_media_path(raw)
        if norm and norm not in seen:
            seen.add(norm)
            normalized.append(norm)
    if not normalized:
        return None, None, None

    try:
        from .models import StoredMediaFile

        with transaction.atomic():
            rows = {
                row.path: row
                for row in StoredMediaFile.objects.filter(path__in=normalized)
            }
        for path in normalized:
            row = rows.get(path)
            if row and row.content:
                return io.BytesIO(bytes(row.content)), (row.content_type or None), row.path
    except Exception as exc:
        logger.warning("Could not read media from DB fallback: %s", exc)
    return None, None, None
