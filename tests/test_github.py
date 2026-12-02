import csv
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    ConfigurationError,
    CSVExporter,
    InvalidRequestError,
    Miner,
)
from mineflow.collectors import GitHubCollector, github_collectors
from mineflow.enrichers import GitHubCommitEnricher
from mineflow.http import HTTPResponse
from mineflow.providers import GitHubProvider
from mineflow.providers.github import GITHUB_API_VERSION, GITHUB_ORIGIN

ROOT = "/repos/demo/repo"
FIRST = "a" * 40
SECOND = "b" * 40
TOKEN = "synthetic-token-fixture"


def ok(value, *, link=None, status=200, headers=None):
    headers = {"content-type": "application/json", **(headers or {})}
    if link is not None:
        headers["Link"] = link
    return HTTPResponse(status, headers, json.dumps(value).encode())


class Offline:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers, timeout, max_bytes, /):
        parts = urlsplit(url)
        assert parts.scheme == "https" and parts.netloc == "api.github.com"
        self.calls.append((parts.path, parse_qs(parts.query), dict(headers)))
        if not self.responses:
            pytest.fail("Unexpected HTTP request.")
        return self.responses.pop(0)


def setup(*responses, **options):
    transport = Offline(*responses)
    options.setdefault("use_env_token", False)
    options.setdefault("sleep", lambda _: None)
    provider = GitHubProvider("demo", "repo", transport=transport, **options)
    miner = Miner(provider.repository, provider, collectors=github_collectors())
    return miner, transport


def commit(sha, message="refactor: fixture\n\nBody"):
    return {
        "sha": sha,
        "parents": [{"sha": SECOND}],
        "author": None,
        "commit": {
            "message": message,
            "author": {
                "name": "Fixture Author",
                "email": None,
                "date": "2024-01-01T00:00:00Z",
            },
            "committer": {"name": "Fixture Committer", "date": "2024-01-02T00:00:00Z"},
        },
    }


def link(target):
    return f'<{target}>; rel="next"'


