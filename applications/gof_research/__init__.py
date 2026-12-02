"""Human-reviewed GoF research phases built on the public MineFlow API."""

import calendar
import hashlib
import json
import re
from base64 import b64decode
from collections.abc import Mapping
from datetime import timedelta
from pathlib import PurePosixPath

from mineflow import Miner, Observation, file_history, observe_history

from ..common import instant, report, window
from ..documentary import run as trace
from .detectors import analyze, observer_signals

LANGUAGES = {
    "python": (".py",),
    "java": (".java",),
    "javascript": (".js", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx"),
    "csharp": (".cs",),
    "cpp": (".cpp", ".cc", ".hpp"),
    "c": (".c", ".h"),
}
_FULL_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_PATTERNS = re.compile(
    r"\b(Observer|Singleton|Factory Method|Abstract Factory)\b", re.I
)
_DECISIONS = {
    "confirmed_introduction",
    "modified",
    "removed",
    "inconclusive",
    "rejected",
    "excluded",
}
_MOTIVATIONS = {
    "explicit_documentation",
    "related_reference",
    "temporal_association",
    "researcher_interpretation",
    "insufficient_evidence",
}


def _identifier(repo, sha, old, new, pattern, component):
    key = json.dumps([repo, sha, old, new, pattern, component], ensure_ascii=True)
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def _read_path(value):
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping) and value.get("$mineflow") == "surrogateescape":
        return b64decode(value["base64"], validate=True).decode(
            "utf-8", "surrogateescape"
        )
    if value is not None:
        raise ValueError("Caminho inválido no artefato.")
    return None


def _candidate(
    repo,
    row,
    change,
    index,
    *,
    pattern=None,
    component=None,
    kind,
    state,
    before=None,
    after=None,
    reason=None,
):
    old, new = change.get("old_path"), change.get("new_path")
    return {
        "candidate_id": _identifier(repo, row["sha"], old, new, pattern, component),
        "repository": repo,
        "sha": row["sha"],
        "date": row.get("committed_at"),
        "message": row.get("message"),
        "pattern": pattern,
        "component": component,
        "old_path": old,
        "new_path": new,
        "change_index": index,
        "change_type": change.get("change_type"),
        "classification": kind,
        "selection_state": state,
        "validation_state": "unreviewed",
        "before_lines": before,
        "after_lines": after,
        "reason": reason,
    }


