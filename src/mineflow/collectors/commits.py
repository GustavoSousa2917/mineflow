"""Normalize raw Git commit objects into MineFlow records."""

import re
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime, timedelta, timezone
from typing import Protocol, runtime_checkable

from ..contracts import Provider
from ..errors import ConfigurationError, OperationalError
from ..models import CollectionContext

_IDENTITY = re.compile(rb"(.*) <([^<>]*)> (-?[0-9]+) ([+-])([0-9]{2})([0-9]{2})")


class CommitDataError(OperationalError):
    """A commit object could not be parsed or decoded."""


@runtime_checkable
class _CommitSource(Protocol):
    def iter_commit_objects(self, revision: str, /) -> Iterator[tuple[str, bytes]]: ...


def _identity(raw: bytes, encoding: str) -> tuple[str, str, str]:
    match = _IDENTITY.fullmatch(raw)
    if match is None:
        raise ValueError("Invalid Git identity.")
    name, email, timestamp, sign, hours, minutes = match.groups()
    if int(minutes) >= 60:
        raise ValueError("Invalid Git timezone offset.")
    offset = timedelta(hours=int(hours), minutes=int(minutes))
    tz = timezone(-offset if sign == b"-" else offset)
    date = datetime.fromtimestamp(int(timestamp), tz).isoformat(timespec="seconds")
    if sign == b"-" and not offset:
        date = date.removesuffix("+00:00") + "-00:00"
    return name.decode(encoding), email.decode(encoding), date


def _normalize(sha: str, obj: bytes) -> Mapping[str, object]:
    headers, separator, body = obj.partition(b"\n\n")
    values: dict[bytes, bytes] = {}
    parents = []
    try:
        if not separator:
            raise ValueError("Missing commit header separator.")
        for line in headers.split(b"\n"):
            key, _, value = line.partition(b" ")
            if key == b"parent":
                if len(value) != len(sha) or not re.fullmatch(rb"[0-9a-f]+", value):
                    raise ValueError("Invalid parent identifier.")
                parents.append(value)
            elif key in (b"author", b"committer", b"encoding"):
                if key in values:
                    raise ValueError("Duplicate commit metadata.")
                values[key] = value
        encoding = values.get(b"encoding", b"utf-8").decode("ascii")
        author_name, author_email, authored_at = _identity(values[b"author"], encoding)
        committer_name, committer_email, committed_at = _identity(
            values[b"committer"], encoding
        )
        message = body.decode(encoding)
        parent_ids = tuple(parent.decode("ascii") for parent in parents)
    except (LookupError, ValueError, OverflowError, OSError):
        raise CommitDataError(
            "Commit metadata or message could not be decoded."
        ) from None

    return {
        "sha": sha,
        "message": message,
        "subject": _subject(message),
        "author_name": author_name,
        "author_email": author_email,
        "authored_at": authored_at,
        "committer_name": committer_name,
        "committer_email": committer_email,
        "committed_at": committed_at,
        "parents": parent_ids,
        "is_merge": len(parent_ids) > 1,
    }


def _subject(message: str) -> str:
    # Only LF breaks a Git message line.
    subject_lines = []
    for line in message.strip("\n \t\r").split("\n"):
        if not line.strip():
            break
        subject_lines.append(line.rstrip())
    return " ".join(subject_lines)


class CommitCollector:
    """Collect commits from a provider that can read raw Git commit objects."""

    def collect(
        self, context: CollectionContext, provider: Provider, /
    ) -> Iterable[Mapping[str, object]]:
        if not isinstance(provider, _CommitSource):
            raise ConfigurationError(
                "CommitCollector requires a Git commit object source."
            )
        if context.revision is not None:
            for sha, obj in provider.iter_commit_objects(context.revision):
                yield _normalize(sha, obj)
