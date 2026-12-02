import os
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from mineflow import CollectionRequest, CollectionStatus, ConfigurationError, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider, local_git

BEFORE = "source_before"
AFTER = "source_after"


def make_miner(path, *, ref="HEAD", provider=None, enricher=None, collector=None):
    miner = Miner(
        "fixture",
        provider or LocalGitProvider(path, ref=ref),
        collectors={"commits": collector or CommitCollector()},
    )
    enricher = enricher or CommitEnricher()
    miner.register_enricher("commits", enricher.names, enricher)
    return miner


def collect(miner, *include, sha=None, fields=None):
    filters = None if sha is None else {"op": "eq", "field": "sha", "value": sha}
    return miner.collect(CollectionRequest("commits", fields, filters, include))


def stage(repository, git, commit, message="fixture"):
    git(repository, "add", "-A")
    return commit(repository, message)


def repository_bytes(*roots):
    return {
        path: path.read_bytes()
        for root in roots
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def test_added_deleted_modified_renamed_and_mode_only_snapshots(
    repository, git, commit
):
    for name, text in {
        "old.py": "renomeado\n",
        "remove.py": "removido\n",
        "edit.py": "antes\n",
        "mode.py": "modo\n",
    }.items():
        (repository / name).write_text(text, encoding="utf-8")
    parent = stage(repository, git, commit)
    (repository / "old.py").rename(repository / "new.txt")
    (repository / "remove.py").unlink()
    (repository / "edit.py").write_text("depois — café\n", encoding="utf-8")
    (repository / "mode.py").chmod(0o755)
    (repository / "add.py").write_bytes(b"")
    tip = stage(repository, git, commit, "refactor: fixture")
    original = repository_bytes(repository)

    result = collect(make_miner(repository), "changed_files", BEFORE, AFTER, sha=tip)
    assert repository_bytes(repository) == original
    assert result.status is CollectionStatus.COMPLETE
    record = result.records[0]
    before = {row["old_path"] or row["new_path"]: row for row in record[BEFORE]}
    after = {row["old_path"] or row["new_path"]: row for row in record[AFTER]}
    assert before["add.py"]["state"] == "not_present"
    assert after["add.py"]["state"] == "available"
    assert after["add.py"]["content"] == ""
    assert after["add.py"]["size_bytes"] == 0
    assert before["remove.py"]["content"] == "removido\n"
    assert after["remove.py"]["state"] == "not_present"
    assert before["edit.py"]["content"] == "antes\n"
    assert after["edit.py"]["content"] == "depois — café\n"
    assert after["edit.py"]["size_bytes"] == len("depois — café\n".encode())
    assert before["old.py"]["path"] == "old.py"
    assert after["old.py"]["path"] == "new.txt"
    assert before["old.py"]["change_index"] == after["old.py"]["change_index"]
    assert before["old.py"]["blob"] == after["old.py"]["blob"]
    assert before["mode.py"]["content"] == after["mode.py"]["content"]
    assert before["mode.py"]["mode"] == "100644"
    assert after["mode.py"]["mode"] == "100755"
    for row in before.values():
        assert row["revision"] == parent
    for row in after.values():
        assert row["revision"] == tip
    for index, change in enumerate(record["changed_files"]):
        key = change["old_path"] or change["new_path"]
        assert before[key]["change_index"] == after[key]["change_index"] == index
    assert "café" not in repr(result.manifest)


@pytest.mark.parametrize(
    "side", [BEFORE, AFTER, "both_with_stats", "no_match", "fields_only"]
)
def test_queries_only_selected_sides_and_share_comparison(
    repository, git, commit, monkeypatch, side
):
    (repository / "edit").write_text("antes")
    parent = stage(repository, git, commit)
    (repository / "edit").write_text("depois")
    tip = stage(repository, git, commit)
    oids = {
        BEFORE: git(repository, "rev-parse", f"{parent}:edit").decode().strip(),
        AFTER: git(repository, "rev-parse", f"{tip}:edit").decode().strip(),
    }
    commands = []
    queried_oids = set()
    original = LocalGitProvider._git

    def track(self, args, **kwargs):
        if "diff-tree" in args or (
            args[0].startswith("--git-dir=") and "cat-file" in args
        ):
            commands.append(args)
            if args[-1] == "--batch-check":
                queried_oids.add(kwargs["data"].decode("ascii").strip())
            elif "cat-file" in args:
                queried_oids.add(args[-1])
        return original(self, args, **kwargs)

    monkeypatch.setattr(LocalGitProvider, "_git", track)
    miner = make_miner(repository)
    if side == "no_match":
        result = collect(miner, AFTER, sha="0" * len(tip))
        assert result.status is CollectionStatus.EMPTY
    elif side == "fields_only":
        result = collect(miner, sha=tip, fields=[BEFORE, AFTER])
        assert result.records == ({},)
    else:
        requested = (
            (BEFORE, AFTER, "changed_files") if side == "both_with_stats" else (side,)
        )
        result = collect(miner, *requested, sha=tip)
        assert result.status is CollectionStatus.COMPLETE
        diffs = [cmd for cmd in commands if "diff-tree" in cmd]
        assert len(diffs) == 1 and "--patch" not in diffs[0]
        assert ("--numstat" in diffs[0]) == (side == "both_with_stats")
        assert queried_oids == {oid for name, oid in oids.items() if name in requested}
        assert all(
            (name in result.records[0]) == (name in requested)
            for name in (BEFORE, AFTER)
        )
        return
    assert commands == []


def test_identical_blob_is_only_loaded_once(repository, git, commit, monkeypatch):
    (repository / "script").write_text("conteúdo igual")
    stage(repository, git, commit)
    (repository / "script").chmod(0o755)
    tip = stage(repository, git, commit)
    calls = []
    original = local_git._CommitComparison.blob

    def track(self, oid, size):
        calls.append(oid)
        return original(self, oid, size)

    monkeypatch.setattr(local_git._CommitComparison, "blob", track)
    result = collect(make_miner(repository), BEFORE, AFTER, sha=tip)
    assert result.status is CollectionStatus.COMPLETE
    assert len(calls) == 1


def test_suffix_selection_uses_both_rename_paths_and_is_case_sensitive(
    repository, git, commit
):
    (repository / "old.py").write_text("same\n")
    stage(repository, git, commit)
    (repository / "old.py").rename(repository / "new.txt")
    (repository / "excluded.PY").write_text("excluded\n")
    tip = stage(repository, git, commit)
    suffixes = [".py"]
    enricher = CommitEnricher(source_extensions=suffixes)
    suffixes.append(".PY")
    result = collect(make_miner(repository, enricher=enricher), BEFORE, AFTER, sha=tip)
    assert result.status is CollectionStatus.COMPLETE
    assert [row["path"] for row in result.records[0][BEFORE]] == ["old.py"]
    assert [row["path"] for row in result.records[0][AFTER]] == ["new.txt"]
    assert result.manifest.enrichment_attempts[0].metadata["extensions"] == (".py",)
    empty = collect(
        make_miner(repository, enricher=CommitEnricher(source_extensions=[".missing"])),
        AFTER,
        sha=tip,
    )
    assert empty.status is CollectionStatus.COMPLETE
    assert empty.records[0][AFTER] == ()
    assert empty.manifest.enrichment_attempts[0].metadata["selected_count"] == 0


@pytest.mark.parametrize("extensions", [".py", [""], ["../py"], ["py"], [1]])
def test_invalid_suffixes_fail_at_configuration(extensions):
    with pytest.raises(ConfigurationError):
        CommitEnricher(source_extensions=extensions)


def test_binary_encoding_symlink_gitlink_lfs_and_path_bytes(repository, git, commit):
    parent = commit(repository)
    (repository / "bin").write_bytes(b"valid utf8 but binary\x00")
    (repository / "invalid").write_bytes(b"prefix\xff")
    (repository / "link").symlink_to("target-outside")
    pointer = (
        "version https://git-lfs.github.com/spec/v1\noid sha256:"
        + "1" * 64
        + "\nsize 90\n"
    )
    (repository / "pointer").write_text(pointer)
    names = (b"special \t\n\xff", b"special \t\n\xfe")
    for name in names:
        (repository / os.fsdecode(name)).write_bytes(b"text")
    git(repository, "add", "-A")
    git(repository, "update-index", "--add", "--cacheinfo", f"160000,{parent},module")
    tip = commit(repository)
    result = collect(make_miner(repository), AFTER, sha=tip)
    assert result.status is CollectionStatus.PARTIAL
    rows = {row["path"]: row for row in result.records[0][AFTER]}
    assert rows["bin"]["state"] == "binary"
    assert rows["invalid"]["state"] == "unsupported_encoding"
    assert rows["link"]["kind"] == "symlink"
    assert rows["link"]["content"] == "target-outside"
    assert rows["module"]["state"] == "unsupported_type"
    assert rows["module"]["object_id"] == parent
    assert rows["module"]["blob"] is None
    assert rows["pointer"]["content"] == pointer
    assert all(os.fsdecode(name) in rows for name in names)
    assert result.manifest.completed_enrichments == 0
    assert result.manifest.partial_enrichments == 1
    assert result.manifest.unavailable_enrichments == 0
    attempt = result.manifest.enrichment_attempts[0]
    assert attempt.metadata["recovered_count"] == 4
    assert attempt.metadata["unavailable_count"] == 3
    assert "target-outside" not in repr(result.manifest)
    assert "git-lfs.github.com" not in repr(result.manifest)


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"max_blob_bytes": 4}, "blob_limit"),
        ({"max_snapshot_bytes": 5}, "commit_limit"),
        ({"max_snapshot_files": 1}, "snapshot_file_limit"),
    ],
)
def test_limits_are_explicit_and_skip_payload_reads(
    repository, git, commit, options, expected, monkeypatch
):
    (repository / "a").write_bytes(b"1234")
    (repository / "b").write_bytes(b"56789")
    tip = stage(repository, git, commit)
    calls = []
    original = local_git._CommitComparison.blob

    def track(self, oid, size):
        calls.append(size)
        return original(self, oid, size)

    monkeypatch.setattr(local_git._CommitComparison, "blob", track)
    result = collect(
        make_miner(repository, enricher=CommitEnricher(**options)), AFTER, sha=tip
    )
    assert result.status is CollectionStatus.PARTIAL
    assert calls == [4]
    first, second = result.records[0][AFTER]
    assert first["content"] == "1234"
    assert second["state"] == "limit_exceeded"
    assert second["content"] is None
    assert second["reason"] == expected
    assert (
        result.manifest.enrichment_attempts[0].metadata["files"][1]["reason"]
        == expected
    )
    assert result.manifest.enrichment_limits[AFTER][next(iter(options))] == next(
        iter(options.values())
    )


