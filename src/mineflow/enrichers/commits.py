"""On-demand patch and change metadata for pinned local Git commits."""

import math
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from ..contracts import Provider
from ..errors import ConfigurationError, OperationalError
from ..models import CollectionContext, Enrichment
from ..providers.local_git import (
    _BASE_PROBE_STDOUT_BYTES,
    _OBJECT_DIRECTORY_STDOUT_BYTES,
    _OBJECT_INFO_STDOUT_BYTES,
    GitOutputLimitError,
    LocalGitProvider,
    _CommitComparison,
)
from .snapshots import _SNAPSHOT_NAMES, _read_snapshots, _snapshot_policy

_CHANGE_TYPES = {
    b"A": "added",
    b"D": "deleted",
    b"M": "modified",
    b"R": "renamed",
    b"T": "type_changed",
}
_RAW_HEADER = re.compile(
    rb":([0-7]{6}) ([0-7]{6}) ([0-9a-f]+) ([0-9a-f]+) ([ADMRT])([0-9]{0,3})"
)
_NON_TEXT = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _FileLimitError(OperationalError):
    """The change list exceeded the configured number of files."""


class _DiffDataError(OperationalError):
    """Git returned incomplete or inconsistent change data."""


class _NonTextPatchError(OperationalError):
    """Git returned a patch that cannot safely be represented as text."""