def test_commits_pinned_sha_local_filters_projection_and_public_manifest(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GITHUB_TOKEN", "unused-environment-value")
    continuation = f"{GITHUB_ORIGIN}{ROOT}/commits?sha={FIRST}&per_page=1&page=2"
    miner, transport = setup(
        ok([{"sha": FIRST}]),
        ok([commit(FIRST)], link=link(continuation)),
        ok([commit(SECOND, "fix: not selected")]),
        token=TOKEN,
        use_env_token=True,
        ref="feature/a",
        per_page=1,
        timeout=4,
    )
    result = miner.collect(
        CollectionRequest(
            "commits",
            fields=[
                "sha",
                "subject",
                "author_email",
                "authored_at",
                "committer_name",
                "parents",
            ],
            filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        )
    )
    assert result.status is CollectionStatus.COMPLETE
    assert result.records == (
        {
            "sha": FIRST,
            "subject": "refactor: fixture",
            "author_email": None,
            "authored_at": "2024-01-01T00:00:00Z",
            "committer_name": "Fixture Committer",
            "parents": (SECOND,),
        },
    )
    assert result.manifest.revision == FIRST
    assert result.manifest.discarded_count == 1
    assert transport.calls[0][1] == {"per_page": ["1"], "sha": ["feature/a"]}
    assert all(call[1]["sha"] == [FIRST] for call in transport.calls[1:])
    assert all(
        call[2]["authorization"] == f"Bearer {TOKEN}" for call in transport.calls
    )
    assert all(
        call[2]["x-github-api-version"] == GITHUB_API_VERSION
        for call in transport.calls
    )
    info = result.manifest.source_metadata
    assert (
        info["pages"] == 2 and info["requests"] == 3 and info["records_collected"] == 2
    )
    assert info["parameters"]["sha"] == FIRST
    assert info["resolution"]["sha"] == "feature/a"
    assert info["limits"]["timeout_seconds"] == 4
    assert TOKEN not in repr(result.manifest)
    (main,) = result.export(tmp_path / "commits.json")
    table, side = result.export(
        tmp_path / "commits.csv", exporter=CSVExporter(mode="interchange")
    )
    with table.open(newline="", encoding="utf-8") as stream:
        headers, row = list(csv.reader(stream))
    assert (
        dict(zip(map(json.loads, headers), map(json.loads, row)))
        == json.loads(main.read_text())["records"][0]
    )
    assert json.loads(side.read_text())["manifest"]["source_metadata"]["pages"] == 2
    assert all(TOKEN not in target.read_text() for target in (main, table, side))
    assert len(transport.calls) == 3


def test_mutable_issues_filter_out_pull_requests_without_resolving_ref(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    fixture = [
        {
            "id": 1,
            "number": 4,
            "title": "Issue",
            "body": None,
            "user": {"login": "fixture"},
        },
        {"id": 2, "number": 5, "pull_request": {"url": "synthetic"}},
    ]
    miner, transport = setup(ok(fixture), ref="unresolved", use_env_token=True)
    requested = {"state": "closed", "since": "2024-01-01T00:00:00Z"}
    request = CollectionRequest("issues", parameters=requested)
    requested["state"] = "open"
    result = miner.collect(request)
    assert result.status is CollectionStatus.COMPLETE
    assert len(result.records) == 1 and result.records[0]["body"] is None
    assert result.records[0]["author"] == {"login": "fixture"}
    assert result.manifest.revision is None
    assert "github_mutable_pagination" in result.manifest.limitations
    assert transport.calls[0][0] == ROOT + "/issues"
    assert transport.calls[0][1]["state"] == ["closed"]
    assert transport.calls[0][2]["authorization"] == f"Bearer {TOKEN}"
    assert result.manifest.source_metadata["api_records_received"] == 2
    assert result.manifest.source_metadata["records_collected"] == 1
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    ("resource", "path", "entry", "expected", "parameters"),
    [
        (
            "pull_requests",
            "/pulls",
            {
                "id": 1,
                "title": "PR",
                "head": {"sha": FIRST, "ref": "main", "repo": None},
                "merged_at": None,
            },
            ("head", {"sha": FIRST, "ref": "main", "repository": None}),
            None,
        ),
        (
            "releases",
            "/releases",
            {"id": 1, "author": None, "tag_name": "v1", "draft": False},
            ("author", None),
            None,
        ),
        (
            "tags",
            "/tags",
            {"name": "v1", "commit": {"sha": FIRST}},
            ("commit", {"sha": FIRST}),
            None,
        ),
        (
            "branches",
            "/branches",
            {"name": "main", "protected": True},
            ("protected", True),
            {"protected": True},
        ),
        (
            "issue_comments",
            "/issues/5/comments",
            {"id": 1, "body": "discussion"},
            ("comment_kind", "issue_discussion"),
            {"number": 5},
        ),
        (
            "pull_request_comments",
            "/issues/5/comments",
            {"id": 1, "body": "thread"},
            ("comment_kind", "pull_request_discussion"),
            {"number": 5},
        ),
        (
            "pull_request_review_comments",
            "/pulls/5/comments",
            {"id": 1, "path": "file.py", "line": 4},
            ("comment_kind", "pull_request_review"),
            {"number": 5},
        ),
    ],
)
def test_specialized_resources_without_invented_revisions(
    resource, path, entry, expected, parameters
):
    responses = (ok([entry]),)
    if resource in ("issue_comments", "pull_request_comments"):
        target = {"number": 5}
        if resource == "pull_request_comments":
            target["pull_request"] = {}
        responses = (ok(target), *responses)
    miner, transport = setup(*responses)
    result = miner.collect(CollectionRequest(resource, parameters=parameters))
    assert result.status is CollectionStatus.COMPLETE
    assert result.records[0][expected[0]] == expected[1]
    assert result.manifest.revision is None
    assert transport.calls[-1][0] == ROOT + path
    assert "authorization" not in transport.calls[-1][2]
    assert result.manifest.source_metadata["resolution_requests"] == 0


@pytest.mark.parametrize(
    ("resource", "parameters"),
    [
        ("issues", {"state": False}),
        ("issues", {"since": "2024-02-30T00:00:00Z"}),
        ("branches", {"protected": "true"}),
        ("issues", {"page": 2}),
        ("issue_comments", None),
        ("pull_request_comments", {"number": True}),
        ("pull_request_review_comments", {"number": -1}),
        ("commits", {"sha": "unvalidated"}),
    ],
)
def test_whole_batch_validated_before_access(resource, parameters):
    miner, transport = setup()
    with pytest.raises(InvalidRequestError):
        miner.collect_many(
            ["issues", CollectionRequest(resource, parameters=parameters)]
        )
    assert transport.calls == []


def test_wrong_collector_binding_and_comment_type():
    transport = Offline()
    provider = GitHubProvider("demo", "repo", use_env_token=False, transport=transport)
    miner = Miner(
        provider.repository,
        provider,
        collectors={"issues": GitHubCollector("releases")},
    )
    with pytest.raises(ConfigurationError):
        miner.collect("issues")
    assert transport.calls == []
    miner, transport = setup(ok({"number": 5, "pull_request": {}}))
    result = miner.collect(
        CollectionRequest("issue_comments", parameters={"number": 5})
    )
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.failure.error_type == "GitHubCommentTargetMismatch"
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example.test/repos/demo/repo/issues?state=all&per_page=100&page=2",
        "http://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=2",
        "https://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=1",
        "https://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=3",
        "https://api.github.com/repos/demo/repo/issues?state=closed&per_page=100&page=2",
        "https://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=2&token=fixture",
        "https://api.github.com/repos/demo/other/issues?state=all&per_page=100&page=2",
        "https://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=2&page=2",
        "https://api.github.com/repos/demo/repo/issues?state=all&per_page=100&page=2#private",
    ],
)
def test_malicious_continuations_preserve_the_first_page(target):
    miner, transport = setup(ok([{"id": 1}], link=link(target)), token=TOKEN)
    result = miner.collect("issues")
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.failure.error_type == "GitHubPaginationError"
    assert result.records == ({"id": 1},)
    assert len(transport.calls) == 1
    assert TOKEN not in repr(result.manifest)


