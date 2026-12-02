import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from mineflow import CollectionRequest, CollectionStatus, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.enrichers.commits import _changes, _DiffDataError
from mineflow.providers import LocalGitProvider, local_git


def make_miner(path, *, ref="HEAD", provider=None, enricher=None, collector=None):
    miner = Miner(
        "fixture",
        provider if provider is not None else LocalGitProvider(path, ref=ref),
        collectors={
            "commits": collector if collector is not None else CommitCollector()
        },
    )
    enricher = enricher if enricher is not None else CommitEnricher()
    miner.register_enricher("commits", enricher.names, enricher)
    return miner


def collect(miner, *include, sha=None, fields=None):
    filters = None if sha is None else {"op": "eq", "field": "sha", "value": sha}
    return miner.collect(CollectionRequest("commits", fields, filters, include))


def test_root_and_empty_commit_have_explicit_distinct_bases(repository, git, commit):
    (repository / "café.txt").write_text("primeira linha — café\n", encoding="utf-8")
    git(repository, "add", ".")
    root = commit(repository, "Raiz: café")
    tip = commit(repository, "Sem alterações")
    result = collect(make_miner(repository), "diff", "changed_files")
    assert result.status is CollectionStatus.COMPLETE
    assert result.manifest.revision == tip
    assert result.records[0]["diff"] == ""
    assert result.records[0]["changed_files"] == ()
    assert "+primeira linha — café" in result.records[1]["diff"]
    assert result.records[1]["changed_files"] == (
        {
            "old_path": None,
            "new_path": "café.txt",
            "change_type": "added",
            "similarity": None,
            "old_mode": None,
            "new_mode": "100644",
            "additions": 1,
            "deletions": 0,
            "is_binary": False,
        },
    )
    assert [
        (item.policy, item.base, item.reference)
        for item in result.manifest.enrichment_attempts
    ] == [
        ("parent", root, tip),
        ("parent", root, tip),
        ("empty_tree", None, root),
        ("empty_tree", None, root),
    ]
    assert result.manifest.enriched_count == 2
    assert "primeira linha" not in repr(result.manifest)


def test_changed_files_distinguish_rename_binary_mode_type_and_special_paths(
    repository, git, commit
):
    initial = {
        "delete.txt": b"delete\n",
        "move.txt": b"keep\n",
        "mode.sh": b"echo unchanged\n",
        "edit.txt": b"before\n",
        "type": b"regular\n",
    }
    for name, content in initial.items():
        (repository / name).write_bytes(content)
    git(repository, "add", ".")
    parent = commit(repository)
    (repository / "delete.txt").unlink()
    special = "renamed \t\n☕.txt"
    (repository / "move.txt").rename(repository / special)
    (repository / "mode.sh").chmod(0o755)
    (repository / "edit.txt").write_bytes(b"after\nextra\n")
    (repository / "data.bin").write_bytes(b"\x00\x01 secret binary")
    (repository / "type").unlink()
    (repository / "type").symlink_to("edit.txt")
    git(repository, "add", "-A")
    git(repository, "update-index", "--add", "--cacheinfo", f"160000,{parent},module")
    sha = commit(repository, "Altera arquivos")
    result = collect(make_miner(repository), "diff", "changed_files", sha=sha)
    assert result.status is CollectionStatus.COMPLETE
    assert "secret binary" not in result.records[0]["diff"]
    assert "Binary files" in result.records[0]["diff"]
    changes = {
        item["new_path"] or item["old_path"]: item
        for item in result.records[0]["changed_files"]
    }
    assert changes["delete.txt"]["change_type"] == "deleted"
    assert changes["delete.txt"]["new_path"] is None
    assert changes["delete.txt"]["deletions"] == 1
    assert changes[special]["change_type"] == "renamed"
    assert changes[special]["old_path"] == "move.txt"
    assert changes[special]["similarity"] == 100
    assert changes["mode.sh"]["change_type"] == "mode_changed"
    assert (changes["mode.sh"]["old_mode"], changes["mode.sh"]["new_mode"]) == (
        "100644",
        "100755",
    )
    assert (changes["mode.sh"]["additions"], changes["mode.sh"]["deletions"]) == (0, 0)
    assert changes["edit.txt"]["change_type"] == "modified"
    assert (changes["edit.txt"]["additions"], changes["edit.txt"]["deletions"]) == (
        2,
        1,
    )
    assert (
        changes["data.bin"]["is_binary"],
        changes["data.bin"]["additions"],
        changes["data.bin"]["deletions"],
    ) == (True, None, None)
    assert changes["type"]["change_type"] == "type_changed"
    assert changes["type"]["new_mode"] == "120000"
    assert changes["module"]["new_mode"] == "160000"
    assert changes["module"]["is_binary"] is changes["module"]["additions"] is None


