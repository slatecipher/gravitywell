import json
from collections.abc import Collection, Mapping
from typing import Any, cast

import httpx2
import pytest
from clientx import StatusError

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth, areplicate, replicate
from gravitywell.models import ErrorResponse, ReplicationReport

PASSWORD = "app-password"
ARCHIVE = b"PK\x03\x04" + b"\x00" * 64
TABLES = ["etc/pihole/gravity.db->group", "etc/pihole/gravity.db->adlist"]
GRAVITY_ONLY = (
    b'{"config":false,"dhcp_leases":false,"gravity":{"group":true,"adlist":true,"adlist_by_group":true,'
    b'"domainlist":true,"domainlist_by_group":true,"client":true,"client_by_group":true}}'
)
SESSION_BODY = {"session": {"sid": "sid-1"}, "took": 0.003}

type Settings = Mapping[str, object]

# FTL's uptime, in milliseconds, before and after the restart a restore causes.
UPTIME = 11823660.2
RESTARTED_UPTIME = 925.3

# Each topic's settings by dotted key, without the topic.
PRIMARY = {
    "dns": {
        "upstreams": ["9.9.9.9"],
        "hosts": ["192.168.1.10 nas.lan"],
        "dnssec": True,
        "interface": "eth0",
        "reply.host.IPv4": "192.168.1.2",
        # FTL 6.9 and older write a timed pause here.
        "blocking.active": False,
    },
    "resolver": {"networkNames": True},
    "database": {"maxDBdays": 91},
}
SECONDARY = {
    "dns": {
        "upstreams": ["1.1.1.1"],
        "hosts": [],
        "dnssec": True,
        "interface": "wlan0",
        "reply.host.IPv4": "192.168.1.3",
        "blocking.active": True,
    },
    "resolver": {"networkNames": True},
    "database": {"maxDBdays": 91},
}


def setting(value: object, *, env: bool) -> dict[str, object]:
    return {
        "description": "What it does.",
        "allowed": None,
        "type": "boolean" if isinstance(value, bool) else "string",
        "value": value,
        "default": value,
        "modified": False,
        "flags": {"restart_dnsmasq": False, "session_reset": False, "env_var": env},
    }


def detailed(topic: str, settings: Settings, env: Collection[str]) -> dict[str, object]:
    """A detailed read of a topic, nested as FTL nests it."""
    node: dict[str, object] = {}
    for key, value in settings.items():
        *groups, name = key.split(".")
        group = node
        for part in groups:
            group = cast("dict[str, object]", group.setdefault(part, {}))
        group[name] = setting(value, env=f"{topic}.{key}" in env)
    return {"config": {topic: node}, "took": 0.001}


def ftl(uptime: float) -> dict[str, object]:
    counts = {"allowed": {"total": 0, "enabled": 0}, "denied": {"total": 0, "enabled": 0}}
    database = {
        "gravity": 1,
        "antigravity": 0,
        "groups": 1,
        "lists": 1,
        "clients": 0,
        "domains": counts,
        "regex": counts,
    }
    return {
        "ftl": {
            "database": database,
            "privacy_level": 0,
            "clients": {"total": 1, "active": 1},
            "pid": 187,
            "uptime": uptime,
            "%mem": 0.3,
            "%cpu": 0.1,
            "allow_destructive": True,
        },
        "took": 0.001,
    }


def pi_hole(
    topics: Mapping[str, Settings],
    sent: list[httpx2.Request],
    env: Collection[str] = (),
    *,
    restarts: bool = True,
    refuses_changes: bool = False,
) -> httpx2.MockTransport:
    """A Pi-hole with these settings, which records each request in `sent`.

    After a restore, it refuses a connection, as FTL does while it restarts,
    then reports a lower uptime, unless it never `restarts`. It answers a read
    of a topic it has no settings for with an error (500), and a change of
    settings with one (400) if it `refuses_changes`.
    """
    restored: list[bool] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path == "/api/auth":
            return httpx2.Response(200, json=SESSION_BODY)
        sent.append(request)
        if path == "/api/info/ftl":
            if restored == [True]:
                restored.append(True)
                raise httpx2.ConnectError("Connection refused", request=request)
            return httpx2.Response(200, json=ftl(RESTARTED_UPTIME if restored and restarts else UPTIME))
        if (request.method, path) == ("GET", "/api/teleporter"):
            return httpx2.Response(200, content=ARCHIVE, headers={"Content-Type": "application/zip"})
        if (request.method, path) == ("POST", "/api/teleporter"):
            restored.append(True)
            return httpx2.Response(200, json={"files": TABLES, "took": 0.01})
        if (request.method, path) == ("POST", "/api/action/gravity"):
            return httpx2.Response(200, text="  [✓] Done.\n", headers={"Content-Type": "text/plain"})
        if (request.method, path) == ("PATCH", "/api/config"):
            return change(request, refuses=refuses_changes)
        topic = path.removeprefix("/api/config/")
        if topic not in topics:
            return httpx2.Response(500, json={"error": {"key": "server_error", "message": "Oops", "hint": None}})
        return httpx2.Response(200, json=detailed(topic, topics[topic], env))

    return httpx2.MockTransport(handler)


