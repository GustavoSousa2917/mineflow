from collections.abc import Mapping

import pytest

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    InvalidRequestError,
    Miner,
    OperationalError,
)
from mineflow.collectors import CommitCollector
from mineflow.providers import LocalGitProvider


class Source:
    name = "synthetic"

    def __init__(self):
        self.calls = 0

    def resolve(self, repository, /):
        self.calls += 1
        return "snapshot"


class Records:
    def __init__(self, records, *, fails=False):
        self.records = records
        self.fails = fails

    def collect(self, context, provider, /):
        yield from self.records
        if self.fails:
            raise OperationalError("Hidden source detail")


def condition(op, value, field="value"):
    return {"op": op, "field": field, "value": value}


def logic(op, *args):
    return {"op": op, "args": list(args)}


def make_miner(records, *, fails=False, provider=None):
    source = Source() if provider is None else provider
    return Miner("memory", source, collectors={"items": Records(records, fails=fails)})


@pytest.mark.parametrize(
    ("op", "expected", "actual", "matches"),
    [
        ("eq", True, 1, False),
        ("eq", 0, False, False),
        ("ne", 1, True, True),
        ("eq", 1.0, 1, True),
        ("eq", True, True, True),
        ("eq", None, None, True),
        ("ne", None, {}, False),
        ("eq", 1, float("nan"), False),
        ("lt", "b", "a", True),
        ("lte", 1.5, 1, True),
        ("gte", 2, 2, True),
        ("gt", 0, True, False),
        ("gt", 1, "2", False),
        ("startswith", "refactor:", "refactor: simplify", True),
        ("startswith", "refactor:", "Refactor: simplify", False),
        ("endswith", "é", "café", True),
        ("contains", "fé", "café", True),
        ("contains", "x", ["x"], False),
        ("before", "2025-01-01T02:00:00Z", "2025-01-01T03:00:00+02:00", True),
        ("gt", "2025-01-01T02:00:00Z", "2025-01-01T03:00:00+02:00", True),
        ("after", "2025-01-01T01:00:00.1Z", "2025-01-01T03:00:00.100001+02:00", True),
        ("after", "2025-01-01T01:00:00.1Z", "2025-01-01T03:00:00.1+02:00", False),
        ("before", "2025-01-02T00:00:00Z", "2025-01-01T10:00:00", False),
    ],
)
def test_declarative_operator_semantics(op, expected, actual, matches):
    miner = make_miner([{"value": actual}])
    result = miner.collect(CollectionRequest("items", filters=condition(op, expected)))
    assert result.manifest.record_count == int(matches)
    assert result.manifest.examined_count == 1
    assert result.manifest.discarded_count == int(not matches)


def test_missing_is_distinct_from_null_and_logical_operators_compose():
    records = [
        {"id": 1},
        {"id": 2, "value": None},
        {"id": 3, "value": "abc"},
        {"id": 4, "value": "ax"},
    ]
    miner = make_miner(records)
    expression = logic(
        "or",
        condition("eq", None),
        logic(
            "and",
            condition("startswith", "a"),
            logic("not", condition("endswith", "x")),
        ),
    )
    result = miner.collect(CollectionRequest("items", ["id"], expression))
    assert result.records == ({"id": 2}, {"id": 3})
    assert result.manifest.examined_count == 4
    assert result.manifest.accepted_count == 2
    assert result.manifest.discarded_count == 2
    only_missing = make_miner([{}]).collect(
        CollectionRequest("items", filters=condition("ne", 2))
    )
    assert only_missing.status is CollectionStatus.EMPTY


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        condition("regex", ".*"),
        condition("eq", []),
        condition("eq", float("inf")),
        condition("startswith", False),
        condition("lt", False),
        condition("before", "2025-01-01"),
        condition("before", "2025-01-01T00:00:00+01:60"),
        condition("before", "2025-02-30T00:00:00Z"),
        logic("and"),
        logic("not", condition("eq", 1), condition("eq", 2)),
        logic("or", condition("eq", 1), condition("unknown", None)),
        {"op": "eq", "field": "value", "value": 1, "extra": 2},
        condition("eq", "https://user:synthetic-secret@example.test/repo"),
    ],
)
def test_validation_precedes_source_access_for_the_whole_batch(invalid):
    provider = Source()
    miner = make_miner([{"value": 1}], provider=provider)

    def requests():
        yield "items"
        yield CollectionRequest("items", filters=invalid)

    with pytest.raises(InvalidRequestError) as error:
        miner.collect_many(requests())
    assert provider.calls == 0
    assert "synthetic-secret" not in str(error.value)