@pytest.mark.parametrize("partial_clone", [False, True])
def test_missing_blob_preserves_other_files_without_transport(
    repository, tmp_path, git, commit, partial_clone
):
    (repository / "missing").write_bytes(b"only in origin")
    (repository / "retained").write_bytes(b"preserved")
    tip = stage(repository, git, commit)
    blob = git(repository, "rev-parse", "HEAD:missing").decode().strip()
    if partial_clone:
        origin = tmp_path / "promisor"
        shutil.copytree(repository, origin)
        git(repository, "config", "extensions.partialClone", "origin")
        git(repository, "config", "remote.origin.promisor", "true")
        git(repository, "config", "remote.origin.url", origin.as_uri())
    missing = repository / ".git" / "objects" / blob[:2] / blob[2:]
    missing.unlink()
    baseline = repository_bytes(repository)

    result = collect(make_miner(repository), "changed_files", AFTER, sha=tip)
    assert result.status is CollectionStatus.PARTIAL
    record = result.records[0]
    assert "changed_files" not in record
    rows = {row["path"]: row for row in record[AFTER]}
    assert rows["retained"]["content"] == "preserved"
    assert rows["missing"]["state"] == "unavailable"
    assert rows["missing"]["reason"] == "object_missing"
    assert rows["missing"]["blob"] == blob
    assert (
        result.manifest.partial_enrichments
        == result.manifest.unavailable_enrichments
        == 1
    )
    assert not missing.exists()
    assert repository_bytes(repository) == baseline