REFUSED_CHANGE = {
    "error": {"key": "bad_request", "message": "Config item is invalid", "hint": "dns.upstreams"},
    "took": 0.001,
}


def change(request: httpx2.Request, *, refuses: bool) -> httpx2.Response:
    """Answer a change of settings, or refuse it (400)."""
    if refuses:
        return httpx2.Response(400, json=REFUSED_CHANGE)
    # FTL answers with the whole config; the changes stand in for it.
    return httpx2.Response(200, json={"config": json.loads(request.content)["config"], "took": 0.01})


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gravitywell._replicate._POLL_INTERVAL", 0)


def run(
    secondary: Mapping[str, Settings] = SECONDARY, env: Collection[str] = (), **options: bool
) -> tuple[ReplicationReport, list[httpx2.Request], list[httpx2.Request]]:
    """Replicate `PRIMARY` onto `secondary`: the report, and the requests."""
    to_primary: list[httpx2.Request] = []
    to_secondary: list[httpx2.Request] = []
    with (
        PiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, to_primary)) as primary,
        PiHole(
            "http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(secondary, to_secondary, env)
        ) as secondary_api,
    ):
        report = replicate(primary, secondary_api, **options)
    return report, to_primary, to_secondary


def patched(requests: list[httpx2.Request]) -> Any:
    [request] = [request for request in requests if request.method == "PATCH"]
    return json.loads(request.content)


def test_replicate_restores_only_the_gravity_tables_from_the_primarys_backup() -> None:
    report, _, to_secondary = run()

    [restore] = [request for request in to_secondary if request.url.path == "/api/teleporter"]
    assert restore.method == "POST"
    assert ARCHIVE in restore.content
    assert GRAVITY_ONLY in restore.content
    assert report.tables == TABLES


def test_replicate_only_reads_the_primary() -> None:
    _, to_primary, _ = run()

    assert {request.method for request in to_primary} == {"GET"}


def test_replicate_copies_the_settings_that_differ_in_one_change() -> None:
    secondary = SECONDARY | {"database": {"maxDBdays": 365}}

    report, _, to_secondary = run(secondary)

    assert patched(to_secondary) == {
        "config": {"dns": {"upstreams": ["9.9.9.9"], "hosts": ["192.168.1.10 nas.lan"]}, "database": {"maxDBdays": 91}}
    }
    assert report.changed == ["dns.upstreams", "dns.hosts", "database.maxDBdays"]


def test_replicate_leaves_the_secondarys_own_machine_settings() -> None:
    report, _, to_secondary = run()

    config = patched(to_secondary)["config"]
    assert "interface" not in config["dns"]
    assert "reply" not in config["dns"]
    assert report.skipped == []


def test_replicate_leaves_the_secondary_blocking_when_the_primary_is_paused() -> None:
    report, _, to_secondary = run()

    assert "blocking" not in patched(to_secondary)["config"]["dns"]
    assert "dns.blocking.active" not in report.changed


@pytest.mark.parametrize(
    ("secondary", "env"),
    [
        pytest.param(SECONDARY, ["dns.upstreams"], id="set by the environment"),
        pytest.param(
            SECONDARY | {"dns": {k: v for k, v in SECONDARY["dns"].items() if k != "upstreams"}}, [], id="unknown"
        ),
    ],
)
def test_replicate_skips_a_setting_it_cannot_change(secondary: Mapping[str, Settings], env: list[str]) -> None:
    report, _, to_secondary = run(secondary, env)

    assert "upstreams" not in patched(to_secondary)["config"]["dns"]
    assert report.skipped == ["dns.upstreams"]


def test_replicate_changes_no_settings_when_none_differ() -> None:
    report, _, to_secondary = run(PRIMARY)

    assert [request.method for request in to_secondary if request.method == "PATCH"] == []
    assert report.changed == []


