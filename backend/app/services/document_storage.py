from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


CHUNK_SIZE = 64 * 1024
_STORAGE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.(?:pdf|docx|txt)$")


class StorageError(Exception):
    """Raised when a private document cannot be stored or resolved safely."""


class UploadTooLargeError(Exception):
    """Raised when an upload exceeds the configured byte limit."""


class EmptyUploadError(Exception):
    """Raised when an upload contains no bytes."""


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    file_size: int
    content_hash: str


def _storage_root(storage_directory: str) -> Path:
    configured_path = Path(storage_directory).expanduser()
    backend_root = Path(__file__).resolve().parents[2]
    root = (
        configured_path
        if configured_path.is_absolute()
        else backend_root / configured_path
    ).resolve()
    frontend_public = (backend_root.parent / "frontend" / "public").resolve()
    try:
        root.relative_to(frontend_public)
    except ValueError:
        pass
    else:
        raise StorageError("Private storage cannot be inside the frontend public directory.")

    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            root.chmod(0o700)
    except OSError as error:
        raise StorageError("Private document storage is unavailable.") from error
    return root


def store_upload(
    source: BinaryIO,
    extension: str,
    storage_directory: str,
    maximum_size: int,
) -> StoredFile:
    if extension not in {".pdf", ".docx", ".txt"}:
        raise StorageError("Unsupported document extension.")

    root = _storage_root(storage_directory)
    storage_key = f"{uuid.uuid4().hex}{extension}"
    destination = root / storage_key
    digest = hashlib.sha256()
    size = 0
    descriptor: int | None = None

    try:
        descriptor = os.open(
            destination,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as target:
            descriptor = None
            while True:
                block = source.read(CHUNK_SIZE)
                if not block:
                    break
                size += len(block)
                if size > maximum_size:
                    raise UploadTooLargeError
                digest.update(block)
                target.write(block)
            target.flush()
            os.fsync(target.fileno())
    except UploadTooLargeError:
        delete_storage_file(storage_key, storage_directory)
        raise
    except Exception as error:
        if descriptor is not None:
            os.close(descriptor)
        delete_storage_file(storage_key, storage_directory)
        if isinstance(error, OSError):
            raise StorageError("Private document storage is unavailable.") from error
        raise

    if size == 0:
        delete_storage_file(storage_key, storage_directory)
        raise EmptyUploadError

    return StoredFile(
        storage_key=storage_key,
        file_size=size,
        content_hash=digest.hexdigest(),
    )


def resolve_storage_file(storage_key: str, storage_directory: str) -> Path:
    if not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
        raise StorageError("Invalid private document storage key.")

    root = _storage_root(storage_directory)
    candidate = (root / storage_key).resolve()
    if candidate.parent != root:
        raise StorageError("Invalid private document storage key.")
    if not candidate.is_file():
        raise StorageError("Stored document is unavailable.")
    return candidate


def delete_storage_file(storage_key: str, storage_directory: str) -> None:
    if not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
        raise StorageError("Invalid private document storage key.")

    root = _storage_root(storage_directory)
    candidate = root / storage_key
    try:
        candidate.resolve().relative_to(root)
    except ValueError as error:
        raise StorageError("Invalid private document storage key.") from error
    try:
        candidate.unlink(missing_ok=True)
    except OSError as error:
        raise StorageError("Stored document cleanup failed.") from error
