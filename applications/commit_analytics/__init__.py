"""Descriptive commit activity."""

import re
from collections import Counter

from ..common import counts, month, report, window

_PREFIX = re.compile(r"^([a-z][a-z0-9_-]*)(?:\([^()]+\))?!?:")


def run(miner, *, start=None, end=None):
    source = miner.collect(
        "commits",
        fields=["sha", "subject", "message", "author_name", "committed_at"],
        filters=window("committed_at", start, end),
    )
    months, authors, prefixes = Counter(), Counter(), Counter()
    candidates = []
    for row in source.records:
        months[month(row.get("committed_at"))] += 1
        authors[row.get("author_name")] += 1
        subject = row.get("subject")
        match = _PREFIX.match(subject) if isinstance(subject, str) else None
        prefixes[match.group(1) if match else None] += 1
        message = row.get("message")
        if isinstance(message, str) and message.startswith("refactor:"):
            candidates.append(
                {
                    "metric": "refactor_candidate",
                    **{key: value for key, value in row.items() if key != "message"},
                }
            )
    summary = (
        [{"metric": "total", "count": len(source.records)}] if source.records else []
    )
    return report(
        "commit_analytics",
        [
            *summary,
            *counts("month_utc", months),
            *counts("author_name", authors),
            *counts("prefix", prefixes),
            *candidates,
        ],
        source,
        start=start,
        end=end,
        date_field="committed_at",
    )
