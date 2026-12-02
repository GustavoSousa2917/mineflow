import ssl

import pytest

from mineflow.http import (
    HTTPBudget,
    HTTPClient,
    HTTPConnectionError,
    HTTPInvalidResponse,
    HTTPRateLimit,
    HTTPResponse,
    HTTPResponseLimit,
    HTTPStatusError,
    HTTPTLSError,
    HTTPUnsafeURL,
)

ORIGIN = "https://api.example.test"
URL = ORIGIN + "/items"


def response(status=200, body=b"[]", **headers):
    return HTTPResponse(status, {"Content-Type": "application/json", **headers}, body)


class Transport:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def __call__(self, url, headers, timeout, max_bytes, /):
        self.calls.append((url, dict(headers), timeout, max_bytes))
        item = next(self.responses)
        if isinstance(item, BaseException):
            raise item
        return item


@pytest.mark.parametrize(
    "target",
    [
        "http://api.example.test/items",
        "https://api.example.test.evil.test/items",
        "https://api.example.test@evil.test/items",
        "https://evil.test@api.example.test/items",
        "https://api.example.test:444/items",
        "https://api.example.test//items",
        "https://api.example.test/items#fragment",
        "https://api.example.test/items?access%5ftoken=secret",
        "https://api.example.test/items/%73ynthetic-token",
        "https://api.example.test/items\n",
        "https://api.example.test\\@evil.test/items",
    ],
)
def test_origin_and_credential_policy_precedes_transport(target):
    transport = Transport()
    client = HTTPClient(
        ORIGIN, headers={"Authorization": "Bearer synthetic-token"}, transport=transport
    )
    with pytest.raises(HTTPUnsafeURL) as caught:
        client.get(target)
    assert transport.calls == []
    assert "synthetic-token" not in str(caught.value)


def test_get_encodes_parameters_and_rejects_redirects_without_following():
    transport = Transport(response(302, location="https://another.example.test/secret"))
    client = HTTPClient(ORIGIN, transport=transport, timeout=2, max_response_bytes=1000)
    with pytest.raises(HTTPUnsafeURL):
        client.get(URL, params={"ref": "feature/a", "q": "with space"})
    assert transport.calls[0][0] == URL + "?ref=feature%2Fa&q=with+space"
    assert transport.calls[0][2:] == (2, 1000)
    assert len(transport.calls) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422])
def test_permanent_status_errors_are_not_retried(status):
    transport = Transport(response(status, b'{"message":"private detail"}'))
    client = HTTPClient(ORIGIN, transport=transport)
    with pytest.raises(HTTPStatusError) as caught:
        client.get(URL)
    assert caught.value.status == status
    assert len(transport.calls) == 1
    assert "private detail" not in str(caught.value)


@pytest.mark.parametrize(
    ("trigger", "delay"),
    [
        (response(429, **{"Retry-After": "3"}), 3),
        (
            response(403, **{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "123"}),
            23,
        ),
        (response(403, b'{"message":"secondary rate limit reached"}'), 60),
        (response(503, **{"Retry-After": "Thu, 01 Jan 1970 00:01:45 GMT"}), 5),
    ],
)
def test_rate_limit_hints_and_http_dates(trigger, delay):
    sleeps = []
    transport = Transport(trigger, response())
    client = HTTPClient(
        ORIGIN, transport=transport, clock=lambda: 100, sleep=sleeps.append
    )
    budget = HTTPBudget(10)
    assert client.get(URL, budget=budget)[0] == []
    assert sleeps == [delay]
    assert budget.waited == delay
    assert budget.requests == 2


def test_retry_budget_honors_maximum_wait_and_attempts():
    sleeps = []
    transport = Transport(response(429, **{"Retry-After": "999"}))
    client = HTTPClient(ORIGIN, transport=transport, max_wait=10, sleep=sleeps.append)
    with pytest.raises(HTTPRateLimit):
        client.get(URL)
    assert sleeps == []
    assert len(transport.calls) == 1

    transport = Transport(
        TimeoutError("private fixture"), response(502), TimeoutError()
    )
    client = HTTPClient(ORIGIN, transport=transport, sleep=sleeps.append, backoff=2)
    with pytest.raises(HTTPConnectionError) as caught:
        client.get(URL)
    assert caught.value.__context__ is None
    assert sleeps == [2, 4]
    assert len(transport.calls) == 3


def test_tls_errors_never_retry():
    transport = Transport(ssl.SSLCertVerificationError("private certificate"))
    client = HTTPClient(ORIGIN, transport=transport)
    with pytest.raises(HTTPTLSError) as caught:
        client.get(URL)
    assert caught.value.__context__ is None
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "bad",
    [
        response(body=b'{"key":1,"key":2}'),
        response(body=b"[Infinity]"),
        response(body=b"[1e999]"),
        response(body=b'"\xff"'),
        response(body=b"private invalid JSON"),
        response(body=b"[]", **{"content-encoding": "gzip"}),
        HTTPResponse(200, {"content-type": "text/html"}, b"[]"),
    ],
)
def test_invalid_response_is_sanitized(bad):
    client = HTTPClient(ORIGIN, transport=Transport(bad))
    with pytest.raises(HTTPInvalidResponse) as caught:
        client.get(URL)
    assert caught.value.__context__ is None
    assert "private" not in str(caught.value)


def test_body_limit_validates_injected_transports():
    client = HTTPClient(
        ORIGIN, transport=Transport(response(body=b'["content"]')), max_response_bytes=4
    )
    with pytest.raises(HTTPResponseLimit):
        client.get(URL)


def test_escaped_unpaired_surrogate_is_rejected_without_retaining_document():
    client = HTTPClient(ORIGIN, transport=Transport(response(body=b'["\\ud800"]')))
    with pytest.raises(HTTPInvalidResponse) as caught:
        client.get(URL)
    assert caught.value.__context__ is None


def test_default_transport_caps_reads_and_rejects_truncated_response(monkeypatch):
    from mineflow.http import https_transport

    calls = []

    class Truncated:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            calls.append("response_closed")

        def getheaders(self):
            return [("Content-Length", "6"), ("Content-Type", "application/json")]

        def read(self, limit):
            calls.append(limit)
            return b"[]"

    class Connection:
        def __init__(self, host, port, timeout):
            calls.append((host, port, timeout))

        def request(self, method, path, *, headers):
            calls.append((method, path))

        def getresponse(self):
            return Truncated()

        def close(self):
            calls.append("connection_closed")

    monkeypatch.setattr("http.client.HTTPSConnection", Connection)
    with pytest.raises(HTTPConnectionError):
        https_transport(URL, {}, 3, 40)
    assert calls == [
        ("api.example.test", None, 3),
        ("GET", "/items"),
        41,
        "response_closed",
        "connection_closed",
    ]
    calls.clear()
    with pytest.raises(HTTPResponseLimit):
        https_transport(URL, {}, 3, 4)
    assert calls[-2:] == ["response_closed", "connection_closed"]
    assert not any(isinstance(call, int) for call in calls)
