"""Read selected historical sides of tree changes from their Git object IDs."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from ..errors import OperationalError
from ..models import Enrichment
from ..providers.local_git import GitOutputLimitError, _CommitComparison

if TYPE_CHECKING:
    from .commits import CommitEnricher, _Change

_SNAPSHOT_NAMES = ("source_before", "source_after")
_BINARY_BYTES = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_KINDS = {"100644": "file", "100755": "file", "120000": "symlink", "160000": "gitlink"}
_EXPECTED_STATES = {"available", "not_present"}


@dataclass(frozen=True)
class _Content:
    state: str
    size_bytes: int | None = None
    content: str | None = None
    reason: str | None = None


class _BlobReader:
    def __init__(self, config: "CommitEnricher", compare: _CommitComparison):
        self.config = config
        self.compare = compare
        self.remaining = config.max_snapshot_bytes
        self.infos: dict[str, tuple[str, int] | None] = {}
        self.contents: dict[str, _Content] = {}

    def read(self, oid: str) -> _Content:
        config = self.config
        size = None
        try:
            if oid not in self.infos:
                self.infos[oid] = self.compare.object_info(oid, config.max_output_bytes)
            info = self.infos[oid]
            if info is None:
                return _Content("unavailable", reason="object_missing")
            kind, size = info
            if kind != "blob":
                return _Content("unsupported_type", size, reason="not_a_blob")
            if size > config.max_blob_bytes:
                return _Content("limit_exceeded", size, reason="blob_limit")
            if size > config.max_output_bytes:
                return _Content("limit_exceeded", size, reason="output_limit")
            if size > self.remaining:
                return _Content("limit_exceeded", size, reason="commit_limit")
            self.remaining -= size
            if oid not in self.contents:
                self.contents[oid] = _decode(self.compare.blob(oid, size))
            return self.contents[oid]
        except GitOutputLimitError:
            return _Content("limit_exceeded", size, reason="output_limit")
        except OperationalError as error:
            return _Content("unavailable", size, reason=type(error).__name__)


def _decode(data: bytes) -> _Content:
    size = len(data)
    if _BINARY_BYTES.search(data):
        return _Content("binary", size, reason="binary_control_bytes")
    try:
        return _Content("available", size, data.decode("utf-8"))
    except UnicodeDecodeError:
        return _Content("unsupported_encoding", size, reason="invalid_utf8")


def _snapshot_policy(extensions: Sequence[str]) -> dict[str, object]:
    return {
        "selection": "either_path_suffix",
        "extensions": tuple(extensions),
        "encoding": "utf-8-strict",
    }


def _read_snapshots(
    config: "CommitEnricher",
    compare: _CommitComparison,
    changes: tuple["_Change", ...],
    sides: tuple[str, ...],
    details: Enrichment,
) -> dict[str, Enrichment]:
    reader = _BlobReader(config, compare)
    rows: dict[str, list[dict[str, object]]] = {name: [] for name in sides}
    file_count = 0
    extensions = tuple(config.source_extensions)
    for index, change in enumerate(changes):
        old_path = cast(str | None, change.metadata["old_path"])
        new_path = cast(str | None, change.metadata["new_path"])
        if extensions and not any(
            path is not None and path.endswith(extensions)
            for path in (old_path, new_path)
        ):
            continue
        if any(
            change.metadata["old_mode" if side == "source_before" else "new_mode"]
            in ("100644", "100755", "120000")
            for side in sides
        ):
            file_count += 1
        for side in sides:
            before = side == "source_before"
            path = old_path if before else new_path
            oid = change.old_oid if before else change.new_oid
            revision = details.base if before else details.reference
            mode = cast(
                str | None, change.metadata["old_mode" if before else "new_mode"]
            )
            kind = _KINDS.get(mode) if mode is not None else None
            if oid is None:
                result = _Content("not_present")
            elif kind not in ("file", "symlink"):
                result = _Content(
                    "unsupported_type",
                    reason="gitlink" if kind == "gitlink" else "unsupported_mode",
                )
            elif file_count > config.max_snapshot_files:
                result = _Content("limit_exceeded", reason="snapshot_file_limit")
            else:
                result = reader.read(oid)
            rows[side].append(
                {
                    "change_index": index,
                    "old_path": old_path,
                    "new_path": new_path,
                    "path": path,
                    "revision": revision,
                    "blob": oid if kind in ("file", "symlink") else None,
                    "object_id": oid,
                    "mode": mode,
                    "kind": kind,
                    "state": result.state,
                    "size_bytes": result.size_bytes,
                    "encoding": "utf-8" if result.state == "available" else None,
                    "content": result.content,
                    "reason": result.reason,
                }
            )

    outcomes = {}
    for side, files in rows.items():
        recovered = sum(file["state"] == "available" for file in files)
        absent = sum(file["state"] == "not_present" for file in files)
        missing = len(files) - recovered - absent
        manifest_files = tuple(
            {
                key: file[key]
                for key in (
                    "change_index",
                    "object_id",
                    "state",
                    "size_bytes",
                    "reason",
                )
            }
            for file in files
        )
        outcomes[side] = replace(
            details,
            value=tuple(files),
            incomplete="snapshots_incomplete" if missing else None,
            metadata={
                **_snapshot_policy(extensions),
                "selected_count": len(files),
                "recovered_count": recovered,
                "not_present_count": absent,
                "unavailable_count": missing,
                "files": manifest_files,
            },
        )
    return outcomes
