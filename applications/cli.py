"""Command line adapters for the six independent consumers."""

import argparse
from contextlib import nullcontext
from pathlib import Path

from mineflow import MineFlowError, Miner

from . import (
    commit_analytics,
    demo,
    gof_research,
    issue_analytics,
    release_analytics,
    repository_churn,
    traceability,
)
from .gof_research.artifacts import read_json, review_artifacts

ANALYTICS = (
    "commit_analytics",
    "repository_churn",
    "issue_analytics",
    "release_analytics",
    "traceability",
)


def _output(result, destination):
    for path in result.export(destination):
        print(path)
    print(
        f"{result.manifest.request.resource} {result.status.value} {len(result.records)}"
    )
    return int(result.status.value in ("partial", "failed"))


def _analytics(name, args, test):
    if test:
        path, base, sha, _, end = test
        repository, github = demo.REPOSITORY, demo.github(sha)
        local = Miner.from_git(path, repository=repository, ref=end)
    else:
        path, base, sha = args.git, args.history_start, args.sha
        repository = args.repository or "local-repository"
        github = (
            Miner.from_github(repository)
            if name.startswith(("issue", "release", "trace"))
            else None
        )
        local = (
            Miner.from_git(path, repository=repository, ref=args.ref) if path else None
        )
    period = {"start": args.start, "end": args.end}
    if name == "commit_analytics" and local:
        return commit_analytics.run(local, **period)
    if name == "repository_churn" and local:
        return repository_churn.run(
            local,
            path=path,
            paths=args.path or (["subject.py"] if test else []),
            repository=repository,
            history_start=base,
            **period,
        )
    if name == "issue_analytics":
        return issue_analytics.run(
            github,
            comments_for=args.number or ([9] if test else []),
            state=args.state,
            **period,
        )
    if name == "release_analytics":
        return release_analytics.run(github, **period)
    if name == "traceability" and sha:
        return traceability.run(
            github, sha=sha, local=local, repository=repository, **period
        )
    raise ValueError("Informe o repositório Git local ou SHA exigido pelo comando.")


def _attach_documentary(decisions, criteria, execution_id):
    match = next(
        (row for row in decisions if row["candidate_id"] == criteria["candidate_id"]),
        None,
    )
    if (
        match is None
        or match["sha"] != criteria["sha"]
        or match["repository"] != criteria["repository"]
        or match["execution_id"] != criteria["candidate_execution_id"]
        or "documentary_execution_id" in match
    ):
        raise ValueError("Artefato documental incompatível ou duplicado.")
    match["pull_requests"] = criteria["associated_pull_requests"]
    match["documentary_execution_id"] = execution_id


def _collect_science(directory, *, git, repository, ref, **options):
    if not all(isinstance(value, str) and value for value in (git, repository, ref)):
        raise ValueError("A coleta exige repositório, caminho local e revisão.")
    miner = Miner.from_git(git, repository=repository, ref=ref)
    source, candidates = gof_research.collect(miner, **options)
    candidates.export_manifest(directory / "manifest.json")
    return max(
        _output(source, directory / "snapshots.json"),
        _output(candidates, directory / "candidates.json"),
    )


def _science_batch(directory, filename):
    entries = read_json(filename)
    if not isinstance(entries, list) or not entries:
        raise ValueError("A configuração deve conter uma lista de repositórios.")
    required = {"git", "repository", "ref"}
    allowed = required | {
        "paths",
        "languages",
        "exclude_paths",
        "start",
        "end",
        "eligibility_note",
    }
    if any(
        not isinstance(item, dict) or not required <= item.keys() <= allowed
        for item in entries
    ):
        raise ValueError("Configuração de repositório inválida.")
    statuses = []
    for index, item in enumerate(entries, 1):
        destination = directory / f"repository-{index:03d}"
        destination.mkdir()
        statuses.append(_collect_science(destination, **item))
    return max(statuses)


