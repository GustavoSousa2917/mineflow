"""Separate review decisions from mining results and publish through MineFlow."""

import json
import os
from base64 import b64decode
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from mineflow import (
    CollectionRequest,
    CollectionResult,
    CollectionStatus,
    ExecutionManifest,
    __version__,
)


def _decode_value(value):
    if isinstance(value, list):
        return [_decode_value(item) for item in value]
    if not isinstance(value, dict):
        return value
    tag = value.get("$mineflow")
    if tag == "surrogateescape":
        return b64decode(value["base64"], validate=True).decode(
            "utf-8", "surrogateescape"
        )
    if tag == "mapping":
        return {
            _decode_value(key): _decode_value(item) for key, item in value["entries"]
        }
    return {key: _decode_value(item) for key, item in value.items()}


def read_json(path, *, mineflow=False):
    with Path(path).open(encoding="utf-8") as handle:
        document = json.load(handle)
    return _decode_value(document) if mineflow else document


def _publish(path, name, rows, metadata):
    origin = metadata["collection_manifest"]
    now = datetime.now(timezone.utc)
    manifest = ExecutionManifest(
        uuid4(),
        origin.get("repository", "unavailable"),
        "human-review",
        origin.get("revision"),
        CollectionRequest(name),
        __version__,
        now,
        now,
        CollectionStatus.COMPLETE if rows else CollectionStatus.EMPTY,
        len(rows),
        None,
        ("describes_reviewed_records_only",),
        source_metadata=metadata,
    )
    CollectionResult(tuple(rows), manifest).export(path / f"{name}.json")


def review_artifacts(path, decisions, *, collection_manifest, dataset):
    """Publish review records, confirmed introductions, RQ1 and manual RQ3 coding."""
    confirmed = [
        item
        for item in decisions
        if item["validation_state"] == "confirmed_introduction"
    ]
    metadata = {
        "dataset": dataset,
        "collection_manifest": collection_manifest,
        "status": "synthetic"
        if dataset == "synthetic"
        else "researcher_reviewed_checkpoint",
    }
    path = Path(path)
    results = {
        "reviews": decisions,
        "confirmed": confirmed,
        "rq1": [
            {
                **{
                    key: item[key]
                    for key in (
                        "candidate_id",
                        "repository",
                        "sha",
                        "date",
                        "message",
                        "old_path",
                        "new_path",
                        "component",
                        "change_index",
                        "change_type",
                        "before_blob",
                        "after_blob",
                        "classification",
                        "validation_state",
                        "execution_id",
                        "confirmed_pattern",
                    )
                },
                "event_category": item["resolved_review"]["event_category"],
                "before_evidence": item["resolved_review"]["before_evidence"],
                "after_evidence": item["resolved_review"]["after_evidence"],
                "documentary_artifact": item["resolved_review"].get(
                    "documentary_artifact"
                ),
                "pull_requests": item.get("pull_requests"),
                "documentary_execution_id": item.get("documentary_execution_id"),
            }
            for item in confirmed
        ],
        "rq3-coding": [
            {
                "candidate_id": item["candidate_id"],
                "reviewer": review["reviewer"],
                "consensus": review.get("consensus", False),
                **motivation,
            }
            for item in decisions
            for review in item["reviews"]
            for motivation in review.get("motivations", [])
        ],
        "exclusions": [
            item
            for item in decisions
            if item["selection_state"] in ("excluded", "unavailable")
            or item["validation_state"] in ("excluded", "rejected")
        ],
        "summary": [
            {
                "unit": "candidate_record",
                "validation_states": dict(
                    Counter(item["validation_state"] for item in decisions)
                ),
                "confirmed_patterns": dict(
                    Counter(item["confirmed_pattern"] for item in confirmed)
                ),
            }
        ]
        if decisions
        else [],
    }
    for name in results:
        if os.path.lexists(path / f"{name}.json"):
            raise FileExistsError("Os artefatos de revisão já existem no diretório.")
    for name, rows in results.items():
        _publish(path, name, rows, metadata)
    return {name: len(rows) for name, rows in results.items()}
