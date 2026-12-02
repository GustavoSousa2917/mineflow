"""Descriptive GitHub issue and comment metrics."""

from collections import Counter

from ..common import counts, instant, month, report, window


def run(miner, *, start=None, end=None, comments_for=(), state="all"):
    source = miner.collect(
        "issues",
        parameters={"state": state},
        filters=window("created_at", start, end),
    )
    sources = [source]
    groups = {
        key: Counter()
        for key in ("state", "opened_month_utc", "closed_month_utc", "label")
    }
    details = []
    issue_numbers = {row["number"] for row in source.records if "number" in row}
    for row in source.records:
        groups["state"][row.get("state")] += 1
        groups["opened_month_utc"][month(row.get("created_at"))] += 1
        groups["closed_month_utc"][month(row.get("closed_at"))] += 1
        labels = row.get("labels")
        if labels is None:
            groups["label"][None] += 1
        else:
            for label in labels:
                groups["label"][
                    label if isinstance(label, str) else label.get("name")
                ] += 1
        opened, closed = instant(row.get("created_at")), instant(row.get("closed_at"))
        details.append(
            {
                "metric": "issue",
                "number": row.get("number"),
                "state": row.get("state"),
                "is_open": row["state"] == "open"
                if row.get("state") in ("open", "closed")
                else None,
                "reported_comments": row.get("comments"),
                "elapsed_seconds": (closed - opened).total_seconds()
                if opened and closed and closed >= opened
                else None,
            }
        )
    for number in dict.fromkeys(comments_for):
        if number not in issue_numbers:
            continue
        outcome = miner.collect("issue_comments", parameters={"number": number})
        sources.append(outcome)
        authors = {
            row["author"]["login"]
            for row in outcome.records
            if row.get("author") and row["author"].get("login")
        }
        details.append(
            {
                "metric": "collected_comments",
                "number": number,
                "count": len(outcome.records),
                "known_authors": len(authors),
                "status": outcome.status.value,
            }
        )
    return report(
        "issue_analytics",
        [
            *(row for name, values in groups.items() for row in counts(name, values)),
            *details,
        ],
        *sources,
        start=start,
        end=end,
        state=state,
        comment_targets=tuple(comments_for),
        unobserved_comment_targets=tuple(
            n for n in comments_for if n not in issue_numbers
        ),
    )
