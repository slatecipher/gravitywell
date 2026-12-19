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