def collect(
    miner,
    *,
    start=None,
    end=None,
    paths=(),
    languages=("python",),
    exclude_paths=(),
    detectors=(observer_signals,),
    synthetic=False,
    eligibility_note=None,
):
    """Freeze the local revision and prepare reviewable structural candidates."""
    if not languages or set(languages) - LANGUAGES.keys():
        raise ValueError("Selecione linguagens reconhecidas pela aplicação.")
    extensions = {suffix for language in languages for suffix in LANGUAGES[language]}
    if any(not isinstance(item, str) or not item for item in (*paths, *exclude_paths)):
        raise ValueError("Use caminhos relativos não vazios na seleção.")
    if eligibility_note is not None and not _text(eligibility_note):
        raise ValueError("A nota de elegibilidade deve ser textual.")
    date_filter = window("committed_at", start, end)
    prefix = {"op": "startswith", "field": "message", "value": "refactor:"}
    filters = {"op": "and", "args": [prefix, date_filter]} if date_filter else prefix
    source = miner.collect(
        "commits",
        filters=filters,
        include=["changed_files", "diff", "source_before", "source_after"],
        fields=[
            "sha",
            "message",
            "committed_at",
            "changed_files",
            "diff",
            "source_before",
            "source_after",
        ],
    )
    repo = source.manifest.repository
    rows = []
    for row in source.records:
        message = row.get("message") or ""
        for pattern in dict.fromkeys(
            match.group().title() for match in _PATTERNS.finditer(message)
        ):
            rows.append(
                _candidate(
                    repo,
                    row,
                    {},
                    None,
                    pattern=pattern,
                    kind="textual_mention",
                    state="pending",
                )
            )
        changes = row.get("changed_files")
        if not changes:
            rows.append(
                _candidate(
                    repo,
                    row,
                    {},
                    None,
                    kind="insufficient_evidence",
                    state="unavailable" if changes is None else "pending",
                    reason="changes_unavailable"
                    if changes is None
                    else "empty_change_set",
                )
            )
            continue
        before = {item["change_index"]: item for item in row.get("source_before") or ()}
        after = {item["change_index"]: item for item in row.get("source_after") or ()}
        for index, change in enumerate(changes):
            names = {p for p in (change.get("old_path"), change.get("new_path")) if p}
            suffixes = {PurePosixPath(p).suffix for p in names}
            if (
                not suffixes.intersection(extensions)
                or names.intersection(exclude_paths)
                or (paths and not names.intersection(paths))
            ):
                rows.append(
                    _candidate(
                        repo,
                        row,
                        change,
                        index,
                        kind="not_analyzed",
                        state="excluded",
                        reason="configured_path_selection",
                    )
                )
                continue
            if "python" not in languages or ".py" not in suffixes:
                rows.append(
                    _candidate(
                        repo,
                        row,
                        change,
                        index,
                        kind="manual_review",
                        state="pending",
                        reason="language_without_builtin_detector",
                    )
                )
                continue
            prior = analyze(before.get(index), detectors)
            later = analyze(after.get(index), detectors)
            if prior is None or later is None:
                rows.append(
                    _candidate(
                        repo,
                        row,
                        change,
                        index,
                        kind="insufficient_evidence",
                        state="unavailable",
                        reason="snapshot_or_parse_unavailable",
                    )
                )
                continue
            keys = prior.keys() | later.keys()
            if not keys:
                rows.append(
                    _candidate(
                        repo,
                        row,
                        change,
                        index,
                        kind="manual_review",
                        state="pending",
                        reason="no_structural_signal",
                    )
                )
            for pattern, component in sorted(keys):
                key = (pattern, component)
                if key not in prior:
                    kind = "candidate_introduction"
                elif key not in later:
                    kind = "candidate_removal"
                elif before[index].get("blob") == after[index].get("blob"):
                    kind = "unchanged_signal"
                else:
                    kind = "existing_structural_signal"
                rows.append(
                    _candidate(
                        repo,
                        row,
                        change,
                        index,
                        pattern=pattern,
                        component=component,
                        kind=kind,
                        state="included",
                        before=prior.get(key),
                        after=later.get(key),
                    )
                )
    snapshot_index = {
        (record["sha"], side, snapshot["change_index"]): snapshot["blob"]
        for record in source.records
        for side in ("source_before", "source_after")
        for snapshot in record.get(side) or ()
    }
    rows = [
        {
            **row,
            "execution_id": str(source.manifest.execution_id),
            "dataset": "synthetic" if synthetic else "preliminary",
            "before_blob": snapshot_index.get(
                (row["sha"], "source_before", row["change_index"])
            ),
            "after_blob": snapshot_index.get(
                (row["sha"], "source_after", row["change_index"])
            ),
        }
        for row in rows
    ]
    candidates = report(
        "gof_candidates",
        rows,
        source,
        prefix="refactor:",
        paths=tuple(paths),
        excluded_paths=tuple(exclude_paths),
        languages=tuple(languages),
        start=start,
        end=end,
        dataset="synthetic" if synthetic else "preliminary",
        methodology="exclusion_policy_pending_researcher_approval",
        eligibility_note=eligibility_note,
    )
    return source, candidates