def test_merge_compares_with_first_parent(repository, git, commit):
    commit(repository)
    git(repository, "switch", "-qc", "side")
    (repository / "side.txt").write_text("side\n")
    git(repository, "add", ".")
    commit(repository, "Side")
    git(repository, "switch", "-q", "main")
    (repository / "main.txt").write_text("main\n")
    git(repository, "add", ".")
    first = commit(repository, "Main")
    git(repository, "merge", "-q", "--no-ff", "-m", "Merge", "side")
    sha = git(repository, "rev-parse", "HEAD").decode().strip()
    result = collect(make_miner(repository), "diff", "changed_files", sha=sha)
    assert result.status is CollectionStatus.COMPLETE
    assert "+side" in result.records[0]["diff"]
    assert "main.txt" not in result.records[0]["diff"]
    assert [item["new_path"] for item in result.records[0]["changed_files"]] == [
        "side.txt"
    ]
    assert all(
        (item.policy, item.base) == ("first_parent", first)
        for item in result.manifest.enrichment_attempts
    )


def test_git_operations_only_for_requested_fields_on_accepted_records(
    repository, git, commit
):
    commit(repository, "feat: ignored")
    (repository / "match.txt").write_text("match\n")
    git(repository, "add", ".")
    selected = commit(repository, "refactor: selected")
    commit(repository, "fix: ignored")

    class TrackingProvider(LocalGitProvider):
        calls = []

        def _comparison_output(
            self, git_dir, object_directory, oid, base, patch, max_output, timeout
        ):
            self.calls.append((oid, patch))
            return super()._comparison_output(
                git_dir, object_directory, oid, base, patch, max_output, timeout
            )

    provider = TrackingProvider(repository)
    miner = make_miner(repository, provider=provider)
    result = miner.collect(
        CollectionRequest(
            "commits",
            fields=["sha", "diff", "changed_files"],
            filters={"op": "startswith", "field": "subject", "value": "refactor:"},
            include=["changed_files"],
        )
    )
    assert provider.calls == [(selected, False)]
    assert result.manifest.examined_count == 3
    assert result.manifest.enriched_count == 1
    assert "diff" not in result.records[0]
    assert result.records[0]["changed_files"][0]["new_path"] == "match.txt"
    collect(miner, fields=["diff"])
    assert provider.calls == [(selected, False)]
    both = collect(miner, "diff", "changed_files", sha=selected, fields=["sha"])
    assert both.records == ({"sha": selected},)
    assert both.manifest.completed_enrichments == 2
    assert provider.calls == [(selected, False), (selected, True), (selected, False)]


def test_shallow_base_is_unavailable_and_never_fetched(
    repository, tmp_path, git, commit
):
    parent = commit(repository)
    tip = commit(repository, "Shallow tip")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth=1", repository.as_uri(), str(shallow))
    git(shallow, "config", "extensions.partialClone", "origin")
    git(shallow, "config", "remote.origin.promisor", "true")
    missing = shallow / ".git" / "objects" / parent[:2] / parent[2:]
    before = sorted((shallow / ".git" / "objects" / "pack").iterdir())
    result = collect(make_miner(shallow), "diff", "changed_files")
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0]["sha"] == tip
    assert "diff" not in result.records[0] and "changed_files" not in result.records[0]
    assert result.manifest.failure.stage == "enrich"
    assert result.manifest.unavailable_enrichments == 2
    assert all(
        item.base == parent and item.unavailable == "shallow_base_unavailable"
        for item in result.manifest.enrichment_attempts
    )
    assert not missing.exists()
    assert sorted((shallow / ".git" / "objects" / "pack").iterdir()) == before


