from types import MappingProxyType

import pytest

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    ConfigurationError,
    Enrichment,
    InvalidRequestError,
    Miner,
    OperationalError,
)


class Source:
    name = "synthetic"

    def __init__(self):
        self.calls = 0

    def resolve(self, repository, /):
        self.calls += 1
        return "snapshot"


class Inventory:
    def collect(self, context, provider, /):
        yield {"id": "one", "price": 10}
        yield {"id": "two", "price": 20}


class Pricing:
    def __init__(self):
        self.calls = []
        self.limits = {"batch": 5}

    def enrich(self, context, provider, record, include, /):
        assert isinstance(record, MappingProxyType)
        self.calls.append((record["id"], include))
        return {
            name: Enrichment(record["price"] * 2, "double", record["id"])
            for name in include
        }


def make_miner(provider=None):
    return Miner(
        "synthetic", provider or Source(), collectors={"inventory": Inventory()}
    )


def test_requests_enrich_only_matches_before_projection_with_immutable_manifest():
    miner = make_miner()
    pricing = Pricing()
    miner.register_enricher("inventory", ["total", "other"], pricing)
    requested = ["total", "other"]
    request = CollectionRequest(
        "inventory",
        ["total", "other"],
        {"op": "gt", "field": "price", "value": 10},
        requested,
    )
    requested.clear()
    pricing.limits["batch"] = 99
    result = miner.collect(request)
    assert pricing.calls == [("two", ("total", "other"))]
    assert result.records == ({"total": 40, "other": 40},)
    manifest = result.manifest
    assert manifest.request.include == ("total", "other")
    assert manifest.enrichment_limits["total"] == {"batch": 5}
    assert manifest.examined_count == 2
    assert (
        manifest.accepted_count == manifest.record_count == manifest.enriched_count == 1
    )
    assert manifest.discarded_count == 1
    assert manifest.completed_enrichments == 2
    assert manifest.unavailable_enrichments == 0
    assert [
        (item.record_index, item.reference) for item in manifest.enrichment_attempts
    ] == [(0, "two"), (0, "two")]


def test_preflight_rejects_unregistered_enrichment_before_source_access_for_batch():
    provider = Source()
    miner = make_miner(provider)
    miner.register_enricher("different_resource", "total", Pricing())
    with pytest.raises(InvalidRequestError, match="not registered"):
        miner.collect_many(
            ["inventory", CollectionRequest("inventory", include=["total"])]
        )
    assert provider.calls == 0


@pytest.mark.parametrize("include", [["total", "total"], "total", [3], [""]])
def test_invalid_include(include):
    with pytest.raises(InvalidRequestError):
        CollectionRequest("inventory", include=include)


def test_duplicate_registration_is_rejected_atomically_per_resource():
    miner = make_miner()
    miner.register_enricher("inventory", "total", Pricing())
    with pytest.raises(ConfigurationError):
        miner.register_enricher("inventory", ["other", "total"], Pricing())
    with pytest.raises(InvalidRequestError):
        miner.collect(CollectionRequest("inventory", include=["other"]))
    with pytest.raises(InvalidRequestError):
        make_miner().collect(CollectionRequest("inventory", include=["total"]))


def test_projection_does_not_request_unselected_enrichment():
    miner = make_miner()
    pricing = Pricing()
    miner.register_enricher("inventory", "total", pricing)
    result = miner.collect(CollectionRequest("inventory", fields=["id", "total"]))
    assert pricing.calls == []
    assert result.records == ({"id": "one"}, {"id": "two"})
    assert result.manifest.enrichment_attempts == ()


def test_fields_available_only_after_enrichment_cannot_match_filter():
    miner = make_miner()
    pricing = Pricing()
    miner.register_enricher("inventory", "total", pricing)
    result = miner.collect(
        CollectionRequest(
            "inventory",
            filters={"op": "eq", "field": "total", "value": 20},
            include=["total"],
        )
    )
    assert result.status is CollectionStatus.EMPTY
    assert pricing.calls == []
    assert result.manifest.enriched_count == 0
    assert result.manifest.enrichment_limits["total"] == {"batch": 5}


def test_collision_with_basic_field_fails_before_enricher_invocation():
    miner = make_miner()
    pricing = Pricing()
    miner.register_enricher("inventory", "price", pricing)
    with pytest.raises(TypeError, match="overwrite"):
        miner.collect(CollectionRequest("inventory", include=["price"]))
    assert pricing.calls == []


