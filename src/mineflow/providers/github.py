"""GitHub REST adapter and isolated per-request pagination state."""

import os
import re
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from ..contracts import Provider
from ..errors import ConfigurationError, InvalidRequestError, OperationalError
from ..http import (
    HTTPBudget,
    HTTPClient,
    HTTPInvalidResponse,
    HTTPTransport,
    HTTPUnsafeURL,
)
from ..models import CollectionContext, CollectionRequest

GITHUB_ORIGIN = "https://api.github.com"
GITHUB_API_VERSION = "2026-03-10"
_SHA = re.compile(r"[a-f0-9]{40}")
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
_REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_REF = re.compile(r"[A-Za-z0-9_./-]{1,255}")
_ENDPOINTS = {
    "commits": "/commits",
    "issues": "/issues",
    "pull_requests": "/pulls",
    "releases": "/releases",
    "tags": "/tags",
    "branches": "/branches",
    "issue_comments": "/issues/{number}/comments",
    "pull_request_comments": "/issues/{number}/comments",
    "pull_request_review_comments": "/pulls/{number}/comments",
}


class GitHubPaginationError(OperationalError):
    """A continuation was malformed, unsafe or inconsistent."""


class GitHubPaginationLimit(OperationalError):
    """A page or record limit interrupted collection."""


class GitHubDuplicateRecords(OperationalError):
    """The API repeated entries during pagination."""


def _mapping(value: object) -> dict:
    if not isinstance(value, dict):
        raise HTTPInvalidResponse("Expected a GitHub JSON object.")
    return value


def _list(value: object) -> list:
    if not isinstance(value, list):
        raise HTTPInvalidResponse("Expected a GitHub JSON array.")
    return value


def _sha(value: object) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise HTTPInvalidResponse("Expected a full GitHub commit SHA.")
    return value


def _next_link(header: str | None) -> str | None:
    if header is None:
        return None
    next_url = None
    for entry in re.split(r",(?=\s*<)", header):
        link = re.fullmatch(r"\s*<([^<>]+)>\s*(.*?)\s*", entry)
        if link is None:
            raise GitHubPaginationError("Malformed pagination Link header.")
        target, attributes = link.groups()
        relations = re.findall(
            r'(?:^|;)\s*rel\s*=\s*(?:"([^"]+)"|([^\s;,"]+))\s*(?=;|$)', attributes, re.I
        )
        if len(relations) != 1:
            raise GitHubPaginationError("Expected one relation per pagination link.")
        if "next" in (relations[0][0] or relations[0][1]).lower().split():
            if next_url is not None:
                raise GitHubPaginationError("Multiple next links in pagination.")
            next_url = target
    return next_url


def _parameters(request: CollectionRequest) -> tuple[str, dict[str, str | int | bool]]:
    resource = request.resource
    if resource not in _ENDPOINTS:
        raise InvalidRequestError("Unsupported GitHub resource.")
    query = dict(request.parameters or {})
    allowed = set()
    route = _ENDPOINTS[resource]
    if "{number}" in route:
        allowed.add("number")
        number = query.get("number")
        if type(number) is not int or not 1 <= number <= 2**63 - 1:
            raise InvalidRequestError("GitHub comments require a positive number.")
        route = route.format(number=number)
    if resource in ("issues", "pull_requests"):
        allowed.add("state")
        query.setdefault("state", "all")
        if query["state"] not in ("open", "closed", "all"):
            raise InvalidRequestError("Invalid GitHub issue or pull request state.")
    if resource in (
        "issues",
        "issue_comments",
        "pull_request_comments",
        "pull_request_review_comments",
    ):
        allowed.add("since")
        if "since" in query:
            value = query["since"]
            if not isinstance(value, str) or not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
            ):
                raise InvalidRequestError(
                    "GitHub since must use a UTC timestamp with seconds."
                )
            try:
                datetime.fromisoformat(value[:-1] + "+00:00")
            except ValueError:
                raise InvalidRequestError("Invalid GitHub since timestamp.") from None
    if resource == "branches":
        allowed.add("protected")
        if "protected" in query and type(query["protected"]) is not bool:
            raise InvalidRequestError("GitHub protected must be boolean.")
    if query.keys() - allowed:
        raise InvalidRequestError("Unsupported parameters for this GitHub resource.")
    query.pop("number", None)
    return route, query


