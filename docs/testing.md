# Testing

To test code that uses gravitywell without a Pi-hole, give the client an `httpx2.MockTransport`. Its handler answers each request in the Pi-hole's place:

<!-- docs_src/testing/mock_transport.py -->
```python
import httpx2
from gravitywell import PiHole, PiHoleAuth


def is_blocking(api: PiHole) -> bool:
    """The code under test."""
    return api.dns.blocking().blocking == "enabled"


def test_is_blocking() -> None:
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        # PiHoleAuth logs in here before the first request, and logs out when the client closes.
        if request.url.path == "/api/auth":
            return httpx2.Response(200, json={"session": {"sid": "test-session"}, "took": 0.001})
        sent.append(request)
        return httpx2.Response(
            200,
            json={
                "blocking": "enabled",
                "timer": None,
                "overrides": [],
                "allowances": [],
                "took": 0.001,
            },
        )

    transport = httpx2.MockTransport(handler)
    with PiHole("http://pi.hole", auth=PiHoleAuth("test"), transport=transport) as api:
        assert is_blocking(api)

    [request] = sent
    assert request.method == "GET"
    assert request.url.path == "/api/dns/blocking"
    assert request.headers["X-FTL-SID"] == "test-session"
```

Nothing reaches the network, and the test can check each request the client sent.

ClientX's [testing guide](https://github.com/slatecipher/ClientX/blob/mainline/docs/testing.md) has more on mock transports.

## Answering the login

`PiHoleAuth` logs in at `/api/auth` before the first request, and logs out there when the client closes. Answer both with a session:

```json
{"session": {"sid": "test-session"}, "took": 0.001}
```

The client then sends `test-session` in the `X-FTL-SID` header of every other request.

## Answering with the Pi-hole's body

Each method decodes its answer into a model from `gravitywell.models`. A model reads only the fields it uses, so a test body needs only those, and `took`. The model's fields, in your editor or the [API reference](reference.md), say which they are.

## Checking what was sent

Read the request the handler recorded:

- **The method and path:** `request.method`, `request.url.path`.
- **The query string:** `request.url.params`.
- **The JSON body:** `json.loads(request.content)`.

## Testing a failure

To test how your code handles a refused call, answer with an error status:

<!-- docs_src/testing/failure.py -->
```python
import httpx2
import pytest
from gravitywell import PiHole, PiHoleAuth

FORBIDDEN = {"error": {"key": "forbidden", "message": "Forbidden", "hint": None}, "took": 0.001}


def test_a_refused_change_raises() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/auth":
            return httpx2.Response(200, json={"session": {"sid": "test-session"}, "took": 0.001})
        return httpx2.Response(403, json=FORBIDDEN)

    transport = httpx2.MockTransport(handler)
    with PiHole("http://pi.hole", auth=PiHoleAuth("test"), transport=transport) as api:
        with pytest.raises(httpx2.HTTPStatusError):
            api.config.set_upstreams(["9.9.9.9"])
```

The call raises `httpx2.HTTPStatusError`. To make the first call fail as a wrong password does, answer the login with `401`.

`AsyncPiHole` takes a `MockTransport` too, with the same handler.
