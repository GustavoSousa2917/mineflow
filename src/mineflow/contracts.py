"""Structural contracts for source and collector extensions."""

from collections.abc import Iterable, Mapping
from typing import Protocol, TextIO, runtime_checkable

from .models import CollectionContext, CollectionResult, Enrichment


class Provider(Protocol):
    @property
    def name(self) -> str:
        """Return a public, credential-free identifier for the provider."""
        ...

    def resolve(self, repository: str, /) -> str | None:
        """Resolve a public revision or raise OperationalError for expected failures."""
        ...


@runtime_checkable
class ContextProvider(Provider, Protocol):
    def resolve_context(self, repository: str, /) -> CollectionContext:
        """Resolve a revision together with known source limitations."""
        ...


class Collector(Protocol):
    def collect(
        self, context: CollectionContext, provider: Provider, /
    ) -> Iterable[Mapping[str, object]]:
        """Yield normalized records using the resolved revision when available.

        Raise OperationalError for expected interruptions."""
        ...


class Enricher(Protocol):
    def enrich(
        self,
        context: CollectionContext,
        provider: Provider,
        record: Mapping[str, object],
        include: tuple[str, ...],
        /,
    ) -> Mapping[str, Enrichment]:
        """Return exactly the requested fields and their public provenance."""
        ...


class Exporter(Protocol):
    """Serialize a collection to an already opened text stream."""

    def write(
        self, result: CollectionResult, stream: TextIO, /, *, include_manifest: bool
    ) -> None:
        """Write a document without closing the stream or mutating the result."""
        ...