def test_canonical_pagination_checks_repository_identity():
    follow = f"{GITHUB_ORIGIN}/repositories/42/issues?state=all&per_page=100&page=2"
    miner, transport = setup(
        ok([{"id": 1}], link=link(follow)),
        ok({"id": 42, "full_name": "Demo/Repo"}),
        ok([{"id": 2}]),
    )
    result = miner.collect("issues")
    assert result.status is CollectionStatus.COMPLETE
    assert [call[0] for call in transport.calls] == [
        ROOT + "/issues",
        ROOT,
        "/repositories/42/issues",
    ]
    assert result.manifest.source_metadata["pages"] == 2

    miner, transport = setup(
        ok([{"id": 1}], link=link(follow)), ok({"id": 9, "full_name": "demo/repo"})
    )
    result = miner.collect("issues")
    assert result.status is CollectionStatus.PARTIAL
    assert len(transport.calls) == 2


@pytest.mark.parametrize(
    ("options", "remaining", "error"),
    [
        ({"max_pages": 1}, (), "GitHubPaginationLimit"),
        ({"max_records": 1}, (ok([{"id": 2}]),), "GitHubPaginationLimit"),
        ({"max_requests": 1}, (), "HTTPRequestLimit"),
        ({"max_attempts": 1}, (ok({}, status=503),), "HTTPStatusError"),
        ({}, (ok([{"id": 1}]),), "GitHubDuplicateRecords"),
    ],
)
def test_interruption_after_pages_is_partial(options, remaining, error):
    next_url = "?state=all&per_page=100&page=2"
    miner, _ = setup(ok([{"id": 1}], link=link(next_url)), *remaining, **options)
    result = miner.collect("issues")
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.failure.error_type == error
    assert result.manifest.record_count == 1
    if error == "GitHubDuplicateRecords":
        assert result.manifest.source_metadata["duplicate_records"] == 1


@pytest.mark.parametrize(
    ("payload", "http_status", "expected"),
    [
        ([], 200, CollectionStatus.EMPTY),
        ({"message": "Git Repository is empty."}, 409, CollectionStatus.EMPTY),
        ({"message": "Unexpected conflict"}, 409, CollectionStatus.FAILED),
        ({"message": "Git Repository is empty."}, 200, CollectionStatus.FAILED),
        ({"message": "Resource unavailable"}, 404, CollectionStatus.FAILED),
    ],
)
def test_empty_or_failed_commit_resolution(payload, http_status, expected):
    miner, transport = setup(ok(payload, status=http_status))
    result = miner.collect("commits")
    assert result.status is expected
    assert len(transport.calls) == 1


