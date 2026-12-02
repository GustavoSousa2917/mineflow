import ast
import csv
import json

import pytest

from applications import (
    commit_analytics,
    demo,
    gof_research,
    issue_analytics,
    release_analytics,
    repository_churn,
    traceability,
)
from applications.cli import main
from applications.demonstrate import run as demonstrate
from applications.gof_research.artifacts import review_artifacts
from applications.gof_research.detectors import observer_signals
from mineflow import CollectionStatus, Miner
from mineflow.http import HTTPResponse


@pytest.fixture
def environment(git):
    with demo.fixture() as data:
        yield data


@pytest.fixture
def study(environment):
    path, _, sha, _, final = environment
    source, candidates = gof_research.collect(
        Miner.from_git(path, repository=demo.REPOSITORY, ref=final), synthetic=True
    )
    candidate = next(
        row
        for row in candidates.records
        if row["classification"] == "candidate_introduction"
    )
    assert candidate["sha"] == sha
    return source, candidates, candidate


def assessment(candidate, **overrides):
    return {
        "candidate_id": candidate["candidate_id"],
        "reviewer": "reader-a",
        "decision": "confirmed_introduction",
        "event_category": "structural_refactoring",
        "justification": "Compared both snapshots.",
        "before_evidence": "old side",
        "after_evidence": "new side",
        **overrides,
    }


def transport(payload):
    def get(url, headers, timeout, max_bytes, /):
        return HTTPResponse(
            200, {"content-type": "application/json"}, json.dumps(payload).encode()
        )

    return Miner.from_github("demo/fixture", transport=get, use_env_token=False)


def test_commit_metrics_utc_bins_and_literal_refactor(environment):
    path, _, _, _, end = environment
    result = commit_analytics.run(
        Miner.from_git(path, ref=end),
        start="2025-02-28T19:00:00-05:00",
        end="2025-04-01T00:00:00Z",
    )
    assert {row["metric"] for row in result.records} == {
        "total",
        "month_utc",
        "author_name",
        "prefix",
        "refactor_candidate",
    }
    assert result.records[0]["count"] == 1
    assert result.manifest.revision == end


def test_churn_uses_history_and_keeps_binary_line_counts_unknown(
    environment, git, commit
):
    path, base, _, _, _ = environment
    (path / "opaque.bin").write_bytes(b"\0\xff\0")
    git(path, "add", "opaque.bin")
    final = commit(path, "feat: add synthetic binary")
    result = repository_churn.run(
        Miner.from_git(path, ref=final),
        path=path,
        history_start=base,
        paths=["subject.py"],
    )
    binary = next(row for row in result.records if row.get("name") == "opaque.bin")
    assert binary["known_line_volume"] is None
    assert binary["unknown_additions"] == binary["unknown_deletions"] == 1
    assert sum(row["kind"] == "history" for row in result.records) == 3
    assert len(result.manifest.source_metadata["inputs"]) == 2


def test_issue_metrics_ignore_pulls_and_preserve_partial(environment):
    _, _, sha, _, _ = environment
    result = issue_analytics.run(demo.github(sha), comments_for=[9, 99])
    issue = next(row for row in result.records if row["metric"] == "issue")
    assert issue["number"] == 9 and issue["elapsed_seconds"] == 86400
    assert (
        next(row for row in result.records if row["metric"] == "collected_comments")[
            "count"
        ]
        == 1
    )
    assert result.manifest.source_metadata["criteria"][
        "unobserved_comment_targets"
    ] == (99,)
    partial = issue_analytics.run(transport([{"number": 1, "id": 1}, 7]))
    assert partial.status is CollectionStatus.PARTIAL
    assert (
        next(row for row in partial.records if row["metric"] == "issue")["is_open"]
        is None
    )
    assert issue_analytics.run(transport([])).status is CollectionStatus.EMPTY


def test_release_tag_matching_and_missing_publication(environment):
    _, _, sha, _, _ = environment
    result = release_analytics.run(demo.github(sha))
    assert sum(row["metric"] == "release_tag" for row in result.records) == 2
    assert sum(row["metric"] == "tag" for row in result.records) == 3
    interval = next(
        row for row in result.records if row["metric"] == "publication_interval"
    )
    assert interval["elapsed_seconds"] == 31 * 86400
    assert release_analytics.run(transport([])).status is CollectionStatus.EMPTY


def test_trace_evidence_kinds_and_csv(environment, tmp_path):
    path, _, sha, _, _ = environment
    result = traceability.run(
        demo.github(sha),
        sha=sha,
        local=Miner.from_git(path, ref=sha, repository=demo.REPOSITORY),
        repository=demo.REPOSITORY,
        start="2025-01-01T00:00:00Z",
        end="2025-03-01T00:00:00Z",
    )
    kinds = {row["record"].get("evidence_kind") for row in result.records}
    assert {"api_confirmed", "explicit_text_reference", "temporal_association"} <= kinds
    records = result.records
    assert any(row["record"].get("match_state") == "matched" for row in records)
    path, manifest = result.export(tmp_path / "trace.csv")
    with path.open(newline="") as handle:
        assert len(list(csv.DictReader(handle))) == len(records)
    assert manifest.is_file()


