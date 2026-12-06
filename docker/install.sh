#!/bin/sh
# Set up gravitywell's MCP server in Docker, behind Caddy and a bearer token.
#
#   curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
#
# It makes a gravitywell folder in the current one, downloads the stack's files
# into it, creates the token, builds the image, asks for your Pi-holes and what
# the AI tools may do, and starts the stack. Run it again from the same place to
# change either: it keeps the files and the token it finds.
set -eu

ref=${GRAVITYWELL_REF:-mainline}
base="https://raw.githubusercontent.com/slatecipher/gravitywell/$ref/docker"

fail() {
    echo "install.sh: $*" >&2
    exit 1
}

for command in curl openssl docker; do
    command -v "$command" >/dev/null 2>&1 || fail "needs $command."
done
docker compose version >/dev/null 2>&1 || fail "needs Docker Compose v2 (docker compose)."
docker info >/dev/null 2>&1 || fail "can't reach Docker. Is it running, and can you use it without sudo?"

# setup asks questions, which must come from the terminal, also when this script
# comes through a pipe.
if [ -t 0 ]; then
    terminal=/dev/stdin
elif (: </dev/tty) 2>/dev/null; then
    terminal=/dev/tty
else
    fail "needs a terminal, to ask for your Pi-holes."
fi

mkdir -p gravitywell/config
cd gravitywell
echo "Setting up in $(pwd)"

for file in Dockerfile compose.yaml Caddyfile; do
    if [ -e "$file" ]; then
        echo "Keeping $file"
    else
        curl -fsSL -o "$file" "$base/$file" || fail "couldn't download $base/$file."
        echo "Downloaded $file"
    fi
done

# Run as you, so the saved Pi-holes, readable only by you, stay readable.
owner="$(id -u):$(id -g)"
sed "s/user: \"[0-9]*:[0-9]*\"/user: \"$owner\"/" compose.yaml >compose.yaml.tmp
mv compose.yaml.tmp compose.yaml

if [ -e token.env ]; then
    echo "Keeping token.env"
else
    (umask 077 && printf 'MCP_TOKEN=%s\n' "$(openssl rand -hex 32)" >token.env)
    echo "Created token.env"
fi

docker compose build
# Answering no to replacing saved Pi-holes keeps them, and goes on.
docker compose run --rm setup <"$terminal" || [ -e config/gravitywell/config.toml ] ||
    fail "no Pi-hole saved. Run it again to save one."

# The access level, in `command:`. The one set already is the default, so
# running again keeps it, and changes only the level, not any --areas.
current=$(sed -n 's/.*"--access", "\([a-z]*\)".*/\1/p' compose.yaml | head -n 1)
cat <<EOF

What may the AI tools do with your Pi-hole?
  read         Look only: stats, queries, lists, rules, settings, health.
  write        Also add domains, lists, groups, clients and DNS records.
  destructive  Also change and delete, turn blocking off and restart FTL.
               With a secondary saved, also overwrite it with the primary.
EOF
while :; do
    printf 'Access [%s]: ' "${current:-read}"
    IFS= read -r access <"$terminal" || fail "no answer."
    access=${access:-${current:-read}}
    case $access in
    read | write | destructive) break ;;
    *) echo "Answer read, write or destructive." ;;
    esac
done
sed "s/\"--access\", \"[a-z]*\"/\"--access\", \"$access\"/" compose.yaml >compose.yaml.tmp
mv compose.yaml.tmp compose.yaml

docker compose up -d

# Other machines reach this one by its LAN address: a name, such as `hostname`
# gives, may not resolve elsewhere, or a search domain may send it elsewhere.
address() {
    if command -v ip >/dev/null 2>&1; then
        ip -4 route get 1.1.1.1 | sed -n 's/.* src \([0-9.]*\).*/\1/p'
    elif command -v ipconfig >/dev/null 2>&1; then
        ipconfig getifaddr "$(route -n get default | awk '/interface:/ {print $2}')"
    fi
}
host=$(address 2>/dev/null || true)
host=${host:-<HOST>}
cat <<EOF

gravitywell is running at http://$host:8080/mcp, with $access access. To
connect Claude Code, run this in $(pwd):

  claude mcp add --scope user --transport http pihole http://$host:8080/mcp \\
    --header "Authorization: Bearer \$(cut -d= -f2 token.env)"

Run this script again to change the Pi-holes or the access level.
EOF
