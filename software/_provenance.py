"""Line-ending independent SHA-256 for tracked text files (code, JSON configs),
strict JSON for the reports scripts write, and the check for files that must stay out
of Git.

Git stores these files with LF; a Windows checkout with ``core.autocrlf=true``
has CRLF on disk. Hashing raw bytes would then give a value that no committed
blob reproduces. Raw data and generated binaries must still use a byte hash.
"""

import hashlib
import math
from pathlib import Path


def normalized_text(payload: bytes) -> bytes:
    """Return ``payload`` with CRLF converted to LF; other bytes unchanged."""
    if not isinstance(payload, bytes):
        raise ValueError("payload must be bytes")
    return payload.replace(b"\r\n", b"\n")


def text_sha256(payload: bytes) -> str:
    return hashlib.sha256(normalized_text(payload)).hexdigest()


def text_file_sha256(path) -> str:
    return text_sha256(Path(path).read_bytes())


def inside_git_tree(path) -> bool:
    """Whether ``path``, which need not exist yet, lies in a Git working tree."""
    path = Path(path).resolve()
    return any((folder / ".git").exists() for folder in (path, *path.parents))


def strict_json(value):
    """Copy of ``value`` for strict JSON (``json.dump(..., allow_nan=False)``): a
    float that is not finite, such as a bound of an undefined CI, becomes None,
    written as null (added 2026-12-10; NaN went out as a literal that strict JSON
    readers refuse)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: strict_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [strict_json(item) for item in value]
    return value
