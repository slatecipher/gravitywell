# Connecting to a Pi-hole

A client takes the Pi-hole's URL, and a `PiHoleAuth` with its password:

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

The client logs in on its first request, and reuses that session after it. Leaving the `with` block logs out.

## Choosing how to give gravitywell your Pi-holes

There are three ways, and you choose one:

| | [Pass them yourself](#the-pi-holes-url) | [Saved files](#saving-your-pi-holes) | [Environment variables](#using-environment-variables) |
|---|---|---|---|
| **Best for** | Your own Python code | Your own computer | Containers, secret managers and apps' settings |
| **Set up with** | A URL and a `PiHoleAuth` | `gravitywell setup`, once | `PIHOLE_URL` and `PIHOLE_PASSWORD` |
| **In Python** | `PiHole(url, auth=auth)` | `load_config()` | `load_env()` |
| **In the `gravitywell` command** | No | By default | With `--env` or `--env-file` |
| **A second Pi-hole** | A second client | `setup` asks for one | `PIHOLE_SECONDARY_URL` and `PIHOLE_SECONDARY_PASSWORD` |

gravitywell never mixes them. A client uses only what you pass it, and the command uses either the saved files or the environment.

> [!NOTE]
> Most samples in this guide read `PIHOLE_PASSWORD` with `os.environ`, then pass it. The clients never read the environment themselves.

## The Pi-hole's URL

Pass the address of the Pi-hole's web interface, such as `http://pi.hole` or `http://192.168.1.2`. Add the port if it isn't the default, such as `http://192.168.1.2:8080`.

The REST API is under `/api`, and the client sets the URL's path to it. So `http://pi.hole/api` works too, and a path such as `/admin` is replaced.

## Using an application password

Log in with an application password rather than the main one. Create it in the web interface, under **Settings › Web interface / API**:

- **It keeps the main password out of your scripts.**
- **It works with two-factor authentication on.** gravitywell can't send two-factor codes, so it's then the only way to log in.

Read it from the environment or a secret store, rather than writing it in your code:

```bash
export PIHOLE_PASSWORD='...'   # or a .env file your app loads
```

Some settings refuse an application password until you [turn on `app_sudo`](#turning-on-app_sudo).

A Pi-hole without a password still takes a login, with an empty one: `PiHoleAuth("")`.

### Reading the password at each login

To pick up a new password without a restart, such as a Kubernetes secret updated in place, pass a function that returns it:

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

`PiHoleAuth` calls it before the first request, and again after a `401`.

> [!NOTE]
> `AsyncPiHole` calls the function in its event loop, so keep it quick. Reading a file is, but a password manager's command can take a second.

## Keeping one client for an app

A Pi-hole allows only a few sessions, so an app that runs all day keeps one client, and closes it when it exits:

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

A client looks after its session:

- **It logs in once.** Concurrent requests share the login.
- **It logs in again after a `401`,** once, when the session has expired, and resends the request.
- **It logs out when it closes,** so its session doesn't hold one of the Pi-hole's few until it expires.

Close a client by leaving its `with` block, or with `close()`, or `await aclose()` for `AsyncPiHole`.

To see the sessions logged in to a Pi-hole, and end the ones apps left open, use [`api.sessions`](maintenance.md#ending-sessions-apps-left-open).

## Talking to several Pi-holes

For two Pi-holes, such as a primary and a replica, create a client for each, with its own `PiHoleAuth`:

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

An auth holds the session of the Pi-hole it logged in to. A shared one would send one Pi-hole's session, then its password, to the other.

To change both Pi-holes, make each change through each client, or make it on the primary and [copy it to the secondary](#copying-a-primary-to-a-secondary). `AsyncPiHole` clients can ask every Pi-hole at once, with [`asyncio.gather()`](async.md#sending-requests-at-once).

## Copying a primary to a secondary

To give devices the same answers from either Pi-hole, copy the primary's rules, lists and settings to the secondary with `replicate()`:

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

It copies once. The secondary doesn't follow later changes, so run it again after them, such as with `gravitywell replicate` from cron. For `AsyncPiHole` clients, use `areplicate()`.

It never changes the primary, and it reads both Pi-holes before it changes the secondary. With application passwords, both need [`app_sudo`](#turning-on-app_sudo).

### What it copies

- **The gravity tables,** which replace the secondary's own. It restores them from a Teleporter backup of the primary, kept in memory.
  - Tables: groups, lists, domain rules, clients.
- **The `dns`, `resolver` and `database` settings that differ,** in one change. They include the local DNS records, upstreams and blocking mode.

The secondary keeps:

- **Its passwords and web server settings,** which a Teleporter restore of the settings would overwrite.
- **Its DHCP, NTP and other settings.**
- **The settings that describe its own machine.**
  - Settings: `dns.interface`, `dns.listeningMode`, `dns.port`, `dns.reply`, `dns.hostRecord`.
- **Whether it's blocking,** `dns.blocking.active`, so pausing the primary never pauses the secondary.
- **Each setting an environment variable sets on it,** such as an `FTLCONF_` variable in Docker. The API can't change those, so the report lists them in `skipped`.

### What to expect

- **Its DNS pauses for a few seconds.** The restore restarts the secondary's FTL, and `replicate()` waits for it to come back. A setting that restarts FTL pauses it again.
- **It then updates the secondary's gravity,** which takes seconds to minutes. With `update_gravity=False`, a new list blocks nothing until the secondary's next update.

> [!NOTE]
> A failure after the restore, such as a refused setting, leaves the secondary's gravity tables replaced. Run it again once you've fixed the cause.

## Saving your Pi-holes

To give every script and command your Pi-holes without passing a URL and password each time, save them once:

```bash
gravitywell setup
```

It asks for a primary Pi-hole, and optionally a secondary. For each, it asks for the URL and the [application password](#using-an-application-password), and logs in to check them. For an `https://` URL, it first offers to [pin the certificate's key](#pinning-its-key).

The `gravitywell` command comes with `pip install gravitywell`. [uv](https://docs.astral.sh/uv/) runs it without installing anything: `uvx gravitywell setup`.

### Changing what's saved

Run `gravitywell setup` again. Each question offers the saved answer, so Enter keeps it, the password included. A saved pin the Pi-hole's key still matches is kept without asking.

To change one Pi-hole and keep the other, name it:

```bash
gravitywell setup --pihole secondary   # also adds a secondary
```

### Loading them

To connect to a saved Pi-hole from Python, load it with `load_config()`, from `gravitywell.config`:

<!-- docs_src/connecting/saved.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# The saved primary, or `.secondary`, which is None when none is saved.
config = load_config().primary

with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
    print(api.dns.blocking().blocking)
```

Each saved Pi-hole has its `url`, its `password` and `verify`, ready for a client's `verify=`. `load_config()` reads only the saved files, never the environment.

To go through each saved Pi-hole, iterate:

<!-- docs_src/connecting/saved_all.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# The primary, then the secondary if one is saved.
for config in load_config():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
```

### Saving them elsewhere

They're saved in `~/.config/gravitywell` by default. To use another folder, set one of these. gravitywell uses the first that's set, for every command and for `load_config()`:

1. `--config DIR` before the subcommand, as in `gravitywell --config DIR setup`, or `load_config(directory=...)` in Python.
2. The environment variable `GRAVITYWELL_CONFIG_DIR`.
3. `$XDG_CONFIG_HOME/gravitywell`, when `XDG_CONFIG_HOME` is an absolute path.

The first two are used as given, with no `gravitywell` folder inside. `load_config()` must read the folder `setup` saved in, so pass the same `directory=`, or set `GRAVITYWELL_CONFIG_DIR` for both.

### Writing the files by hand

`setup` writes two files in the folder, each readable only by you:

| File | What it holds |
|---|---|
| `config.toml` | Each Pi-hole's `url`, and its `verify` or `key_pin`. |
| `credentials.toml` | Each Pi-hole's `password`, in a section of the same name. |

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

Each section needs a `url`, and either `verify` or `key_pin`, so a misspelled key fails rather than falling back to a default:

- **`verify`:** `true`, `false`, or the path of the Pi-hole's [certificate authority](#trusting-its-certificate-authority), relative to the folder.
- **`key_pin`:** the [pin of its key](#pinning-its-key).

A missing file raises `FileNotFoundError`, and a wrong value `ValueError`. Each names the file to fix.

> [!TIP]
> Write a password in single quotes, `'...'`, so TOML reads it as written, unless it holds a `'`.

## Using environment variables

To give a script or the `gravitywell` command your Pi-holes without saving them, such as in a container or from a secret manager, set these variables:

| Variable | What it sets |
|---|---|
| `PIHOLE_URL` | The Pi-hole's URL, such as `http://pi.hole`. Required. |
| `PIHOLE_PASSWORD` | Its password, preferably an [application password](#using-an-application-password). Required. |
| `PIHOLE_KEY_PIN` | The [pin of its key](#pinning-its-key), to trust its own HTTPS certificate. |
| `PIHOLE_VERIFY` | `true`, the default, `false`, or a CA file's path. See [Connecting over HTTPS](#connecting-over-https). |

Set `PIHOLE_KEY_PIN` or `PIHOLE_VERIFY`, not both. An empty variable counts as not set, except a password, which is empty for a Pi-hole without one.

### Loading them in Python

To connect to those Pi-holes from a script, load them with `load_env()`, from `gravitywell.config`:

<!-- docs_src/connecting/environment.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_env

# The primary, then the secondary if the environment names one.
for config in load_env():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
```

It returns what `load_config()` does, so a script changes from saved files to the environment with that one call. As there, a missing CA file raises `FileNotFoundError`, and a missing or wrong variable `ValueError`, naming it.

### Using them with the command

Put `--env` before the subcommand:

```bash
gravitywell --env mcp
```

Without `--env`, the command ignores them and uses the saved Pi-holes.

### Naming a secondary

For a second Pi-hole, set the secondary's variables too:

| Variable | What it sets |
|---|---|
| `PIHOLE_SECONDARY_URL` | The secondary's URL. |
| `PIHOLE_SECONDARY_PASSWORD` | Its own password. |
| `PIHOLE_SECONDARY_KEY_PIN` | The pin of its key. |
| `PIHOLE_SECONDARY_VERIFY` | Its certificate check, like `PIHOLE_VERIFY`. |

The URL and the password go together: with only one of them, `load_env()` and the command name the one that's missing.

### Reading them from a `.env` file

To read the variables from a file, use `--env-file`, or `load_env(env_file="pihole.env")` in Python:

```bash
gravitywell --env-file pihole.env mcp
```

Variables already set win over the file's. The file's values are read as written, so a `$` in a password stays intact.

## Connecting over HTTPS

A Pi-hole serves HTTPS with a certificate it signs itself, for the name `pi.hole`. Python doesn't trust it, so tell the client what to trust, with `verify=`. Pinning its key is the simplest.

### Pinning its key

To trust your Pi-hole at whatever address you reach it, pin its certificate's key. Print the pin with `gravitywell trust`, which sends nothing:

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

Check that it's your Pi-hole: compare the fingerprint with the one your browser shows for the web interface. Then pass the pin to `pihole_key()`, from `gravitywell.tls`:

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

The client checks the key right after the handshake, before it sends the password. Another key raises `httpx2.ConnectError`.

`gravitywell setup` offers to pin the key for you. With [`--env`](#using-environment-variables), set `PIHOLE_KEY_PIN`.

### When the Pi-hole renews its certificate

A Pi-hole renews its own certificate every 45 days, by default, with a new key. Your pin then refuses it. To pin the new key of a saved Pi-hole, run:

```bash
gravitywell trust --save primary   # or --save secondary
```

It shows the new certificate, and saves its pin once you trust it.

To keep one key instead, turn off the renewal on the Pi-hole, and make a certificate that lasts about 30 years:

```bash
sudo pihole-FTL --config webserver.tls.validity 0
sudo pihole-FTL --gen-x509 /etc/pihole/tls.pem
sudo systemctl restart pihole-FTL
```

Then pin its new key. A certificate of your own isn't renewed by the Pi-hole, so its key changes only when you change it.

### Trusting its certificate authority

To check the certificate the usual way, copy the Pi-hole's certificate authority, `/etc/pihole/tls_ca.crt`, and trust it:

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

Connect by the name in the Pi-hole's `webserver.domain` setting, `pi.hole` by default: the certificate is valid only for it. The Pi-hole makes a new authority each time it [renews its certificate](#when-the-pi-hole-renews-its-certificate), so copy it again then.

Python 3.13 and later refuse the authority a Pi-hole makes, with `CA cert does not include key usage extension`. Python 3.12 accepts it. On 3.13 and later, either:

- **Use `pihole_certificate()`,** from `gravitywell.tls`. It takes the authority or the certificate, relaxes that check, and skips the name check, so it works at an IP address.
- **Give the Pi-hole a certificate of your own,** as Pi-hole's [TLS documentation](https://docs.pi-hole.net/api/tls/) explains.

> [!NOTE]
> A saved Pi-hole's `verify`, and the MCP server's `PIHOLE_VERIFY`, keep Python's strict checks. On 3.13 and later, [pin the key](#pinning-its-key) instead.

### Skipping the check

`verify=False` skips the check. The connection is still encrypted, but anyone who can intercept it could pose as the Pi-hole and read the password. Use it only on a network you trust.

## Turning on `app_sudo`

With an application password, a Pi-hole answers some methods with `403 Forbidden`, unless its `webserver.api.app_sudo` setting is on:

- **Changing [settings](settings.md):** every `api.config` method that changes something. Reading works without it.
- **[Sessions](maintenance.md#ending-sessions-apps-left-open):** `api.sessions.list()` and `delete()`.
- **[Teleporter backups](maintenance.md#backing-up-a-pi-hole):** `api.teleporter.export()` and `restore()`.

Turn it on in the web interface, under **Settings › All settings**, or on the Pi-hole:

```bash
sudo pihole-FTL --config webserver.api.app_sudo true
```

Each of these methods' descriptions says so, so an AI model that gets a `403` can tell you what to change.

## What a client returns

`PiHole` is an `httpx2.Client`, and `AsyncPiHole` an `httpx2.AsyncClient`, built with [ClientX](https://github.com/slatecipher/ClientX). They take the URL, `auth=`, `verify=`, and `transport=` for [tests](testing.md).

- **Each method returns a model of the whole response body,** from `gravitywell.models`. Each has `took`, the seconds the Pi-hole spent.
- **Times are `datetime`s in UTC.**
- **A `4xx` or `5xx` answer raises `httpx2.HTTPStatusError`.** See [Errors](errors.md).
- **Requests use httpx2's default timeouts,** but a gravity update waits up to 10 minutes.
