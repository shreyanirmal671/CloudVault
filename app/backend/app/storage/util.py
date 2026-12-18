"""Small helpers shared by the storage backends and the API."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_RESERVED = re.compile(r'[<>:"|?*;]')


def safe_filename(name: str) -> str:
    """Reduce a user-supplied filename to a harmless display name (no paths, no controls)."""
    name = unicodedata.normalize("NFKC", name)
    name = name.replace("\\", "/").split("/")[-1]
    name = _CONTROL.sub("", name)
    name = _RESERVED.sub("_", name).strip(" .")
    return name[:255] or "file"


def content_disposition(filename: str) -> str:
    """An attachment Content-Disposition header that is safe for any filename."""
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
    ascii_name = ascii_name.replace('"', "_").replace("\\", "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