def test_expression_limits_and_cycles():
    expression = condition("eq", 1)
    for _ in range(7):
        expression = logic("not", expression)
    CollectionRequest("items", filters=expression)
    CollectionRequest("items", filters=logic("or", *[condition("eq", 1)] * 63))
    cyclic = logic("not")
    cyclic["args"].append(cyclic)
    for invalid in (
        logic("not", expression),
        logic("or", *[condition("eq", 1)] * 64),
        logic("or", *[logic("not", condition("eq", 1))] * 32),
        cyclic,
    ):
        with pytest.raises(InvalidRequestError):
            CollectionRequest("items", filters=invalid)


def test_declarative_filters_are_snapshotted_and_immutable():
    operand = condition("eq", 1)
    original = logic("and", operand)
    request = CollectionRequest("items", filters=original)
    operand["value"] = 2
    original["args"].clear()

    result = make_miner([{"value": 1}, {"value": 2}]).collect(request)

    assert result.records == ({"value": 1},)
    snapshot = result.manifest.request.filters
    assert snapshot["args"][0]["value"] == 1
    with pytest.raises(TypeError):
        snapshot["args"][0]["value"] = 2


def test_custom_filter_sees_unprojected_record_and_marks_reproducibility_limit():
    def select(record: Mapping[str, object]) -> bool:
        with pytest.raises(TypeError):
            record["value"] = 3
        return record["value"] == 1

    miner = make_miner([{"value": 1, "id": 2}, {"value": 2, "id": 3}])
    result = miner.collect(CollectionRequest("items", fields=["id"], filters=select))
    assert result.records == ({"id": 2},)
    assert result.manifest.request.filters is None
    assert "custom_filter" in result.manifest.limitations
    assert result.manifest.discarded_count == 1


@pytest.mark.parametrize("error_type", [ValueError, OperationalError])
def test_custom_filter_exceptions_propagate_and_close_the_collector(error_type):
    closed = []

    class ManagedRecords:
        def collect(self, context, provider, /):
            try:
                yield {"value": 1}
            finally:
                closed.append(True)

    def broken(record):
        raise error_type("Predicate error")

    miner = Miner("memory", Source(), collectors={"items": ManagedRecords()})
    with pytest.raises(error_type, match="Predicate error"):
        miner.collect(CollectionRequest("items", filters=broken))
    assert closed == [True]


def test_custom_filter_must_return_bool():
    with pytest.raises(TypeError, match="return bool"):
        make_miner([{"value": 1}]).collect(
            CollectionRequest("items", filters=lambda _: 1)
        )


@pytest.mark.parametrize("accepts", [False, True])
def test_filtering_does_not_hide_a_later_operational_failure(accepts):
    miner = make_miner([{"value": 1}, {"value": 2}], fails=True)
    result = miner.collect(
        CollectionRequest("items", filters=condition("eq", 1 if accepts else 0))
    )
    assert result.status is (
        CollectionStatus.PARTIAL if accepts else CollectionStatus.FAILED
    )
    assert result.manifest.failure.stage == "collect"
    assert result.manifest.examined_count == 2
    assert (
        result.manifest.accepted_count
        == result.manifest.record_count
        == len(result.records)
        == int(accepts)
    )
    assert result.manifest.discarded_count == 2 - int(accepts)


def test_filter_local_commit_subject_before_projection(repository, commit):
    commit(repository, "feat: initial")
    candidate = commit(repository, "refactor: extract\n\nSynthetic description")
    tip = commit(repository, "fix: handle edge")
    miner = Miner(
        "synthetic",
        LocalGitProvider(repository),
        collectors={"commits": CommitCollector()},
    )
    result = miner.collect(
        CollectionRequest(
            "commits",
            fields=["sha"],
            filters=condition("startswith", "refactor:", "subject"),
        )
    )
    assert result.records == ({"sha": candidate},)
    assert result.manifest.revision == tip
    assert result.manifest.examined_count == 3
    assert result.manifest.discarded_count == 2