@pytest.mark.parametrize("kind", ["bare", "worktree", "sha256"])
def test_git_repository_variants(repository, tmp_path, git, commit, kind):
    target = tmp_path / kind
    if kind == "sha256":
        target.mkdir()
        git(
            target,
            "init",
            "-q",
            "--initial-branch=main",
            "--object-format=sha256",
            "--template=",
        )
        repository = target
    (repository / "tracked").write_text("tracked\n")
    git(repository, "add", ".")
    sha = commit(repository)
    if kind == "bare":
        git(tmp_path, "clone", "-q", "--bare", str(repository), str(target))
    if kind == "worktree":
        git(repository, "worktree", "add", "-q", "-b", "linked", str(target))
    result = collect(make_miner(target), "diff", "changed_files")
    assert result.status is CollectionStatus.COMPLETE
    assert result.manifest.revision == sha
    assert result.records[0]["changed_files"][0]["new_path"] == "tracked"
    assert "+tracked" in result.records[0]["diff"]


def test_branch_movement_does_not_change_enrichment(repository, git, commit):
    (repository / "first").write_text("first\n")
    git(repository, "add", ".")
    original = commit(repository)

    class MovingBranch(CommitCollector):
        def collect(self, context, provider, /):
            (repository / "later").write_text("later\n")
            git(repository, "add", ".")
            commit(repository, "Branch moves")
            return super().collect(context, provider)

    result = collect(
        make_miner(repository, ref="main", collector=MovingBranch()),
        "diff",
        "changed_files",
    )
    assert result.manifest.revision == original
    assert result.manifest.record_count == 1
    assert result.manifest.enrichment_attempts[0].reference == original
    assert "+first" in result.records[0]["diff"]
    assert "later" not in result.records[0]["diff"]


@pytest.mark.parametrize(
    ("options", "reasons", "successful"),
    [
        ({"max_diff_bytes": 10}, ("diff_limit", None), "changed_files"),
        ({"max_files": 1}, (None, "file_limit"), "diff"),
        ({"max_output_bytes": 10}, ("output_limit", "output_limit"), None),
    ],
)
def test_limits_never_return_truncated_values(
    repository, git, commit, options, reasons, successful
):
    (repository / "one.txt").write_text("one\n" * 100)
    (repository / "two.txt").write_text("two\n" * 100)
    git(repository, "add", ".")
    sha = commit(repository)
    result = collect(
        make_miner(repository, enricher=CommitEnricher(**options)),
        "diff",
        "changed_files",
    )
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0]["sha"] == sha
    assert (
        tuple(item.unavailable for item in result.manifest.enrichment_attempts)
        == reasons
    )
    limits = result.manifest.enrichment_limits["diff"]
    assert limits["patch_stdout_bytes"] == min(
        limits["max_diff_bytes"], limits["max_output_bytes"]
    )
    assert limits["object_directory_stdout_bytes"] == 65536
    for field in ("diff", "changed_files"):
        assert (field in result.records[0]) == (field == successful)


def test_no_external_tools_or_repository_writes(
    repository, tmp_path, git, commit, monkeypatch
):
    marker = tmp_path / "ran"
    helper = tmp_path / "helper"
    helper.write_text(f"#!/bin/sh\nprintf ran > '{marker}'\n")
    helper.chmod(0o755)
    (repository / ".gitattributes").write_text("*.txt diff=hostile filter=hostile\n")
    (repository / "tracked.txt").write_text("root\n")
    git(repository, "add", ".")
    commit(repository)
    for key in (
        "diff.external",
        "diff.hostile.command",
        "diff.hostile.textconv",
        "filter.hostile.clean",
        "core.fsmonitor",
    ):
        git(repository, "config", key, str(helper))
    monkeypatch.setenv("GIT_EXTERNAL_DIFF", str(helper))
    git(repository, "config", "diff.noprefix", "true")
    git(repository, "config", "diff.context", "99")
    info = repository / ".git" / "info"
    info.mkdir(exist_ok=True)
    (info / "attributes").write_text("tracked.txt -diff\n")
    before = {
        path.relative_to(repository): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file()
    }
    result = collect(make_miner(repository), "diff", "changed_files")
    assert result.status is CollectionStatus.COMPLETE
    assert "+++ b/tracked.txt" in result.records[0]["diff"]
    assert not marker.exists()
    assert before == {
        path.relative_to(repository): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file()
    }