def test_root_merge_shallow_and_pinned_branch(repository, tmp_path, git, commit):
    (repository / "main").write_bytes(b"root")
    root = stage(repository, git, commit)
    rooted = collect(make_miner(repository), BEFORE, AFTER, sha=root)
    assert rooted.status is CollectionStatus.COMPLETE
    assert rooted.records[0][BEFORE][0]["revision"] is None
    assert rooted.records[0][BEFORE][0]["state"] == "not_present"
    assert rooted.records[0][AFTER][0]["content"] == "root"
    git(repository, "switch", "-qc", "side")
    (repository / "main").write_bytes(b"side")
    stage(repository, git, commit)
    git(repository, "switch", "-q", "main")
    (repository / "other").write_bytes(b"first-parent only")
    first = stage(repository, git, commit)
    git(repository, "merge", "-q", "--no-ff", "-m", "Merge fixture", "side")
    tip = git(repository, "rev-parse", "HEAD").decode().strip()
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth=1", repository.as_uri(), str(shallow))

    class MovingBranch(CommitCollector):
        def collect(self, context, provider, /):
            (repository / "main").write_bytes(b"later")
            stage(repository, git, commit)
            (repository / "main").write_bytes(b"dirty")
            return super().collect(context, provider)

    merged = collect(
        make_miner(repository, ref="main", collector=MovingBranch()),
        BEFORE,
        AFTER,
        sha=tip,
    )
    assert merged.status is CollectionStatus.COMPLETE
    assert merged.manifest.revision == tip
    assert merged.records[0][BEFORE][0]["content"] == "root"
    assert merged.records[0][BEFORE][0]["revision"] == first
    assert merged.records[0][AFTER][0]["content"] == "side"
    assert merged.manifest.enrichment_attempts[0].policy == "first_parent"
    limited = collect(make_miner(shallow), BEFORE, AFTER)
    assert limited.status is CollectionStatus.PARTIAL
    assert all(name not in limited.records[0] for name in (BEFORE, AFTER))
    assert all(
        entry.base == first and entry.unavailable == "shallow_base_unavailable"
        for entry in limited.manifest.enrichment_attempts
    )