def _empty_repository(status: int, payload: object) -> bool:
    return (
        status == 409
        and isinstance(payload, dict)
        and payload.get("message") == "Git Repository is empty."
    )


def _wire(query: Mapping[str, str | int | bool]) -> dict[str, str]:
    return {
        key: str(value).lower() if type(value) is bool else str(value)
        for key, value in query.items()
    }


class GitHubProvider:
    """Configure one GitHub repository without opening network connections."""

    name = "github"

    def __init__(
        self,
        owner: str,
        repository: str,
        *,
        ref: str | None = None,
        token: str | None = None,
        use_env_token: bool = True,
        timeout: float = 15,
        max_response_bytes: int = 8 * 1024 * 1024,
        max_attempts: int = 3,
        backoff: float = 1,
        max_wait: float = 120,
        max_requests: int = 250,
        max_pages: int = 100,
        max_records: int = 10000,
        per_page: int = 100,
        transport: HTTPTransport | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if (
            not isinstance(owner, str)
            or not _OWNER.fullmatch(owner)
            or not isinstance(repository, str)
            or not _REPO.fullmatch(repository)
            or repository in (".", "..")
            or repository.lower().endswith(".git")
        ):
            raise ConfigurationError("Invalid GitHub owner or repository name.")
        if ref is not None and (
            not isinstance(ref, str)
            or not _REF.fullmatch(ref)
            or ref.startswith(("-", "/"))
            or ref.endswith(("/", ".", ".lock"))
            or ".." in ref
            or "//" in ref
            or any(part.startswith(".") for part in ref.split("/"))
        ):
            raise ConfigurationError("Invalid GitHub commit reference.")
        if (
            any(
                type(value) is not int or value <= 0
                for value in (max_requests, max_pages, max_records, per_page)
            )
            or per_page > 100
            or type(use_env_token) is not bool
        ):
            raise ConfigurationError("Invalid GitHub request or pagination limits.")
        if token is None and use_env_token:
            token = os.getenv("GITHUB_TOKEN") or None
        if token is not None and (
            not isinstance(token, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,512}", token)
        ):
            raise ConfigurationError("Invalid GitHub token format.")
        headers = {
            "User-Agent": "MineFlow",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        }
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        injected = {
            name: value
            for name, value in (
                ("transport", transport),
                ("clock", clock),
                ("sleep", sleep),
            )
            if value is not None
        }
        self._client = HTTPClient(
            GITHUB_ORIGIN,
            headers=headers,
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            max_attempts=max_attempts,
            backoff=backoff,
            max_wait=max_wait,
            **injected,
        )
        self._repository = f"{owner}/{repository}"
        self._root = f"/repos/{self._repository}"
        self._ref = ref
        self._max_requests = max_requests
        self._max_pages = max_pages
        self._max_records = max_records
        self._per_page = per_page
        try:
            self._client.validate_url(
                GITHUB_ORIGIN + self._root + "/commits?" + urlencode({"sha": ref or ""})
            )
        except HTTPUnsafeURL:
            raise ConfigurationError("Invalid URL parameters for GitHub.") from None

    @property
    def repository(self) -> str:
        return self._repository

    def resolve(self, repository: str, /) -> str | None:
        return self.for_request(repository, CollectionRequest("commits")).resolve(
            repository
        )

    def for_request(
        self, repository: str, request: CollectionRequest, /
    ) -> "_GitHubSession":
        if repository.lower() != self._repository.lower():
            raise InvalidRequestError(
                "Request repository does not match the GitHub provider."
            )
        route, query = _parameters(request)
        if repository != self._repository:
            # Prevent an alternate spelling from bypassing credential-related URL checks.
            try:
                self._client.validate_url(f"{GITHUB_ORIGIN}/repos/{repository}{route}")
            except HTTPUnsafeURL:
                raise InvalidRequestError(
                    "Request repository does not meet the GitHub URL policy."
                ) from None
        session = _GitHubSession(self, request.resource, route, query)
        try:
            self._client.validate_url(session._url(route, session.query))
        except HTTPUnsafeURL:
            raise InvalidRequestError(
                "Request parameters do not meet the GitHub URL policy."
            ) from None
        return session


class _GitHubSession:
    name = "github"

    def __init__(
        self, config: GitHubProvider, resource: str, route: str, query: dict
    ) -> None:
        self.config = config
        self.resource = resource
        self.route = route
        self.query = {**query, "per_page": config._per_page}
        self.budget = HTTPBudget(config._max_requests)
        self.pages = 0
        self.enrichment_pages = 0
        self.received = 0
        self.duplicates = 0
        self.collected = 0
        self.empty_commits = False
        self.resolution_requests = 0
        self.repository_id: int | None = None

    def _url(self, route: str, query: Mapping[str, str | int | bool]) -> str:
        url = GITHUB_ORIGIN + self.config._root + route
        return f"{url}?{urlencode(_wire(query))}" if query else url

    def _get(self, url: str) -> tuple[object, Mapping[str, str]]:
        return self.config._client.get(url, budget=self.budget)

    def resolve(self, repository: str, /) -> str | None:
        return self.resolve_context(repository).revision

    def resolve_context(self, repository: str, /) -> CollectionContext:
        if self.resource != "commits":
            return CollectionContext(repository, None, ("github_mutable_pagination",))
        query: dict[str, str | int] = {"per_page": 1}
        if self.config._ref is not None:
            query["sha"] = self.config._ref
        accepted_empty = False

        def accept_empty(status: int, value: object) -> bool:
            nonlocal accepted_empty
            accepted_empty = _empty_repository(status, value)
            return accepted_empty

        try:
            payload, _ = self.config._client.get(
                self._url("/commits", query),
                budget=self.budget,
                accept_error=accept_empty if self.config._ref is None else None,
            )
        finally:
            self.resolution_requests = self.budget.requests
        commits = [] if self.config._ref is None and accepted_empty else _list(payload)
        if not commits:
            if self.config._ref is not None:
                raise HTTPInvalidResponse(
                    "The requested GitHub revision resolved to no commits."
                )
            self.empty_commits = True
            return CollectionContext(repository, None)
        revision = _sha(_mapping(commits[0]).get("sha"))
        self.query["sha"] = revision
        return CollectionContext(repository, revision)

    def _continuation(
        self, current: str, target: str, route: str, query: dict, page: int
    ) -> str:
        if not target or any(not 33 <= ord(char) <= 126 for char in target):
            raise GitHubPaginationError("Invalid GitHub pagination URL.")
        try:
            url = urljoin(current, target)
            self.config._client.validate_url(url)
            parsed = urlsplit(url)
            pairs = parse_qsl(parsed.query, strict_parsing=True, max_num_fields=16)
        except (ValueError, HTTPUnsafeURL):
            raise GitHubPaginationError("Invalid GitHub pagination URL.") from None
        actual = dict(pairs)
        next_page = actual.pop("page", None)
        if (
            len(actual) + 1 != len(pairs)
            or next_page != str(page + 1)
            or actual != _wire(query)
        ):
            raise GitHubPaginationError(
                "Pagination changed parameters or repeated/skipped a page."
            )

        prefix = parsed.path[: len(self.config._root)]
        if (
            prefix.lower() != self.config._root.lower()
            or parsed.path[len(prefix) :] != route
        ):
            match = re.fullmatch(
                r"/repositories/([1-9][0-9]{0,19})" + re.escape(route), parsed.path
            )
            if match is None:
                raise GitHubPaginationError("Pagination changed the GitHub endpoint.")
            if self.repository_id is None:
                payload, _ = self._get(self._url("", {}))
                info = _mapping(payload)
                github_id = info.get("id")
                full_name = info.get("full_name")
                if (
                    type(github_id) is not int
                    or github_id <= 0
                    or not isinstance(full_name, str)
                    or full_name.lower() != self.config.repository.lower()
                ):
                    raise HTTPInvalidResponse(
                        "Could not verify GitHub repository identity."
                    )
                self.repository_id = github_id
            if int(match[1]) != self.repository_id:
                raise GitHubPaginationError("Pagination changed the GitHub repository.")
        return url

    def _pages(
        self,
        route: str,
        query: dict,
        extract: Callable[[object], list],
        *,
        enrichment: bool = False,
    ) -> Iterator[list]:
        url = self._url(route, {**query, "page": 1})
        for page in range(1, self.config._max_pages + 1):
            payload, headers = self._get(url)
            if enrichment:
                self.enrichment_pages += 1
            else:
                self.pages += 1
            entries = extract(payload)
            if not enrichment:
                self.received += len(entries)
            yield entries
            target = _next_link(headers.get("link"))
            if target is None:
                return
            if page == self.config._max_pages:
                raise GitHubPaginationLimit("GitHub maximum page count reached.")
            url = self._continuation(url, target, route, query, page)

    def entries(self, identity: Callable[[dict], object]) -> Iterator[dict]:
        if self.empty_commits:
            return
        seen = set()
        for page in self._pages(self.route, self.query, _list):
            for raw in page:
                row = _mapping(raw)
                key = identity(row)
                if self.resource == "commits" and not seen and key != self.query["sha"]:
                    raise HTTPInvalidResponse(
                        "GitHub history did not start at the pinned SHA."
                    )
                if key in seen:
                    self.duplicates += 1
                    continue
                if len(seen) == self.config._max_records:
                    raise GitHubPaginationLimit("GitHub maximum record count reached.")
                seen.add(key)
                yield row
        if self.resource == "commits" and not seen:
            raise HTTPInvalidResponse(
                "GitHub history is empty after resolving a commit."
            )
        if self.duplicates:
            raise GitHubDuplicateRecords(
                "GitHub pagination returned repeated record IDs."
            )

    def commit_files(self, sha: str) -> Iterator[dict]:
        _sha(sha)
        count = 0
        limit = min(3000, self.config._max_records)
        paths = set()

        def extract(payload: object) -> list:
            commit = _mapping(payload)
            if _sha(commit.get("sha")) != sha:
                raise HTTPInvalidResponse("GitHub commit details changed SHA.")
            return _list(commit.get("files"))

        for page in self._pages(
            "/commits/" + sha,
            {"per_page": self.config._per_page},
            extract,
            enrichment=True,
        ):
            for entry in page:
                if count == limit:
                    raise GitHubPaginationLimit("GitHub commit file limit reached.")
                row = _mapping(entry)
                filename = row.get("filename")
                if not isinstance(filename, str) or not filename:
                    raise HTTPInvalidResponse("GitHub file entry has no filename.")
                if filename in paths:
                    raise GitHubDuplicateRecords("GitHub repeated a commit file.")
                paths.add(filename)
                count += 1
                yield row
        if count == 3000:
            raise GitHubPaginationLimit(
                "GitHub commit listing reached the API file ceiling."
            )

    def source_metadata(self) -> Mapping[str, object]:
        config = self.config
        client = config._client
        metadata = {
            "api_version": GITHUB_API_VERSION,
            "endpoint": config._root + self.route,
            "parameters": self.query,
            "pages": self.pages,
            "enrichment_pages": self.enrichment_pages,
            "api_records_received": self.received,
            "records_collected": self.collected,
            "duplicate_records": self.duplicates,
            "requests": self.budget.requests,
            "resolution_requests": self.resolution_requests,
            "throttled_responses": self.budget.throttled,
            "wait_seconds": self.budget.waited,
            "limits": {
                "pages": config._max_pages,
                "records": config._max_records,
                "requests": config._max_requests,
                "attempts_per_request": client.max_attempts,
                "response_bytes": client.max_response_bytes,
                "timeout_seconds": client.timeout,
                "wait_seconds": client.max_wait,
                "backoff_seconds": client.backoff,
            },
        }
        if self.resource == "commits":
            metadata["resolution"] = {
                "per_page": 1,
                **({"sha": config._ref} if config._ref is not None else {}),
            }
        return metadata


def _github_session(provider: Provider) -> _GitHubSession:
    if not isinstance(provider, _GitHubSession):
        raise ConfigurationError("GitHub collection requires a GitHub request session.")
    return provider