def consolidate(candidates, reviews):
    """Keep independent review records and require explicit consensus on divergence."""
    if not isinstance(reviews, (list, tuple)):
        raise ValueError("Forneça uma lista de revisões.")
    by_id = {
        row["candidate_id"]: {
            **row,
            "old_path": _read_path(row.get("old_path")),
            "new_path": _read_path(row.get("new_path")),
        }
        for row in candidates
    }
    if len(by_id) != len(candidates):
        raise ValueError("Identificadores de candidatos duplicados.")
    by_candidate = {}
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError("Revisão deve ser um objeto.")
        cid, reviewer, decision = (
            review.get(key) for key in ("candidate_id", "reviewer", "decision")
        )
        if (
            not _text(cid)
            or cid not in by_id
            or not _text(reviewer)
            or not _text(decision)
            or decision not in _DECISIONS
            or not _text(review.get("justification"))
            or type(review.get("consensus", False)) is not bool
            or ("entity_path" in review and not _text(review["entity_path"]))
        ):
            raise ValueError("Revisão inválida ou candidato desconhecido.")
        entries = by_candidate.setdefault(cid, {})
        if reviewer in entries:
            raise ValueError(
                "Revisões independentes precisam de identificadores distintos."
            )
        if decision == "confirmed_introduction" and not (
            _text(review.get("pattern") or by_id[cid]["pattern"])
            and _text(review.get("before_evidence"))
            and _text(review.get("after_evidence"))
            and _text(review.get("event_category"))
            and (by_id[cid].get("new_path") or _text(review.get("entity_path")))
            and (
                by_id[cid].get("selection_state") != "excluded"
                or _text(review.get("exclusion_override"))
            )
        ):
            raise ValueError(
                "Confirmação exige padrão, entidade, categoria e evidências dos dois lados."
            )
        motivations = review.get("motivations", [])
        if not isinstance(motivations, list):
            raise ValueError("Motivações devem formar uma lista.")
        for motivation in motivations:
            if (
                not isinstance(motivation, dict)
                or not _text(motivation.get("kind"))
                or motivation["kind"] not in _MOTIVATIONS
                or not _text(motivation.get("justification"))
                or (
                    motivation["kind"] != "insufficient_evidence"
                    and not (
                        _text(motivation.get("source"))
                        and _text(motivation.get("excerpt"))
                    )
                )
            ):
                raise ValueError(
                    "Motivação exige classe, justificativa e evidência rastreável."
                )
        entries[reviewer] = dict(review)

    output = []
    for cid, candidate in by_id.items():
        entries = list(by_candidate.get(cid, {}).values())
        independent = [item for item in entries if not item.get("consensus")]
        consensus = [item for item in entries if item.get("consensus")]
        if len(consensus) > 1 or (consensus and len(independent) < 2):
            raise ValueError("Consenso explícito requer duas revisões independentes.")
        verdicts = {
            (
                entry["decision"],
                entry.get("pattern") or candidate["pattern"],
                entry["event_category"],
                entry.get("entity_path") or candidate["new_path"],
            )
            if entry["decision"] == "confirmed_introduction"
            else (entry["decision"],)
            for entry in independent
        }
        selected = (
            consensus[0]
            if consensus
            else independent[0]
            if len(verdicts) == 1
            else None
        )
        state = (
            selected["decision"]
            if selected
            else ("divergent" if entries else "unreviewed")
        )
        output.append(
            {
                **candidate,
                "validation_state": state,
                "reviews": entries,
                "resolved_review": selected,
                "confirmed_pattern": (selected.get("pattern") or candidate["pattern"])
                if state == "confirmed_introduction"
                else None,
            }
        )
    return output


def _text(value):
    return type(value) is str and bool(value.strip())


def motivation_window(date, *, months=2, days=None):
    ending = instant(date)
    if ending is None:
        raise ValueError("Data do commit indisponível.")
    if days is not None:
        if type(days) is not int or days <= 0:
            raise ValueError("Quantidade de dias deve ser positiva.")
        starting = ending - timedelta(days=days)
    else:
        if type(months) is not int or not 1 <= months <= 120:
            raise ValueError("Quantidade de meses fora do intervalo suportado.")
        year, month = divmod(ending.year * 12 + ending.month - 1 - months, 12)
        month += 1
        starting = ending.replace(
            year=year,
            month=month,
            day=min(ending.day, calendar.monthrange(year, month)[1]),
        )
    return starting.isoformat(), ending.isoformat()


def documentary(github, candidate, *, local_path=None, months=2, days=None):
    """Gather documentary evidence without assigning motives."""
    start = end = None
    if instant(candidate.get("date")) is not None:
        start, end = motivation_window(candidate["date"], months=months, days=days)
    local = (
        Miner.from_git(
            local_path, repository=candidate["repository"], ref=candidate["sha"]
        )
        if local_path is not None
        else None
    )
    evidence = trace(
        github,
        sha=candidate["sha"],
        local=local,
        repository=candidate["repository"],
        start=start,
        end=end,
        commit_text=candidate.get("message"),
    )
    pairs = [
        entry["record"]
        for entry in evidence.records
        if evidence.manifest.source_metadata["inputs"][
            entry["source_index"]
        ].request.resource
        == "commit_pull_requests"
    ]
    return report(
        "gof_rq3_evidence",
        [
            {"candidate_id": candidate["candidate_id"], **entry}
            for entry in evidence.records
        ],
        evidence,
        candidate_id=candidate["candidate_id"],
        repository=candidate["repository"],
        sha=candidate["sha"],
        candidate_execution_id=candidate.get("execution_id"),
        dataset=candidate.get("dataset", "preliminary"),
        interval_policy="fixed_days"
        if days is not None
        else "calendar_months_utc_pending_approval",
        start=start,
        end=end,
        date_unavailable=start is None,
        associated_pull_requests=tuple(row["pull_request_number"] for row in pairs),
    )


