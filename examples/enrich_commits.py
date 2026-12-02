"""Show changed-file summaries for selected local commits."""

import argparse
import sys
from collections.abc import Sequence

from mineflow import CollectionRequest, CollectionStatus, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resume os arquivos alterados por commit."
    )
    parser.add_argument("path", help="Raiz do repositório Git local")
    parser.add_argument("--ref", default="HEAD", help="Revisão inicial")
    parser.add_argument("--prefix", default=None, help="Prefixo opcional do assunto")
    args = parser.parse_args(argv)

    miner = Miner(
        "local-repository",
        LocalGitProvider(args.path, ref=args.ref),
        collectors={"commits": CommitCollector()},
    )
    enricher = CommitEnricher()
    miner.register_enricher("commits", enricher.names, enricher)
    filters = (
        {"op": "startswith", "field": "subject", "value": args.prefix}
        if args.prefix is not None
        else None
    )
    result = miner.collect(
        CollectionRequest(
            "commits",
            fields=["sha", "subject", "diff", "changed_files"],
            filters=filters,
            include=enricher.names,
        )
    )
    manifest = result.manifest
    print(f"Revisão: {manifest.revision or 'indisponível'}")
    print(
        f"Estado: {result.status.value} | Registros: {manifest.record_count} | "
        f"Enriquecidos integralmente: {manifest.enriched_count}"
    )
    unavailable = {
        (attempt.record_index, attempt.name): attempt.unavailable
        for attempt in manifest.enrichment_attempts
        if attempt.unavailable is not None
    }
    for index, record in enumerate(result.records[:5]):
        print(f"{record['sha']}  {record['subject']!r}")
        if "diff" in record:
            print(f"  Patch disponível ({len(record['diff'].encode('utf-8'))} bytes).")
        else:
            print(f"  Patch indisponível ({unavailable[index, 'diff']}).")
        if "changed_files" in record:
            changes = record["changed_files"]
            print(f"  Arquivos modificados: {len(changes)}")
            for change in changes[:5]:
                print(
                    f"    {change['change_type']}: {change['new_path'] or change['old_path']!r}"
                )
        else:
            print(
                f"  Arquivos modificados indisponíveis ({unavailable[index, 'changed_files']})."
            )
    if manifest.failure is not None:
        print(
            f"Falha em {manifest.failure.stage}: {manifest.failure.error_type}",
            file=sys.stderr,
        )
    return int(result.status in (CollectionStatus.FAILED, CollectionStatus.PARTIAL))


if __name__ == "__main__":
    raise SystemExit(main())
