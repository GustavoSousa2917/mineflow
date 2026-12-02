from collections.abc import Iterable, Mapping
from datetime import timedelta

import pytest

from mineflow import (
    CollectionContext,
    CollectionRequest,
    CollectionStatus,
    ConfigurationError,
    InvalidRequestError,
    MineFlowError,
    Miner,
    OperationalError,
    Provider,
    UnknownResourceError,
    __version__,
)


class MemoryProvider:
    name = "memory"

    def __init__(self, revision: str | None = "rev-1", *, fails: bool = False):
        self.revision = revision
        self.fails = fails
        self.calls = []

    def resolve(self, repository: str, /) -> str | None:
        self.calls.append(repository)
        if self.fails:
            raise OperationalError("private provider details")
        return self.revision


class MemoryCollector:
    def __init__(
        self, records: Iterable[Mapping[str, object]] = (), *, fails: bool = False
    ):
        self.records = records
        self.fails = fails
        self.calls = []

    def collect(
        self, context: CollectionContext, provider: Provider, /
    ) -> Iterable[Mapping[str, object]]:
        self.calls.append((context, provider))
        yield from self.records
        if self.fails:
            raise OperationalError("private collector details")


def test_collects_with_injected_extensions_and_a_manifest():
    provider = MemoryProvider()
    collector = MemoryCollector([{"id": 1, "name": "sample"}])
    miner = Miner("sample/repo", provider, collectors={"items": collector})

    result = miner.collect("items")

    assert provider.calls == ["sample/repo"]
    assert collector.calls == [(CollectionContext("sample/repo", "rev-1"), provider)]
    assert result.records == ({"id": 1, "name": "sample"},)
    manifest = result.manifest
    assert manifest.execution_id.version == 4
    assert manifest.repository == "sample/repo"
    assert manifest.provider == "memory"
    assert manifest.revision == "rev-1"
    assert manifest.request == CollectionRequest("items")
    assert manifest.library_version == __version__
    assert manifest.started_at.utcoffset() == timedelta(0)
    assert manifest.finished_at.utcoffset() == timedelta(0)
    assert manifest.started_at <= manifest.finished_at
    assert manifest.status is result.status is CollectionStatus.COMPLETE
    assert manifest.record_count == 1
    assert manifest.failure is None
    assert manifest.limitations == ()


def test_registry_is_private_to_each_instance_and_rejects_replacement():
    provider = MemoryProvider()
    collector = MemoryCollector()
    initial = {"items": collector}
    first = Miner("sample", provider, collectors=initial)
    second = Miner("sample", provider)
    initial.clear()

    with pytest.raises(ConfigurationError):
        first.register_collector("items", MemoryCollector())
    with pytest.raises(UnknownResourceError):
        second.collect("items")

    second.register_collector("items", MemoryCollector([{"id": 2}]))
    assert first.collect("items").status is CollectionStatus.EMPTY
    assert second.collect("items").records == ({"id": 2},)


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (None, {"id": 1, "nullable": None}),
        (["nullable", "missing", "id", "nullable"], {"nullable": None, "id": 1}),
        (["missing"], {}),
        ([], {}),
    ],
)
def test_field_projection(fields, expected):
    miner = Miner(
        "sample",
        MemoryProvider(),
        collectors={"items": MemoryCollector([{"id": 1, "nullable": None}])},
    )
    result = miner.collect(CollectionRequest("items", fields))
    assert result.records == (expected,)
    assert tuple(result.records[0]) == tuple(expected)
    assert result.status is CollectionStatus.COMPLETE


def test_request_and_result_copy_outer_containers():
    fields = ["id"]
    request = CollectionRequest("items", fields)
    record = {"id": 1}
    miner = Miner(
        "sample", MemoryProvider(), collectors={"items": MemoryCollector([record])}
    )
    result = miner.collect(request)
    fields.clear()
    record["id"] = 2
    assert result.manifest.request.fields == ("id",)
    assert result.records == ({"id": 1},)
    with pytest.raises(TypeError):
        result.records[0]["id"] = 3


