"""File change counts and recorded line churn."""

from pathlib import PurePosixPath

from mineflow import file_history

from ..common import report, window


def _accumulate(groups, key, change):
    bucket = groups.setdefault(
        key,
        {
            "changes": 0,
            "additions": None,
            "deletions": None,
            "unknown_additions": 0,
            "unknown_deletions": 0,
            "change_types": {},
        },
    )
    bucket["changes"] += 1
    kind = change["change_type"]
    kinds = bucket["change_types"]
    kinds[kind] = kinds.get(kind, 0) + 1
    for field in ("additions", "deletions"):
        value = change.get(field)
        if value is None:
            bucket[f"unknown_{field}"] += 1
        else:
            bucket[field] = (bucket[field] or 0) + value


def run(
    miner,
    *,
    start=None,
    end=None,
    path=None,
    history_start=None,
    paths=(),
    repository="local-repository",
):
    if bool(paths) != bool(history_start) or (paths and path is None):
        raise ValueError(
            "Informe caminhos, repositório local e base para consultar histórico."
        )
    source = miner.collect(
        "commits",
        filters=window("committed_at", start, end),
        include=["changed_files"],
        fields=["sha", "changed_files"],
    )
    files, extensions = {}, {}
    evidence = []
    for record in source.records:
        for change in record.get("changed_files") or ():
            key = change["new_path"] or change["old_path"]
            _accumulate(files, key, change)
            _accumulate(extensions, PurePosixPath(key).suffix, change)
            evidence.append({"kind": "change", "sha": record["sha"], **change})
    rows = [
        {
            "kind": category,
            "name": key,
            **value,
            "known_line_volume": sum(
                v for v in (value["additions"], value["deletions"]) if v is not None
            )
            if value["additions"] is not None or value["deletions"] is not None
            else None,
        }
        for category, groups in (("file", files), ("extension", extensions))
        for key, value in groups.items()
    ]
    rows.sort(
        key=lambda r: (
            r["kind"],
            r["known_line_volume"] is None,
            -(r["known_line_volume"] or 0),
            -r["changes"],
            r["name"],
        )
    )
    sources = [source]
    if paths and source.manifest.revision:
        history = file_history(
            path,
            paths,
            start=history_start,
            end=source.manifest.revision,
            repository=repository,
        )
        sources.append(history)
        evidence.extend({"kind": "history", "record": row} for row in history.records)
    return report(
        "repository_churn",
        [*rows, *evidence],
        *sources,
        start=start,
        end=end,
        paths=tuple(paths),
        history_start=history_start,
    )
