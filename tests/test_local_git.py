import shutil
import subprocess
import sys

import pytest

from mineflow import CollectionStatus, Miner
from mineflow.collectors import CommitCollector
from mineflow.providers import LocalGitProvider


def collect(path, **options):
    provider = LocalGitProvider(path, **options)
    return Miner(
        "synthetic", provider, collectors={"commits": CommitCollector()}
    ).collect("commits")


def test_resolves_head_branch_tag_and_hash(repository, git, commit):
    first = commit(repository)
    git(repository, "branch", "old", first)
    git(repository, "tag", "-am", "Synthetic tag", "v0")
    tip = commit(repository, "Second")
    for ref, expected in (
        ("HEAD", tip),
        ("main", tip),
        ("refs/heads/old", first),
        ("v0", first),
        (first, first),
        (first[:12], first),
    ):
        assert LocalGitProvider(repository, ref=ref).resolve("synthetic") == expected


def test_relative_path_is_stable_and_spaces_are_supported(
    repository, tmp_path, commit, monkeypatch
):
    sha = commit(repository)
    monkeypatch.chdir(tmp_path)
    provider = LocalGitProvider(repository.name)
    monkeypatch.chdir(repository)
    assert provider.resolve("synthetic") == sha


@pytest.mark.parametrize("kind", ["plain", "missing", "file", "subdirectory"])
def test_invalid_repository_paths(kind, repository, tmp_path):
    path = tmp_path / kind
    if kind == "plain":
        path.mkdir()
    if kind == "file":
        path.touch()
    if kind == "subdirectory":
        path = repository / kind
        path.mkdir()
    result = collect(path)
    assert result.status is CollectionStatus.FAILED
    assert result.records == ()
    assert result.manifest.failure.stage == "resolve"
    assert result.manifest.failure.error_type == "GitRepositoryError"
    assert str(path) not in repr(result.manifest)


@pytest.mark.parametrize("ref", ["missing", "--help", "--all", "HEAD\0", ""])
def test_invalid_references_are_operational_failures(repository, commit, ref):
    commit(repository)
    result = collect(repository, ref=ref)
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.revision is None
    assert result.manifest.failure.error_type == "GitRevisionError"


def test_empty_repository_and_invalid_explicit_ref(repository):
    result = collect(repository)
    assert result.status is CollectionStatus.EMPTY
    assert result.manifest.revision is None
    assert result.manifest.limitations == ("revision_unavailable",)
    assert result.manifest.record_count == 0
    assert result.manifest.failure is None
    assert collect(repository, ref="main").status is CollectionStatus.FAILED


def test_missing_git_executable(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    result = collect(tmp_path)
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.failure.error_type == "GitUnavailableError"


@pytest.mark.parametrize("interrupted", [False, True])
def test_git_child_is_reaped_on_timeout_or_interrupt(
    repository, monkeypatch, interrupted
):
    real_popen = subprocess.Popen
    children = []

    class SleepingProcess(real_popen):
        def __init__(self, args, **kwargs):
            assert isinstance(args, list)
            assert not kwargs.get("shell", False)
            super().__init__(
                [sys.executable, "-c", "import time; time.sleep(30)"], **kwargs
            )
            children.append(self)

        def communicate(self, input=None, timeout=None):
            assert timeout == 0.25
            if interrupted:
                raise KeyboardInterrupt
            return super().communicate(input, timeout=timeout)

    monkeypatch.setattr(subprocess, "Popen", SleepingProcess)
    if interrupted:
        with pytest.raises(KeyboardInterrupt):
            collect(repository, timeout=0.25)
    else:
        result = collect(repository, timeout=0.25)
        assert result.status is CollectionStatus.FAILED
        assert result.manifest.failure.error_type == "GitTimeoutError"
        assert str(repository) not in repr(result.manifest)
    assert len(children) == 1
    assert children[0].returncode is not None


def test_git_environment_cannot_redirect_repository(
    repository, tmp_path, git, commit, monkeypatch
):
    sha = commit(repository)
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "--quiet", "--initial-branch=main", "--template=")
    commit(other, "Other")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(other / ".git" / "objects"))
    result = collect(repository)
    assert result.manifest.revision == sha
    assert result.records[0]["sha"] == sha


def test_bare_repository(repository, tmp_path, git, commit):
    sha = commit(repository)
    bare = tmp_path / "bare"
    git(tmp_path, "clone", "--quiet", "--bare", str(repository), str(bare))
    result = collect(bare)
    assert result.status is CollectionStatus.COMPLETE
    assert result.manifest.revision == sha


