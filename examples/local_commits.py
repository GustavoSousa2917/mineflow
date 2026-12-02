"""Collect basic commit metadata from a repository on disk."""

import argparse
import sys
from collections.abc import Sequence

from mineflow import CollectionRequest, CollectionStatus, ConfigurationError, Miner
from mineflow.collectors import CommitCollector
from mineflow.providers import LocalGitProvider

_FAILURE_MESSAGES = {
    "GitUnavailableError": "O executável Git não está disponível.",
    "GitTimeoutError": "Uma operação do Git excedeu o tempo limite.",
    "GitRepositoryError": "Informe o diretório raiz de um repositório Git legível.",
    "GitRevisionError": "A referência informada não pôde ser resolvida para um commit.",
    "GitHistoryError": "O histórico solicitado não pôde ser lido.",
    "CommitDataError": "Os dados de um commit não puderam ser interpretados.",
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Coleta commits de um repositório local."
    )
    parser.add_argument("path", help="Caminho do repositório")
    parser.add_argument("--ref", default="HEAD", help="Revisão inicial (padrão: HEAD)")
    parser.add_argument(
        "--timeout", type=float, default=30.0, help="Segundos por comando Git"
    )
    args = parser.parse_args(argv)

    try:
        provider = LocalGitProvider(args.path, ref=args.ref, timeout=args.timeout)
    except ConfigurationError:
        parser.error("Informe um caminho e um tempo limite positivo e finito.")
    miner = Miner(
        "local-repository", provider, collectors={"commits": CommitCollector()}
    )
    result = miner.collect(CollectionRequest("commits", fields=["sha", "subject"]))
    manifest = result.manifest
    print(f"Revisão: {manifest.revision or 'indisponível'}")
    print(f"Estado: {result.status.value} | Registros: {manifest.record_count}")
    if "shallow_history" in manifest.limitations:
        print("O repositório é shallow. O histórico está limitado ao trecho local.")
    for record in result.records[:5]:
        print(f"{record['sha']}  {record['subject']!r}")
    if manifest.failure is not None:
        message = _FAILURE_MESSAGES.get(
            manifest.failure.error_type, "Falha operacional."
        )
        print(message, file=sys.stderr)
    return int(result.status in (CollectionStatus.FAILED, CollectionStatus.PARTIAL))


if __name__ == "__main__":
    raise SystemExit(main())
