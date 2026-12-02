"""Shared presentation and provenance for the consumer applications."""

from dataclasses import replace
from datetime import datetime, timezone

from mineflow import CollectionResult, CollectionStatus, compose_results, time_window


def report(resource, rows, *sources, **criteria):
    origin = compose_results(*(replace(source, records=()) for source in sources))
    manifest = origin.manifest
    rows = tuple(rows)
    status = (
        (CollectionStatus.PARTIAL if rows else CollectionStatus.FAILED)
        if manifest.failure
        else (CollectionStatus.COMPLETE if rows else CollectionStatus.EMPTY)
    )
    metadata = {
        "inputs": tuple(source.manifest for source in sources),
        "criteria": criteria,
    }
    return CollectionResult(
        rows,
        replace(
            manifest,
            request=replace(manifest.request, resource=resource),
            revision=sources[0].manifest.revision if len(sources) == 1 else None,
            status=status,
            record_count=len(rows),
            source_metadata=metadata,
        ),
    )


def instant(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        )
        return dt.astimezone(timezone.utc) if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def month(value):
    dt = instant(value)
    return dt.strftime("%Y-%m") if dt else None


def window(field, start, end):
    if (start is None) != (end is None):
        raise ValueError("Informe os dois limites temporais.")
    return time_window(field, start, end) if start is not None else None


def counts(metric, groups):
    for value, count in sorted(
        groups.items(), key=lambda item: (item[0] is None, str(item[0]))
    ):
        yield {"metric": metric, "group": value, "count": count}
