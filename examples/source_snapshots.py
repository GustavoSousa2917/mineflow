"""Summarize historical text retrieval for selected local Git changes."""

import argparse
from collections.abc import Sequence

from mineflow import CollectionRequest, CollectionStatus, ConfigurationError, Miner
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resume conteúdos históricos de arquivos."
    )
    parser.add_argument("path", help="Raiz do repositório Git local")
    parser.add_argument("--ref", default="HEAD", help="Revisão inicial")
    parser.add_argument("--prefix", help="Prefixo opcional do assunto")
    parser.add_argument(
        "--extension", action="append", default=[], help="Sufixo, por exemplo .py"
    )
    parser.add_argument(
        "--max-blob-bytes", type=int, default=1024 * 1024, help="Limite por blob"
    )
    parser.add_argument(
        "--show-content", action="store_true", help="Exibe texto histórico integral"
    )
    args = parser.parse_args(argv)
    try:
        enricher = CommitEnricher(
            source_extensions=args.extension, max_blob_bytes=args.max_blob_bytes
        )
        provider = LocalGitProvider(args.path, ref=args.ref)
    except ConfigurationError:
        parser.error("Informe caminho, sufixos iniciados por ponto e limite positivo.")

    miner = Miner(
        "local-repository", provider, collectors={"commits": CommitCollector()}
    )
    includes = ("source_before", "source_after")
    miner.register_enricher("commits", enricher.names, enricher)
    filters = (
        {"op": "startswith", "field": "subject", "value": args.prefix}
        if args.prefix is not None
        else None
    )
    result = miner.collect(
        CollectionRequest(
            "commits", fields=("sha", *includes), filters=filters, include=includes
        )
    )
    manifest = result.manifest
    print(f"Revisão: {manifest.revision or 'indisponível'}")
    print(f"Estado: {result.status.value} | Registros: {manifest.record_count}")
    failures = {
        (item.record_index, item.name): item.unavailable
        for item in manifest.enrichment_attempts
        if item.unavailable is not None
    }
    for index, record in enumerate(result.records[:5]):
        print(record["sha"])
        for side in includes:
            if side not in record:
                print(f"  {side}: indisponível ({failures[index, side]})")
                continue
            for snapshot in record[side][:10]:
                path = snapshot["path"] or snapshot["old_path"] or snapshot["new_path"]
                size = snapshot["size_bytes"]
                state = snapshot["state"]
                reason = snapshot["reason"]
                print(
                    f"  {side} {path!r}: {state}, {size if size is not None else '?'} bytes"
                )
                if reason is not None:
                    print(f"    motivo: {reason}")
                if args.show_content and state == "available":
                    print(snapshot["content"])
    if manifest.failure is not None:
        print(f"Falha em {manifest.failure.stage}: {manifest.failure.error_type}")
    return int(result.status in (CollectionStatus.PARTIAL, CollectionStatus.FAILED))


if __name__ == "__main__":
    raise SystemExit(main())
