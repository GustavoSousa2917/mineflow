"""Analyze publication dates and exact tag names."""

from collections import Counter

from mineflow import CollectionRequest, join_results

from ..common import counts, instant, month, report, window


def run(miner, *, start=None, end=None):
    releases, tags = miner.collect_many(
        [
            CollectionRequest("releases", filters=window("published_at", start, end)),
            CollectionRequest("tags"),
        ]
    )
    matches = join_results(releases, tags, left_key="tag_name", right_key="name")
    months = Counter(month(row.get("published_at")) for row in releases.records)
    ordered = sorted(
        (
            (dt, index, row)
            for index, row in enumerate(releases.records)
            if (dt := instant(row.get("published_at"))) is not None
        )
    )
    intervals = [
        {
            "metric": "publication_interval",
            "from_tag": older.get("tag_name"),
            "to_tag": newer.get("tag_name"),
            "elapsed_seconds": (new_date - old_date).total_seconds(),
        }
        for (old_date, _, older), (new_date, _, newer) in zip(ordered, ordered[1:])
    ]
    return report(
        "release_analytics",
        [
            *counts("month_utc", months),
            *intervals,
            *({"metric": "release_tag", **row} for row in matches.records),
            *({"metric": "tag", "record": row} for row in tags.records),
        ],
        matches,
        start=start,
        end=end,
    )
