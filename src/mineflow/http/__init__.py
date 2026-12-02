"""Bounded HTTPS JSON requests with an injectable transport."""

import http.client
import json
import math
import re
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from types import MappingProxyType
from typing import Protocol
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from ..errors import ConfigurationError, OperationalError


class HTTPError(OperationalError):
    """Expected transport, response or HTTP failure."""


class HTTPUnsafeURL(HTTPError):
    """The URL or redirect is outside the client's policy."""


class HTTPConnectionError(HTTPError):
    """Network connection or response transfer failed."""


class HTTPTLSError(HTTPError):
    """A TLS connection could not be established securely."""


class HTTPResponseLimit(HTTPError):
    """A response exceeded its byte budget."""


class HTTPRequestLimit(HTTPError):
    """The execution exhausted its request budget."""


class HTTPInvalidResponse(HTTPError):
    """Response contents did not meet the JSON API contract."""


class HTTPStatusError(HTTPError):
    """A server returned an unsuccessful HTTP status."""

    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"HTTP request failed with status {status}.")


class HTTPAuthenticationError(HTTPStatusError):
    """Credentials were rejected by the server."""


class HTTPPermissionError(HTTPStatusError):
    """The server refused access without a rate-limit signal."""


class HTTPNotFoundError(HTTPStatusError):
    """The server did not expose the requested resource."""


class HTTPRateLimit(HTTPStatusError):
    """The server throttled the client and retrying is no longer possible."""


@dataclass(frozen=True)
class HTTPResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class HTTPTransport(Protocol):
    def __call__(
        self, url: str, headers: Mapping[str, str], timeout: float, max_bytes: int, /
    ) -> HTTPResponse:
        """Perform exactly one GET, with a body limit and no automatic redirects."""
        ...


