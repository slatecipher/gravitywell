# gravitywell guide

One page per task. Start with the [README](../README.md) for an overview, install and a quickstart.

## Using gravitywell

- **[Connecting to a Pi-hole](connecting.md):** connect, log in, save your Pi-holes, and trust a Pi-hole's HTTPS certificate.
  - Sections: [Choosing how to give gravitywell your Pi-holes](connecting.md#choosing-how-to-give-gravitywell-your-pi-holes), [The Pi-hole's URL](connecting.md#the-pi-holes-url), [Using an application password](connecting.md#using-an-application-password), [Keeping one client for an app](connecting.md#keeping-one-client-for-an-app), [Talking to several Pi-holes](connecting.md#talking-to-several-pi-holes), [Copying a primary to a secondary](connecting.md#copying-a-primary-to-a-secondary), [Saving your Pi-holes](connecting.md#saving-your-pi-holes), [Using environment variables](connecting.md#using-environment-variables), [Connecting over HTTPS](connecting.md#connecting-over-https), [Turning on `app_sudo`](connecting.md#turning-on-app_sudo), [What a client returns](connecting.md#what-a-client-returns).
- **[Blocking and allowing](blocking.md):** pause blocking, add rules and lists, and find out why a domain is blocked.
  - Sections: [Pausing blocking](blocking.md#pausing-blocking), [Pausing blocking for some devices](blocking.md#pausing-blocking-for-some-devices), [Allowing a domain for a while](blocking.md#allowing-a-domain-for-a-while), [Pausing both Pi-holes](blocking.md#pausing-both-pi-holes), [Blocking or allowing a domain](blocking.md#blocking-or-allowing-a-domain), [Subscribing to a list](blocking.md#subscribing-to-a-list), [Stricter rules for some devices](blocking.md#stricter-rules-for-some-devices), [Finding out why a domain is blocked](blocking.md#finding-out-why-a-domain-is-blocked).
- **[Settings](settings.md):** name devices, choose upstream servers, and change other settings.
  - Sections: [Naming a device on your network](settings.md#naming-a-device-on-your-network), [Choosing upstream DNS servers](settings.md#choosing-upstream-dns-servers), [Showing devices' names](settings.md#showing-devices-names), [Giving a device a fixed address](settings.md#giving-a-device-a-fixed-address), [Changing other settings](settings.md#changing-other-settings), [Keeping someone else's change](settings.md#keeping-someone-elses-change), [Changes that restart FTL](settings.md#changes-that-restart-ftl).
- **[Statistics and the query log](statistics.md):** see what was blocked, over 24 hours or longer, and search the query log.
  - Sections: [Seeing what was blocked today](statistics.md#seeing-what-was-blocked-today), [Combining two Pi-holes' statistics](statistics.md#combining-two-pi-holes-statistics), [Seeing activity over time](statistics.md#seeing-activity-over-time), [Looking further back](statistics.md#looking-further-back), [Searching the query log](statistics.md#searching-the-query-log).
- **[Clusters](clusters.md):** keep several Pi-holes the same, and check that each is up.
  - Sections: [Starting a cluster](clusters.md#starting-a-cluster), [Joining a cluster](clusters.md#joining-a-cluster), [Checking a cluster](clusters.md#checking-a-cluster), [Leaving a cluster](clusters.md#leaving-a-cluster).
- **[Health and maintenance](maintenance.md):** check a Pi-hole's health, follow its logs, and back it up.
  - Sections: [Checking the Pi-hole's health](maintenance.md#checking-the-pi-holes-health), [Reading the Pi-hole's details](maintenance.md#reading-the-pi-holes-details), [Following a log](maintenance.md#following-a-log), [Running maintenance actions](maintenance.md#running-maintenance-actions), [Seeing the devices on your network](maintenance.md#seeing-the-devices-on-your-network), [Ending sessions apps left open](maintenance.md#ending-sessions-apps-left-open), [Backing up a Pi-hole](maintenance.md#backing-up-a-pi-hole).

## Async, testing and errors

- **[Async clients](async.md):** use `AsyncPiHole` in async code.
  - Sections: [Closing an async client](async.md#closing-an-async-client), [Sending requests at once](async.md#sending-requests-at-once), [Downloading a backup](async.md#downloading-a-backup).
- **[Testing](testing.md):** test code that uses gravitywell, without a Pi-hole.
  - Sections: [Answering the login](testing.md#answering-the-login), [Answering with the Pi-hole's body](testing.md#answering-with-the-pi-holes-body), [Checking what was sent](testing.md#checking-what-was-sent), [Testing a failure](testing.md#testing-a-failure).
- **[Errors](errors.md):** the errors gravitywell raises, and when.
  - Sections: [Handling the Pi-hole's errors](errors.md#handling-the-pi-holes-errors), [Arguments gravitywell refuses](errors.md#arguments-gravitywell-refuses).

## AI

- **[AI tools](ai-tools.md):** give gravitywell's methods to a model as tools.
  - Sections: [Listing the tools](ai-tools.md#listing-the-tools), [Safety hints](ai-tools.md#safety-hints), [Insights tools](ai-tools.md#insights-tools), [Calling tools](ai-tools.md#calling-tools), [What stays out of a model's reach](ai-tools.md#what-stays-out-of-a-models-reach).
- **[MCP server](mcp.md):** serve the tools to Claude and other MCP clients.
  - Sections: [Installing it](mcp.md#installing-it), [Choosing the Pi-holes to serve](mcp.md#choosing-the-pi-holes-to-serve), [Serving a saved Pi-hole](mcp.md#serving-a-saved-pi-hole), [Serving the Pi-hole the environment names](mcp.md#serving-the-pi-hole-the-environment-names), [Serving two Pi-holes](mcp.md#serving-two-pi-holes), [Adding it to Claude Code](mcp.md#adding-it-to-claude-code), [Adding it to Claude Desktop](mcp.md#adding-it-to-claude-desktop), [Updating it](mcp.md#updating-it), [Serving it to your network](mcp.md#serving-it-to-your-network), [Choosing what the tools may do](mcp.md#choosing-what-the-tools-may-do), [Serving fewer tools](mcp.md#serving-fewer-tools), [Serving it over HTTP](mcp.md#serving-it-over-http), [Command options](mcp.md#command-options), [What the model is told](mcp.md#what-the-model-is-told), [Building your own server](mcp.md#building-your-own-server).

## Reference

- **[API reference](reference.md):** every public name, and each method's endpoint and tool hint.
- **[Pi-hole compatibility](compatibility.md):** the Pi-hole release gravitywell was modeled on, and what it leaves out.
  - Sections: [The release it's modeled on](compatibility.md#the-release-its-modeled-on), [Using another Pi-hole v6 release](compatibility.md#using-another-pi-hole-v6-release), [What it covers](compatibility.md#what-it-covers), [What it leaves out](compatibility.md#what-it-leaves-out).

The [changelog](../CHANGELOG.md) lists the changes in each release.
