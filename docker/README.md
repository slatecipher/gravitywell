# Running gravitywell in Docker

To manage a Pi-hole from every computer on your network, run
[`gravitywell mcp`](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md)
on one machine, as an HTTP server. MCP clients such as Claude Code then connect
to it.

You don't need the gravitywell repository. `install.sh` downloads the three
files the stack needs, and the image installs gravitywell from PyPI.

```
MCP client ──HTTP + Bearer token──▶ caddy :8080 ──▶ gravitywell :8000 ──▶ Pi-hole(s)
```

gravitywell's HTTP transport has no authentication, so only caddy is published.
It passes on requests with the right bearer token, and answers the rest `401`.

You need Docker with Compose v2, on a Linux host or a Mac with Docker Desktop.
It must reach your Pi-holes.

## 1. Prepare each Pi-hole

On the Pi-hole to manage, and on a secondary if you'll replicate onto one:

1. Under **Settings → Web interface / API**, in Expert mode, generate an **app
   password**.
2. To let tools change settings or replicate, turn on
   [`app_sudo`](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#turning-on-app_sudo):

   ```sh
   sudo pihole-FTL --config webserver.api.app_sudo true
   ```

   For a Pi-hole in Docker, set `FTLCONF_webserver_api_app_sudo=true` on its
   container instead.

## 2. Set up the stack

On the host, `cd` to where you want the stack's folder, then:

```sh
curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
```

It downloads the files into a new `gravitywell` folder, and then:

- Sets `user:` in `compose.yaml` to you.
- Creates the bearer token in `token.env`.
- Builds the image, and runs `setup` to save your Pi-holes.
- Asks what the AI tools may do. See [Choosing the access level](#choosing-the-access-level).
- Starts the stack.

To change the Pi-holes or the access later, run it again from the same place.
It keeps the files and the token it finds. It's short, so read it first if you
like.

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

`setup` asks for each Pi-hole's URL and app password, and logs in to check it.
It saves them in `config/gravitywell/`, readable only by you.

- **Use IP addresses:** `.local` names don't resolve inside containers.
- **For an `https://` URL,** trust the Pi-hole's key when `setup` offers to. See
  [Pinning its key](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#pinning-its-key).

## 3. Connect

In the `gravitywell` folder, with `<HOST>` the host's IP address, which
`install.sh` prints:

```sh
claude mcp add --scope user --transport http pihole http://<HOST>:8080/mcp \
  --header "Authorization: Bearer $(cut -d= -f2 token.env)"
claude mcp get pihole        # Status: ✔ Connected
```

In a Claude Code session that was already open, run `/mcp` to reconnect. Other
clients need a streamable-HTTP connection to `http://<HOST>:8080/mcp`, with the
header `Authorization: Bearer <token>`.

Use the IP address rather than the host's name, unless your DNS serves that
name. The token is sent in the clear, and a DNS search domain can turn a bare
name, such as `myhost`, into `myhost.example.com`, a server on the internet.

To check that the token is enforced, run this from another machine. It prints
`401`:

```sh
curl -s -o /dev/null -w '%{http_code}\n' http://<HOST>:8080/mcp
```

## Choosing the access level

`install.sh` asks what the AI tools may do:

- **`read`, the default:** only looks.
- **`write`:** also adds.
- **`destructive`:** also changes and deletes.

Set up by hand, the server is read-only. To change the level, run the script
again, or set `command:` in `compose.yaml`, then run `docker compose up -d`:

```yaml
command: ["--access", "write", "--areas", "dns,domains"]
```

[Choosing what the tools may do](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#choosing-what-the-tools-may-do)
and [Serving fewer tools](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-fewer-tools)
explain the options.

> [!WARNING]
> With a secondary saved and `--access destructive`, the server also offers
> `replicate_to_secondary`. It **overwrites** the secondary's groups, lists,
> rules, clients and DNS settings, and restarts its FTL.

## Operations

| Task | Command |
|---|---|
| Logs | `docker compose logs -f gravitywell` |
| Change the Pi-holes or a password | `docker compose run --rm setup`, then `docker compose restart gravitywell` |
| Upgrade gravitywell | `docker compose build --pull --no-cache gravitywell && docker compose up -d` |
| Pin a version | add `--build-arg GRAVITYWELL_VERSION=X.Y.Z` to the build |
| Check the version | `docker compose exec gravitywell pip show gravitywell clientx` |
| Rotate the token | regenerate `token.env`, `docker compose up -d --force-recreate caddy`, update the client |

An upgrade installs the latest release on PyPI. Right after a release, PyPI can
still serve the one before for a few minutes, so pin the new version to be sure.
gravitywell is pre-1.0, so an upgrade can change its tools.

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
