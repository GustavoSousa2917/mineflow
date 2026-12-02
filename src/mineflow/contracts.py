"""Structural contracts for source and collector extensions."""

from collections.abc import Iterable, Mapping
from typing import Protocol, runtime_checkable

from .models import CollectionContext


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
