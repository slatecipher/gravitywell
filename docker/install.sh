#!/bin/sh
# Set up gravitywell's MCP server in Docker, behind Caddy and a bearer token.
#
#   curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
#
# It makes a folder (./gravitywell, or the one GRAVITYWELL_DIR names), downloads
# the stack's files into it, creates the token, builds the image, asks for your
# Pi-holes, and starts the stack. Run it again to change the Pi-holes: it keeps
# the files and the token it finds.
set -eu

dir=${GRAVITYWELL_DIR:-gravitywell}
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

mkdir -p "$dir/config"
cd "$dir"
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
docker compose up -d

host=$(hostname)
cat <<EOF

gravitywell is running at http://$host:8080/mcp, read-only. To connect Claude
Code, run this in $(pwd):

  claude mcp add --scope user --transport http pihole http://$host:8080/mcp \\
    --header "Authorization: Bearer \$(cut -d= -f2 token.env)"

To allow more than reading, see "Access" in
https://github.com/slatecipher/gravitywell/blob/mainline/docker/README.md
EOF