@pytest.mark.parametrize(
    "source",
    [
        "# Observer, Factory Method and Singleton\nclass Observer: pass",
        demo.AFTER.replace("self.listeners:", "self.other:"),
        demo.AFTER.replace("listener.update()", "other.update()"),
        demo.AFTER.replace("self.listeners = []", "other = []"),
        demo.AFTER.replace(
            "        self.listeners.append(listener)",
            "        def nested():\n            self.listeners.append(listener)",
        ),
    ],
)
def test_observer_false_positive_rejections(source):
    assert list(observer_signals(ast.parse(source))) == []


def test_research_marks_mention_intro_and_removed_separately(study):
    source, candidates, row = study
    assert "source_before" in source.records[0] and "diff" in source.records[0]
    assert row["before_blob"] != row["after_blob"]
    assert row["before_lines"] is None and row["after_lines"]
    assert {item["classification"] for item in candidates.records} == {
        "textual_mention",
        "candidate_introduction",
        "candidate_removal",
    }
    assert all(item["validation_state"] == "unreviewed" for item in candidates.records)


def test_research_prefix_must_be_at_start_and_manual_language(environment, git, commit):
    path, _, _, _, _ = environment
    (path / "Example.java").write_text("class Example {}", encoding="utf-8")
    git(path, "add", "Example.java")
    java_sha = commit(path, "refactor: manual")
    commit(path, " refactor: leading whitespace")
    commit(path, "test: contains refactor: later")
    source, candidates = gof_research.collect(Miner.from_git(path), languages=["java"])
    assert len(source.records) == 3 and java_sha in {
        row["sha"] for row in source.records
    }
    row = next(item for item in candidates.records if item["sha"] == java_sha)
    assert row["classification"] == "manual_review"
    decisions = gof_research.consolidate([row], [assessment(row, pattern="Adapter")])
    assert decisions[0]["confirmed_pattern"] == "Adapter"


def test_review_divergence_consensus_and_missing_evidence(study):
    _, _, row = study
    first = assessment(row)
    second = assessment(row, reviewer="reader-b", decision="rejected")
    assert (
        gof_research.consolidate([row], [first, second])[0]["validation_state"]
        == "divergent"
    )
    final = assessment(row, reviewer="panel", consensus=True)
    resolved = gof_research.consolidate([row], [first, second, final])[0]
    assert resolved["confirmed_pattern"] == "Observer" and len(resolved["reviews"]) == 3
    with pytest.raises(ValueError):
        gof_research.consolidate([row], [final])
    with pytest.raises(ValueError):
        gof_research.consolidate([row], [assessment(row, after_evidence=None)])
    with pytest.raises(ValueError):
        gof_research.consolidate(
            [row],
            [
                assessment(
                    row,
                    motivations=[
                        {
                            "kind": "explicit_documentation",
                            "justification": "No source provided.",
                        }
                    ],
                )
            ],
        )


def test_observations_keep_lacuna_censoring_and_removal_bounds(environment, study):
    _, _, row = study
    path, _, introduced, middle, final = environment
    (confirmed,) = gof_research.consolidate([row], [assessment(row)])
    missing = gof_research.follow(path, confirmed, end=final, observations={})
    summary = missing.records[0]
    assert missing.status is CollectionStatus.PARTIAL
    assert (
        summary["right_censored"] and summary["last_confirmed_presence"] == introduced
    )
    assert summary["first_confirmed_absence"] is None

    removed = gof_research.follow(
        path,
        confirmed,
        end=final,
        observations={
            final: {
                "state": "absent",
                "reviewer": "reader",
                "justification": "Compared",
                "evidence": "Check snapshots on final revision",
            },
        },
    )
    summary = removed.records[0]
    assert summary["absence_interval"] == (introduced, final)
    assert summary["absence_interval_seconds"] == (0, 61 * 86400)
    assert not summary["right_censored"]
    assert (
        removed.records[2]["sha"] == middle
        and removed.records[2]["state"] == "unavailable"
    )
    assert removed.records[2]["change_evidence"]["source_after"]
    with pytest.raises(ValueError):
        gof_research.follow(path, confirmed, end="HEAD", observations={})