def test_errors_keep_basic_records_previous_enrichments_and_other_records():
    class Discount:
        def enrich(self, context, provider, record, include, /):
            assert "total" not in record
            if record["id"] == "two":
                raise OperationalError("private detail")
            return {"discount": Enrichment(None)}

    miner = make_miner()
    miner.register_enricher("inventory", "total", Pricing())
    miner.register_enricher("inventory", "discount", Discount())
    result = miner.collect(
        CollectionRequest("inventory", include=["total", "discount"])
    )
    assert result.status is CollectionStatus.PARTIAL
    assert result.manifest.failure.stage == "enrich"
    assert result.manifest.accepted_count == len(result.records) == 2
    assert result.records[0]["discount"] is None
    assert "discount" not in result.records[1]
    assert result.records[1]["total"] == 40
    assert result.manifest.enriched_count == 1
    assert result.manifest.completed_enrichments == 3
    assert result.manifest.unavailable_enrichments == 1
    assert result.manifest.enrichment_attempts[-1].unavailable == "OperationalError"
    assert "private detail" not in repr(result.manifest)


def test_unavailable_group_preserves_basic_data_and_later_enrichers():
    class Offline:
        def enrich(self, context, provider, record, include, /):
            return {"extra": Enrichment(unavailable="offline")}

    miner = make_miner()
    miner.register_enricher("inventory", "extra", Offline())
    miner.register_enricher("inventory", "total", Pricing())
    result = miner.collect(CollectionRequest("inventory", include=["extra", "total"]))
    assert result.status is CollectionStatus.PARTIAL
    assert result.records[0] == {"id": "one", "price": 10, "total": 20}
    assert result.manifest.enriched_count == 0


@pytest.mark.parametrize(
    "wrong", [{}, {"total": 3}, {"total": Enrichment(3, unavailable="failed")}]
)
def test_contract_violations_propagate(wrong):
    class Broken:
        def enrich(self, context, provider, record, include, /):
            return wrong

    miner = make_miner()
    miner.register_enricher("inventory", "total", Broken())
    with pytest.raises(TypeError):
        miner.collect(CollectionRequest("inventory", include=["total"]))


def test_unexpected_errors_propagate():
    class Broken:
        def enrich(self, context, provider, record, include, /):
            raise RuntimeError("programming error")

    miner = make_miner()
    miner.register_enricher("inventory", "total", Broken())
    with pytest.raises(RuntimeError, match="programming"):
        miner.collect(CollectionRequest("inventory", include=["total"]))


@pytest.mark.parametrize(
    ("resource", "names", "provider_is_git"),
    [
        ("inventory", ("diff",), True),
        ("commits", ("unknown",), True),
        ("commits", ("diff",), False),
    ],
)
def test_commit_enricher_incompatibility_is_rejected_before_source_access(
    tmp_path, resource, names, provider_is_git
):
    from mineflow.enrichers import CommitEnricher
    from mineflow.providers import LocalGitProvider

    class UncalledGit(LocalGitProvider):
        def resolve_context(self, repository, /):
            pytest.fail("Source accessed while validating registration.")

    provider = UncalledGit(tmp_path) if provider_is_git else Source()
    miner = Miner("synthetic", provider, collectors={resource: Inventory()})
    with pytest.raises(ConfigurationError):
        miner.register_enricher(resource, names, CommitEnricher())
    with pytest.raises(InvalidRequestError):
        miner.collect(CollectionRequest(resource, include=names))
    if not provider_is_git:
        assert provider.calls == 0


def test_provenance_rejects_string_subclasses_with_mutable_state():
    class Label(str):
        pass

    class InvalidProvenance:
        def enrich(self, context, provider, record, include, /):
            label = Label("snapshot")
            label.values = []
            return {"total": Enrichment(20, reference=label)}

    miner = make_miner()
    miner.register_enricher("inventory", "total", InvalidProvenance())
    with pytest.raises(TypeError, match="public provenance"):
        miner.collect(CollectionRequest("inventory", include=["total"]))


def test_partial_enrichment_keeps_value_and_snapshots_manifest_metadata():
    metadata = {"items": [{"state": "public"}]}

    class Partial:
        def enrich(self, context, provider, record, include, /):
            return {
                "total": Enrichment(
                    20, incomplete="some_items_missing", metadata=metadata
                )
            }

    miner = make_miner()
    miner.register_enricher("inventory", "total", Partial())
    result = miner.collect(CollectionRequest("inventory", include=["total"]))
    metadata["items"][0]["state"] = "changed"
    metadata["items"].clear()
    assert result.status is CollectionStatus.PARTIAL
    assert [record["total"] for record in result.records] == [20, 20]
    assert (
        result.manifest.enrichment_attempts[0].metadata["items"][0]["state"] == "public"
    )
    assert result.manifest.record_count == result.manifest.accepted_count == 2
    assert result.manifest.enriched_count == result.manifest.completed_enrichments == 0
    assert result.manifest.partial_enrichments == 2
