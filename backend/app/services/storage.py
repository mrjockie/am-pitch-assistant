"""File storage behind a tiny interface, so it can later move to S3/MinIO on the internal cloud.

Paths stored in the database are *relative keys* (e.g. "toolkits/<id>/v1/file.pdf").
"""
import hashlib
import re
from pathlib import Path

from app.config import get_settings


def _root() -> Path:
    root = Path(get_settings().storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "file"


def put_bytes(key: str, data: bytes) -> str:
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def path_for(key: str) -> Path:
    """Absolute local path for a key. Refuses keys that escape the storage root."""
    root = _root().resolve()
    path = (root / key).resolve()
    if root not in path.parents and path != root:
        raise ValueError("Invalid storage key")
    return path


def read_bytes(key: str) -> bytes:
    return path_for(key).read_bytes()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