@pytest.mark.parametrize("kind", ["bare", "worktree", "alternate", "sha256"])
def test_repository_variants(repository, tmp_path, git, commit, kind):
    target = tmp_path / kind
    if kind == "sha256":
        target.mkdir()
        git(target, "init", "-q", "-b", "main", "--object-format=sha256", "--template=")
        repository = target
    (repository / "tracked").write_text("text")
    sha = stage(repository, git, commit)
    if kind == "bare":
        git(tmp_path, "clone", "-q", "--bare", str(repository), str(target))
    elif kind == "worktree":
        git(repository, "worktree", "add", "-q", "-b", "linked", str(target))
    elif kind == "alternate":
        git(tmp_path, "clone", "-q", "--shared", str(repository), str(target))
    before = repository_bytes(repository, target)
    result = collect(make_miner(target), AFTER, sha=sha)
    assert result.status is CollectionStatus.COMPLETE
    assert result.records[0][AFTER][0]["content"] == "text"
    assert len(result.records[0][AFTER][0]["blob"]) == len(sha)
    assert repository_bytes(repository, target) == before


@pytest.mark.parametrize("interrupted", [False, True])
def test_blob_timeout_or_interrupt_reaps_process_and_removes_git_view(
    repository, git, commit, monkeypatch, interrupted
):
    (repository / "file").write_bytes(b"text")
    sha = stage(repository, git, commit)
    real_popen = subprocess.Popen
    real_read = local_git._bounded_output
    children = []
    directories = []

    def launch(args, *positional, **kwargs):
        if (
            "cat-file" in args
            and "blob" in args
            and any(arg.startswith("--git-dir=") for arg in args)
        ):
            directories.append(
                Path(
                    next(
                        arg.partition("=")[2]
                        for arg in args
                        if arg.startswith("--git-dir=")
                    )
                )
            )
            child = real_popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                *positional,
                **kwargs,
            )
            children.append(child)
            return child
        return real_popen(args, *positional, **kwargs)

    def read(process, *args):
        if interrupted and process in children:
            raise KeyboardInterrupt
        return real_read(process, *args)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(local_git, "_bounded_output", read)
    miner = make_miner(repository, enricher=CommitEnricher(timeout=0.3))
    if interrupted:
        with pytest.raises(KeyboardInterrupt):
            collect(miner, AFTER, sha=sha)
    else:
        result = collect(miner, AFTER, sha=sha)
        assert result.status is CollectionStatus.PARTIAL
        assert result.records[0][AFTER][0]["reason"] == "GitTimeoutError"
    assert len(children) == 1 and children[0].returncode is not None
    assert not directories[0].exists()


