from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from clientx import ArgumentError

import gravitywell
from gravitywell import AsyncPiHole, PiHole, PiHoleAuth

type Serve = Callable[[object], httpx2.MockTransport]

BASE_URL = "http://pi.hole"
PASSWORD = "app-password"


def test_user_agent_starts_with_gravitywell_and_its_version() -> None:
    product = f"gravitywell/{gravitywell.__version__} "
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD)) as api:
        assert api.headers["User-Agent"].startswith(product)
    # Creating an async client opens nothing, so there's nothing to close.
    assert AsyncPiHole(BASE_URL, auth=PiHoleAuth(PASSWORD)).headers["User-Agent"].startswith(product)


@pytest.mark.parametrize(
    "base_url", ["http://pi.hole", "http://pi.hole/", "http://pi.hole/api", "http://pi.hole/admin"]
)
def test_requests_go_under_api_whatever_path_the_base_url_has(base_url: str) -> None:
    with PiHole(base_url, auth=PiHoleAuth(PASSWORD)) as api:
        assert str(api.build_request("GET", "/info/version").url) == "http://pi.hole/api/info/version"


@pytest.mark.parametrize(
    ("call", "parameter"),
    [
        (lambda api: api.dns.set_blocking(blocking=False, timer=-5), "timer"),
        (lambda api: api.domains.get("blok", "exact", "example.com"), "rule_type"),
        (lambda api: api.stats.top_domains(count="ten"), "count"),
    ],
    ids=["bound", "literal", "type"],
)
def test_an_argument_that_doesnt_fit_its_type_is_refused_before_sending(
    call: Callable[[Any], object], parameter: str, serve: Serve, sent: list[httpx2.Request]
) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve({"took": 0.0})) as api:
        with pytest.raises(ArgumentError) as caught:
            call(api)
    assert caught.value.parameter == parameter
    assert sent == []