@dataclass(frozen=True)
class CommitEnricher:
    """Provide optional diffs, changed files and historical file contents."""

    max_diff_bytes: int = 1024 * 1024
    max_files: int = 1000
    max_output_bytes: int = 8 * 1024 * 1024
    timeout: float = 30.0

    max_blob_bytes: int = 1024 * 1024
    max_snapshot_files: int = 100
    max_snapshot_bytes: int = 8 * 1024 * 1024
    source_extensions: Sequence[str] = ()

    names = ("diff", "changed_files", *_SNAPSHOT_NAMES)

    def __post_init__(self) -> None:
        if any(
            type(value) is not int or value <= 0
            for value in (
                self.max_diff_bytes,
                self.max_files,
                self.max_output_bytes,
                self.max_blob_bytes,
                self.max_snapshot_files,
                self.max_snapshot_bytes,
            )
        ):
            raise ConfigurationError("Git enrichment limits must be positive integers.")
        if (
            type(self.timeout) not in (int, float)
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ConfigurationError(
                "Git enrichment timeout must be positive and finite."
            )

        if not isinstance(self.source_extensions, Sequence) or isinstance(
            self.source_extensions, (str, bytes, bytearray)
        ):
            raise ConfigurationError(
                "Source extensions must be a sequence of suffixes."
            )
        suffixes = tuple(self.source_extensions)
        if any(
            type(suffix) is not str or not re.fullmatch(r"\.[\w.+-]+", suffix)
            for suffix in suffixes
        ):
            raise ConfigurationError(
                "Each source extension must be a dot-prefixed suffix."
            )
        object.__setattr__(self, "source_extensions", tuple(dict.fromkeys(suffixes)))

    @property
    def limits(self) -> Mapping[str, int | float]:
        return {
            "max_diff_bytes": self.max_diff_bytes,
            "max_files": self.max_files,
            "max_output_bytes": self.max_output_bytes,
            "patch_stdout_bytes": min(self.max_diff_bytes, self.max_output_bytes),
            "object_directory_stdout_bytes": _OBJECT_DIRECTORY_STDOUT_BYTES,
            "base_probe_stdout_bytes": _BASE_PROBE_STDOUT_BYTES,
            "timeout_seconds": self.timeout,
            "rename_similarity_percent": 50,
            "max_blob_bytes": self.max_blob_bytes,
            "max_snapshot_files": self.max_snapshot_files,
            "max_snapshot_bytes": self.max_snapshot_bytes,
            "object_probe_stdout_bytes": min(
                _OBJECT_INFO_STDOUT_BYTES, self.max_output_bytes
            ),
            "blob_stdout_bytes": min(
                self.max_blob_bytes, self.max_snapshot_bytes, self.max_output_bytes
            ),
        }

    def validate_registration(
        self, resource: str, names: tuple[str, ...], provider: Provider, /
    ) -> None:
        if resource != "commits" or any(name not in self.names for name in names):
            raise ConfigurationError(
                "CommitEnricher supports only its declared fields on commits."
            )
        if not isinstance(provider, LocalGitProvider):
            raise ConfigurationError("CommitEnricher requires LocalGitProvider.")

    def enrich(
        self,
        context: CollectionContext,
        provider: Provider,
        record: Mapping[str, object],
        include: tuple[str, ...],
        /,
    ) -> Mapping[str, Enrichment]:
        if not isinstance(provider, LocalGitProvider):
            raise ConfigurationError("CommitEnricher requires LocalGitProvider.")
        sha, parents = record.get("sha"), record.get("parents")
        if (
            not isinstance(sha, str)
            or not isinstance(parents, tuple)
            or any(not isinstance(parent, str) for parent in parents)
            or any(name not in self.names for name in include)
        ):
            raise TypeError(
                "CommitEnricher requires normalized Git commit records and field names."
            )
        base = parents[0] if parents else None
        if not parents:
            policy = "empty_tree"
        elif len(parents) == 1:
            policy = "parent"
        else:
            policy = "first_parent"
        details = Enrichment(reference=sha, base=base, policy=policy)
        sides = tuple(name for name in _SNAPSHOT_NAMES if name in include)

        def unavailable(names: tuple[str, ...], reason: str) -> dict[str, Enrichment]:
            return {
                name: replace(
                    details,
                    unavailable=reason,
                    metadata=(
                        _snapshot_policy(self.source_extensions)
                        if name in sides
                        else None
                    ),
                )
                for name in names
            }

        if base is not None and "shallow_history" in context.limitations:
            try:
                available = provider.has_commit(base, timeout=self.timeout)
            except OperationalError as error:
                return unavailable(include, type(error).__name__)
            if not available:
                return unavailable(include, "shallow_base_unavailable")

        try:
            with provider.commit_comparison(sha, base, timeout=self.timeout) as compare:
                outcomes: dict[str, Enrichment] = {}
                entries = None
                if "diff" in include:
                    outcomes["diff"] = self._patch(compare, details)
                if "changed_files" in include:
                    try:
                        entries = self._load_changes(compare, stats=True)
                    except OperationalError as error:
                        outcomes.update(
                            unavailable(("changed_files",), _change_reason(error))
                        )
                    else:
                        outcomes["changed_files"] = replace(
                            details, value=tuple(entry.metadata for entry in entries)
                        )
                if sides:
                    try:
                        if entries is None:
                            entries = self._load_changes(compare, stats=False)
                    except OperationalError as error:
                        outcomes.update(unavailable(sides, _change_reason(error)))
                    else:
                        outcomes.update(
                            _read_snapshots(self, compare, entries, sides, details)
                        )
                return outcomes
        except OperationalError as error:
            return unavailable(include, type(error).__name__)

    def _patch(self, compare: _CommitComparison, details: Enrichment) -> Enrichment:
        patch_limited = self.max_diff_bytes <= self.max_output_bytes
        try:
            value = _patch_text(
                compare(True, min(self.max_diff_bytes, self.max_output_bytes))
            )
        except GitOutputLimitError:
            return replace(
                details, unavailable="diff_limit" if patch_limited else "output_limit"
            )
        except _NonTextPatchError:
            return replace(details, unavailable="non_text_patch")
        except OperationalError as error:
            return replace(details, unavailable=type(error).__name__)
        return replace(details, value=value)

    def _load_changes(
        self, compare: _CommitComparison, *, stats: bool
    ) -> tuple["_Change", ...]:
        output = (
            compare(False, self.max_output_bytes)
            if stats
            else compare.raw(self.max_output_bytes)
        )
        return _change_entries(output, self.max_files, len(compare.oid), stats=stats)


def _change_reason(error: OperationalError) -> str:
    if isinstance(error, GitOutputLimitError):
        return "output_limit"
    if isinstance(error, _FileLimitError):
        return "file_limit"
    if isinstance(error, _DiffDataError):
        return "invalid_change_data"
    return type(error).__name__


def _patch_text(output: bytes) -> str:
    # Attributes can force a nominally binary blob to be treated as text.
    if _NON_TEXT.search(output):
        raise _NonTextPatchError
    try:
        return output.decode("utf-8")
    except UnicodeDecodeError:
        raise _NonTextPatchError from None


def _fields(output: bytes) -> Iterator[bytes]:
    start = 0
    while start < len(output):
        end = output.find(b"\0", start)
        if end < 0:
            raise _DiffDataError
        yield output[start:end]
        start = end + 1


@dataclass(frozen=True)
class _Change:
    metadata: dict[str, object]
    old_oid: str | None
    new_oid: str | None


def _changes(
    output: bytes, max_files: int, oid_size: int
) -> tuple[dict[str, object], ...]:
    return tuple(
        item.metadata
        for item in _change_entries(output, max_files, oid_size, stats=True)
    )


def _change_entries(
    output: bytes, max_files: int, oid_size: int, *, stats: bool
) -> tuple[_Change, ...]:
    fields = _fields(output)
    changes: dict[tuple[bytes, ...], _Change] = {}
    header = next(fields, None)
    try:
        while header is not None and header.startswith(b":"):
            if len(changes) >= max_files:
                raise _FileLimitError
            match = _RAW_HEADER.fullmatch(header)
            if match is None:
                raise _DiffDataError
            old_mode, new_mode, old_oid, new_oid, status, score = match.groups()
            if (
                len(old_oid) != oid_size
                or len(new_oid) != oid_size
                or bool(score) != (status == b"R")
                or (score and int(score) > 100)
            ):
                raise _DiffDataError
            paths = (next(fields),)
            if status == b"R":
                paths += (next(fields),)
            if not all(paths) or paths in changes:
                raise _DiffDataError
            old_path = paths[0].decode("utf-8", errors="surrogateescape")
            new_path = paths[-1].decode("utf-8", errors="surrogateescape")
            change_type = _CHANGE_TYPES[status]
            if status == b"M" and old_mode != new_mode and old_oid == new_oid:
                change_type = "mode_changed"
            metadata = {
                "old_path": old_path if status != b"A" else None,
                "new_path": new_path if status != b"D" else None,
                "change_type": change_type,
                "similarity": int(score) if score else None,
                "old_mode": old_mode.decode("ascii") if status != b"A" else None,
                "new_mode": new_mode.decode("ascii") if status != b"D" else None,
            }
            if (status == b"A") != (old_oid == b"0" * oid_size) or (status == b"D") != (
                new_oid == b"0" * oid_size
            ):
                raise _DiffDataError
            changes[paths] = _Change(
                metadata,
                old_oid.decode("ascii") if status != b"A" else None,
                new_oid.decode("ascii") if status != b"D" else None,
            )
            header = next(fields, None)

        if not stats:
            if header is not None:
                raise _DiffDataError
            return tuple(changes.values())
        seen = set()
        while header is not None:
            numstat = header.split(b"\t", 2)
            if len(numstat) != 3:
                raise _DiffDataError
            added, deleted, path = numstat
            paths = (path,) if path else (next(fields), next(fields))
            if paths not in changes or paths in seen:
                raise _DiffDataError
            seen.add(paths)
            change = changes[paths].metadata
            binary = added == deleted == b"-"
            if not binary and any(
                not value.isdigit() or len(value) > 20 for value in (added, deleted)
            ):
                raise _DiffDataError
            gitlink = "160000" in (change["old_mode"], change["new_mode"])
            change.update(
                is_binary=None if gitlink else binary,
                additions=None if gitlink or binary else int(added),
                deletions=None if gitlink or binary else int(deleted),
            )
            header = next(fields, None)
        if seen != changes.keys():
            raise _DiffDataError
    except StopIteration:
        raise _DiffDataError from None
    return tuple(changes.values())