def test_remote_enrichment_only_on_accepted_records_and_patch_is_not_complete():
    files = [
        {
            "filename": "new.py",
            "previous_filename": "old.py",
            "status": "renamed",
            "additions": 1,
            "patch": "@@ -1 +1 @@\n-a\n+b",
        },
        {"filename": "binary.bin", "status": "modified"},
        {"filename": "malformed.py", "patch": {"invalid": True}},
    ]
    miner, transport = setup(
        ok([{"sha": FIRST}]),
        ok([commit(FIRST), commit(SECOND, "fix: ignored")]),
        ok({"sha": FIRST, "files": files}),
    )
    enricher = GitHubCommitEnricher()
    miner.register_enricher("commits", enricher.names, enricher)
    result = miner.collect(
        CollectionRequest(
            "commits",
            include=enricher.names,
            filters={"op": "startswith", "field": "subject", "value": "refactor:"},
        )
    )
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0]["changed_files"][0]["previous_filename"] == "old.py"
    assert [row["state"] for row in result.records[0]["patches"]] == [
        "reported_unverified",
        "not_provided",
        "malformed",
    ]
    attempts = result.manifest.enrichment_attempts
    assert attempts[0].complete
    assert attempts[1].incomplete == "patch_completeness_unverified"
    assert transport.calls[-1][0] == ROOT + "/commits/" + FIRST
    assert len(transport.calls) == 3


def test_remote_file_pages_preserve_previous_files_if_later_sha_changes():
    route = ROOT + "/commits/" + FIRST
    second = link(f"{GITHUB_ORIGIN}{route}?per_page=100&page=2")
    miner, _ = setup(
        ok([{"sha": FIRST}]),
        ok([commit(FIRST)]),
        ok({"sha": FIRST, "files": [{"filename": "one"}]}, link=second),
        ok({"sha": SECOND, "files": [{"filename": "wrong"}]}),
    )
    enricher = GitHubCommitEnricher()
    miner.register_enricher("commits", enricher.names, enricher)
    result = miner.collect(CollectionRequest("commits", include=["changed_files"]))
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0]["changed_files"] == ({"path": "one"},)
    assert result.manifest.enrichment_attempts[0].incomplete == "HTTPInvalidResponse"


@pytest.mark.parametrize(
    "invalid",
    [
        {"owner": "evil/owner"},
        {"repository": ".."},
        {"ref": "refs/../other"},
        {"token": "token\nAuthorization"},
        {"per_page": 101},
        {"max_attempts": 0},
        {"timeout": 0},
    ],
)
def test_provider_invalid_configuration_does_not_open_connection(invalid):
    parameters = {
        "owner": "demo",
        "repository": "repo",
        "use_env_token": False,
        **invalid,
    }
    with pytest.raises(ConfigurationError):
        GitHubProvider(**parameters)


@pytest.mark.parametrize("rows", [[], [commit(SECOND)]])
def test_history_cannot_silently_lose_or_change_pinned_first_commit(rows):
    miner, transport = setup(ok([{"sha": FIRST}]), ok(rows))
    result = miner.collect("commits")
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.revision == FIRST
    assert result.manifest.failure.error_type == "HTTPInvalidResponse"
    assert len(transport.calls) == 2


def test_later_batch_requests_have_independent_budgets_and_revisions():
    miner, _ = setup(ok([], status=404), ok([{"id": 3}]), max_requests=1)
    commits, issues = miner.collect_many(["commits", "issues"])
    assert commits.status is CollectionStatus.FAILED
    assert commits.manifest.failure.stage == "resolve"
    assert issues.status is CollectionStatus.COMPLETE
    assert issues.manifest.revision is None
    assert (
        commits.manifest.source_metadata["requests"]
        == issues.manifest.source_metadata["requests"]
        == 1
    )


