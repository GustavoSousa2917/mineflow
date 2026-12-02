"""Validation for public identifiers recorded in manifests."""

from typing import TypeGuard
from urllib.parse import urlsplit


def _is_public_identifier(value: object) -> TypeGuard[str]:
    if not isinstance(value, str) or not value.strip():
        return False
    candidate = value.strip()
    if "://" not in candidate and not candidate.startswith("//"):
        return True
    try:
        url = urlsplit(candidate)
    except ValueError:
        return False
    if not url.netloc and url.scheme != "file":
        return False
    return "@" not in url.netloc and "?" not in candidate and "#" not in candidate
