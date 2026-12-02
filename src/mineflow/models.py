"""Public models for collecting records and inspecting the outcome."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from os import PathLike
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from ._identifiers import _is_public_identifier
from .errors import InvalidRequestError
from .filters import RecordFilter, _normalize

if TYPE_CHECKING:
    from .contracts import Exporter


def _public_parameter(key: object, value: object) -> bool:
    return (
        type(key) is str
        and _is_public_identifier(key)
        and type(value) in (str, int, bool)
        and (type(value) is not str or _is_public_identifier(value))
    )


class CollectionStatus(str, Enum):
    COMPLETE = "complete"
    EMPTY = "empty"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True)
class CollectionRequest:
    resource: str
    fields: Sequence[str] | None = None
    filters: RecordFilter | None = None
    include: Sequence[str] = ()
    parameters: (
        Mapping[str, str | int | bool | Mapping[str, str | int | bool]] | None
    ) = None

    def __post_init__(self) -> None:
        if not _is_public_identifier(self.resource):
            raise InvalidRequestError("Resource must be a non-empty public identifier.")
        if self.filters is not None and (
            isinstance(self.filters, Mapping) or not callable(self.filters)
        ):
            object.__setattr__(self, "filters", _normalize(self.filters))
        if not isinstance(self.include, Sequence) or isinstance(
            self.include, (str, bytes, bytearray)
        ):
            raise InvalidRequestError("Enrichment names must be a sequence.")
        names = tuple(self.include)
        if any(
            type(name) is not str or not _is_public_identifier(name) for name in names
        ):
            raise InvalidRequestError("Enrichment names must be public identifiers.")
        if len(set(names)) != len(names):
            raise InvalidRequestError("Duplicate enrichment names.")
        object.__setattr__(self, "include", names)
        if self.parameters is not None:
            if not isinstance(self.parameters, Mapping):
                raise InvalidRequestError("Resource parameters must be a mapping.")
            parameters = dict(self.parameters)
            query = parameters.get("query")
            if isinstance(query, Mapping):
                query = dict(query)
                if not all(
                    _public_parameter(key, value) for key, value in query.items()
                ):
                    raise InvalidRequestError(
                        "Expected public scalar query parameters."
                    )
                parameters["query"] = MappingProxyType(query)
            if any(
                not _public_parameter(key, value)
                for key, value in parameters.items()
                if not (key == "query" and isinstance(value, Mapping))
            ):
                raise InvalidRequestError("Expected public resource parameters.")
            object.__setattr__(
                self, "parameters", MappingProxyType(parameters) if parameters else None
            )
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
    stage: Literal["resolve", "collect", "enrich"]
    error_type: str


@dataclass(frozen=True)
class Enrichment:
    """A field value and its public provenance, or an unavailability reason."""

    value: object = None
    policy: str | None = None
    reference: str | None = None
    base: str | None = None
    unavailable: str | None = None
    incomplete: str | None = None
    metadata: Mapping[str, object] | None = None


@dataclass(frozen=True)
class EnrichmentAttempt:
    """Provenance for one requested field, without its payload."""

    record_index: int
    name: str
    policy: str | None
    reference: str | None
    base: str | None
    unavailable: str | None
    incomplete: str | None = None
    metadata: Mapping[str, object] | None = None

    @property
    def complete(self) -> bool:
        return self.unavailable is None and self.incomplete is None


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
    discarded_count: int = 0
    enrichment_attempts: tuple[EnrichmentAttempt, ...] = ()
    enrichment_limits: Mapping[str, Mapping[str, int | float]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    enriched_count: int = 0
    source_metadata: Mapping[str, object] | None = None

    @property
    def completed_enrichments(self) -> int:
        return sum(attempt.complete for attempt in self.enrichment_attempts)

    @property
    def unavailable_enrichments(self) -> int:
        return sum(
            attempt.unavailable is not None for attempt in self.enrichment_attempts
        )

    @property
    def partial_enrichments(self) -> int:
        return sum(
            attempt.incomplete is not None for attempt in self.enrichment_attempts
        )

    @property
    def accepted_count(self) -> int:
        return self.record_count

    @property
    def examined_count(self) -> int:
        return self.accepted_count + self.discarded_count


@dataclass(frozen=True)
class CollectionResult:
    records: tuple[Mapping[str, object], ...]
    manifest: ExecutionManifest

    @property
    def status(self) -> CollectionStatus:
        return self.manifest.status

    def export(
        self,
        path: str | PathLike[str],
        *,
        format: str | None = None,
        overwrite: bool = False,
        include_manifest: bool = True,
        exporter: "Exporter | None" = None,
    ) -> tuple[Path, ...]:
        """Export this collected result and return the published paths in order."""
        from .exporters import export_result

        return export_result(
            self,
            path,
            format=format,
            overwrite=overwrite,
            include_manifest=include_manifest,
            exporter=exporter,
        )

    def export_manifest(
        self, path: str | PathLike[str], *, overwrite: bool = False
    ) -> Path:
        """Export the original execution manifest independently of the records."""
        from .exporters import export_manifest

        return export_manifest(self.manifest, path, overwrite=overwrite)