def test_source_never_runs_configured_external_tools_or_reads_dirty_worktree(
    repository, tmp_path, git, commit
):
    (repository / ".gitattributes").write_text("*.txt diff=external filter=external\n")
    (repository / "file.txt").write_text("historical")
    sha = stage(repository, git, commit)
    (repository / "file.txt").write_text("uncommitted")
    marker = tmp_path / "tool-ran"
    executable = tmp_path / "external"
    executable.write_text(f"#!/bin/sh\nprintf ran > '{marker}'\n")
    executable.chmod(0o755)
    for key in (
        "diff.external.command",
        "diff.external.textconv",
        "filter.external.smudge",
        "core.fsmonitor",
    ):
        git(repository, "config", key, str(executable))
    original = repository_bytes(repository)
    result = collect(make_miner(repository), AFTER, sha=sha)
    assert result.status is CollectionStatus.COMPLETE
    rows = {row["path"]: row for row in result.records[0][AFTER]}
    assert rows["file.txt"]["content"] == "historical"
    assert not marker.exists()
    assert repository_bytes(repository) == original


def test_stdout_budget_is_checked_before_blob_payload_read(
    repository, git, commit, monkeypatch
):
    (repository / "large").write_bytes(b"a" * 512)
    tip = stage(repository, git, commit)

    def forbidden(*args):
        pytest.fail("A blob exceeding the stdout budget was read.")

    monkeypatch.setattr(local_git._CommitComparison, "blob", forbidden)
    result = collect(
        make_miner(repository, enricher=CommitEnricher(max_output_bytes=256)),
        AFTER,
        sha=tip,
    )
    assert result.status is CollectionStatus.PARTIAL
    row = result.records[0][AFTER][0]
    assert (row["state"], row["reason"], row["size_bytes"]) == (
        "limit_exceeded",
        "output_limit",
        512,
    )


def test_object_type_is_checked_before_blob_payload_read(
    repository, git, commit, monkeypatch
):
    (repository / "entry").write_bytes(b"text")
    tip = stage(repository, git, commit)

    def forbidden(*args):
        pytest.fail("A tree was treated as a blob.")

    monkeypatch.setattr(
        local_git._CommitComparison, "object_info", lambda *args: ("tree", 12)
    )
    monkeypatch.setattr(local_git._CommitComparison, "blob", forbidden)
    result = collect(make_miner(repository), AFTER, sha=tip)
    assert result.status is CollectionStatus.PARTIAL
    row = result.records[0][AFTER][0]
    assert (row["state"], row["reason"], row["size_bytes"]) == (
        "unsupported_type",
        "not_a_blob",
        12,
    )


