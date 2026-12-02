"""Run a collection with an in-memory provider and a custom collector."""

import argparse
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from mineflow import (
    CollectionContext,
    CollectionRequest,
    Enrichment,
    Miner,
    OperationalError,
    Provider,
)


class MemoryProvider:
    name = "memory"

    def __init__(self) -> None:
        self._records = {"demo": ({"name": "v0.1.0", "draft": False},)}

    def resolve(self, repository: str, /) -> str:
        if repository not in self._records:
            raise OperationalError("Repository unavailable.")
        return "snapshot-1"

    def releases(self, repository: str) -> Iterable[Mapping[str, object]]:
        return self._records[repository]


class ReleaseCollector:
    def collect(
        self, context: CollectionContext, provider: Provider, /
    ) -> Iterable[Mapping[str, object]]:
        if not isinstance(provider, MemoryProvider):
            raise TypeError("ReleaseCollector requires MemoryProvider.")
        yield from provider.releases(context.repository)


class ReleaseStage:
    def enrich(
        self,
        context: CollectionContext,
        provider: Provider,
        record: Mapping[str, object],
        include: tuple[str, ...],
        /,
    ) -> Mapping[str, Enrichment]:
        stage = "draft" if record["draft"] else "published"
        return {
            "stage": Enrichment(stage, policy="draft_flag", reference=context.revision)
        }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Coleta e exporta releases sintéticas."
    )
    parser.add_argument("--output", type=Path, help="Destino JSON ou CSV opcional")
    args = parser.parse_args(argv)
    miner = Miner("demo", MemoryProvider(), collectors={"releases": ReleaseCollector()})
    miner.register_enricher("releases", "stage", ReleaseStage())
    result = miner.collect(
        CollectionRequest("releases", fields=["name", "stage"], include=["stage"])
    )
    print(f"{result.status.value}: {result.manifest.record_count} record(s)")
    print(f"Revision: {result.manifest.revision}")
    for record in result.records:
        print(dict(record))
    if args.output is not None:
        for path in result.export(args.output):
            print(path)


if __name__ == "__main__":
    main()
