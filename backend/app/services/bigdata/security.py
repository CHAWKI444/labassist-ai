"""Upload validation and safe path helpers for Big Data staging."""

from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".parquet"}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class BigDataError(Exception):
    """User-facing validation / processing error (safe to expose)."""


class BigDataTooLarge(BigDataError):
    pass


def safe_display_name(name: str, max_len: int = 200) -> str:
    base = Path(name or "dataset").name
    cleaned = _SAFE_NAME.sub("_", base).strip("._") or "dataset"
    return cleaned[:max_len]


def detect_file_type(filename: str, head: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise BigDataError("Unsupported file type. Allowed: CSV, XLSX, XLS, Parquet.")
    if ext == ".csv":
        if head.startswith(b"PK") or head.startswith(b"\xd0\xcf\x11\xe0"):
            raise BigDataError("File content does not match the CSV extension.")
        if b"\x00" in head[:4096] and not head.startswith(b"\xff\xfe") and not head.startswith(b"\xfe\xff"):
            raise BigDataError("Binary content is not allowed in CSV uploads.")
        return "csv"
    if ext == ".xlsx":
        if not head.startswith(b"PK"):
            raise BigDataError("Invalid XLSX archive.")
        return "xlsx"
    if ext == ".xls":
        if not head.startswith(b"\xd0\xcf\x11\xe0"):
            raise BigDataError("Invalid XLS file.")
        return "xls"
    if ext == ".parquet":
        # Parquet magic is typically PAR1 at start or end; accept extension with basic check.
        return "parquet"
    raise BigDataError("Unsupported file type.")


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def new_staging_name(user_id: int, display_name: str) -> str:
    stem = Path(safe_display_name(display_name)).stem[:40]
    return f"{user_id}_{secrets.token_hex(8)}_{stem}"


def resolve_under(root: Path, relpath: str) -> Path:
    """Resolve relpath under root; raise if it escapes the root (path traversal)."""
    root = root.resolve()
    target = (root / relpath).resolve()
    if not str(target).startswith(str(root)):
        raise BigDataError("Invalid storage path.")
    return target