@pytest.mark.parametrize(
    ("operator", "negated", "ids"),
    [
        ("eq", False, (2,)),
        ("eq", True, (1, 3)),
        ("ne", False, (3,)),
        ("ne", True, (1, 2)),
    ],
)
def test_null_and_missing_under_negation(operator, negated, ids):
    expression = condition(operator, None)
    if negated:
        expression = logic("not", expression)
    result = make_miner(
        [{"id": 1}, {"id": 2, "value": None}, {"id": 3, "value": 0}]
    ).collect(CollectionRequest("items", fields=["id"], filters=expression))
    assert tuple(record["id"] for record in result.records) == ids


@pytest.mark.parametrize(
    ("operator", "first", "accepted"), [("and", 0, 0), ("or", 1, 1)]
)
def test_logical_operator_short_circuits(operator, first, accepted):
    class Record(dict):
        def __getitem__(self, key):
            if key == "unreachable":
                pytest.fail("Short-circuited branch accessed the field.")
            return super().__getitem__(key)

    result = make_miner([Record(value=1, unreachable=1)]).collect(
        CollectionRequest(
            "items",
            fields=[],
            filters=logic(
                operator, condition("eq", first), condition("eq", 1, "unreachable")
            ),
        )
    )
    assert result.manifest.accepted_count == accepted


@pytest.mark.parametrize("operator", ["before", "after"])
def test_temporal_strict_bounds_exclude_equivalent_instants(operator):
    result = make_miner([{"value": "2024-12-31T22:00:00-03:00"}]).collect(
        CollectionRequest("items", filters=condition(operator, "2025-01-01T01:00:00Z"))
    )
    assert result.status is CollectionStatus.EMPTY


def test_declarative_grammar_rejects_mutable_string_subclasses_and_callable_mappings():
    class StringWithState(str):
        pass

    class CallableExpression(dict):
        def __call__(self, _):
            return True

    for invalid in (
        condition(StringWithState("eq"), 1),
        condition("eq", 1, StringWithState("value")),
        condition("before", StringWithState("2025-01-01T00:00:00Z")),
        CallableExpression({"op": "unsupported", "field": "value", "value": 1}),
    ):
        with pytest.raises(InvalidRequestError):
            CollectionRequest("items", filters=invalid)


@pytest.mark.parametrize(
    "expression",
    [
        condition(
            "eq",
            "https://public.example.test/path/https://user:synthetic-secret@example.test",
        ),
        condition(
            "eq",
            1,
            "https://public.example.test/path/https://user:synthetic-secret@example.test",
        ),
    ],
)
def test_embedded_url_credentials_are_rejected_without_echo(expression):
    with pytest.raises(InvalidRequestError) as caught:
        CollectionRequest("items", filters=expression)
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize("accepted", [False, True])
@pytest.mark.parametrize("stage", ["keys", "filter", "projection"])
def test_lazy_record_failure_preserves_finalized_counts(accepted, stage):
    class UnreadableRecord(Mapping):
        def __iter__(self):
            if stage == "keys":
                raise OperationalError("Unavailable keys")
            return iter(("value", "detail"))

        def __len__(self):
            return 2

        def __getitem__(self, key):
            if key == "value" and stage == "filter" or key == "detail":
                raise OperationalError("Unavailable value")
            if key == "value":
                return 1
            raise KeyError(key)

    miner = make_miner(
        [{"value": int(accepted), "detail": "public"}, UnreadableRecord()]
    )
    result = miner.collect(
        CollectionRequest("items", fields=["detail"], filters=condition("eq", 1))
    )
    assert result.status is (
        CollectionStatus.PARTIAL if accepted else CollectionStatus.FAILED
    )
    assert result.manifest.failure.stage == "collect"
    assert result.manifest.examined_count == 1
    assert result.manifest.accepted_count == int(accepted)
    assert result.manifest.discarded_count == int(not accepted)
