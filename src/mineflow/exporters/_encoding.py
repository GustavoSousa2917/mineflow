"""Shared, lossless JSON wire encoding for supported collection values."""

import base64
import json
import math
import re
from collections.abc import Mapping
from dataclasses import fields
from datetime import datetime
from typing import TextIO
from uuid import UUID

from ..errors import ExportSerializationError
from ..models import (
    CollectionContext,
    CollectionFailure,
    CollectionRequest,
    CollectionStatus,
    EnrichmentAttempt,
    ExecutionManifest,
)

SCHEMA_VERSION = "1.0"
_MARKER = "$mineflow"
_SURROGATE = re.compile(r"[\ud800-\udfff]")
_UNSUPPORTED_SURROGATE = re.compile(r"[\ud800-\udc7f\udd00-\udfff]")
_MODELS = (
    CollectionContext,
    CollectionFailure,
    CollectionRequest,
    EnrichmentAttempt,
    ExecutionManifest,
)


def _string(value: str) -> str | dict[str, str]:
    if not _SURROGATE.search(value):
        return value
    if _UNSUPPORTED_SURROGATE.search(value):
        raise ExportSerializationError("Unsupported Unicode surrogate in export.")
    raw = value.encode("utf-8", "surrogateescape")
    return {_MARKER: "surrogateescape", "base64": base64.b64encode(raw).decode("ascii")}


def _normalize(value: object, active: set[int]) -> object:
    kind = type(value)
    if value is None or kind in (bool, int):
        return value
    if kind is float:
        if not math.isfinite(value):
            raise ExportSerializationError("Non-finite numbers cannot be exported.")
        return value
    if kind is str:
        return _string(value)
    if kind is CollectionStatus:
        return value.value
    if kind is datetime:
        return value.isoformat()
    if kind is UUID:
        return str(value)

    identifier = id(value)
    if identifier in active:
        raise ExportSerializationError("Cyclic data cannot be exported.")
    active.add(identifier)
    try:
        if kind in _MODELS:
            model = {field.name: getattr(value, field.name) for field in fields(value)}
            if kind is CollectionRequest and value.parameters is None:
                del model["parameters"]
            if kind is ExecutionManifest:
                if value.source_metadata is None:
                    del model["source_metadata"]
                model.update(
                    accepted_count=value.accepted_count,
                    examined_count=value.examined_count,
                    completed_enrichments=value.completed_enrichments,
                    unavailable_enrichments=value.unavailable_enrichments,
                    partial_enrichments=value.partial_enrichments,
                )
            return _normalize(model, active)
        if kind in (tuple, list):
            return [_normalize(item, active) for item in value]
        if isinstance(value, Mapping):
            return _mapping(value, active)
        raise ExportSerializationError("Unsupported value type in export.")
    finally:
        active.remove(identifier)


def _mapping(value: Mapping, active: set[int]) -> object:
    entries = []
    tagged = False
    for key, item in value.items():
        if type(key) is not str:
            raise ExportSerializationError("Exported mapping keys must be strings.")
        encoded_key = _string(key)
        tagged |= key == _MARKER or type(encoded_key) is not str
        entries.append((encoded_key, _normalize(item, active)))
    if tagged:
        return {_MARKER: "mapping", "entries": entries}
    return dict(entries)


def token(value: object) -> str:
    try:
        normalized = _normalize(value, set())
    except RecursionError:
        raise ExportSerializationError("Data is too deeply nested to export.") from None
    try:
        return json.dumps(
            normalized, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    except (ValueError, RecursionError):
        raise ExportSerializationError(
            "A value exceeds the JSON encoder's capacity."
        ) from None


def write_manifest(
    manifest: ExecutionManifest,
    stream: TextIO,
    /,
    *,
    export: Mapping[str, object] | None = None,
) -> None:
    document = {
        "schema_version": SCHEMA_VERSION,
        "kind": "manifest",
        "manifest": manifest,
    }
    if export is not None:
        document["export"] = export
    stream.write(token(document))
    stream.write("\n")
