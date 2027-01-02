# Errors

gravitywell raises the errors of the libraries it's built on:

| Error | Raised for |
|---|---|
| `clientx.StatusError` | A `4xx` or `5xx` answer from the Pi-hole, a failed login included. |
| `httpx2.RequestError` | A Pi-hole that can't be reached, such as a refused connection or a timeout. |
| `clientx.ArgumentError` | A call gravitywell refused before sending anything. |
| `pydantic.ValidationError` | An invalid argument model, or an answer that doesn't fit its model. |
| `clientx.tools.ToolError` | An AI tool's `call()` that failed. See [Calling tools](ai-tools.md#calling-tools). |

- **`StatusError` is an `httpx2.HTTPStatusError`,** so `except httpx2.HTTPStatusError` catches it too.
- **`ArgumentError` is a `ValueError`,** and its message says why.
- **An untrusted certificate is a `RequestError`:** `httpx2.ConnectError`.
- **A `ValidationError` from an answer** can mean a Pi-hole release changed it.

## Handling the Pi-hole's errors

To tell a refused change from a Pi-hole you can't reach, catch each:

<!-- docs_src/errors/handling.py -->
```python
import os

import httpx2
from clientx import ArgumentError, StatusError
from gravitywell import PiHole, PiHoleAuth
from gravitywell.models import ErrorResponse

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    try:
        api.config.add_dns_record("192.168.1.10", "nas.lan")
    except StatusError as error:
        if error.response.status_code == 403:
            print("Turn on webserver.api.app_sudo to change settings with an application password.")
        elif isinstance(error.body, ErrorResponse):
            # Pi-hole's reason, such as a record that exists already.
            print(error.body.error.message)
    except httpx2.RequestError as error:
        print(f"Couldn't reach the Pi-hole: {error}")

    try:
        api.groups.delete("Default")
    except ArgumentError as error:
        print(error)  # gravitywell refused, and deleted nothing
```

The Pi-hole explains each error in its answer, which `error.body` holds:

- **Most errors:** an `ErrorResponse`, from `gravitywell.models`, with the Pi-hole's `key`, `message` and `hint`.
- **A failed login:** a `SessionResponse`. For a wrong password, its `session.message` is `password incorrect`.
- **An answer that's neither,** such as a proxy's error page: `None`.

### What each status usually means

| Status | Usually means |
|---|---|
| `400 Bad Request` | An invalid value, or an entry that exists already. The message names it. |
| `401 Unauthorized` | A wrong password, at the login. |
| `403 Forbidden` | A method that needs [`app_sudo`](connecting.md#turning-on-app_sudo) with an application password. |
| `404 Not Found` | No such item, such as a group that doesn't exist. |
| `412 Precondition Failed` | A change with an [`etag`](settings.md#keeping-someone-elses-change), after the settings it covers changed. |
| `429 Too Many Requests` | Every session is in use, at the login. |

A client handles a `401` after its login itself: it logs in again once, and resends the request.

For a `429`, end the sessions apps left open, with [`api.sessions`](maintenance.md#ending-sessions-apps-left-open) or the web interface, or wait for them to expire.

## Arguments gravitywell refuses

Some calls would do harm the Pi-hole doesn't guard against, or fail without a word. gravitywell checks them first, and raises `ArgumentError`, with the argument's name in `error.parameter`:

- **An argument that doesn't fit its type,** such as a rule type other than `allow` or `deny`. The check is lenient, so `"10"` for a count is fine.
- **Deleting the Default group,** whatever its name.
- **A setting `api.config` doesn't cover,** or one it refuses to change. A key the Pi-hole doesn't have counts too, since the Pi-hole would skip it silently. See [Changing other settings](settings.md#changing-other-settings).
- **Deleting an entry that doesn't exist,** or a record that names other hostnames too.
  - Entries: local DNS and CNAME records, reverse servers, static leases.
- **A space, comma or `#` in a local DNS or CNAME record,** which would change the entry the Pi-hole stores.
- **An empty list of upstream servers,** which would leave the Pi-hole resolving only its local records.
- **An `explain_client()` address that isn't an IP address.**