def test_documentary_artifact_and_manual_motive(environment, study, tmp_path):
    path, _, sha, _, _ = environment
    _, candidates, row = study
    result = gof_research.documentary(demo.github(sha), row)
    criteria = result.manifest.source_metadata["criteria"]
    assert criteria["associated_pull_requests"] == (10,)
    assert criteria["start"].startswith("2025-01-01")
    assert any(
        item["record"].get("message") == row["message"] for item in result.records
    )
    assert gof_research.motivation_window("2024-03-31T01:00:00+00:00", months=1)[
        0
    ].startswith("2024-02-29")
    decisions = gof_research.consolidate(
        [row],
        [
            assessment(
                row,
                motivations=[
                    {
                        "kind": "explicit_documentation",
                        "source": "demo issue #9",
                        "excerpt": "Explicit request in fixture.",
                        "justification": "Reviewed excerpt",
                    }
                ],
            )
        ],
    )
    manifest = candidates.export_manifest(tmp_path / "manifest.json")
    counts = review_artifacts(
        tmp_path,
        decisions,
        collection_manifest=json.loads(manifest.read_text()),
        dataset="synthetic",
    )
    assert counts["rq1"] == counts["confirmed"] == counts["rq3-coding"] == 1
    before = (tmp_path / "reviews.json").read_bytes()
    with pytest.raises(FileExistsError):
        review_artifacts(
            tmp_path, decisions, collection_manifest={}, dataset="synthetic"
        )
    assert (tmp_path / "reviews.json").read_bytes() == before


def test_reproducible_offline_demos_and_stable_candidate_identifiers(git, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    assert demonstrate([str(first)]) == demonstrate([str(second)]) == 0

    def candidate_key(row):
        return row["candidate_id"], row["sha"], row["classification"]

    values = [
        [
            candidate_key(row)
            for row in json.loads((root / "gof_research/candidates.json").read_text())[
                "records"
            ]
        ]
        for root in (first, second)
    ]
    assert values[0] == values[1]
    assert len(values[0]) == 3
    assert not list(first.rglob(".mineflow-*"))


def test_scientific_phases_reopen_checkpoint_without_remining(environment, tmp_path):
    path, _, sha, _, _ = environment
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps([{"git": str(path), "repository": demo.REPOSITORY, "ref": sha}])
    )
    assert (
        main("gof_research", ["--config", str(config), "--output", str(tmp_path)]) == 0
    )
    files = tmp_path / "repository-001"
    candidates = files / "candidates.json"
    document = json.loads(candidates.read_text())
    row = next(
        record
        for record in document["records"]
        if record["classification"] == "candidate_introduction"
    )
    reviews = tmp_path / "input-reviews.json"
    reviews.write_text(json.dumps([assessment(row)]))
    assert (
        main(
            "gof_research",
            [
                "--phase",
                "review",
                "--candidates",
                str(candidates),
                "--reviews",
                str(reviews),
                "--output",
                str(files),
            ],
        )
        == 0
    )
    assert len(json.loads((files / "confirmed.json").read_text())["records"]) == 1


def test_two_positive_reviews_with_different_event_labels_stay_divergent(study):
    _, _, row = study
    left = assessment(row)
    right = assessment(row, reviewer="reader-b", event_category="other")
    (result,) = gof_research.consolidate([row], [left, right])
    assert result["validation_state"] == "divergent"
    assert not result["resolved_review"]


def test_checkpoint_republishes_non_utf8_paths_without_changing_their_bytes(
    environment, git, commit, tmp_path
):
    from applications.gof_research.artifacts import read_json

    path, _, _, _, _ = environment
    filename = "python-\udcff.py"
    (path / filename).write_text(demo.AFTER, encoding="utf-8")
    git(path, "add", "--", filename)
    sha = commit(path, "refactor: non-UTF8 path")
    _, candidates = gof_research.collect(
        Miner.from_git(path, ref=sha), paths=[filename]
    )
    (source,) = candidates.export(tmp_path / "candidates.json")
    document = read_json(source, mineflow=True)
    candidate = next(row for row in document["records"] if row["sha"] == sha)
    decisions = gof_research.consolidate([candidate], [assessment(candidate)])
    review_artifacts(
        tmp_path,
        decisions,
        collection_manifest=document["manifest"],
        dataset="synthetic",
    )
    destination = read_json(tmp_path / "confirmed.json", mineflow=True)
    assert (
        destination["records"][0]["new_path"].encode("utf-8", "surrogateescape")
        == b"python-\xff.py"
    )
    archived = destination["manifest"]["source_metadata"]["collection_manifest"]
    assert archived["source_metadata"]["criteria"]["paths"] == [filename]


def test_documentary_checkpoint_rejects_other_repository(study):
    _, _, row = study
    with pytest.raises(ValueError, match="repositório"):
        gof_research.documentary(transport([]), row)


def test_observations_report_codings_outside_the_tracked_trajectory(environment, study):
    path, base, _, _, end = environment
    _, _, row = study
    (confirmed,) = gof_research.consolidate([row], [assessment(row)])
    result = gof_research.follow(
        path,
        confirmed,
        end=end,
        observations={
            base: {
                "state": "absent",
                "reviewer": "reader",
                "justification": "Out of interval",
                "evidence": "Earlier commit",
            },
        },
    )
    assert result.manifest.source_metadata["criteria"][
        "unapplied_observation_shas"
    ] == (base,)
    assert result.records[0]["first_confirmed_absence"] is None
