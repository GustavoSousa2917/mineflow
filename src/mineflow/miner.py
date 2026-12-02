"""Public facade for collecting resources from an injected provider."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from os import PathLike
from types import MappingProxyType
from typing import cast
from uuid import uuid4

from ._identifiers import _is_public_identifier
from ._version import __version__
from .contracts import (
    Collector,
    ContextProvider,
    Enricher,
    Provider,
    RequestProvider,
    RequestSession,
)
from .enrichment import _enrich, _Enrichers, _freeze_metadata, _Registration
from .errors import (
    ConfigurationError,
    InvalidRequestError,
    OperationalError,
    UnknownResourceError,
)
from .filters import _matches
from .models import (
    CollectionContext,
    CollectionFailure,
    CollectionRequest,
    CollectionResult,
    CollectionStatus,
    EnrichmentAttempt,
    ExecutionManifest,
)


class Miner:
    """Collect resources with an injected provider and a per-instance registry."""

    def __init__(
        self,
        repository: str,
        provider: Provider,
        *,
        collectors: Mapping[str, Collector] | None = None,
    ) -> None:
        if not _is_public_identifier(repository):
            raise ConfigurationError(
                "Repository must be a non-empty public identifier."
            )
        name = getattr(provider, "name", None)
        if not _is_public_identifier(name):
            raise ConfigurationError("Provider must have a non-empty public name.")
        if not callable(getattr(provider, "resolve", None)):
            raise ConfigurationError("Provider must expose resolve().")
        self._repository = repository
        self._provider = provider
        self._provider_name = name
        self._collectors: dict[str, Collector] = {}
        self._enrichers = _Enrichers()
        if collectors is not None:
            if not isinstance(collectors, Mapping):
                raise ConfigurationError("Collectors must be a mapping.")
            for resource, collector in collectors.items():
                self.register_collector(resource, collector)

    @classmethod
    def from_git(
        cls,
        path: str | PathLike[str],
        *,
        repository: str = "local-repository",
        ref: str = "HEAD",
        timeout: float = 30,
    ) -> "Miner":
        """Configure the official local collector and enricher."""
        from .collectors import CommitCollector
        from .enrichers import CommitEnricher
        from .providers import LocalGitProvider

        miner = cls(
            repository,
            LocalGitProvider(path, ref=ref, timeout=timeout),
            collectors={"commits": CommitCollector()},
        )
        enricher = CommitEnricher(timeout=timeout)
        miner.register_enricher("commits", enricher.names, enricher)
        return miner

    @classmethod
    def from_github(cls, repository: str, **options: object) -> "Miner":
        """Configure official GitHub collectors and commit enrichment."""
        from .collectors import github_collectors
        from .enrichers import GitHubCommitEnricher
        from .providers import GitHubProvider

        if not isinstance(repository, str) or repository.count("/") != 1:
            raise ConfigurationError("GitHub repository must be owner/repository.")
        owner, name = repository.split("/")
        provider = GitHubProvider(owner, name, **options)
        miner = cls(provider.repository, provider, collectors=github_collectors())
        enricher = GitHubCommitEnricher()
        miner.register_enricher("commits", enricher.names, enricher)
        return miner

    def register_collector(self, resource: str, collector: Collector) -> None:
        """Register a collector under an unused resource name."""
        if not _is_public_identifier(resource):
            raise ConfigurationError("Resource must be a non-empty public identifier.")
        if resource in self._collectors:
            raise ConfigurationError(
                f"A collector is already registered for {resource!r}."
            )
        if not callable(getattr(collector, "collect", None)):
            raise ConfigurationError("Collector must expose collect().")
        self._collectors[resource] = collector

    def register_enricher(
        self, resource: str, names: str | Sequence[str], enricher: Enricher
    ) -> None:
        """Register one operation for one or more named fields of a resource."""
        self._enrichers.register(resource, names, enricher, self._provider)

    def collect(
        self, request: CollectionRequest | str, **options: object
    ) -> CollectionResult:
        """Accept a request or a resource name with CollectionRequest options."""
        if options:
            if not isinstance(request, str):
                raise InvalidRequestError(
                    "Options require a resource name, not a CollectionRequest."
                )
            request = CollectionRequest(request, **options)
        return self.collect_many((request,))[0]

    def collect_many(
        self, requests: Iterable[CollectionRequest | str]
    ) -> tuple[CollectionResult, ...]:
        """Validate the batch, resolve its revision once, and collect in order."""
        if isinstance(requests, (str, bytes, bytearray)):
            raise InvalidRequestError("Pass an iterable of requests to collect_many().")
        try:
            iterator = iter(requests)
        except TypeError as error:
            raise InvalidRequestError("Expected an iterable of requests.") from error
        plan = []
        request_provider = isinstance(self._provider, RequestProvider)
        for request in iterator:
            if isinstance(request, str):
                request = CollectionRequest(request)
            if not isinstance(request, CollectionRequest):
                raise InvalidRequestError(
                    "Expected a resource name or CollectionRequest."
                )
            try:
                collector = self._collectors[request.resource]
            except KeyError:
                raise UnknownResourceError(
                    f"No collector registered for {request.resource!r}."
                ) from None
            enrichers = self._enrichers.plan(request.resource, request.include)
            if request_provider:
                assert isinstance(self._provider, RequestProvider)
                provider = self._provider.for_request(self._repository, request)
                if not isinstance(provider, RequestSession):
                    raise TypeError("Expected a request session.")
            else:
                if request.parameters is not None:
                    raise InvalidRequestError(
                        "This provider does not accept resource parameters."
                    )
                provider = self._provider
            validate = getattr(collector, "validate_provider", None)
            if validate is not None:
                validate(provider)
            plan.append((request, collector, enrichers, provider))
        if not plan:
            return ()

        started_at = datetime.now(timezone.utc)
        if request_provider:
            return tuple(
                self._run(
                    request,
                    collector,
                    enrichers,
                    provider,
                    *self._resolve(provider),
                    started_at,
                )
                for request, collector, enrichers, provider in plan
            )
        context, failure = self._resolve(self._provider)
        return tuple(
            self._run(
                request, collector, enrichers, provider, context, failure, started_at
            )
            for request, collector, enrichers, provider in plan
        )

    def _resolve(
        self, provider: Provider
    ) -> tuple[CollectionContext, CollectionFailure | None]:
        failure = None
        try:
            if isinstance(provider, ContextProvider):
                context = provider.resolve_context(self._repository)
                if not isinstance(context, CollectionContext):
                    raise TypeError("Expected a CollectionContext.")
            else:
                revision = provider.resolve(self._repository)
                context = CollectionContext(self._repository, revision)
        except OperationalError as error:
            context = CollectionContext(self._repository, None)
            failure = CollectionFailure("resolve", type(error).__name__)
        if context.repository != self._repository:
            raise TypeError("Context must preserve the public repository identifier.")
        if not isinstance(context.limitations, tuple) or not all(
            _is_public_identifier(code) for code in context.limitations
        ):
            raise TypeError(
                "Context limitations must be a tuple of public identifiers."
            )
        if context.revision is not None and not _is_public_identifier(context.revision):
            raise TypeError("Expected a public revision identifier or None.")

        return context, failure

    def _run(
        self,
        request: CollectionRequest,
        collector: Collector,
        enrichers: Mapping[_Registration, tuple[str, ...]],
        provider: Provider,
        context: CollectionContext,
        failure: CollectionFailure | None,
        started_at: datetime,
    ) -> CollectionResult:
        limitations = context.limitations
        if (
            failure is None
            and context.revision is None
            and "revision_unavailable" not in limitations
        ):
            limitations += ("revision_unavailable",)
        records: list[Mapping[str, object]] = []
        discarded = 0
        attempts: list[EnrichmentAttempt] = []
        enriched = 0
        filters = request.filters
        if callable(filters):
            limitations = (*limitations, "custom_filter")
            request = replace(request, filters=None)
        if failure is None:
            fields = request.fields
            source = _collect(collector, context, provider)
            with closing(source):
                while True:
                    try:
                        record = next(source)
                    except StopIteration:
                        break
                    except OperationalError as error:
                        failure = CollectionFailure("collect", type(error).__name__)
                        break
                    try:
                        if not isinstance(record, Mapping) or any(
                            not isinstance(key, str) for key in record
                        ):
                            raise TypeError(
                                "Collector records must be mappings with string keys."
                            )
                    except OperationalError as error:
                        failure = CollectionFailure("collect", type(error).__name__)
                        break
                    if callable(filters) and not _matches(filters, record):
                        discarded += 1
                        continue
                    try:
                        if filters is not None and not callable(filters):
                            if not _matches(filters, record):
                                discarded += 1
                                continue
                        if enrichers or fields is None:
                            projected = dict(record)
                        else:
                            projected = {
                                field: record[field]
                                for field in fields
                                if field in record
                            }
                    except OperationalError as error:
                        failure = CollectionFailure("collect", type(error).__name__)
                        break
                    if enrichers:
                        current = _enrich(
                            enrichers, projected, context, provider, len(records)
                        )
                        attempts.extend(current)
                        enriched += all(attempt.complete for attempt in current)
                        if fields is not None:
                            projected = {
                                field: projected[field]
                                for field in fields
                                if field in projected
                            }
                    records.append(MappingProxyType(projected))

        if failure is None and any(not attempt.complete for attempt in attempts):
            failure = CollectionFailure("enrich", "EnrichmentUnavailable")
        if failure is not None:
            status = CollectionStatus.PARTIAL if records else CollectionStatus.FAILED
        else:
            status = CollectionStatus.COMPLETE if records else CollectionStatus.EMPTY
        source_metadata = None
        if isinstance(provider, RequestSession):
            metadata = provider.source_metadata()
            if not isinstance(metadata, Mapping):
                raise TypeError("Source metadata must be a mapping.")
            source_metadata = cast(Mapping[str, object], _freeze_metadata(metadata, 0))
        manifest = ExecutionManifest(
            execution_id=uuid4(),
            repository=context.repository,
            provider=self._provider_name,
            revision=context.revision,
            request=request,
            library_version=__version__,
            started_at=started_at,
            finished_at=datetime.now(timezone.utc),
            status=status,
            record_count=len(records),
            failure=failure,
            limitations=limitations,
            discarded_count=discarded,
            enrichment_attempts=tuple(attempts),
            enrichment_limits=MappingProxyType(
                {
                    name: registration.limits
                    for registration, names in enrichers.items()
                    for name in names
                }
            ),
            enriched_count=enriched,
            source_metadata=source_metadata,
        )
        return CollectionResult(tuple(records), manifest)


def _collect(
    collector: Collector, context: CollectionContext, provider: Provider
) -> Iterator[Mapping[str, object]]:
    # Defer starting the collector until the source-error boundary.
    yield from collector.collect(context, provider)