def test_linked_worktree(repository, tmp_path, git, commit):
    original = commit(repository)
    worktree = tmp_path / "linked"
    git(repository, "worktree", "add", "--quiet", "-b", "linked", str(worktree))
    linked = commit(worktree, "Linked worktree commit")
    assert collect(repository).manifest.revision == original
    result = collect(worktree)
    assert result.manifest.revision == linked
    assert [record["sha"] for record in result.records] == [linked, original]


def test_shallow_history_retains_declared_parent(repository, tmp_path, git, commit):
    parent = commit(repository)
    tip = commit(repository, "Shallow boundary")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "--quiet", "--depth=1", repository.as_uri(), str(shallow))
    result = collect(shallow)
    assert result.status is CollectionStatus.COMPLETE
    assert result.manifest.limitations == ("shallow_history",)
    assert result.manifest.revision == tip
    assert result.manifest.record_count == 1
    assert result.records[0]["parents"] == (parent,)


def test_sha256_repository(tmp_path, git, commit):
    git(tmp_path, "init", "--quiet", "--initial-branch=main", "--object-format=sha256")
    sha = commit(tmp_path)
    result = collect(tmp_path, ref=sha)
    assert result.status is CollectionStatus.COMPLETE
    assert len(sha) == 64
    assert result.manifest.revision == result.records[0]["sha"] == sha


def test_repository_is_unchanged(repository, commit):
    commit(repository)
    (repository / "untracked.txt").write_text("preserve me")

    def snapshot():
        return {
            path.relative_to(repository): path.read_bytes()
            for path in repository.rglob("*")
            if path.is_file()
        }

    before = snapshot()
    assert collect(repository).status is CollectionStatus.COMPLETE
    assert snapshot() == before


def test_tag_pointing_to_non_commit_fails(repository, git, commit):
    commit(repository)
    blob = (
        git(repository, "hash-object", "-w", "--stdin", data=b"fixture")
        .decode()
        .strip()
    )
    git(repository, "tag", "blob-tag", blob)
    result = collect(repository, ref="blob-tag")
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.failure.error_type == "GitRevisionError"


def test_replacement_objects_do_not_change_pinned_history(repository, git, commit):
    parent = commit(repository)
    tip = commit(repository, "Original tip")
    git(repository, "replace", tip, parent)
    result = collect(repository)
    assert result.manifest.revision == tip
    assert [record["sha"] for record in result.records] == [tip, parent]
    assert result.records[0]["subject"] == "Original tip"


@pytest.mark.parametrize("detached", [False, True])
def test_broken_head_ref_is_distinguished_from_unborn_or_missing(repository, detached):
    if detached:
        (repository / ".git" / "HEAD").write_text("1" * 40 + "\n")
    else:
        (repository / ".git" / "refs" / "heads" / "main").write_text("broken\n")
    failed_head = collect(repository)
    missing_branch = collect(repository, ref="missing")
    assert failed_head.status is missing_branch.status is CollectionStatus.FAILED
    assert failed_head.manifest.failure.error_type == "GitRepositoryError"
    assert missing_branch.manifest.failure.error_type == "GitRevisionError"


def test_missing_promisor_object_is_not_fetched(
    repository, tmp_path, git, commit, monkeypatch
):
    parent = commit(repository)
    tip = commit(repository, "Local tip")
    remote = tmp_path / "promisor"
    shutil.copytree(repository, remote)
    object_path = repository / ".git" / "objects" / parent[:2] / parent[2:]
    object_path.unlink()
    git(repository, "config", "extensions.partialClone", "origin")
    git(repository, "config", "remote.origin.promisor", "true")
    git(repository, "config", "remote.origin.url", remote.as_uri())
    monkeypatch.setenv("GIT_NO_LAZY_FETCH", "0")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")

    result = collect(repository)
    assert result.status is CollectionStatus.FAILED
    assert result.manifest.revision == tip
    assert result.manifest.failure.error_type == "GitHistoryError"
    assert not object_path.exists()
    assert list((repository / ".git" / "objects" / "pack").iterdir()) == []
    assert str(remote) not in repr(result.manifest)


@pytest.mark.parametrize("bad_size", [False, True])
def test_invalid_batch_frame_keeps_accepted_records(
    repository, commit, monkeypatch, bad_size
):
    parent = commit(repository)
    tip = commit(repository, "Valid child")
    git_command = LocalGitProvider._git

    def corrupt_batch(self, args, **kwargs):
        stdout = git_command(self, args, **kwargs)
        if args[0] == "cat-file":
            if bad_size:
                header = parent.encode("ascii") + b" commit "
                start = stdout.index(header)
                return stdout[:start] + header + b"9" * 5000 + b"\n"
            return stdout[:-1]
        return stdout

    monkeypatch.setattr(LocalGitProvider, "_git", corrupt_batch)
    result = collect(repository)
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.failure.error_type == "GitHistoryError"
    assert result.manifest.record_count == 1
    assert [record["sha"] for record in result.records] == [tip]
