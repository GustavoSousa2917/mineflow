"""Combine materialized evidence and express bounded temporal queries."""

import re
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from types import MappingProxyType
from uuid import uuid4

from ._identifiers import _is_public_identifier
from ._version import __version__
from .errors import InvalidRequestError
from .filters import _matches, _normalize, _timestamp
from .models import (
    CollectionFailure,
    CollectionRequest,
    CollectionResult,
    CollectionStatus,
    ExecutionManifest,
)

_INCOMPLETE = (CollectionStatus.PARTIAL, CollectionStatus.FAILED)
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_REPOSITORY = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+"
_REFERENCE = re.compile(
    rf"(?<![\w/])https://github\.com/(?P<url_repo>{_REPOSITORY})/"
    rf"(?P<url_kind>issues|pull)/(?P<url_number>[1-9][0-9]{{0,18}})(?!\w)"
    rf"|(?<![\w/#@])(?:(?P<short_repo>{_REPOSITORY}))?#"
    rf"(?P<short_number>[1-9][0-9]{{0,18}})(?![\w/])"
)


def _derived(
    resource: str,
    repository: str,
    rows: Iterable[Mapping[str, object]],
    *,
    inputs: tuple[ExecutionManifest, ...],
    criteria: Mapping[str, object],
    started_at: datetime,
    limitations: tuple[str, ...] = (),
    revision: str | None = None,
    error: str | None = None,
) -> CollectionResult:
    records = tuple(MappingProxyType(dict(row)) for row in rows)
    if any(item.status in _INCOMPLETE for item in inputs):
        error = error or "InputIncomplete"
        limitations += ("incomplete_input",)
    if error is None:
        status = CollectionStatus.COMPLETE if records else CollectionStatus.EMPTY
    else:
        status = CollectionStatus.PARTIAL if records else CollectionStatus.FAILED
    metadata = MappingProxyType(
        {"inputs": inputs, "criteria": MappingProxyType(dict(criteria))}
    )
    return CollectionResult(
        records,
        ExecutionManifest(
            uuid4(),
            repository,
            "composition",
            revision,
            CollectionRequest(resource),
            __version__,
            started_at,
            datetime.now(timezone.utc),
            status,
            len(records),
            CollectionFailure("collect", error) if error else None,
            tuple(dict.fromkeys(limitations)),
            source_metadata=metadata,
        ),
    )


def _limit(value: object) -> None:
    if type(value) is not int or not 1 <= value <= 100000:
        raise InvalidRequestError("Expected a result limit between 1 and 100000.")


def join_results(
    left: CollectionResult,
    right: CollectionResult,
    /,
    *,
    left_key: str,
    right_key: str | None = None,
    repository_identity: str | None = None,
    max_rows: int = 10000,
) -> CollectionResult:
    """Left join with explicit uncertainty and retained source manifests."""
    started_at = datetime.now(timezone.utc)
    _limit(max_rows)
    if right_key is None:
        right_key = left_key
    if not _is_public_identifier(left_key) or not _is_public_identifier(right_key):
        raise InvalidRequestError("Join keys must be public field names.")
    lsource, rsource = left.manifest, right.manifest
    cross_provider = lsource.provider != rsource.provider
    if lsource.repository.lower() != rsource.repository.lower():
        raise InvalidRequestError(
            "Cannot join results from different repository identifiers."
        )
    if cross_provider and (
        not isinstance(repository_identity, str)
        or not re.fullmatch(_REPOSITORY, repository_identity)
        or repository_identity.lower() != lsource.repository.lower()
        or (left_key, right_key) != ("sha", "sha")
    ):
        raise InvalidRequestError(
            "Cross-provider joins require an explicit repository identity and SHA keys."
        )

    def key(value):
        if cross_provider:
            return value if type(value) is str and _SHA.fullmatch(value) else None
        if type(value) in (str, int, bool):
            return type(value), value
        return None

    index = {}
    for row in right.records:
        token = key(row.get(right_key))
        if token is not None:
            index.setdefault(token, []).append(row)
    records = []
    truncated = False
    unknown = rsource.status in _INCOMPLETE
    for lrow in left.records:
        token = key(lrow.get(left_key))
        matches = index.get(token, ())
        for match in matches or (None,):
            if len(records) == max_rows:
                truncated = True
                break
            state = (
                "matched"
                if match is not None
                else ("unknown" if unknown or token is None else "unmatched_in_input")
            )
            records.append({"left": lrow, "right": match, "match_state": state})
        if truncated:
            break
    limitations = ("join_scope_limited_to_input_records",)
    if cross_provider:
        limitations += ("repository_identity_asserted_by_consumer",)
    if truncated:
        limitations += ("join_row_limit",)
    return _derived(
        "joined_results",
        lsource.repository,
        records,
        inputs=(lsource, rsource),
        started_at=started_at,
        criteria={
            "left_key": left_key,
            "right_key": right_key,
            "max_rows": max_rows,
            "repository_identity": repository_identity if cross_provider else None,
        },
        limitations=limitations,
        error="JoinRowLimit" if truncated else None,
    )


