"""Internal planning and execution support for registered enrichers."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from ._identifiers import _is_public_identifier
from .contracts import Enricher, Provider
from .errors import ConfigurationError, InvalidRequestError, OperationalError
from .models import CollectionContext, Enrichment, EnrichmentAttempt


@dataclass(frozen=True, eq=False)
class _Registration:
    enricher: Enricher
    limits: Mapping[str, int | float]


class _Enrichers:
    def __init__(self) -> None:
        self._registry: dict[str, dict[str, _Registration]] = {}

    def register(
        self,
        resource: str,
        names: str | Sequence[str],
        enricher: Enricher,
        provider: Provider,
    ) -> None:
        if isinstance(names, str):
            names = (names,)
        if not isinstance(names, Sequence):
            raise ConfigurationError("Expected a sequence of enrichment names.")
        names = tuple(names)
        if (
            not _is_public_identifier(resource)
            or not names
            or any(
                type(name) is not str or not _is_public_identifier(name)
                for name in names
            )
            or len(set(names)) != len(names)
            or not callable(getattr(enricher, "enrich", None))
        ):
            raise ConfigurationError("Invalid enrichment registration.")
        registered = self._registry.get(resource, {})
        if any(name in registered for name in names):
            raise ConfigurationError(
                "An enrichment is already registered for this resource."
            )
        validate = getattr(enricher, "validate_registration", None)
        if validate is not None:
            if not callable(validate):
                raise ConfigurationError(
                    "Enricher registration validator must be callable."
                )
            validate(resource, names, provider)
        limits = getattr(enricher, "limits", {})
        if not isinstance(limits, Mapping):
            raise ConfigurationError("Enricher limits must be a mapping.")
        limits = dict(limits)
        if any(
            type(key) is not str
            or not _is_public_identifier(key)
            or type(value) not in (int, float)
            or value <= 0
            or (type(value) is float and not math.isfinite(value))
            for key, value in limits.items()
        ):
            raise ConfigurationError(
                "Enricher limits must map public names to positive numbers."
            )
        registration = _Registration(enricher, MappingProxyType(limits))
        self._registry.setdefault(resource, {}).update(
            dict.fromkeys(names, registration)
        )

    def plan(
        self, resource: str, include: Sequence[str]
    ) -> dict[_Registration, tuple[str, ...]]:
        registered = self._registry.get(resource, {})
        groups: dict[_Registration, list[str]] = {}
        for name in include:
            if name not in registered:
                raise InvalidRequestError(
                    "An enrichment is not registered for this resource."
                )
            groups.setdefault(registered[name], []).append(name)
        return {registration: tuple(names) for registration, names in groups.items()}


def _enrich(
    plan: Mapping[_Registration, tuple[str, ...]],
    record: dict[str, object],
    context: CollectionContext,
    provider: Provider,
    record_index: int,
) -> list[EnrichmentAttempt]:
    if any(name in record for names in plan.values() for name in names):
        raise TypeError("An enrichment would overwrite a basic field.")
    attempts = []
    basic_record = MappingProxyType(record.copy())
    for registration, names in plan.items():
        try:
            outcomes = registration.enricher.enrich(
                context, provider, basic_record, names
            )
            if not isinstance(outcomes, Mapping):
                raise TypeError("Enricher must return a mapping.")
            outcomes = dict(outcomes)
        except OperationalError as error:
            outcomes = dict.fromkeys(
                names, Enrichment(unavailable=type(error).__name__)
            )
        if set(outcomes) != set(names):
            raise TypeError("Enricher must return exactly the requested field names.")
        for name in names:
            outcome = outcomes[name]
            if not isinstance(outcome, Enrichment) or any(
                identifier is not None
                and (
                    type(identifier) is not str or not _is_public_identifier(identifier)
                )
                for identifier in (
                    outcome.policy,
                    outcome.reference,
                    outcome.base,
                    outcome.unavailable,
                )
            ):
                raise TypeError(
                    "Enricher must return Enrichment values with public provenance."
                )
            if outcome.unavailable is None:
                record[name] = outcome.value
            elif outcome.value is not None:
                raise TypeError("An unavailable enrichment cannot contain a payload.")
            attempts.append(
                EnrichmentAttempt(
                    record_index,
                    name,
                    outcome.policy,
                    outcome.reference,
                    outcome.base,
                    outcome.unavailable,
                )
            )
    return attempts