def test_forced_nontext_output_is_not_delivered_as_patch(repository, git, commit):
    (repository / ".gitattributes").write_text("*.bin diff\n")
    (repository / "forced.bin").write_bytes(b"\x00\x01 synthetic\n")
    git(repository, "add", ".")
    commit(repository)
    result = collect(make_miner(repository), "diff")
    assert result.status is CollectionStatus.PARTIAL
    assert "diff" not in result.records[0]
    assert result.manifest.enrichment_attempts[0].unavailable == "non_text_patch"


def test_partial_clone_missing_object_during_comparison_stays_offline(
    repository, tmp_path, git, commit
):
    (repository / "tracked").write_text("original\n")
    git(repository, "add", ".")
    tip = commit(repository)
    blob = git(repository, "rev-parse", "HEAD:tracked").decode().strip()
    remote = tmp_path / "promisor"
    shutil.copytree(repository, remote)
    missing = repository / ".git" / "objects" / blob[:2] / blob[2:]
    missing.unlink()
    git(repository, "config", "extensions.partialClone", "origin")
    git(repository, "config", "remote.origin.promisor", "true")
    git(repository, "config", "remote.origin.url", remote.as_uri())

    result = collect(make_miner(repository), "diff", "changed_files")
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.revision == tip
    assert result.manifest.unavailable_enrichments == 2
    assert not missing.exists()
    assert list((repository / ".git" / "objects" / "pack").iterdir()) == []
    assert str(remote) not in repr(result.manifest)


def test_bounded_diff_timeout_reaps_process_and_keeps_metadata(
    repository, git, commit, monkeypatch
):
    (repository / "tracked").write_text("fixture\n")
    git(repository, "add", ".")
    commit(repository)
    real_popen = subprocess.Popen
    children = []
    directories = []

    def slow_patch(args, *positional, **kwargs):
        if "diff-tree" in args and "--patch" in args:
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

    monkeypatch.setattr(subprocess, "Popen", slow_patch)
    result = collect(
        make_miner(repository, enricher=CommitEnricher(timeout=0.25)),
        "diff",
        "changed_files",
    )
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.enrichment_attempts[0].unavailable == "GitTimeoutError"
    assert result.records[0]["changed_files"][0]["new_path"] == "tracked"
    assert len(children) == 1 and children[0].returncode is not None
    assert len(directories) == 1 and not directories[0].exists()


