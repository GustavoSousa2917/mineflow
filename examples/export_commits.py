"""Export a filtered, enriched local Git collection without printing its contents."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    ConfigurationError,
    CSVExporter,
    ExportError,
    Miner,
)
from mineflow.collectors import CommitCollector
from mineflow.enrichers import CommitEnricher
from mineflow.providers import LocalGitProvider


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exporta commits locais com manifesto."
    )
    parser.add_argument("path", help="Raiz do repositório Git local")
    parser.add_argument(
        "output", type=Path, help="Arquivo de saída em um diretório existente"
    )
    parser.add_argument("--ref", default="HEAD", help="Revisão inicial")
    parser.add_argument("--prefix", help="Prefixo opcional do assunto")
    parser.add_argument("--format", choices=("json", "csv"), help="Formato de saída")
    parser.add_argument(
        "--interchange", action="store_true", help="CSV para intercâmbio"
    )
    parser.add_argument(
        "--max-blob-bytes", type=int, default=1024 * 1024, help="Limite por blob"
    )
    args = parser.parse_args(argv)
    selected = args.format or args.output.suffix.lower().removeprefix(".")
    if args.interchange and selected != "csv":
        parser.error("--interchange requer CSV.")

    try:
        provider = LocalGitProvider(args.path, ref=args.ref)
        enricher = CommitEnricher(max_blob_bytes=args.max_blob_bytes)
    except ConfigurationError:
        parser.error("Informe um caminho e um limite de blob positivo.")

    miner = Miner(
        "local-repository", provider, collectors={"commits": CommitCollector()}
    )
    miner.register_enricher("commits", enricher.names, enricher)
    filters = (
        {"op": "startswith", "field": "subject", "value": args.prefix}
        if args.prefix is not None
        else None
    )
    result = miner.collect(
        CollectionRequest(
            "commits",
            fields=("sha", "subject", *enricher.names),
            filters=filters,
            include=enricher.names,
        )
    )
    print(f"Estado: {result.status.value} | Registros: {result.manifest.record_count}")
    try:
        if args.interchange:
            paths = result.export(args.output, exporter=CSVExporter(mode="interchange"))
        else:
            paths = result.export(args.output, format=args.format)
    except ExportError as error:
        print(f"Falha de exportação: {error}", file=sys.stderr)
        for path in error.published_paths:
            print(f"Publicado antes da falha: {path}", file=sys.stderr)
        return 2

    for path in paths:
        print(path)
    if result.manifest.failure is not None:
        print(
            f"Falha de coleta registrada no manifesto ({result.manifest.failure.stage})."
        )
    return int(result.status in (CollectionStatus.PARTIAL, CollectionStatus.FAILED))


if __name__ == "__main__":
    raise SystemExit(main())
