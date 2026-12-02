"""Expose GitHub's file metadata and explicitly unverified patch fragments."""

from collections.abc import Mapping

from ..contracts import Provider
from ..errors import ConfigurationError, OperationalError
from ..http import HTTPInvalidResponse
from ..models import CollectionContext, Enrichment
from ..providers.github import GitHubProvider, _github_session, _sha


class GitHubCommitEnricher:
    names = ("changed_files", "patches")

    def validate_registration(
        self, resource: str, names: tuple[str, ...], provider: Provider, /
    ) -> None:
        if (
            resource != "commits"
            or not isinstance(provider, GitHubProvider)
            or any(name not in self.names for name in names)
        ):
            raise ConfigurationError(
                "GitHubCommitEnricher supports changed_files and patches on GitHub commits."
            )

    def enrich(
        self,
        context: CollectionContext,
        provider: Provider,
        record: Mapping[str, object],
        include: tuple[str, ...],
        /,
    ) -> Mapping[str, Enrichment]:
        session = _github_session(provider)
        if session.resource != "commits" or any(
            name not in self.names for name in include
        ):
            raise ConfigurationError("Invalid GitHub commit enrichment request.")
        sha = _sha(record.get("sha"))
        files = []
        patches = []
        failure = None
        start_pages = session.enrichment_pages
        count = 0
        try:
            for entry in session.commit_files(sha):
                path = entry["filename"]
                if "patches" in include:
                    patch = entry.get("patch")
                    if patch is not None and not isinstance(patch, str):
                        state, patch = "malformed", None
                    else:
                        state = "reported_unverified" if patch else "not_provided"
                    fragment = {"path": path, "state": state, "patch": patch}
                    if "previous_filename" in entry:
                        old_path = entry["previous_filename"]
                        if old_path is not None and type(old_path) is not str:
                            raise HTTPInvalidResponse(
                                "GitHub file name has an incompatible type."
                            )
                        fragment["old_path"] = old_path
                    patches.append(fragment)
                if "changed_files" in include:
                    files.append(_file(entry))
                count += 1
        except OperationalError as error:
            failure = type(error).__name__

        metadata = {
            "endpoint": session.config._root + "/commits/" + sha,
            "pages": session.enrichment_pages - start_pages,
            "api_file_ceiling": 3000,
            "files_returned": count,
        }
        if "patches" in include:
            metadata["patches_malformed"] = sum(
                item["state"] == "malformed" for item in patches
            )
            metadata["patches_not_provided"] = sum(
                item["state"] == "not_provided" for item in patches
            )
        outcomes = {}
        for name in include:
            value = tuple(files if name == "changed_files" else patches)
            policy = (
                "github_commit_files"
                if name == "changed_files"
                else "github_patch_fragments"
            )
            if failure is not None and not value:
                outcomes[name] = Enrichment(
                    policy=policy, reference=sha, unavailable=failure, metadata=metadata
                )
            else:
                incomplete = failure
                if incomplete is None and name == "patches" and value:
                    incomplete = "patch_completeness_unverified"
                outcomes[name] = Enrichment(
                    value,
                    policy=policy,
                    reference=sha,
                    incomplete=incomplete,
                    metadata=metadata,
                )
        return outcomes


def _file(entry: dict) -> dict:
    result = {"path": entry["filename"]}
    for key in (
        "sha",
        "status",
        "previous_filename",
        "additions",
        "deletions",
        "changes",
        "blob_url",
    ):
        if key in entry:
            value = entry[key]
            kind = int if key in ("additions", "deletions", "changes") else str
            if value is not None and type(value) is not kind:
                raise HTTPInvalidResponse("GitHub file field has an incompatible type.")
            result[key] = value
    return result