def test_collect_many_keeps_order_and_continues_after_failure():
    provider = MemoryProvider(revision=None)
    good = MemoryCollector([{"id": 1}])
    partial = MemoryCollector([{"id": 2}], fails=True)
    failed = MemoryCollector(fails=True)
    empty = MemoryCollector()
    miner = Miner(
        "sample",
        provider,
        collectors={"good": good, "part": partial, "bad": failed, "empty": empty},
    )

    results = miner.collect_many(
        request
        for request in ("bad", "part", "good", "empty", CollectionRequest("good", []))
    )

    assert [result.status for result in results] == [
        CollectionStatus.FAILED,
        CollectionStatus.PARTIAL,
        CollectionStatus.COMPLETE,
        CollectionStatus.EMPTY,
        CollectionStatus.COMPLETE,
    ]
    assert [result.manifest.record_count for result in results] == [0, 1, 1, 0, 1]
    assert results[1].records == ({"id": 2},)
    assert results[-1].records == ({},)
    assert provider.calls == ["sample"]
    assert all(result.manifest.revision is None for result in results)
    assert all(
        result.manifest.limitations == ("revision_unavailable",) for result in results
    )
    assert all(
        result.manifest.record_count == len(result.records) for result in results
    )
    assert [result.manifest.request.resource for result in results] == [
        "bad",
        "part",
        "good",
        "empty",
        "good",
    ]
    follow_up = miner.collect("good")
    assert len({result.manifest.execution_id for result in (*results, follow_up)}) == 6
    assert all(
        result.manifest.started_at == results[0].manifest.started_at
        for result in results
    )
    for result in results[:2]:
        assert result.manifest.failure.stage == "collect"
        assert result.manifest.failure.error_type == "OperationalError"
        assert "private collector details" not in repr(result.manifest)


def test_provider_failure_marks_every_result_and_skips_collectors():
    provider = MemoryProvider(fails=True)
    collector = MemoryCollector()
    miner = Miner("sample", provider, collectors={"a": collector, "b": collector})

    results = miner.collect_many(["a", "b"])

    assert provider.calls == ["sample"]
    assert collector.calls == []
    for result in results:
        assert result.status is CollectionStatus.FAILED
        assert result.records == ()
        assert result.manifest.revision is None
        assert result.manifest.limitations == ()
        assert result.manifest.failure.stage == "resolve"
        assert result.manifest.failure.error_type == "OperationalError"
        assert "private provider details" not in repr(result.manifest)


def test_batch_validation_precedes_source_access():
    provider = MemoryProvider()
    collector = MemoryCollector()
    miner = Miner("sample", provider, collectors={"items": collector})

    assert miner.collect_many([]) == ()
    with pytest.raises(UnknownResourceError):
        miner.collect_many(["items", "unknown"])
    with pytest.raises(InvalidRequestError):
        miner.collect_many(["items", 3])
    assert provider.calls == []
    assert collector.calls == []


@pytest.mark.parametrize("fields", ["id", b"id", {"id"}, [""], [" "], [3]])
def test_rejects_invalid_fields(fields):
    with pytest.raises(InvalidRequestError):
        CollectionRequest("items", fields)


@pytest.mark.parametrize("resource", ["", " ", 3, None])
def test_rejects_invalid_resource_names(resource):
    with pytest.raises(InvalidRequestError):
        CollectionRequest(resource)


@pytest.mark.parametrize("requests", ["items", b"items", None, 3])
def test_rejects_invalid_batch_container(requests):
    with pytest.raises(InvalidRequestError):
        Miner("sample", MemoryProvider()).collect_many(requests)