def follow(path, candidate, *, end, observations, end_path=None, max_commits=10000):
    """Evaluate reviewer-supplied presence and absence on a fixed first-parent interval."""
    if not isinstance(end, str) or not _FULL_SHA.fullmatch(end):
        raise ValueError("Informe o SHA completo da revisão final.")
    if not isinstance(observations, Mapping) or any(
        not isinstance(sha, str) or not _FULL_SHA.fullmatch(sha) for sha in observations
    ):
        raise ValueError("As observações devem ser indexadas por SHAs completos.")
    if candidate["validation_state"] != "confirmed_introduction":
        raise ValueError("RQ2 requer uma introdução confirmada.")
    review = candidate.get("resolved_review") or {}
    tracked = _read_path(review.get("entity_path") or candidate.get("new_path"))
    if tracked is None:
        raise ValueError("Entidade confirmada sem caminho observável.")
    initial_sha = candidate["sha"]
    history = file_history(
        path,
        end_path or tracked,
        start=initial_sha,
        end=end,
        repository=candidate["repository"],
        max_commits=max_commits,
        include=["source_before", "source_after"],
    )
    # Confirmed introduction anchors presence. Later changes require explicit coding.
    observed_scope = report(
        "gof_observation_scope",
        [
            {"sha": initial_sha, "committed_at": candidate.get("date")},
            *reversed(history.records),
        ],
        history,
        candidate_id=candidate["candidate_id"],
    )

    def coding(record):
        if record["sha"] == initial_sha:
            return Observation("present")
        item = observations.get(record["sha"])
        if item is None:
            return Observation("unavailable")
        if (
            not isinstance(item, dict)
            or item.get("state") not in ("present", "absent", "unavailable")
            or not _text(item.get("justification"))
            or not _text(item.get("reviewer"))
            or (item["state"] != "unavailable" and not _text(item.get("evidence")))
        ):
            raise ValueError(
                "Observação exige estado, revisor, justificativa e evidência quando conclusiva."
            )
        return Observation(
            item["state"], "confirmed_absence" if item["state"] == "absent" else None
        )

    trajectory = observe_history(
        observed_scope, coding, entity=tracked, newest_first=False
    )
    by_sha = {item["sha"]: item for item in observed_scope.records}
    rows = [
        {
            **item,
            "date": by_sha[item["sha"]].get("committed_at"),
            "change_evidence": by_sha[item["sha"]]
            if item["sha"] != initial_sha
            else None,
            "assessment": observations.get(item["sha"])
            if item["sha"] != initial_sha
            else review,
        }
        for item in trajectory.records
    ]
    last = next((item for item in reversed(rows) if item["state"] == "present"), None)
    absent = next((item for item in rows if item["state"] == "absent"), None)
    began = instant(candidate.get("date"))

    def elapsed(row):
        later = instant(row.get("date")) if row else None
        return (
            (later - began).total_seconds()
            if later and began and later >= began
            else None
        )

    summary = {
        "candidate_id": candidate["candidate_id"],
        "entity": tracked,
        "initial_revision": initial_sha,
        "initial_date": candidate.get("date"),
        "final_revision": history.manifest.revision,
        "last_confirmed_presence": last["sha"] if last else None,
        "first_confirmed_absence": absent["sha"] if absent else None,
        "last_confirmed_presence_date": last["date"] if last else None,
        "first_confirmed_absence_date": absent["date"] if absent else None,
        "unavailable_observations": sum(
            item["state"] == "unavailable" for item in rows
        ),
        "event": "confirmed_absence" if absent else None,
        "right_censored": absent is None and last is not None,
        "observable_seconds": elapsed(last),
        "absence_interval": (last["sha"], absent["sha"]) if last and absent else None,
        "absence_interval_seconds": (elapsed(last), elapsed(absent))
        if last
        and absent
        and elapsed(last) is not None
        and elapsed(absent) is not None
        and elapsed(last) <= elapsed(absent)
        else None,
    }
    return report(
        "gof_rq2_observations",
        [
            {"kind": "summary", **summary},
            *({"kind": "observation", **row} for row in rows),
        ],
        trajectory,
        history,
        candidate_id=candidate["candidate_id"],
        requested_final_revision=end,
        dataset=candidate.get("dataset", "preliminary"),
        final_path=end_path or tracked,
        unapplied_observation_shas=tuple(
            sorted(
                observations.keys()
                - {
                    row["sha"]
                    for row in rows
                    if row["sha"] != initial_sha
                    and by_sha[row["sha"]].get("history_state") != "unavailable"
                }
            )
        ),
        policy="first_parent_presence_bounds",
    )
