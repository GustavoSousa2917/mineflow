import pytest

from mineflow import CollectionRequest, CollectionStatus, Miner
from mineflow.collectors import CommitCollector
from mineflow.providers import LocalGitProvider


def make_miner(repository, collector=None, *, ref="HEAD"):
    return Miner(
        "synthetic",
        LocalGitProvider(repository, ref=ref),
        collectors={"commits": CommitCollector() if collector is None else collector},
    )


def test_commit_metadata_message_identity_and_offsets(repository, commit):
    root = commit(repository)
    message = "Revisão α\ncontinuação\n\nCorpo com café 🎉 e separadores \x1e\x1f.\n\n"
    tip = commit(repository, message)
    result = make_miner(repository).collect("commits")
    assert result.status is CollectionStatus.COMPLETE
    assert result.manifest.repository == "synthetic"
    assert result.manifest.provider == "local-git"
    assert result.manifest.revision == tip
    assert result.manifest.record_count == len(result.records) == 2
    assert result.records[0] == {
        "sha": tip,
        "message": message,
        "subject": "Revisão α continuação",
        "author_name": "Ana Exemplo",
        "author_email": "ana@example.test",
        "authored_at": "2024-02-03T12:00:00+05:30",
        "committer_name": "Rui Exemplo",
        "committer_email": "rui@example.test",
        "committed_at": "2024-02-04T08:15:00-03:30",
        "parents": (root,),
        "is_merge": False,
    }
    assert result.records[1]["sha"] == root
    assert result.records[1]["parents"] == ()
    assert result.records[1]["is_merge"] is False


def test_project_fields_and_exclude_unreachable_commit(repository, git, commit):
    root = commit(repository)
    git(repository, "switch", "--quiet", "-c", "other")
    unreachable = commit(repository, "Other branch")
    git(repository, "switch", "--quiet", "main")
    tip = commit(repository, "Main only")
    result = make_miner(repository).collect(
        CollectionRequest("commits", ["sha", "subject"])
    )
    assert result.records == (
        {"sha": tip, "subject": "Main only"},
        {"sha": root, "subject": "Initial commit"},
    )
    assert all(record["sha"] != unreachable for record in result.records)
    assert result.manifest.record_count == 2


def test_merge_is_preserved_in_topological_order(repository, git, commit):
    root = commit(repository)
    git(repository, "switch", "--quiet", "-c", "side")
    side = commit(repository, "Side")
    git(repository, "switch", "--quiet", "main")
    main = commit(repository, "Main")
    git(repository, "merge", "--quiet", "--no-ff", "-m", "Merge side", "side")
    merge = git(repository, "rev-parse", "HEAD").decode("ascii").strip()

    result = make_miner(repository).collect("commits")
    records = result.records
    assert records[0]["sha"] == merge
    assert records[0]["is_merge"] is True
    assert records[0]["parents"] == (main, side)
    assert {record["sha"] for record in records[1:-1]} == {main, side}
    assert records[-1]["sha"] == root


def test_branch_moving_after_resolution_does_not_change_history(repository, commit):
    original = commit(repository)

    class MovingBranchCollector(CommitCollector):
        def collect(self, context, provider):
            assert context.revision == original
            assert commit(repository, "Advance main after resolution") != original
            return super().collect(context, provider)

    result = make_miner(repository, MovingBranchCollector(), ref="main").collect(
        "commits"
    )
    assert result.manifest.revision == original
    assert [record["sha"] for record in result.records] == [original]


def test_declared_legacy_encoding_is_decoded(repository, git):
    git(
        repository,
        "-c",
        "i18n.commitEncoding=ISO-8859-1",
        "commit",
        "--quiet",
        "--allow-empty",
        "--file=-",
        data=b"Caf\xe9\n",
    )
    result = make_miner(repository).collect("commits")
    assert result.status is CollectionStatus.COMPLETE
    assert result.records[0]["subject"] == "Café"


@pytest.mark.parametrize("valid_tip", [False, True])
def test_invalid_commit_encoding_is_an_operational_failure(
    repository, git, commit, valid_tip
):
    sha = commit(repository)
    raw = git(repository, "cat-file", "commit", sha)
    bad_object = raw.partition(b"\n\n")[0] + b"\n\nInvalid UTF-8 \xff\n"
    bad_sha = (
        git(repository, "hash-object", "-t", "commit", "-w", "--stdin", data=bad_object)
        .decode("ascii")
        .strip()
    )
    git(repository, "update-ref", "refs/heads/main", bad_sha)
    tip = commit(repository, "Valid child") if valid_tip else bad_sha
    result = make_miner(repository).collect("commits")
    assert result.status is (
        CollectionStatus.PARTIAL if valid_tip else CollectionStatus.FAILED
    )
    assert result.manifest.revision == tip
    assert result.manifest.failure.stage == "collect"
    assert result.manifest.failure.error_type == "CommitDataError"
    assert [record["sha"] for record in result.records] == ([tip] if valid_tip else [])
    assert result.manifest.record_count == len(result.records)


@pytest.mark.parametrize("duplicate_author", [False, True])
def test_commit_metadata_preserves_negative_zero_or_rejects_duplicates(
    repository, git, commit, duplicate_author
):
    sha = commit(repository)
    raw = git(repository, "cat-file", "commit", sha)
    headers, separator, body = raw.partition(b"\n\n")
    lines = headers.split(b"\n")
    for index, line in enumerate(lines):
        if line.startswith(b"author "):
            lines[index] = line.rsplit(b" ", 1)[0] + b" -0000"
            if duplicate_author:
                lines.insert(index, line)
            break
    oid = (
        git(
            repository,
            "hash-object",
            "--literally",
            "-t",
            "commit",
            "-w",
            "--stdin",
            data=b"\n".join(lines) + separator + body,
        )
        .decode("ascii")
        .strip()
    )
    git(repository, "update-ref", "refs/heads/main", oid)

    result = make_miner(repository).collect("commits")
    if duplicate_author:
        assert result.status is CollectionStatus.FAILED
        assert result.manifest.failure.error_type == "CommitDataError"
    else:
        assert result.status is CollectionStatus.COMPLETE
        assert result.records[0]["authored_at"] == "2024-02-03T06:30:00-00:00"
