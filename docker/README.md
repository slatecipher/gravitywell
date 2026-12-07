# Running gravitywell in Docker

These files run
[`gravitywell mcp`](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md)
as an HTTP server, so an MCP client such as Claude Code can manage a Pi-hole v6
over the network. You don't need the gravitywell repository: `install.sh`
downloads the three files the stack needs, and the image installs gravitywell
from PyPI.

```
MCP client ──HTTP + Bearer token──▶ caddy :8080 ──▶ gravitywell :8000 ──▶ Pi-hole(s)
```

gravitywell's HTTP transport has no authentication, so only caddy is published:
it passes on requests with the right bearer token and answers the rest `401`.

You need Docker with Compose v2, on a Linux host or a Mac with Docker Desktop,
that can reach your Pi-holes.

## 1. Prepare each Pi-hole

On the Pi-hole to manage, and on a secondary if you'll replicate onto one:

1. Under **Settings → Web interface / API** (Expert mode), generate an **app
   password**. Turn two-factor authentication off: gravitywell can't send codes.
2. To let tools change settings or replicate, turn on
   [`app_sudo`](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#settings-that-need-app_sudo):
   `sudo pihole-FTL --config webserver.api.app_sudo true`, or in Docker, set
   `FTLCONF_webserver_api_app_sudo=true` on the Pi-hole's container.

## 2. Set up the stack

On the host, `cd` to where you want the stack's folder, then:

```sh
curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
```

It downloads the files into a new `gravitywell` folder, sets `user:` in
`compose.yaml` to you, creates the bearer token in `token.env`, builds the
image, runs `setup`, asks what the AI tools may do (see [Access](#access)), and
starts the stack. Run it again from the same place to change the Pi-holes or the
access: it keeps the files and the token it finds. Read it first, if you like:
it's short.

<details>
<summary>Or by hand</summary>

```sh
mkdir -p gravitywell/config && cd gravitywell
for f in Dockerfile compose.yaml Caddyfile; do
  curl -fsSLO "https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/$f"
done

# The bearer token clients send.
(umask 077; printf 'MCP_TOKEN=%s\n' "$(openssl rand -hex 32)" > token.env)

# Run as you: `user:` must own the saved Pi-holes.
sed -i.bak "s/1000:1000/$(id -u):$(id -g)/" compose.yaml

docker compose build
docker compose run --rm setup
docker compose up -d
```

</details>

`setup` asks for each Pi-hole's URL and app password (hidden), logs in to check
it, and saves it in `config/gravitywell/`, readable only by you. Use IP
addresses: `.local` names don't resolve inside containers. Pi-hole's own
certificate is self-signed, so answer `false` to checking it, or copy its CA
into `config/` first and give `/config/<file>`.

## 3. Connect

In the `gravitywell` folder, with `<HOST>` the host's IP address, which
`install.sh` prints:

```sh
claude mcp add --scope user --transport http pihole http://<HOST>:8080/mcp \
  --header "Authorization: Bearer $(cut -d= -f2 token.env)"
claude mcp get pihole        # Status: ✔ Connected
```

In a Claude Code session that was already open, run `/mcp` to reconnect. Other
clients: a streamable-HTTP connection to `http://<HOST>:8080/mcp`, with the
header `Authorization: Bearer <token>`.

Use the IP address rather than the host's name, unless your DNS serves that
name: the token is sent in the clear, and a DNS search domain can turn a bare
name, such as `myhost`, into `myhost.example.com`, which may be a server on
the internet.

To check that the token is enforced, from another machine,
`curl -s -o /dev/null -w '%{http_code}\n' http://<HOST>:8080/mcp` prints `401`.

## Access

`install.sh` asks for the access level: `read` (the default) only looks,
`write` also adds, and `destructive` also changes and deletes. Set up by hand,
the server is read-only. To change the level, run the script again, or set
`command:` in `compose.yaml`, such as
`["--access", "write", "--areas", "dns,domains"]`, then run
`docker compose up -d`.
[Access levels](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#access-levels)
and [areas](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#areas)
explain the options.

With a secondary saved and `--access destructive`, the server also offers
`replicate_to_secondary`, which **overwrites** the secondary's groups, lists,
rules, clients and DNS settings, and restarts its FTL.

## Operations

| Task | Command |
|---|---|
| Logs | `docker compose logs -f gravitywell` |
| Change the Pi-holes or a password | `docker compose run --rm setup`, then `docker compose restart gravitywell` |
| Upgrade gravitywell | `docker compose build --pull --no-cache gravitywell && docker compose up -d` |
| Pin a version | add `--build-arg GRAVITYWELL_VERSION=X.Y.Z` to the build |
| Check the version | `docker compose exec gravitywell pip show gravitywell clientx` |
| Rotate the token | regenerate `token.env`, `docker compose up -d --force-recreate caddy`, update the client |

An upgrade installs the latest release on PyPI: right after a release, PyPI can still serve the one before for a few minutes, so pin the new version to be sure. gravitywell is pre-1.0, so an upgrade can change its tools.

## Security

- The token grants the server's access level, up to `destructive`. Keep
  `token.env` and `config/` private, and out of any git repository.
- caddy serves plain HTTP, so anyone watching the LAN can capture the token.
  For HTTPS, give caddy a site address with `tls internal` and have the client
  trust Caddy's root certificate (Claude Code: `NODE_EXTRA_CA_CERTS`).
- The gravitywell container runs as a non-root user, with a read-only
  filesystem, no capabilities, and its config mounted read-only.
- MCP clients ask before each tool call: keep destructive tools off any
  auto-allow list.

## Troubleshooting

| Symptom | Fix |
|---|---|
| gravitywell restarts in a loop | `docker compose logs gravitywell`. Usually no Pi-hole is saved yet, or `user:` doesn't own `config/gravitywell`. |
| `setup` can't write `config/` | Docker created it as root. `sudo chown -R $(id -u):$(id -g) config`. |
| `401` with the right token | After changing `token.env`, recreate caddy (see Operations). |
| Pi-hole answers 401 or 403 | Wrong app password, 2FA on, or `app_sudo` off for a write. |
| Login refused, too many sessions | Restart gravitywell, or delete stale sessions in Pi-hole's web UI. |
| No `replicate_to_secondary` | Needs a saved secondary, `--access destructive`, and `replicate` in `--areas` if set. |