def test_replicate_updates_gravity_before_changing_settings() -> None:
    report, _, to_secondary = run()

    writes = [(request.method, request.url.path) for request in to_secondary if request.method != "GET"]
    assert writes == [("POST", "/api/teleporter"), ("POST", "/api/action/gravity"), ("PATCH", "/api/config")]
    assert report.gravity.succeeded


def test_replicate_can_leave_gravity_alone() -> None:
    report, _, to_secondary = run(update_gravity=False)

    assert "/api/action/gravity" not in [request.url.path for request in to_secondary]
    assert report.gravity is None


def test_replicate_reads_both_pi_holes_before_changing_anything() -> None:
    # A secondary that can't read its `database` settings.
    secondary = {topic: settings for topic, settings in SECONDARY.items() if topic != "database"}
    to_secondary: list[httpx2.Request] = []
    with (
        PiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, [])) as primary,
        PiHole("http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(secondary, to_secondary)) as api,
        pytest.raises(httpx2.HTTPStatusError),
    ):
        replicate(primary, api)

    assert {request.method for request in to_secondary} == {"GET"}


def test_replicate_waits_for_the_secondary_to_restart_after_the_restore() -> None:
    _, _, to_secondary = run()

    after_restore = [request.url.path for request in to_secondary][
        [request.method for request in to_secondary].index("POST") + 1 :
    ]
    # A refused connection, then the lower uptime, before the next write.
    assert after_restore[:3] == ["/api/info/ftl", "/api/info/ftl", "/api/action/gravity"]


def test_replicate_gives_up_on_a_secondary_that_does_not_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gravitywell._replicate._RESTART_TIMEOUT", 0)
    to_secondary: list[httpx2.Request] = []
    secondary = pi_hole(SECONDARY, to_secondary, restarts=False)
    with (
        PiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, [])) as primary,
        PiHole("http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=secondary) as api,
        pytest.raises(TimeoutError, match="didn't restart within 0 seconds"),
    ):
        replicate(primary, api)

    assert "/api/action/gravity" not in [request.url.path for request in to_secondary]


@pytest.mark.anyio
async def test_areplicate_gives_up_on_a_secondary_that_does_not_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gravitywell._replicate._RESTART_TIMEOUT", 0)
    secondary = pi_hole(SECONDARY, [], restarts=False)
    async with (
        AsyncPiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, [])) as primary,
        AsyncPiHole("http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=secondary) as api,
    ):
        with pytest.raises(TimeoutError, match="didn't restart"):
            await areplicate(primary, api)


def test_a_refused_change_of_settings_raises_status_error_with_the_pi_hole_s_reason() -> None:
    with (
        PiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, [])) as primary,
        PiHole(
            "http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(SECONDARY, [], refuses_changes=True)
        ) as secondary,
        pytest.raises(StatusError) as error,
    ):
        replicate(primary, secondary)

    assert error.value.response.status_code == 400
    assert error.value.body == ErrorResponse.model_validate(REFUSED_CHANGE)


@pytest.mark.anyio
async def test_a_refused_change_of_settings_raises_status_error_on_areplicate_too() -> None:
    async with (
        AsyncPiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, [])) as primary,
        AsyncPiHole(
            "http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(SECONDARY, [], refuses_changes=True)
        ) as secondary,
    ):
        with pytest.raises(StatusError) as error:
            await areplicate(primary, secondary)

    assert error.value.body == ErrorResponse.model_validate(REFUSED_CHANGE)


@pytest.mark.anyio
async def test_areplicate_replicates_as_replicate_does() -> None:
    to_primary: list[httpx2.Request] = []
    to_secondary: list[httpx2.Request] = []
    async with (
        AsyncPiHole("http://primary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(PRIMARY, to_primary)) as primary,
        AsyncPiHole(
            "http://secondary.lan", auth=PiHoleAuth(PASSWORD), transport=pi_hole(SECONDARY, to_secondary)
        ) as secondary,
    ):
        report = await areplicate(primary, secondary)

    assert report.tables == TABLES
    assert report.changed == ["dns.upstreams", "dns.hosts"]
    assert report.gravity is not None
    writes = [(request.method, request.url.path) for request in to_secondary if request.method != "GET"]
    assert writes == [("POST", "/api/teleporter"), ("POST", "/api/action/gravity"), ("PATCH", "/api/config")]