def _science(args, test):
    directory = Path(args.output)
    if test:
        directory.mkdir(exist_ok=True)
        path, _, sha, _, final = test
        miner = Miner.from_git(path, repository=demo.REPOSITORY, ref=final)
        snapshots, result = gof_research.collect(miner, paths=args.path, synthetic=True)
        candidates = result.records
        selected = next(
            row
            for row in candidates
            if row["sha"] == sha and row["classification"] == "candidate_introduction"
        )
        reviews = [
            {
                "candidate_id": selected["candidate_id"],
                "reviewer": "synthetic-reviewer",
                "decision": "confirmed_introduction",
                "event_category": "synthetic_structure",
                "justification": "Decisão ilustrativa sobre a fixture.",
                "before_evidence": "subject.py antes da alteração",
                "after_evidence": "subject.py após a alteração",
                "motivations": [
                    {
                        "kind": "explicit_documentation",
                        "source": "fixture issue #9",
                        "excerpt": "Explicit request in fixture.",
                        "justification": "Exemplo sintético de codificação.",
                    }
                ],
            }
        ]
        bundled = gof_research.documentary(demo.github(sha), selected, local_path=path)
        decisions = gof_research.consolidate(candidates, reviews)
        _attach_documentary(
            decisions,
            bundled.manifest.source_metadata["criteria"],
            str(bundled.manifest.execution_id),
        )
        confirmed = next(
            row for row in decisions if row["candidate_id"] == selected["candidate_id"]
        )
        history = gof_research.follow(
            path,
            confirmed,
            end=final,
            observations={
                final: {
                    "state": "absent",
                    "reviewer": "synthetic-reviewer",
                    "justification": "Remoção na fixture.",
                    "evidence": "Comparação dos snapshots posteriores.",
                }
            },
        )
        statuses = [
            _output(item, directory / f"{name}.json")
            for name, item in (
                ("snapshots", snapshots),
                ("candidates", result),
                ("rq3-evidence", bundled),
                ("rq2-observations", history),
            )
        ]
        manifest = result.export_manifest(directory / "manifest.json")
        review_artifacts(
            directory,
            decisions,
            collection_manifest=read_json(manifest, mineflow=True),
            dataset="synthetic",
        )
        return max(statuses)

    if args.phase == "collect":
        if args.config:
            return _science_batch(directory, args.config)
        return _collect_science(
            directory,
            git=args.git,
            repository=args.repository,
            ref=args.ref,
            start=args.start,
            end=args.end,
            paths=args.path,
            exclude_paths=args.exclude_path,
            languages=tuple(args.language) if args.language else ("python",),
            eligibility_note=args.eligibility_note,
        )
    if not args.candidates:
        raise ValueError("Informe --candidates com o artefato da fase anterior.")
    document = read_json(args.candidates, mineflow=True)
    if args.phase == "review":
        decisions = gof_research.consolidate(
            document["records"], read_json(args.reviews)
        )
        for path in args.documentary:
            documentary_manifest = read_json(path, mineflow=True)["manifest"]
            _attach_documentary(
                decisions,
                documentary_manifest["source_metadata"]["criteria"],
                documentary_manifest["execution_id"],
            )
        totals = review_artifacts(
            directory,
            decisions,
            collection_manifest=document["manifest"],
            dataset=document["manifest"]["source_metadata"]["criteria"]["dataset"],
        )
        print(totals)
        return 0
    selected = next(
        (
            row
            for row in document["records"]
            if row["candidate_id"] == args.candidate_id
        ),
        None,
    )
    if selected is None:
        raise ValueError("Identificador de candidato desconhecido.")
    if args.phase == "documentary":
        result = gof_research.documentary(
            Miner.from_github(selected["repository"]),
            selected,
            local_path=args.git,
            months=args.months,
            days=args.days,
        )
        return _output(result, directory / "rq3-evidence.json")
    if args.phase == "follow" and args.git and args.ref and args.observations:
        result = gof_research.follow(
            args.git,
            selected,
            end=args.ref,
            observations=read_json(args.observations),
            end_path=args.end_path,
        )
        return _output(result, directory / "rq2-observations.json")
    raise ValueError("A observação exige --git, --ref e --observations.")


def main(name, argv=None):
    parser = argparse.ArgumentParser(prog=f"python -m applications.{name}")
    parser.add_argument(
        "--demo", action="store_true", help="Usa dados sintéticos offline."
    )
    parser.add_argument(
        "--output", required=True, help="Arquivo JSON/CSV ou diretório da pesquisa."
    )
    parser.add_argument("--git", help="Caminho de um repositório Git local.")
    parser.add_argument(
        "--repository", help="Identidade pública proprietário/repositório."
    )
    parser.add_argument("--ref", help="Revisão Git.")
    parser.add_argument("--start", help="Início temporal inclusivo com fuso.")
    parser.add_argument("--end", help="Fim temporal exclusivo com fuso.")
    parser.add_argument(
        "--path", action="append", default=[], help="Caminho relativo no histórico."
    )
    if name == "gof_research":
        parser.add_argument(
            "--phase",
            default="collect",
            choices=("collect", "documentary", "review", "follow"),
        )
        parser.add_argument("--exclude-path", action="append", default=[])
        parser.add_argument(
            "--language", action="append", choices=gof_research.LANGUAGES
        )
        parser.add_argument(
            "--config", help="Lista JSON de repositórios da fase collect."
        )
        parser.add_argument("--candidates")
        parser.add_argument("--candidate-id")
        parser.add_argument("--reviews")
        parser.add_argument("--documentary", action="append", default=[])
        parser.add_argument("--observations")
        parser.add_argument("--end-path")
        parser.add_argument("--months", default=2, type=int)
        parser.add_argument("--days", type=int)
    else:
        parser.add_argument("--state", default="all", choices=("all", "open", "closed"))
        parser.add_argument("--history-start")
        parser.add_argument("--number", action="append", type=int)
        parser.add_argument("--sha")
        parser.set_defaults(ref="HEAD")
    args = parser.parse_args(argv)
    try:
        with demo.fixture() if args.demo else nullcontext() as test:
            if name == "gof_research":
                if args.phase == "review" and not args.demo and not args.reviews:
                    raise ValueError("A revisão exige --reviews.")
                return _science(args, test)
            return _output(_analytics(name, args, test), args.output)
    except (MineFlowError, ValueError, OSError, KeyError, TypeError):
        parser.error(
            "A execução falhou. Confira configuração, artefatos de entrada e destinos existentes."
        )
