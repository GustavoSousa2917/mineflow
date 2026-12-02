"""Combine local Git evidence and synthetic GitHub responses without networking."""

import argparse
import json
from urllib.parse import urlsplit

from mineflow import (
    Miner,
    Observation,
    compose_results,
    file_history,
    join_results,
    observe_history,
    textual_references,
    time_window,
)
from mineflow.http import HTTPResponse

REPOSITORY = "demo/repo"


def fixture_transport(sha):
    routes = {
        "/contributors": [{"login": "demo", "contributions": 1}],
        f"/commits/{sha}/pulls": [{"id": 1, "number": 17, "body": "See #9"}],
        "/pulls/17/commits": [{"sha": sha, "commit": {"message": "Synthetic"}}],
        "/issues": [
            {
                "id": 2,
                "number": 9,
                "title": "Synthetic evidence",
                "created_at": "2025-01-15T00:00:00Z",
            }
        ],
        "/issues/17": {"number": 17, "pull_request": {}},
        "/issues/17/comments": [{"id": 3, "body": "Discussed in #9"}],
        "/pulls/17/comments": [{"id": 4, "body": "Code review for #9"}],
    }

    def get(url, headers, timeout, max_bytes, /):
        path = urlsplit(url).path.removeprefix(f"/repos/{REPOSITORY}")
        return HTTPResponse(
            200, {"content-type": "application/json"}, json.dumps(routes[path]).encode()
        )

    return get


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", help="Caminho do repositório Git local")
    parser.add_argument("start", help="Revisão inicial excluída do histórico")
    parser.add_argument("path", help="Caminho relativo cuja história será consultada")
    parser.add_argument("--end", default="HEAD", help="Revisão final inclusiva")
    parser.add_argument("--output", help="Destino JSON ou CSV em diretório existente")
    args = parser.parse_args(argv)

    local = Miner.from_git(args.repository, repository=REPOSITORY, ref=args.end)
    sample = local.collect("commits", fields=["sha"])
    sha = sample.manifest.revision
    if sha is None:
        parser.error("A revisão final precisa apontar para um commit existente.")
    local = Miner.from_git(args.repository, repository=REPOSITORY, ref=sha)
    commit = local.collect(
        "commits",
        filters={"op": "eq", "field": "sha", "value": sha},
        include=["diff", "changed_files", "source_before", "source_after"],
    )
    remote = Miner.from_github(
        REPOSITORY,
        use_env_token=False,
        raw_routes=["contributors"],
        transport=fixture_transport(sha),
    )
    contributors = remote.collect("raw", parameters={"endpoint": "contributors"})
    pulls = remote.collect("commit_pull_requests", parameters={"sha": sha})
    pr_commits = remote.collect("pull_request_commits", parameters={"number": 17})
    linked = join_results(commit, pulls, left_key="sha", repository_identity=REPOSITORY)
    issues = remote.collect(
        "issues",
        filters=time_window(
            "created_at", "2025-01-01T00:00:00Z", "2025-03-01T00:00:00Z"
        ),
    )
    discussion = remote.collect("pull_request_comments", parameters={"number": 17})
    review = remote.collect("pull_request_review_comments", parameters={"number": 17})
    commit_references = textual_references(commit, field="message")
    references = textual_references(pulls, field="body")
    comments_with_references = textual_references(discussion, field="body")
    review_references = textual_references(review, field="body")

    history = file_history(
        args.repository, args.path, start=args.start, end=sha, repository=REPOSITORY
    )

    def observe(record):
        changes = record["matched_changes"]
        return Observation(
            "present"
            if any(change["new_path"] is not None for change in changes)
            else "absent"
        )

    observations = observe_history(history, observe, entity=args.path)
    results = (
        contributors,
        pr_commits,
        linked,
        issues,
        discussion,
        review,
        commit_references,
        references,
        comments_with_references,
        review_references,
        history,
        observations,
    )
    for result in results:
        print(
            f"{result.manifest.request.resource}: {result.status.value} ({len(result.records)})"
        )

    if args.output:
        for path in compose_results(*results).export(args.output):
            print(path)


if __name__ == "__main__":
    main()
