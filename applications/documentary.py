"""Connect commit, pull request, issue and discussion evidence."""

from mineflow import (
    compose_results,
    join_results,
    temporal_evidence,
    textual_references,
)

from .common import report, window


def run(
    github,
    *,
    sha,
    local=None,
    repository=None,
    start=None,
    end=None,
    issues=None,
    commit=None,
    commit_text=None,
):
    window("created_at", start, end)
    pulls = github.collect("commit_pull_requests", parameters={"sha": sha})
    scope = pulls.manifest.repository.casefold()
    if repository is not None and repository.casefold() != scope:
        raise ValueError("O repositório da evidência documental diverge do solicitado.")
    if issues is not None and (
        issues.manifest.repository.casefold() != scope
        or issues.manifest.request.resource != "issues"
    ):
        raise ValueError("A coleta de issues deve pertencer ao mesmo repositório.")
    if commit is None and local is not None:
        commit = local.collect(
            "commits",
            filters={"op": "eq", "field": "sha", "value": sha},
            include=["changed_files", "diff", "source_before", "source_after"],
        )
    evidence = [pulls, textual_references(pulls, field="body")]
    if commit is not None:
        evidence.extend(
            [
                join_results(
                    commit, pulls, left_key="sha", repository_identity=repository
                ),
                textual_references(commit, field="message"),
            ]
        )
    elif commit_text is not None:
        text = report(
            "supplied_commit_message",
            [{"sha": sha, "message": commit_text}],
            pulls,
            policy="consumer_supplied_commit_text",
        )
        evidence.extend((text, textual_references(text, field="message")))
    for number in dict.fromkeys(row["pull_request_number"] for row in pulls.records):
        for resource in (
            "pull_request_commits",
            "pull_request_comments",
            "pull_request_review_comments",
        ):
            outcome = github.collect(resource, parameters={"number": number})
            evidence.append(outcome)
            if resource.endswith("_comments"):
                evidence.append(textual_references(outcome, field="body"))
    references = {
        (row["target"]["repository"].casefold(), row["target"]["number"])
        for item in evidence
        if item.manifest.request.resource == "textual_references"
        for row in item.records
        if row["target"]["kind"] != "pull_request"
    }
    if issues is None:
        issues = github.collect("issues")
    related = []
    for row in issues.records:
        if (issues.manifest.repository.casefold(), row.get("number")) in references:
            related.append(row)
            evidence.append(
                github.collect("issue_comments", parameters={"number": row["number"]})
            )
    evidence.append(
        report(
            "referenced_issues",
            related,
            issues,
            policy="explicit_text_targets_present_in_issues",
            unobserved_reference_numbers=tuple(
                sorted(
                    {number for repo, number in references if repo == scope}
                    - {row["number"] for row in related}
                )
            ),
        )
    )
    if start is not None:
        evidence.append(
            temporal_evidence(issues, field="created_at", start=start, end=end)
        )
    return compose_results(*evidence)
