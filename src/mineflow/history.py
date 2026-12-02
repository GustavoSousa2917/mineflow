"""Read-only Git path history and caller-defined longitudinal observations."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from os import PathLike

from ._identifiers import _is_public_identifier
from .collectors import CommitCollector
from .enrichers import CommitEnricher
from .errors import InvalidRequestError, OperationalError
from .evidence import _derived, _limit
from .miner import Miner
from .models import CollectionContext, CollectionRequest, CollectionResult
from .providers import LocalGitProvider
from .providers.local_git import GitHistoryError


class GitHistoryLimit(OperationalError):
    """The requested interval is longer than the configured history limit."""


class _PinnedHistory(LocalGitProvider):
    def __init__(self, path, context, ids, truncated, timeout):
        super().__init__(path, timeout=timeout)
        self._context = context
        self._ids = tuple(oid.encode("ascii") for oid in ids)
        self._truncated = truncated

    def resolve_context(self, repository: str, /) -> CollectionContext:
        return self._context

    def iter_commit_objects(self, revision: str, /):
        if revision != self._context.revision:
            raise ValueError("Unexpected revision in pinned Git history.")
        if self._ids:
            yield from self._read_commit_objects(
                b"\n".join(self._ids) + b"\n", list(self._ids)
            )
        if self._truncated:
            raise GitHistoryLimit("Git history reached the commit limit.")


def file_history(
    path: str | PathLike[str],
    paths: str | Sequence[str],
    /,
    *,
    start: str,
    end: str = "HEAD",
    repository: str = "local-repository",
    follow_renames: bool = True,
    include: Sequence[str] = (),
    max_commits: int = 10000,
    timeout: float = 30,
) -> CollectionResult:
    """Observe repository-relative paths on the verified first-parent interval (start, end]."""
    started_at = datetime.now(timezone.utc)
    _limit(max_commits)
    if not _is_public_identifier(repository) or type(follow_renames) is not bool:
        raise InvalidRequestError(
            "Expected a public repository identifier and a rename policy."
        )
    if isinstance(paths, str):
        paths = (paths,)
    if (
        not isinstance(paths, Sequence)
        or not paths
        or any(
            type(item) is not str
            or "\0" in item
            or any(piece in ("", ".", "..") for piece in item.split("/"))
            for item in paths
        )
    ):
        raise InvalidRequestError("History paths must be relative Git file paths.")
    paths = tuple(dict.fromkeys(paths))
    enricher = CommitEnricher(timeout=timeout)
    if isinstance(include, (str, bytes, bytearray)) or not isinstance(
        include, Sequence
    ):
        raise InvalidRequestError("History include must be a sequence.")
    requested = (
        "changed_files",
        *(item for item in include if item != "changed_files"),
    )
    request = CollectionRequest("commits", include=requested)
    if any(name not in enricher.names for name in request.include):
        raise InvalidRequestError("Unsupported history enrichment.")
    older = LocalGitProvider(path, ref=start, timeout=timeout)
    newer = LocalGitProvider(path, ref=end, timeout=timeout)
    base = tip = None
    limitations = ()
    criteria = {
        "paths": paths,
        "policy": "first_parent_start_exclusive_end_inclusive",
        "follow_renames": follow_renames,
        "max_commits": max_commits,
        "order": "newest_first",
        "include": request.include,
    }
    try:
        context = newer.resolve_context(repository)
        tip = context.revision
        limitations = context.limitations
        previous = older.resolve_context(repository)
        base = previous.revision
        if base is None or tip is None:
            raise GitHistoryError("The interval requires two available commits.")
        ids, truncated = newer.first_parent_range(base, tip, limit=max_commits)
    except OperationalError as error:
        return _derived(
            "file_history",
            repository,
            (),
            inputs=(),
            started_at=started_at,
            criteria={**criteria, "start": base, "end": tip},
            revision=tip,
            limitations=(*limitations, "first_parent_interval_unverified"),
            error=type(error).__name__,
        )

    bound = _PinnedHistory(path, context, ids, truncated, timeout)
    miner = Miner(repository, bound, collectors={"commits": CommitCollector()})
    miner.register_enricher("commits", enricher.names, enricher)
    source = miner.collect(request)
    tracked = set(paths)
    rows = []
    uncertain = False
    for record in source.records:
        files = record.get("changed_files")
        if files is None:
            rows.append({**record, "history_state": "unavailable"})
            uncertain = True
            continue
        moved = {}
        matches = []
        for change in files:
            old, new = change["old_path"], change["new_path"]
            if old in tracked or new in tracked:
                matches.append(change)
            if follow_renames and change["change_type"] == "renamed" and new in tracked:
                moved[new] = old
        if matches:
            rows.append(
                {
                    **record,
                    "matched_changes": tuple(matches),
                    "history_state": "observed",
                    "path_continuity": "uncertain" if uncertain else "path_based",
                }
            )
        tracked = (tracked - moved.keys()) | set(moved.values())
    limitations = (*limitations, "first_parent_path_identity_only")
    if uncertain:
        limitations += ("rename_continuity_unverified",)
    return _derived(
        "file_history",
        repository,
        rows,
        inputs=(source.manifest,),
        started_at=started_at,
        criteria={
            **criteria,
            "start": base,
            "end": tip,
            "commits_examined": len(source.records),
        },
        revision=tip,
        limitations=limitations,
    )


@dataclass(frozen=True)
class Observation:
    state: str
    event: str | None = None


def observe_history(
    history: CollectionResult,
    observer: Callable[[Mapping[str, object]], Observation],
    /,
    *,
    entity: str,
    newest_first: bool = True,
) -> CollectionResult:
    """Apply a consumer observation policy without interpreting code changes."""
    started_at = datetime.now(timezone.utc)
    if not _is_public_identifier(entity) or type(newest_first) is not bool:
        raise InvalidRequestError(
            "Expected a public entity identifier and an observation order."
        )
    records = reversed(history.records) if newest_first else iter(history.records)
    rows = []
    initial = last_available = last_revision = last_state = event = None
    unavailable = 0
    for record in records:
        revision = record.get("sha")
        if not _is_public_identifier(revision):
            raise TypeError("History records must contain a public SHA.")
        if initial is None:
            initial = revision
        last_revision = revision
        observation = (
            Observation("unavailable")
            if record.get("history_state") == "unavailable"
            else observer(record)
        )
        if (
            not isinstance(observation, Observation)
            or observation.state not in ("present", "absent", "unavailable")
            or (
                observation.event is not None
                and (
                    observation.state == "unavailable"
                    or not _is_public_identifier(observation.event)
                )
            )
        ):
            raise TypeError("Invalid history observation.")
        if observation.state == "unavailable":
            unavailable += 1
        else:
            last_state, last_available = observation.state, revision
        rows.append(
            {"sha": revision, "state": observation.state, "event": observation.event}
        )
        if observation.event is not None:
            event = observation.event
            break

    source = history.manifest
    criteria = {
        "entity": entity,
        "initial_observation": initial,
        "last_observation": last_revision,
        "last_available": last_available,
        "interval_end": source.revision,
        "termination": "event" if event else "interval_exhausted",
        "right_censored": event is None and last_state == "present",
        "censor_revision": last_available
        if event is None and last_state == "present"
        else None,
        "unavailable_count": unavailable,
    }
    limitations = (
        "observer_defined_observations",
        "right_censoring_at_last_confirmed_presence",
    )
    if unavailable:
        limitations += ("observations_unavailable",)
    return _derived(
        "longitudinal_observations",
        source.repository,
        rows,
        inputs=(source,),
        started_at=started_at,
        criteria=criteria,
        revision=source.revision,
        limitations=limitations,
        error="ObservationUnavailable" if unavailable else None,
    )