def https_transport(
    url: str, headers: Mapping[str, str], timeout: float, max_bytes: int, /
) -> HTTPResponse:
    """Use system TLS verification and read at most max_bytes + 1."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname is None or parts.username is not None:
        raise HTTPUnsafeURL("HTTPS transport requires a credential-free HTTPS URL.")
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query
    connection = http.client.HTTPSConnection(
        parts.hostname, parts.port, timeout=timeout
    )
    try:
        connection.request("GET", target, headers=dict(headers))
        with connection.getresponse() as response:
            # Repeated Link fields are equivalent to one comma-separated field.
            response_headers = {}
            for key, value in response.getheaders():
                key = key.lower()
                if key == "link" and key in response_headers:
                    value = response_headers[key] + "," + value
                response_headers[key] = value
            if 300 <= response.status < 400:
                return HTTPResponse(response.status, response_headers, b"")
            declared = _seconds(response_headers.get("content-length"))
            if declared is not None and declared > max_bytes:
                raise HTTPResponseLimit("HTTP response exceeded the byte limit.")
            body = response.read(max_bytes + 1)
            if declared is not None and len(body) != declared:
                raise HTTPConnectionError("HTTP response length did not match.")
            return HTTPResponse(response.status, response_headers, body)

    finally:
        connection.close()


@dataclass
class HTTPBudget:
    max_requests: int
    requests: int = 0
    waited: float = 0
    throttled: int = 0

    def __post_init__(self) -> None:
        if type(self.max_requests) is not int or self.max_requests <= 0:
            raise ConfigurationError("HTTP request budget must be a positive integer.")


def _valid_number(value: object, *, positive: bool = False) -> bool:
    return (
        type(value) in (int, float)
        and value >= 0
        and value <= 1_000_000
        and (not positive or value > 0)
    )


def _seconds(value: str | None) -> float | None:
    if value is not None and re.fullmatch(r"[0-9]{1,20}", value):
        return float(value)
    return None


def _retry_after(value: str | None, now: float) -> float | None:
    seconds = _seconds(value)
    if seconds is not None or value is None:
        return seconds
    try:
        instant = parsedate_to_datetime(value)
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=timezone.utc)
        return max(0, instant.timestamp() - now)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _reject_constant(_: str) -> None:
    raise ValueError("Non-finite JSON constant.")


def _float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite JSON number.")
    return result


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key.")
    return result


def _decode(body: bytes) -> object:
    try:
        value = json.loads(
            body.decode("utf-8"),
            parse_constant=_reject_constant,
            parse_float=_float,
            object_pairs_hook=_object,
        )
        _check_unicode(value)
        return value
    except (ValueError, RecursionError):
        pass
    # Keep the raw decoder exception, including its document, out of the exception chain.
    raise HTTPInvalidResponse("Invalid JSON response.")


_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _check_unicode(value: object) -> None:
    if isinstance(value, str) and _SURROGATE.search(value):
        raise ValueError("Unpaired JSON surrogate.")
    if isinstance(value, list):
        for item in value:
            _check_unicode(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_unicode(key)
            _check_unicode(item)


class HTTPClient:
    """A GET-only JSON client pinned to one explicitly configured HTTPS origin."""

    def __init__(
        self,
        origin: str,
        *,
        headers: Mapping[str, str] | None = None,
        timeout: float = 15,
        max_response_bytes: int = 8 * 1024 * 1024,
        max_attempts: int = 3,
        backoff: float = 1,
        max_wait: float = 120,
        transport: HTTPTransport = https_transport,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(origin, str) or not re.fullmatch(
            r"https://[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*", origin
        ):
            raise ConfigurationError("Expected a plain HTTPS origin.")
        if (
            type(max_response_bytes) is not int
            or max_response_bytes <= 0
            or type(max_attempts) is not int
            or not 1 <= max_attempts <= 10
            or not _valid_number(timeout, positive=True)
            or not all(callable(item) for item in (transport, clock, sleep))
            or not _valid_number(backoff)
            or not _valid_number(max_wait)
        ):
            raise ConfigurationError("Invalid HTTP timeout, retry or response limits.")
        supplied = dict(headers or {})
        if any(
            not isinstance(key, str)
            or not re.fullmatch(r"[A-Za-z0-9-]+", key)
            or key.lower()
            in ("host", "proxy-authorization", "accept-encoding", "connection")
            or not isinstance(value, str)
            or any(not 32 <= ord(char) <= 126 for char in value)
            for key, value in supplied.items()
        ):
            raise ConfigurationError("Invalid HTTP headers.")
        lower_headers = {key.lower(): value for key, value in supplied.items()}
        if len(lower_headers) != len(supplied):
            raise ConfigurationError("Duplicate HTTP headers.")
        self._origin = origin.lower()
        self._headers = MappingProxyType(
            {
                "accept": "application/json",
                **lower_headers,
                "accept-encoding": "identity",
            }
        )
        self._credential = lower_headers.get("authorization", "").partition(" ")[2]
        self.timeout = timeout
        self.max_response_bytes = max_response_bytes
        self.max_attempts = max_attempts
        self.backoff = backoff
        self.max_wait = max_wait
        self.transport = transport
        self.clock = clock
        self.sleep = sleep

    @property
    def origin(self) -> str:
        return self._origin

    def validate_url(self, url: str) -> None:
        if (
            not isinstance(url, str)
            or len(url) > 8192
            or any(not 33 <= ord(char) <= 126 for char in url)
            or any(char in url for char in "\\#")
        ):
            raise HTTPUnsafeURL("Invalid request URL.")
        try:
            parts = urlsplit(url)
            query = parse_qsl(parts.query, max_num_fields=128)
        except ValueError:
            raise HTTPUnsafeURL("Invalid request URL.") from None
        if (
            parts.scheme != "https"
            or f"https://{parts.netloc.lower()}" != self.origin
            or not parts.path.startswith("/")
            or parts.path.startswith("//")
            or any(
                key.lower()
                in {
                    "access_token",
                    "token",
                    "authorization",
                    "client_secret",
                    "api_key",
                }
                for key, _ in query
            )
            or (
                self._credential
                and self._credential in unquote(parts.path + "?" + parts.query)
            )
        ):
            raise HTTPUnsafeURL("URL does not meet the HTTPS origin policy.")

    def _send(self, url: str) -> HTTPResponse:
        try:
            return self.transport(
                url, self._headers, self.timeout, self.max_response_bytes
            )
        except ssl.SSLError:
            failure = HTTPTLSError("TLS verification or negotiation failed.")
        except (OSError, http.client.HTTPException):
            failure = HTTPConnectionError("HTTP connection or transfer failed.")
        raise failure

    def get(
        self,
        url: str,
        /,
        *,
        params: Mapping[str, str | int | bool] | None = None,
        budget: HTTPBudget | None = None,
        accept_error: Callable[[int, object], bool] | None = None,
    ) -> tuple[object, Mapping[str, str]]:
        """Return decoded JSON and normalized response headers."""
        self.validate_url(url)
        if params:
            if any(
                type(k) is not str or type(v) not in (str, int, bool)
                for k, v in params.items()
            ):
                raise ConfigurationError("Expected scalar HTTP query parameters.")
            url += ("&" if "?" in url else "?") + urlencode(params)
            self.validate_url(url)
        budget = budget if budget is not None else HTTPBudget(self.max_attempts)
        for attempt in range(self.max_attempts):
            if budget.requests >= budget.max_requests:
                raise HTTPRequestLimit("HTTP request budget exhausted.")
            budget.requests += 1
            delay = self.backoff * 2**attempt
            try:
                response = self._send(url)
            except HTTPConnectionError as error:
                failure: HTTPError = error
            else:
                if not isinstance(response, HTTPResponse):
                    raise TypeError("HTTP transport must return HTTPResponse.")
                if (
                    type(response.status) is not int
                    or not 100 <= response.status <= 599
                ):
                    raise HTTPInvalidResponse("Invalid HTTP status.")
                if not isinstance(response.body, bytes) or not isinstance(
                    response.headers, Mapping
                ):
                    raise TypeError(
                        "HTTP transport must return bytes and a header mapping."
                    )
                if any(
                    not isinstance(k, str) or not isinstance(v, str)
                    for k, v in response.headers.items()
                ):
                    raise TypeError("HTTP response headers must contain strings.")
                headers = {
                    key.lower(): value for key, value in response.headers.items()
                }
                if 300 <= response.status < 400:
                    raise HTTPUnsafeURL("Redirects are refused by this HTTP client.")
                if len(response.body) > self.max_response_bytes:
                    raise HTTPResponseLimit("HTTP response exceeded the byte limit.")
                if 200 <= response.status < 300:
                    if (
                        headers.get("content-encoding", "identity").lower()
                        != "identity"
                    ):
                        raise HTTPInvalidResponse("Unsupported HTTP content encoding.")
                    media = (
                        headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    )
                    if media != "application/json" and not (
                        media.startswith("application/") and media.endswith("+json")
                    ):
                        raise HTTPInvalidResponse("Expected an HTTP JSON response.")
                    return _decode(response.body), MappingProxyType(headers)
                if accept_error is not None and 400 <= response.status < 500:
                    try:
                        detail = _decode(response.body)
                    except HTTPInvalidResponse:
                        pass
                    else:
                        if accept_error(response.status, detail):
                            return detail, MappingProxyType(headers)
                failure, delay = self._retry_policy(response, headers, delay, budget)
            if (
                attempt + 1 == self.max_attempts
                or budget.requests >= budget.max_requests
                or delay > self.max_wait - budget.waited
            ):
                raise failure
            if delay:
                self.sleep(delay)
                budget.waited += delay
        raise AssertionError("HTTP attempt count must be positive.")

    def _retry_policy(
        self,
        response: HTTPResponse,
        headers: Mapping[str, str],
        delay: float,
        budget: HTTPBudget,
    ) -> tuple[HTTPError, float]:
        status = response.status
        exhausted = headers.get("x-ratelimit-remaining") == "0"
        secondary = False
        if status == 403 and not exhausted and "retry-after" not in headers:
            try:
                error = _decode(response.body)
            except HTTPInvalidResponse:
                error = None
            message = error.get("message") if isinstance(error, dict) else None
            secondary = isinstance(message, str) and (
                "secondary rate limit" in message.lower()
                or "abuse detection" in message.lower()
            )
        throttled = status == 429 or (
            status == 403 and (exhausted or secondary or "retry-after" in headers)
        )
        if not throttled and status not in (408, 500, 502, 503, 504):
            category = {
                401: HTTPAuthenticationError,
                403: HTTPPermissionError,
                404: HTTPNotFoundError,
            }.get(status, HTTPStatusError)
            raise category(status)
        now = self.clock()
        retry = _retry_after(headers.get("retry-after"), now)
        if throttled:
            budget.throttled += 1
            reset = _seconds(headers.get("x-ratelimit-reset")) if exhausted else None
            deadlines = [retry, reset - now if reset is not None else None]
            requested = [value for value in deadlines if value is not None]
            delay = max([delay, *requested]) if requested else max(60, delay)
            return HTTPRateLimit(status), delay
        return HTTPStatusError(status), max(delay, retry or 0)
