# Connecting to a Pi-hole

A client takes the Pi-hole's URL and a `PiHoleAuth` with its password. It logs in on its first request, reuses that session for every request after it, and logs out when it closes:

<!-- docs_src/connecting/basic.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])

with PiHole("http://pi.hole", auth=auth) as api:  # logs in on the first request
    versions = api.info.version().version
    print(f"FTL {versions.ftl.local.version}")
# Leaving the block logged out.
```

## The URL

Pass the address of the Pi-hole's web interface: `http://pi.hole`, its IP address, such as `http://192.168.1.2`, or another name that reaches it. Add the port if the web interface isn't on the default one, such as `http://192.168.1.2:8080`.

The REST API is under `/api`, and the client sets the URL's path to it, so `http://pi.hole/api` works too, and any other path, such as `/admin`, is replaced.

## Passwords

`PiHoleAuth` takes the password the web interface asks for. Use an **application password** rather than the main one: create it in the web interface, under **Settings › Web interface / API**.

- It keeps the main password out of your scripts and their configuration.
- It works when the main password has two-factor authentication on. gravitywell can't send two-factor codes, so with two-factor authentication on, an application password is the only way to log in.
- Some endpoints refuse an application password unless the Pi-hole allows it: see [Settings that need `app_sudo`](#settings-that-need-app_sudo).

Read the password from the environment or a secret store, never from your code:

```bash
export PIHOLE_PASSWORD='...'   # or a .env file your app loads
```

To read the password at each login instead, pass a function that returns it. A client logs in before its first request and again after a `401`, so a new password in a secret file, such as a Kubernetes secret that's updated in place, takes effect at the next login, with no restart:

<!-- docs_src/connecting/password_file.py -->
```python
import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

# The path of a file that holds the password, such as a Docker or Kubernetes secret.
password_file = Path(os.environ["PIHOLE_PASSWORD_FILE"])


def read_password() -> str:
    # `echo password > file` ends the file with a newline, which isn't part of the password.
    return password_file.read_text().strip()


# PiHoleAuth calls read_password() at each login: before the first request, and after a 401.
with PiHole("http://pi.hole", auth=PiHoleAuth(read_password)) as api:
    print(api.dns.blocking().blocking)
```

`AsyncPiHole` calls the function in its event loop, so keep it quick: reading a file is, but a password manager's command can take a second.

A Pi-hole without a password still takes a login, so pass an empty one: `PiHoleAuth("")`.

## Sessions

A Pi-hole allows only a few sessions at a time, and ends the ones left idle. A client is careful with them:

- It logs in once, before its first request (`POST /api/auth`), and sends the session in the `X-FTL-SID` header, never in the URL, which httpx2 logs at `INFO`.
- Concurrent requests share that one login.
- When the session has expired, the Pi-hole answers `401`: the client logs in again, once, and sends the request again.
- Closing the client logs out (`DELETE /api/auth`), so its session doesn't hold one of the Pi-hole's few until it expires.

Close a client by leaving its `with` block, or by calling `close()` (`await aclose()` for `AsyncPiHole`). An app that talks to the Pi-hole all day keeps one client for its whole life, and closes it at shutdown:

<!-- docs_src/connecting/long_lived.py -->
```python
import atexit
import os

from gravitywell import PiHole, PiHoleAuth

# One client for the whole app: it logs in once and reuses the session.
api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))
atexit.register(api.close)  # log out when the app exits


def blocked_today() -> int:
    return api.stats.summary().queries.blocked


print(blocked_today())
```

To see the sessions logged in to a Pi-hole, and log out the ones apps left open, use [`api.sessions`](maintenance.md#sessions).

## Several Pi-holes

A client talks to one Pi-hole. For two, such as a primary and a replica, create a client for each, with its own `PiHoleAuth` and that Pi-hole's password. An auth holds the session of the Pi-hole it logged in to, so a shared one would send one Pi-hole's session, and then its password, to the other.

<!-- docs_src/connecting/several.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

# Each Pi-hole has its own application password, and each client its own PiHoleAuth.
primary_auth = PiHoleAuth(os.environ["PIHOLE_PRIMARY_PASSWORD"])
secondary_auth = PiHoleAuth(os.environ["PIHOLE_SECONDARY_PASSWORD"])

with (
    PiHole("http://192.168.1.2", auth=primary_auth) as primary,
    PiHole("http://192.168.1.3", auth=secondary_auth) as secondary,
):
    # Devices send their queries to either Pi-hole, so pause blocking on both: a domain one lets
    # through, the other would still block.
    for api in (primary, secondary):
        api.dns.set_blocking(False, timer=300)
# Leaving the block logged out of both.
```

To change both, make the change through each client, or make the change on the primary and [replicate](#replicas) it. `AsyncPiHole` clients can send their requests to every Pi-hole at once, with [`asyncio.gather()`](async.md#concurrent-requests). The [MCP server](mcp.md) serves one Pi-hole, so run one for each, such as with `--pihole primary` and `--pihole secondary`.

### Replicas

`replicate()` copies the primary Pi-hole's rules, lists and settings to the secondary, so devices get the same answers from either: `areplicate()` for `AsyncPiHole` clients. It copies once, as they are when it runs. The secondary doesn't follow later changes, so run it again after them, such as with `gravitywell replicate` from cron.

<!-- docs_src/connecting/replicate.py -->
```python
from gravitywell import PiHole, PiHoleAuth, replicate
from gravitywell.config import load_config

configs = load_config()
if configs.secondary is None:
    raise SystemExit("Save a secondary Pi-hole with `gravitywell setup` first.")
primary_config, secondary_config = configs.primary, configs.secondary

with (
    PiHole(
        primary_config.url, auth=PiHoleAuth(primary_config.password), verify=primary_config.verify
    ) as primary,
    PiHole(
        secondary_config.url,
        auth=PiHoleAuth(secondary_config.password),
        verify=secondary_config.verify,
    ) as secondary,
):
    report = replicate(primary, secondary)

print("Restored:", ", ".join(report.tables))
print("Changed:", ", ".join(report.changed) or "nothing")
print("Skipped:", ", ".join(report.skipped) or "nothing")
```

It copies:

- **The gravity tables:** the groups, lists, domain rules and clients, which replace the secondary's own. It restores them from a Teleporter backup of the primary that stays in memory.
- **The `dns`, `resolver` and `database` settings:** local DNS and CNAME records, upstreams, conditional forwarding, DNSSEC, rate limits, blocking mode and the rest. It sends only the settings that differ, in one change.

The secondary keeps its own passwords and web server settings, which a Teleporter restore of the settings would overwrite, and its DHCP, NTP and other settings. It also keeps the settings that describe its own machine: `dns.interface`, `dns.listeningMode`, `dns.port`, `dns.reply` (the addresses it answers with) and `dns.hostRecord`. A setting an environment variable sets on the secondary, such as an `FTLCONF_` variable in Docker, can't be changed through the API, so `replicate()` leaves it too, and lists it in the report's `skipped`.

What to expect:

- It never changes the primary. It reads both Pi-holes before it changes the secondary, so a failed read leaves the secondary as it was.
- The restore restarts the secondary's FTL, which `replicate()` waits for: its DNS pauses for a few seconds. A settings change that restarts FTL pauses it again.
- It then updates the secondary's gravity, so the lists' domains take effect, which takes seconds to minutes. Pass `update_gravity=False` to skip it: a list the secondary didn't have then blocks nothing until its next update.
- With [application passwords](#passwords), both Pi-holes need `webserver.api.app_sudo` on: the backup and the restore answer `403` without it. See [Settings that need `app_sudo`](#settings-that-need-app_sudo).
- A failure after the restore, such as a refused setting, leaves the secondary's gravity tables replaced: run it again once fixed.

## Saved Pi-holes

Rather than give each script a Pi-hole's URL and password, save them once, for a primary Pi-hole and optionally a secondary, with `gravitywell setup`:

```bash
gravitywell setup
```

It asks for each Pi-hole's URL and [application password](#passwords), logs in to check them, and says what went wrong if it can't, such as a refused password. For an `https://` URL, it first shows the Pi-hole's certificate and offers to [pin its key](#pin-its-key).

Run it again to change them: each question offers the saved answer, so pressing Enter keeps it, such as a password that hasn't changed, and a saved pin the Pi-hole's key still matches is kept without asking. `gravitywell setup --pihole secondary` updates one Pi-hole, or adds the secondary, and keeps the other as saved. The `gravitywell` command comes with `pip install gravitywell`, and [uv](https://docs.astral.sh/uv/) runs it without installing anything: `uvx gravitywell setup`.

### Where they're saved

By default, in `~/.config/gravitywell`: you don't need to set anything. To keep them somewhere else, choose the folder one of the ways below. gravitywell goes down the list and uses the first one that's set, for `setup`, for every other command, and for `load_config()`:

1. `--config DIR`, given before the subcommand (`gravitywell --config DIR setup`), or `load_config(directory=...)` in Python.
2. The environment variable `GRAVITYWELL_CONFIG_DIR`.
3. `$XDG_CONFIG_HOME/gravitywell`, when the environment variable `XDG_CONFIG_HOME` is set to an absolute path.
4. `~/.config/gravitywell`, the default.

The first two are used as given, with no `gravitywell` folder added inside them. `setup` makes the folder and the files readable only by you, and `load_config()` must read the folder `setup` saved in: if you saved with `--config DIR`, pass the same folder as `directory=`, or set `GRAVITYWELL_CONFIG_DIR` for both.

### Loading them

Then load them with `load_config()`, from `gravitywell.config`:

<!-- docs_src/connecting/saved.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# The saved primary, or `.secondary`, which is None when none is saved.
config = load_config().primary

with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
    print(api.dns.blocking().blocking)
```

`load_config()` returns a `PiHoleConfigs` of a `primary` and a `secondary`, each a `PiHoleConfig`: the Pi-hole's `url`, its `password`, which the `repr` leaves out, and `verify`, ready for a client's `verify=`. `secondary` is `None` when `config.toml` has no `[secondary]` section, and a `[secondary]` with a wrong value raises, rather than being skipped. It reads only the saved files, not `PIHOLE_URL` or `PIHOLE_PASSWORD`. The [MCP server](mcp.md#saved-pi-holes) serves them too, with `--pihole`.

Iterate over it for each saved Pi-hole:

<!-- docs_src/connecting/saved_all.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# The primary, then the secondary if one is saved.
for config in load_config():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
```

### The files

Run [`gravitywell setup`](#saved-pi-holes) again to change them, with `--pihole` for one Pi-hole. To write the files by hand instead, put them in [the folder](#where-theyre-saved):

| File | What it holds |
|---|---|
| `config.toml` | A section for each Pi-hole, with its `url`, and its `verify` or `key_pin`. |
| `credentials.toml` | A section for each Pi-hole, of the same name, with its `password`. Keep it readable only by you. |

```toml
[primary]
url = "http://192.168.1.2"
verify = true

[secondary]
url = "https://192.168.1.3"
key_pin = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="  # in place of verify
```

```toml
# credentials.toml
[primary]
password = "..."

[secondary]
password = "..."
```

Each section needs a `url`, and one of `verify` and `key_pin`, so a misspelled key is an error rather than a default. `url` is an `http://` or `https://` URL. `verify` is `true`, `false`, or a CA file, the Pi-hole's certificate authority, relative to this folder or absolute: see [HTTPS](#https), which also explains why Python 3.13 and later refuse the one a Pi-hole creates. `key_pin` is the pin of the Pi-hole's key, which `gravitywell trust` prints: see [Pin its key](#pin-its-key). Write each password as a TOML string: in single quotes it's read as written, unless it holds a `'`; in double quotes, write a `"` as `\"` and a `\` as `\\`.

A missing file raises `FileNotFoundError`, and a wrong value raises `ValueError`, each naming the file to fix: a `config.toml` without a `[primary]` section, for one.

## HTTPS

A Pi-hole serves its web interface and API over HTTPS too, with a certificate it creates and signs itself, for the name `pi.hole`. Python doesn't trust that certificate, so tell the client to, with `verify=`: pin the certificate's key, or trust the Pi-hole's certificate authority. Either way, the client never sends the password to a server that isn't your Pi-hole.

### Pin its key

A key pin trusts the one Pi-hole whose certificate has that public key, at whatever address you reach it by. Print it with `gravitywell trust`, which fetches the certificate without checking it, and sends nothing:

```bash
gravitywell trust 192.168.1.2      # or its URL: gravitywell trust https://192.168.1.2:8443
```

```text
Pi-hole:      192.168.1.2:443
Subject:      CN=pi.hole
Expires:      2036-12-01
Fingerprint:  SHA256 A0:04:85:7C:...
Key pin:      e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI=
```

Make sure it's your Pi-hole's certificate before you trust it: compare the fingerprint with the one your browser shows for the web interface, or run it on a network you trust. Then pass the pin to `pihole_key()`, from `gravitywell.tls`:

<!-- docs_src/connecting/https_pin.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

# The pin `gravitywell trust 192.168.1.2` printed: the SHA-256 of the certificate's public key.
verify = pihole_key("e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI=")

auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
with PiHole("https://192.168.1.2", auth=auth, verify=verify) as api:
    print(api.dns.blocking().blocking)
```

`gravitywell setup` does this for you: for an `https://` URL, it shows the certificate, asks whether to trust it, and saves its pin as the Pi-hole's `key_pin`. For a Pi-hole that's saved already, `gravitywell trust --save primary`, or `--save secondary`, does the same at its saved URL, and keeps everything else as saved. With [`--env`](mcp.md#the-environment), set `PIHOLE_KEY_PIN`.

The client checks the key right after the TLS handshake, before it sends anything, and checks nothing else: not the certificate's name, which is `pi.hole` rather than the address you use, nor its dates or authority. A key that doesn't match raises `httpx2.ConnectError`, whose message gives the key's pin and the certificate's expiry. The pin takes base64, as `gravitywell trust`, `curl --pinnedpubkey` and `openssl` print it, with or without `sha256/` before it, or hex.

**A Pi-hole changes its key every 45 days.** It renews the certificate it made itself two days before it expires, every 45 days by default, with a new key, which the pin then refuses. To keep one key, set the Pi-hole's `webserver.tls.validity` to `0` and make a new certificate once, on the Pi-hole:

```bash
sudo pihole-FTL --config webserver.tls.validity 0
sudo pihole-FTL --gen-x509 /etc/pihole/tls.pem   # valid for about 30 years, and never renewed
sudo systemctl restart pihole-FTL
```

Then pin its new key. Otherwise, pin the new key after each renewal: `gravitywell trust --save primary` shows the saved primary's certificate, says that its key doesn't match the saved pin, and saves the new pin once you trust it. A certificate of your own isn't renewed by the Pi-hole: its key changes only when you change it.

### Trust its certificate authority

Copy the Pi-hole's certificate authority, `/etc/pihole/tls_ca.crt`, from the Pi-hole, and pass an `ssl.SSLContext` that trusts it:

<!-- docs_src/connecting/https.py -->
```python
import os
import ssl

from gravitywell import PiHole, PiHoleAuth

# The certificate authority the Pi-hole created, copied from /etc/pihole/tls_ca.crt on the Pi-hole.
context = ssl.create_default_context(cafile="tls_ca.crt")

auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
with PiHole("https://pi.hole", auth=auth, verify=context) as api:
    print(api.dns.blocking().blocking)
```

The certificate is valid only for the name in the Pi-hole's `webserver.domain` setting, `pi.hole` by default, so connect by that name. Pi-hole's [TLS documentation](https://docs.pi-hole.net/api/tls/) explains its certificates, and how to use one of your own. The Pi-hole makes a new certificate authority each time it [renews its certificate](#pin-its-key), so copy it again then.

Python 3.13 and later check certificates more strictly, and refuse the certificate authority a Pi-hole creates, which has no key usage extension: connecting fails with `CA cert does not include key usage extension`. Python 3.12 accepts it. On 3.13 and later, either:

- Give the Pi-hole a certificate of your own, from a certificate authority that has the extension, as Pi-hole's TLS documentation explains.
- Or relax that check for this context only, with `context.verify_flags &= ~ssl.VERIFY_X509_STRICT` after creating it. The client still checks that the certificate comes from the Pi-hole's certificate authority and names the host it connects to.
- Or use `pihole_certificate()`, from `gravitywell.tls`, which takes the certificate authority, or the Pi-hole's own certificate, as a path or PEM text, relaxes that check, and doesn't check the name, so it works at the Pi-hole's IP address.

gravitywell's own CA file settings, a [saved Pi-hole](#saved-pi-holes)'s `verify` and the [MCP server](mcp.md)'s `PIHOLE_VERIFY`, keep Python's strict checks: on 3.13 and later, they need a certificate of your own, or `false`. [Pin its key](#pin-its-key) instead.

### Skip the check

`verify=False` skips the check. Use it only on a network you trust: the connection is still encrypted, but anyone who can intercept it could pose as the Pi-hole and read the password.

## Settings that need `app_sudo`

With an application password, a Pi-hole answers some endpoints with `403 Forbidden`, unless its `webserver.api.app_sudo` setting is on:

| Area | Methods that need it |
|---|---|
| [Settings](settings.md) | Every `api.config` method that changes something: adding and deleting records, reverse servers and static leases, `set_upstreams()` and `update()`. Reading settings works without it. |
| [Sessions](maintenance.md#sessions) | `api.sessions.list()` and `delete()`. |
| [Teleporter backups](maintenance.md#teleporter-backups) | `api.teleporter.export()` and `restore()`. |

Turn it on in the web interface, on the **Settings › All settings** page, or on the Pi-hole itself:

```bash
sudo pihole-FTL --config webserver.api.app_sudo true
```

Each of these methods' descriptions says so, so an AI model that gets a `403` can tell the user what to change.

## The client underneath

`PiHole` is an `httpx2.Client`, and `AsyncPiHole` an `httpx2.AsyncClient`, built with [ClientX](https://github.com/slatecipher/ClientX). They take only the arguments a Pi-hole needs: the URL, `auth=`, `verify=` and `transport=`, which replaces the network in [tests](testing.md).

- Each endpoint returns a model of the whole response body, from `gravitywell.models`, which you can read with your editor's autocomplete. Each response model has `took`, the seconds the Pi-hole spent on the request.
- Times are `datetime`s in UTC.
- A `4xx` or `5xx` answer raises `httpx2.HTTPStatusError`: see [Errors](errors.md).
- Requests use httpx2's default timeouts, except a gravity update's, which waits up to 10 minutes for the Pi-hole to download its lists.