def test_invalid_record_type_preserves_previous_records():
    miner, _ = setup(ok([{"id": 1, "body": None}, {"id": 2, "body": {"not": "text"}}]))
    result = miner.collect("issues")
    assert result.status is CollectionStatus.PARTIAL
    assert result.records == ({"id": 1, "body": None},)
    assert result.manifest.failure.error_type == "HTTPInvalidResponse"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, "HTTPAuthenticationError"),
        (403, "HTTPPermissionError"),
        (404, "HTTPNotFoundError"),
    ],
)
def test_http_failures_are_distinguishable_in_manifest_without_raw_details(
    status, error
):
    miner, transport = setup(
        ok({"message": "private detail"}, status=status), token=TOKEN
    )
    result = miner.collect("issues")
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.failure.error_type == error
    assert "private detail" not in repr(result.manifest)
    assert TOKEN not in repr(result.manifest)
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://api.github.com/repos/demo/repo/contributors",
        "//api.github.com/repos/demo/repo/contributors",
        "/repos/demo/other/contributors",
        "contributors/../issues",
        "contributors/%2e%2e/issues",
        "contributors/%252fissues",
        "contributors\\issues",
        "contributors#secret",
        "contributors?per_page=1",
        "contributors\n",
        "users",
    ],
)
def test_raw_routes_are_rejected_before_any_batch_request(endpoint):
    miner, transport = setup(raw_routes=("contributors",))
    with pytest.raises(InvalidRequestError):
        miner.collect_many(
            ["issues", CollectionRequest("raw", parameters={"endpoint": endpoint})]
        )
    assert transport.calls == []


@pytest.mark.parametrize(
    "query",
    [
        {"next": TOKEN},
        {"q": "https://example.invalid/path"},
        {"page": 2},
        {"state": "all", "STATE": "open"},
        {"access_token": "fake"},
        {"Per_Page": 5},
        {"per_page": True},
    ],
)
def test_raw_query_rejected_without_disclosing_credentials(query):
    miner, transport = setup(raw_routes=("contributors",), token=TOKEN)
    with pytest.raises(InvalidRequestError) as captured:
        miner.collect("raw", parameters={"endpoint": "contributors", "query": query})
    assert TOKEN not in str(captured.value)
    assert transport.calls == []


def test_raw_list_pagination_keeps_original_duplicates_and_local_projection():
    data = {"id": 7, "nested": {"value": None}}
    next_page = link(f"{GITHUB_ORIGIN}{ROOT}/contributors?per_page=1&page=2")
    miner, transport = setup(
        ok([data], link=next_page),
        ok([data]),
        raw_routes=("contributors",),
        token=TOKEN,
    )
    query = {"per_page": 1}
    request = CollectionRequest(
        "raw",
        parameters={"endpoint": ROOT + "/contributors", "query": query},
        filters={"op": "eq", "field": "id", "value": 7},
        fields=["nested"],
    )
    query["per_page"] = 9
    result = miner.collect(request)
    assert result.records == ({"nested": data["nested"]},) * 2
    assert result.manifest.source_metadata["pages"] == 2
    assert result.manifest.source_metadata["parameters"] == {"per_page": 1}
    assert TOKEN not in repr(result.manifest)
    assert all(
        call[2]["authorization"] == f"Bearer {TOKEN}" for call in transport.calls
    )


@pytest.mark.parametrize(
    "payload, params, status, expected",
    [
        (
            {"data": {"items": [{"original": None}]}},
            {"items_path": "data.items"},
            "complete",
            ({"original": None},),
        ),
        ({"items": []}, {"items_path": "items"}, "empty", ()),
        ({"id": 12}, {"shape": "object"}, "complete", ({"id": 12},)),
        ({}, {"shape": "object"}, "complete", ({},)),
        (None, {}, "failed", ()),
        ({}, {"items_path": "missing"}, "failed", ()),
        ([{"id": 3}, 9], {}, "partial", ({"id": 3},)),
    ],
)
def test_raw_response_shape(payload, params, status, expected):
    miner, transport = setup(ok(payload), raw_routes=("contributors",))
    result = miner.collect("raw", parameters={"endpoint": "contributors", **params})
    assert result.status.value == status
    assert result.records == expected
    assert ("page" in transport.calls[0][1]) == (params.get("shape") != "object")


