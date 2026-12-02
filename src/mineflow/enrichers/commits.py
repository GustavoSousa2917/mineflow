"""On-demand patch and change metadata for pinned local Git commits."""

import math
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace

from ..contracts import Provider
from ..errors import ConfigurationError, OperationalError
from ..models import CollectionContext, Enrichment
from ..providers.local_git import (
    _BASE_PROBE_STDOUT_BYTES,
    _OBJECT_DIRECTORY_STDOUT_BYTES,
    GitOutputLimitError,
    LocalGitProvider,
)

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
    """Provide the optional diff and changed_files fields for local Git commits."""

    max_diff_bytes: int = 1024 * 1024
    max_files: int = 1000
    max_output_bytes: int = 8 * 1024 * 1024
    timeout: float = 30.0

    names = ("diff", "changed_files")

    def __post_init__(self) -> None:
        if any(
            type(value) is not int or value <= 0
            for value in (self.max_diff_bytes, self.max_files, self.max_output_bytes)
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
        }

    def validate_registration(
        self, resource: str, names: tuple[str, ...], provider: Provider, /
    ) -> None:
        if resource != "commits" or any(name not in self.names for name in names):
            raise ConfigurationError(
                "CommitEnricher supports diff and changed_files on commits."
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
        if base is not None and "shallow_history" in context.limitations:
            try:
                available = provider.has_commit(base, timeout=self.timeout)
            except OperationalError as error:
                return dict.fromkeys(
                    include, replace(details, unavailable=type(error).__name__)
                )
            if not available:
                return dict.fromkeys(
                    include, replace(details, unavailable="shallow_base_unavailable")
                )

        try:
            with provider.commit_comparison(sha, base, timeout=self.timeout) as compare:
                return {
                    name: self._compare(compare, name, sha, details) for name in include
                }
        except OperationalError as error:
            return dict.fromkeys(
                include, replace(details, unavailable=type(error).__name__)
            )

    def _compare(
        self,
        compare: Callable[[bool, int], bytes],
        name: str,
        sha: str,
        details: Enrichment,
    ) -> Enrichment:
        patch = name == "diff"
        patch_limited = patch and self.max_diff_bytes <= self.max_output_bytes
        output_limit = self.max_diff_bytes if patch_limited else self.max_output_bytes
        try:
            output = compare(patch, output_limit)
            value = (
                _patch_text(output)
                if patch
                else _changes(output, self.max_files, len(sha))
            )
        except GitOutputLimitError:
            return replace(
                details, unavailable="diff_limit" if patch_limited else "output_limit"
            )
        except _FileLimitError:
            return replace(details, unavailable="file_limit")
        except _NonTextPatchError:
            return replace(details, unavailable="non_text_patch")
        except _DiffDataError:
            return replace(details, unavailable="invalid_change_data")
        except OperationalError as error:
            return replace(details, unavailable=type(error).__name__)
        return replace(details, value=value)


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


def _changes(
    output: bytes, max_files: int, oid_size: int
) -> tuple[dict[str, object], ...]:
    fields = _fields(output)
    changes: dict[tuple[bytes, ...], dict[str, object]] = {}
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
            changes[paths] = {
                "old_path": old_path if status != b"A" else None,
                "new_path": new_path if status != b"D" else None,
                "change_type": change_type,
                "similarity": int(score) if score else None,
                "old_mode": old_mode.decode("ascii") if status != b"A" else None,
                "new_mode": new_mode.decode("ascii") if status != b"D" else None,
            }
            header = next(fields, None)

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
            change = changes[paths]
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