def textual_references(
    result: CollectionResult,
    /,
    *,
    field: str,
    max_rows: int = 10000,
) -> CollectionResult:
    """Recognize explicit issue/PR-shaped references, without inferring causation."""
    started_at = datetime.now(timezone.utc)
    _limit(max_rows)
    if not _is_public_identifier(field):
        raise InvalidRequestError("Expected a public text field name.")
    records = []
    unavailable = 0
    truncated = False
    source = result.manifest
    for index, row in enumerate(result.records):
        value = row.get(field)
        if type(value) is not str:
            unavailable += 1
            continue
        for match in _REFERENCE.finditer(value):
            if len(records) == max_rows:
                truncated = True
                break
            repo = match["url_repo"] or match["short_repo"] or source.repository
            number = int(match["url_number"] or match["short_number"])
            kind = {"issues": "issue", "pull": "pull_request"}.get(
                match["url_kind"], "issue_or_pull_request"
            )
            records.append(
                {
                    "evidence_kind": "explicit_text_reference",
                    "field": field,
                    "source_record_index": index,
                    "source_identity": {
                        k: row[k] for k in ("sha", "number", "id") if k in row
                    },
                    "target": {"repository": repo, "number": number, "kind": kind},
                    "excerpt": match[0],
                    "offset": match.start(),
                }
            )
        if truncated:
            break
    limitations = (
        "lexical_reference_without_causal_claim",
        "short_reference_kind_unverified",
    )
    if unavailable:
        limitations += ("text_field_unavailable",)
    if truncated:
        limitations += ("reference_row_limit",)
    return _derived(
        "textual_references",
        source.repository,
        records,
        inputs=(source,),
        started_at=started_at,
        criteria={
            "field": field,
            "max_rows": max_rows,
            "unavailable_texts": unavailable,
        },
        limitations=limitations,
        error="ReferenceRowLimit"
        if truncated
        else ("TextUnavailable" if unavailable else None),
    )


def time_window(
    field: str,
    start: str,
    end: str,
    /,
    *,
    include_start: bool = True,
    include_end: bool = False,
) -> dict[str, object]:
    """Build an instant-based filter, inclusive at start and exclusive at end by default."""
    lower, upper = _timestamp(start), _timestamp(end)
    if (
        not _is_public_identifier(field)
        or lower is None
        or upper is None
        or lower > upper
        or type(include_start) is not bool
        or type(include_end) is not bool
    ):
        raise InvalidRequestError("Invalid time window.")
    return {
        "op": "and",
        "args": [
            {
                "op": "at_or_after" if include_start else "after",
                "field": field,
                "value": start,
            },
            {
                "op": "at_or_before" if include_end else "before",
                "field": field,
                "value": end,
            },
        ],
    }


def temporal_evidence(
    result: CollectionResult,
    /,
    *,
    field: str,
    start: str,
    end: str,
    include_start: bool = True,
    include_end: bool = False,
) -> CollectionResult:
    """Retain observations in a time window and count unavailable dates."""
    started_at = datetime.now(timezone.utc)
    expression = time_window(
        field, start, end, include_start=include_start, include_end=include_end
    )
    predicate = _normalize(expression)
    records = []
    unavailable = 0
    for row in result.records:
        instant = _timestamp(row.get(field))
        if instant is None:
            unavailable += 1
        elif _matches(predicate, row):
            records.append({"record": row, "evidence_kind": "temporal_association"})
    return _derived(
        "temporal_evidence",
        result.manifest.repository,
        records,
        inputs=(result.manifest,),
        started_at=started_at,
        criteria={
            "field": field,
            "start": start,
            "end": end,
            "include_start": include_start,
            "include_end": include_end,
            "unavailable_dates": unavailable,
        },
        limitations=("temporal_association_without_causal_claim",),
        error="DateUnavailable" if unavailable else None,
    )


def compose_results(
    *results: CollectionResult, max_rows: int = 10000
) -> CollectionResult:
    """Bundle evidence even when there is no requested association between sources."""
    started_at = datetime.now(timezone.utc)
    _limit(max_rows)
    if not results:
        raise InvalidRequestError("At least one input result is required.")
    inputs = tuple(result.manifest for result in results)
    rows = []
    truncated = False
    for index, result in enumerate(results):
        for record in result.records:
            if len(rows) == max_rows:
                truncated = True
                break
            rows.append({"source_index": index, "record": record})
        if truncated:
            break
    repositories = {source.repository for source in inputs}
    return _derived(
        "composed_results",
        inputs[0].repository if len(repositories) == 1 else "multiple-repositories",
        rows,
        inputs=inputs,
        started_at=started_at,
        criteria={"max_rows": max_rows},
        limitations=("composition_row_limit",) if truncated else (),
        error="CompositionRowLimit" if truncated else None,
    )
