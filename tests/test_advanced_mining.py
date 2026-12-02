import csv
import json
from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from mineflow import (
    CollectionStatus,
    InvalidRequestError,
    Miner,
    Observation,
    file_history,
    join_results,
    observe_history,
    temporal_evidence,
    textual_references,
    time_window,
)
from mineflow.http import HTTPResponse


def remote(resources, **options):
    calls = []

    def transport(url, headers, timeout, max_bytes, /):
        path = urlsplit(url).path
        calls.append(path)
        return HTTPResponse(
            200,
            {"content-type": "application/json"},
            json.dumps(resources[path.removeprefix("/repos/demo/repo/")]).encode(),
        )

    return (
        Miner.from_github(
            "demo/repo",
            use_env_token=False,
            transport=transport,
            raw_routes=("left", "right"),
            **options,
        ),
        calls,
    )


def raw(miner, name):
    return miner.collect("raw", parameters={"endpoint": name})


def change(path, git, commit, name, text):
    (path / name).write_text(text, encoding="utf-8")
    git(path, "add", "--", name)
    return commit(path, "refactor: update #17")


def test_join_stability_cardinality_and_export(tmp_path):
    miner, calls = remote(
        {
            "left": [{"k": 1}, {"k": 1}, {"k": True}, {"k": None}, {"k": 5}],
            "right": [{"id": 1, "x": "a"}, {"id": 1, "x": "b"}, {"id": True}],
        }
    )
    lhs, rhs = raw(miner, "left"), raw(miner, "right")
    mixed = join_results(lhs, rhs, left_key="k", right_key="id")
    assert [r["match_state"] for r in mixed.records] == [
        "matched",
        "matched",
        "matched",
        "matched",
        "matched",
        "unknown",
        "unmatched_in_input",
    ]
    assert [r["right"].get("x") for r in mixed.records[:4]] == ["a", "b"] * 2
    partial = replace(
        rhs, manifest=replace(rhs.manifest, status=CollectionStatus.PARTIAL)
    )
    assert (
        join_results(lhs, partial, left_key="k", right_key="id").records[-1][
            "match_state"
        ]
        == "unknown"
    )
    limited = join_results(lhs, partial, left_key="k", right_key="id", max_rows=1)
    assert limited.status is CollectionStatus.PARTIAL
    assert set(limited.manifest.limitations) >= {"incomplete_input", "join_row_limit"}
    (json_path,) = mixed.export(tmp_path / "result.json")
    doc = json.loads(json_path.read_text())
    assert len(doc["records"]) == 7
    assert len(doc["manifest"]["source_metadata"]["inputs"]) == 2
    csv_path, _ = mixed.export(tmp_path / "result.csv")
    with csv_path.open(newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 7
    assert len(calls) == 2


def test_textual_and_temporal_evidence_boundaries():
    miner, _ = remote(
        {
            "left": [
                {
                    "id": 1,
                    "body": "See #8, other/repo#19, https://github.com/demo/repo/pull/3",
                    "created_at": "2025-01-01T01:00:00+01:00",
                },
                {"id": 2, "body": "No reference", "created_at": "2025-02-01T00:00:00Z"},
                {"id": 3, "body": None, "created_at": None},
            ]
        }
    )
    origin = raw(miner, "left")
    refs = textual_references(origin, field="body")
    assert [r["target"]["number"] for r in refs.records] == [8, 19, 3]
    assert refs.records[0]["target"]["kind"] == "issue_or_pull_request"
    assert refs.records[-1]["target"]["kind"] == "pull_request"
    assert refs.status is CollectionStatus.PARTIAL

    start, end = "2025-01-01T00:00:00Z", "2025-02-01T00:00:00Z"
    mined = miner.collect(
        "raw",
        parameters={"endpoint": "left"},
        filters=time_window("created_at", start, end),
    )
    assert [row["id"] for row in mined.records] == [1]
    result = temporal_evidence(
        origin, field="created_at", start=start, end=end, include_end=True
    )
    assert [r["record"]["id"] for r in result.records] == [1, 2]
    assert result.status is CollectionStatus.PARTIAL
    with pytest.raises(InvalidRequestError):
        time_window("created_at", end, start)
    with pytest.raises(InvalidRequestError):
        time_window("created_at", "2025-01-01", end)


def test_file_history_tracks_renames_and_removals(repository, git, commit):
    start = change(repository, git, commit, "old.txt", "start")
    edit = change(repository, git, commit, "old.txt", "new")
    git(repository, "mv", "old.txt", "new.txt")
    rename = commit(repository)
    git(repository, "rm", "new.txt")
    deletion = commit(repository)
    history = file_history(
        repository, "new.txt", start=start, include=["source_before"]
    )
    assert history.status is CollectionStatus.COMPLETE
    assert [r["sha"] for r in history.records] == [deletion, rename, edit]
    assert history.records[0]["matched_changes"][0]["new_path"] is None
    assert history.records[1]["matched_changes"][0]["old_path"] == "old.txt"
    assert "source_before" in history.records[-1]
    assert history.manifest.source_metadata["criteria"]["start"] == start
    limited = file_history(repository, "new.txt", start=start, max_commits=1)
    assert limited.status is CollectionStatus.PARTIAL

    observed = observe_history(
        history,
        lambda row: Observation("unavailable" if row["sha"] == deletion else "present"),
        entity="file",
    )
    assert [r["sha"] for r in observed.records] == [edit, rename, deletion]
    assert observed.manifest.source_metadata["criteria"]["censor_revision"] == rename
    event = observe_history(
        history,
        lambda row: Observation("absent", "consumer-event"),
        entity="file",
    )
    assert len(event.records) == 1
    assert event.manifest.source_metadata["criteria"]["right_censored"] is False


def test_first_parent_history_does_not_include_side_branch(repository, git, commit):
    start = change(repository, git, commit, "base.txt", "start")
    git(repository, "checkout", "-b", "side")
    side = change(repository, git, commit, "side.txt", "new")
    git(repository, "checkout", "main")
    commit(repository)
    git(repository, "merge", "--no-ff", "--no-edit", "side")
    merge = git(repository, "rev-parse", "HEAD").decode().strip()
    result = file_history(repository, "side.txt", start=start, end=merge)
    assert result.status is CollectionStatus.COMPLETE
    assert [r["sha"] for r in result.records] == [merge]
    result = file_history(repository, "side.txt", start=side, end=merge)
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.failure.error_type == "GitHistoryError"


def test_shallow_unavailable_history(repository, git, commit, tmp_path):
    start = change(repository, git, commit, "file.txt", "1")
    change(repository, git, commit, "file.txt", "2")
    tip = change(repository, git, commit, "file.txt", "3")
    path = tmp_path / "shallow"
    git(tmp_path, "clone", "--depth=1", repository.as_uri(), str(path))
    result = file_history(path, "file.txt", start=start, end=tip)
    assert result.status is CollectionStatus.FAILED
    assert "first_parent_interval_unverified" in result.manifest.limitations


def test_local_and_remote_join_on_explicit_repository_and_sha(repository, git, commit):
    change(repository, git, commit, "sample.txt", "old")
    sha = change(repository, git, commit, "sample.txt", "new")
    local = Miner.from_git(repository, repository="demo/repo").collect(
        "commits",
        filters={"op": "eq", "field": "sha", "value": sha},
        include=("diff", "changed_files", "source_before", "source_after"),
    )
    miner, _ = remote({f"commits/{sha}/pulls": [{"id": 1, "number": 17}]})
    prs = miner.collect("commit_pull_requests", parameters={"sha": sha})
    with pytest.raises(InvalidRequestError):
        join_results(local, prs, left_key="sha")
    joined = join_results(local, prs, left_key="sha", repository_identity="demo/repo")
    assert joined.status is CollectionStatus.COMPLETE
    assert "source_after" in joined.records[0]["left"]
    assert joined.records[0]["right"]["pull_request_number"] == 17


def test_composition_keeps_empty_and_failed_source_manifests(tmp_path):
    from mineflow import compose_results

    miner, _ = remote({"left": [{"id": 1}], "right": []})
    left, empty = raw(miner, "left"), raw(miner, "right")
    failed = replace(
        empty, manifest=replace(empty.manifest, status=CollectionStatus.FAILED)
    )
    combined = compose_results(empty, left, failed)
    assert combined.status is CollectionStatus.PARTIAL
    assert combined.records == ({"source_index": 1, "record": {"id": 1}},)
    assert combined.manifest.source_metadata["inputs"] == (
        empty.manifest,
        left.manifest,
        failed.manifest,
    )
    (path,) = combined.export(tmp_path / "bundle.json")
    assert (
        len(json.loads(path.read_text())["manifest"]["source_metadata"]["inputs"]) == 3
    )


def test_history_keeps_index_and_worktree_untouched(repository, git, commit):
    start = change(repository, git, commit, "file.txt", "initial")
    end = change(repository, git, commit, "file.txt", "committed")
    (repository / "file.txt").write_text("staged", encoding="utf-8")
    git(repository, "add", "--", "file.txt")
    (repository / "file.txt").write_text("uncommitted", encoding="utf-8")
    before = (repository / ".git" / "index").read_bytes()
    refs = git(repository, "show-ref")
    history = file_history(
        repository, "file.txt", start=start, end=end, include=["source_after"]
    )
    assert history.records[0]["source_after"][0]["content"] == "committed"
    assert (repository / "file.txt").read_text() == "uncommitted"
    assert (repository / ".git" / "index").read_bytes() == before
    assert git(repository, "show-ref") == refs