@pytest.mark.parametrize("failure", [None, "nonzero", "output_limit", "interrupt"])
def test_comparison_cleanup_and_pipe_handling(
    repository, git, commit, monkeypatch, failure
):
    (repository / "tracked").write_text("fixture\n")
    git(repository, "add", ".")
    commit(repository)
    real_popen = subprocess.Popen
    real_reader = local_git._bounded_output
    directories = set()
    children = []

    def watch(args, *positional, **kwargs):
        if "diff-tree" not in args:
            return real_popen(args, *positional, **kwargs)
        admin = Path(
            next(arg.partition("=")[2] for arg in args if arg.startswith("--git-dir="))
        )
        assert admin.is_dir()
        directories.add(admin)
        if "--patch" in args and failure is not None:
            assert kwargs["stderr"] == subprocess.DEVNULL
            programs = {
                "nonzero": "import sys; sys.stderr.write('private detail' * 50000); sys.exit(2)",
                "output_limit": "import os,time; os.write(2,b'x'*500000); os.write(1,b'x'*500000); time.sleep(30)",
                "interrupt": "import time; time.sleep(30)",
            }
            child = real_popen(
                [sys.executable, "-c", programs[failure]], *positional, **kwargs
            )
            children.append(child)
            return child
        return real_popen(args, *positional, **kwargs)

    def read(process, *args):
        if failure == "interrupt" and process in children:
            raise KeyboardInterrupt
        return real_reader(process, *args)

    monkeypatch.setattr(subprocess, "Popen", watch)
    monkeypatch.setattr(local_git, "_bounded_output", read)
    miner = make_miner(repository, enricher=CommitEnricher(max_diff_bytes=1024))
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            collect(miner, "diff", "changed_files")
    else:
        result = collect(miner, "diff", "changed_files")
        if failure is None:
            assert result.status is CollectionStatus.COMPLETE
        else:
            assert result.status is CollectionStatus.PARTIAL
            reason = "diff_limit" if failure == "output_limit" else "GitDiffError"
            assert result.manifest.enrichment_attempts[0].unavailable == reason
        assert "private detail" not in repr(result.manifest)
        assert all(
            str(directory) not in repr(result.manifest) for directory in directories
        )
    assert len(directories) == 1
    assert all(not directory.exists() for directory in directories)
    assert len(children) == int(failure is not None)
    assert all(child.returncode is not None for child in children)


def test_enrichment_reads_relative_alternate_objects_without_modifying_either_repo(
    repository, tmp_path, git, commit
):
    (repository / "file").write_text("original\n")
    git(repository, "add", ".")
    commit(repository)
    (repository / "file").write_text("updated\n")
    git(repository, "add", ".")
    tip = commit(repository)
    target = tmp_path / "alternate"
    git(tmp_path, "clone", "-q", "--shared", str(repository), str(target))

    alternate = target / ".git" / "objects" / "info" / "alternates"
    alternate.write_text(
        os.path.relpath(repository / ".git" / "objects", alternate.parent.parent) + "\n"
    )

    def snapshot():
        return {
            path: path.read_bytes()
            for root in (target, repository)
            for path in root.rglob("*")
            if path.is_file()
        }

    before = snapshot()
    result = collect(make_miner(target), "diff", "changed_files", sha=tip)
    assert result.status is CollectionStatus.COMPLETE
    assert "+updated" in result.records[0]["diff"]
    assert result.records[0]["changed_files"][0]["additions"] == 1
    assert snapshot() == before


def test_changed_paths_round_trip_distinct_non_utf8_bytes(repository, git, commit):
    names = (b"a\xff", b"a\xfe")
    for name in names:
        (repository / name.decode("utf-8", "surrogateescape")).write_bytes(b"fixture\n")
    git(repository, "add", ".")
    commit(repository)
    result = collect(make_miner(repository), "diff", "changed_files")
    assert result.status is CollectionStatus.COMPLETE
    assert {
        entry["new_path"].encode("utf-8", "surrogateescape")
        for entry in result.records[0]["changed_files"]
    } == set(names)


def test_unexpected_oserror_from_comparison_propagates_after_cleanup(
    repository, git, commit
):
    commit(repository)
    directories = []

    class UnexpectedFailure(LocalGitProvider):
        def _comparison_output(self, git_dir, *args):
            directories.append(git_dir)
            raise OSError("unexpected comparison implementation error")

    with pytest.raises(OSError, match="unexpected comparison"):
        collect(make_miner(repository, provider=UnexpectedFailure(repository)), "diff")
    assert len(directories) == 1 and not directories[0].exists()


def test_raw_and_numstat_pair_by_path_and_validate_all_entries():
    raw = b":000000 100644 " + b"0" * 40 + b" " + b"1" * 40 + b" A\0"
    raw += b"first\0" + raw + b"second\0"
    stats = b"8\t0\tsecond\0" + b"2\t0\tfirst\0"
    changes = _changes(raw + stats, 2, 40)
    assert [(item["new_path"], item["additions"]) for item in changes] == [
        ("first", 2),
        ("second", 8),
    ]
    with pytest.raises(_DiffDataError):
        _changes(raw + stats.replace(b"first", b"second"), 2, 40)
