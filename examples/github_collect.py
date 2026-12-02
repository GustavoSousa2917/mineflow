"""Collect one GitHub resource and optionally export it, with an offline demonstration."""

import argparse
import json
from urllib.parse import parse_qs, urlsplit

from mineflow import (
    CollectionRequest,
    CollectionStatus,
    ConfigurationError,
    ExportError,
    InvalidRequestError,
    Miner,
)
from mineflow.collectors import github_collectors
from mineflow.enrichers import GitHubCommitEnricher
from mineflow.http import HTTPResponse
from mineflow.providers import GitHubProvider

_FIXTURE_SHA = "a" * 40


def fixture_transport(url, headers, timeout, max_bytes, /):
    """Simulate GitHub using public synthetic data and no network."""
    parts = urlsplit(url)
    route = parts.path.split("/")[4:]
    if route == ["commits"]:
        if parse_qs(parts.query).get("per_page") == ["1"]:
            payload = [{"sha": _FIXTURE_SHA}]
        else:
            payload = [
                {
                    "sha": _FIXTURE_SHA,
                    "commit": {"message": "refactor: demonstração"},
                    "parents": [],
                }
            ]
    elif route == ["commits", _FIXTURE_SHA]:
        payload = {
            "sha": _FIXTURE_SHA,
            "files": [{"filename": "demo.py", "status": "modified", "additions": 1}],
        }
    elif route == ["commits", _FIXTURE_SHA, "pulls"]:
        payload = [{"id": 2, "number": 2, "title": "PR sintético"}]
    elif route == ["pulls", "2", "commits"]:
        payload = [{"sha": _FIXTURE_SHA, "commit": {"message": "Commit sintético"}}]
    elif route == ["contributors"]:
        payload = [{"login": "demo", "contributions": 1}]
    elif route == ["issues"]:
        payload = [
            {
                "id": 1,
                "number": 1,
                "title": "Issue sintética",
                "state": "open",
                "body": None,
            }
        ]
    elif route == ["pulls"]:
        payload = [{"id": 2, "number": 2, "title": "PR sintético", "state": "closed"}]
    elif route == ["releases"]:
        payload = [{"id": 3, "tag_name": "demo", "name": "Release sintética"}]
    elif route in (["tags"], ["branches"]):
        payload = [{"name": "demo", "commit": {"sha": _FIXTURE_SHA}}]
    elif len(route) == 2 and route[0] == "issues":
        payload = {"number": int(route[1])}
        if payload["number"] == 2:
            payload["pull_request"] = {}
    else:
        payload = [{"id": 4, "body": "Comentário sintético"}]
    return HTTPResponse(
        200, {"content-type": "application/json"}, json.dumps(payload).encode()
    )


def main(argv=None):
    collectors = github_collectors()
    parser = argparse.ArgumentParser(
        description="Coleta e exporta recursos GitHub com MineFlow."
    )
    parser.add_argument("repository", help="Proprietário/repositório")
    parser.add_argument("resource", choices=collectors)
    parser.add_argument("--ref", help="Referência para coleta de commits")
    parser.add_argument(
        "--number", type=int, help="Número da issue ou do PR para comentários"
    )
    parser.add_argument("--sha", help="SHA completo para PRs associados")
    parser.add_argument("--endpoint", help="Rota exata para o recurso raw")
    parser.add_argument("--state", choices=("open", "closed", "all"))
    parser.add_argument("--prefix", help="Prefixo do assunto dos commits")
    parser.add_argument(
        "--files", action="store_true", help="Inclui arquivos modificados em commits"
    )
    parser.add_argument("--output", help="Destino JSON ou CSV em diretório existente")
    parser.add_argument(
        "--offline-demo",
        action="store_true",
        help="Usa dados sintéticos e ignora GITHUB_TOKEN",
    )
    args = parser.parse_args(argv)
    if args.repository.count("/") != 1:
        parser.error("Informe proprietário/repositório.")
    if (args.prefix is not None or args.files) and args.resource != "commits":
        parser.error("--prefix e --files se aplicam a commits.")
    if (args.endpoint is not None) != (args.resource == "raw"):
        parser.error("--endpoint é obrigatório e exclusivo para raw.")
    if (args.sha is not None) != (args.resource == "commit_pull_requests"):
        parser.error("--sha é obrigatório e exclusivo para commit_pull_requests.")
    owner, repo = args.repository.split("/")
    try:
        provider = GitHubProvider(
            owner,
            repo,
            ref=args.ref,
            raw_routes=[args.endpoint] if args.endpoint is not None else (),
            use_env_token=not args.offline_demo,
            transport=fixture_transport if args.offline_demo else None,
        )
        miner = Miner(provider.repository, provider, collectors=collectors)
        if args.files:
            miner.register_enricher("commits", "changed_files", GitHubCommitEnricher())
        filters = (
            {"op": "startswith", "field": "subject", "value": args.prefix}
            if args.prefix is not None
            else None
        )
        parameters = {
            key: value
            for key, value in (
                ("number", args.number),
                ("state", args.state),
                ("endpoint", args.endpoint),
                ("sha", args.sha),
            )
            if value is not None
        }
        fields = (
            ("sha", "subject", "changed_files")
            if args.files
            else ("sha", "subject")
            if args.resource == "commits"
            else None
        )
        result = miner.collect(
            CollectionRequest(
                args.resource,
                fields=fields,
                filters=filters,
                include=["changed_files"] if args.files else (),
                parameters=parameters,
            )
        )
    except (ConfigurationError, InvalidRequestError):
        parser.error("Verifique a configuração e os parâmetros deste recurso.")
    print(f"Estado: {result.status.value} | Registros: {result.manifest.record_count}")
    if result.manifest.revision:
        print(f"Revisão: {result.manifest.revision}")
    if result.manifest.failure:
        print(f"Falha registrada: {result.manifest.failure.error_type}")
    if args.output:
        try:
            outputs = result.export(args.output)
        except ExportError as error:
            print(f"Falha de exportação: {error}")
            for path in error.published_paths:
                print(path)
            return 2
        for path in outputs:
            print(path)
    return int(result.status in (CollectionStatus.FAILED, CollectionStatus.PARTIAL))


if __name__ == "__main__":
    raise SystemExit(main())