def test_partial_snapshots_preserve_other_enrichments(repository, git, commit):
    (repository / "entry").write_text("old")
    stage(repository, git, commit)
    (repository / "entry").write_text("more than the blob limit")
    tip = stage(repository, git, commit)
    result = collect(
        make_miner(repository, enricher=CommitEnricher(max_blob_bytes=8)),
        "diff",
        "changed_files",
        BEFORE,
        AFTER,
        sha=tip,
    )
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0][BEFORE][0]["content"] == "old"
    assert result.records[0][AFTER][0]["reason"] == "blob_limit"
    assert "+more than the blob limit" in result.records[0]["diff"]
    assert result.records[0]["changed_files"][0]["new_path"] == "entry"
    assert result.manifest.record_count == result.manifest.accepted_count == 1
    assert result.manifest.enriched_count == 0
    assert result.manifest.completed_enrichments == 3
    assert result.manifest.partial_enrichments == 1


@pytest.mark.parametrize("same_blob", [False, True])
def test_shared_commit_budget_is_independent_of_include_order(
    repository, git, commit, monkeypatch, same_blob
):
    (repository / "file").write_bytes(b"old!")
    stage(repository, git, commit)
    if same_blob:
        (repository / "file").chmod(0o755)
    else:
        (repository / "file").write_bytes(b"new!")
    tip = stage(repository, git, commit)
    calls = []
    original = local_git._CommitComparison.blob

    def track(self, oid, size):
        calls.append((oid, size))
        return original(self, oid, size)

    monkeypatch.setattr(local_git._CommitComparison, "blob", track)
    miner = make_miner(repository, enricher=CommitEnricher(max_snapshot_bytes=4))
    forward = collect(miner, BEFORE, AFTER, sha=tip)
    reverse = collect(miner, AFTER, BEFORE, sha=tip)
    assert forward.records == reverse.records
    assert forward.status is reverse.status is CollectionStatus.PARTIAL
    assert reverse.records[0][BEFORE][0]["content"] == "old!"
    assert reverse.records[0][AFTER][0]["reason"] == "commit_limit"
    assert [item.name for item in reverse.manifest.enrichment_attempts] == [
        AFTER,
        BEFORE,
    ]
    assert len(calls) == 2 and calls[0] == calls[1]


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_wrong_blob_bytes_of_same_size_are_rejected(
    tmp_path, git, commit, object_format
):
    git(
        tmp_path,
        "init",
        "-q",
        "-b",
        "main",
        f"--object-format={object_format}",
        "--template=",
    )
    (tmp_path / "corrupted").write_bytes(b"first")
    (tmp_path / "regular").write_bytes(b"valid")
    tip = stage(tmp_path, git, commit)
    oid = git(tmp_path, "rev-parse", "HEAD:corrupted").decode().strip()
    path = tmp_path / ".git" / "objects" / oid[:2] / oid[2:]
    path.unlink()
    path.write_bytes(zlib.compress(b"blob 5\0other"))
    result = collect(make_miner(tmp_path), AFTER, sha=tip)
    assert result.status is CollectionStatus.PARTIAL
    rows = {row["path"]: row for row in result.records[0][AFTER]}
    assert rows["corrupted"]["blob"] == oid
    assert rows["corrupted"]["state"] == "unavailable"
    assert rows["corrupted"]["reason"] == "GitObjectError"
    assert rows["corrupted"]["size_bytes"] == 5
    assert rows["corrupted"]["content"] is None
    assert rows["regular"]["content"] == "valid"


@pytest.mark.parametrize("bytes_returned", [b"short", b"longer than declared"])
def test_wrong_blob_byte_count_is_an_operational_error(
    repository, git, commit, monkeypatch, bytes_returned
):
    (repository / "file").write_bytes(b"original")
    tip = stage(repository, git, commit)
    original = LocalGitProvider._git

    def malformed(self, args, **kwargs):
        if "cat-file" in args and "blob" in args:
            if len(bytes_returned) > kwargs["max_output"]:
                raise local_git.GitOutputLimitError(
                    "fixture exceeding the declared size"
                )
            return bytes_returned
        return original(self, args, **kwargs)

    monkeypatch.setattr(LocalGitProvider, "_git", malformed)
    result = collect(make_miner(repository), AFTER, sha=tip)
    row = result.records[0][AFTER][0]
    assert result.status is CollectionStatus.PARTIAL
    assert (row["state"], row["reason"], row["content"]) == (
        "unavailable",
        "GitObjectError",
        None,
    )
