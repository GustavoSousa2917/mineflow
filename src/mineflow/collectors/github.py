"""Resource-specific normalization for the GitHub REST adapter."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..contracts import Provider
from ..errors import ConfigurationError, OperationalError
from ..http import HTTPInvalidResponse
from ..models import CollectionContext
from ..providers.github import _ENDPOINTS, _github_session, _list, _mapping, _sha
from .commits import _subject

_LINKS = ("url", "html_url")
_ISSUE_FIELDS = (
    "id",
    "node_id",
    "number",
    "title",
    "body",
    "state",
    "created_at",
    "updated_at",
    "closed_at",
    "locked",
    "comments",
)
_COMMENT_FIELDS = (
    "id",
    "node_id",
    "body",
    "created_at",
    "updated_at",
    "author_association",
)
_RELEASE_FIELDS = (
    "id",
    "node_id",
    "tag_name",
    "target_commitish",
    "name",
    "body",
    "draft",
    "prerelease",
    "created_at",
    "published_at",
    "tarball_url",
    "zipball_url",
)

_INT_FIELDS = {
    "id",
    "number",
    "comments",
    "line",
    "original_line",
    "start_line",
    "pull_request_review_id",
    "in_reply_to_id",
}
_BOOL_FIELDS = {"locked", "draft", "protected", "prerelease"}


class GitHubCommentTargetMismatch(OperationalError):
    """The requested discussion number belongs to a different resource kind."""


def _pick(row: dict, keys: tuple[str, ...]) -> dict:
    # Keep explicit nulls and leave fields absent when the endpoint omitted them.
    result = {}
    for key in keys:
        if key not in row:
            continue
        value = row[key]
        kind = int if key in _INT_FIELDS else bool if key in _BOOL_FIELDS else str
        if value is not None and type(value) is not kind:
            raise HTTPInvalidResponse("GitHub field has an incompatible type.")
        result[key] = value
    return result


def _nullable(value: object, convert):
    return None if value is None else convert(value)


def _user(value: object) -> dict:
    return _pick(_mapping(value), ("login", "id", "node_id", *_LINKS))


def _with_author(row: dict, result: dict, *, key: str = "user") -> dict:
    if key in row:
        result["author"] = _nullable(row[key], _user)
    return result


def _labels(value: object) -> tuple[object, ...]:
    return tuple(
        label
        if isinstance(label, str)
        else _pick(_mapping(label), ("id", "name", "color", "description"))
        for label in _list(value)
    )


def _commit(row: dict) -> dict:
    result = {"sha": _sha(row.get("sha")), **_pick(row, _LINKS)}
    if "commit" in row:
        commit = _mapping(row["commit"])
        if "message" in commit:
            message = commit["message"]
            if message is not None and not isinstance(message, str):
                raise HTTPInvalidResponse("GitHub commit message must be text or null.")
            result["message"] = message
            result["subject"] = _nullable(message, _subject)
        for role, date in (("author", "authored_at"), ("committer", "committed_at")):
            if role in commit and commit[role] is not None:
                identity = _mapping(commit[role])
                for key, destination in (
                    ("name", f"{role}_name"),
                    ("email", f"{role}_email"),
                    ("date", date),
                ):
                    if key in identity:
                        result[destination] = _pick(identity, (key,))[key]
    for role in ("author", "committer"):
        if role in row:
            result[f"{role}_account"] = _nullable(row[role], _user)
    if "parents" in row:
        parents = _nullable(
            row["parents"],
            lambda value: tuple(
                _sha(_mapping(parent).get("sha")) for parent in _list(value)
            ),
        )
        result["parents"] = parents
        if parents is not None:
            result["is_merge"] = len(parents) > 1
    return result


def _issue(row: dict) -> dict:
    result = _with_author(row, _pick(row, (*_ISSUE_FIELDS, *_LINKS)))
    if "labels" in row:
        result["labels"] = _nullable(row["labels"], _labels)
    if "assignees" in row:
        result["assignees"] = _nullable(
            row["assignees"], lambda value: tuple(_user(user) for user in _list(value))
        )
    return result


def _branch_ref(value: object) -> dict:
    row = _mapping(value)
    result = _pick(row, ("ref", "sha", "label"))
    if "repo" in row:
        result["repository"] = _nullable(
            row["repo"],
            lambda repo: _pick(_mapping(repo), ("id", "full_name", "html_url")),
        )
    return result


def _pull(row: dict) -> dict:
    result = _issue(row)
    result.update(
        _pick(
            row,
            (
                "merged_at",
                "merge_commit_sha",
                "draft",
                "issue_url",
                "diff_url",
                "patch_url",
            ),
        )
    )
    for side in ("head", "base"):
        if side in row:
            result[side] = _nullable(row[side], _branch_ref)
    return result


def _release(row: dict) -> dict:
    return _with_author(row, _pick(row, (*_RELEASE_FIELDS, *_LINKS)), key="author")


def _branch_or_tag(row: dict) -> dict:
    result = _pick(row, ("name", "protected", "zipball_url", "tarball_url", *_LINKS))
    if "commit" in row:
        result["commit"] = _nullable(
            row["commit"], lambda commit: _pick(_mapping(commit), ("sha", *_LINKS))
        )
    return result


_NORMALIZERS = {
    "commits": _commit,
    "commit_pull_requests": _pull,
    "pull_request_commits": _commit,
    "issues": _issue,
    "pull_requests": _pull,
    "releases": _release,
    "tags": _branch_or_tag,
    "branches": _branch_or_tag,
}


@dataclass(frozen=True)
class GitHubCollector:
    """Collect a known GitHub resource with its resource-specific normalizer."""

    resource: str

    def __post_init__(self) -> None:
        if not isinstance(self.resource, str) or self.resource not in _ENDPOINTS:
            raise ConfigurationError("Unknown GitHub collector resource.")

    def validate_provider(self, provider: Provider, /) -> None:
        if _github_session(provider).resource != self.resource:
            raise ConfigurationError(
                "GitHub collector and request resource do not match."
            )

    def collect(
        self, context: CollectionContext, provider: Provider, /
    ) -> Iterable[Mapping[str, object]]:
        self.validate_provider(provider)
        session = _github_session(provider)
        if self.resource == "raw":
            for row in session.raw_entries():
                session.collected += 1
                yield row
            return
        number = None
        if self.resource.endswith("_comments"):
            number = int(session.route.split("/")[2])
            if self.resource != "pull_request_review_comments":
                target, _ = session._get(session._url(f"/issues/{number}", {}))
                issue = _mapping(target)
                if issue.get("number") != number:
                    raise HTTPInvalidResponse(
                        "GitHub discussion number does not match."
                    )
                if ("pull_request" in issue) != (
                    self.resource == "pull_request_comments"
                ):
                    raise GitHubCommentTargetMismatch(
                        "GitHub discussion number belongs to a different kind."
                    )
        for raw in session.entries(self._identity):
            if self.resource == "issues" and "pull_request" in raw:
                continue
            if number is None:
                normalized = _NORMALIZERS[self.resource](raw)
            else:
                normalized = self._comment(raw, number)
            if self.resource == "commit_pull_requests":
                number_value = raw.get("number")
                if type(number_value) is not int or number_value <= 0:
                    raise HTTPInvalidResponse(
                        "GitHub relationship is missing a pull request number."
                    )
                sha = session.route.split("/")[2]
                normalized.update(
                    sha=sha,
                    relationship="commit_pull_request",
                    evidence_kind="api_confirmed",
                    pull_request_number=number_value,
                )
            elif self.resource == "pull_request_commits":
                normalized.update(
                    relationship="pull_request_commit",
                    evidence_kind="api_confirmed",
                    pull_request_number=int(session.route.split("/")[2]),
                )
            session.collected += 1
            yield normalized

    def _identity(self, row: dict) -> object:
        if self.resource in ("commits", "pull_request_commits"):
            return _sha(row.get("sha"))
        if self.resource in ("tags", "branches"):
            name = row.get("name")
            if isinstance(name, str) and name:
                return name
        else:
            identity = row.get("id")
            if type(identity) is int and identity > 0:
                return identity
        raise HTTPInvalidResponse("GitHub entry lacks a valid identity.")

    def _comment(self, row: dict, number: int) -> dict:
        result = _with_author(row, _pick(row, (*_COMMENT_FIELDS, *_LINKS)))
        if self.resource == "issue_comments":
            result.update(
                comment_kind="issue_discussion",
                issue_number=number,
                **_pick(row, ("issue_url",)),
            )
        elif self.resource == "pull_request_comments":
            result.update(
                comment_kind="pull_request_discussion",
                pull_request_number=number,
                **_pick(row, ("issue_url",)),
            )
        else:
            result.update(
                comment_kind="pull_request_review",
                pull_request_number=number,
                **_pick(
                    row,
                    (
                        "path",
                        "diff_hunk",
                        "commit_id",
                        "original_commit_id",
                        "pull_request_review_id",
                        "pull_request_url",
                        "in_reply_to_id",
                        "line",
                        "original_line",
                        "start_line",
                        "side",
                    ),
                ),
            )
        return result


def github_collectors() -> dict[str, GitHubCollector]:
    """Create an independent registry of supported GitHub collectors."""
    return {resource: GitHubCollector(resource) for resource in _ENDPOINTS}