@pytest.mark.parametrize(
    "target",
    [
        "https://other.invalid/repos/demo/repo/contributors?per_page=100&page=2",
        "/repos/demo/repo/./contributors?per_page=100&page=2",
        "/repos/demo/repo/%63ontributors?per_page=100&page=2",
        "/repos/demo/repo/contributors?per_page=100&page=2&page=2",
        "/repos/demo/repo/contributors?per_page=100&page=1",
        "/repos/demo/repo/contributors?per_page=100&page=2&token=unsafe",
    ],
)
def test_raw_unsafe_next_keeps_first_page(target):
    miner, transport = setup(
        ok([{"id": 1}], link=link(target)),
        raw_routes=("contributors",),
    )
    result = miner.collect("raw", parameters={"endpoint": "contributors"})
    assert result.status is CollectionStatus.PARTIAL
    assert result.records == ({"id": 1},)
    assert len(transport.calls) == 1


def test_api_confirmed_relationships_do_not_fabricate_revisions():
    miner, calls = setup(
        ok([{"id": 2, "number": 14, "title": "Changes"}]),
        ok([commit(FIRST)]),
    )
    associates, commits = miner.collect_many(
        [
            CollectionRequest("commit_pull_requests", parameters={"sha": FIRST}),
            CollectionRequest("pull_request_commits", parameters={"number": 14}),
        ]
    )
    assert [call[0] for call in calls.calls] == [
        f"{ROOT}/commits/{FIRST}/pulls",
        f"{ROOT}/pulls/14/commits",
    ]
    for result in (associates, commits):
        assert result.status is CollectionStatus.COMPLETE
        assert result.manifest.revision is None
        assert result.records[0]["sha"] == FIRST
        assert result.records[0]["pull_request_number"] == 14
        assert result.records[0]["evidence_kind"] == "api_confirmed"


def test_raw_response_selector_does_not_record_the_configured_token():
    token = "synthetic_secret"
    miner, transport = setup(raw_routes=("contributors",), token=token)
    with pytest.raises(InvalidRequestError) as captured:
        miner.collect(
            "raw",
            parameters={"endpoint": "contributors", "items_path": f"outer.{token}"},
        )
    assert token not in str(captured.value)
    assert transport.calls == []


def test_api_relationship_commit_ceiling_is_reported_as_incomplete():
    rows = [commit(f"{index:040x}") for index in range(250)]
    miner, transport = setup(ok(rows), per_page=100)
    result = miner.collect("pull_request_commits", parameters={"number": 2})
    assert result.status is CollectionStatus.PARTIAL
    assert len(result.records) == 250
    assert result.manifest.source_metadata["api_record_ceiling"] == 250
    assert result.manifest.failure.error_type == "GitHubPaginationLimit"
    assert len(transport.calls) == 1


def test_issue_pagination_accepts_github_forward_cursor_with_page_and_since():
    since = "2026-10-01T17:53:08Z"
    next_url = (
        f"{GITHUB_ORIGIN}/repositories/42/issues"
        "?per_page=100&since=2026-10-01T17%3A53%3A08Z&state=all&page=2&after=cursor%3D"
    )
    miner, transport = setup(
        ok([{"id": 1}], link=link(next_url)),
        ok({"id": 42, "full_name": "demo/repo"}),
        ok([{"id": 2}]),
    )
    outcome = miner.collect("issues", parameters={"since": since})
    assert outcome.status is CollectionStatus.COMPLETE
    assert tuple(row["id"] for row in outcome.records) == (1, 2)
    assert outcome.manifest.source_metadata["pages"] == 2
    assert transport.calls[-1][1]["after"] == ["cursor="]
    assert "after" not in outcome.manifest.source_metadata["parameters"]


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "&after=cursor",
        "&after=",
        "&after=next&after=",
        "&after=a%0Ab",
        "&before=next",
    ],
)
def test_issue_pagination_rejects_changed_or_repeated_cursor(suffix):
    first = "?per_page=100&state=all&page=2&after=cursor"
    second = "?per_page=100&state=all&page=3" + suffix
    miner, transport = setup(
        ok([{"id": 1}], link=link(first)), ok([{"id": 2}], link=link(second))
    )
    outcome = miner.collect("issues")
    assert outcome.status is CollectionStatus.PARTIAL
    assert outcome.manifest.failure.error_type == "GitHubPaginationError"
    assert len(transport.calls) == 2