def test_rejects_invalid_configuration():
    with pytest.raises(MineFlowError):
        Miner("", MemoryProvider())
    with pytest.raises(ConfigurationError):
        Miner("sample", object())
    with pytest.raises(ConfigurationError, match="mapping"):
        Miner("sample", MemoryProvider(), collectors=[])
    miner = Miner("sample", MemoryProvider())
    with pytest.raises(ConfigurationError):
        miner.register_collector("", MemoryCollector())
    with pytest.raises(ConfigurationError):
        miner.register_collector("items", object())


@pytest.mark.parametrize("bad_record", ["invalid", {3: "value"}])
def test_invalid_collector_output_propagates_even_after_an_accepted_record(bad_record):
    miner = Miner(
        "sample",
        MemoryProvider(),
        collectors={"items": MemoryCollector([{"id": 1}, bad_record])},
    )
    with pytest.raises(TypeError, match="mappings with string keys"):
        miner.collect("items")


def test_unexpected_provider_exception_propagates():
    class BrokenProvider(MemoryProvider):
        def resolve(self, repository, /):
            raise AttributeError("provider bug")

    collector = MemoryCollector()
    miner = Miner("sample", BrokenProvider(), collectors={"items": collector})
    with pytest.raises(AttributeError, match="provider bug"):
        miner.collect("items")
    assert collector.calls == []


@pytest.mark.parametrize(
    "error", [KeyError("collector bug"), OSError("untranslated I/O")]
)
def test_unexpected_collector_exception_aborts_batch(error):
    class BrokenCollector:
        def collect(self, context, provider):
            yield {"id": 1}
            raise error

    later = MemoryCollector()
    miner = Miner(
        "sample",
        MemoryProvider(),
        collectors={"broken": BrokenCollector(), "later": later},
    )
    with pytest.raises(type(error)) as caught:
        miner.collect_many(["broken", "later"])
    assert caught.value is error
    assert later.calls == []


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "https://account:synthetic-secret@example.test/repo",
        "//synthetic-secret@example.test/repo",
        "https://example.test/repo?token=synthetic-secret",
        "https://example.test/repo#synthetic-secret",
    ],
)
def test_unsafe_urls_are_rejected_without_echoing_identifiers(unsafe_url):
    provider = MemoryProvider()
    checks = [
        (ConfigurationError, lambda: Miner(unsafe_url, provider)),
        (InvalidRequestError, lambda: CollectionRequest(unsafe_url)),
        (InvalidRequestError, lambda: CollectionRequest("items", [unsafe_url])),
    ]
    for error, operation in checks:
        with pytest.raises(error) as caught:
            operation()
        assert "synthetic-secret" not in str(caught.value)
    assert provider.calls == []


def test_provider_metadata_only_accepts_public_identifiers():
    provider = MemoryProvider()
    provider.name = "https://example.test/?token=synthetic-secret"
    with pytest.raises(ConfigurationError) as caught:
        Miner("sample", provider)
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize(
    "revision", [123, "", "https://name:synthetic-secret@example.test"]
)
def test_invalid_revision_is_a_contract_error(revision):
    collector = MemoryCollector()
    miner = Miner(
        "https://example.test/repo",
        MemoryProvider(revision),
        collectors={"items": collector},
    )
    with pytest.raises(TypeError, match="public revision") as caught:
        miner.collect("items")
    assert "synthetic-secret" not in str(caught.value)
    assert collector.calls == []


def test_nested_parameters_are_rejected_and_public_urls_are_preserved():
    with pytest.raises(InvalidRequestError):
        CollectionRequest("items", [{"token": "synthetic-secret"}])

    repository = "https://example.test/repo"
    miner = Miner(repository, MemoryProvider(), collectors={"items": MemoryCollector()})
    assert miner.collect("items").manifest.repository == repository


def test_keyboard_interrupt_propagates():
    class InterruptedCollector:
        def collect(self, context, provider):
            raise KeyboardInterrupt

    miner = Miner(
        "sample", MemoryProvider(), collectors={"items": InterruptedCollector()}
    )
    with pytest.raises(KeyboardInterrupt):
        miner.collect("items")
