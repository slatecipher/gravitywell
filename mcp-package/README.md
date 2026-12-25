# gravitywell-mcp

<!-- mcp-name: io.github.slatecipher/gravitywell -->

Ask Claude about your [Pi-hole](https://pi-hole.net): "why is this site blocked?", "is my Pi-hole healthy?", "which device is making all these queries?"

This is the MCP server of [gravitywell](https://github.com/slatecipher/gravitywell), a third-party client for Pi-hole v6. It's read-only unless you allow more.

## Set it up

First, create an application password in the Pi-hole's web interface, under **Settings › Web interface / API**, in Expert mode.

### Claude Desktop

Download `gravitywell-mcp.mcpb` from the [latest release](https://github.com/slatecipher/gravitywell/releases/latest) and open it. Claude Desktop asks for your Pi-hole's address and the password, and a second Pi-hole's if you run two.

### Claude Code

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then save your Pi-hole and add the server:

```bash
uvx gravitywell setup
claude mcp add --scope user pihole -- uvx gravitywell-mcp@latest
```

### Other MCP clients

Run `uvx gravitywell-mcp@latest`, with your Pi-hole in the environment:

```json
{
  "mcpServers": {
    "pihole": {
      "command": "uvx",
      "args": ["gravitywell-mcp@latest"],
      "env": {
        "PIHOLE_URL": "http://pi.hole",
        "PIHOLE_PASSWORD": "your application password"
      }
    }
  }
}
```

This keeps the password in that file. To keep it out, run `uvx gravitywell setup` and leave out `env`.

## Update it

With `gravitywell-mcp@latest`, restart the app: it gets the newest version each time it starts, and needs to reach PyPI to start. To choose when to update, name a version instead, such as `gravitywell-mcp@0.12.0`.

In Claude Desktop, open the new release's `gravitywell-mcp.mcpb`.

## Use two Pi-holes

With a second Pi-hole, Claude can combine both Pi-holes' statistics. With `destructive` access, it can also pause blocking on both, and copy the first's rules and settings to the second.

Fill in the second Pi-hole in Claude Desktop's form, save it with `gravitywell setup`, or set `PIHOLE_SECONDARY_URL` and `PIHOLE_SECONDARY_PASSWORD`.

## Allow changes

Set `GRAVITYWELL_ACCESS`, or add `--access`:

| Value | What the tools may do |
|---|---|
| `read`, the default | Change nothing. |
| `write` | Also add, such as an allow rule. |
| `destructive` | Everything, such as pausing blocking or deleting a rule. |

Every option of `gravitywell mcp` works here too. See the [MCP server guide](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md).
