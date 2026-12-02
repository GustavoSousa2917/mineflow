"""Public models for collecting records and inspecting the outcome."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Literal, TypeGuard
from urllib.parse import urlsplit
from uuid import UUID

from .errors import InvalidRequestError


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


class CollectionStatus(str, Enum):
    COMPLETE = "complete"
    EMPTY = "empty"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True)
class CollectionRequest:
    resource: str
    fields: Sequence[str] | None = None

    def __post_init__(self) -> None:
        if not _is_public_identifier(self.resource):
            raise InvalidRequestError("Resource must be a non-empty public identifier.")
        if self.fields is None:
            return
        if not isinstance(self.fields, Sequence) or isinstance(
            self.fields, (str, bytes, bytearray)
        ):
            raise InvalidRequestError("Fields must be a sequence of non-empty strings.")
        fields = tuple(self.fields)
        if any(not _is_public_identifier(field) for field in fields):
            raise InvalidRequestError("Fields must be non-empty public identifiers.")
        object.__setattr__(self, "fields", tuple(dict.fromkeys(fields)))


@dataclass(frozen=True)
class CollectionContext:
    repository: str
    revision: str | None
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class CollectionFailure:
    stage: Literal["resolve", "collect"]
    error_type: str


@dataclass(frozen=True)
class ExecutionManifest:
    """Traceability metadata for one resource request."""

    execution_id: UUID
    repository: str
    provider: str
    revision: str | None
    request: CollectionRequest
    library_version: str
    started_at: datetime
    finished_at: datetime
    status: CollectionStatus
    record_count: int
    failure: CollectionFailure | None
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class CollectionResult:
    records: tuple[Mapping[str, object], ...]
    manifest: ExecutionManifest

    @property
    def status(self) -> CollectionStatus:
        return self.manifest.status
