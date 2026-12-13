# 3.12, not later: Python 3.13+ refuses the CA a Pi-hole creates, if `verify` names it.
FROM python:3.12-slim
# Empty installs the latest release; pass --build-arg GRAVITYWELL_VERSION=X.Y.Z to pin one.
ARG GRAVITYWELL_VERSION=
RUN pip install --no-cache-dir "gravitywell[mcp]${GRAVITYWELL_VERSION:+==$GRAVITYWELL_VERSION}"
# Reads config.toml and credentials.toml from $XDG_CONFIG_HOME/gravitywell.
ENV XDG_CONFIG_HOME=/config
ENTRYPOINT ["gravitywell", "mcp", "--http", "0.0.0.0:8000"]
CMD ["--access", "read"]
